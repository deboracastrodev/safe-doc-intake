"""A página pronta contra a do original: o que a pipe mostra e o arquivo escondia."""

from __future__ import annotations

import base64
import shutil
from pathlib import Path

import pypdfium2
import pytest

from corpus_docx import Docx, campo, paragrafo, trecho
from safe_doc_conversor import Rejeitado, conversao, desenho, docx, pacote
from safe_doc_conversor.testemunha import mostra_a_mais

CORPUS = Path(__file__).parents[2] / "corpus"
ESPACOS = 'xmlns:x="urn:x" xmlns:v="urn:schemas-microsoft-com:vml"'
M = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
CARGA = trecho("carga escondida")
OCULTA = (
    '<w:r><w:pict><v:shape style="width:200pt;height:60pt;visibility:hidden"><v:textbox>'
    "<w:txbxContent><w:p/></w:txbxContent></v:textbox></v:shape></w:pict></w:r>"
)
EXCLUIDO = paragrafo(
    trecho("fica "),
    f'<w:del w:id="1" w:author="x">{trecho("sai").replace("w:t", "w:delText")}</w:del>',
)


# A comparação

PAGINA = "Maria Exemplo da Silva\nDesenvolvedora em São Paulo\nPágina 1 de 2"


@pytest.mark.parametrize(
    ("pronta", "original"),
    [
        (PAGINA, PAGINA),
        ("", ""),
        ("", PAGINA),
        (PAGINA.replace("1 de 2", "10 de 12"), PAGINA),
        (PAGINA.replace("Exemplo ", ""), PAGINA),
        (PAGINA.replace("\n", " ").upper(), PAGINA),
        ("Desenvolvedora em São Paulo\nMaria Exemplo da Silva", PAGINA),
        (PAGINA, PAGINA.replace("Silva", "Sil-\nva")),
        (PAGINA + " km", PAGINA),
        ("oﬃce", "office"),
    ],
    ids=[
        *("iguais", "vazias", "tudo a menos", "numero da pagina", "trecho a menos", "caixa alta"),
        *("outra ordem", "hifen", "duas letras a mais", "letras ligadas"),
    ],
)
def test_diferenca_que_a_pipe_pode_causar(pronta, original):
    assert not mostra_a_mais(pronta, original)


@pytest.mark.parametrize(
    ("pronta", "original"),
    [
        (PAGINA.replace("Exemplo", "Exemplo SQL"), PAGINA),
        (PAGINA + " cargo", PAGINA),
        ("carga", ""),
        (PAGINA + PAGINA, PAGINA),
        (PAGINA.replace("Exemplo", "Exemplo 早稲田大"), PAGINA),
    ],
    ids=["tres letras", "no fim", "original vazio", "o mesmo outra vez", "outra escrita"],
)
def test_palavra_que_so_a_pagina_pronta_mostra(pronta, original):
    assert mostra_a_mais(pronta, original)


# O documento que serve de testemunha


def _documento(*blocos: str) -> Docx:
    documento = Docx()
    documento.corpo += blocos
    return documento


def _so_desativado(pasta: Path, documento: Docx) -> tuple[str, str]:
    """O corpo que vai ao desenho e o que ``so_desativar`` diz que a pipe escreve."""
    (pasta / "x.docx").write_bytes(documento.bytes())
    aberto = pacote.abrir(str(pasta / "x.docx"))
    escritos = docx.so_desativar(aberto)
    (pasta / "y.docx").write_bytes(aberto.bytes())
    return pacote.abrir(str(pasta / "y.docx")).partes["word/document.xml"].decode(), escritos


@pytest.mark.parametrize(
    ("bloco", "fica"),
    [
        (f"<w:p {ESPACOS}><x:a>{trecho('estranho')}</x:a></w:p>", "</x:a>"),
        (f"<w:p {ESPACOS}>{OCULTA}</w:p>", "visibility:hidden"),
        (EXCLUIDO, "</w:delText>"),
        (paragrafo(campo('IF 1 = 1 "longo" "b"', trecho("7"))), 'IF 1 = 1 "longo" "b"'),
    ],
    ids=["desconhecido", "forma oculta", "excluido", "condicao"],
)
def test_o_que_pode_esconder_fica_no_original(tmp_path, bloco, fica):
    corpo, escritos = _so_desativado(tmp_path, _documento(bloco))
    assert fica in corpo
    assert escritos == ""


def test_o_que_e_ativo_sai_tambem_do_original(tmp_path):
    ativo = campo('INCLUDETEXT "http://exemplo.test/a"', trecho("a"))
    documento = _documento(paragrafo(ativo, "<w:r><w:control/></w:r>"))
    documento.relacao("attachedTemplate", "http://exemplo.test/b", externa=True)
    corpo, _ = _so_desativado(tmp_path, documento)
    assert "exemplo.test" not in corpo
    assert "w:control" not in corpo


def test_o_que_a_pipe_escreve_e_dito(tmp_path):
    """Na página do original a conta traz outro número, e a equação não aparece."""
    equacao = f"<m:oMath {M}><m:r><m:t>x=y</m:t></m:r></m:oMath>"
    bloco = paragrafo(campo("=SUM(ABOVE)", trecho("3 de março de 2020")), equacao)
    corpo, escritos = _so_desativado(tmp_path, _documento(bloco))
    assert escritos == "3 de março de 2020"
    assert "SUM(ABOVE)" in corpo
    assert "oMath" not in corpo
    assert "x=y" in corpo


