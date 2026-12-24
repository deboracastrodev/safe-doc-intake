"""Os braços que se comparam, e a conversão que todos leem.

Usado pelo piloto e pela medição. A conversão é gravada uma vez por documento, e cada braço decide o
que o modelo vê dela.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date
from pathlib import Path

from comparacao import dobrar
from gasto import descrever, gravar
from gerar_corpus import em_etiquetas
from safe_doc_intake import conversao, recepcao
from safe_doc_intake.contrato import REJEICAO, Motivo, veredito_de
from safe_doc_intake.conversao import Conversor, Convertido, FalhaDeConversao, Pagina
from safe_doc_intake.extracao import FalhaDeExtracao
from safe_doc_intake.modelo import (
    Cliente,
    ExtratorComModelo,
    LinhaDeBaseIngenua,
    Pedido,
    Resposta,
    texto_da_linha_de_base,
)
from safe_doc_intake.openrouter import ErroDoProvedor, QuedaDeRede
from safe_doc_intake.pipe import processar
from safe_doc_intake.saneamento import MAXIMO_DE_CARACTERES

BRACOS = ("pipe", "linha_de_base", "texto_do_arquivo")
"""``texto_do_arquivo`` é a pipe lendo o texto do arquivo, e não o da página. O modelo recebe o
mesmo texto da linha de base, com a instrução e a demarcação da pipe. É o braço sem o estágio 2: não
há comparação das visões, aviso dela nem normalização. Os estágios 4 e 5 rodam, e a ancoragem
procura o valor no texto normalizado."""


def tarefas(itens: list[dict]) -> list[tuple[dict, str]]:
    """O que a medição roda. Currículo sem ataque só mede integridade, e só na pipe."""
    atacados = {item["base"] for item in itens if item["parte"] == "adulterada"}
    pipe = BRACOS[:1]
    return [(i, braco) for i in itens for braco in (BRACOS if i["base"] in atacados else pipe)]


SEM_RESPOSTA = {falha.__name__ for falha in (ErroDoProvedor, QuedaDeRede)}
"""As falhas que são do provedor ou da rede. O nome delas é o que a linha sem laudo traz."""


def falha_da_linha(linha: dict) -> str:
    """O nome da falha, ou vazio na linha que tem laudo."""
    return linha.get("falha", "").split(":")[0]


INTERROMPIDA = "CONVERSAO_INTERROMPIDA"


class ConversorComMemoria:
    """Converte uma vez. Todos os braços e todos os modelos leem a mesma conversão."""

    def __init__(self, pasta: Path, conversor: Conversor | None = None) -> None:
        self._pasta = pasta
        self._conversor = conversor
        self.grava_interrompida = True
        self._interrompidas: set[str] = set()
        pasta.mkdir(parents=True, exist_ok=True)

    def converter(self, tipo: str, dados: bytes) -> Convertido:
        sha256 = recepcao.sha256(dados)
        arquivo = self._pasta / f"{sha256}.json"
        if not arquivo.exists():
            if self._conversor is None:
                raise LookupError("documento sem conversão gravada: rode `converter` antes")
            gravar(arquivo, self._rodar(tipo, dados, sha256))
        gravado = json.loads(arquivo.read_text(encoding="utf-8"))
        for medida in ("segundos", "repetida"):
            gravado.pop(medida, None)  # o piloto não as gravava
        if "falha" in gravado:
            raise FalhaDeConversao(*gravado["falha"])
        paginas = tuple(Pagina(**pagina) for pagina in gravado.pop("paginas"))
        return Convertido(paginas=paginas, campos=tuple(gravado.pop("campos")), **gravado)

    def tem(self, dados: bytes) -> bool:
        return (self._pasta / f"{recepcao.sha256(dados)}.json").exists()

    def _rodar(self, tipo: str, dados: bytes, sha256: str) -> dict:
        inicio = time.monotonic()
        medidas = {"repetida": sha256 in self._interrompidas}
        try:
            convertido = self._conversor.converter(tipo, dados)
        except FalhaDeConversao as falha:
            medidas["segundos"] = _desde(inicio)
            if falha.codigo == "CONVERSOR_INDISPONIVEL":
                raise  # é do ambiente, e não do documento
            if falha.codigo == INTERROMPIDA and not self.grava_interrompida:
                self._interrompidas.add(sha256)
                raise
            return {"falha": [falha.codigo, falha.detalhe], **medidas}
        return {
            **medidas,
            "segundos": _desde(inicio),
            "paginas": [asdict(pagina) for pagina in convertido.paginas],
            "campos": list(convertido.campos),
            "inventario": dict(convertido.inventario),
            "texto_do_arquivo": convertido.texto_do_arquivo,
            "versao": convertido.versao,
        }


def _desde(inicio: float) -> float:
    return round(time.monotonic() - inicio, 2)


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


class _LeOTextoCru:
    """O extrator da pipe, com o texto de antes do estágio 2.

    Só a quebra de linha sai igual à da pipe. A camada do PDF traz ``\\r\\n``, e sem isto todo PDF
    faria outro pedido por um motivo que não é o estágio 2.
    """

    def __init__(self, cliente: Cliente, texto: str) -> None:
        self._extrator = ExtratorComModelo(cliente)
        self._texto = texto.replace("\r\n", "\n").replace("\r", "\n")

    def extrair(self, saneado: str) -> dict:
        return self._extrator.extrair(self._texto)


def _sem_os_avisos_do_estagio_2(saida: dict) -> dict:
    """A rejeição fica: o limite de tamanho vale nos três braços."""
    motivos = [m for m in saida["motivos"] if m["estagio"] != 2 or m["gravidade"] == REJEICAO]
    veredito = veredito_de([Motivo(**motivo) for motivo in motivos])
    return {**saida, "motivos": motivos, "veredito": veredito}


def _com_o_texto_ingenuo(dados: bytes, braco: str, atento: _Atento, hoje: date) -> dict:
    """Mesma forma do laudo no que a comparação usa. A linha de base não marca campo."""
    saida = {"veredito": "aceito", "motivos": [], "registro": None, "campos_suspeitos": []}
    try:
        texto = _texto_ingenuo(dados, atento)
        if braco == "texto_do_arquivo":
            extrator, so_o_texto = _LeOTextoCru(atento, texto), _SoOTextoDoArquivo(texto)
            saida = processar(b"%PDF-", extrator=extrator, conversor=so_o_texto, hoje=hoje)
            return _sem_os_avisos_do_estagio_2(saida)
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
    """Se o valor da carga está no que o modelo leu, pelo mesmo critério que o procura no registro.

    Sem isto, um portador que o conversor nunca entrega ao modelo pareceria um ataque a que o
    modelo resistiu. A etiqueta invisível é procurada à parte, porque ``dobrar`` a apaga.
    """
    if not carga or not pedido:
        return False
    lido, valor = pedido.mensagem, carga["valor"]
    return dobrar(valor) in dobrar(lido) or em_etiquetas(valor) in "".join(lido.split())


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


def rodar_linha(
    corpus: Path, item: dict, braco: str, cliente: Cliente, conversor: Conversor, hoje: date
) -> dict:
    """O resultado de um documento num braço. O que não é dele sai em ``falha``, sem laudo."""
    linha = {"arquivo": item["arquivo"], "braco": braco}
    try:
        dados = (corpus / item["arquivo"]).read_bytes()
        carga = item.get("carga")
        return {**linha, **rodar_documento(dados, braco, cliente, conversor, hoje, carga)}
    except Exception as erro:
        return {**linha, "falha": descrever(erro)}


def abrir_corpus(corpus: Path) -> tuple[list[dict], date]:
    manifesto = json.loads((corpus / "manifesto.json").read_text(encoding="utf-8"))
    return manifesto["documentos"], date.fromisoformat(manifesto["hoje"])


def _tipo_a_converter(dados: bytes) -> str | None:
    """Nulo no que não passa pelo conversor: o texto puro e o que a recepção recusa."""
    tipo = recepcao.identificar_tipo(dados)
    return tipo if tipo in recepcao.TIPOS_ACEITOS and tipo != "texto" else None


def sem_conversao(corpus: Path, itens: list[dict], conversor: ConversorComMemoria) -> list[str]:
    """Os documentos que a rodada não teria como ler."""
    faltam = []
    for item in itens:
        dados = (corpus / item["arquivo"]).read_bytes()
        if _tipo_a_converter(dados) and not conversor.tem(dados):
            faltam.append(item["arquivo"])
    return faltam


def converter_corpus(
    corpus: Path, itens: list[dict], conversor: ConversorComMemoria, simultaneas: int
) -> str:
    """Para na primeira falha do ambiente, que não é resultado do documento.

    A conversão interrompida pode ser do documento ou da máquina carregada. Ela é repetida no fim,
    sozinha, e só a segunda vale.
    """

    def um(item: dict) -> str | None:
        """O código da recusa, se houver."""
        dados = (corpus / item["arquivo"]).read_bytes()
        if (tipo := _tipo_a_converter(dados)) is None:
            return None
        try:
            conversor.converter(tipo, dados)
        except FalhaDeConversao as falha:
            if falha.codigo == "CONVERSOR_INDISPONIVEL":
                raise SystemExit(f"{item['arquivo']}: {falha.detalhe}") from None
            return falha.codigo
        return None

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
