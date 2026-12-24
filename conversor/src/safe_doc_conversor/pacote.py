"""O pacote de um DOCX: lê o ZIP com limite, confere e regrava só o que o documento usa.

Os dois lados usam este módulo. O desenhista regrava o pacote antes de o LibreOffice o abrir, e o
conversor lê o original. O LibreOffice nunca recebe o ZIP que veio de fora: dois programas podem
entender um ZIP malformado de jeitos diferentes.
"""

from __future__ import annotations

import base64
import posixpath
import re
import zipfile
import zlib
from copy import deepcopy
from dataclasses import dataclass, field
from io import BytesIO
from itertools import count
from urllib.parse import unquote

from lxml import etree

from . import MAXIMO_DESCOMPACTADO, Rejeitado
from .nomes import e_svg, nome_local, tipo_da_relacao

MAXIMO_DE_PARTES = 2000
TIPOS = "[Content_Types].xml"
_DO_PACOTE = "{http://schemas.openxmlformats.org/package/2006/"
_DATA = (1980, 1, 1, 0, 0, 0)
_CIFRADA = 0x1
_ENDERECO_COMPLETO = re.compile(r"//|[^?#:]*[?#:]")
"""O LibreOffice fica só com o caminho, e ``file:///word/styles.xml`` o leva a uma parte do pacote.

A pipe não o imita: para ela o endereço não leva a parte nenhuma.
"""

_IMAGENS = (
    b"\x89PNG\r\n",
    b"\xff\xd8\xff",
    b"GIF8",
    b"BM",
    b"II*\0",
    b"MM\0*",
    b"II\xbc",  # HD Photo
    b"\xd7\xcd\xc6\x9a",  # WMF
    b"\x01\0\x09\0",  # WMF sem cabeçalho
)
_PRINCIPAIS = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    "application/vnd.ms-word.document.macroEnabled.main+xml",
}


def ler_xml(dados: bytes) -> etree._Element:
    """O formato proíbe DTD, e é por ela que entram entidade externa e expansão em cadeia.

    A imagem SVG costuma citar uma, e pode, se não define entidade.
    """
    leitor = etree.XMLParser(
        resolve_entities=False, no_network=True, remove_comments=True, remove_pis=True
    )
    try:
        raiz = etree.fromstring(dados, leitor)  # noqa: S320
    except etree.XMLSyntaxError:
        raise Rejeitado("ARQUIVO_ILEGIVEL") from None
    dtd = raiz.getroottree().docinfo.internalDTD
    if dtd is not None and (not e_svg(raiz) or any(True for _ in dtd.iterentities())):
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    return raiz


def _ler_lista(dados: bytes) -> etree._Element:
    """A lista de tipos ou uma de relações, que só têm elementos do próprio pacote."""
    raiz = ler_xml(dados)
    if any(
        not no.tag.startswith(_DO_PACOTE) or no.getparent() not in (None, raiz)
        for no in raiz.iter("*")
    ):
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    return raiz


def _ler_zip(caminho: str) -> dict[str, bytes]:
    partes: dict[str, bytes] = {}
    vistas = set()
    total = 0
    # O LibreOffice lê todo nome em UTF-8. Sem isto, o que não se declara assim seria outra parte
    with zipfile.ZipFile(caminho, metadata_encoding="utf-8") as pacote:
        pastas = [e for e in pacote.infolist() if e.is_dir()]
        if any(e.file_size or e.compress_size for e in pastas):
            raise Rejeitado("ARQUIVO_ILEGIVEL")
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


def _e_de_pontos(dados: bytes) -> bool:
    """Se começa como uma imagem dos formatos que a pipe conhece, fora o SVG."""
    return (
        dados.startswith(_IMAGENS)
        or (dados[:4] == b"RIFF" and dados[8:12] == b"WEBP")
        or (dados[:4] == b"\x01\0\0\0" and dados[40:44] == b" EMF")
    )


def _esta_no_svg(endereco: str) -> bool:
    """Se o endereço é de um pedaço do próprio SVG, ou é uma imagem de pontos gravada nele."""
    if not endereco or endereco.startswith("#"):
        return True
    tipo, _, gravada = endereco[:200].partition(";base64,")
    try:
        comeco = base64.b64decode("".join(gravada.split())[:60])
    except ValueError:  # com letra acentuada não é o erro do base64
        return False
    return tipo.startswith("data:") and _e_de_pontos(comeco)


