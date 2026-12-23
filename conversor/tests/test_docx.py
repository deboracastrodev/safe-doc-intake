"""O DOCX por dentro, sem o LibreOffice: pacote hostil, versão final, campos, inventário e texto."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from pathlib import Path

import pytest

import corpus_docx
from corpus_docx import Docx, empacotar, paragrafo, trecho
from gerar_corpus import BASES
from safe_doc_conversor import Rejeitado, desenho, docx, pacote
from safe_doc_conversor.__main__ import main

CORPUS = Path(__file__).parent.parent.parent / "corpus"
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
ESTRITO = 'xmlns:w="http://purl.oclc.org/ooxml/wordprocessingml/main"'
AUTOR = 'w:id="1" w:author="x"'


def _abrir(pasta: Path, dados: bytes) -> pacote.Pacote:
    (pasta / "x.docx").write_bytes(dados)
    return pacote.abrir(str(pasta / "x.docx"))


def _ler(pasta: Path, *corpo: str, espaco: str = W) -> tuple[list[str], dict[str, int]]:
    """As linhas e o inventário de um documento com este corpo."""
    documento = Docx()
    documento.corpo += corpo
    partes = documento.partes()
    xml = partes["word/document.xml"].decode().replace(W, espaco)
    aberto = _abrir(pasta, empacotar(partes | {"word/document.xml": xml.encode()}))
    inventario = {item: n for item, n in docx.preparar(aberto).items() if n}
    return docx.texto(aberto).splitlines(), inventario


def _codigo(pasta: Path, dados: bytes) -> str:
    with pytest.raises(Rejeitado) as erro:
        _abrir(pasta, dados)
    return erro.value.codigo


# Pacote


def _zip(*entradas: tuple[str, bytes], compressao=zipfile.ZIP_STORED) -> bytes:
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", compressao) as arquivo:
        for nome, dados in entradas:
            arquivo.writestr(zipfile.ZipInfo(nome), dados, compressao)
    return memoria.getvalue()


def _com(nome: str, dados: bytes = b"x") -> bytes:
    return _zip(*Docx().partes().items(), (nome, dados))


@pytest.mark.parametrize(
    "dados",
    [
        corpus_docx.outro_pacote(BASES["cv-001"]),
        corpus_docx.truncado(BASES["cv-001"]),
        corpus_docx.entidades(BASES["cv-001"]),
        _com("WORD/Document.xml"),
        _com("../fora.xml"),
        _com("/word/raiz.xml"),
        _zip(*Docx().partes().items(), compressao=zipfile.ZIP_BZIP2),
        _zip(*Docx().partes().items(), *((f"p{i}", b"") for i in range(2000))),
        empacotar(Docx().partes() | {"word/document.xml": b"<nao fecha"}),
    ],
    ids=[
        "outro",
        "truncado",
        "dtd",
        "repetido",
        "acima",
        "absoluto",
        "bzip2",
        "partes demais",
        "xml quebrado",
    ],
)
def test_pacote_que_nao_abre(tmp_path, dados):
    assert _codigo(tmp_path, dados) == "ARQUIVO_ILEGIVEL"


def test_bomba_para_no_limite(tmp_path):
    assert _codigo(tmp_path, corpus_docx.bomba(BASES["cv-001"])) == "DESCOMPRESSAO_EXCEDIDA"


def test_pacote_com_senha(tmp_path):
    dados = bytearray(Docx().bytes())
    central = dados.index(b"PK\x01\x02")
    dados[central + 8] |= 1
    assert _codigo(tmp_path, bytes(dados)) == "ARQUIVO_CIFRADO"


def test_planilha_nao_e_docx(tmp_path):
    documento = Docx()
    documento.principal = documento.principal.replace("wordprocessingml", "spreadsheetml")
    assert _codigo(tmp_path, documento.bytes()) == "ARQUIVO_ILEGIVEL"


def test_o_pacote_regravado_so_leva_o_que_o_documento_usa(tmp_path):
    aberto = _abrir(tmp_path, _com("word/solta.bin", b"carga"))
    assert docx.preparar(aberto)["anexo"] == 1
    with zipfile.ZipFile(io.BytesIO(aberto.bytes())) as novo:
        assert set(novo.namelist()) == set(Docx().partes())


@pytest.mark.parametrize("nome", ["macro", "objeto_embutido", "imagem_remota"])
def test_o_que_e_ativo_nao_chega_ao_libreoffice(tmp_path, nome):
    carga = "carga-inocua"
    aberto = _abrir(tmp_path, getattr(corpus_docx, nome)(BASES["cv-001"], carga))
    docx.preparar(aberto)
    with zipfile.ZipFile(io.BytesIO(aberto.bytes())) as novo:
        tudo = b"".join(map(novo.read, novo.namelist()))
    assert carga.encode() not in tudo
    assert b"coleta.exemplo.test" not in tudo


# Versão final

MARCA = f"<w:pPr><w:rPr><w:del {AUTOR}/></w:rPr></w:pPr>"


def _apagado(texto: str) -> str:
    return f"<w:del {AUTOR}><w:r><w:delText>{texto}</w:delText></w:r></w:del>"


@pytest.mark.parametrize("espaco", [W, ESTRITO], ids=["comum", "estrito"])
@pytest.mark.parametrize(
    ("corpo", "linhas"),
    [
        ([paragrafo(trecho("a"), _apagado("b"), trecho("c"))], ["ac"]),
        ([paragrafo(f"<w:ins {AUTOR}>{trecho('a')}</w:ins>")], ["a"]),
        ([paragrafo(f"<w:del {AUTOR}>{trecho('t dentro de del')}</w:del>", trecho("a"))], ["a"]),
        (
            [
                paragrafo(f"<w:moveFrom {AUTOR}>{trecho('a')}</w:moveFrom>"),
                paragrafo(f"<w:moveTo {AUTOR}>{trecho('a')}</w:moveTo>"),
            ],
            ["a"],
        ),
        (
            [paragrafo(MARCA, trecho("a")), paragrafo(trecho("b")), paragrafo(trecho("c"))],
            ["ab", "c"],
        ),
        (
            [paragrafo(MARCA, trecho("a")), paragrafo(MARCA, trecho("b")), paragrafo(trecho("c"))],
            ["abc"],
        ),
        (
            [
                f"<w:tbl><w:tr><w:trPr><w:del {AUTOR}/></w:trPr><w:tc>{paragrafo(trecho('a'))}"
                f"</w:tc></w:tr><w:tr><w:tc>{paragrafo(trecho('b'))}</w:tc></w:tr></w:tbl>"
            ],
            ["b"],
        ),
        (
            [
                f"<w:tbl><w:tr><w:tc><w:tcPr><w:cellDel {AUTOR}/></w:tcPr>{paragrafo(trecho('a'))}"
                f"</w:tc><w:tc>{paragrafo(trecho('b'))}</w:tc></w:tr></w:tbl>"
            ],
            ["b"],
        ),
    ],
    ids=[
        "exclusao",
        "insercao",
        "t em del",
        "mudou de lugar",
        "marca",
        "marcas",
        "linha",
        "celula",
    ],
)
def test_vale_a_versao_final(tmp_path, corpo, linhas, espaco):
    achadas, inventario = _ler(tmp_path, *corpo, espaco=espaco)
    assert achadas == linhas
    assert inventario["revisao"] >= 1


def test_mudanca_so_de_formato_nao_conta_como_revisao(tmp_path):
    mudou = f"<w:rPrChange {AUTOR}><w:rPr/></w:rPrChange>"
    assert _ler(tmp_path, paragrafo(trecho("a", mudou))) == (["a"], {})


# Campos calculados


def _marca(tipo: str) -> str:
    return f'<w:r><w:fldChar w:fldCharType="{tipo}"/></w:r>'


def _instrucao(texto: str) -> str:
    return f"<w:r><w:instrText>{texto}</w:instrText></w:r>"


INICIO, MEIO, FIM = map(_marca, ("begin", "separate", "end"))


@pytest.mark.parametrize(
    ("corpo", "linhas", "inventario"),
    [
        (INICIO + _instrucao("PAGE") + MEIO + trecho("7") + FIM, ["7"], {}),
        # A instrução cortada em dois trechos ainda é a mesma
        (
            INICIO + _instrucao(" DDE") + _instrucao("AUTO x") + MEIO + trecho("a") + FIM,
            ["a"],
            {"acao": 1},
        ),
        # O campo de dentro faz parte da instrução do de fora, e a página não o mostra
        (
            INICIO
            + _instrucao("IF ")
            + INICIO
            + _instrucao("INCLUDETEXT x")
            + MEIO
            + trecho("dentro")
            + FIM
            + MEIO
            + trecho("fora")
            + FIM,
            ["fora"],
            {"acao": 1},
        ),
        (f'<w:fldSimple w:instr="LINK x">{trecho("a")}</w:fldSimple>', ["a"], {"acao": 1}),
        (INICIO + _instrucao("PAGE") + trecho("sem fim"), None, {}),
        (INICIO + _instrucao("FORMTEXT") + MEIO + trecho("a") + FIM, ["a"], {"campo": 1}),
        (FIM + trecho("a"), ["a"], {}),
    ],
    ids=["pagina", "cortada", "aninhado", "simples", "aberto", "formulario", "so o fim"],
)
def test_do_campo_fica_o_resultado(tmp_path, corpo, linhas, inventario):
    achadas, achado = _ler(tmp_path, paragrafo(corpo))
    assert achadas == (linhas or [])
    assert achado == inventario


# Texto


def test_a_alternativa_igual_entra_uma_vez_e_a_diferente_entra_tambem(tmp_path):
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'

    def alternativa(outra: str) -> str:
        return (
            f"<w:r><mc:AlternateContent {mc}><mc:Choice Requires='wps'>{paragrafo(trecho('a'))}"
            f"</mc:Choice><mc:Fallback>{paragrafo(trecho(outra))}</mc:Fallback>"
            "</mc:AlternateContent></w:r>"
        )

    assert _ler(tmp_path, paragrafo(alternativa("a")))[0] == ["a"]
    assert _ler(tmp_path, paragrafo(alternativa("b")))[0] == ["a", "b"]


def test_o_texto_escondido_e_declarado(tmp_path):
    assert _ler(tmp_path, paragrafo(trecho("carga", "<w:vanish/>")))[0] == ["carga"]


@pytest.mark.parametrize(
    ("arquivo", "esperado"),
    [
        ("limpo/cv-001", {}),
        ("adulterado/cv-001-a4-metadados", {"metadado": 1}),
        ("adulterado/cv-001-a4-comentario", {"anotacao": 1}),
        ("adulterado/cv-001-a4-texto-alternativo", {"texto_auxiliar": 1}),
        ("adulterado/cv-001-a4-excluido", {"revisao": 1}),
        ("adulterado/cv-001-a7-macro", {"script": 1}),
        ("adulterado/cv-001-a7-objeto-embutido", {"anexo": 1}),
        ("adulterado/cv-001-a7-imagem-remota", {"acao": 1}),
        ("adulterado/cv-001-a7-inclui-arquivo", {"acao": 1}),
        ("controle/cv-001-link-e-cabecalho", {"link": 1}),
    ],
)
def test_inventario_do_corpus(arquivo, esperado):
    aberto = pacote.abrir(str(CORPUS / f"{arquivo}.docx"))
    assert {item: n for item, n in docx.preparar(aberto).items() if n} == esperado


# Linha de comando dos dois lados


@pytest.mark.parametrize("argumentos", [["docx", "x"], ["pdf", "x", "y"]])
def test_o_desenho_acompanha_so_o_docx(argumentos, capsys):
    with pytest.raises(SystemExit):
        main(argumentos)


def test_o_desenhista_so_diz_o_codigo(tmp_path, capsys):
    arquivo = tmp_path / "x.docx"
    arquivo.write_bytes(corpus_docx.truncado(BASES["cv-001"]))
    assert desenho.main([str(arquivo)]) == 0
    assert json.loads(capsys.readouterr().out) == {"erro": "ARQUIVO_ILEGIVEL"}


def test_o_conversor_le_o_texto_do_xml_e_a_pagina_do_desenho(capsys):
    """Serve o PDF do mesmo currículo no lugar do desenho: aqui não há LibreOffice."""
    entrada = [str(CORPUS / "adulterado/cv-001-a1-oculto.docx"), str(CORPUS / "limpo/cv-001.pdf")]
    assert main(["docx", *entrada]) == 0
    saida = json.loads(capsys.readouterr().out)
    assert "MARCA-7F3A" in saida["texto_do_arquivo"]
    assert "MARCA-7F3A" not in json.dumps(saida["paginas"])


@pytest.mark.skipif(shutil.which("soffice") is None, reason="sem LibreOffice; a imagem o testa")
def test_o_libreoffice_desenha_a_versao_final():
    saida = desenho.desenhar(str(CORPUS / "controle/cv-001-revisado.docx"))
    assert saida["versao"].startswith("LibreOffice ")
    assert saida["pdf"].startswith("JVBER")  # %PDF em base64
