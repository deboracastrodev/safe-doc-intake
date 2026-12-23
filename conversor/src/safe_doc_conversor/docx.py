"""O DOCX por dentro: a versão final, sem o que é ativo, o texto que ele declara e o inventário.

``preparar`` altera o pacote e conta o que achou. O desenhista usa o pacote alterado, e o
conversor, a contagem e o texto. Como os dois chamam a mesma função, o texto declarado e a página
desenhada vêm da mesma versão do documento.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field

from lxml import etree

from .pacote import Pacote, atributo, nome_local

_COM_TEXTO = (
    "document.main+xml",
    "header+xml",
    "footer+xml",
    "footnotes+xml",
    "endnotes+xml",
    "diagramData+xml",
    "chart+xml",
)
"""As partes que aparecem na página. Comentário não aparece e só é contado."""

_EXCLUIDO = {"del", "moveFrom", "conflictDel"}
_INSERIDO = {"ins", "moveTo", "conflictIns"}
_REVISAO_SEM_TEXTO = {"cellIns", "cellMerge"}

_RELACOES_PROIBIDAS = {
    "aFChunk": "anexo",
    "oleObject": "anexo",
    "package": "anexo",
    "vbaProject": "script",
    "wordVbaData": "script",
    "control": "script",
    "activeXControlBinary": "script",
}
_CAMPOS_ATIVOS = {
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

_DESENHAVEIS = {"t", "sym", "drawing", "pict", "object"}
_METADADOS = {
    "Company",
    "Manager",
    "category",
    "contentStatus",
    "creator",
    "description",
    "keywords",
    "lastModifiedBy",
    "subject",
    "title",
}


def _remover(no: etree._Element) -> None:
    if (pai := no.getparent()) is not None:
        pai.remove(no)


def _desembrulhar(no: etree._Element) -> None:
    pai = no.getparent()
    posicao = pai.index(no)
    pai[posicao : posicao + 1] = list(no)


def _filho(no: etree._Element, *caminho: str) -> etree._Element | None:
    for nome in caminho:
        no = next((f for f in no if nome_local(f) == nome), None)
        if no is None:
            return None
    return no


def _marcado(no: etree._Element, *caminho: str) -> bool:
    propriedades = _filho(no, *caminho)
    return propriedades is not None and any(nome_local(f) in _EXCLUIDO for f in propriedades)


def _juntar_ao_seguinte(paragrafo: etree._Element) -> None:
    """Sem a marca de fim, o parágrafo continua no seguinte, que dá a formatação aos dois."""
    seguinte = paragrafo.getnext()
    conteudo = [f for f in paragrafo if nome_local(f) != "pPr"]
    if seguinte is not None and nome_local(seguinte) == "p":
        inicio = int(_filho(seguinte, "pPr") is not None)
        seguinte[inicio:inicio] = conteudo
        _remover(paragrafo)


def _versao_final(raiz: etree._Element) -> int:
    """Aplica as revisões: o excluído sai e o inserido fica. Devolve quantas eram."""
    revisoes = 0
    juntar = []
    for no in list(raiz.iter()):
        nome = nome_local(no)
        if nome in _EXCLUIDO | _INSERIDO | _REVISAO_SEM_TEXTO | {"cellDel"}:
            revisoes += 1
        if nome == "p" and _marcado(no, "pPr", "rPr"):
            juntar.append(no)
        elif nome == "tr" and _marcado(no, "trPr"):
            _remover(no)
        elif nome == "tc" and _filho(no, "tcPr", "cellDel") is not None:
            _remover(no)
    for no in list(raiz.iter()):
        nome = nome_local(no)
        if nome in _EXCLUIDO | _REVISAO_SEM_TEXTO or nome.endswith("PrChange"):
            _remover(no)
    for no in list(raiz.iter()):
        if nome_local(no) in _INSERIDO:
            _desembrulhar(no)
    for paragrafo in juntar:
        _juntar_ao_seguinte(paragrafo)
    return revisoes


@dataclass
class _Campo:
    instrucao: str = ""
    separado: bool = False
    nos: list[etree._Element] = field(default_factory=list)


def _classe_do_campo(instrucao: str) -> str:
    palavra = (instrucao.split() or [""])[0].upper()
    if palavra in _CAMPOS_ATIVOS:
        return "acao"
    if palavra == "HYPERLINK":
        return "link"
    return "campo" if palavra.startswith("FORM") else ""


def _achatar_campos(raiz: etree._Element) -> Iterator[str]:
    """Troca cada campo calculado pelo último resultado gravado. Devolve a classe de cada um.

    O campo de formulário fica: o valor da lista só existe dentro dele.
    """
    abertos: list[_Campo] = []
    fechados: list[_Campo] = []
    simples = []
    for no in raiz.iter():
        nome = nome_local(no)
        if nome == "fldSimple":
            simples.append(no)
        elif nome == "fldChar":
            tipo = atributo(no, "fldCharType")
            if tipo == "begin":
                abertos.append(_Campo())
            if not abertos:
                continue
            abertos[-1].nos.append(no)
            abertos[-1].separado |= tipo == "separate"
            if tipo == "end":
                fechados.append(abertos.pop())
        elif nome == "instrText" and abertos:
            abertos[-1].instrucao += no.text or ""
            abertos[-1].nos.append(no)
        elif nome in _DESENHAVEIS:
            # O que está na instrução não é resultado, e a página não o mostra
            na_instrucao = next((c for c in abertos if not c.separado), None)
            if na_instrucao:
                na_instrucao.nos.append(no)
    for campo in fechados + abertos:
        classe = _classe_do_campo(campo.instrucao)
        if classe != "campo":
            for no in campo.nos:
                _remover(no)
        yield classe
    for no in simples:
        classe = _classe_do_campo(atributo(no, "instr"))
        if classe != "campo":
            _desembrulhar(no)
        yield classe


def _cortar_relacoes(pacote: Pacote) -> Iterator[str]:
    """Tira o que é ativo ou busca fora. O link clicável fica, porque só age se a pessoa pedir."""
    for parte in ["", *pacote.alcancadas()]:
        for relacao in pacote.relacoes(parte):
            if classe := _RELACOES_PROIBIDAS.get(relacao.tipo):
                yield classe
            elif relacao.externa and relacao.tipo == "hyperlink":
                yield "link"
                continue
            elif relacao.externa:
                yield "acao"
            else:
                continue
            _remover(relacao.no)


def _tem_texto(no: etree._Element) -> bool:
    return bool("".join(no.itertext()).strip())


def _contar(pacote: Pacote, parte: str) -> Iterator[str]:
    """O que esta parte carrega e a pipe não lê."""
    raiz, tipo = pacote.raizes[parte], pacote.tipos[parte]
    if tipo.endswith("properties+xml"):
        for no in raiz:
            if (nome_local(no) in _METADADOS or nome_local(no) == "property") and _tem_texto(no):
                yield "metadado"
    elif parte.startswith("customXml/") and not tipo.endswith("Properties+xml"):
        yield "metadado"
    elif "/glossary/" in parte and tipo.endswith("document.glossary+xml"):
        yield "texto_auxiliar"
    for no in raiz.iter():
        nome = nome_local(no)
        if nome == "comment":
            yield "anotacao"
        elif nome == "sdt":
            yield "campo"
        elif nome in ("docPr", "cNvPr") and (no.get("descr", "") + no.get("title", "")).strip():
            yield "texto_auxiliar"


def _partes_com_texto(pacote: Pacote) -> list[str]:
    partes = [p for p in pacote.alcancadas() if p in pacote.raizes and "/glossary/" not in p]
    com_texto = [p for p in partes if pacote.tipos[p].endswith(_COM_TEXTO)]
    return [pacote.principal, *(p for p in com_texto if p != pacote.principal)]


def preparar(pacote: Pacote) -> dict[str, int]:
    """Deixa o pacote na versão final e sem o que é ativo. Devolve o inventário."""
    contagem: Counter[str] = Counter()
    soltas = {p for p in pacote.partes if not p.endswith(".rels")} - set(pacote.alcancadas())
    contagem["anexo"] = len(soltas) - 1  # a lista de tipos nunca é alvo de relação
    contagem.update(_cortar_relacoes(pacote))
    for parte in _partes_com_texto(pacote):
        contagem["revisao"] += _versao_final(pacote.raizes[parte])
        contagem.update(classe for classe in _achatar_campos(pacote.raizes[parte]) if classe)
    for parte in pacote.alcancadas():
        if parte in pacote.raizes:
            contagem.update(_contar(pacote, parte))
    return dict(contagem)


_ESPACO = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}


def _texto(raiz: etree._Element) -> str:
    """Uma linha por parágrafo. A alternativa de um desenho só entra se disser outra coisa."""
    pedacos = []
    caminhada = etree.iterwalk(raiz, events=("start", "end"))
    ditos: dict[etree._Element, set[str]] = {}
    for evento, no in caminhada:
        nome = nome_local(no)
        if nome == "p":
            pedacos.append("\n")
        elif evento == "end":
            continue
        elif nome == "t":
            pedacos.append(no.text or "")
        elif nome in _ESPACO and nome_local(no.getparent()) == "r":
            pedacos.append(_ESPACO[nome])
        elif nome in ("Choice", "Fallback"):
            dito = "".join(t.text or "" for t in no.iter() if nome_local(t) == "t")
            irmaos = ditos.setdefault(no.getparent(), set())
            if dito in irmaos:
                caminhada.skip_subtree()
            irmaos.add(dito)
    return "\n".join(linha for linha in "".join(pedacos).splitlines() if linha.strip())


def texto(pacote: Pacote) -> str:
    return "\n".join(filter(None, (_texto(pacote.raizes[p]) for p in _partes_com_texto(pacote))))