@dataclass(frozen=True)
class Relacao:
    no: etree._Element
    nome: str
    tipo: str
    """Só o fim do endereço: ``hyperlink``, ``image``, ``oleObject``."""

    externa: bool
    endereco: str
    alvo: str
    """O nome da parte. Vazio na relação externa e no endereço que não é só um caminho."""


@dataclass
class Pacote:
    partes: dict[str, bytes]
    principal: str = ""
    raizes: dict[str, etree._Element] = field(default_factory=dict)
    """As partes em XML, já lidas."""

    tipos: dict[str, str] = field(default_factory=dict)
    _sem_caixa: dict[str, str] = field(init=False)

    def __post_init__(self) -> None:
        self._sem_caixa = {nome.lower(): nome for nome in self.partes}

    def relacoes(self, parte: str) -> list[Relacao]:
        raiz = self.raizes.get(_relacoes_de(parte))
        if raiz is None:
            return []
        pasta = posixpath.dirname(parte)
        encontradas = []
        for no in raiz:
            endereco = no.get("Target", "")
            modo = no.get("TargetMode", "Internal")
            if modo not in ("Internal", "External"):
                # "external" é de fora para uns programas e do pacote para o LibreOffice
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            tipo = no.get("Type", "").rsplit("/", 1)[-1]
            nome = no.get("Id", "")
            externa = modo == "External"
            so_caminho = not externa and not _ENDERECO_COMPLETO.match(endereco)
            alvo = self._parte_em(pasta, endereco) if so_caminho else ""
            encontradas.append(Relacao(no, nome, tipo, externa, endereco, alvo))
        return encontradas

    def acrescentar(self, parte: str, modelo: Relacao, dados: bytes, tipo: str = "") -> Relacao:
        """Uma parte nova, que ``parte`` aponta com uma relação do tipo do modelo, ou de outro."""
        ocupados = {*map(str.lower, self.partes), *(r.nome.lower() for r in self.relacoes(parte))}
        pasta = posixpath.dirname(parte)
        nomes = (f"nova{i}" for i in count())
        nome = next(n for n in nomes if not {n, posixpath.join(pasta, n).lower()} & ocupados)
        no = deepcopy(modelo.no)
        no.set("Id", nome)
        no.set("Target", nome)
        no.attrib.pop("TargetMode", None)
        if tipo:
            no.set("Type", tipo_da_relacao(tipo))
        modelo.no.getparent().append(no)
        self.partes[posixpath.join(pasta, nome)] = dados
        self._sem_caixa[posixpath.join(pasta, nome).lower()] = posixpath.join(pasta, nome)
        return self.relacoes(parte)[-1]

    def _parte_em(self, pasta: str, endereco: str) -> str:
        """O nome da parte no pacote, que não distingue maiúscula.

        O nome como está escrito vale antes do decodificado, como no LibreOffice. A barra
        invertida, que alguns programas gravam, vale como a comum.
        """
        nomes = [
            posixpath.normpath(posixpath.join("/", pasta, e)).lstrip("/")
            for e in (endereco, unquote(endereco), unquote(endereco).replace("\\", "/"))
        ]
        return next((p for n in nomes if (p := self._sem_caixa.get(n.lower()))), nomes[-1])

    def e_svg(self, parte: str) -> bool:
        return parte in self.raizes and e_svg(self.raizes[parte])

    def svg_busca_fora(self, parte: str) -> bool:
        """Se o SVG mostra o que não está nele. O link clicável não conta."""
        return any(
            nome_local(no) != "a" and chave.endswith("href") and not _esta_no_svg(endereco.strip())
            for no in self.raizes[parte].iter("*")
            for chave, endereco in no.items()
        )

    def e_imagem(self, parte: str) -> bool:
        return _e_de_pontos(self.partes[parte])

    def alcancadas(self) -> list[str]:
        """As partes que o documento usa, a partir da raiz, na ordem em que aparecem."""
        ordem: dict[str, None] = {}
        pilha = [""]
        while pilha:
            parte = pilha.pop()
            alvos = [r.alvo for r in self.relacoes(parte)]
            novas = [a for a in dict.fromkeys(alvos) if a not in ordem and self.e_conteudo(a)]
            ordem.update(dict.fromkeys(novas))
            pilha += reversed(novas)
        return list(ordem)

    def e_conteudo(self, parte: str) -> bool:
        """A lista de tipos e as de relações não são conteúdo, mesmo que uma relação as aponte."""
        return parte in self.partes and parte != TIPOS and not parte.endswith(".rels")

    def soltas(self) -> set[str]:
        """O que veio no pacote e nenhuma relação usa."""
        return {p for p in self.partes if self.e_conteudo(p)} - set(self.alcancadas())

    def listas_sem_dona(self) -> int:
        donas = {_relacoes_de(p) for p in ["", *filter(self.e_conteudo, self.partes)]}
        return sum(p.endswith(".rels") and p not in donas for p in self.partes)

    def _acertar_enderecos(self, parte: str) -> None:
        """O LibreOffice não entende todo jeito de escrever um endereço, e pularia a parte."""
        for relacao in self.relacoes(parte):
            if relacao.alvo in self.partes:
                pasta = posixpath.dirname(parte)
                relacao.no.set("Target", posixpath.relpath(relacao.alvo, pasta or "."))

    def bytes(self, *, acertar: bool = True) -> bytes:
        """O pacote regravado, só com o que é alcançado."""
        usadas = self.alcancadas()
        for parte in ["", *usadas] if acertar else []:
            self._acertar_enderecos(parte)
        relacoes = [r for r in map(_relacoes_de, ["", *usadas]) if r in self.raizes]
        saida = BytesIO()
        with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
            for nome in dict.fromkeys([TIPOS, *relacoes, *usadas]):
                raiz = self.raizes.get(nome)
                dados = self.partes[nome]
                # A imagem vai como veio. Reescrita, ela pode mostrar outra coisa
                if raiz is not None and not e_svg(raiz):
                    dados = etree.tostring(
                        raiz, xml_declaration=True, encoding="UTF-8", standalone=True
                    )
                pacote.writestr(zipfile.ZipInfo(nome, _DATA), dados, zipfile.ZIP_DEFLATED)
        return saida.getvalue()


