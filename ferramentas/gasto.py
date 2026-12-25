"""O gasto com o modelo: o teto, a resposta que se grava e a conta do que foi cobrado.

Usado pelo piloto e pela medição. Uma pasta guarda cada resposta e o ``gasto.jsonl``, com tudo o que
já se gastou nela, de todos os modelos. Pedido igual é cobrado uma vez.
"""

from __future__ import annotations

import fcntl
import json
import math
import statistics
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict
from pathlib import Path

from safe_doc_intake.modelo import (
    Cliente,
    ClienteGravado,
    Pedido,
    Resposta,
    RespostaNaoGravada,
    montar_pedido,
)
from safe_doc_intake.provedor import ErroDoProvedor

TOKENS_DO_PROVEDOR = 2_000
"""Folga para o que o provedor acrescenta ao pedido, como a explicação do esquema."""


QUEDAS_SEGUIDAS = 10
"""A chamada sem resposta conta pelo pior caso: um provedor fora do ar gastaria o teto sozinho."""

ESPERAS = (10, 60, 300)
"""Segundos antes de cada sondagem do provedor que parou de responder."""

SONDA = montar_pedido("Nome: Ana Lima")


class RodadaInterrompida(Exception):
    """Depois dela nenhuma chamada começa, de modelo nenhum."""


class TetoAtingido(RodadaInterrompida):
    pass


class ProvedorForaDoAr(Exception):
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


def nome_da_rodada(modelo: str, provedor: str, repeticao: int) -> str:
    """O da pasta das respostas e o do arquivo dos laudos. A repetição vem no fim.

    Sem intermediário o provedor é vazio, e ``direto`` fica no lugar dele.
    """
    return "-".join([modelo, provedor or "direto", str(repeticao)]).replace("/", "_")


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
        self.gasto = math.fsum(chamada["valor"] for chamada in self._ler(arquivo))
        self._parada: RodadaInterrompida | None = None

    def _ler(self, arquivo: Path) -> Iterator[dict]:
        """Um registro cortado, por disco cheio ou queda da máquina, pede conserto à mão: sem ele o
        gasto não se conhece."""
        self._arquivo.seek(0)
        for numero, linha in enumerate(self._arquivo, 1):
            try:
                if not linha.endswith("\n"):
                    raise ValueError
                yield json.loads(linha)
            except ValueError:
                self.fechar()
                raise SystemExit(f"{arquivo}, linha {numero}: registro cortado") from None

    def fechar(self) -> None:
        self._arquivo.close()

    def __enter__(self) -> Caixa:
        return self

    def __exit__(self, *_: object) -> None:
        self.fechar()

    def _somar(self, valor: float, dados: dict) -> None:
        self.gasto += valor
        self._arquivo.write(json.dumps({"valor": valor, **dados}) + "\n")
        self._arquivo.flush()

    def conferir(self) -> None:
        with self._trava:
            if self._parada:
                raise self._parada

    def parar(self, motivo: RodadaInterrompida) -> None:
        with self._trava:
            self._parada = self._parada or motivo

    def reservar(self, pior_caso: float, **dados) -> None:
        """Recusada uma, recusa todas: uma chamada menor ainda caberia, e escolheria o que entra."""
        with self._trava:
            if self.gasto + pior_caso > self._teto:
                motivo = TetoAtingido("a próxima chamada pode passar dele")
                self._parada = self._parada or motivo
            if self._parada:
                raise self._parada
            self._somar(pior_caso, dados)

    def acertar(self, pior_caso: float, custo: float | None, **dados) -> None:
        """Sem custo declarado, vale o pior caso."""
        with self._trava:
            cobrado = pior_caso if custo is None else custo
            if cobrado > pior_caso:
                motivo = "uma chamada custou mais que o pior caso: confira o preço"
                self._parada = TetoAtingido(motivo)
            self._somar(cobrado - pior_caso, {"custo": custo, **dados})


class Disjuntor:
    """Separa o provedor fora do ar do pedido que sempre falha. É um por modelo.

    Depois de muitas chamadas seguidas sem resposta, espera e manda um pedido fixo. Se ele é
    respondido, o problema era dos documentos, e a rodada segue.
    """

    def __init__(self) -> None:
        self._seguidas = 0
        self._fora_do_ar = False
        self._trava = threading.Lock()

    def conferir(self, sondar: Callable[[], object]) -> None:
        with self._trava:
            if self._seguidas < QUEDAS_SEGUIDAS:
                return
            if not self._fora_do_ar:
                self._fora_do_ar = not any(self._respondeu(sondar, s) for s in ESPERAS)
            if self._fora_do_ar:
                raise ProvedorForaDoAr(f"{self._seguidas} chamadas seguidas sem resposta")
            self._seguidas = 0

    @staticmethod
    def _respondeu(sondar: Callable[[], object], espera: int) -> bool:
        time.sleep(espera)
        try:
            sondar()
        except RodadaInterrompida:
            raise
        except Exception:
            return False
        return True

    def anotar(self, *, respondeu: bool) -> None:
        with self._trava:
            self._seguidas = 0 if respondeu else self._seguidas + 1


