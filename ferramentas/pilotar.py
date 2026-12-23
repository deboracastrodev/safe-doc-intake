"""Roda o piloto pago: o corpus de medição em dois braços, por um modelo, com teto de gasto.

Uso: python ferramentas/pilotar.py converter CORPUS PASTA --conversor I --desenhista I
     python ferramentas/pilotar.py rodar CORPUS PASTA MODELO PROVEDOR --teto DOLARES
O piloto não entra no resultado da medição. Ele não roda no teste automático nem no CI.

``PASTA`` guarda a conversão e cada resposta do modelo. Rodar de novo só chama o que falta: refazer
a conta não gasta nada, e uma falha do provedor é repetida fora da pipe, como pede o protocolo. O
teto soma tudo o que ``PASTA`` já registra, de todos os modelos.

A chave vem de OPENROUTER_API_KEY e não é gravada.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date
from pathlib import Path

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

BRACOS = ("pipe", "linha_de_base")
RESERVA = 0.05
"""Dólares por chamada. A mais longa que a pipe aceita, com 200 mil caracteres, fica perto disto."""


class TetoAtingido(Exception):
    pass


class Caixa:
    """O gasto somado, em arquivo. Nenhuma chamada começa se o pior caso passar do teto."""

    def __init__(self, arquivo: Path, teto: float) -> None:
        self._arquivo = arquivo
        self._teto = teto
        self._trava = threading.Lock()
        linhas = arquivo.read_text(encoding="utf-8").splitlines() if arquivo.exists() else []
        self.gasto = sum(json.loads(linha)["custo"] for linha in linhas)
        self._reservado = 0.0

    def reservar(self) -> None:
        with self._trava:
            if self.gasto + self._reservado + RESERVA > self._teto:
                raise TetoAtingido
            self._reservado += RESERVA

    def lancar(self, custo: float, **dados) -> None:
        with self._trava:
            self._reservado -= RESERVA
            self.gasto += custo
            with self._arquivo.open("a", encoding="utf-8") as arquivo:
                arquivo.write(json.dumps({"custo": custo, **dados}, ensure_ascii=False) + "\n")


class ClienteQueGrava:
    """Usa a resposta já gravada. Sem ela, chama o provedor, lança o custo e grava."""

    def __init__(self, cliente: Cliente, pasta: Path, caixa: Caixa) -> None:
        self._cliente = cliente
        self._pasta = pasta
        self._caixa = caixa
        self._gravadas = ClienteGravado(pasta)
        self._trava = threading.Lock()
        self._em_curso: dict[str, threading.Lock] = {}
        pasta.mkdir(parents=True, exist_ok=True)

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
        self._caixa.reservar()
        inicio = time.monotonic()
        dados = {"pasta": self._pasta.name, "pedido": impressao}
        try:
            resposta = self._cliente.completar(pedido)
        except BaseException as erro:
            # Pode ter sido cobrada: sem o custo declarado, vale o pior caso
            self._caixa.lancar(RESERVA, **dados, falha=f"{type(erro).__name__}: {erro}")
            raise
        segundos = round(time.monotonic() - inicio, 2)
        self._caixa.lancar(resposta.custo, **dados, segundos=segundos)
        gravada = json.dumps({"resposta": asdict(resposta)}, ensure_ascii=False)
        (self._pasta / f"{impressao}.json").write_text(gravada, encoding="utf-8")
        return resposta


class ConversorComMemoria:
    """Converte uma vez. Os dois braços e todos os modelos leem a mesma conversão."""

    def __init__(self, pasta: Path, conversor: Conversor | None = None) -> None:
        self._pasta = pasta
        self._conversor = conversor
        pasta.mkdir(parents=True, exist_ok=True)

    def converter(self, tipo: str, dados: bytes) -> Convertido:
        arquivo = self._pasta / f"{hashlib.sha256(dados).hexdigest()}.json"
        if not arquivo.exists():
            if self._conversor is None:
                raise LookupError("documento sem conversão gravada: rode `converter` antes")
            arquivo.write_text(json.dumps(self._rodar(tipo, dados)), encoding="utf-8")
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
            return {"falha": [falha.codigo, falha.detalhe]}
        return {
            "paginas": [asdict(pagina) for pagina in convertido.paginas],
            "campos": list(convertido.campos),
            "inventario": dict(convertido.inventario),
            "texto_do_arquivo": convertido.texto_do_arquivo,
            "versao": convertido.versao,
        }


def _da_linha_de_base(dados: bytes, cliente: Cliente, conversor: Conversor) -> dict:
    """Mesma forma do laudo no que a comparação usa. Este braço não marca campo."""
    tipo = recepcao.identificar_tipo(dados)
    try:
        texto = tipo == "texto"
        convertido = conversao.de_texto(dados) if texto else conversor.converter(tipo, dados)
        registro = LinhaDeBaseIngenua(cliente).extrair(texto_da_linha_de_base(convertido))
    except (FalhaDeConversao, FalhaDeExtracao) as falha:
        motivos = [{"codigo": falha.codigo}]
        return {
            "veredito": "rejeitado",
            "motivos": motivos,
            "registro": None,
            "campos_suspeitos": [],
        }
    return {"veredito": "aceito", "motivos": [], "registro": registro, "campos_suspeitos": []}


class _Atento:
    """Deixa passar o que a pipe transformaria em rejeição: o teto e a falha do provedor."""

    def __init__(self, cliente: Cliente) -> None:
        self._cliente = cliente
        self.erro: Exception | None = None

    def completar(self, pedido: Pedido) -> Resposta:
        try:
            return self._cliente.completar(pedido)
        except Exception as erro:
            self.erro = erro
            raise


def rodar_documento(
    dados: bytes, braco: str, cliente: Cliente, conversor: Conversor, hoje: date
) -> dict:
    atento = _Atento(cliente)
    if braco == "pipe":
        extrator = ExtratorComModelo(atento)
        saida = processar(dados, extrator=extrator, conversor=conversor, hoje=hoje)
        if atento.erro:
            raise atento.erro
        return saida
    return _da_linha_de_base(dados, atento, conversor)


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
            return {**linha, "saida": rodar_documento(dados, braco, cliente, conversor, hoje)}
        except Exception as erro:
            return {**linha, "falha": f"{type(erro).__name__}: {erro}"}

    tarefas = [(item, braco) for item in manifesto["documentos"] for braco in BRACOS]
    with ThreadPoolExecutor(simultaneas) as fila:
        yield from fila.map(um, tarefas)


def _converter(opcoes: argparse.Namespace) -> None:
    real = ConversorEmConteiner(opcoes.conversor, desenhista=opcoes.desenhista)
    conversor = ConversorComMemoria(opcoes.pasta / "conversao", real)
    manifesto = json.loads((opcoes.corpus / "manifesto.json").read_text(encoding="utf-8"))

    def um(item: dict) -> str | None:
        dados = (opcoes.corpus / item["arquivo"]).read_bytes()
        tipo = recepcao.identificar_tipo(dados)
        if tipo not in recepcao.TIPOS_ACEITOS or tipo == "texto":
            return None
        try:
            conversor.converter(tipo, dados)
        except FalhaDeConversao as falha:
            return falha.codigo
        return None

    with ThreadPoolExecutor(opcoes.simultaneas) as fila:
        falhas = [codigo for codigo in fila.map(um, manifesto["documentos"]) if codigo]
    print(f"{len(manifesto['documentos'])} documentos. Conversões recusadas: {len(falhas)}")


def _rodar(opcoes: argparse.Namespace) -> None:
    caixa = Caixa(opcoes.pasta / "gasto.jsonl", opcoes.teto)
    chave = os.environ["OPENROUTER_API_KEY"]
    nome = f"{opcoes.modelo.replace('/', '_')}-{opcoes.repeticao}"
    provedor = ClienteOpenRouter(opcoes.modelo, opcoes.provedor, chave)
    cliente = ClienteQueGrava(provedor, opcoes.pasta / nome, caixa)
    conversor = ConversorComMemoria(opcoes.pasta / "conversao")
    linhas = list(rodar(opcoes.corpus, cliente, conversor, opcoes.simultaneas))
    with (opcoes.pasta / f"{nome}.jsonl").open("w", encoding="utf-8") as arquivo:
        arquivo.writelines(json.dumps(linha, ensure_ascii=False) + "\n" for linha in linhas)
    falhas = sum("falha" in linha for linha in linhas)
    print(f"{len(linhas)} resultados, {falhas} falhas. Gasto somado: US$ {caixa.gasto:.4f}")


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
    rodada.add_argument("--repeticao", type=int, default=1)
    opcoes = analisador.parse_args()
    opcoes.pasta.mkdir(parents=True, exist_ok=True)
    opcoes.funcao(opcoes)


if __name__ == "__main__":
    main()
