"""O que é igual em todo cliente de provedor: o transporte, os limites, os erros e a chave.

Um pedido é uma chamada só: sem nova tentativa e sem seguir redirecionamento. Nenhum erro daqui traz
a chave nem o que o provedor escreveu.
"""

from __future__ import annotations

import http.client
import json
import ssl
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from collections.abc import Callable

from .modelo import Pedido, Resposta

TEMPO_LIMITE = 120
"""Segundos. A leitura inteira pode somar no máximo mais um desses, se o corpo vier aos poucos."""

MAXIMO_DA_RESPOSTA = 4 * 1024 * 1024

Transporte = Callable[[str, bytes, dict[str, str]], tuple[int, bytes]]
"""Recebe o endereço, o corpo e os cabeçalhos. Devolve o código HTTP e o corpo da resposta."""


class ErroDoProvedor(RuntimeError):
    """O pedido falhou antes de o modelo terminar. Traz só o código: a mensagem do provedor pode
    repetir trecho do documento. O ``motivo`` sai de uma lista do cliente, e nunca da resposta."""

    def __init__(self, codigo: object, motivo: str = "") -> None:
        texto = f"código {codigo}" if isinstance(codigo, int) else "sem código"
        super().__init__(f"{texto}, {motivo}" if motivo else texto)


class QuedaDeRede(ErroDoProvedor):
    """A resposta não chegou inteira. Traz só o nome do erro."""

    def __init__(self, erro: Exception) -> None:
        RuntimeError.__init__(self, type(erro).__name__)


class _SemRedirecionamento(urllib.request.HTTPRedirectHandler):
    """Seguir o redirecionamento levaria a chave a outro endereço."""

    def redirect_request(self, *_: object) -> None:
        return None


def enviar(endereco: str, corpo: bytes, cabecalhos: dict[str, str]) -> tuple[int, bytes]:
    tls = urllib.request.HTTPSHandler(context=ssl.create_default_context())
    abridor = urllib.request.build_opener(tls, _SemRedirecionamento)
    prazo = time.monotonic() + TEMPO_LIMITE
    pedido = urllib.request.Request(endereco, corpo, cabecalhos, method="POST")  # noqa: S310
    try:
        resposta = abridor.open(pedido, timeout=TEMPO_LIMITE)
    except urllib.error.HTTPError as erro:
        resposta = erro
    with resposta:
        return resposta.status, _ler_ate(resposta, prazo)


def _ler_ate(resposta: urllib.request.addinfourl, prazo: float) -> bytes:
    """O tempo limite do socket vale por leitura. Este vale para a soma delas."""
    recebido = bytearray()
    while len(recebido) <= MAXIMO_DA_RESPOSTA and (pedaco := resposta.read1(65_536)):
        recebido += pedaco
        if time.monotonic() > prazo:
            raise TimeoutError
    return bytes(recebido)


class ClienteDeProvedor(ABC):
    """Cada provedor diz o endereço, o corpo, os cabeçalhos e como se lê a resposta dele."""

    endereco: str

    def __init__(self, modelo: str, chave: str, transporte: Transporte = enviar) -> None:
        if not (modelo and chave):
            raise ValueError("modelo e chave são obrigatórios")
        if not chave.isascii() or not chave.isprintable() or " " in chave:
            # O erro que o cabeçalho inválido daria depois traz a chave inteira na mensagem
            raise ValueError("a chave tem espaço, quebra de linha ou caractere inválido")
        self._modelo = modelo
        self._chave = chave
        self._transporte = transporte

    @abstractmethod
    def corpo(self, pedido: Pedido) -> dict: ...

    def parametros(self) -> dict:
        """O pedido sem o documento e sem a chave, que é o que se congela."""
        return self.corpo(Pedido("", "", {}))

    def vezes_a_tabela(self, tokens_de_entrada: int) -> int:
        """Quantas vezes o preço de tabela custa um pedido com tantos tokens."""
        return 1

    @abstractmethod
    def _cabecalhos(self) -> dict[str, str]: ...

    @abstractmethod
    def _ler(self, codigo: int, dados: dict) -> Resposta:
        """Resposta em outra forma pode falhar como for: ``completar`` a troca por erro sem
        conteúdo."""

    def completar(self, pedido: Pedido) -> Resposta:
        corpo = json.dumps(self.corpo(pedido), ensure_ascii=True).encode("ascii")
        try:
            codigo, recebido = self._transporte(self.endereco, corpo, self._cabecalhos())
        except (OSError, http.client.HTTPException) as erro:
            raise QuedaDeRede(erro) from None
        if len(recebido) > MAXIMO_DA_RESPOSTA:
            raise ErroDoProvedor(codigo)
        try:
            return self._ler(codigo, json.loads(recebido))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
            # A causa fica de fora: a mensagem dela pode trazer conteúdo
            raise ErroDoProvedor(codigo) from None
