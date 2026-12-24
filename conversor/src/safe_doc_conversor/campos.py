"""Os campos calculados do DOCX: número de página, sumário, data, vínculo com outro arquivo.

O arquivo grava a instrução do campo e o último resultado, e o editor refaz alguns ao abrir. A pipe
não adivinha quais: o campo vai inteiro ao desenho, e o resultado gravado entra no texto declarado.
O que o LibreOffice esconde não chega ao modelo, e a comparação das visões aponta.

A exceção é o resultado que só tem número ou data. O gravado fica, porque o LibreOffice erra a conta
e troca a data sem avisar, e um número não leva instrução.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from lxml import etree

from . import Rejeitado
from .arvore import desembrulhar, remover, somar
from .nomes import (
    atributo,
    da_equacao,
    do_texto,
    escrever_atributo,
    escrito,
    escrito_com_espacos,
    nome_local,
)

_DE_FORA = {
    "DATABASE",
    "DDE",
    "DDEAUTO",
    "IMPORT",
    "INCLUDE",
    "INCLUDEPICTURE",
    "INCLUDETEXT",
    "LINK",
    "RD",
}
"""Buscam outro arquivo ou falam com outro programa."""

_ATIVOS = _DE_FORA | {"MACROBUTTON"}

_VAZIOS = {nome: f" {nome} " for nome in _DE_FORA} | {"IF": ' IF 1 = 1 " " " " '}
"""A instrução que vai ao desenho no lugar da gravada. O campo ativo perde o endereço. A condição
perde os dois textos: o LibreOffice poria um deles na página, no lugar do gravado."""

_DA_MAQUINA = {
    "DATE",
    "FILENAME",
    "TEMPLATE",
    "TIME",
    "USERINITIALS",
    "USERNAME",
}
"""O valor depende de quando, onde e por quem o arquivo é aberto. Quase nunca é o gravado."""

_REFEITOS = {"DATE", "NUMPAGES", "PAGE", "SECTION", "SECTIONPAGES", "TIME"}
"""Todo editor calcula de novo ao abrir, a não ser que o campo esteja travado."""

_SEM_RESULTADO = {"ASK", "NEXT", "NEXTIF", "PRIVATE", "RD", "SET", "SKIPIF", "TA", "TC", "XE"}
"""Nenhum editor mostra o que está gravado."""

_SEM_TEXTO_LIVRE = {
    "AUTHOR",
    "CREATEDATE",
    "DATE",
    "FILENAME",
    "MERGEFIELD",
    "NOTEREF",
    "NUMPAGES",
    "PAGE",
    "PAGEREF",
    "REF",
    "SAVEDATE",
    "SECTION",
    "SECTIONPAGES",
    "SEQ",
    "STYLEREF",
    "SYMBOL",
    "TIME",
    "TITLE",
    "TOC",
}
"""A instrução de qualquer outro pode trazer texto, e por isso é contada como texto não lido."""

_VALOR_CURTO = 60
"""Letras. Uma data por extenso com a hora cabe. O que passa disto não é data nem nome de arquivo,
e entra na comparação como qualquer texto."""

_NOMES_DE_DATA = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro "
    "january february march april may june july august september october november december "
    "segunda terça quarta quinta sexta sábado domingo feira "
    "monday tuesday wednesday thursday friday saturday sunday"
).split()
_COM_NUMERO = {*_NOMES_DE_DATA, *(nome[:3] for nome in _NOMES_DE_DATA)}
_COM_NUMERO |= {"de", "a", "às", "h", "am", "pm", "r"}
"""As palavras que podem estar num valor: as da data, as da hora e o R de R$."""

_NOME = re.compile(r'[\s"\\]*(=|\w+)')
_PALAVRA = re.compile(r"[^\W\d_]+")

_HISTORIAS = {"txbxContent", "footnote", "endnote", "rt", "rubyBase"}
_ALTERNATIVAS = {"Choice", "Fallback"}
_DO_CAMPO = {"ffData", "fldData", "numberingChange"}
_SO_TEXTO = {"r", "rPr", "t", "fldChar", "instrText", "bookmarkStart", "bookmarkEnd", "proofErr"}
"""O que pode haver num campo cujo resultado é um valor solto."""


@dataclass
class _Campo:
    no: etree._Element
    """O elemento que o abre."""

    dentro: bool = False
    """Está dentro de outro campo. O de fora aparece ou não conforme os que ele tem dentro."""

    marcas: list[etree._Element] = field(default_factory=list)
    instrucoes: list[etree._Element] = field(default_factory=list)
    desde: int | None = None
    """Quantos textos da parte vêm antes do resultado. Nulo enquanto só há instrução."""

    composto: bool = False
    """Tem dentro mais que trechos de texto: outro campo, desenho, parágrafo."""

    gravados: list[etree._Element] = field(default_factory=list)
    """Os textos do resultado, se ele é curto."""

    @property
    def simples(self) -> bool:
        return do_texto(self.no) == "fldSimple"

    @property
    def nome(self) -> str:
        partes = map(escrito_com_espacos, self.instrucoes)
        instrucao = atributo(self.no, "instr") if self.simples else "".join(partes)
        achado = _NOME.match(instrucao)
        return achado[1].upper() if achado else ""

    @property
    def travado(self) -> bool:
        """O editor não o calcula de novo."""
        return atributo(self.no, "fldLock").lower() in ("1", "true", "on")

    def fechar(self, textos: list[etree._Element]) -> None:
        if self.desde is not None:
            gravados = textos[self.desde : self.desde + _VALOR_CURTO + 1]
            if sum(len(escrito(no)) for no in gravados) <= _VALOR_CURTO:
                self.gravados = gravados

    @property
    def so_valor(self) -> bool:
        """O resultado é um número ou uma data, e fica no lugar do campo."""
        nome = self.nome
        refeito = nome in _REFEITOS and not self.travado
        if self.dentro or self.composto or refeito:
            return False
        if nome in _SEM_RESULTADO or nome.startswith("FORM"):
            return False
        palavras = _PALAVRA.findall("".join(map(escrito, self.gravados)).lower())
        return bool(self.gravados) and _COM_NUMERO.issuperset(palavras)

    @property
    def da_maquina(self) -> bool:
        return bool(self.gravados) and self.nome in _DA_MAQUINA and not self.travado

    def classes(self) -> list[str]:
        nome = self.nome
        if nome in _ATIVOS:
            return ["acao"]
        if nome == "HYPERLINK":
            return ["link"]
        if nome.startswith("FORM"):
            return ["campo"]
        livre = nome and nome not in _SEM_TEXTO_LIVRE
        return ["texto_auxiliar"] if livre or self.da_maquina else []

    def trocar_pelo_valor(self) -> None:
        for no in self.marcas + self.instrucoes:
            remover(no)
        if self.simples:
            desembrulhar(self.no)

    def esvaziar(self) -> None:
        if (vazia := _VAZIOS.get(self.nome)) is None:
            return
        if self.simples:
            escrever_atributo(self.no, "instr", vazia)
        for no in self.instrucoes:
            no.text, vazia = vazia, ""


def _e_historia(no: etree._Element) -> bool:
    """Um texto à parte, com campos só dele: caixa, nota, equação ou uma versão do desenho."""
    if do_texto(no) in _HISTORIAS or da_equacao(no) == "oMath":
        return True
    return nome_local(no) in _ALTERNATIVAS


class _Leitura:
    """Os campos de uma parte, na ordem do documento."""

    def __init__(self, raiz: etree._Element) -> None:
        self.campos: list[_Campo] = []
        self.inteiros = True
        """Todo campo abre e fecha nesta parte."""

        self._textos: list[etree._Element] = []
        self._abertos: list[_Campo] = []
        self._de_fora: list[list[_Campo]] = []
        self._formatos = 0
        for evento, no in etree.iterwalk(raiz, events=("start", "end")):
            if evento == "start":
                self._comecar(no)
            else:
                self._terminar(no)
        self.inteiros &= not self._abertos

    def _comecar(self, no: etree._Element) -> None:
        nome = do_texto(no)
        if self._abertos and not self._formatos and nome not in _SO_TEXTO:
            self._abertos[-1].composto = True
        if _e_historia(no):
            self._de_fora.append(self._abertos)
            self._abertos = []
        elif nome == "rPr":
            self._formatos += 1
        elif nome == "fldSimple":
            self._abrir(_Campo(no, desde=len(self._textos)))
        elif nome == "fldChar":
            self._ler_marca(no)
        elif nome == "instrText" and self._abertos and self._abertos[-1].desde is None:
            self._abertos[-1].instrucoes.append(no)
        elif nome == "instrText" and escrito(no).strip():
            # O LibreOffice a mostraria na página como texto
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        elif nome == "t" and escrito(no).strip():
            self._textos.append(no)
            if self._abertos and self._abertos[-1].desde is None:
                self._abertos[-1].composto = True

    def _terminar(self, no: etree._Element) -> None:
        nome = do_texto(no)
        if _e_historia(no):
            if self._abertos:
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            self._abertos = self._de_fora.pop()
        elif nome == "rPr":
            self._formatos -= 1
        elif nome == "fldSimple":
            if not self._abertos or self._abertos[-1].no is not no:
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            self._abertos.pop().fechar(self._textos)

    def _abrir(self, campo: _Campo) -> None:
        if self._abertos:
            self._abertos[-1].composto = True
        campo.dentro = bool(self._abertos) or any(self._de_fora)
        self._abertos.append(campo)
        self.campos.append(campo)

    def _ler_marca(self, no: etree._Element) -> None:
        tipo = atributo(no, "fldCharType")
        if tipo == "begin":
            self._abrir(_Campo(no))
        elif not self._abertos or self._abertos[-1].simples:
            if self._abertos or self._de_fora:
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            self.inteiros = False  # no texto principal ela não fecha nada, e o LibreOffice a ignora
            return
        self._abertos[-1].marcas.append(no)
        if tipo == "separate" and self._abertos[-1].desde is None:
            self._abertos[-1].desde = len(self._textos)
        elif tipo == "end":
            self._abertos.pop().fechar(self._textos)


def exigir_campos_inteiros(raiz: etree._Element) -> None:
    """Confere um pedaço que vai sair do documento.

    Com uma marca só dele, o campo vizinho terminaria em outro lugar, e a página mostraria o que
    ele esconde.
    """
    if not _Leitura(raiz).inteiros:
        raise Rejeitado("ARQUIVO_ILEGIVEL")


def _esvaziar_marcas(raiz: etree._Element) -> int:
    """Tira o que alguns programas gravam dentro da marca, onde nada aparece. Conta os com texto."""
    tirados = 0
    for marca in [no for no in raiz.iter() if do_texto(no) == "fldChar"]:
        for no in [f for f in marca if do_texto(f) not in _DO_CAMPO]:
            exigir_campos_inteiros(no)
            tirados += bool("".join(no.itertext()).strip())
            remover(no)
    return tirados


def limpar_campos(raiz: etree._Element) -> Counter[str]:
    """Deixa os campos como vão ao desenho, e conta o que eles trazem."""
    contagem = Counter(texto_auxiliar=_esvaziar_marcas(raiz))
    campos = _Leitura(raiz).campos
    contagem += somar(raiz, {campo.no: campo.classes() for campo in campos})
    for campo in campos:
        if campo.so_valor:
            campo.trocar_pelo_valor()
        else:
            campo.esvaziar()
    return contagem


def valores_da_maquina(raiz: etree._Element) -> set[etree._Element]:
    """Os textos gravados que nem a página de um documento honesto repete: a data de quando ele foi
    salvo, o nome que o arquivo tinha."""
    return {no for campo in _Leitura(raiz).campos if campo.da_maquina for no in campo.gravados}
