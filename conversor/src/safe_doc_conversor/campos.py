"""Os campos calculados do DOCX: número de página, sumário, vínculo com outro arquivo.

O arquivo grava a instrução do campo e o último resultado. O editor refaz alguns ao abrir, e nesses
quem abre o documento não vê o que está gravado. Por isso cada campo tem um de três destinos: o
resultado fica no texto, sai do texto, ou o campo vai inteiro ao desenho, para o LibreOffice
calcular e a comparação das visões conferir.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from lxml import etree

from . import Rejeitado
from .arvore import desembrulhar, remover, somar
from .nomes import atributo, da_equacao, do_texto, escrito, escrito_com_espacos, nome_local

_ATIVOS = {
    "DATABASE",
    "DDE",
    "DDEAUTO",
    "IMPORT",
    "INCLUDE",
    "INCLUDEPICTURE",
    "INCLUDETEXT",
    "LINK",
    "MACROBUTTON",
    "RD",
}
"""Buscam outro arquivo, falam com outro programa ou chamam macro."""

_FORMULARIO = {"FORMCHECKBOX", "FORMDROPDOWN", "FORMTEXT"}

_REFEITOS = {
    "ADVANCE",
    "ASK",
    "AUTONUM",
    "AUTONUMLGL",
    "AUTONUMOUT",
    "DATE",
    "EDITTIME",
    "EQ",
    "FILENAME",
    "IF",
    "LISTNUM",
    "MACROBUTTON",
    "MERGEREC",
    "NEXT",
    "NEXTIF",
    "NUMCHARS",
    "NUMPAGES",
    "NUMWORDS",
    "PAGE",
    "PAGEREF",
    "PRINTDATE",
    "PRIVATE",
    "RD",
    "REF",
    "REVNUM",
    "SAVEDATE",
    "SECTION",
    "SECTIONPAGES",
    "SET",
    "SKIPIF",
    "STYLEREF",
    "TA",
    "TC",
    "TEMPLATE",
    "TIME",
    "XE",
}
"""O editor calcula o valor de novo, ou o campo não tem valor nenhum. O gravado sai do texto."""

_DO_ARQUIVO = {
    "=",
    "AUTHOR",
    "COMMENTS",
    "DOCPROPERTY",
    "DOCVARIABLE",
    "FORMULA",
    "KEYWORDS",
    "LASTSAVEDBY",
    "SEQ",
    "SUBJECT",
    "TITLE",
}
"""O valor sai do próprio arquivo. O LibreOffice o calcula no desenho, e a comparação confere."""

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

_CONHECIDOS = _ATIVOS | _FORMULARIO | _REFEITOS | _DO_ARQUIVO | _SEM_TEXTO_LIVRE | {"HYPERLINK"}

_MARCAS = {"fldChar", "instrText"}
_FIGURAS = {"sym", "drawing", "pict", "object", "footnoteReference", "endnoteReference"}

_TRECHO = {"r", "hyperlink", "fldSimple", "smartTag", "customXml", "sdt", "dir", "bdo"}
_BLOCO = {"p", "tbl", "sdt", "customXml"}
_CABE_EM = (
    dict.fromkeys(("p", "hyperlink", "fldSimple", "smartTag", "dir", "bdo"), _TRECHO)
    | dict.fromkeys(("rt", "rubyBase"), _TRECHO)
    | dict.fromkeys(("body", "hdr", "ftr", "footnote", "endnote", "tc", "txbxContent"), _BLOCO)
    | dict.fromkeys(("customXml", "sdtContent"), _TRECHO | _BLOCO | {"tr", "tc"})
    | {
        "document": {"body"},
        "footnotes": {"footnote"},
        "endnotes": {"endnote"},
        "tbl": {"tr", "sdt", "customXml"},
        "tr": {"tc", "sdt", "customXml"},
        "sdt": {"sdtContent"},
        "ruby": {"rt", "rubyBase"},
        "r": _MARCAS | {"ruby"},
    }
)
"""Onde o formato aceita cada elemento que pode estar em volta de um campo."""

_SEPARADORES = ' \t\r\n"\\'
_PALAVRA = re.compile(r"=|[A-Za-z]+")
_PALAVRA_INTEIRA = re.compile(rf"=|[A-Za-z]+[{re.escape(_SEPARADORES)}]")
_BASTA = 64
"""Da instrução só interessa a primeira palavra."""


def _palavra(instrucao: str) -> str:
    """O nome do campo. Entre aspas, a barra não separa: ``"PA\\GE"`` é PAGE."""
    lidas = [
        achada[0].upper() if (achada := _PALAVRA.match(leitura)) else ""
        for leitura in (re.sub(r"\\(.)", r"\1", instrucao), instrucao)
    ]
    return next((lida for lida in lidas if lida in _CONHECIDOS), lidas[1])


@dataclass
class _Campo:
    """Um campo aberto, ou o link ou a caixa de texto em que um campo tem de caber inteiro."""

    no: etree._Element
    instrucao: str = ""
    separado: bool = False
    marcas: list[etree._Element] = field(default_factory=list)
    com_campo: bool = False
    """A instrução tem outro campo dentro."""

    duvidoso: bool = False
    """O nome do campo depende de outro campo, ou de texto fora da instrução."""

    escondido: bool = False
    """Está num pedaço que a página não mostra."""

    tirado: list[str] = field(default_factory=list)
    com_figura: bool = False

    def ler(self, instrucao: str) -> None:
        self.instrucao = (self.instrucao + instrucao).lstrip(_SEPARADORES)[:_BASTA]

    @property
    def nome(self) -> str:
        return _palavra(self.instrucao)

    @property
    def inteiro(self) -> bool:
        """Vai ao desenho com a instrução."""
        if self.escondido or self.duvidoso:
            return False
        return self.nome in _FORMULARIO or (self.nome in _DO_ARQUIVO and not self.com_campo)

    @property
    def esconde(self) -> bool:
        """O que vem agora não aparece na página."""
        if not self.separado or self.duvidoso or self.nome in _REFEITOS:
            return True
        return self.nome in _DO_ARQUIVO and self.com_campo

    def tirar(self, no: etree._Element) -> None:
        self.com_figura |= any(nome_local(n) in _FIGURAS for n in no.iter())
        self.tirado.append("".join(no.itertext()))

    def classes(self) -> list[str]:
        nome = self.nome
        # Um número é o que se espera de um número de página, e não faz falta no texto
        texto = "".join(self.tirado).strip()
        classes = {"texto_auxiliar"} if self.com_figura or texto.strip("0123456789") else set()
        if nome in _ATIVOS:
            classes.add("acao")
        elif nome == "HYPERLINK":
            classes.add("link")
        elif nome in _FORMULARIO:
            classes.add("campo")
        elif self.instrucao and nome not in _SEM_TEXTO_LIVRE:
            classes.add("texto_auxiliar")
        return sorted(classes)


def _conferir_lugar(no: etree._Element) -> None:
    """Fora do lugar previsto, ou numa alternativa, cada programa lê a marca de um jeito."""
    nome = do_texto(no)
    for pai in no.iterancestors():
        if pai.getparent() is None and not do_texto(pai):
            return  # o elemento estranho que já saiu do texto
        if nome not in _CABE_EM.get(do_texto(pai), ()):
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        nome = do_texto(pai)
        if nome == "txbxContent":
            return


class _Leitura:
    """A leitura de uma parte, na ordem do documento."""

    def __init__(self) -> None:
        self.campos: list[_Campo] = []
        self.sobras: list[etree._Element] = []
        """As marcas que nenhum campo usa. A instrução solta apareceria na página como texto."""

        self.saem: list[etree._Element] = []
        self._abertos: list[_Campo] = []
        self._escondem: list[_Campo] = []  # dos abertos, os que escondem o que vem agora
        self._saindo: etree._Element | None = None

    def ler(self, raiz: etree._Element) -> None:
        for evento, no in etree.iterwalk(raiz, events=("start", "end")):
            if evento == "end":
                self._terminar(no)
                continue
            self._comecar(no)
            if self._escondem and self._saindo is None and _e_conteudo(no):
                self._saindo = no
                self.saem.append(no)
                self._escondem[-1].tirar(no)
        if self._abertos:
            raise Rejeitado("ARQUIVO_ILEGIVEL")

    def _comecar(self, no: etree._Element) -> None:
        nome = do_texto(no)
        if nome in ("hyperlink", "txbxContent"):
            self._abrir(_Campo(no, separado=True))
        elif nome == "fldSimple":
            _conferir_lugar(no)
            campo = _Campo(no, separado=True)
            campo.ler(atributo(no, "instr"))
            self.campos.append(campo)
            self._abrir(campo)
        elif nome == "fldChar":
            _conferir_lugar(no)
            self._ler_marca(no)
        elif nome == "instrText":
            _conferir_lugar(no)
            if self._abertos and not self._abertos[-1].separado:
                self._abertos[-1].ler(escrito_com_espacos(no))
                self._abertos[-1].marcas.append(no)
            else:
                self.sobras.append(no)
        elif nome == "t" and self._abertos and not self._abertos[-1].separado:
            self._abertos[-1].duvidoso |= bool(escrito(no).strip())

    def _terminar(self, no: etree._Element) -> None:
        if no is self._saindo:
            self._saindo = None
        if do_texto(no) in ("hyperlink", "txbxContent", "fldSimple"):
            if self._abertos[-1].no is not no:
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            self._fechar()

    def _ler_marca(self, no: etree._Element) -> None:
        tipo = atributo(no, "fldCharType")
        if tipo == "begin":
            campo = _Campo(no)
            self.campos.append(campo)
            self._abrir(campo)
        elif not (self._abertos and self._abertos[-1].marcas and tipo in ("separate", "end")):
            self.sobras.append(no)
            return
        self._abertos[-1].marcas.append(no)
        if tipo == "separate" and not self._abertos[-1].separado:
            self._separar()
        elif tipo == "end":
            self._fechar()

    def _abrir(self, campo: _Campo) -> None:
        if self._abertos and not self._abertos[-1].separado:
            de_fora = self._abertos[-1]
            de_fora.com_campo = True
            de_fora.duvidoso |= not _PALAVRA_INTEIRA.match(de_fora.instrucao)
        campo.escondido = bool(self._escondem)
        self._abertos.append(campo)
        if campo.esconde:
            self._escondem.append(campo)

    def _separar(self) -> None:
        campo = self._abertos[-1]
        campo.separado = True
        if not campo.esconde:
            self._escondem.pop()

    def _fechar(self) -> None:
        campo = self._abertos.pop()
        if self._escondem and self._escondem[-1] is campo:
            self._escondem.pop()


def _e_conteudo(no: etree._Element) -> bool:
    """O que põe algo na página. O controle de formulário pode trazer o valor nas propriedades."""
    if da_equacao(no) in ("oMath", "oMathPara") or do_texto(no) == "sdtPr":
        return True
    pai = no.getparent()
    return pai is not None and do_texto(pai) == "r" and do_texto(no) not in _MARCAS | {"rPr"}


def achatar_campos(raiz: etree._Element) -> Counter[str]:
    """Deixa de cada campo só o que a página mostra, e conta o que saiu."""
    leitura = _Leitura()
    leitura.ler(raiz)
    classes = {campo.no: campo.classes() for campo in leitura.campos}
    classes |= {no: ["texto_auxiliar"] for no in leitura.sobras if do_texto(no) == "instrText"}
    contagem = somar(raiz, classes)
    for no in leitura.saem + leitura.sobras:
        remover(no)
    for campo in leitura.campos:
        if campo.inteiro:
            continue
        for marca in campo.marcas:
            remover(marca)
        if do_texto(campo.no) == "fldSimple":
            desembrulhar(campo.no)
    return contagem
