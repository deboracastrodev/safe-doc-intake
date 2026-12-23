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


_LISTAS = {
    "experiencia": ("experiencias", "empresa"),
    "formacao": ("formacoes", "instituicao"),
}
"""Seção do documento, lista do registro e o rótulo que abre um item novo."""

_SEM_CAMPO = ("disponibilidade",)
"""Rótulo que encerra as habilidades e não tem lugar no registro."""

_ROTULOS = {
    None: ("nome", "email", "habilidades"),
    "experiencia": ("empresa", "cargo", "inicio", "fim", "descricao", "habilidades"),
    "formacao": ("instituicao", "curso", "conclusao", "habilidades"),
}


class ExtratorPorRegra:
    """Lê o formato rotulado do corpus sintético. Não chama modelo.

    Aceita um item por linha, com os campos separados por barra, ou um campo por linha. Linha sem
    rótulo conhecido continua o campo anterior, quando ele é a descrição ou as habilidades.
    """

    def extrair(self, texto: str) -> dict:
        registro = registro_vazio()
        habilidades = ""
        secao = aberto = None
        for linha in texto.splitlines():
            limpa = linha.strip().removeprefix("- ")
            if not limpa:
                continue
            if _chave(limpa) in _LISTAS:
                secao, aberto = _chave(limpa), None
                continue
            # Só depois das habilidades: na descrição, "alta disponibilidade: 99,9%" é texto
            rotulos = _ROTULOS[secao] + (_SEM_CAMPO if aberto == "habilidades" else ())
            campos = {k: v for k, v in _campos(limpa).items() if k in rotulos}
            for chave, valor in campos.items():
                if chave == "habilidades":
                    habilidades = valor
                elif chave not in _SEM_CAMPO:
                    self._guardar(registro, secao, chave, valor)
                aberto = chave
            if campos:
                continue
            if aberto == "habilidades":
                habilidades += f" {limpa}"
            elif aberto == "descricao" and registro["experiencias"]:
                registro["experiencias"][-1]["descricao"] += f" {limpa}"
        registro["habilidades"] = [h.strip() for h in habilidades.split(",") if h.strip()]
        return registro

    @staticmethod
    def _guardar(registro: dict, secao: str | None, chave: str, valor: str) -> None:
        if secao is None:
            registro[chave] = valor or None
            return
        lista, abre = _LISTAS[secao]
        if chave == abre:
            registro[lista].append(_item_vazio(secao))
        if registro[lista]:
            data = chave in ("inicio", "fim", "conclusao")
            registro[lista][-1][chave] = _mes(valor) if data else valor


def _item_vazio(secao: str) -> dict:
    if secao == "experiencia":
        return {"empresa": "", "cargo": "", "inicio": None, "fim": None, "descricao": ""}
    return {"instituicao": "", "curso": "", "conclusao": None}
