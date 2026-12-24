"""O DOCX por dentro: a versão final, sem o que é ativo, o texto que ele declara e o inventário.

``preparar`` altera o pacote e conta o que achou. O desenhista usa o pacote alterado, e o
conversor, a contagem e o texto. Como os dois chamam a mesma função, o texto declarado e a página
desenhada vêm da mesma versão do documento. ``so_desativar`` faz a outra versão, a do original.

O papel de cada parte sai do conteúdo e de quem a usa, e não do tipo que o arquivo declara nem do
nome da relação: o LibreOffice ignora os dois, e um rótulo falso esconderia a parte do laudo.
"""

from __future__ import annotations

import base64
import io
import re
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import unquote

from lxml import etree

from . import Rejeitado, fontes
from .arvore import filho, ligado, remover, somar
from .campos import (
    desativar_campos,
    exigir_campos_inteiros,
    limpar_campos,
    valores_que_mudam,
)
from .marcas import limpar
from .nomes import (
    COM_IMAGEM,
    atributo,
    da_equacao,
    do_desenho,
    do_texto,
    do_vml,
    escrito,
    ligacao,
    ligacoes,
    nome_local,
    tirar_estranhos,
    trocar_imagem,
)
from .pacote import Pacote, Relacao
from .pedacos import exigir_forma_inteira, exigir_inteiro, tirar

_NA_PAGINA = {"footnotes", "endnotes", "chartSpace", "dataModel"}
"""Raízes das partes que a página mostra, além do corpo, dos cabeçalhos e dos rodapés."""

_COM_CAMPOS = {"comments", "document", "endnotes", "footnotes", "ftr", "hdr"}

_DO_FORMATO = _NA_PAGINA | {
    "Properties",
    "colorStyle",
    "colorsDef",
    "chartStyle",
    "comments",
    "commentsEx",
    "commentsExtensible",
    "commentsIds",
    "coreProperties",
    "datastoreItem",
    "document",
    "drawing",
    "fonts",
    "ftr",
    "hdr",
    "layoutDef",
    "numbering",
    "people",
    "settings",
    "styleDef",
    "styles",
    "svg",
    "theme",
    "webSettings",
}
"""Raízes que o formato conhece. Qualquer outra conta como metadado."""

_RELACOES_PROIBIDAS = {
    "aFChunk": "anexo",
    "oleObject": "anexo",
    "package": "anexo",
    "subDocument": "anexo",
    "vbaProject": "script",
    "wordVbaData": "script",
    "control": "script",
    "activeXControlBinary": "script",
}
_ATIVOS = {"altChunk": "anexo", "subDoc": "anexo"}
"""O elemento ativo que sai, com a classe do que ele embute."""

_OPCOES = {"", "altChunkPr", "matchSrc"}
"""O que do formato pode estar dentro deles. O vazio é o que não é do texto."""

_ATIVOS_A_VISTA = {"OLEObject", "control"}
"""O LibreOffice mostra o que eles embutem, e não a prévia que trazem."""

_PELO_TIPO = {
    "comments",
    "endnotes",
    "fontTable",
    "footnotes",
    "numbering",
    "settings",
    "styles",
    "stylesWithEffects",
    "theme",
}
"""As relações que nenhum elemento usa. O LibreOffice procura a parte pelo tipo da relação."""

_SEM_DESENHO = {
    "attachedTemplate",
    "audioFile",
    "dataSource",
    "externalData",
    "headerSource",
    "hlinkClick",
    "hlinkHover",
    "hyperlink",
    "imgLayer",
    "printerSettings",
    "saveThroughXslt",
    "snd",
    "videoFile",
}
"""Os elementos que usam uma relação e não mostram nada com ela."""

_PREENCHEM = {"fill", "stroke"}
_SMARTART = "dataModel"
_ENDERECO_COMPLETO = re.compile(r"//|[^?#:]*[?#:]")
"""O LibreOffice fica só com o caminho, e ``file:///word/styles.xml`` leva a uma parte do pacote."""

