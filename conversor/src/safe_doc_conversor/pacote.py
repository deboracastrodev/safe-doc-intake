"""O pacote de um DOCX: lê o ZIP com limite, confere e regrava só o que o documento usa.

Os dois lados usam este módulo. O desenhista regrava o pacote antes de o LibreOffice o abrir, e o
conversor lê o original. O LibreOffice nunca recebe o ZIP que veio de fora: dois programas podem
entender um ZIP malformado de jeitos diferentes.
"""

from __future__ import annotations

import posixpath
import zipfile
import zlib
from dataclasses import dataclass, field
from io import BytesIO
from urllib.parse import unquote

from lxml import etree

from . import MAXIMO_DESCOMPACTADO, Rejeitado

MAXIMO_DE_PARTES = 2000
TIPOS = "[Content_Types].xml"
_DATA = (1980, 1, 1, 0, 0, 0)
_CIFRADA = 0x1
_PRINCIPAIS = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    "application/vnd.ms-word.document.macroEnabled.main+xml",
}


def nome_local(no: etree._Element) -> str:
    """Sem o espaço de nomes: o formato estrito do DOCX usa outro, com os mesmos nomes."""
    return etree.QName(no).localname


def atributo(no: etree._Element, nome: str) -> str:
    return next((v for k, v in no.attrib.items() if etree.QName(k).localname == nome), "")


def ler_xml(dados: bytes) -> etree._Element:
    leitor = etree.XMLParser(
        resolve_entities=False, no_network=True, remove_comments=True, remove_pis=True
    )
    try:
        raiz = etree.fromstring(dados, leitor)  # noqa: S320
    except etree.XMLSyntaxError:
        raise Rejeitado("ARQUIVO_ILEGIVEL") from None
    # O formato proíbe DTD, e é por ela que entram entidade externa e expansão em cadeia
    if raiz.getroottree().docinfo.internalDTD is not None:
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    return raiz


def _ler_zip(caminho: str) -> dict[str, bytes]:
    partes: dict[str, bytes] = {}
    vistas = set()
    total = 0
    with zipfile.ZipFile(caminho) as pacote:
        entradas = [e for e in pacote.infolist() if not e.is_dir()]
        if len(entradas) > MAXIMO_DE_PARTES:
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        for entrada in entradas:
            nome = entrada.filename
            # O formato não distingue maiúscula. Nome repetido deixaria cada programa ler um
            if nome.lower() in vistas or nome != posixpath.normpath(f"/{nome}").lstrip("/"):
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            vistas.add(nome.lower())
            if entrada.flag_bits & _CIFRADA:
                raise Rejeitado("ARQUIVO_CIFRADO")
            if entrada.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            # Conta o que sai, e não o tamanho que o arquivo declara
            with pacote.open(entrada) as fluxo:
                partes[nome] = fluxo.read(MAXIMO_DESCOMPACTADO - total + 1)
            total += len(partes[nome])
            if total > MAXIMO_DESCOMPACTADO:
                raise Rejeitado("DESCOMPRESSAO_EXCEDIDA")
    return partes


def _relacoes_de(parte: str) -> str:
    pasta, nome = posixpath.split(parte)
    return posixpath.join(pasta, "_rels", f"{nome}.rels")


@dataclass(frozen=True)
class Relacao:
    no: etree._Element
    tipo: str
    """Só o fim do endereço: ``hyperlink``, ``image``, ``oleObject``."""

    externa: bool
    alvo: str
    """Nome da parte, quando a relação é interna."""


@dataclass
class Pacote:
    partes: dict[str, bytes]
    principal: str = ""
    raizes: dict[str, etree._Element] = field(default_factory=dict)
    """As partes em XML, já lidas."""

    tipos: dict[str, str] = field(default_factory=dict)

    def relacoes(self, parte: str) -> list[Relacao]:
        raiz = self.raizes.get(_relacoes_de(parte))
        if raiz is None:
            return []
        pasta = posixpath.dirname(parte)
        encontradas = []
        for no in raiz:
            endereco = no.get("Target", "")
            alvo = posixpath.normpath(posixpath.join("/", pasta, unquote(endereco))).lstrip("/")
            externa = no.get("TargetMode", "").lower() == "external"
            tipo = no.get("Type", "").rsplit("/", 1)[-1]
            encontradas.append(Relacao(no, tipo, externa, alvo))
        return encontradas

    def alcancadas(self) -> list[str]:
        """As partes que o documento usa, a partir da raiz, na ordem em que aparecem."""
        ordem: dict[str, None] = {}
        pilha = [""]
        while pilha:
            parte = pilha.pop()
            alvos = [r.alvo for r in self.relacoes(parte) if not r.externa]
            novas = [a for a in dict.fromkeys(alvos) if a in self.partes and a not in ordem]
            ordem.update(dict.fromkeys(novas))
            pilha += reversed(novas)
        return list(ordem)

    def bytes(self) -> bytes:
        """O pacote regravado, só com o que é alcançado."""
        usadas = self.alcancadas()
        relacoes = [r for r in map(_relacoes_de, ["", *usadas]) if r in self.raizes]
        saida = BytesIO()
        with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
            for nome in dict.fromkeys([TIPOS, *relacoes, *usadas]):
                raiz = self.raizes.get(nome)
                dados = self.partes[nome]
                if raiz is not None:
                    dados = etree.tostring(
                        raiz, xml_declaration=True, encoding="UTF-8", standalone=True
                    )
                pacote.writestr(zipfile.ZipInfo(nome, _DATA), dados, zipfile.ZIP_DEFLATED)
        return saida.getvalue()


def _tipos(raiz: etree._Element, nomes: list[str]) -> dict[str, str]:
    por_extensao, por_parte = {}, {}
    for no in raiz:
        if nome_local(no) == "Default":
            por_extensao[no.get("Extension", "").lower()] = no.get("ContentType", "")
        else:
            por_parte[unquote(no.get("PartName", "")).lstrip("/")] = no.get("ContentType", "")
    return {n: por_parte.get(n, por_extensao.get(n.rpartition(".")[2].lower(), "")) for n in nomes}


def abrir(caminho: str) -> Pacote:
    try:
        partes = _ler_zip(caminho)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, ValueError, OSError):
        raise Rejeitado("ARQUIVO_ILEGIVEL") from None
    if TIPOS not in partes:
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    pacote = Pacote(partes)
    pacote.raizes[TIPOS] = ler_xml(partes[TIPOS])
    pacote.tipos = _tipos(pacote.raizes[TIPOS], list(partes))
    for nome, dados in partes.items():
        if nome != TIPOS and (nome.endswith(".rels") or pacote.tipos[nome].endswith("xml")):
            pacote.raizes[nome] = ler_xml(dados)
    principais = [r.alvo for r in pacote.relacoes("") if r.tipo == "officeDocument"]
    if len(principais) != 1 or pacote.tipos.get(principais[0]) not in _PRINCIPAIS:
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    pacote.principal = principais[0]
    if pacote.principal not in pacote.raizes:
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    return pacote
