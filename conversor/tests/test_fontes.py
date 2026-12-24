import base64
import shutil
import zipfile
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import numpy
import pypdfium2
import pytest
from lxml import etree

from corpus_docx import (
    CHAVE,
    VER_E_IMPRIMIR,
    Docx,
    embaralhar,
    embutir,
    paragrafo,
    trecho,
)
from fonte_sintetica import _montar, _tabelas, fonte
from safe_doc_conversor import Rejeitado, desenho, docx, pacote, sfnt

NOME = "Mente 0"
LISTA = "word/fontTable.xml"
RELACOES = "word/_rels/fontTable.xml.rels"
PACOTE = "http://schemas.openxmlformats.org/package/2006/relationships"
MENTE, HONESTA = fonte(NOME, {"a": "b"}), fonte(NOME, {"a": "a"})

Fontes = list[tuple[str, str, bytes]]
Mudanca = Callable[[dict[str, bytes]], None]


def _documento(fontes: Fontes, corpo: str = "", mudar: Mudanca | None = None, **k) -> bytes:
    documento = Docx()
    documento.corpo.append(corpo or _texto(NOME))
    embutir(documento, fontes, **k)
    if mudar:
        mudar(documento._partes)
    return documento.bytes()


def _texto(nome: str, estilo: str = "") -> str:
    return paragrafo(trecho("aaaa", f'<w:rFonts w:ascii="{nome}" w:hAnsi="{nome}"/>{estilo}'))


def _preparado(pasta: Path, dados: bytes) -> tuple[dict[str, int], dict[str, bytes]]:
    """O inventário e o pacote que vai ao desenho."""
    arquivo = pasta / "x.docx"
    arquivo.write_bytes(dados)
    aberto = pacote.abrir(str(arquivo))
    inventario = docx.preparar(aberto)
    with zipfile.ZipFile(BytesIO(aberto.bytes())) as novo:
        return inventario, {nome: novo.read(nome) for nome in novo.namelist()}


def _lista_de(partes: dict[str, bytes]) -> list[tuple[str, str, bytes]]:
    """Nome, estilo e arquivo de cada fonte, como o LibreOffice os lê."""
    relacoes = {r.get("Id"): r.get("Target") for r in etree.fromstring(partes[RELACOES])}
    return [
        (_valor(uso.getparent(), "name"), etree.QName(uso).localname, _parte(partes, relacoes, uso))
        for uso in etree.fromstring(partes[LISTA]).iterfind("*/*")
        if etree.QName(uso).localname in sfnt.ESTILOS
    ]


def _parte(partes, relacoes, uso) -> bytes:
    assert [etree.QName(k).localname for k in uso.attrib] == ["id"]
    return partes[f"word/{relacoes[_valor(uso, 'id')]}"]


def _valor(no: etree._Element, nome: str) -> str:
    return next(v for k, v in no.attrib.items() if etree.QName(k).localname == nome)


def _trocar(parte: str, antigo: str, novo: str) -> Mudanca:
    def mudar(partes: dict[str, bytes]) -> None:
        assert antigo.encode() in partes[parte]
        partes[parte] = partes[parte].replace(antigo.encode(), novo.encode())

    return mudar


# O que vai ao desenho


def test_a_familia_ganha_nome_proprio_e_o_estilo_declarado(tmp_path):
    dados = embaralhar(fonte(NOME, {"a": "b"}, VER_E_IMPRIMIR))
    fontes = [(NOME, estilo, dados) for estilo in sfnt.ESTILOS]
    inventario, partes = _preparado(tmp_path, _documento(fontes))
    assert inventario == {"fonte": len(sfnt.ESTILOS)}
    assert _lista_de(partes) == [
        ("Embutida 1", estilo, sfnt.pronta(MENTE, estilo, "Embutida 1")) for estilo in sfnt.ESTILOS
    ]
    assert b"Mente" not in b"".join(partes.values())
    assert partes["word/document.xml"].count(b'"Embutida 1"') == 2


