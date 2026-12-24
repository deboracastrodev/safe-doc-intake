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
_ALTERNATIVA = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_VML = "urn:schemas-microsoft-com:vml"
_DESENHO = (
    _ALTERNATIVA,
    "http://schemas.openxmlformats.org/drawingml/2006/main",
    "http://purl.oclc.org/ooxml/drawingml/main",
    "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "http://purl.oclc.org/ooxml/drawingml/wordprocessingDrawing",
    "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "http://purl.oclc.org/ooxml/drawingml/picture",
    "http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas",
    "http://purl.oclc.org/ooxml/drawingml/lockedCanvas",
    "http://schemas.microsoft.com/office/drawing/2010/main",
    "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup",
    "http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas",
    _VML,
    "urn:schemas-microsoft-com:office:office",
)
"""Os espaços em que um elemento do desenho pode estar dentro de outro."""

_CAIXAS = {
    f"{{{_ALTERNATIVA}}}Choice",
    f"{{{_ALTERNATIVA}}}Fallback",
    "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}txbx",
    f"{{{_VML}}}textbox",
}
"""Fora do texto e da equação, só aqui dentro o formato aceita um elemento do texto."""

_COM_IMAGEM = {"blip", "fill", "imagedata", "stroke", "svgBlip"}
_LIGACAO_ANTIGA = "{urn:schemas-microsoft-com:office:office}relid"

COM_ESPACOS = "{http://www.w3.org/XML/1998/namespace}space"

_SO_LETRAS = {"t", "delText", "instrText", "delInstrText"}


def _espaco(nome: str) -> str:
    return nome[1:].partition("}")[0] if nome.startswith("{") else ""


def nome_local(no: etree._Element) -> str:
    """Em qualquer espaço, para o que se chama igual em vários."""
    return etree.QName(no).localname if isinstance(no.tag, str) else ""  # entidade não tem


def _nome_em(no: etree._Element, espacos: tuple[str, ...]) -> str:
    nome = nome_local(no)
    return nome if nome and _espaco(no.tag) in espacos else ""


def do_texto(no: etree._Element) -> str:
    """O nome de um elemento do WordprocessingML, ou nada."""
    return _nome_em(no, _TEXTO) or (
        nome if (nome := _nome_em(no, (_TEXTO_DE_2010,))) in _REVISAO_DE_2010 else ""
    )


def da_equacao(no: etree._Element) -> str:
    return _nome_em(no, _EQUACAO)


def do_desenho(no: etree._Element) -> str:
    return _nome_em(no, _DESENHO)


def do_vml(no: etree._Element) -> str:
    """O desenho do Word até 2007, com o estilo escrito como numa página da web."""
    return _nome_em(no, (_VML,))


def _chave_em(no: etree._Element, nome: str, espacos: tuple[str, ...]) -> str:
    chaves = [f"{{{espaco}}}{nome}" for espaco in espacos]
    return next((chave for chave in chaves if chave in no.attrib), chaves[0])


def atributo(no: etree._Element, nome: str, ausente: str = "") -> str:
    """O atributo do WordprocessingML."""
    return no.get(_chave_em(no, nome, _TEXTO), ausente)


def escrever_atributo(no: etree._Element, nome: str, valor: str) -> None:
    no.set(_chave_em(no, nome, _TEXTO), valor)


def atributo_da_equacao(no: etree._Element, nome: str) -> str:
    return no.get(_chave_em(no, nome, _EQUACAO), "")


def nome_da_ligacao(no: etree._Element) -> str:
    """O atributo que diz a relação, com o espaço que a parte usa."""
    return _chave_em(no, "id", _LIGACAO)


def ligacao(no: etree._Element) -> str:
    """O nome da relação que o elemento usa."""
    return no.get(nome_da_ligacao(no), "")


def ligacoes_da_imagem(no: etree._Element) -> dict[str, str]:
    """Por atributo, o nome da relação de cada imagem que um elemento de desenho usa."""
    if nome_local(no) not in _COM_IMAGEM:
        return {}
    return {c: v for c, v in no.items() if _espaco(c) in _LIGACAO or c == _LIGACAO_ANTIGA}


def trocar_imagem(no: etree._Element, nome: str) -> None:
    """O elemento passa a mostrar só a imagem desta relação, sem os efeitos que tinha.

    A cópia em SVG vai dentro do elemento da outra, e o LibreOffice a prefere: as duas saem.
    """
    if nome_local(no) == "svgBlip":
        no = next((p for p in no.iterancestors() if nome_local(p) == "blip"), no)
    for chave in ligacoes_da_imagem(no):
        del no.attrib[chave]
    e_blip = nome_local(no) in ("blip", "svgBlip")
    no.set(f"{{{_LIGACAO[0]}}}{'embed' if e_blip else 'id'}", nome)
    if e_blip:
        del no[:]


def tipo_da_relacao(nome: str) -> str:
    return f"{_LIGACAO[0]}/{nome}"


def e_svg(no: etree._Element) -> bool:
    return no.tag == "{http://www.w3.org/2000/svg}svg"


def escrito(no: etree._Element) -> str:
    """O texto do próprio elemento, sem o dos que estão nele. No SmartArt, um ``t`` tem outro."""
    return (no.text or "") + "".join(f.tail or "" for f in no)


def escrito_com_espacos(no: etree._Element) -> str:
    """Sem ``xml:space="preserve"``, os espaços das pontas não contam: "PA" e " GE" são "PAGE"."""
    quem_diz = (p.get(COM_ESPACOS) for p in (no, *no.iterancestors()))
    guarda = next((valor for valor in quem_diz if valor is not None), "")
    return escrito(no) if guarda == "preserve" else escrito(no).strip(" \t\r\n")


def _e_texto(no: etree._Element) -> bool:
    return bool(do_texto(no) or da_equacao(no))


def _cabe(no: etree._Element, pai: etree._Element) -> bool:
    if _e_texto(pai):
        return True
    if _e_texto(no):
        return pai.tag in _CAIXAS
    return _espaco(no.tag) not in _DESENHO or _espaco(pai.tag) in _DESENHO


def tirar_estranhos(raiz: etree._Element) -> list[etree._Element]:
    """Tira de uma parte do texto o elemento que embrulha outro onde o formato não o prevê.

    O Word ignora o elemento que não conhece, com tudo o que há nele. O LibreOffice ignora só o
    elemento, e mostra o que há dentro. Devolve os que saíram.
    """
    espacos: set[str] = set()
    embrulhos: dict[etree._Element, None] = {}
    com_letras: dict[etree._Element, None] = {}
    for no in raiz.iter("*"):
        espacos.update(map(_espaco, (no.tag, *no.keys())))
        pai = no.getparent()
        if pai is None:
            continue
        if (do_texto(pai) or da_equacao(pai)) in _SO_LETRAS:
            if _e_texto(no):
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            com_letras[pai] = None
        elif not _cabe(no, pai):
            embrulhos[pai] = None
    # Com os dois espaços na mesma parte, haveria dois atributos de mesmo nome para escolher
    if any(espacos.issuperset(par) for par in (_TEXTO, _LIGACAO)):
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    for no in embrulhos:
        no.getparent().remove(no)
    fora = list(embrulhos)
    for no in com_letras:
        fora += no.iterchildren("*")
        no.text = escrito(no)
        del no[:]
    return fora
