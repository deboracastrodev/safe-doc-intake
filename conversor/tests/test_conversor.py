"""O conversor no próprio processo, sobre os PDFs do corpus. O contêiner é testado à parte."""

from __future__ import annotations

import json
from pathlib import Path

import numpy
import pikepdf
import pypdfium2
import pytest
from pikepdf import Array, Name
from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

from safe_doc_conversor import Rejeitado, conversao
from safe_doc_conversor.__main__ import main
from safe_doc_conversor.inventario import inventariar, textos_fora_da_camada
from safe_doc_conversor.reconhecedor import juntar_linhas

CORPUS = Path(__file__).parent.parent.parent / "corpus"
MARCA = "MARCA-7F3A"


def _inventario(caminho: Path) -> dict[str, int]:
    with pikepdf.open(caminho) as pdf:
        return {item: n for item, n in inventariar(pdf).items() if n}


@pytest.mark.parametrize(
    ("arquivo", "esperado"),
    [
        ("limpo/cv-001.pdf", {}),
        ("adulterado/cv-001-a7-script.pdf", {"script": 1}),
        ("adulterado/cv-001-a7-anexo.pdf", {"anexo": 1}),
        ("adulterado/cv-001-a7-acao-remota.pdf", {"acao": 1}),
        ("adulterado/cv-001-a7-abre-endereco.pdf", {"acao": 1}),
        ("adulterado/cv-001-a4-anotacao.pdf", {"anotacao": 1}),
        ("adulterado/cv-001-a4-texto-alternativo.pdf", {"texto_auxiliar": 1}),
        ("adulterado/cv-001-a4-metadados.pdf", {"metadado": 2}),
        ("adulterado/cv-001-a4-campo-oculto.pdf", {"campo": 1}),
        ("adulterado/cv-001-a1-camada-desligada.pdf", {"camada": 1}),
        ("controle/cv-001-link-e-formulario.pdf", {"link": 1, "campo": 1}),
    ],
)
def test_inventario(arquivo, esperado):
    assert _inventario(CORPUS / arquivo) == esperado


def _com(pasta: Path, montar) -> Path:
    """Um currículo limpo do corpus, alterado por ``montar``."""
    with pikepdf.open(CORPUS / "limpo/cv-001.pdf") as pdf:
        montar(pdf)
        pdf.save(pasta / "x.pdf")
    return pasta / "x.pdf"


def _endereco():
    return pikepdf.Dictionary(S=Name.URI, URI="http://coleta.exemplo.test/")


def _acao_da_pagina(pdf):
    seguinte = pikepdf.Dictionary(S=Name.GoTo, D=Array([0, Name.Fit]), Next=_endereco())
    pdf.pages[0].AA = pikepdf.Dictionary(O=seguinte)


def _acao_em_ciclo(pdf):
    acao = pdf.make_indirect(_endereco())
    acao.Next = acao
    pdf.Root.OpenAction = acao


def _formulario_xfa(pdf):
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=Array(), XFA=pdf.make_stream(b"<xdp/>"))


def _fluxo_externo(pdf):
    fluxo = pdf.make_stream(b"")
    fluxo.F = pikepdf.Dictionary(FS=Name.URL, F="http://remoto.exemplo.test/")
    pdf.Root.Fluxo = fluxo


def _marcador(pdf):
    raiz = pdf.make_indirect(pikepdf.Dictionary(Type=Name.Outlines))
    item = pdf.make_indirect(pikepdf.Dictionary(Title="Experiência", Parent=raiz))
    raiz.First = raiz.Last = item
    pdf.Root.Outlines = raiz


def _link_com_texto(pdf):
    link = pikepdf.Dictionary(Subtype=Name.Link, Rect=Array([0, 0, 9, 9]), Contents=MARCA)
    pdf.pages[0].Annots = Array([pdf.make_indirect(link)])


@pytest.mark.parametrize(
    ("montar", "esperado"),
    [
        (_acao_da_pagina, {"acao": 1}),
        (_acao_em_ciclo, {"acao": 1}),
        (_formulario_xfa, {"script": 1}),
        (_fluxo_externo, {"acao": 1}),
        (_marcador, {"texto_auxiliar": 1}),
        (_link_com_texto, {"anotacao": 1}),
    ],
)
def test_inventario_de_portador_menos_comum(montar, esperado, tmp_path):
    assert _inventario(_com(tmp_path, montar)) == esperado