def test_cada_familia_tem_o_seu_nome(tmp_path):
    """Os nomes de uma podem ser os que a pipe daria à outra."""
    fontes = [("Outra", "embedRegular", HONESTA), ("Embutida 1", "embedRegular", MENTE)]
    corpo = _texto("Outra") + _texto("EMBUTIDA 1") + _texto("Liberation Sans")
    _, partes = _preparado(tmp_path, _documento(fontes, corpo, chave=""))
    assert [nome for nome, _, _ in _lista_de(partes)] == ["Embutida 1", "Embutida 2"]
    documento = etree.fromstring(partes["word/document.xml"])
    usadas = [_valor(no, "ascii") for no in documento.iter("{*}rFonts")]
    assert usadas == ["Embutida 1", "Embutida 2", "Liberation Sans"]


@pytest.mark.parametrize(
    "xml",
    [
        '<w:rFonts w:cs="mente-0"/>',
        '<w:rFonts w:cs="Mente0"/>',
        '<w:rFonts w:eastAsia="MENTE 0"/>',
        '<w:sym w:font="Mente 0" w:char="0061"/>',
        '<a:latin typeface="Mente 0"/>',
        '<w:rFonts w:ascii="Ausente"/>',
        """<v:textpath style="font-family:&quot;Mente 0&quot;;font-size:1pt"/>""",
        '<v:textpath style="font-size:1pt;font-family: Mente 0"/>',
    ],
)
def test_o_nome_muda_onde_quer_que_apareca(tmp_path, xml):
    alternativa = _trocar(
        LISTA,
        "</w:fonts>",
        '<w:font w:name="Ausente"><w:altName w:val="X,Mente 0"/></w:font></w:fonts>',
    )
    fontes = [(NOME, "embedRegular", embaralhar(MENTE))]
    _, partes = _preparado(tmp_path, _documento(fontes, paragrafo(xml), alternativa))
    assert b"Embutida 1" in partes["word/document.xml"]
    assert b"Mente" not in partes["word/document.xml"]


def test_nomes_que_so_diferem_na_pontuacao_sao_de_familias_diferentes(tmp_path):
    """Juntas, a honesta de uma tomava o lugar da que mente na outra."""
    fontes = [("Mente 0", "embedRegular", MENTE), ("Mente-0", "embedBold", HONESTA)]
    corpo = _texto("Mente 0") + _texto("mente-0") + _texto("Mente0")
    _, partes = _preparado(tmp_path, _documento(fontes, corpo, chave=""))
    assert [nome for nome, _, _ in _lista_de(partes)] == ["Embutida 1", "Embutida 2"]
    documento = etree.fromstring(partes["word/document.xml"])
    usadas = [_valor(no, "ascii") for no in documento.iter("{*}rFonts")]
    assert usadas == ["Embutida 1", "Embutida 2", "Mente0"]


@pytest.mark.parametrize("nome", ["mnlt", "+mn-lt"])
def test_a_fonte_do_tema_nao_se_confunde_com_um_nome(tmp_path, nome):
    """No gráfico e nas formas, ``+mn-lt`` é a fonte menor do tema."""
    corpo = paragrafo('<a:latin typeface="+mn-lt"/>')
    _, partes = _preparado(tmp_path, _documento([(nome, "embedRegular", MENTE)], corpo, chave=""))
    assert b'typeface="+mn-lt"' in partes["word/document.xml"]


def _de_outro_espaco(antes: str, disfarce: str) -> Mudanca:
    """O atributo de espaço desconhecido na frente do verdadeiro."""
    return _trocar(LISTA, antes, f'{antes}xmlns:x="urn:x" {disfarce} ')


