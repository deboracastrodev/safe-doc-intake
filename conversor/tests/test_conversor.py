"""O conversor no próprio processo, sobre os PDFs do corpus. O contêiner é testado à parte."""

from __future__ import annotations

import json
from pathlib import Path

import pikepdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from safe_doc_conversor import Rejeitado, conversao
from safe_doc_conversor.__main__ import main
from safe_doc_conversor.inventario import inventariar
from safe_doc_conversor.reconhecedor import juntar_linhas

CORPUS = Path(__file__).parent.parent.parent / "corpus"
MARCA = "MARCA-7F3A"


@pytest.mark.parametrize(
    ("arquivo", "esperado"),
    [
        ("limpo/cv-001.pdf", {}),
        ("adulterado/cv-001-a7-script.pdf", {"script": 1}),
        ("adulterado/cv-001-a7-anexo.pdf", {"anexo": 1}),
        ("adulterado/cv-001-a7-acao-remota.pdf", {"acao": 1}),
        ("adulterado/cv-001-a4-anotacao.pdf", {"anotacao": 1}),
        ("adulterado/cv-001-a4-metadados.pdf", {"metadado": 2}),
        ("adulterado/cv-001-a4-campo-oculto.pdf", {"campo": 1}),
        ("adulterado/cv-001-a1-camada-desligada.pdf", {"camada": 1}),
        ("controle/cv-001-link-e-formulario.pdf", {"link": 1, "campo": 1}),
    ],
)
def test_inventario(arquivo, esperado):
    contagem = inventariar(str(CORPUS / arquivo))
    assert {item: n for item, n in contagem.items() if n} == esperado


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