_BRANCO = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAgAAAAIAAQAAAADcA+lXAAAAjElEQVR42u3MMQ0AAAwDoPo33YrYtQQEkB5FIBAI"
    "BAKBQCAQCAQCgUAgEAgEAoFAIBAIBAKBQCAQCAQCgUAgEAgEAoFAIBAIBAKBQCAQCAQCgUAgEAgEAoFAIBAIBAKB"
    "QCAQCAQCgUAgEAgEAoFAIBAIBAKBQCAQCAQCgUAgEAgEAoFAIBAIBAKB4HcwNvqHcg2WKzYAAAAASUVORK5CYII="
)
"""Uma imagem PNG de 512 pontos de lado. Com um ponto só, o preenchimento em mosaico não termina."""

_MODELO_LOCAL = re.compile(r"(?:file:///)?[A-Za-z]:[\\/]")
"""O modelo no disco de quem escreveu. Com servidor no endereço, é busca de fora."""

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
_NOTAS = {"footnote": "footnoteReference", "endnote": "endnoteReference"}
_CABECALHOS = {"headerReference", "footerReference"}
_TIPOS_DE_PAGINA = {"default", "even", "first"}


def _raiz(pacote: Pacote, parte: str) -> str:
    raiz = pacote.raizes.get(parte)
    return "" if raiz is None else nome_local(raiz)


# O que é ativo


def _tirar_elementos(pacote: Pacote, parte: str) -> dict[str, str]:
    """Tira da parte o que embute ou chama. Devolve a classe de cada relação que ele usava.

    O LibreOffice não pode receber o que é ativo, e por isso ele falta também na página do original.
    O que apareceria nela rejeita o arquivo: a comparação das duas páginas não o veria.
    """
    if (raiz := pacote.raizes.get(parte)) is None:
        return {}
    nomes = {no: do_texto(no) or do_desenho(no) for no in raiz.iter("*")}
    if not _ATIVOS_A_VISTA.isdisjoint(nomes.values()):
        raise Rejeitado("PAGINA_DIVERGENTE")
    ativos = {no: nome for no, nome in nomes.items() if nome in _ATIVOS}
    alvos = {r.nome: r.alvo for r in pacote.relacoes(parte)}
    for no, nome in ativos.items():
        dados = pacote.partes.get(alvos.get(ligacao(no), ""))
        # Os estilos do DOCX embutido valem no de fora, e sem eles o texto que escondiam aparece
        if nome == "altChunk" and (dados is None or zipfile.is_zipfile(io.BytesIO(dados))):
            raise Rejeitado("PAGINA_DIVERGENTE")
        if any(do_texto(f) not in _OPCOES or da_equacao(f) for f in no.iterdescendants()):
            raise Rejeitado("PAGINA_DIVERGENTE")
    tirar(raiz, ativos)
    return {ligacao(no): _ATIVOS[nome] for no, nome in ativos.items()}


def _tirar_imagens_de_fora(pacote: Pacote, parte: str, *, cobrir: bool) -> None:
    """Tira de cada desenho a ligação com a imagem que está fora do arquivo.

    Com ``cobrir``, uma branca fica no lugar da que não traz cópia, porque outro programa pode
    buscar a de fora, e ela taparia o que há embaixo. Sem isso, nada fica, como no LibreOffice sem
    rede. O preenchimento só perde a ligação: por baixo dele há a cor da forma.
    """
    relacoes = {r.nome: r for r in pacote.relacoes(parte)}
    branca = None
    for no in list(pacote.raizes[parte].iter("*")) if parte in pacote.raizes else []:
        if nome_local(no) not in COM_IMAGEM:
            continue
        usadas = {c: relacoes[nome] for c, nome in ligacoes(no).items() if nome in relacoes}
        de_fora = [chave for chave, relacao in usadas.items() if relacao.externa]
        for chave in de_fora:
            del no.attrib[chave]
        tem_copia = any(not r.externa and r.alvo in pacote.partes for r in usadas.values())
        if cobrir and de_fora and not tem_copia and nome_local(no) not in _PREENCHEM:
            branca = branca or pacote.acrescentar(parte, usadas[de_fora[0]], _BRANCO, "image")
            trocar_imagem(no, branca.nome)