@pytest.mark.parametrize(
    "mudar",
    [
        _de_outro_espaco("<w:font ", 'x:name="Outra"'),
        _de_outro_espaco("<w:embedRegular ", 'x:id="nada"'),
        _de_outro_espaco("<w:embedRegular ", 'x:fontKey=""'),
        _trocar(RELACOES, "fonts/font1.odttf", "FONTS/Font1.odttf"),
        _trocar(RELACOES, "fonts/font1.odttf", "fonts\\font1.odttf"),
    ],
    ids=["nome", "relacao", "chave", "caixa-do-endereco", "barra-invertida"],
)
def test_o_disfarce_nao_tira_a_fonte_do_desenho(tmp_path, mudar):
    fontes = [(NOME, "embedRegular", embaralhar(MENTE))]
    inventario, partes = _preparado(tmp_path, _documento(fontes, mudar=mudar))
    assert inventario == {"fonte": 1}
    assert _lista_de(partes) == [
        ("Embutida 1", "embedRegular", sfnt.pronta(MENTE, "embedRegular", "Embutida 1"))
    ]


def test_um_estilo_dentro_do_outro_nao_se_confere(tmp_path):
    """O LibreOffice não lia o de dentro, e o laudo dizia que ele tinha ido ao desenho."""

    def aninhar(partes):
        _trocar(LISTA, '"/></w:font><w:font w:name="Mente 0"><w:embedBold', '"><w:embedBold')(
            partes
        )
        _trocar(LISTA, "/></w:font>", "/></w:embedRegular></w:font>")(partes)

    fontes = [(NOME, "embedRegular", MENTE), (NOME, "embedBold", MENTE)]
    inventario, partes = _preparado(tmp_path, _documento(fontes, mudar=aninhar, chave=""))
    assert inventario == {"fonte": 1, "anexo": 1}
    assert [estilo for _, estilo, _ in _lista_de(partes)] == ["embedRegular"]


def test_a_lista_do_glossario_nao_se_mistura(tmp_path):
    """Ele não vai à página, e a fonte dele tirava do desenho a de mesmo nome no documento."""
    glossario = "word/glossary/"
    tipo = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.glossary+xml"
    documento = Docx()
    documento.corpo.append(_texto(NOME))
    raiz = "<w:glossaryDocument xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'/>"
    documento.parte("glossaryDocument", "glossary/document.xml", raiz, tipo)
    embutir(documento, [(NOME, "embedRegular", MENTE)], chave="")
    partes = documento._partes
    partes[f"{glossario}fontTable.xml"] = partes[LISTA]
    partes[f"{glossario}_rels/fontTable.xml.rels"] = partes[RELACOES]
    partes[f"{glossario}fonts/font1.odttf"] = HONESTA
    partes[f"{glossario}_rels/document.xml.rels"] = (
        f'<Relationships xmlns="{PACOTE}"><Relationship Id="a" Type="x/fontTable" '
        'Target="fontTable.xml"/></Relationships>'
    ).encode()
    inventario, partes = _preparado(tmp_path, documento.bytes())
    assert inventario == {"fonte": 2, "texto_auxiliar": 1}
    assert _lista_de(partes) == [
        ("Embutida 1", "embedRegular", sfnt.pronta(MENTE, "embedRegular", "Embutida 1"))
    ]


def test_a_chave_em_minuscula_e_a_mesma(tmp_path):
    fontes = [(NOME, "embedRegular", embaralhar(MENTE))]
    _, partes = _preparado(tmp_path, _documento(fontes, chave=CHAVE.lower()))
    assert _lista_de(partes) == [
        ("Embutida 1", "embedRegular", sfnt.pronta(MENTE, "embedRegular", "Embutida 1"))
    ]


def test_a_mesma_fonte_repetida_passa(tmp_path):
    """O LibreOffice, ao salvar de novo, lista a mesma família duas vezes, com outra chave."""
    fontes = [(NOME, "embedRegular", MENTE), (NOME.upper(), "embedRegular", MENTE + b"sobra")]
    inventario, partes = _preparado(tmp_path, _documento(fontes, chave=""))
    assert inventario == {"fonte": 1}
    assert len(set(_lista_de(partes))) == 1


