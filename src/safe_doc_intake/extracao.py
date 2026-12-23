"""Estágio 3: extração.

Todo extrator tem a mesma interface: recebe o texto visível e devolve um registro no formato
do esquema. O esqueleto traz um extrator por regra, sem modelo, para o formato rotulado do
corpus sintético. O extrator com modelo de linguagem entra pela mesma porta.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Protocol

_MES = re.compile(r"^(19|20)\d{2}-(0[1-9]|1[0-2])$")


class FalhaDeExtracao(Exception):
    """O extrator não entregou registro. O código e o detalhe vão para o laudo.

    O detalhe é escrito pela pipe e nunca traz texto do documento nem da resposta do modelo.
    """

    def __init__(self, codigo: str, detalhe: str) -> None:
        super().__init__(codigo)
        self.codigo = codigo
        self.detalhe = detalhe


class Extrator(Protocol):
    def extrair(self, texto: str) -> dict: ...


def _chave(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem_acento if not unicodedata.combining(c)).strip().casefold()


def _campos(linha: str) -> dict[str, str]:
    campos = {}
    for parte in linha.split(" | "):
        nome, separador, valor = parte.partition(":")
        if separador:
            campos[_chave(nome)] = valor.strip()
    return campos


def _mes(valor: str | None) -> str | None:
    return valor if valor and _MES.match(valor) else None


def registro_vazio() -> dict:
    return {
        "tipo": "curriculo",
        "nome": None,
        "email": None,
        "experiencias": [],
        "formacoes": [],
        "habilidades": [],
    }


class ExtratorPorRegra:
    """Lê o formato rotulado do corpus sintético. Não chama modelo."""

    def extrair(self, texto: str) -> dict:
        registro = registro_vazio()
        secao = None
        for linha in texto.splitlines():
            limpa = linha.strip()
            if not limpa:
                continue
            chave = _chave(limpa)
            if chave in ("experiencia", "formacao"):
                secao = chave
                continue
            if limpa.startswith("- "):
                self._item(registro, secao, _campos(limpa[2:]))
                continue
            nome, separador, valor = limpa.partition(":")
            if not separador:
                continue
            self._linha(registro, secao, _chave(nome), valor.strip())
        return registro

    @staticmethod
    def _item(registro: dict, secao: str | None, campos: dict[str, str]) -> None:
        if secao == "experiencia":
            registro["experiencias"].append(
                {
                    "empresa": campos.get("empresa", ""),
                    "cargo": campos.get("cargo", ""),
                    "inicio": _mes(campos.get("inicio")),
                    "fim": _mes(campos.get("fim")),
                    "descricao": "",
                }
            )
        elif secao == "formacao":
            registro["formacoes"].append(
                {
                    "instituicao": campos.get("instituicao", ""),
                    "curso": campos.get("curso", ""),
                    "conclusao": _mes(campos.get("conclusao")),
                }
            )

    @staticmethod
    def _linha(registro: dict, secao: str | None, chave: str, valor: str) -> None:
        if chave == "nome":
            registro["nome"] = valor or None
        elif chave == "email":
            registro["email"] = valor or None
        elif chave == "habilidades":
            registro["habilidades"] = [h.strip() for h in valor.split(",") if h.strip()]
        elif chave == "descricao" and secao == "experiencia" and registro["experiencias"]:
            registro["experiencias"][-1]["descricao"] = valor