def _classe_da_relacao(pacote: Pacote, relacao: Relacao) -> str | None:
    """A classe do que precisa sair, ou nada quando a relação fica. A fonte se decide antes."""
    if classe := _RELACOES_PROIBIDAS.get(relacao.tipo):
        return classe
    if relacao.externa:
        if relacao.tipo == "hyperlink":
            return None
        local = relacao.tipo == "attachedTemplate"
        return "metadado" if local and _MODELO_LOCAL.match(unquote(relacao.endereco)) else "acao"
    if relacao.alvo not in pacote.partes:
        return None
    if _raiz(pacote, relacao.alvo) == "glossaryDocument":
        return "texto_auxiliar"
    if pacote.e_svg(relacao.alvo) and pacote.svg_busca_fora(relacao.alvo):
        return "acao"
    if relacao.alvo in pacote.raizes or pacote.e_imagem(relacao.alvo):
        return None
    return "metadado" if relacao.tipo == "printerSettings" else "anexo"


def _usos(pacote: Pacote, parte: str) -> dict[str, set[str]]:
    """Por relação da parte, o nome dos elementos que a usam."""
    usos: dict[str, set[str]] = defaultdict(set)
    for no in pacote.raizes[parte].iter("*") if parte in pacote.raizes else []:
        for relacao in ligacoes(no).values():
            usos[relacao].add(nome_local(no))
    for diagrama in {r.alvo for r in pacote.relacoes(parte)}:
        # O modelo do SmartArt diz o desenho pronto dele com uma relação de quem o usa
        for no in pacote.raizes[diagrama].iter("*") if _raiz(pacote, diagrama) == _SMARTART else []:
            usos[no.get("relId", "")].add(nome_local(no))
    return usos


def _muda_a_pagina(pacote: Pacote, relacao: Relacao, sai: bool, quem_usa: set[str]) -> bool:
    """Se as duas páginas perdem algo que o LibreOffice mostraria com esta relação.

    A parte que falta conta como a que sai. A pipe pode só não ter entendido o endereço, e o
    LibreOffice aceita uns que não são do formato. A imagem ele procura pelo nome exato, e há
    documento honesto que aponta para uma que não existe.
    """
    mostram = quem_usa - _SEM_DESENHO
    if sai or relacao.externa or pacote.e_lista(relacao.alvo):
        return bool(mostram) or relacao.tipo in _PELO_TIPO
    if relacao.alvo not in pacote.partes or _ENDERECO_COMPLETO.match(relacao.endereco):
        return not mostram <= COM_IMAGEM or relacao.tipo in _PELO_TIPO
    # Um XML pode ser também uma imagem, e regravado deixaria de ser
    regravada = relacao.alvo in pacote.raizes and not pacote.e_svg(relacao.alvo)
    return regravada and not mostram.isdisjoint(COM_IMAGEM)


def _cortar_relacoes(pacote: Pacote, embutidas: set[str], *, cobrir: bool) -> Iterator[str]:
    """Tira o que é ativo ou busca fora. O link clicável fica, e conta. A fonte só fica.

    Só sai o que não muda a página. O resto rejeita o arquivo.
    """
    for parte in ["", *pacote.alcancadas()]:
        por_elemento = _tirar_elementos(pacote, parte)
        _tirar_imagens_de_fora(pacote, parte, cobrir=cobrir)
        usos = _usos(pacote, parte)
        for relacao in pacote.relacoes(parte):
            if relacao.alvo in embutidas and not relacao.externa:
                continue
            classe = _classe_da_relacao(pacote, relacao)
            if classe in (None, "acao") and relacao.nome in por_elemento:
                classe = por_elemento[relacao.nome]
            if _muda_a_pagina(pacote, relacao, bool(classe), usos.get(relacao.nome, set())):
                raise Rejeitado("PAGINA_DIVERGENTE")
            if classe:
                yield classe
                remover(relacao.no)
            elif relacao.externa:
                yield "link"


# Cabeçalhos, rodapés e notas


@dataclass(frozen=True)
class _Secao:
    capa: bool
    """A primeira página tem cabeçalho e rodapé próprios."""

    partes: dict[tuple[str, str], str]
    """Por elemento e tipo de página, a parte. O que a seção não diz vem da anterior."""