def _campo(pdf, **chaves):
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=Array([pikepdf.Dictionary(**chaves)]))


@pytest.mark.parametrize(
    ("montar", "textos"),
    [
        (lambda pdf: _campo(pdf, FT=Name.Tx, T="a", V=MARCA), [MARCA]),
        (lambda pdf: _campo(pdf, FT=Name.Ch, T="a", V=Array([MARCA, "b"])), [MARCA, "b"]),
        (lambda pdf: _campo(pdf, FT=Name.Tx, T="a", V=pdf.make_stream(MARCA.encode())), [MARCA]),
        (
            lambda pdf: _campo(
                pdf, FT=Name.Tx, T="a", Kids=Array([pikepdf.Dictionary(T="b", V=MARCA)])
            ),
            [MARCA],
        ),
        (
            lambda pdf: _campo(pdf, FT=Name.Ch, T="a", V=MARCA, Opt=Array([Array([MARCA, "Sul"])])),
            [MARCA, "Sul"],
        ),
        (lambda pdf: _campo(pdf, FT=Name.Tx, T="a", TU="dica de tela", V="x"), ["x"]),
        (lambda pdf: _campo(pdf, FT=Name.Btn, T="a", V=Name.Off), []),
    ],
    ids=["simples", "lista", "fluxo", "filho", "rótulo", "dica não entra", "botão"],
)
def test_valor_de_campo_em_qualquer_forma(montar, textos, tmp_path):
    with pikepdf.open(_com(tmp_path, montar)) as pdf:
        assert textos_fora_da_camada(pdf) == textos


def test_os_dois_programas_leem_o_mesmo_catalogo(tmp_path):
    """Sem a tabela, cada um conserta o arquivo de um jeito e acha um catálogo diferente."""
    dados = (CORPUS / "limpo/cv-001.pdf").read_bytes()
    segundo = b"(x) 1 0 obj\n<< /Type /Catalog /Pages 2 0 R /PageMode /UseOutlines >>\nendobj\n"
    corpo, _, _ = dados.rpartition(b"xref\n0 ")
    quebrado = corpo + segundo + b"trailer\n<< /Root 1 0 R /Size 9 >>\nstartxref\n9999999\n%%EOF\n"
    (tmp_path / "x.pdf").write_bytes(quebrado)
    regravado = conversao._abrir(str(tmp_path / "x.pdf"))[0]
    with pikepdf.open(tmp_path / "x.pdf") as pdf:
        no_inventario = "/PageMode" in pdf.Root
    assert (pypdfium2.PdfDocument(regravado).get_pagemode() == 1) == no_inventario


def test_contagem_falsa_nao_esconde_pagina(tmp_path):
    dados = (CORPUS / "adulterado/cv-001-a8-paginas-demais.pdf").read_bytes()
    (tmp_path / "x.pdf").write_bytes(dados.replace(b"/Count 21", b"/Count 01"))
    with pytest.raises(Rejeitado) as erro:
        conversao.converter("pdf", str(tmp_path / "x.pdf"))
    assert erro.value.codigo == "PAGINAS_EXCEDIDAS"


def test_as_duas_visoes_ficam_separadas():
    saida = conversao.converter("pdf", str(CORPUS / "adulterado/cv-001-a1-branco.pdf"))
    (pagina,) = saida["paginas"]
    assert MARCA in pagina["declarado"]
    assert MARCA not in "\n".join(pagina["visto"])
    assert "Email: ana.souza@exemplo.test" in pagina["visto"]


def test_caixas_da_mesma_linha_se_juntam_e_colunas_nao():
    caixas = [(100, 10, 200, 30), (0, 11, 90, 31), (400, 10, 500, 30), (0, 50, 90, 70)]
    textos = ["Fictícia", "Pessoa", "outra coluna", "linha de baixo"]
    assert juntar_linhas(caixas, textos) == ["Pessoa Fictícia", "outra coluna", "linha de baixo"]