def test_o_conversor_compara_os_dois_desenhos(tmp_path):
    documento = str(CORPUS / "limpo/cv-001.docx")
    este, outro = (str(CORPUS / f"limpo/cv-00{i}.pdf") for i in (1, 2))
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        conversao.converter("docx", documento, outro, este)


# Com o LibreOffice

com_libreoffice = pytest.mark.skipif(
    shutil.which("soffice") is None, reason="sem LibreOffice; a imagem o testa"
)


def _na_celula(altura: int, *paragrafos: str) -> str:
    """O que passa da altura exata não aparece."""
    linha = f'<w:trPr><w:trHeight w:val="{altura}" w:hRule="exact"/></w:trPr>'
    largura = (
        '<w:tblPr><w:tblW w:w="3000" w:type="dxa"/></w:tblPr><w:tblGrid><w:gridCol w:w="3000"/>'
    )
    celula = f"<w:tc {ESPACOS}>{''.join(paragrafos)}</w:tc>"
    return f"<w:tbl>{largura}</w:tblGrid><w:tr>{linha}{celula}</w:tr></w:tbl>"


def _mesclada(estranha: str) -> str:
    def linha(mescla: str, texto: str) -> str:
        propriedades = f"<w:tcPr><w:vMerge{mescla}/></w:tcPr>"
        return f"<w:tr><w:tc>{propriedades}{paragrafo(texto)}</w:tc></w:tr>"

    primeira = linha(' w:val="restart"', trecho("a"))
    grade = '<w:tblPr/><w:tblGrid><w:gridCol w:w="3000"/></w:tblGrid>'
    return f"<w:tbl {ESPACOS}>{grade}{estranha.format(primeira)}{linha('', CARGA)}</w:tbl>"


QUEBRAS = "<w:r><w:br/></w:r>" * 3
MARCADOR = '<w:bookmarkStart w:id="5" w:name="q"/>{}<w:bookmarkEnd w:id="5"/>'
FIM_NO_LINK = '<x:a><w:hyperlink w:anchor="z"><w:bookmarkEnd w:id="5"/></w:hyperlink></x:a>'
ESCONDIDOS = {
    "campo no desconhecido": paragrafo(
        campo("CITATION x", CARGA + f"<x:a {ESPACOS}>{campo('MERGEFIELD x', trecho('a'))}</x:a>")
    ),
    "quebras no desconhecido": _na_celula(300, f"<w:p><x:a>{QUEBRAS}</x:a>{CARGA}</w:p>"),
    "linha no desconhecido": _mesclada("<x:a>{}</x:a>"),
    "condicao longa": _na_celula(
        300, paragrafo(campo(f'IF 1 = 1 "{"palavra " * 30}" "b"', trecho("7")), CARGA)
    ),
    "forma oculta": _na_celula(300, f"<w:p>{OCULTA}</w:p>", paragrafo(CARGA)),
    "indice no meio": f"<w:p {ESPACOS}>{trecho('a')}{OCULTA}{campo('MERGEFIELD x', CARGA)}"
    f"{campo('INDEX', '')}</w:p>",
    "marcador no desconhecido": f"<w:p {ESPACOS}>"
    + MARCADOR.format(trecho("a") + FIM_NO_LINK + trecho("carga escondida", "<w:vanish/>"))
    + "</w:p>"
    + paragrafo(campo("REF q", "")),
}
HONESTOS = {
    "conta": paragrafo(campo("=SUM(ABOVE)", trecho("1.100"))),
    "campos": paragrafo(campo("PAGE", trecho("7")), campo("INCLUDETEXT x", trecho("incluído"))),
    "equacao": paragrafo(f"<m:oMath {M}><m:r><m:t>velocidade</m:t></m:r></m:oMath>"),
    "indice depois de campo": paragrafo(campo("REF x", trecho("7")), campo("TOC", trecho("a"))),
    "excluido": EXCLUIDO,
}


def _desenhado(pasta: Path, bloco: str) -> tuple[Path, dict[str, str]]:
    """O arquivo e, por desenho, o PDF."""
    arquivo = pasta / "x.docx"
    arquivo.write_bytes(_documento(paragrafo(trecho("antes")), bloco).bytes())
    saida = desenho.desenhar(str(arquivo))
    pdfs = {}
    for nome in ("pronto", "original"):
        (pasta / f"{nome}.pdf").write_bytes(base64.b64decode(saida[nome]))
        pdfs[nome] = str(pasta / f"{nome}.pdf")
    return arquivo, pdfs


def _texto(pdf: str) -> str:
    return "".join(p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(pdf))


@com_libreoffice
@pytest.mark.parametrize("bloco", ESCONDIDOS.values(), ids=ESCONDIDOS)
def test_o_que_a_pipe_faz_aparecer_rejeita(tmp_path, bloco):
    arquivo, pdfs = _desenhado(tmp_path, bloco)
    assert "carga escondida" not in _texto(pdfs["original"])
    assert "carga escondida" in _texto(pdfs["pronto"])
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        conversao.converter("docx", str(arquivo), *pdfs.values())


@com_libreoffice
@pytest.mark.parametrize("bloco", HONESTOS.values(), ids=HONESTOS)
def test_o_que_a_pipe_muda_num_documento_comum_e_aceito(tmp_path, bloco):
    arquivo, pdfs = _desenhado(tmp_path, bloco)
    assert conversao.converter("docx", str(arquivo), *pdfs.values())["paginas"]