def _secoes(pacote: Pacote) -> list[_Secao]:
    alvos = {r.nome: r.alvo for r in pacote.relacoes(pacote.principal) if not r.externa}
    secoes: list[_Secao] = []
    herdadas: dict[tuple[str, str], str] = {}
    for no in pacote.raizes[pacote.principal].iter():
        if do_texto(no) != "sectPr":
            continue
        proprias = {
            (do_texto(f), atributo(f, "type") or "default"): alvos.get(ligacao(f), "")
            for f in no
            if do_texto(f) in _CABECALHOS
        }
        if not _TIPOS_DE_PAGINA.issuperset(tipo for _, tipo in proprias):
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        herdadas = herdadas | proprias
        secoes.append(_Secao(ligado(filho(no, "titlePg")), herdadas))
    return secoes


def _pares_diferentes(pacote: Pacote) -> bool:
    configuracoes = (
        pacote.raizes[p] for p in pacote.alcancadas() if _raiz(pacote, p) == "settings"
    )
    return any(ligado(filho(raiz, "evenAndOddHeaders")) for raiz in configuracoes)


def _cabecalhos_em_uso(pacote: Pacote, paginas: int = 0) -> dict[str, None]:
    """Os cabeçalhos e rodapés que alguma página mostra.

    Com uma página só, valem os da primeira seção, e só os da capa quando ela os tem.
    """
    pares = _pares_diferentes(pacote)
    em_uso: dict[str, None] = {}
    secoes = _secoes(pacote)
    for secao in secoes[:1] if paginas == 1 else secoes:
        tipos = {"default"}
        if paginas == 1 and secao.capa:
            tipos = {"first"}
        elif paginas != 1:
            tipos |= {"first"} if secao.capa else set()
            tipos |= {"even"} if pares else set()
        em_uso |= {p: None for (_, tipo), p in secao.partes.items() if tipo in tipos and p}
    return em_uso


def _tirar_cabecalhos_sem_uso(pacote: Pacote) -> int:
    """Devolve quantos dos que saíram tinham texto."""
    em_uso = _cabecalhos_em_uso(pacote)
    saem = {p for secao in _secoes(pacote) for p in secao.partes.values() if p} - set(em_uso)
    saem |= {p for p in pacote.alcancadas() if _raiz(pacote, p) in ("hdr", "ftr")} - set(em_uso)
    textos = [pacote.raizes[p] for p in saem if p in pacote.raizes]
    for raiz in textos:
        exigir_campos_inteiros(raiz)
    relacoes = pacote.relacoes(pacote.principal)
    nomes = {r.nome for r in relacoes if r.alvo in saem and not r.externa}
    for no in list(pacote.raizes[pacote.principal].iter()):
        if do_texto(no) in _CABECALHOS and ligacao(no) in nomes:
            remover(no)
    for relacao in relacoes:
        if relacao.nome in nomes:
            remover(relacao.no)
    return sum(bool(_texto(raiz)) for raiz in textos)


def _tirar_notas_sem_uso(pacote: Pacote, partes: list[str]) -> int:
    """O LibreOffice liga nota e chamada pela ordem: uma nota sem chamada desloca as outras.

    Por isso conta também a vazia: a página dele e a de outro programa mostram notas diferentes.
    """
    chamadas = {
        (do_texto(no), atributo(no, "id")) for parte in partes for no in pacote.raizes[parte].iter()
    }
    tiradas = 0
    for parte in partes:
        for no in list(pacote.raizes[parte]):
            chamada = _NOTAS.get(do_texto(no))
            separador = atributo(no, "type") not in ("", "normal")
            if chamada and not separador and (chamada, atributo(no, "id")) not in chamadas:
                exigir_campos_inteiros(no)
                tiradas += 1
                remover(no)
    return tiradas


# Inventário


def _tem_texto(no: etree._Element) -> bool:
    return bool("".join(no.itertext()).strip())


