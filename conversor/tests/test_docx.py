"""O DOCX por dentro, sem o LibreOffice: pacote hostil, versão final, campos, inventário e texto."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import time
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
PACOTE = "http://schemas.openxmlformats.org/package/2006/"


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
    return docx.texto(aberto, 2)[0].splitlines(), inventario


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
            {"acao": 1, "texto_auxiliar": 1},
        ),
        (f'<w:fldSimple w:instr="LINK x">{trecho("a")}</w:fldSimple>', ["a"], {"acao": 1}),
        (INICIO + _instrucao("PAGE") + trecho("sem fim"), ["sem fim"], {}),
        (INICIO + _instrucao("FORMTEXT") + MEIO + trecho("a") + FIM, ["a"], {"campo": 1}),
        (FIM + trecho("a"), ["a"], {}),
    ],
    ids=["pagina", "cortada", "aninhado", "simples", "aberto", "formulario", "so o fim"],
)
def test_do_campo_fica_o_resultado(tmp_path, corpo, linhas, inventario):
    achadas, achado = _ler(tmp_path, paragrafo(corpo))
    assert achadas == linhas
    assert achado == inventario


# Espaço de nomes


ESTRANHO = 'xmlns:x="urn:exemplo"'
DE_2010 = 'xmlns:x="http://schemas.microsoft.com/office/word/2010/wordml"'


@pytest.mark.parametrize("espaco", [ESTRANHO, DE_2010], ids=["estranho", "do formato"])
@pytest.mark.parametrize(
    "marca",
    [
        '<x:fldChar {} x:fldCharType="separate"/>',
        '<w:r><x:fldChar {} x:fldCharType="separate"/></w:r>',
        '<w:r><x:fldChar {} w:fldCharType="separate"/></w:r>',
        '<w:r><w:fldChar {} fldCharType="separate"/></w:r>',
        '<w:r><w:fldChar {} x:fldCharType="separate"/></w:r>',
    ],
)
def test_marca_de_outro_espaco_nao_abre_o_resultado_do_campo(tmp_path, marca, espaco):
    """O Word e o LibreOffice a ignoram, e escondem o que está na instrução."""
    na_instrucao = marca.format(espaco) + trecho("carga")
    campo = INICIO + _instrucao("PAGE") + na_instrucao + MEIO + trecho("7") + FIM
    assert _ler(tmp_path, paragrafo(campo)) == (["7"], {"texto_auxiliar": 1})


@pytest.mark.parametrize(
    ("corpo", "inventario"),
    [
        ('<w:fldSimple {} x:instr="PAGE" w:instr="DDEAUTO x"/>', {"acao": 1}),
        ('<w:fldSimple {} x:instr="FORMTEXT" w:instr="INCLUDETEXT x"/>', {"acao": 1}),
        ('<w:tblPr><w:tblCaption {} x:val="" w:val="a"/></w:tblPr>', {"texto_auxiliar": 1}),
        ("<x:oMath {}>" + trecho("carga") + "</x:oMath>", {"texto_auxiliar": 1}),
        ("<x:nota {}>" + trecho("carga") + "</x:nota>", {"texto_auxiliar": 1}),
        ("<x:nota {}/>", {}),
    ],
    ids=["dde", "formulario", "legenda", "equacao", "com texto", "sem texto"],
)
def test_o_que_e_de_espaco_estranho_nao_conta_como_do_formato(tmp_path, corpo, inventario):
    assert _ler(tmp_path, paragrafo(corpo.format(ESTRANHO))) == ([], inventario)


def test_o_texto_depois_do_elemento_estranho_fica(tmp_path):
    corpo = paragrafo(f"<w:r><w:t>a<x:y {ESTRANHO}>carga</x:y>b</w:t></w:r>")
    assert _ler(tmp_path, corpo) == (["ab"], {"texto_auxiliar": 1})


@pytest.mark.parametrize("disfarce", ['x:id="2"', 'r:id="2"', 'x:type="separator"', 'type="x"'])
def test_a_nota_sem_chamada_nao_se_disfarca(tmp_path, disfarce):
    """Mantida, o LibreOffice a mostraria no lugar da verdadeira."""
    documento = _com_notas(2)
    nota = documento._partes["word/footnotes.xml"]
    declarados = f'{ESTRANHO} xmlns:r="{corpus_docx._REL}" {disfarce} w:id="1"'.encode()
    documento._partes["word/footnotes.xml"] = nota.replace(b'w:id="1"', declarados)
    _, inventario, texto = _preparado(tmp_path, documento.bytes())
    assert texto.splitlines() == ["corpo", "nota 2"]
    assert inventario == {"texto_auxiliar": 2}


def test_o_que_embute_e_contado_pela_relacao_que_usa(tmp_path):
    documento = Docx()
    relacao = documento.parte("image", "x.xml", "<svg xmlns='http://www.w3.org/2000/svg'/>", "a/b")
    nome = f'xmlns:r="{corpus_docx._REL}" r:id="{relacao}"'
    documento.corpo.append(f'<w:altChunk {ESTRANHO} x:id="nada" w:id="nada" {nome}/>')
    assert _preparado(tmp_path, documento.bytes())[1] == {"anexo": 1}


@pytest.mark.parametrize("espaco", [W, ESTRITO], ids=["comum", "estrito"])
def test_a_revisao_do_word_2010_tambem_se_aplica(tmp_path, espaco):
    corpo = f"<x:conflictDel {DE_2010}>{trecho('a')}</x:conflictDel>" + trecho("b")
    assert _ler(tmp_path, paragrafo(corpo), espaco=espaco) == (["b"], {"revisao": 1})


@pytest.mark.parametrize(
    "xml",
    [
        f'<y:fldChar {ESTRITO.replace(":w", ":y")} y:fldCharType="separate"/>',
        f'<w:fldChar {ESTRITO.replace(":w", ":y")} y:fldCharType="separate"/>',
        '<w:altChunk xmlns:a="http://purl.oclc.org/ooxml/officeDocument/relationships" '
        f'xmlns:r="{corpus_docx._REL}" a:id="a" r:id="b"/>',
    ],
    ids=["elemento", "atributo", "relacao"],
)
def test_o_comum_e_o_estrito_na_mesma_parte_nao_se_leem(tmp_path, xml):
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _ler(tmp_path, paragrafo(xml))


@pytest.mark.parametrize("parte", ["[Content_Types].xml", "_rels/.rels"])
@pytest.mark.parametrize("dentro", [f"<x:y {ESTRANHO}/>", "<{0}><{0}/></{0}>"])
def test_as_listas_do_pacote_so_tem_o_que_e_delas(tmp_path, parte, dentro):
    partes = Docx().partes()
    nome = "Relationship" if parte.endswith(".rels") else "Default"
    fim = partes[parte].rindex(b"</")
    partes[parte] = partes[parte][:fim] + dentro.format(nome).encode() + partes[parte][fim:]
    assert _codigo(tmp_path, empacotar(partes)) == "ARQUIVO_ILEGIVEL"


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


# O que a revisão adversária achou


def _preparado(pasta: Path, dados: bytes, paginas: int = 2) -> tuple[pacote.Pacote, dict, str]:
    aberto = _abrir(pasta, dados)
    inventario = docx.preparar(aberto)
    return aberto, inventario, docx.texto(aberto, paginas)[0]


def _cabecalho(*referencias: tuple[str, str], secao: str = "", **opcoes) -> Docx:
    """Um documento com um cabeçalho por referência: o tipo de página e o texto."""
    documento = Docx()
    documento.corpo.append(paragrafo(trecho("corpo")))
    for pagina, texto in referencias:
        corpo_docx = paragrafo(trecho(texto))
        corpus_docx._cabecalho(documento, corpo_docx, pagina, **opcoes)
    documento.secao += secao
    return documento


CONFIGURACAO = "application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"


@pytest.mark.parametrize("relacao", ["header", "customXml", "image", "outra"])
@pytest.mark.parametrize("tipo", ["application/xml", "image/png", "application/octet-stream"])
def test_rotulo_falso_nao_esconde_o_cabecalho(tmp_path, relacao, tipo):
    """O LibreOffice segue a referência e ignora os dois rótulos."""
    documento = _cabecalho(relacao=relacao, conteudo=tipo)
    corpo = paragrafo(trecho("visto"), _apagado("x"), INICIO, _instrucao("DDE x"), MEIO, FIM)
    corpus_docx._cabecalho(documento, corpo, relacao=relacao, conteudo=tipo)
    aberto, inventario, texto = _preparado(tmp_path, documento.bytes())
    assert texto.splitlines() == ["corpo", "visto"]
    assert (inventario["revisao"], inventario["acao"]) == (1, 1)
    assert b"DDE" not in aberto.bytes()


@pytest.mark.parametrize(
    ("referencias", "secao", "paginas", "linhas"),
    [
        ([("first", "a")], "", 2, []),
        ([("first", "a")], '<w:titlePg w:val="0"/>', 2, []),
        ([("first", "a")], "<w:titlePg/>", 2, ["a"]),
        ([("even", "a")], "", 2, []),
        ([("default", "a"), ("first", "b")], "<w:titlePg/>", 2, ["a", "b"]),
        ([("default", "a"), ("first", "b")], "<w:titlePg/>", 1, ["b"]),
        ([("default", "a")], "", 1, ["a"]),
    ],
    ids=["sem capa", "capa desligada", "capa", "par", "capa e resto", "so a capa", "uma pagina"],
)
def test_so_entra_o_cabecalho_que_alguma_pagina_mostra(
    tmp_path, referencias, secao, paginas, linhas
):
    aberto = _abrir(tmp_path, _cabecalho(*referencias, secao=secao).bytes())
    inventario = docx.preparar(aberto)
    texto, sem_uso = docx.texto(aberto, paginas)
    assert texto.splitlines() == ["corpo", *linhas]
    # O que ficou de fora é contado, para o laudo dizer que há texto não lido
    assert inventario.get("texto_auxiliar", 0) + sem_uso == len(referencias) - len(linhas)


def test_cabecalho_par_so_com_a_configuracao(tmp_path):
    documento = _cabecalho(("even", "a"))
    configuracao = f"<w:settings {W}><w:evenAndOddHeaders/></w:settings>"
    documento.parte("settings", "settings.xml", configuracao, CONFIGURACAO)
    assert _preparado(tmp_path, documento.bytes())[2].splitlines() == ["corpo", "a"]


def test_cabecalho_igual_em_varias_secoes_entra_uma_vez(tmp_path):
    documento = _cabecalho(("default", "nome"))
    primeira = f"<w:p><w:pPr><w:sectPr>{documento.secao}</w:sectPr></w:pPr></w:p>"
    documento.corpo.append(primeira)
    documento.secao = ""
    corpus_docx._cabecalho(documento, paragrafo(trecho("nome")))
    texto = _preparado(tmp_path, documento.bytes())[2]
    assert texto.splitlines() == ["corpo", "nome"]


def _com_notas(*chamadas: int) -> Docx:
    documento = Docx()
    documento.corpo += [
        paragrafo(trecho("corpo"), f'<w:r><w:footnoteReference w:id="{n}"/></w:r>')
        for n in chamadas
    ]
    notas = '<w:footnote w:type="separator" w:id="0"><w:p/></w:footnote>' + "".join(
        f'<w:footnote w:id="{n}">{paragrafo(trecho(f"nota {n}"))}</w:footnote>' for n in (1, 2, 3)
    )
    tipo = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
    xml = f"<w:footnotes {W}>{notas}</w:footnotes>"
    documento.parte("footnotes", "footnotes.xml", xml, tipo)
    return documento


def test_nota_sem_chamada_sai_e_e_contada(tmp_path):
    """O LibreOffice liga nota e chamada pela ordem, e mostraria a 2 no lugar da 3."""
    _, inventario, texto = _preparado(tmp_path, _com_notas(1, 3).bytes())
    assert texto.splitlines() == ["corpo", "corpo", "nota 1", "nota 3"]
    assert inventario == {"texto_auxiliar": 1}


@pytest.mark.parametrize(
    ("corpo", "linhas", "inventario"),
    [
        ("<w:r><w:delText>a</w:delText></w:r>", [], {"revisao": 1}),
        (_instrucao("a"), [], {"texto_auxiliar": 1}),
        (
            INICIO + _instrucao("FORMTEXT") + MEIO + trecho("a") + _instrucao("b") + FIM,
            ["a"],
            {"campo": 1, "texto_auxiliar": 1},
        ),
        (INICIO + _instrucao('QUOTE "a"') + MEIO + FIM, [], {"texto_auxiliar": 1}),
        (INICIO + _instrucao("PAGE") + trecho("a") + MEIO + FIM, [], {"texto_auxiliar": 1}),
        (f"<w:pPr><w:pPrChange {AUTOR}>{trecho('a')}</w:pPrChange></w:pPr>", [], {"revisao": 1}),
    ],
    ids=["exclusao", "instrucao", "no formulario", "citacao", "na instrucao", "no formato"],
)
def test_o_que_o_editor_nao_mostra_sai_e_e_contado(tmp_path, corpo, linhas, inventario):
    assert _ler(tmp_path, paragrafo(corpo)) == (linhas, inventario)


def test_exclusao_nao_disfarca_o_campo_ativo(tmp_path):
    """Lido antes da versão final, o campo pareceria de formulário e ficaria."""
    formulario = f"<w:del {AUTOR}>{_instrucao('FORMTEXT ')}</w:del>"
    campo = INICIO + formulario + _instrucao('INCLUDETEXT "x"') + MEIO + trecho("a") + FIM
    assert _ler(tmp_path, paragrafo(campo)) == (["a"], {"revisao": 1, "acao": 1})


def test_marcador_entre_paragrafos_nao_impede_a_juncao(tmp_path):
    corpo = [paragrafo(MARCA, trecho("a ")), '<w:bookmarkEnd w:id="1"/>', paragrafo(trecho("b"))]
    assert _ler(tmp_path, *corpo)[0] == ["a b"]


def test_a_equacao_vira_texto(tmp_path):
    espaco = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
    conta = f"<m:oMath {espaco}><m:r><m:t>a</m:t></m:r><m:r><m:t>b</m:t></m:r></m:oMath>"
    linha = f"<m:oMathPara {espaco}>{conta}</m:oMathPara>"
    assert _ler(tmp_path, paragrafo(conta), paragrafo(linha))[0] == ["a b", "a b"]


def test_o_desenho_em_duas_versoes_conta_uma_vez(tmp_path):
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    caixa = paragrafo(f"<w:ins {AUTOR}>{trecho('a')}</w:ins>")
    corpo = (
        f'<w:r><mc:AlternateContent {mc}><mc:Choice Requires="wps">{caixa}</mc:Choice>'
        f"<mc:Fallback>{caixa}</mc:Fallback></mc:AlternateContent></w:r>"
    )
    assert _ler(tmp_path, paragrafo(corpo)) == (["a"], {"revisao": 1})


def test_o_t_do_smartart_embrulha_outro(tmp_path):
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    texto = f"<w:t><a:p {a}><a:r><a:t>a</a:t></a:r></a:p></w:t>"
    assert (
        _ler(tmp_path, paragrafo(texto, "<w:r><w:t>b<w:x/>c</w:t></w:r>"))[0] == ["", "a", "bc"][1:]
    )


def test_a_forma_oculta_sai_so_do_desenho(tmp_path):
    aberto = pacote.abrir(str(CORPUS / "adulterado/cv-001-a1-forma-oculta.docx"))
    docx.preparar(aberto)
    docx.tirar_formas_ocultas(aberto)
    with zipfile.ZipFile(io.BytesIO(aberto.bytes())) as novo:
        assert b"MARCA-7F3A" not in novo.read("word/document.xml")


@pytest.mark.parametrize("tipo", ["customXml", "outra", "image"])
def test_outro_documento_nao_entra_por_relacao_de_nome_trocado(tmp_path, tipo):
    documento = Docx()
    nome = documento.parte(tipo, "pedaco.html", "<html>MARCA-7F3A</html>", "text/html")
    documento.corpo.append(f'<w:altChunk r:id="{nome}"/>')
    aberto, inventario, _ = _preparado(tmp_path, documento.bytes())
    assert inventario == {"anexo": 1}
    regravado = zipfile.ZipFile(io.BytesIO(aberto.bytes()))
    assert "word/pedaco.html" not in regravado.namelist()
    assert b"altChunk" not in regravado.read("word/document.xml")


def test_binario_de_relacao_desconhecida_e_anexo(tmp_path):
    documento = Docx()
    documento.parte("qualquer", "x.exe", b"MZ carga", "application/octet-stream")
    aberto, inventario, _ = _preparado(tmp_path, documento.bytes())
    assert inventario == {"anexo": 1}
    assert "word/x.exe" not in zipfile.ZipFile(io.BytesIO(aberto.bytes())).namelist()


def test_xml_de_relacao_desconhecida_so_informa(tmp_path):
    documento = Docx()
    documento.parte("qualquer", "x.xml", "<dados>carga</dados>", "application/xml")
    assert _preparado(tmp_path, documento.bytes())[1] == {"metadado": 1}


def test_relacao_para_a_lista_de_tipos_nao_apaga_o_anexo(tmp_path):
    documento = Docx()
    documento.relacao("outra", "../[Content_Types].xml")
    assert _preparado(tmp_path, documento.bytes())[1] == {}
    solta = empacotar(documento.partes() | {"solta.exe": b"MZ"})
    assert _preparado(tmp_path, solta)[1] == {"anexo": 1}


def test_lista_de_relacoes_sem_dona_e_contada(tmp_path):
    vazia = f'<Relationships xmlns="{PACOTE}relationships"/>'.encode()
    dados = empacotar(Docx().partes() | {"word/_rels/nada.xml.rels": vazia})
    assert _preparado(tmp_path, dados)[1] == {"metadado": 1}


def test_pasta_com_dados(tmp_path):
    assert _codigo(tmp_path, _com("pasta/", b"carga")) == "ARQUIVO_ILEGIVEL"


@pytest.mark.parametrize(
    ("alvo", "item"),
    [
        ("file:///C:\\Modelos\\cv.dotx", "metadado"),
        ("C:\\Modelos\\cv.dotx", "metadado"),
        ("https://exemplo.test/cv.dotx", "acao"),
        ("file://servidor/cv.dotx", "acao"),
        ("file:////servidor/cv.dotx", "acao"),
        ("file:///%5C%5Cservidor/cv.dotx", "acao"),
        ("\\\\servidor\\cv.dotx", "acao"),
    ],
)
def test_modelo_no_disco_do_autor_nao_e_busca_de_fora(tmp_path, alvo, item):
    documento = Docx()
    documento.parte("settings", "settings.xml", f"<w:settings {W}/>", CONFIGURACAO)
    documento.relacoes_da_configuracao("attachedTemplate", alvo)
    aberto, inventario, _ = _preparado(tmp_path, documento.bytes())
    assert inventario == {item: 1}
    assert b"attachedTemplate" not in b"".join(
        zipfile.ZipFile(io.BytesIO(aberto.bytes())).read(n) for n in aberto.partes
    )


def test_nome_codificado_no_pacote(tmp_path):
    documento = Docx()
    documento.parte("image", "a%20b.bmp", b"BM", "image/bmp")
    assert _preparado(tmp_path, documento.bytes())[1] == {}


def test_svg_perde_a_dtd_e_nao_e_rejeitado(tmp_path):
    documento = Docx()
    svg = b'<!DOCTYPE svg [<!ENTITY a "carga">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>'
    documento.parte("image", "figura.svg", svg, "image/svg+xml")
    aberto = _preparado(tmp_path, documento.bytes())[0]
    regravado = zipfile.ZipFile(io.BytesIO(aberto.bytes())).read("word/figura.svg")
    assert b"DOCTYPE" not in regravado


def test_o_custo_acompanha_o_tamanho(tmp_path):
    """Eram 35 segundos com 40 mil inserções. A folga é para máquina lenta."""
    muitas = f"<w:ins {AUTOR}><w:r/></w:ins>" * 40_000
    inicio = time.monotonic()
    assert _ler(tmp_path, paragrafo(muitas))[1] == {"revisao": 40_000}
    assert time.monotonic() - inicio < 15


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


def test_libreoffice_morto_nao_vira_arquivo_ruim(monkeypatch):
    """Sem isto, a falta de memória sairia no laudo como defeito do documento."""
    morto = subprocess.CompletedProcess([], 137, b"", b"")
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: morto)
    with pytest.raises(SystemExit) as saida:
        desenho.main([str(CORPUS / "limpo/cv-001.docx")])
    assert saida.value.code == 137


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