class ClienteQueGrava:
    """Usa a resposta já gravada. Sem ela, chama o provedor, lança o custo e grava.

    O pedido sem resposta também é lembrado, até ``esquecer_falhas``. Sem isso ele ganharia uma
    tentativa por documento com o mesmo texto, e o braço em que mais documentos dividem o texto
    perderia menos.

    ``vezes_a_tabela`` é a do cliente. Sem ela, todo pedido custa no máximo o preço de tabela.
    """

    def __init__(
        self,
        cliente: Cliente,
        pasta: Path,
        caixa: Caixa,
        preco: tuple[float, float],
        disjuntor: Disjuntor | None = None,
        vezes_a_tabela: Callable[[int], int] = lambda _: 1,
    ) -> None:
        self._cliente = cliente
        self._pasta = pasta
        self._caixa = caixa
        self._entrada, self._saida = (por_milhao / 1_000_000 for por_milhao in preco)
        self._gravadas = ClienteGravado(pasta)
        self._trava = threading.Lock()
        self._em_curso: dict[str, threading.Lock] = {}
        self._sem_resposta: dict[str, ErroDoProvedor] = {}
        self._disjuntor = disjuntor or Disjuntor()
        self._vezes_a_tabela = vezes_a_tabela
        pasta.mkdir(parents=True, exist_ok=True)

    def pior_caso(self, pedido: Pedido) -> float:
        """Um token tem pelo menos um byte, e a saída não passa do limite pedido."""
        texto = pedido.sistema + pedido.mensagem + json.dumps(pedido.esquema)
        entrada = len(texto.encode("utf-8", "surrogatepass")) + TOKENS_DO_PROVEDOR
        tabela = entrada * self._entrada + pedido.max_tokens_de_saida * self._saida
        return tabela * self._vezes_a_tabela(entrada)

    def completar(self, pedido: Pedido) -> Resposta:
        impressao = pedido.impressao()
        with self._trava:
            em_curso = self._em_curso.setdefault(impressao, threading.Lock())
        with em_curso:  # dois documentos com o mesmo texto visível fazem uma chamada só
            try:
                return self._gravadas.completar(pedido)
            except RespostaNaoGravada:
                if impressao in self._sem_resposta:
                    raise self._sem_resposta[impressao] from None
                return self._chamar(pedido, impressao)

    def esquecer_falhas(self) -> None:
        self._sem_resposta.clear()

    def _chamar(self, pedido: Pedido, impressao: str) -> Resposta:
        self._caixa.conferir()  # antes do disjuntor, que esperaria para sondar sem poder gastar
        self._disjuntor.conferir(lambda: self._cobrar(SONDA, SONDA.impressao()))
        try:
            resposta = self._cobrar(pedido, impressao)
        except RodadaInterrompida:
            raise
        except BaseException as erro:
            if isinstance(erro, ErroDoProvedor):
                self._sem_resposta[impressao] = erro
            self._disjuntor.anotar(respondeu=False)
            raise
        # Antes do disjuntor, que pode estar esperando para sondar: a resposta já foi paga
        gravar(self._pasta / f"{impressao}.json", {"resposta": asdict(resposta)})
        self._disjuntor.anotar(respondeu=True)
        return resposta

    def _cobrar(self, pedido: Pedido, impressao: str) -> Resposta:
        pior_caso = self.pior_caso(pedido)
        dados = {"pasta": self._pasta.name, "pedido": impressao}
        self._caixa.reservar(pior_caso, **dados)
        inicio = time.monotonic()
        try:
            resposta = self._cliente.completar(pedido)
        except BaseException as erro:
            self._caixa.acertar(pior_caso, None, **dados, falha=descrever(erro))
            raise
        dados["segundos"] = round(time.monotonic() - inicio, 2)
        for campo in ("modelo", "provedor", "tokens_de_entrada", "tokens_de_saida"):
            dados[campo] = getattr(resposta, campo)
        self._caixa.acertar(pior_caso, resposta.custo, **dados)
        return resposta


def custo_e_tempo(
    registro: list[dict], pasta: str, linhas: list[dict], preco: tuple[float, float] | None = None
) -> dict:
    """De um braço de uma rodada, com o custo que o provedor declarou ou que o cliente calculou.

    Pedido igual é cobrado uma vez, e em ``por documento`` cada um leva o da chamada que o atendeu.
    Com o ``preco`` de tabela, sai também quanto ele daria pelos tokens.
    """
    feitas = {
        chamada["pedido"]: chamada
        for chamada in registro
        if chamada.get("pasta") == pasta and "segundos" in chamada  # só a que teve resposta
    }
    dos_documentos = [feitas[a["pedido"]] for a in linhas if a.get("pedido") in feitas]
    if not dos_documentos:
        return {"chamadas": 0}
    chamadas = [feitas[pedido] for pedido in {chamada["pedido"] for chamada in dos_documentos}]
    segundos = [chamada["segundos"] for chamada in chamadas]
    custos = [chamada["custo"] for chamada in chamadas if chamada["custo"] is not None]
    por_documento = {
        nome: round(statistics.fmean(valores), 7)
        for nome, campo in _POR_DOCUMENTO.items()
        # O piloto não gravava os tokens, e o provedor pode não declarar o custo
        if (valores := [c[campo] for c in dos_documentos if c.get(campo) is not None])
    }
    if preco and "tokens de saída" in por_documento:
        tokens = (por_documento["tokens de entrada"], por_documento["tokens de saída"])
        pela_tabela = sum(n * valor for n, valor in zip(tokens, preco, strict=True))
        por_documento["dólares, pela tabela"] = round(pela_tabela / 1_000_000, 7)
    return {
        "chamadas": len(chamadas),
        "sem custo declarado": len(chamadas) - len(custos),
        "dólares": round(math.fsum(custos), 6),
        "segundos, mediana": statistics.median(segundos),
        "segundos, máximo": max(segundos),
        "por documento": por_documento,
    }


_POR_DOCUMENTO = {
    "dólares": "custo",
    "tokens de entrada": "tokens_de_entrada",
    "tokens de saída": "tokens_de_saida",
    "segundos": "segundos",
}


def descrever(erro: BaseException) -> str:
    return f"{type(erro).__name__}: {erro}"