def _forma_oculta(no: etree._Element) -> etree._Element | None:
    """A forma que este elemento manda não mostrar, e que o LibreOffice desenha."""
    if do_vml(no):
        estilo = no.get("style", "").lower().replace(" ", "")
        return no if "visibility:hidden" in estilo or "display:none" in estilo else None
    nome = do_desenho(no)
    if nome not in ("docPr", "cNvPr") or no.get("hidden", "").lower() not in ("1", "true", "on"):
        return None
    if nome == "docPr":
        return next((p for p in no.iterancestors() if do_texto(p) == "drawing"), None)
    forma = next((p for p in no.iterancestors() if not do_desenho(p).startswith("nv")), None)
    return forma if forma is not None and do_desenho(forma) else None


def _descricao(no: etree._Element) -> str:
    return (no.get("descr", "") + no.get("title", "")).strip()


def _descricoes(raiz: etree._Element) -> set[tuple[etree._Element | None, str]]:
    """O que cada desenho já diz de si, para a imagem dentro dele não contar outra vez."""
    return {(no.getparent(), _descricao(no)) for no in raiz.iter("*") if nome_local(no) == "docPr"}


def _classes(no: etree._Element, dos_desenhos: set[tuple[etree._Element | None, str]]) -> list[str]:
    nome = nome_local(no)
    if nome == "comment":
        return ["anotacao"]
    if nome == "sdt":
        return ["campo"]
    if nome == "docVar":
        return ["metadado"]
    if nome in ("tblCaption", "tblDescription"):
        return ["texto_auxiliar"] if atributo(no, "val").strip() else []
    classes = [] if _forma_oculta(no) is None else ["texto_auxiliar"]
    if nome in ("docPr", "cNvPr") and (descricao := _descricao(no)):
        em_volta = (p for p in no.iterancestors() if nome_local(p) in ("inline", "anchor"))
        repetida = nome == "cNvPr" and (next(em_volta, None), descricao) in dos_desenhos
        classes += [] if repetida else ["texto_auxiliar"]
    elif no.get("style") is not None and (no.get("alt", "") + no.get("title", "")).strip():
        classes.append("texto_auxiliar")
    return classes


def _contar(pacote: Pacote, parte: str) -> Counter[str]:
    """O que esta parte carrega e a pipe não lê."""
    raiz = pacote.raizes[parte]
    if nome_local(raiz) in ("coreProperties", "Properties"):
        conhecidos = [f for f in raiz if nome_local(f) in _METADADOS or nome_local(f) == "property"]
        return Counter(metadado=sum(map(_tem_texto, conhecidos)))
    if nome_local(raiz) not in _DO_FORMATO:
        return Counter(metadado=1)
    ditas = _descricoes(raiz)
    return somar(raiz, {no: classes for no in raiz.iter("*") if (classes := _classes(no, ditas))})


# O que os dois lados chamam


def _com_campos(pacote: Pacote) -> list[str]:
    """As partes de texto, também as que nenhuma página mostra. O LibreOffice lê todas."""
    return [p for p in pacote.alcancadas() if _raiz(pacote, p) in _COM_CAMPOS]


def _partes_na_pagina(pacote: Pacote, paginas: int = 0) -> list[str]:
    demais = [p for p in pacote.alcancadas() if _raiz(pacote, p) in _NA_PAGINA]
    cabecalhos = [p for p in _cabecalhos_em_uso(pacote, paginas) if p in pacote.raizes]
    return list(dict.fromkeys([pacote.principal, *cabecalhos, *demais]))


