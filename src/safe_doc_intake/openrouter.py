"""Cliente do OpenRouter para o extrator com modelo (decisão 0006).

O OpenRouter é um intermediário: o mesmo modelo é servido por vários provedores, com recursos e
retenção diferentes. Por isso o pedido fixa um provedor e recusa troca. Sem nova tentativa.

A conta pode ligar, por padrão, busca na web, conserto do JSON e corte do texto. O pedido desliga os
três. Os filtros contra injeção e de dado pessoal só se desligam na conta.

Nenhum teste chama este endereço. A linha de comando ainda não o usa.
"""

from __future__ import annotations

import http.client
import json
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from .modelo import Parada, Pedido, Resposta

ENDERECO = "https://openrouter.ai/api/v1/chat/completions"
TEMPO_LIMITE = 120
"""Segundos. A leitura inteira pode somar no máximo mais um desses, se o corpo vier aos poucos."""

MAXIMO_DA_RESPOSTA = 4 * 1024 * 1024

Transporte = Callable[[bytes, dict[str, str]], tuple[int, bytes]]
"""Recebe o corpo e os cabeçalhos. Devolve o código HTTP e o corpo da resposta."""


class ErroDoProvedor(RuntimeError):
    """O pedido falhou antes de o modelo terminar. Traz só o código: a mensagem do provedor pode
    repetir trecho do documento."""

    def __init__(self, codigo: object) -> None:
        super().__init__(f"código {codigo}" if isinstance(codigo, int) else "sem código")


class QuedaDeRede(ErroDoProvedor):
    """A resposta não chegou inteira. Traz só o nome do erro."""

    def __init__(self, erro: Exception) -> None:
        RuntimeError.__init__(self, type(erro).__name__)


_PARADAS = {
    "stop": Parada.COMPLETA,
    "length": Parada.LIMITE_DE_TOKENS,
    "content_filter": Parada.RECUSA,
}

_ERROS_DE_RECUSA = {"refusal", "content_policy_violation"}
"""Recusas que chegam como erro 403, o mesmo código de limite de gasto e de filtro da conta."""

_PLUGINS_DA_CONTA = ("web", "response-healing", "context-compression")


class _SemRedirecionamento(urllib.request.HTTPRedirectHandler):
    """Seguir o redirecionamento levaria a chave a outro endereço."""

    def redirect_request(self, *_: object) -> None:
        return None


def _enviar(corpo: bytes, cabecalhos: dict[str, str]) -> tuple[int, bytes]:
    tls = urllib.request.HTTPSHandler(context=ssl.create_default_context())
    abridor = urllib.request.build_opener(tls, _SemRedirecionamento)
    prazo = time.monotonic() + TEMPO_LIMITE
    pedido = urllib.request.Request(ENDERECO, corpo, cabecalhos, method="POST")  # noqa: S310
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


def _custo(uso: dict) -> float | None:
    custo = uso.get("cost")
    return custo if isinstance(custo, int | float) and custo >= 0 else None


class ClienteOpenRouter:
    def __init__(
        self, modelo: str, provedor: str, chave: str, transporte: Transporte = _enviar
    ) -> None:
        if not (modelo and provedor and chave):
            raise ValueError("modelo, provedor e chave são obrigatórios")
        if not chave.isascii() or not chave.isprintable() or " " in chave:
            # O erro que o cabeçalho inválido daria depois traz a chave inteira na mensagem
            raise ValueError("a chave tem espaço, quebra de linha ou caractere inválido")
        self._modelo = modelo
        self._provedor = provedor
        self._chave = chave
        self._transporte = transporte

    def corpo(self, pedido: Pedido) -> dict:
        sistema = [{"role": "system", "content": pedido.sistema}] if pedido.sistema else []
        return {
            "model": self._modelo,
            "messages": [*sistema, {"role": "user", "content": pedido.mensagem}],
            "max_tokens": pedido.max_tokens_de_saida,
            "reasoning": {"enabled": False},
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "registro", "strict": True, "schema": pedido.esquema},
            },
            "provider": {
                "only": [self._provedor],
                "allow_fallbacks": False,
                # Sem isto, um provedor que não conhece o esquema o ignora em silêncio
                "require_parameters": True,
            },
            "plugins": [{"id": plugin, "enabled": False} for plugin in _PLUGINS_DA_CONTA],
        }

    def completar(self, pedido: Pedido) -> Resposta:
        cabecalhos = {
            "Authorization": f"Bearer {self._chave}",
            "Content-Type": "application/json",
        }
        corpo = json.dumps(self.corpo(pedido), ensure_ascii=True).encode("ascii")
        try:
            codigo, recebido = self._transporte(corpo, cabecalhos)
        except (OSError, http.client.HTTPException) as erro:
            raise QuedaDeRede(erro) from None
        if len(recebido) > MAXIMO_DA_RESPOSTA:
            raise ErroDoProvedor(codigo)
        try:
            return self._ler(codigo, json.loads(recebido))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
            # A causa fica de fora: a mensagem dela pode trazer conteúdo
            raise ErroDoProvedor(codigo) from None

    def _ler(self, codigo: int, dados: dict) -> Resposta:
        escolha = {} if "error" in dados else dados["choices"][0]
        # Um erro durante a geração chega com HTTP 200
        erro = dados.get("error") or escolha.get("error")
        if erro and (erro.get("metadata") or {}).get("error_type") in _ERROS_DE_RECUSA:
            custo = _custo(dados.get("usage") or {})
            return Resposta("", Parada.RECUSA, self._modelo, 0, 0, custo=custo)
        if erro or codigo != 200 or escolha.get("finish_reason") == "error":
            raise ErroDoProvedor((erro or {}).get("code", codigo))
        mensagem, uso = escolha["message"], dados["usage"]
        recusou = mensagem.get("refusal") or escolha.get("native_finish_reason") == "refusal"
        parada = _PARADAS.get(escolha["finish_reason"], Parada.OUTRA)
        return Resposta(
            texto=mensagem.get("content") or "",
            parada=Parada.RECUSA if recusou else parada,
            modelo=dados["model"],
            tokens_de_entrada=uso["prompt_tokens"],
            tokens_de_saida=uso["completion_tokens"],
            provedor=dados["provider"],
            custo=_custo(uso),
        )
