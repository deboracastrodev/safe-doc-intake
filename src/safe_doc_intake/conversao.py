"""Estágio 1: conversão. Devolve as duas visões do documento e o inventário.

Texto puro é só decodificado, aqui mesmo, e perde a linha que a tela pode mostrar em outra
ordem. Os outros tipos vão para contêineres isolados, e a saída deles é conferida antes do uso: quem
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

from . import direcao
from .saneamento import MAXIMO_DE_CARACTERES

ATIVOS = ("script", "anexo", "acao")
"""Itens que fazem algo ou carregam outro arquivo. A presença deles é ressalva."""

NAO_LIDOS = ("link", "anotacao", "texto_auxiliar", "metadado", "fonte")
"""Itens comuns em documento legítimo, que a pipe não lê. A presença deles é informação.

A fonte é a embutida num DOCX: a página mostra o que o LibreOffice faz dela, e outro programa pode
aplicar de outro jeito as regras que ela traz.
"""


DESENHOS = ("pronto", "original")
"""Os PDFs de um DOCX, na ordem em que o conversor os recebe: o que vai à leitura e a testemunha."""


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

    pouco_legiveis: int = 0
    """Trechos com letra quase da cor do fundo: o reconhecedor lê, e a pessoa mal enxerga."""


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

    linhas_de_ordem_incerta: int = 0
    """Só em texto puro: as que a tela pode mostrar em outra ordem, e que faltam no visível."""


class Conversor(Protocol):
    def converter(self, tipo: str, dados: bytes) -> Convertido: ...


def de_texto(dados: bytes) -> Convertido:
    texto = dados.decode("utf-8-sig")  # a marca de ordem no início é do editor, não do texto
    if len(texto) > MAXIMO_DE_CARACTERES:
        # O estágio 2 rejeita, e não vale gastar tempo com o texto
        return Convertido(paginas=(Pagina(declarado=texto, visivel=texto),))
    visivel, incertas = direcao.separar(texto)
    return Convertido(paginas=(Pagina(texto, visivel),), linhas_de_ordem_incerta=incertas)


@cache
def _validador(esquema: str) -> Draft202012Validator:
    texto = resources.files("safe_doc_intake").joinpath(f"esquema/{esquema}.schema.json")
    return Draft202012Validator(json.loads(texto.read_text(encoding="utf-8")))


_ERROS = {
    "ARQUIVO_CIFRADO": "o arquivo pede senha",
    "ARQUIVO_ILEGIVEL": "o conversor não conseguiu abrir o arquivo",
    "DESCOMPRESSAO_EXCEDIDA": "o arquivo descompactado passa de 300 MB",
    "PAGINA_DIVERGENTE": "a página que a pipe desenha mostra o que a do arquivo não mostra",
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


def ler_saida_do_desenhista(saida: bytes) -> tuple[dict[str, bytes], str]:
    """Os PDFs e a versão de quem os desenhou. Só o conversor isolado abre os PDFs."""
    objeto = _ler(saida, "desenho")
    try:
        pdfs = {nome: base64.b64decode(objeto[nome], validate=True) for nome in DESENHOS}
        return pdfs, objeto["versao"]
    except ValueError:  # inclui o binascii.Error
        raise FalhaDeConversao("CONVERSAO_INVALIDA", "o desenho não é base64") from None


def ler_saida_do_conversor(saida: bytes) -> Convertido:
    objeto = _ler(saida, "conversao")
    return Convertido(
        paginas=tuple(
            Pagina(
                declarado=p["declarado"],
                visivel="\n".join(p["visto"]),
                camada_desenhada=p["camada_desenhada"],
                pouco_legiveis=p["pouco_legiveis"],
            )
            for p in objeto["paginas"]
        ),
        campos=tuple(objeto["campos"]),
        inventario=MappingProxyType(objeto["inventario"]),
        texto_do_arquivo=objeto["texto_do_arquivo"],
        versao="; ".join(objeto["versoes"][k] for k in ("conversor", "pdfium", "reconhecedor")),
    )