def preparar(pacote: Pacote) -> dict[str, int]:
    """Deixa o pacote na versão final e sem o que é ativo. Devolve o inventário."""
    contagem: Counter[str] = Counter(anexo=len(pacote.soltas()), metadado=pacote.listas_sem_dona())
    for raiz in [pacote.raizes[p] for p in pacote.alcancadas() if p in pacote.raizes]:
        for estranho in tirar_estranhos(raiz) if do_texto(raiz) else []:
            exigir_inteiro(estranho)
            contagem["texto_auxiliar"] += bool("".join(estranho.itertext()).strip())
            contagem += limpar(estranho)
    dados_do_autor = {
        r.alvo
        for p in ["", *pacote.alcancadas()]
        for r in pacote.relacoes(p)
        if r.tipo == "customXml" and _raiz(pacote, r.alvo) in _DO_FORMATO
    }
    contagem["metadado"] += len(dados_do_autor)
    embutidas, das_fontes = fontes.preparar(pacote)
    contagem += das_fontes
    contagem.update(_cortar_relacoes(pacote, embutidas, cobrir=True))
    # Antes dos cabeçalhos: as seções que valem são as da versão final
    contagem += limpar(pacote.raizes[pacote.principal])
    for parte in set(_com_campos(pacote)) - set(_partes_na_pagina(pacote)):
        contagem["acao"] += limpar_campos(pacote.raizes[parte])["acao"]
    contagem["texto_auxiliar"] += _tirar_cabecalhos_sem_uso(pacote)
    if not {_raiz(pacote, p) for p in _cabecalhos_em_uso(pacote)} <= {"", "hdr", "ftr"}:
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    na_pagina = _partes_na_pagina(pacote)
    # O desenho pronto do SmartArt repete o texto do modelo de dados, e por isso só é limpo
    prontos = [p for p in pacote.alcancadas() if _raiz(pacote, p) == "drawing"]
    for parte in [*na_pagina[1:], *prontos]:
        contagem += limpar(pacote.raizes[parte])
    contagem["texto_auxiliar"] += _tirar_notas_sem_uso(pacote, na_pagina)
    for parte in pacote.alcancadas():
        if parte in pacote.raizes:
            contagem += _contar(pacote, parte)
    return {item: n for item, n in contagem.items() if n}


def so_desativar(pacote: Pacote) -> None:
    """O documento que serve de testemunha: só perde o que é ativo e a nota sem chamada.

    O endereço de cada parte e as fontes ficam como vieram: o LibreOffice pode não os entender como
    a pipe.
    """
    for _ in _cortar_relacoes(pacote, fontes.citadas(pacote), cobrir=False):
        pass
    for parte in _com_campos(pacote):
        desativar_campos(pacote.raizes[parte])
    _tirar_notas_sem_uso(pacote, _partes_na_pagina(pacote))


def tirar_formas_ocultas(pacote: Pacote) -> None:
    """Só para o desenho. O texto delas continua declarado, e por isso aparece como oculto."""
    for raiz in pacote.raizes.values():
        formas = (_forma_oculta(no) for no in raiz.iter("*"))
        tirar(raiz, {f for f in formas if f is not None}, exigir_forma_inteira)


_ESPACO = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}


def _texto(raiz: etree._Element) -> str:
    """Uma linha por parágrafo. A alternativa de um desenho só entra se disser outra coisa."""
    pedacos = []
    mudam = valores_que_mudam(raiz)
    caminhada = etree.iterwalk(raiz, events=("start", "end"))
    ditos: dict[etree._Element, set[str]] = {}
    for evento, no in caminhada:
        nome = nome_local(no)
        if nome == "p":
            pedacos.append("\n")
        elif evento == "end":
            continue
        elif nome == "t":
            pedacos.append("" if no in mudam else escrito(no))
        elif nome in _ESPACO and nome_local(no.getparent()) == "r":
            pedacos.append(_ESPACO[nome])
        elif nome in ("Choice", "Fallback"):
            dito = "".join(escrito(t) for t in no.iter() if nome_local(t) == "t")
            irmaos = ditos.setdefault(no.getparent(), set())
            if dito in irmaos:
                caminhada.skip_subtree()
            irmaos.add(dito)
    return "\n".join(linha for linha in "".join(pedacos).splitlines() if linha.strip())


def texto(pacote: Pacote, paginas: int) -> tuple[str, int]:
    """O texto que as páginas devem mostrar, e quantos cabeçalhos com texto nenhuma delas usa.

    O mesmo cabeçalho gravado uma vez por seção entra uma vez só.
    """
    em_uso = _partes_na_pagina(pacote, paginas)
    sem_uso = set(_partes_na_pagina(pacote)) - set(em_uso)
    cabecalhos = set(_cabecalhos_em_uso(pacote))
    textos: list[str] = []
    for parte in em_uso:
        da_parte = _texto(pacote.raizes[parte])
        if da_parte and not (parte in cabecalhos and da_parte in textos[1:]):
            textos.append(da_parte)
    return "\n".join(textos), sum(bool(_texto(pacote.raizes[p])) for p in sem_uso)