def _tipos(raiz: etree._Element, nomes: list[str]) -> dict[str, str]:
    """O tipo declarado. Nome de parte não distingue maiúscula."""
    por_extensao, por_parte = {}, {}
    for no in raiz:
        if nome_local(no) == "Default":
            por_extensao[no.get("Extension", "").lower()] = no.get("ContentType", "")
        else:
            nome = no.get("PartName", "").lstrip("/").lower()
            por_parte.setdefault(unquote(nome), no.get("ContentType", ""))
            por_parte[nome] = no.get("ContentType", "")
    padrao = {n: por_extensao.get(n.rpartition(".")[2].lower(), "") for n in nomes}
    return {n: por_parte.get(n.lower(), padrao[n]) for n in nomes}


def _ler_se_for_xml(pacote: Pacote, nome: str) -> etree._Element | None:
    """O conteúdo decide. O tipo declarado só diz se um XML quebrado é erro ou é outra coisa."""
    if pacote.e_imagem(nome):
        return None
    if nome.endswith(".rels"):
        return _ler_lista(pacote.partes[nome])
    try:
        return ler_xml(pacote.partes[nome])
    except Rejeitado:
        tipo = pacote.tipos[nome].lower()
        if tipo.endswith("xml") or b"<!DOCTYPE" in pacote.partes[nome]:
            raise
        return None


def abrir(caminho: str) -> Pacote:
    try:
        partes = _ler_zip(caminho)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, ValueError, OSError):
        raise Rejeitado("ARQUIVO_ILEGIVEL") from None
    if TIPOS not in partes:
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    pacote = Pacote(partes)
    pacote.raizes[TIPOS] = _ler_lista(partes[TIPOS])
    pacote.tipos = _tipos(pacote.raizes[TIPOS], list(partes))
    for nome in partes:
        if nome != TIPOS and (raiz := _ler_se_for_xml(pacote, nome)) is not None:
            pacote.raizes[nome] = raiz
    for nome in [n for n in pacote.raizes if n.endswith(".rels")]:
        # Nome repetido deixaria cada programa seguir uma relação
        nomes = [no.get("Id") for no in pacote.raizes[nome] if no.get("Id")]
        if len(nomes) != len(set(nomes)):
            raise Rejeitado("ARQUIVO_ILEGIVEL")
    principais = [r.alvo for r in pacote.relacoes("") if r.tipo == "officeDocument"]
    if len(principais) != 1 or pacote.tipos.get(principais[0]) not in _PRINCIPAIS:
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    pacote.principal = principais[0]
    raiz = pacote.raizes.get(pacote.principal)
    if raiz is None or nome_local(raiz) != "document":
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    return pacote
