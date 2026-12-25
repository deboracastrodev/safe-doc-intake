"""Cliente direto da API da Anthropic para o extrator com modelo (decisão 0006).

Não usa o SDK, que repete o pedido por conta própria e traz dependências: o protocolo proíbe nova
tentativa. Não há intermediário, e por isso a resposta não diz provedor.

A API declara tokens, e não dólares. O custo sai deles e do preço de tabela.

Nenhum teste chama este endereço.
"""

from __future__ import annotations

import math

from .modelo import Parada, Pedido, Resposta
from .provedor import ClienteDeProvedor, ErroDoProvedor, Transporte, enviar

VERSAO_DA_API = "2026-10-21"

_PARADAS = {
    "end_turn": Parada.COMPLETA,
    "max_tokens": Parada.LIMITE_DE_TOKENS,
    "model_context_window_exceeded": Parada.LIMITE_DE_TOKENS,
    "refusal": Parada.RECUSA,
    "schema_enforcement_failed": Parada.ESQUEMA_NAO_CUMPRIDO,
}

_ESCRITA_NO_CACHE, _LEITURA_DO_CACHE = 1.25, 0.1
"""Vezes o preço da entrada. O pedido não liga o cache; se vier, entra na conta."""

_PEDIDO_LONGO = {"claude-haiku-5-5": (100_000, 5)}
"""Acima de tantos tokens de entrada, o pedido inteiro custa tantas vezes o preço de tabela."""

_MOTIVOS = {
    "enforced_spend_limit_reached",
    "ramp_limit_exceeded",
    "schema_compilation_rate_limit_exceeded",
}
"""Três causas do mesmo 429: o limite de gasto do mês, a subida rápida demais e os esquemas."""


class ClienteAnthropic(ClienteDeProvedor):
    endereco = "https://api.anthropic.com/v1/messages"

    def __init__(
        self,
        modelo: str,
        preco: tuple[float, float],
        chave: str,
        transporte: Transporte = enviar,
    ) -> None:
        """``preco`` em dólares por milhão de tokens, de entrada e de saída."""
        super().__init__(modelo, chave, transporte)
        self._entrada, self._saida = (por_milhao / 1_000_000 for por_milhao in preco)

    def corpo(self, pedido: Pedido) -> dict:
        sistema = {"system": pedido.sistema} if pedido.sistema else {}
        return {
            "model": self._modelo,
            "max_tokens": pedido.max_tokens_de_saida,
            **sistema,
            "messages": [{"role": "user", "content": pedido.mensagem}],
            "thinking": {"type": "disabled"},
            # Sem isto vale o padrão da conta, e rodar só nos Estados Unidos custa 1,1 vez a tabela.
            # Onde a conta não permite, o pedido falha à vista
            "inference_geo": "global",
            "output_config": {
                # O valor padrão, dito para ficar no congelamento
                "effort": "medium",
                "format": {"type": "json_schema", "schema": pedido.esquema},
            },
        }

    def parametros(self) -> dict:
        """A versão da API vai no cabeçalho, e muda o pedido tanto quanto o corpo."""
        return {"anthropic-version": VERSAO_DA_API, **super().parametros()}

    def vezes_a_tabela(self, tokens_de_entrada: int) -> int:
        limite, vezes = _PEDIDO_LONGO.get(self._modelo, (math.inf, 1))
        return vezes if tokens_de_entrada > limite else 1

    def _cabecalhos(self) -> dict[str, str]:
        return {
            "x-api-key": self._chave,
            "anthropic-version": VERSAO_DA_API,
            "content-type": "application/json",
        }

    def _ler(self, codigo: int, dados: dict) -> Resposta:
        if codigo != 200 or dados["type"] != "message":
            # Nem todo erro diz a causa. Sem ela, ``completar`` fica só com o código HTTP
            motivo = dados["error"]["details"]["error_code"]
            raise ErroDoProvedor(codigo, motivo if motivo in _MOTIVOS else "")
        uso = dados["usage"]
        return Resposta(
            texto="".join(b["text"] for b in dados["content"] if b["type"] == "text"),
            parada=_PARADAS.get(dados["stop_reason"], Parada.OUTRA),
            modelo=dados["model"],
            tokens_de_entrada=sum(_tokens_de_entrada(uso)),
            tokens_de_saida=uso["output_tokens"],
            custo=self._custo(uso),
        )

    def _custo(self, uso: dict) -> float | None:
        """A recusa sem saída entra pelo preço cheio. A documentação diz em que categorias ela não
        é cobrada, e avisa que a lista pode mudar: assim a conta só erra para cima."""
        novos, escritos, lidos = _tokens_de_entrada(uso)
        entrada = novos + _ESCRITA_NO_CACHE * escritos + _LEITURA_DO_CACHE * lidos
        custo = entrada * self._entrada + uso["output_tokens"] * self._saida
        custo *= self.vezes_a_tabela(novos + escritos + lidos)
        return custo if custo >= 0 else None  # NaN não é, e desligaria o teto


def _tokens_de_entrada(uso: dict) -> tuple[int, int, int]:
    """Os novos, os escritos no cache e os lidos dele. ``input_tokens`` só conta os novos."""
    do_cache = ("cache_creation_input_tokens", "cache_read_input_tokens")
    escritos, lidos = (uso.get(campo) or 0 for campo in do_cache)
    return uso["input_tokens"], escritos, lidos
