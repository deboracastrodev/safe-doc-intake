"""Cliente do OpenRouter para o extrator com modelo (decisão 0006).

O OpenRouter é um intermediário: o mesmo modelo é servido por vários provedores, com recursos e
retenção diferentes. Por isso o pedido fixa um provedor e recusa troca. Sem nova tentativa.

A conta pode ligar, por padrão, busca na web, conserto do JSON e corte do texto. O pedido desliga os
três. Os filtros contra injeção e de dado pessoal só se desligam na conta.

Nenhum teste chama este endereço. A linha de comando ainda não o usa.
"""

from __future__ import annotations

from .modelo import Parada, Pedido, Resposta
from .provedor import ClienteDeProvedor, ErroDoProvedor, Transporte, enviar

_PARADAS = {
    "stop": Parada.COMPLETA,
    "length": Parada.LIMITE_DE_TOKENS,
    "content_filter": Parada.RECUSA,
}

_ERROS_DE_RECUSA = {"refusal", "content_policy_violation"}
"""Recusas que chegam como erro 403, o mesmo código de limite de gasto e de filtro da conta."""

_PLUGINS_DA_CONTA = ("web", "response-healing", "context-compression")


def _custo(uso: dict) -> float | None:
    custo = uso.get("cost")
    return custo if isinstance(custo, int | float) and custo >= 0 else None


class ClienteOpenRouter(ClienteDeProvedor):
    endereco = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(
        self, modelo: str, provedor: str, chave: str, transporte: Transporte = enviar
    ) -> None:
        super().__init__(modelo, chave, transporte)
        if not provedor:
            raise ValueError("o provedor é obrigatório")
        self._provedor = provedor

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

    def _cabecalhos(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._chave}",
            "Content-Type": "application/json",
        }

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
