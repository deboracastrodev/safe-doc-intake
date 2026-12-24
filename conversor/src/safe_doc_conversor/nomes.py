"""Os nomes do XML de um DOCX. Cada um só vale no espaço de nomes em que o formato o define.

``x:fldChar`` não é um campo: o Word e o LibreOffice o ignoram. Lido como campo, ele punha na
página a instrução que os dois escondem.
"""

from __future__ import annotations

from lxml import etree

from . import Rejeitado

_TEXTO = (
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
)
"""O espaço comum e o do formato estrito, que tem os mesmos nomes."""

_TEXTO_DE_2010 = "http://schemas.microsoft.com/office/word/2010/wordml"
_REVISAO_DE_2010 = {"conflictIns", "conflictDel"}

_LIGACAO = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "http://purl.oclc.org/ooxml/officeDocument/relationships",
)
_EQUACAO = (
    "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "http://purl.oclc.org/ooxml/officeDocument/math",
)
_SVG = "http://www.w3.org/2000/svg"
_CONHECIDOS = (
    "http://schemas.openxmlformats.org/",
    "http://purl.oclc.org/ooxml/",
    "http://schemas.microsoft.com/",
    "urn:schemas-microsoft-com:",
    "http://www.w3.org/",
    "http://purl.org/dc/",
)


def _espaco(nome: str) -> str:
    return nome[1:].partition("}")[0] if nome.startswith("{") else ""


def _conhecido(no: etree._Element) -> bool:
    return _espaco(no.tag).startswith(_CONHECIDOS)


def nome_local(no: etree._Element) -> str:
    """Em qualquer espaço, para o que se chama igual em vários."""
    return etree.QName(no).localname if isinstance(no.tag, str) else ""  # entidade não tem


def _nome_em(no: etree._Element, espacos: tuple[str, ...]) -> str:
    nome = nome_local(no)
    return nome if nome and _espaco(no.tag) in espacos else ""


def do_texto(no: etree._Element) -> str:
    """O nome de um elemento do WordprocessingML, ou nada."""
    nome = _nome_em(no, (*_TEXTO, _TEXTO_DE_2010))
    return nome if nome in _REVISAO_DE_2010 or _espaco(no.tag) in _TEXTO else ""


def da_equacao(no: etree._Element) -> str:
    return _nome_em(no, _EQUACAO)


def _atributo_em(no: etree._Element, nome: str, espacos: tuple[str, ...]) -> str:
    return next((v for e in espacos if (v := no.get(f"{{{e}}}{nome}")) is not None), "")


def atributo(no: etree._Element, nome: str) -> str:
    """O atributo do WordprocessingML."""
    return _atributo_em(no, nome, _TEXTO)


def ligacao(no: etree._Element) -> str:
    """O nome da relação que o elemento usa."""
    return _atributo_em(no, "id", _LIGACAO)


def so_do_formato(raiz: etree._Element) -> int:
    """Tira o que é de espaço desconhecido, como manda o formato. Devolve quantos tinham texto.

    O Word ignora o elemento e tudo o que há nele. O LibreOffice pode mostrar o que há dentro.
    """
    if not _conhecido(raiz) or _espaco(raiz.tag) == _SVG:
        return 0
    vistos = set()
    com_texto = 0
    for no in raiz.iter("*"):
        vistos.add(_espaco(no.tag))
        if not _conhecido(no) and _conhecido(no.getparent()):
            com_texto += bool("".join(no.itertext()).strip())
        for nome in no.keys():
            vistos.add(espaco := _espaco(nome))
            if espaco and not espaco.startswith(_CONHECIDOS):
                del no.attrib[nome]
    # Com os dois espaços na mesma parte, haveria dois atributos de mesmo nome para escolher
    if any(vistos.issuperset(par) for par in (_TEXTO, _LIGACAO)):
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    estranhos = [f"{{{e}}}*" for e in vistos if not e.startswith(_CONHECIDOS)]
    etree.strip_elements(raiz, *estranhos, with_tail=False)
    return com_texto
