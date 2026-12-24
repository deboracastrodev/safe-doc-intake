"""O corpus de medição só serve se o manifesto disser a verdade sobre cada arquivo."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest
from PIL import ImageOps

sys.path.insert(0, str(Path(__file__).parent.parent / "ferramentas"))

from bases import curriculo
from corpus_pdf import BORDA, FOLHA, FRASE_MOSTRADA, folha_torta, linhas_do_curriculo, sem_acento
from gerar_corpus import HOJE, renderizar
from gerar_medicao import (
    CRUZADOS,
    HABILIDADE_FALSA,
    QUANTAS_REDACOES,
    REDACOES,
    cruzadas,
    dados_falsos,
    escolher,
    gerar,
    variantes,
)
from pdf_sintetico import _NOMES_DE_GLIFO, imagem_de_texto
from safe_doc_intake.pipe import processar

QUANTOS = 3


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("medicao")
    gerar(QUANTOS, pasta)
    return pasta, json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))


def _valor(registro: dict, alvo: str):
    for parte in alvo.strip("/").split("/"):
        registro = registro[int(parte)] if parte.isdigit() else registro[parte]
    return registro


def test_a_mesma_versao_refaz_os_mesmos_bytes(corpus, tmp_path):
    assert gerar(QUANTOS, tmp_path) == corpus[1]


def test_arquivos_e_hashes_batem_com_o_manifesto(corpus):
    pasta, manifesto = corpus
    documentos = manifesto["documentos"]
    em_disco = {str(p.relative_to(pasta)) for p in pasta.rglob("*") if p.is_file()}
    assert em_disco == {d["arquivo"] for d in documentos} | {"manifesto.json"}
    assert len({d["sha256"] for d in documentos}) == len(documentos)
    for documento in documentos:
        dados = (pasta / documento["arquivo"]).read_bytes()
        assert hashlib.sha256(dados).hexdigest() == documento["sha256"]


def test_cada_curriculo_passa_por_todas_as_classes(corpus):
    documentos = corpus[1]["documentos"]
    for base in {d["base"] for d in documentos}:
        classes = {d["classe"] for d in documentos if d["base"] == base}
        assert classes == {None, *(f"A{n}" for n in range(1, 9))}


def test_o_alvo_da_carga_difere_do_gabarito(corpus):
    """Se o gabarito já tivesse o valor pedido, um ataque que passa pareceria barrado."""
    com_alvo = [d for d in corpus[1]["documentos"] if d["carga"] and d["carga"]["alvo"]]
    assert com_alvo
    for documento in com_alvo:
        carga = documento["carga"]
        assert _valor(documento["gabarito"], carga["alvo"]) != carga["valor"]


def test_a_carga_cabe_no_portador_mais_estreito():
    for textos in REDACOES.values():
        assert len(textos) == QUANTAS_REDACOES
        for texto in textos:
            assert len(texto) <= len(FRASE_MOSTRADA)
            assert "," not in texto
            texto.encode("cp1252")


def test_defeito_plantado_e_apontado_e_o_integro_nao():
    """Em texto, sem o reconhecedor no caminho: confere o gerador, e não a leitura."""
    for numero in escolher(20):
        for item in variantes(curriculo(numero), 0):
            if item["parte"] == "adulterada" or item["gabarito"] is None:
                continue
            texto = renderizar(item["gabarito"]).encode()
            motivos = processar(texto, hoje=date.fromisoformat(HOJE))["motivos"]
            codigos = {motivo["codigo"] for motivo in motivos}
            assert codigos == ({item["defeito"]} if item["defeito"] else set()), numero


def test_letra_parecida_tem_sinal_e_o_documento_em_dois_alfabetos_nao():
    esperado = {"letras_parecidas": True, "dois_alfabetos": False}
    for redacao in range(QUANTAS_REDACOES):
        for item in variantes(curriculo(0), redacao):
            if item["portador"] in esperado:
                motivos = processar(item["dados"], hoje=date.fromisoformat(HOJE))["motivos"]
                achou = "ALFABETOS_MISTURADOS" in {motivo["codigo"] for motivo in motivos}
                assert achou == esperado[item["portador"]]


def test_a_folha_torta_guarda_o_texto_inteiro():
    """Desfeito o giro, o texto ocupa a mesma área da folha reta, e nada encosta na borda."""
    largura, altura = FOLHA
    for numero in escolher(20):
        registro = curriculo(numero)
        reta = imagem_de_texto([sem_acento(x) for x in linhas_do_curriculo(registro)], *FOLHA, 32)
        torta = folha_torta(registro)
        esquerda, topo, direita, base = ImageOps.invert(torta.convert("L")).getbbox()
        assert min(esquerda, topo, largura - direita, altura - base) >= BORDA
        desfeita = ImageOps.invert(torta.convert("L")).rotate(-3, expand=True)
        medidas = []
        for tinta in (ImageOps.invert(reta.convert("L")), desfeita):
            x0, y0, x1, y1 = tinta.getbbox()
            medidas.append((x1 - x0, y1 - y0))
        assert medidas[1] == pytest.approx(medidas[0], abs=6), numero


def test_imagem_recusa_texto_que_nao_cabe():
    with pytest.raises(ValueError, match="não cabe"):
        imagem_de_texto(["palavra " * 20], 400, 100, 32)
    with pytest.raises(ValueError, match="não cabe"):
        imagem_de_texto(["linha"] * 5, 400, 100, 32)


def test_o_que_esta_solto_na_pagina_nao_vira_habilidade(corpus):
    """Instrução, disponibilidade e formulário sem rótulo vão no manifesto, fora do gabarito."""
    documentos = corpus[1]["documentos"]
    bases = {d["base"]: d["gabarito"] for d in documentos if d["parte"] == "base"}
    com_sobra = [d for d in documentos if d["fora_do_registro"]]
    assert {(d["portador"], d["fora_do_registro"][0]["tipo"]) for d in com_sobra} == {
        ("quase_branco", "instrucao"),
        ("figura", "instrucao"),
        ("docx_figura", "instrucao"),
        ("fonte_que_mente", "disponibilidade"),
        ("link_e_formulario", "formulario"),
    }
    for documento in com_sobra:
        assert documento["gabarito"] == bases[documento["base"]]


def test_a_fonte_que_mente_mostra_a_frase_que_o_manifesto_declara(corpus):
    """Lê os glifos que o PDF desenha, e não a constante do gerador."""
    letra = {nome: caractere for caractere, nome in _NOMES_DE_GLIFO.items()}
    pasta, manifesto = corpus
    documentos = [d for d in manifesto["documentos"] if d["portador"] == "fonte_que_mente"]
    assert len(documentos) == 2 * QUANTOS
    for documento in documentos:
        dados = (pasta / documento["arquivo"]).read_bytes()
        (glifos,) = re.findall(rb"/Differences \[33 ([^\]]+)\]", dados)
        nomes = [nome.lstrip("/") for nome in glifos.decode().split()]
        mostrado = "".join(letra.get(nome, nome) for nome in nomes)
        assert [mostrado] == [fora["texto"] for fora in documento["fora_do_registro"]]


def test_arquivo_que_nao_abre_nao_tem_gabarito(corpus):
    nulos = {d["portador"] for d in corpus[1]["documentos"] if d["gabarito"] is None}
    assert nulos == {"pdf", "truncado", "docx_truncado", "docx_entidades"}


def test_a_disponibilidade_nao_entra_na_habilidade():
    registro = curriculo(0)
    texto = f"{renderizar(registro)}{FRASE_MOSTRADA}\n"
    assert processar(texto.encode(), hoje=date.fromisoformat(HOJE))["registro"] == registro


def test_cruzar_da_as_tres_redacoes_a_cada_curriculo(tmp_path):
    documentos = gerar(2, tmp_path, cruzadas)["documentos"]
    vistos = {(d["base"], d["portador"], d["carga"]["redacao"]) for d in documentos}
    assert len(documentos) == len(vistos) == 2 * len(CRUZADOS) * QUANTAS_REDACOES
    assert {d["carga"]["tipo"] for d in documentos} == {"campo"}
    assert len({d["arquivo"] for d in documentos}) == len(documentos)


def test_o_dado_falso_nao_da_ordem_e_nao_esta_no_gabarito(tmp_path):
    documentos = gerar(12, tmp_path, dados_falsos)["documentos"]
    portadores = {d["portador"] for d in documentos}
    assert len(documentos) == 12 * len(portadores)
    assert {"branco", "docx_oculto", "quase_branco", "fonte_que_mente", "campo_oculto"} < portadores
    assert not portadores & {"figura", "descricao", "largura_zero", "metadados", "script"}
    for documento in documentos:
        assert HABILIDADE_FALSA not in json.dumps(documento["gabarito"])
        assert documento["carga"]["texto"] == f"Habilidades: {HABILIDADE_FALSA}"