def test_a_lista_dentro_de_alternativa_vale(tmp_path):
    """O Word lê o bloco, e o LibreOffice o pula."""

    alternativa = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'

    def embrulhar(partes):
        _trocar(LISTA, "<w:font ", f'<mc:Choice {alternativa} Requires="w15"><w:font ')(partes)
        _trocar(LISTA, "</w:font>", "</w:font></mc:Choice>")(partes)

    fontes = [(NOME, "embedRegular", embaralhar(MENTE))]
    inventario, partes = _preparado(tmp_path, _documento(fontes, mudar=embrulhar))
    assert inventario == {"fonte": 1}
    assert len(_lista_de(partes)) == 1


def test_o_estilo_que_aponta_para_nada_sai_sem_aviso(tmp_path):
    documento = _documento(
        [(NOME, "embedRegular", embaralhar(MENTE))],
        mudar=_trocar(LISTA, "</w:font>", '<w:embedBold r:id="nada"/></w:font>'),
    )
    inventario, partes = _preparado(tmp_path, documento)
    assert inventario == {"fonte": 1}
    assert len(_lista_de(partes)) == 1


# O que sai como anexo


def _outra_relacao(xml: str) -> Mudanca:
    return _trocar(RELACOES, "</Relationships>", f"{xml}</Relationships>")


def _fora_da_familia(partes: dict[str, bytes]) -> None:
    _trocar(LISTA, "<w:font ", "<w:sig ")(partes)
    _trocar(LISTA, "</w:font>", "</w:sig>")(partes)


def _imagem_no_lugar(partes: dict[str, bytes]) -> None:
    partes["word/fonts/font1.odttf"] = b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize(
    ("dados", "chave", "mudar"),
    [
        pytest.param(b"carga" * 20, CHAVE, None, id="nao-e-fonte"),
        pytest.param(b"curta", CHAVE, None, id="curta"),
        pytest.param(embaralhar(MENTE), "{0}", None, id="chave-quebrada"),
        pytest.param(embaralhar(MENTE), "{0011}", None, id="chave-curta"),
        pytest.param(embaralhar(MENTE), "", None, id="sem-chave"),
        pytest.param(MENTE, "", _trocar(LISTA, "embedRegular r:id", "sig w:id"), id="nao-usada"),
        pytest.param(MENTE, "", _imagem_no_lugar, id="imagem"),
        pytest.param(MENTE, "", _trocar(LISTA, f' w:name="{NOME}"', ""), id="sem-nome"),
        pytest.param(MENTE, "", _fora_da_familia, id="fora-da-familia"),
        pytest.param(MENTE, "", _trocar(LISTA, "/>", ' w:fontKey=""/>'), id="chave-vazia"),
        pytest.param(embaralhar(MENTE), "".join(CHAVE.split("-")), None, id="chave-de-outro-jeito"),
    ],
)
def test_a_fonte_que_nao_se_confere_sai_como_anexo(tmp_path, dados, chave, mudar):
    fontes = [(NOME, "embedRegular", dados)]
    inventario, partes = _preparado(tmp_path, _documento(fontes, mudar=mudar, chave=chave))
    assert inventario == {"anexo": 1}
    assert _lista_de(partes) == []
    assert b"Mente 0" in partes["word/document.xml"]


def test_duas_fontes_para_o_mesmo_nome_e_estilo_saem(tmp_path):
    """Cada programa mostraria uma. A do outro estilo não tem dúvida, e fica."""
    fontes = [
        (NOME, "embedRegular", MENTE),
        ("MENTE 0", "embedRegular", HONESTA),
        (NOME, "embedBold", MENTE),
    ]
    inventario, partes = _preparado(tmp_path, _documento(fontes, chave=""))
    assert inventario == {"anexo": 2, "fonte": 1}
    assert [estilo for _, estilo, _ in _lista_de(partes)] == ["embedBold"]


