"""O que o arquivo carrega além do texto da página, pelo grafo de objetos.

Do inventário só saem contagens. O conteúdo de script, anexo e metadado não sai. Saem como texto
só os valores que outro programa leria como parte do documento: campo e caixa de texto.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

import pikepdf
from pikepdf import settings

from . import Rejeitado

ITENS = (
    "script",
    "anexo",
    "acao",
    "link",
    "anotacao",
    "campo",
    "camada",
    "texto_auxiliar",
    "metadado",
)

_MEMORIA_POR_FLUXO = 64 * 1024 * 1024
_MAXIMO_DE_OBJETOS = 200_000
_PROFUNDIDADE = 50

_ACOES = {
    "/GoToE",
    "/GoToR",
    "/ImportData",
    "/Launch",
    "/Movie",
    "/Rendition",
    "/RichMediaExecute",
    "/Sound",
    "/SubmitForm",
}
_ANOTACOES_ATIVAS = {"/3D", "/Movie", "/RichMedia", "/Screen", "/Sound"}


def limitar_memoria() -> None:
    """Os limites de descompressão do qpdf vêm desligados. Valem para o processo inteiro."""
    settings.set_qpdf_limits(
        doc_max_warnings=1000,
        max_stream_filters=5,
        dct_max_memory=_MEMORIA_POR_FLUXO,
        flate_max_memory=_MEMORIA_POR_FLUXO,
        png_max_memory=_MEMORIA_POR_FLUXO,
        run_length_max_memory=_MEMORIA_POR_FLUXO,
        tiff_max_memory=_MEMORIA_POR_FLUXO,
    )


def _dicionarios_de(raiz: pikepdf.Object) -> Iterator[pikepdf.Object]:
    """Os dicionários escritos dentro de um objeto, sem seguir referência a outro objeto."""
    pilha = [(raiz, 0)]
    while pilha:
        no, nivel = pilha.pop()
        if nivel > _PROFUNDIDADE:
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        if isinstance(no, pikepdf.Array):
            filhos = list(no)
        elif isinstance(no, pikepdf.Dictionary | pikepdf.Stream):
            yield no
            filhos = [no[chave] for chave in no.keys()]  # noqa: SIM118
        else:
            continue
        pilha += [
            (filho, nivel + 1)
            for filho in filhos
            if isinstance(filho, pikepdf.Object) and not filho.is_indirect
        ]


def _dicionarios(pdf: pikepdf.Pdf) -> Iterator[pikepdf.Object]:
    if len(pdf.objects) > _MAXIMO_DE_OBJETOS:
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    for objeto in pdf.objects:
        yield from _dicionarios_de(objeto)


def _tem_texto(no: pikepdf.Object, *chaves: str) -> bool:
    return any(isinstance(no.get(c), pikepdf.String) and str(no[c]).strip() for c in chaves)


def _classificar(no: pikepdf.Object) -> Iterator[str]:
    acao, tipo, subtipo = (str(no.get(chave, "")) for chave in ("/S", "/Type", "/Subtype"))
    # O XML de um formulário XFA pode ter script. Ele não é interpretado, só apontado
    if "/JS" in no or acao == "/JavaScript" or "/XFA" in no:
        yield "script"
    # Fluxo com /F busca o conteúdo em outro arquivo, e /Ref desenha página de outro documento
    externo = isinstance(no, pikepdf.Stream) and ("/F" in no or "/Ref" in no)
    if acao in _ACOES or subtipo in _ANOTACOES_ATIVAS or externo:
        yield "acao"
    if acao == "/URI":
        yield "link"
    if "/EF" in no:
        yield "anexo"
    if tipo == "/OCG":
        yield "camada"
    if subtipo == "/Widget":
        yield "campo"
    elif "/Rect" in no and subtipo != "/FreeText" and _tem_texto(no, "/Contents", "/RC"):
        yield "anotacao"
    marcador = "/Parent" in no and _tem_texto(no, "/Title")
    if marcador or _tem_texto(no, "/Alt", "/ActualText", "/E"):
        yield "texto_auxiliar"


def _enderecos_automaticos(pdf: pikepdf.Pdf) -> int:
    """Endereços que o arquivo abre sozinho, sem clique: /OpenAction e /AA, seguindo /Next."""
    pilha = [pdf.Root.get("/OpenAction")]
    for no in _dicionarios(pdf):
        if isinstance(gatilhos := no.get("/AA"), pikepdf.Dictionary):
            pilha += [gatilhos[chave] for chave in gatilhos.keys()]  # noqa: SIM118
    vistos = set()
    enderecos = 0
    while pilha:
        acao = pilha.pop()
        if isinstance(acao, pikepdf.Array):
            pilha += [item for item in acao if isinstance(item, pikepdf.Dictionary)]
        if not isinstance(acao, pikepdf.Dictionary):
            continue
        if acao.is_indirect:
            if acao.objgen in vistos:
                continue
            vistos.add(acao.objgen)
        enderecos += str(acao.get("/S", "")) == "/URI"
        pilha.append(acao.get("/Next"))
    return enderecos


def inventariar(pdf: pikepdf.Pdf) -> dict[str, int]:
    contagem: Counter[str] = Counter(dict.fromkeys(ITENS, 0))
    for no in _dicionarios(pdf):
        contagem.update(_classificar(no))
    automaticos = _enderecos_automaticos(pdf)
    contagem["link"] -= automaticos
    contagem["acao"] += automaticos
    contagem["metadado"] = len(pdf.trailer.get("/Info", {}))
    contagem["metadado"] += "/Metadata" in pdf.Root
    return dict(contagem)


def _textos(valor: object) -> list[str]:
    if isinstance(valor, pikepdf.String):
        return [str(valor)]
    if isinstance(valor, pikepdf.Array):
        return [str(item) for item in valor if isinstance(item, pikepdf.String)]
    if isinstance(valor, pikepdf.Stream):
        return [str(pikepdf.String(valor.read_bytes()))]
    return []


def _rotulos(opcoes: object, valores: list[str]) -> list[str]:
    """O rótulo que a lista mostra no lugar do valor escolhido, quando os dois diferem."""
    if not isinstance(opcoes, pikepdf.Array):
        return []
    pares = [_textos(opcao) for opcao in opcoes if isinstance(opcao, pikepdf.Array)]
    return [par[1] for par in pares if len(par) == 2 and par[0] in valores]


def textos_fora_da_camada(pdf: pikepdf.Pdf) -> list[str]:
    """Valor de campo e caixa de texto: fazem parte do documento e não estão na camada de texto.

    O rótulo de uma lista entra junto do valor, e não no lugar dele. Se entrasse no lugar, uma
    carga posta como valor, com um rótulo inocente, sumiria do laudo.
    """
    encontrados = []
    for no in _dicionarios(pdf):
        if str(no.get("/Subtype", "")) == "/FreeText":
            encontrados += _textos(no.get("/Contents"))
        elif any(chave in no for chave in ("/FT", "/T", "/Kids", "/Parent")):
            valores = _textos(no["/V"]) if "/V" in no else _textos(no.get("/RV"))
            encontrados += valores + _rotulos(no.get("/Opt"), valores)
    return [texto for texto in encontrados if texto.strip()]
