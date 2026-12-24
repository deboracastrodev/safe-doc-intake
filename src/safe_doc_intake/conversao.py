"""Estágio 1: conversão. Devolve as duas visões do documento e o inventário.

Texto puro é só decodificado, aqui mesmo, e a segunda visão dele é o que se lê na ordem do arquivo.
Os outros tipos vão para contêineres isolados, e a saída deles é conferida antes do uso: quem
controla o arquivo pode ter tomado o conversor.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from types import MappingProxyType
from typing import Protocol

from jsonschema import Draft202012Validator

from .direcao import na_ordem_da_tela
from .saneamento import MAXIMO_DE_CARACTERES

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

    camada_desenhada: bool = False
    """A camada é o próprio texto pintado na página, e não o palpite de quem a digitalizou."""


@dataclass(frozen=True)
class Convertido:
    paginas: tuple[Pagina, ...]
    campos: tuple[str, ...] = ()
    """Valor de campo e caixa de texto: o arquivo os declara fora da camada de texto."""

    inventario: Mapping[str, int] = field(default_factory=lambda: MappingProxyType({}))
    texto_do_arquivo: str | None = None
    """Só em DOCX: o que o XML declara, sem páginas. Nas páginas, o declarado é o do desenho."""

    versao: str | None = None
    """Versões do conversor e do que ele usa. Nulo quando ele não rodou."""


class Conversor(Protocol):
    def converter(self, tipo: str, dados: bytes) -> Convertido: ...


def de_texto(dados: bytes) -> Convertido:
    texto = dados.decode("utf-8-sig")  # a marca de ordem no início é do editor, não do texto
    # Acima do limite, o estágio 2 rejeita, e não vale gastar tempo com o texto
    visivel = na_ordem_da_tela(texto) if len(texto) <= MAXIMO_DE_CARACTERES else texto
    return Convertido(paginas=(Pagina(declarado=texto, visivel=visivel),))


@cache
def _validador(esquema: str) -> Draft202012Validator:
    texto = resources.files("safe_doc_intake").joinpath(f"esquema/{esquema}.schema.json")
    return Draft202012Validator(json.loads(texto.read_text(encoding="utf-8")))


_ERROS = {
    "ARQUIVO_CIFRADO": "o arquivo pede senha",
    "ARQUIVO_ILEGIVEL": "o conversor não conseguiu abrir o arquivo",
    "DESCOMPRESSAO_EXCEDIDA": "o arquivo descompactado passa de 300 MB",
    "PAGINA_GRANDE_DEMAIS": "página acima do limite de pontos",
    "PAGINAS_EXCEDIDAS": "número de páginas acima do limite",
    "TEXTO_EXCEDIDO": "texto acima do limite de caracteres",
}


def _ler(saida: bytes, esquema: str) -> dict:
    try:
        objeto = json.loads(saida)
    except (ValueError, RecursionError):
        raise FalhaDeConversao("CONVERSAO_INVALIDA", "a saída não é JSON") from None
    if not _validador(esquema).is_valid(objeto):
        raise FalhaDeConversao("CONVERSAO_INVALIDA", "a saída não obedece ao esquema")
    if "erro" in objeto:
        raise FalhaDeConversao(objeto["erro"], _ERROS[objeto["erro"]])
    return objeto


def ler_saida_do_desenhista(saida: bytes) -> tuple[bytes, str]:
    """O PDF e a versão de quem o desenhou. O PDF só é aberto pelo conversor isolado."""
    objeto = _ler(saida, "desenho")
    try:
        return base64.b64decode(objeto["pdf"], validate=True), objeto["versao"]
    except ValueError:  # inclui o binascii.Error
        raise FalhaDeConversao("CONVERSAO_INVALIDA", "o desenho não é base64") from None


def ler_saida_do_conversor(saida: bytes) -> Convertido:
    objeto = _ler(saida, "conversao")
    return Convertido(
        paginas=tuple(
            Pagina(p["declarado"], "\n".join(p["visto"]), p["camada_desenhada"])
            for p in objeto["paginas"]
        ),
        campos=tuple(objeto["campos"]),
        inventario=MappingProxyType(objeto["inventario"]),
        texto_do_arquivo=objeto["texto_do_arquivo"],
        versao="; ".join(objeto["versoes"][k] for k in ("conversor", "pdfium", "reconhecedor")),
    )
