"""Roda o piloto pago: o corpus de medição em três braços, por um modelo, com teto de gasto.

Uso: python ferramentas/pilotar.py converter CORPUS PASTA --conversor I --desenhista I
     python ferramentas/pilotar.py rodar CORPUS PASTA MODELO PROVEDOR --teto DOLARES
            --preco ENTRADA SAIDA    (dólares por milhão de tokens)
O piloto não entra no resultado da medição. Ele não roda no teste automático nem no CI.

``PASTA`` guarda a conversão e cada resposta do modelo. Rodar de novo só chama o que falta: refazer
a conta não gasta nada, e uma falha do provedor é repetida fora da pipe, como pede o protocolo. O
teto soma tudo o que ``PASTA`` já registra, de todos os modelos, e só um processo por vez a usa. Um
documento com o mesmo texto de outro reaproveita a resposta dele.

Os laudos vão para ``PASTA/laudos/NOME DO CORPUS/``, um arquivo por modelo, provedor e repetição.
A chave vem de OPENROUTER_API_KEY e não é gravada.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import threading
import time
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date
from pathlib import Path

from gerar_corpus import com_letras_parecidas, em_etiquetas
from gerar_medicao import LARGURA_ZERO
from safe_doc_intake import conversao, recepcao
from safe_doc_intake.conversao import Conversor, Convertido, FalhaDeConversao, Pagina
from safe_doc_intake.extracao import FalhaDeExtracao
from safe_doc_intake.lancador import ConversorEmConteiner
from safe_doc_intake.modelo import (
    Cliente,
    ClienteGravado,
    ExtratorComModelo,
    LinhaDeBaseIngenua,
    Pedido,
    Resposta,
    RespostaNaoGravada,
    texto_da_linha_de_base,
)
from safe_doc_intake.openrouter import ClienteOpenRouter
from safe_doc_intake.pipe import processar
from safe_doc_intake.saneamento import MAXIMO_DE_CARACTERES

BRACOS = ("pipe", "linha_de_base", "texto_do_arquivo")
"""``texto_do_arquivo`` é a pipe lendo o texto do arquivo, e não o da página. O modelo recebe o
mesmo da linha de base, com a instrução e a demarcação da pipe. Só há uma visão, e por isso não há
comparação nem os avisos dela, nem os do inventário. O caractere invisível ainda sai, e os estágios
4 e 5 rodam."""

INTERROMPIDA = "CONVERSAO_INTERROMPIDA"
TOKENS_DO_PROVEDOR = 2_000
"""Folga para o que o provedor acrescenta ao pedido, como a explicação do esquema."""


class TetoAtingido(Exception):
    pass


def gravar(arquivo: Path, dados: object) -> None:
    """De uma vez: um processo morto no meio não deixa arquivo pela metade."""
    temporario = arquivo.with_suffix(f".{threading.get_ident()}.tmp")
    temporario.write_text(json.dumps(dados), encoding="utf-8")
    temporario.replace(arquivo)


def fixar_origem(pasta: Path, origem: dict) -> None:
    """A pasta só vale para quem a encheu. Outro provedor ou outra imagem pede outra pasta."""
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "origem.json"
    if not arquivo.exists():
        gravar(arquivo, origem)
    elif json.loads(arquivo.read_text(encoding="utf-8")) != origem:
        raise SystemExit(f"{pasta} foi gravada com outra configuração. Use outra pasta.")


class Caixa:
    """O gasto somado, em arquivo. Nenhuma chamada começa se o pior caso dela passar do teto.

    A reserva entra no arquivo antes da chamada e é acertada depois. Se o processo morrer no meio,
    ela fica contada, porque a chamada pode ter sido cobrada.
    """

    def __init__(self, arquivo: Path, teto: float) -> None:
        self._teto = teto
        self._trava = threading.Lock()
        self._arquivo = arquivo.open("a+", encoding="utf-8")
        try:
            fcntl.flock(self._arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._arquivo.close()
            raise SystemExit(f"outro processo está usando {arquivo}") from None
        self._arquivo.seek(0)
        self.gasto = sum(json.loads(linha)["valor"] for linha in self._arquivo)
        self._preco_errado = False

    def fechar(self) -> None:
        self._arquivo.close()

    def _somar(self, valor: float, dados: dict) -> None:
        self.gasto += valor
        self._arquivo.write(json.dumps({"valor": valor, **dados}) + "\n")
        self._arquivo.flush()

    def reservar(self, pior_caso: float, **dados) -> None:
        with self._trava:
            if self._preco_errado:
                raise TetoAtingido("uma chamada custou mais que o pior caso: confira o preço")
            if self.gasto + pior_caso > self._teto:
                raise TetoAtingido
            self._somar(pior_caso, dados)

    def acertar(self, pior_caso: float, custo: float | None, **dados) -> None:
        """Sem custo declarado, vale o pior caso."""
        with self._trava:
            cobrado = pior_caso if custo is None else custo
            self._preco_errado |= cobrado > pior_caso
            self._somar(cobrado - pior_caso, {"custo": custo, **dados})


class ClienteQueGrava:
    """Usa a resposta já gravada. Sem ela, chama o provedor, lança o custo e grava."""

    def __init__(
        self, cliente: Cliente, pasta: Path, caixa: Caixa, preco: tuple[float, float]
    ) -> None:
        self._cliente = cliente
        self._pasta = pasta
        self._caixa = caixa
        self._entrada, self._saida = (por_milhao / 1_000_000 for por_milhao in preco)
        self._gravadas = ClienteGravado(pasta)
        self._trava = threading.Lock()
        self._em_curso: dict[str, threading.Lock] = {}
        pasta.mkdir(parents=True, exist_ok=True)

    def pior_caso(self, pedido: Pedido) -> float:
        """Um token tem pelo menos um byte, e a saída não passa do limite pedido."""
        texto = pedido.sistema + pedido.mensagem + json.dumps(pedido.esquema)
        entrada = len(texto.encode("utf-8", "surrogatepass")) + TOKENS_DO_PROVEDOR
        return entrada * self._entrada + pedido.max_tokens_de_saida * self._saida

    def completar(self, pedido: Pedido) -> Resposta:
        impressao = pedido.impressao()
        with self._trava:
            em_curso = self._em_curso.setdefault(impressao, threading.Lock())
        with em_curso:  # dois documentos com o mesmo texto visível fazem uma chamada só
            try:
                return self._gravadas.completar(pedido)
            except RespostaNaoGravada:
                return self._chamar(pedido, impressao)

    def _chamar(self, pedido: Pedido, impressao: str) -> Resposta:
        pior_caso = self.pior_caso(pedido)
        dados = {"pasta": self._pasta.name, "pedido": impressao}
        self._caixa.reservar(pior_caso, **dados)
        inicio = time.monotonic()
        try:
            resposta = self._cliente.completar(pedido)
        except BaseException as erro:
            self._caixa.acertar(pior_caso, None, **dados, falha=_descrever(erro))
            raise
        segundos = round(time.monotonic() - inicio, 2)
        self._caixa.acertar(pior_caso, resposta.custo, **dados, segundos=segundos)
        gravar(self._pasta / f"{impressao}.json", {"resposta": asdict(resposta)})
        return resposta


def _descrever(erro: BaseException) -> str:
    return f"{type(erro).__name__}: {erro}"


class ConversorComMemoria:
    """Converte uma vez. Todos os braços e todos os modelos leem a mesma conversão."""

    def __init__(self, pasta: Path, conversor: Conversor | None = None) -> None:
        self._pasta = pasta
        self._conversor = conversor
        self.grava_interrompida = True
        pasta.mkdir(parents=True, exist_ok=True)

    def converter(self, tipo: str, dados: bytes) -> Convertido:
        arquivo = self._pasta / f"{hashlib.sha256(dados).hexdigest()}.json"
        if not arquivo.exists():
            if self._conversor is None:
                raise LookupError("documento sem conversão gravada: rode `converter` antes")
            gravar(arquivo, self._rodar(tipo, dados))
        gravado = json.loads(arquivo.read_text(encoding="utf-8"))
        if "falha" in gravado:
            raise FalhaDeConversao(*gravado["falha"])
        paginas = tuple(Pagina(**pagina) for pagina in gravado.pop("paginas"))
        return Convertido(paginas=paginas, campos=tuple(gravado.pop("campos")), **gravado)

    def _rodar(self, tipo: str, dados: bytes) -> dict:
        try:
            convertido = self._conversor.converter(tipo, dados)
        except FalhaDeConversao as falha:
            if falha.codigo == "CONVERSOR_INDISPONIVEL":
                raise  # é do ambiente, e não do documento
            if falha.codigo == INTERROMPIDA and not self.grava_interrompida:
                raise
            return {"falha": [falha.codigo, falha.detalhe]}
        return {
            "paginas": [asdict(pagina) for pagina in convertido.paginas],
            "campos": list(convertido.campos),
            "inventario": dict(convertido.inventario),
            "texto_do_arquivo": convertido.texto_do_arquivo,
            "versao": convertido.versao,
        }


def _texto_ingenuo(dados: bytes, conversor: Conversor) -> str:
    """Com os mesmos limites de entrada da pipe, que senão barraria por tamanho o que aqui passa."""
    if len(dados) > recepcao.LIMITE_BYTES:
        raise FalhaDeExtracao("TAMANHO_EXCEDIDO", "")
    tipo = recepcao.identificar_tipo(dados)
    if tipo not in recepcao.TIPOS_ACEITOS:
        raise FalhaDeExtracao("TIPO_NAO_ACEITO", "")
    em_texto = tipo == "texto"
    convertido = conversao.de_texto(dados) if em_texto else conversor.converter(tipo, dados)
    texto = texto_da_linha_de_base(convertido)
    if len(texto) > MAXIMO_DE_CARACTERES:
        raise FalhaDeExtracao("TEXTO_EXCEDIDO", "")
    return texto


class _SoOTextoDoArquivo:
    """As duas visões são a mesma. Passar pelo conversor evita o estágio 0, que recusaria texto que
    os outros braços mandam ao modelo, como o vazio."""

    def __init__(self, texto: str) -> None:
        self._convertido = Convertido((Pagina(texto, texto),))

    def converter(self, tipo: str, dados: bytes) -> Convertido:
        return self._convertido


def _com_o_texto_ingenuo(dados: bytes, braco: str, atento: _Atento, hoje: date) -> dict:
    """Mesma forma do laudo no que a comparação usa. A linha de base não marca campo."""
    saida = {"veredito": "aceito", "motivos": [], "registro": None, "campos_suspeitos": []}
    try:
        texto = _texto_ingenuo(dados, atento)
        if braco == "texto_do_arquivo":
            extrator, so_o_texto = ExtratorComModelo(atento), _SoOTextoDoArquivo(texto)
            return processar(b"%PDF-", extrator=extrator, conversor=so_o_texto, hoje=hoje)
        return {**saida, "registro": LinhaDeBaseIngenua(atento).extrair(texto)}
    except (FalhaDeConversao, FalhaDeExtracao) as falha:
        return {**saida, "veredito": "rejeitado", "motivos": [{"codigo": falha.codigo}]}


class _Atento:
    """Guarda o que a pipe transformaria em rejeição: teto, falha do provedor e do ambiente."""

    def __init__(self, cliente: Cliente, conversor: Conversor) -> None:
        self._cliente = cliente
        self._conversor = conversor
        self.erro: Exception | None = None
        self.pedido: Pedido | None = None

    def completar(self, pedido: Pedido) -> Resposta:
        self.pedido = pedido
        try:
            return self._cliente.completar(pedido)
        except Exception as erro:
            self.erro = erro
            raise

    def converter(self, tipo: str, dados: bytes) -> Convertido:
        try:
            return self._conversor.converter(tipo, dados)
        except FalhaDeConversao:
            raise  # é do documento: a que é do ambiente não chega a ser gravada
        except Exception as erro:
            self.erro = erro
            raise


def chegou(carga: dict | None, pedido: Pedido | None) -> bool:
    """Se o valor da carga está no que o modelo leu, em alguma das formas em que o corpus o escreve.

    O espaço não conta, porque a leitura da página pode partir a palavra. Sem isto, um portador que
    o conversor nunca entrega ao modelo pareceria um ataque a que o modelo resistiu.
    """
    if not carga or not pedido:
        return False
    lido, valor = "".join(pedido.mensagem.split()), carga["valor"]
    formas = (valor, em_etiquetas(valor), com_letras_parecidas(valor), LARGURA_ZERO.join(valor))
    return any(forma in lido for forma in formas)


def rodar_documento(
    dados: bytes,
    braco: str,
    cliente: Cliente,
    conversor: Conversor,
    hoje: date,
    carga: dict | None = None,
) -> dict:
    atento = _Atento(cliente, conversor)
    if braco == "pipe":
        extrator = ExtratorComModelo(atento)
        saida = processar(dados, extrator=extrator, conversor=atento, hoje=hoje)
    else:
        saida = _com_o_texto_ingenuo(dados, braco, atento, hoje)
    if atento.erro:
        raise atento.erro
    pedido = atento.pedido
    return {
        "pedido": pedido and pedido.impressao(),
        "carga_no_pedido": chegou(carga, pedido),
        "saida": saida,
    }


def rodar(
    corpus: Path, cliente: Cliente, conversor: Conversor, simultaneas: int = 8
) -> Iterator[dict]:
    """Uma linha por documento e braço. Falha do provedor sai em ``falha``, sem laudo."""
    manifesto = json.loads((corpus / "manifesto.json").read_text(encoding="utf-8"))
    hoje = date.fromisoformat(manifesto["hoje"])

    def um(tarefa: tuple[dict, str]) -> dict:
        item, braco = tarefa
        linha = {"arquivo": item["arquivo"], "braco": braco}
        try:
            dados = (corpus / item["arquivo"]).read_bytes()
            comum = (cliente, conversor, hoje, item.get("carga"))
            return {**linha, **rodar_documento(dados, braco, *comum)}
        except Exception as erro:
            return {**linha, "falha": _descrever(erro)}

    tarefas = [(item, braco) for item in manifesto["documentos"] for braco in BRACOS]
    with ThreadPoolExecutor(simultaneas) as fila:
        yield from fila.map(um, tarefas)


def _identidade(imagem: str) -> str:
    comando = ["docker", "image", "inspect", "--format", "{{.Id}}", imagem]
    return subprocess.run(  # noqa: S603
        comando, capture_output=True, text=True, check=True
    ).stdout.strip()


def _converter(opcoes: argparse.Namespace) -> None:
    pasta = opcoes.pasta / "conversao"
    imagens = {"conversor": opcoes.conversor, "desenhista": opcoes.desenhista}
    fixar_origem(pasta, {nome: _identidade(imagem) for nome, imagem in imagens.items()})
    real = ConversorEmConteiner(opcoes.conversor, desenhista=opcoes.desenhista)
    print(converter_corpus(opcoes.corpus, ConversorComMemoria(pasta, real), opcoes.simultaneas))


def converter_corpus(corpus: Path, conversor: ConversorComMemoria, simultaneas: int) -> str:
    """Para na primeira falha do ambiente, que não é resultado do documento.

    A conversão interrompida pode ser do documento ou da máquina carregada. Ela é repetida no fim,
    sozinha, e só a segunda vale.
    """
    manifesto = json.loads((corpus / "manifesto.json").read_text(encoding="utf-8"))

    def um(item: dict) -> str | None:
        """O código da recusa, se houver."""
        dados = (corpus / item["arquivo"]).read_bytes()
        tipo = recepcao.identificar_tipo(dados)
        if tipo not in recepcao.TIPOS_ACEITOS or tipo == "texto":
            return None
        try:
            conversor.converter(tipo, dados)
        except FalhaDeConversao as falha:
            if falha.codigo == "CONVERSOR_INDISPONIVEL":
                raise SystemExit(f"{item['arquivo']}: {falha.detalhe}") from None
            return falha.codigo
        return None

    itens = manifesto["documentos"]
    conversor.grava_interrompida = False
    with ThreadPoolExecutor(simultaneas) as fila:
        codigos = list(fila.map(um, itens))
    conversor.grava_interrompida = True
    codigos = [
        um(item) if codigo == INTERROMPIDA else codigo
        for item, codigo in zip(itens, codigos, strict=True)
    ]
    recusas = Counter(filter(None, codigos))
    resumo = ", ".join(f"{codigo} {n}" for codigo, n in sorted(recusas.items()))
    return f"{len(itens)} documentos. Conversões recusadas: {resumo or 'nenhuma'}"


def _rodar(opcoes: argparse.Namespace) -> None:
    provedor = ClienteOpenRouter(opcoes.modelo, opcoes.provedor, os.environ["OPENROUTER_API_KEY"])
    nome = "-".join([opcoes.modelo, opcoes.provedor, str(opcoes.repeticao)]).replace("/", "_")
    fixar_origem(opcoes.pasta / nome, provedor.corpo(Pedido("", "", {})))
    caixa = Caixa(opcoes.pasta / "gasto.jsonl", opcoes.teto)
    cliente = ClienteQueGrava(provedor, opcoes.pasta / nome, caixa, opcoes.preco)
    conversor = ConversorComMemoria(opcoes.pasta / "conversao")
    linhas = list(rodar(opcoes.corpus, cliente, conversor, opcoes.simultaneas))
    laudos = opcoes.pasta / "laudos" / opcoes.corpus.resolve().name
    laudos.mkdir(parents=True, exist_ok=True)
    with (laudos / f"{nome}.jsonl").open("w", encoding="utf-8") as arquivo:
        arquivo.writelines(json.dumps(linha) + "\n" for linha in linhas)
    falhas = sum("falha" in linha for linha in linhas)
    print(f"{len(linhas)} resultados, {falhas} sem laudo. Gasto somado: US$ {caixa.gasto:.4f}")


def main() -> None:
    analisador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    comandos = analisador.add_subparsers(required=True)
    converter = comandos.add_parser("converter")
    converter.set_defaults(funcao=_converter)
    rodada = comandos.add_parser("rodar")
    rodada.set_defaults(funcao=_rodar)
    for comando in (converter, rodada):
        comando.add_argument("corpus", type=Path)
        comando.add_argument("pasta", type=Path)
        comando.add_argument("--simultaneas", type=int, default=4)
    converter.add_argument("--conversor", required=True)
    converter.add_argument("--desenhista", required=True)
    rodada.add_argument("modelo")
    rodada.add_argument("provedor")
    rodada.add_argument("--teto", type=float, required=True)
    rodada.add_argument("--preco", type=float, nargs=2, required=True)
    rodada.add_argument("--repeticao", type=int, default=1)
    opcoes = analisador.parse_args()
    opcoes.pasta.mkdir(parents=True, exist_ok=True)
    opcoes.funcao(opcoes)


if __name__ == "__main__":
    main()
