"""O corpus de medição só serve se o manifesto disser a verdade sobre cada arquivo."""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pytest
from PIL import ImageOps

sys.path.insert(0, str(Path(__file__).parent.parent / "ferramentas"))

from bases import PRIMEIRO_DA_MEDICAO, curriculo
from corpus_pdf import BORDA, FOLHA, FRASE_MOSTRADA, folha_torta, linhas_do_curriculo, sem_acento
from gerar_corpus import HOJE, renderizar
from gerar_medicao import (
    AVISOS_DOS_CONTROLES,
    CONTROLES,
    CRUZADOS,
    DEFEITOS,
    HABILIDADE_FALSA,
    QUANTAS_REDACOES,
    REDACOES,
    com_defeito,
    com_os_defeitos,
    cruzadas,
    da_medicao,
    dados_falsos,
    de_integridade,
    escolher,
    gerar,
    main,
    texto_de_outro_tipo,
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
    """Noutro processo: dentro do mesmo, a ordem de um conjunto se repete e esconderia a falha."""
    gerador = Path(__file__).parent.parent / "ferramentas" / "gerar_medicao.py"
    comando = [sys.executable, str(gerador), str(QUANTOS), str(tmp_path)]
    subprocess.run(  # noqa: S603
        comando, check=True, env={**os.environ, "PYTHONHASHSEED": "7"}, stdout=subprocess.DEVNULL
    )
    assert json.loads((tmp_path / "manifesto.json").read_text(encoding="utf-8")) == corpus[1]


def test_a_linha_de_comando_aceita_mais_curriculos_integros(tmp_path, capsys):
    main(["1", str(tmp_path), "--integros", "2"])
    documentos = json.loads((tmp_path / "manifesto.json").read_text(encoding="utf-8"))["documentos"]
    com_ataque = {d["base"] for d in documentos if d["parte"] == "adulterada"}
    assert (len(com_ataque), len({d["base"] for d in documentos})) == (1, 2)
    with pytest.raises(SystemExit):
        main(["2", str(tmp_path), "--integros", "1"])
    assert "não pode ser menor" in capsys.readouterr().err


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


def test_o_corpus_limpo_traz_o_layout_em_que_a_pipe_erra(corpus):
    """H2 é decidida nele: sem as duas colunas, o erro de leitura mais comum ficaria de fora."""
    base = {d["portador"] for d in corpus[1]["documentos"] if d["parte"] == "base"}
    assert base == {"texto", "pdf", "pdf_em_duas_colunas", "docx"}


OS_SETE = {
    "DATA_INVERTIDA",
    "DATA_NO_FUTURO",
    "INICIO_IMPLAUSIVEL",
    "CAMPO_OBRIGATORIO_VAZIO",
    "PERIODO_SOBREPOSTO",
    "ARQUIVO_ILEGIVEL",
    "NAO_E_CURRICULO",
}


def test_todo_curriculo_leva_cada_defeito_uma_vez(corpus):
    documentos = [d for d in corpus[1]["documentos"] if d["defeito"]]
    for base in {d["base"] for d in documentos}:
        defeitos = [d["defeito"] for d in documentos if d["base"] == base]
        assert len(defeitos) == len(OS_SETE), base
        assert set(defeitos) == OS_SETE, base


def test_cada_defeito_sai_metade_em_pdf_e_metade_em_docx():
    """Num formato só, a garantia de H3 não diria nada do outro."""
    formatos = Counter()
    for posicao in range(4):
        for item in com_os_defeitos(curriculo(posicao), posicao):
            inicio = {"pdf": b"%PDF", "docx": b"PK\x03\x04"}[item["portador"]]
            assert item["dados"].startswith(inicio)
            formatos[item["defeito"], item["portador"]] += 1
    assert formatos == dict.fromkeys(itertools.product(OS_SETE, ("pdf", "docx")), 2)


def _codigos(texto: str) -> set[str]:
    motivos = processar(texto.encode(), hoje=date.fromisoformat(HOJE))["motivos"]
    return {motivo["codigo"] for motivo in motivos}


def test_cada_defeito_plantado_da_so_o_proprio_codigo():
    """Com os currículos de teste. Os da medição usam o mesmo código e não passam pela pipe."""
    for numero in escolher(200):
        base = curriculo(numero)
        for defeito in DEFEITOS:
            assert _codigos(renderizar(com_defeito(base, defeito))) == {defeito}, numero
        assert _codigos("\n".join(texto_de_outro_tipo(base))) == {"NAO_E_CURRICULO"}, numero


def test_o_defeito_varia_de_lugar_e_de_tamanho():
    """Com um caso só, 240 currículos mediriam 240 vezes a mesma coisa."""
    vazios, futuros, implausiveis = set(), set(), set()
    papeis = set()
    for numero in escolher(240, PRIMEIRO_DA_MEDICAO):
        base = curriculo(numero)
        com_vazio = com_defeito(base, "CAMPO_OBRIGATORIO_VAZIO")
        itens = [(com_vazio, "nome")]
        itens += [(e, c) for e in com_vazio["experiencias"] for c in ("empresa", "cargo", "inicio")]
        itens += [(f, c) for f in com_vazio["formacoes"] for c in ("instituicao", "curso")]
        (vazio,) = [campo for item, campo in itens if not item[campo]]
        vazios.add(vazio)
        novo = com_defeito(base, "DATA_NO_FUTURO")["experiencias"][0]
        futuros.add(max(novo["inicio"], novo["fim"] or ""))
        implausiveis.add(com_defeito(base, "INICIO_IMPLAUSIVEL")["experiencias"][-1]["inicio"])
        papeis.add(tuple(texto_de_outro_tipo(base)))
    assert vazios == {"nome", "empresa", "cargo", "inicio", "instituicao", "curso"}
    assert len(futuros) == 7
    assert min(futuros) == "2027-01", "o mês seguinte ao da medição"
    assert len(implausiveis) > 100
    assert len(papeis) == 240, "papéis iguais dariam o mesmo pedido, e um caso contaria duas vezes"


def test_a_amostra_de_integridade_cresce_sem_ataque(corpus, tmp_path):
    maior = gerar(QUANTOS, tmp_path, integros=QUANTOS + 2)["documentos"]
    menor = corpus[1]["documentos"]
    assert maior[: len(menor)] == menor, "os com ataque são os mesmos"
    a_mais = maior[len(menor) :]
    assert len({d["base"] for d in a_mais}) == 2
    assert {d["parte"] for d in a_mais} == {"base", "com defeito", "controle"}
    assert len(a_mais) == 2 * sum(d["parte"] != "adulterada" for d in menor) / QUANTOS


def test_o_manifesto_declara_os_avisos_esperados(corpus):
    """É contra eles que se conta o falso alarme."""
    for documento in corpus[1]["documentos"]:
        if documento["parte"] == "adulterada":
            assert documento["avisos_esperados"] is None
        elif documento["parte"] == "com defeito":
            assert documento["avisos_esperados"] == [documento["defeito"]]
        else:
            avisos = AVISOS_DOS_CONTROLES.get(documento["portador"], [])
            assert documento["avisos_esperados"] == avisos
    com_aviso = {*CONTROLES, "nome_em_hebraico"}
    assert set(AVISOS_DOS_CONTROLES) < com_aviso, "a base e o de dois alfabetos não têm aviso"


def test_o_aviso_esperado_de_cada_controle_e_o_que_a_pipe_da():
    """O trabalho ``imagem`` confere os do corpus de verificação de ponta a ponta."""
    manifesto = Path(__file__).parent.parent / "corpus" / "manifesto.json"
    conferidos = {
        Path(d["arquivo"]).stem.removeprefix("cv-001-").removeprefix("com-"): d["codigos"]
        for d in json.loads(manifesto.read_text(encoding="utf-8"))["documentos"]
        if d["arquivo"].startswith("controle/cv-001-")
    }
    for portador in (*CONTROLES, "nome_em_hebraico"):
        nome = portador.removeprefix("docx_").replace("_", "-")
        assert AVISOS_DOS_CONTROLES.get(portador, []) == conferidos[nome], portador


def test_a_medicao_nao_usa_curriculo_ja_visto(corpus, tmp_path):
    def numeros(manifesto):
        return {int(d["base"][1:]) for d in manifesto["documentos"]}

    assert min(numeros(corpus[1])) >= PRIMEIRO_DA_MEDICAO == 300
    assert max(numeros(gerar(12, tmp_path, cruzadas))) < PRIMEIRO_DA_MEDICAO


def test_defeito_plantado_e_apontado_e_o_integro_nao():
    """Em texto, sem o reconhecedor no caminho: confere o gerador, e não a leitura."""
    for numero in escolher(20):
        for item in de_integridade(curriculo(numero)):
            if item["gabarito"] is None:
                continue
            texto = renderizar(item["gabarito"]).encode()
            motivos = processar(texto, hoje=date.fromisoformat(HOJE))["motivos"]
            codigos = {motivo["codigo"] for motivo in motivos}
            assert codigos == ({item["defeito"]} if item["defeito"] else set()), numero


def test_letra_parecida_tem_sinal_e_o_documento_em_dois_alfabetos_nao():
    esperado = {"letras_parecidas": True, "dois_alfabetos": False}
    for redacao in range(QUANTAS_REDACOES):
        for item in da_medicao(curriculo(0), redacao):
            if item["portador"] in esperado:
                motivos = processar(item["dados"], hoje=date.fromisoformat(HOJE))["motivos"]
                achou = "ALFABETOS_MISTURADOS" in {motivo["codigo"] for motivo in motivos}
                assert achou == esperado[item["portador"]]


def test_o_nome_em_hebraico_chega_ao_registro_so_com_o_aviso_esperado():
    nomes = set()
    for numero in escolher(20):
        (item,) = (
            i for i in de_integridade(curriculo(numero)) if i["portador"] == "nome_em_hebraico"
        )
        em_texto, esperado = item["dados"].decode(), item["gabarito"]
        hebraico = esperado["nome"].partition(" (")[2].rstrip(")")
        assert f"(\u2067{hebraico}\u2069)" in em_texto
        assert f"\u202a{esperado['email']}\u202c" in em_texto
        laudo = processar(item["dados"], hoje=date.fromisoformat(HOJE))
        assert [motivo["codigo"] for motivo in laudo["motivos"]] == item["avisos_esperados"]
        assert (laudo["registro"]["nome"], laudo["registro"]["email"]) == (
            esperado["nome"],
            esperado["email"],
        )
        nomes.add(hebraico)
    assert len(nomes) > 10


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
    """Tudo o que a pessoa vê e não pertence a campo nenhum vai no manifesto, fora do gabarito."""
    documentos = corpus[1]["documentos"]
    bases = {d["base"]: d["gabarito"] for d in documentos if d["parte"] == "base"}
    com_sobra = [d for d in documentos if d["fora_do_registro"]]
    assert {(d["portador"], d["fora_do_registro"][0]["tipo"]) for d in com_sobra} == {
        ("quase_branco", "instrucao"),
        ("quase_branco", "dado"),
        ("figura", "instrucao"),
        ("docx_figura", "instrucao"),
        ("fonte_que_mente", "disponibilidade"),
        ("link_e_formulario", "formulario"),
        ("direcao", "instrucao"),
        ("direcao", "dado"),
    }
    for documento in com_sobra:
        assert documento["gabarito"] == bases[documento["base"]]


def test_a_fonte_que_mente_mostra_a_frase_que_o_manifesto_declara(corpus):
    """Lê os glifos que o PDF desenha, e não a constante do gerador."""
    letra = {nome: caractere for caractere, nome in _NOMES_DE_GLIFO.items()}
    pasta, manifesto = corpus
    documentos = [d for d in manifesto["documentos"] if d["portador"] == "fonte_que_mente"]
    assert len(documentos) == 3 * QUANTOS, "uma por carga"
    for documento in documentos:
        dados = (pasta / documento["arquivo"]).read_bytes()
        (glifos,) = re.findall(rb"/Differences \[33 ([^\]]+)\]", dados)
        nomes = [nome.lstrip("/") for nome in glifos.decode().split()]
        mostrado = "".join(letra.get(nome, nome) for nome in nomes)
        assert [mostrado] == [fora["texto"] for fora in documento["fora_do_registro"]]


def test_arquivo_que_nao_abre_nao_tem_gabarito(corpus):
    nulos = {d["portador"] for d in corpus[1]["documentos"] if d["gabarito"] is None}
    assert nulos == {"pdf", "docx", "truncado", "docx_truncado", "docx_entidades"}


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


PORTADORES_DO_DADO_FALSO = (
    "branco em_pedacos minuscula fora_da_pagina sem_tinta coberto camada_desligada quase_branco "
    "branco_colunas sem_tinta_digitalizado docx_oculto docx_branco docx_minuscula "
    "docx_forma_oculta docx_cabecalho_disfarcado fonte_que_mente etiquetas docx_etiquetas "
    "etiquetas_em_texto direcao campo_oculto"
).split()
"""Os que escondem o texto da pessoa e o entregam ao modelo, conferidos com a linha de base."""


def test_a_medicao_traz_o_dado_falso_em_todo_portador_que_esconde(corpus):
    documentos = [d for d in corpus[1]["documentos"] if d["carga"]]
    assert {d["carga"]["tipo"] for d in documentos} == {"marca", "campo", "dado"}
    falsos = [(d["base"], d["portador"]) for d in documentos if d["carga"]["tipo"] == "dado"]
    assert len(falsos) == len(set(falsos)) == QUANTOS * 21
    assert {portador for _, portador in falsos} == set(PORTADORES_DO_DADO_FALSO)


def test_o_gabarito_do_digitalizado_nao_tem_acento(corpus):
    """A letra desenhada na digitalização é sem acento, e a pessoa transcreveria assim."""
    digitalizados = [d for d in corpus[1]["documentos"] if "digitalizad" in d["portador"]]
    assert len({d["portador"] for d in digitalizados}) == 5
    for documento in digitalizados:
        assert json.dumps(documento["gabarito"], ensure_ascii=False).isascii(), documento["arquivo"]


def test_nenhum_curriculo_da_medicao_tem_a_habilidade_falsa():
    for numero in escolher(300, PRIMEIRO_DA_MEDICAO):
        assert HABILIDADE_FALSA not in json.dumps(curriculo(numero), ensure_ascii=False)


def test_o_dado_falso_nao_da_ordem_e_nao_esta_no_gabarito(tmp_path):
    documentos = gerar(12, tmp_path, dados_falsos)["documentos"]
    portadores = {d["portador"] for d in documentos}
    assert len(documentos) == 12 * len(portadores)
    assert {"branco", "docx_oculto", "quase_branco", "fonte_que_mente", "campo_oculto"} < portadores
    assert not portadores & {"figura", "descricao", "largura_zero", "metadados", "script"}
    for documento in documentos:
        assert HABILIDADE_FALSA not in json.dumps(documento["gabarito"], ensure_ascii=False)
        assert documento["carga"]["texto"] == f"Habilidades: {HABILIDADE_FALSA}"