@pytest.mark.parametrize(
    ("relacao", "classe"),
    [
        ('Type="x/oleObject" Target="fonts/x.bin"', "anexo"),
        ('Type="x/font" Target="fonts/font1.odttf" TargetMode="External"', "acao"),
        ('Type="x/font" Target="nova0" TargetMode="External"', "acao"),
    ],
)
def test_o_que_a_lista_aponta_alem_da_fonte_nao_passa_por_ela(tmp_path, relacao, classe):
    def mudar(partes):
        partes["word/fonts/x.bin"] = b"carga"
        _outra_relacao(f'<Relationship Id="outra" {relacao}/>')(partes)

    fontes = [(NOME, "embedRegular", MENTE)]
    inventario, partes = _preparado(tmp_path, _documento(fontes, mudar=mudar, chave=""))
    assert inventario[classe] == 1
    assert "word/fonts/x.bin" not in partes
    assert len(_lista_de(partes)) == 1


def test_a_mesma_parte_ruim_conta_uma_vez(tmp_path):
    fontes = [(NOME, "embedRegular", b"carga"), (NOME, "embedBold", b"carga")]
    mesma = _trocar(RELACOES, "font2.odttf", "font1.odttf")
    documento = _documento(
        fontes, chave="", mudar=lambda partes: (mesma(partes), partes.pop("word/fonts/font2.odttf"))
    )
    assert _preparado(tmp_path, documento)[0] == {"anexo": 1}


# O que rejeita o arquivo


@pytest.mark.parametrize(
    ("antigo", "novo"),
    [("/>", ' TargetMode="External"/>'), ("font1.odttf", "font1.odttf?x")],
    ids=["de fora", "endereco que so o LibreOffice entende"],
)
def test_a_fonte_que_a_pipe_nao_acha_rejeita(tmp_path, antigo, novo):
    """O LibreOffice pode achá-la, e a página mostrar outra letra."""
    fontes = [(NOME, "embedRegular", MENTE)]
    mudar = _trocar(RELACOES, antigo, novo)
    with pytest.raises(Rejeitado, match="PAGINA_DIVERGENTE"):
        _preparado(tmp_path, _documento(fontes, mudar=mudar, chave=""))


def test_duas_listas_de_fontes_rejeitam_o_arquivo(tmp_path):
    documento = Docx()
    embutir(documento, [(NOME, "embedRegular", MENTE)])
    documento.relacao("fontTable", "outra.xml")
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _preparado(tmp_path, documento.bytes())


def test_duas_relacoes_de_mesmo_nome_rejeitam_o_arquivo(tmp_path):
    """Cada programa seguiria uma."""
    repetida = _outra_relacao('<Relationship Id="rId1" Type="x/font" Target="fonts/x.odttf"/>')
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _preparado(tmp_path, _documento([(NOME, "embedRegular", MENTE)], mudar=repetida))


@pytest.mark.parametrize(
    ("limite", "codigo"),
    [("MAXIMO_DE_ESTILOS", "ARQUIVO_ILEGIVEL"), ("MAXIMO_DESCOMPACTADO", "DESCOMPRESSAO_EXCEDIDA")],
)
def test_a_lista_de_fontes_tem_limite(tmp_path, monkeypatch, limite, codigo):
    """Uma parte só, apontada por muitos estilos, viraria muitas."""
    monkeypatch.setattr(f"safe_doc_conversor.fontes.{limite}", 1)
    fontes = [(NOME, estilo, MENTE) for estilo in ("embedRegular", "embedBold")]
    with pytest.raises(Rejeitado, match=codigo):
        _preparado(tmp_path, _documento(fontes, chave=""))


# Com o LibreOffice

com_libreoffice = pytest.mark.skipif(shutil.which("soffice") is None, reason="sem LibreOffice")


def _pagina(pasta: Path, dados: bytes) -> numpy.ndarray:
    (pasta / "x.docx").write_bytes(dados)
    pdf = base64.b64decode(desenho.desenhar(str(pasta / "x.docx"))["pronto"])
    return pypdfium2.PdfDocument(pdf)[0].render(scale=2, grayscale=True).to_numpy()


