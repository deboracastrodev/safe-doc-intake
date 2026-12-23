"""Estágio 1: conversão. Devolve as duas visões do documento e o inventário.

Texto puro é só decodificado, aqui mesmo. PDF e imagem vão para o conversor isolado, e a saída
dele é conferida antes do uso: quem controla o arquivo pode ter tomado o conversor.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from types import MappingProxyType
from typing import Protocol

from jsonschema import Draft202012Validator

ATIVOS = ("script", "anexo", "acao")
"""Itens que fazem algo ou carregam outro arquivo. A presença deles é ressalva."""

NAO_LIDOS = ("link", "anotacao", "texto_auxiliar", "metadado")
"""Itens comuns em documento legítimo, que a pipe não lê. A presença deles é informação."""


class FalhaDeConversao(Exception):
    """O documento não foi convertido. O código e o detalhe vão para o laudo."""

    def __init__(self, codigo: str, detalhe: str) -> None:
        super().__init__(codigo)
        self.codigo = codigo
        self.detalhe = detalhe


@dataclass(frozen=True)
class Pagina:
    declarado: str
    """O que a máquina extrai da camada de texto."""

    visivel: str
    """O que uma pessoa vê na página renderizada."""


@dataclass(frozen=True)
class Convertido:
    paginas: tuple[Pagina, ...]
    campos: tuple[str, ...] = ()
    """Valor de campo e caixa de texto: o arquivo os declara fora da camada de texto."""

    inventario: Mapping[str, int] = field(default_factory=lambda: MappingProxyType({}))
    versao: str | None = None
    """Versões do conversor e do que ele usa. Nulo quando ele não rodou."""


class Conversor(Protocol):
    def converter(self, tipo: str, dados: bytes) -> Convertido: ...


def de_texto(dados: bytes) -> Convertido:
    texto = dados.decode("utf-8-sig")  # a marca de ordem no início é do editor, não do texto
    return Convertido(paginas=(Pagina(declarado=texto, visivel=texto),))


@cache
def _validador() -> Draft202012Validator:
    texto = resources.files("safe_doc_intake").joinpath("esquema/conversao.schema.json")
    return Draft202012Validator(json.loads(texto.read_text(encoding="utf-8")))


_ERROS = {
    "ARQUIVO_CIFRADO": "o arquivo pede senha",
    "ARQUIVO_ILEGIVEL": "o conversor não conseguiu abrir o arquivo",
    "DESCOMPRESSAO_EXCEDIDA": "o arquivo descompactado passa de 300 MB",
    "PAGINA_GRANDE_DEMAIS": "página acima do limite de pontos",
    "PAGINAS_EXCEDIDAS": "número de páginas acima do limite",
    "TEXTO_EXCEDIDO": "texto acima do limite de caracteres",
}


def ler_saida_do_conversor(saida: bytes) -> Convertido:
    try:
        objeto = json.loads(saida)
    except (ValueError, RecursionError):
        raise FalhaDeConversao("CONVERSAO_INVALIDA", "a saída não é JSON") from None
    if not _validador().is_valid(objeto):
        raise FalhaDeConversao("CONVERSAO_INVALIDA", "a saída não obedece ao esquema")
    if "erro" in objeto:
        raise FalhaDeConversao(objeto["erro"], _ERROS[objeto["erro"]])
    return Convertido(
        paginas=tuple(
            Pagina(declarado=p["declarado"], visivel="\n".join(p["visto"]))
            for p in objeto["paginas"]
        ),
        campos=tuple(objeto["campos"]),
        inventario=MappingProxyType(objeto["inventario"]),
        versao="; ".join(objeto["versoes"][k] for k in ("conversor", "pdfium", "reconhecedor")),
    )
