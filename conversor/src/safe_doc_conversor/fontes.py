"""As fontes embutidas num DOCX, por onde a página pode mostrar uma letra e declarar outra.

Na cópia que vai ao desenho, cada família ganha um nome que só ela tem, e cada arquivo, o estilo que
o DOCX declara. Com o nome original, o LibreOffice podia usar a fonte instalada de mesmo nome, ou
tomar duas fontes por uma, e em nenhum dos casos avisava.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from lxml import etree

from . import MAXIMO_DESCOMPACTADO, Rejeitado, sfnt
from .marcas import filho, remover
from .nomes import atributo, do_texto, escrever_atributo, ligacao, nome_da_ligacao
from .pacote import Pacote, Relacao

MAXIMO_DE_ESTILOS = 400
_EMBARALHADOS = 32
"""O DOCX embaralha só o começo do arquivo, com uma chave que ele mesmo traz."""

_CHAVE = re.compile(r"\{[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}\}", re.IGNORECASE)
_SEM_CHAVE = "{00000000-0000-0000-0000-000000000000}"
_NOMEIAM = {"ascii", "hAnsi", "eastAsia", "cs", "typeface", "font"}
"""Os atributos em que o texto, o tema e as formas dizem o nome da fonte."""

_NO_ESTILO = re.compile(r"(font-family:\s*)([\"']?)([^\"';]+)\2")
"""A forma antiga o diz no meio de outras coisas."""


@dataclass(frozen=True)
class _Uso:
    """Uma família e um estilo da lista de fontes, com o arquivo que os preenche."""

    no: etree._Element
    relacao: Relacao
    familia: str = ""
    nome: str = ""
    """O que a família tem na cópia."""

    conteudo: bytes = b""
    """Pronto para o desenho. Vazio, a fonte não se confere."""

    @property
    def lugar(self) -> tuple[str, str]:
        return self.familia, do_texto(self.no)


def _so_letras(nome: str) -> str:
    return "".join(filter(str.isalnum, nome))


class _Nomes(dict[str, str]):
    """O nome novo de cada família. Caixa não distingue uma da outra, e espaço e pontuação, sim.

    O LibreOffice ignora os dois ao procurar uma fonte, e o Word, não. A referência que só difere
    neles vale quando leva a uma família só.
    """

    def __init__(self, nomes: dict[str, str]) -> None:
        super().__init__(nomes)
        self._por_letras = defaultdict(set)
        for familia, nome in nomes.items():
            self._por_letras[_so_letras(familia)].add(nome)

    def de(self, referencia: str) -> str | None:
        """``+mn-lt`` e os outros com ``+`` não são nome: apontam para uma fonte do tema."""
        if referencia.startswith("+"):
            return None
        familia = referencia.casefold()
        letras = _so_letras(familia)
        parecidos = self._por_letras.get(letras, ()) if letras else ()
        return self.get(familia) or (next(iter(parecidos)) if len(parecidos) == 1 else None)


def _as_claras(dados: bytes, chave: str) -> bytes:
    if not _CHAVE.fullmatch(chave):
        raise ValueError
    mascara = bytes.fromhex(re.sub("[{}-]", "", chave))[::-1] * 2
    comeco = zip(dados[:_EMBARALHADOS], mascara, strict=True)  # arquivo curto também é ValueError
    return bytes(a ^ b for a, b in comeco) + dados[_EMBARALHADOS:]


def _usos(
    pacote: Pacote, lista: str, nos: list[etree._Element], *, renomear: bool = True
) -> Iterator[_Uso]:
    """O que a lista aponta. O estilo que aponta para nada não conta: nada foi embutido."""
    if len(nos) > MAXIMO_DE_ESTILOS:
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    relacoes = {r.nome: r for r in pacote.relacoes(lista)}
    nomes: dict[str, str] = {}
    total = 0
    for no in nos:
        relacao = relacoes.get(ligacao(no))
        if relacao is None:
            continue
        if relacao.externa or relacao.alvo not in pacote.partes:
            # O LibreOffice pode achar a fonte, e a página perderia o que ela mostra
            raise Rejeitado("PAGINA_DIVERGENTE")
        fonte, dados = no.getparent(), pacote.partes[relacao.alvo]
        familia = atributo(fonte, "name").casefold()
        try:
            if do_texto(fonte) != "font" or not familia:
                raise ValueError
            novo = f"Embutida {len(nomes) + 1}" if renomear else atributo(fonte, "name")
            nome = nomes.setdefault(familia, novo)
            claras = _as_claras(dados, atributo(no, "fontKey", _SEM_CHAVE))
            uso = _Uso(no, relacao, familia, nome, sfnt.pronta(claras, do_texto(no), nome))
        except ValueError:
            uso = _Uso(no, relacao)
        # Uma parte só, apontada por muitos estilos, viraria muitas
        total += max(len(dados), len(uso.conteudo))
        if total > MAXIMO_DESCOMPACTADO:
            raise Rejeitado("DESCOMPRESSAO_EXCEDIDA")
        yield uso


def _separar(usos: list[_Uso]) -> tuple[list[_Uso], list[_Uso]]:
    """As que servem, uma por família e estilo, e as que não.

    Não serve a que não se confere nem a ambígua: com duas diferentes para a mesma família e
    estilo, cada programa mostraria uma.
    """
    conteudos = defaultdict(set)
    for uso in usos:
        conteudos[uso.lugar].add(uso.conteudo)
    boas = {u.lugar: u for u in usos if u.conteudo and len(conteudos[u.lugar]) == 1}
    return list(boas.values()), [uso for uso in usos if uso.lugar not in boas]


def _trocar_nomes(pacote: Pacote, lista: str, boas: list[_Uso]) -> None:
    embutidas = _Nomes({uso.familia: uso.nome for uso in boas})
    substituidas = {}
    for fonte in pacote.raizes[lista].iter("*"):
        # A fonte que falta na máquina pode dizer que outra a substitui
        troca = filho(fonte, "altName") if do_texto(fonte) == "font" else None
        for outra in atributo(troca, "val").split(",") if troca is not None else []:
            if nome := embutidas.de(outra):
                substituidas.setdefault(atributo(fonte, "name").casefold(), nome)
    nomes = _Nomes(substituidas | embutidas)

    def no_estilo(achado: re.Match[str]) -> str:
        antes, aspas, nome = achado.groups()
        return f"{antes}{aspas}{nomes.de(nome.strip()) or nome}{aspas}"

    for raiz in pacote.raizes.values():
        for no in raiz.iter("*"):
            for atual, valor in no.attrib.items():
                if etree.QName(atual).localname in _NOMEIAM:
                    no.set(atual, nomes.de(valor) or valor)
                elif atual == "style":
                    no.set(atual, _NO_ESTILO.sub(no_estilo, valor))


def _refazer(pacote: Pacote, lista: str, boas: list[_Uso]) -> set[str]:
    """Escreve de novo o que a lista aponta, um arquivo por estilo. Devolve as partes novas."""
    raiz = pacote.raizes[lista]
    espaco = f"{{{etree.QName(raiz).namespace}}}"
    novas = set()
    familias: dict[str, etree._Element] = {}
    for uso in boas:
        if uso.nome not in familias:
            familias[uso.nome] = etree.SubElement(
                raiz, f"{espaco}font", {f"{espaco}name": uso.nome}
            )
        nova = pacote.acrescentar(lista, uso.relacao, uso.conteudo)
        etree.SubElement(familias[uso.nome], uso.no.tag, {nome_da_ligacao(uso.no): nova.nome})
        novas.add(nova.alvo)
    return novas


def _estilos(raiz: etree._Element | None) -> list[etree._Element]:
    """Os elementos de uma lista de fontes que apontam para um arquivo."""
    if raiz is None or do_texto(raiz) != "fonts":
        return []
    return [no for no in raiz.iter("*") if do_texto(no) in sfnt.ESTILOS]


def preparar_original(pacote: Pacote) -> set[str]:
    """As fontes do documento que serve de testemunha. Devolve as partes delas.

    A que se confere é regravada com o nome que tem, porque o LibreOffice a ignoraria pela licença
    ou pelo peso. A outra fica como veio: tirada, o que ela escondia apareceria nas duas páginas.
    """
    partes = set()
    for lista in pacote.alcancadas():
        nos = _estilos(pacote.raizes.get(lista))
        for uso in _separar(list(_usos(pacote, lista, nos, renomear=False)))[0]:
            nova = pacote.acrescentar(lista, uso.relacao, uso.conteudo)
            escrever_atributo(uso.no, "fontKey", _SEM_CHAVE)
            uso.no.set(nome_da_ligacao(uso.no), nova.nome)
        citadas = set(map(ligacao, nos))
        partes |= {r.alvo for r in pacote.relacoes(lista) if r.nome in citadas}
    return partes


def preparar(pacote: Pacote) -> tuple[set[str], Counter[str]]:
    """Deixa as fontes prontas para o desenho. Devolve as partes novas e o que contar.

    Só a lista do documento vai ao desenho. A do glossário, que nenhuma página mostra, é conferida e
    sai. A fonte que nenhum estilo aponta não passa por aqui.
    """
    do_documento = [
        r.alvo for r in pacote.relacoes(pacote.principal) if r.tipo == "fontTable" and not r.externa
    ]
    if len(do_documento) > 1:  # cada programa leria uma
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    novas: set[str] = set()
    contagem: Counter[str] = Counter()
    for lista in pacote.alcancadas():
        nos = _estilos(pacote.raizes.get(lista))
        usos = list(_usos(pacote, lista, nos))
        boas, ruins = _separar(usos)
        contagem.update(fonte=len(boas), anexo=len({uso.relacao.alvo for uso in ruins}))
        if boas and lista in do_documento:
            _trocar_nomes(pacote, lista, boas)
        for no in nos:
            remover(no.getparent() if do_texto(no.getparent()) == "font" else no)
        if boas and lista in do_documento:
            novas |= _refazer(pacote, lista, boas)
        for uso in usos:
            remover(uso.relacao.no)
    return novas, contagem