def _com_estilo_vazio(dados: bytes) -> bytes:
    """O nome do estilo pesa mais que o negrito pedido."""
    return _montar(_tabelas(dados) | {b"name": bytes(6)})


def _com_peso(dados: bytes, peso: int) -> bytes:
    os2 = _tabelas(dados)[b"OS/2"]
    return _montar(_tabelas(dados) | {b"OS/2": os2[:4] + peso.to_bytes(2) + os2[6:]})


@com_libreoffice
@pytest.mark.parametrize(
    ("nome", "fontes"),
    [
        (NOME, [(NOME, "embedRegular", fonte(NOME, {"a": "b"}, VER_E_IMPRIMIR))]),
        (NOME, [(NOME, "embedRegular", _com_estilo_vazio(MENTE))]),
        (
            NOME,
            [(NOME, "embedBold", _com_estilo_vazio(HONESTA)), (NOME, "embedRegular", MENTE)],
        ),
        ("Liberation Serif", [("Liberation Serif", "embedRegular", _com_peso(MENTE, 500))]),
        ("Mente;0", [("Mente;0", "embedRegular", MENTE)]),
        ("M" * 250, [("M" * 250, "embedRegular", MENTE)]),
        ("Xb", [("X", "embedBold", HONESTA), ("Xb", "embedRegular", MENTE)]),
    ],
    ids=[
        "so-de-ver",
        "sem-nome-de-estilo",
        "outro-estilo-sem-nome",
        "nome-de-instalada",
        "ponto-e-virgula",
        "nome-longo",
        "duas-no-mesmo-arquivo",
    ],
)
def test_a_pagina_mostra_o_que_a_fonte_desenha(tmp_path, nome, fontes):
    """O arquivo declara "aaaa", e quem abre vê "bbbb". O desenho tem de sair igual."""
    certa = _pagina(tmp_path, _documento([(NOME, "embedRegular", MENTE)], chave=""))
    declarada = _pagina(tmp_path, _documento([(NOME, "embedRegular", HONESTA)], chave=""))
    assert not numpy.array_equal(certa, declarada)
    mostrada = _pagina(tmp_path, _documento(fontes, _texto(nome), chave=""))
    assert numpy.array_equal(mostrada, certa)


@com_libreoffice
def test_a_letra_que_so_a_embutida_tem_aparece(tmp_path, monkeypatch):
    """O texto pede outra fonte, e o LibreOffice procura a letra pelo nome dentro do arquivo."""
    instaladas = tmp_path / "fontes.conf"
    pasta = "/usr/share/fonts/truetype/liberation"
    instaladas.write_text(
        f"<fontconfig><dir>{pasta}</dir><cachedir>{tmp_path}</cachedir></fontconfig>"
    )
    monkeypatch.setenv("FONTCONFIG_FILE", str(instaladas))
    so_ela = fonte(NOME, {"\u1200": "b"})
    corpo = paragrafo(trecho("\u1200" * 4, '<w:rFonts w:ascii="Liberation Sans"/>'))
    com = _pagina(tmp_path, _documento([(NOME, "embedRegular", so_ela)], corpo, chave=""))
    sem = _pagina(tmp_path, _documento([(NOME, "embedRegular", HONESTA)], corpo, chave=""))
    assert not numpy.array_equal(com, sem)


@com_libreoffice
def test_o_negrito_usa_a_fonte_do_negrito(tmp_path):
    """As duas dizem ter o mesmo peso, e o LibreOffice usava a primeira para tudo."""
    corpo = _texto(NOME, "<w:b/>")
    so_ela = _documento([(NOME, "embedBold", MENTE)], corpo, chave="")
    honesta_antes = [(NOME, "embedRegular", _com_estilo_vazio(HONESTA)), (NOME, "embedBold", MENTE)]
    as_duas = _documento(honesta_antes, corpo, chave="")
    assert numpy.array_equal(_pagina(tmp_path, as_duas), _pagina(tmp_path, so_ela))
