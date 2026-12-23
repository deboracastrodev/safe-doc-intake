"""O que o arquivo carrega além do texto da página, contado pelo grafo de objetos.

Só contagens saem daqui. O conteúdo de script, anexo, anotação e metadado não sai.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

import pikepdf
from pikepdf import settings

from . import Rejeitado

ITENS = ("script", "anexo", "acao", "link", "anotacao", "campo", "camada", "metadado")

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
_ANOTACOES_SEM_TEXTO = {"/Link", "/Popup", "/Widget"}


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


def _dicionarios(raiz: pikepdf.Object) -> Iterator[pikepdf.Object]:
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


def _classificar(no: pikepdf.Object) -> Iterator[str]:
    acao, tipo, subtipo = (str(no.get(chave, "")) for chave in ("/S", "/Type", "/Subtype"))
    if "/JS" in no or acao == "/JavaScript":
        yield "script"
    if acao in _ACOES or subtipo in _ANOTACOES_ATIVAS:
        yield "acao"
    if acao == "/URI":
        yield "link"
    if "/EF" in no:
        yield "anexo"
    if tipo == "/OCG":
        yield "camada"
    if subtipo == "/Widget":
        yield "campo"
    elif "/Contents" in no and "/Rect" in no and subtipo not in _ANOTACOES_SEM_TEXTO:
        yield "anotacao"


def inventariar(caminho: str) -> dict[str, int]:
    contagem: Counter[str] = Counter(dict.fromkeys(ITENS, 0))
    try:
        with pikepdf.open(caminho) as pdf:
            if len(pdf.objects) > _MAXIMO_DE_OBJETOS:
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            for objeto in pdf.objects:
                for no in _dicionarios(objeto):
                    contagem.update(_classificar(no))
            contagem["metadado"] = len(pdf.trailer.get("/Info", {}))
            contagem["metadado"] += "/Metadata" in pdf.Root
    except pikepdf.PasswordError:
        raise Rejeitado("ARQUIVO_CIFRADO") from None
    except pikepdf.PdfError:
        raise Rejeitado("ARQUIVO_ILEGIVEL") from None
    return dict(contagem)


def valores_de_campos(caminho: str) -> list[str]:
    """O valor dos campos de formulário. Outro programa o extrairia, então conta como declarado."""
    with pikepdf.open(caminho) as pdf:
        return [
            str(objeto["/V"])
            for objeto in pdf.objects
            if isinstance(objeto, pikepdf.Dictionary)
            and "/FT" in objeto
            and isinstance(objeto.get("/V"), pikepdf.String)
        ]
