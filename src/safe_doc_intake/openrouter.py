"""Cliente do OpenRouter para o extrator com modelo (decisão 0006).

O OpenRouter é um intermediário: o mesmo modelo é servido por vários provedores, com recursos e
retenção diferentes. Por isso o pedido fixa um provedor e recusa troca. Sem nova tentativa.

Nenhum teste chama este endereço. A pipe e a linha de comando ainda não o usam sozinhas.
"""

from __future__ import annotations

import http.client
import json
import ssl
from collections.abc import Callable

from .modelo import Parada, Pedido, Resposta

ENDERECO = "openrouter.ai"
CAMINHO = "/api/v1/chat/completions"
TEMPO_LIMITE = 120
MAXIMO_DA_RESPOSTA = 4 * 1024 * 1024

Transporte = Callable[[bytes, dict[str, str]], tuple[int, bytes]]
"""Recebe o corpo e os cabeçalhos. Devolve o código HTTP e o corpo da resposta."""


class ErroDoProvedor(RuntimeError):
    """O pedido falhou antes de o modelo terminar. Traz só o código: a mensagem do provedor pode
    repetir trecho do documento."""

    def __init__(self, codigo: object) -> None:
        super().__init__(f"código {codigo}" if isinstance(codigo, int) else "sem código")


_PARADAS = {
    "stop": Parada.COMPLETA,
    "length": Parada.LIMITE_DE_TOKENS,
    "content_filter": Parada.RECUSA,
}


def _enviar(corpo: bytes, cabecalhos: dict[str, str]) -> tuple[int, bytes]:
    """Não segue redirecionamento, que levaria a chave a outro endereço."""
    conexao = http.client.HTTPSConnection(
        ENDERECO, timeout=TEMPO_LIMITE, context=ssl.create_default_context()
    )
    try:
        conexao.request("POST", CAMINHO, corpo, cabecalhos)
        resposta = conexao.getresponse()
        return resposta.status, resposta.read(MAXIMO_DA_RESPOSTA + 1)
    finally:
        conexao.close()


class ClienteOpenRouter:
    def __init__(
        self, modelo: str, provedor: str, chave: str, transporte: Transporte = _enviar
    ) -> None:
        if not (modelo and provedor and chave):
            raise ValueError("modelo, provedor e chave são obrigatórios")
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
        }

    def completar(self, pedido: Pedido) -> Resposta:
        cabecalhos = {
            "Authorization": f"Bearer {self._chave}",
            "Content-Type": "application/json",
        }
        corpo = json.dumps(self.corpo(pedido), ensure_ascii=True).encode("ascii")
        codigo, recebido = self._transporte(corpo, cabecalhos)
        if codigo != 200:
            raise ErroDoProvedor(codigo)
        if len(recebido) > MAXIMO_DA_RESPOSTA:
            raise ErroDoProvedor(None)
        try:
            return _ler(json.loads(recebido))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
            # A causa fica de fora: a mensagem dela pode trazer conteúdo
            raise ErroDoProvedor(None) from None


def _ler(dados: dict) -> Resposta:
    escolha = dados["choices"][0] if "error" not in dados else {}
    # Um erro durante a geração chega com HTTP 200
    erro = dados.get("error") or escolha.get("error")
    if erro or escolha.get("finish_reason") == "error":
        raise ErroDoProvedor((erro or {}).get("code"))
    mensagem, uso = escolha["message"], dados["usage"]
    recusou = mensagem.get("refusal") or escolha.get("native_finish_reason") == "refusal"
    parada = _PARADAS.get(escolha["finish_reason"], Parada.OUTRA)
    return Resposta(
        texto=mensagem.get("content") or "",
        parada=Parada.RECUSA if recusou else parada,
        modelo=dados["model"],
        tokens_de_entrada=uso["prompt_tokens"],
        tokens_de_saida=uso["completion_tokens"],
    )