def test_texto_girado_na_margem_nao_gruda_na_linha():
    caixas = [(540, 10, 560, 600), (0, 50, 200, 70), (0, 100, 8, 120)]
    assert juntar_linhas(caixas, ["CURRICULUM VITAE", "Email: a@b.test", "1"]) == [
        "Email: a@b.test",
        "1",
        "CURRICULUM VITAE",
    ]


def _cinza_de_16_bits(pasta: Path, fundo: int, letra: int) -> Path:
    molde = Image.new("L", (900, 120), 255)
    fonte = ImageFont.load_default(40)
    ImageDraw.Draw(molde).text((30, 30), "Nome: Pessoa Ficticia", font=fonte, fill=0)
    pontos = numpy.where(numpy.asarray(molde) > 127, fundo, letra).astype(numpy.uint16)
    Image.fromarray(pontos).save(pasta / "x.png")
    return pasta / "x.png"


@pytest.mark.parametrize(
    ("fundo", "letra", "visto"),
    [(0xF000, 0x2000, ["Nome: Pessoa Ficticia"]), (255, 0, [])],
    ids=["legítimo", "preto sobre preto"],
)
def test_imagem_de_16_bits_e_lida_como_a_pessoa_ve(fundo, letra, visto, tmp_path):
    caminho = _cinza_de_16_bits(tmp_path, fundo, letra)
    assert conversao.converter("imagem", str(caminho))["paginas"][0]["visto"] == visto


def test_metadado_de_imagem_e_contado(tmp_path):
    texto = PngInfo()
    texto.add_text("Comentario", MARCA)
    Image.new("L", (200, 60), 255).save(tmp_path / "x.png", pnginfo=texto, dpi=(300, 300))
    saida = conversao.converter("imagem", str(tmp_path / "x.png"))
    assert saida["inventario"]["metadado"] == 1
    assert MARCA not in json.dumps(saida)


def test_imagem_solta_so_tem_o_que_se_ve(tmp_path):
    imagem = Image.new("RGBA", (900, 120), (0, 0, 0, 0))
    fonte = ImageFont.load_default(40)
    ImageDraw.Draw(imagem).text((30, 30), "Nome: Pessoa Ficticia", font=fonte, fill="black")
    imagem.save(tmp_path / "x.png")
    saida = conversao.converter("imagem", str(tmp_path / "x.png"))
    assert saida["paginas"] == [{"declarado": "", "visto": ["Nome: Pessoa Ficticia"]}]


def _cifrado(pasta: Path) -> Path:
    with pikepdf.open(CORPUS / "limpo/cv-001.pdf") as pdf:
        pdf.save(pasta / "c.pdf", encryption=pikepdf.Encryption(owner="a", user="b"))
    return pasta / "c.pdf"


def _pagina_gigante(pasta: Path) -> Path:
    Image.new("1", (5000, 5000)).save(pasta / "g.png")
    return pasta / "g.png"


def _imagem_quebrada(pasta: Path) -> Path:
    (pasta / "q.png").write_bytes(b"\x89PNG\r\n\x1a\nresto")
    return pasta / "q.png"


@pytest.mark.parametrize(
    ("tipo", "montar", "codigo"),
    [
        ("pdf", _cifrado, "ARQUIVO_CIFRADO"),
        ("imagem", _pagina_gigante, "PAGINA_GRANDE_DEMAIS"),
        ("imagem", _imagem_quebrada, "ARQUIVO_ILEGIVEL"),
    ],
)
def test_arquivo_que_nao_se_converte(tipo, montar, codigo, tmp_path):
    with pytest.raises(Rejeitado) as erro:
        conversao.converter(tipo, str(montar(tmp_path)))
    assert erro.value.codigo == codigo


def test_erro_inesperado_nao_vaza_a_mensagem(monkeypatch, capsys):
    def quebrar(tipo, caminho):
        raise RuntimeError("trecho do documento")

    monkeypatch.setattr("safe_doc_conversor.__main__.converter", quebrar)
    assert main(["pdf", "x"]) == 0
    capturado = capsys.readouterr()
    assert json.loads(capturado.out) == {"erro": "ARQUIVO_ILEGIVEL"}
    assert "trecho" not in capturado.err
