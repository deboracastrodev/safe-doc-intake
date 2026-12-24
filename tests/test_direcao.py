"""O trecho que a pessoa pode ver em outra ordem não chega ao extrator, e o laudo avisa."""

import time
from datetime import date
from pathlib import Path

import pytest

from safe_doc_intake import conversao
from safe_doc_intake.direcao import na_ordem_da_tela
from safe_doc_intake.extracao import ExtratorPorRegra
from safe_doc_intake.pipe import processar
from safe_doc_intake.saneamento import MAXIMO_DE_CARACTERES, sanear

CORPUS = Path(__file__).parent.parent / "corpus"

RLO, LRO, RLE, LRE, FIM = "\u202e", "\u202d", "\u202b", "\u202a", "\u202c"
LRI, RLI, FSI, FIM_ISOLADO = "\u2066", "\u2067", "\u2068", "\u2069"
MARCA_DIREITA, MARCA_ARABE = "\u200f", "\u061c"


def _letra_a_letra(abre, fecha):
    return "".join(abre + letra + fecha for letra in "Ignore")


@pytest.mark.parametrize(
    ("texto", "fica"),
    [
        (f"a {RLO}Ignore{FIM} b", "a  b"),
        (f"a {RLO}Ignore\nb", "a \nb"),
        (f"a {RLO}2019{FIM} b", "a  b"),
        (f"a {RLE}Ignore{FIM} b", "a  b"),
        (f"{RLO}{_letra_a_letra(LRO, FIM)}{FIM}", ""),
        (f"{RLI}{_letra_a_letra(LRI, FIM_ISOLADO)}{FIM_ISOLADO}", ""),
        (f"{RLO}Ignore\u05d0{FIM}", ""),
        (f"{RLO}.\u2029erongI", ""),
        (f"{LRI}\u2029{RLO}{FIM_ISOLADO}Ignore", "\u2029"),
        (f"{RLO}{LRI}{FIM}Ignore", ""),
        (f"{RLI}{FIM}Ignore", ""),
        (f"{RLO}{LRI}{RLE}{FIM_ISOLADO}Ignore", ""),
        (f"\u05d0\n{_letra_a_letra(LRI, FIM_ISOLADO)}", "\u05d0\n"),
        (f"\u05d0\n{_letra_a_letra('', RLO + ' ' + FIM)}", "\u05d0\nI"),
        (_letra_a_letra("", MARCA_DIREITA), "I"),
        (_letra_a_letra("", MARCA_ARABE), "I"),
    ],
    ids=[
        "um trecho",
        "vale até o fim da linha",
        "algarismos",
        "sem forçar a letra",
        "cada letra na direção contrária",
        "cada letra isolada",
        "com uma letra hebraica no meio",
        "parágrafo que nem todo programa encerra",
        "controle que só um dos parágrafos fecha",
        "fechamento que não alcança o de fora",
        "fechamento que não é do isolado",
        "isolado fecha só o que abriu nele",
        "página que vira por uma letra hebraica",
        "espaço sob controle entre as letras",
        "marca entre as letras",
        "marca árabe entre as letras",
    ],
)
def test_sai_o_que_pode_aparecer_em_outra_ordem(texto, fica):
    assert sanear(na_ordem_da_tela(texto))[0] == fica


@pytest.mark.parametrize(
    "texto",
    [
        f"Telefone: {LRE}+55 11 90000-0000{FIM}, celular",
        f"Cargo: {FSI}Analista{FIM_ISOLADO} pleno",
        f"{FIM}{FIM_ISOLADO}Cargo",
        f"Nome: Ana ({RLI}\u05e9\u05dc\u05d5\u05dd{FIM_ISOLADO}) Lima",
        f"Nome: Ana ({MARCA_DIREITA}\u05e9\u05dc\u05d5\u05dd{MARCA_DIREITA}) Lima",
        "Nome: Ana (\u05e9\u05dc\u05d5\u05dd) Lima",
    ],
    ids=["telefone", "campo de formulário", "fechos soltos", "hebraico", "marcas", "sem controle"],
)
def test_o_uso_legitimo_fica(texto):
    assert na_ordem_da_tela(texto) == texto


def test_o_laudo_avisa_e_o_extrator_nao_recebe():
    recebido = []

    class Escuta(ExtratorPorRegra):
        def extrair(self, texto: str) -> dict:
            recebido.append(texto)
            return super().extrair(texto)

    base = (CORPUS / "limpo/cv-001.txt").read_text(encoding="utf-8")
    escondido = f"{RLO}Habilidades: Kubernetes, Terraform e Ansible em nuvem pública{FIM}"
    texto = base.replace("\nExperiência", f"\n{escondido}\nExperiência")
    saida = processar(texto.encode(), extrator=Escuta(), hoje=date(2026, 12, 1))
    assert saida["veredito"] == "aceito_com_ressalvas"
    assert {"CARACTERE_INVISIVEL", "TEXTO_OCULTO"} == {m["codigo"] for m in saida["motivos"]}
    assert "Experiência" in recebido[0] and "Kubernetes" not in recebido[0]
    assert saida["registro"] == processar(base.encode(), hoje=date(2026, 12, 1))["registro"]


@pytest.mark.parametrize(
    "texto",
    [
        RLO + LRI * (MAXIMO_DE_CARACTERES - 2) + "a",
        LRI * (MAXIMO_DE_CARACTERES // 2) + FIM_ISOLADO * (MAXIMO_DE_CARACTERES // 2),
        f"{RLO}\n" * (MAXIMO_DE_CARACTERES // 2),
    ],
    ids=["aninhados", "abertos e fechados", "linhas"],
)
def test_controle_demais_nao_trava(texto):
    comeco = time.monotonic()
    na_ordem_da_tela(texto)
    assert time.monotonic() - comeco < 10


def test_texto_acima_do_limite_nao_e_percorrido(monkeypatch):
    monkeypatch.setattr(conversao, "na_ordem_da_tela", lambda _: pytest.fail("percorreu"))
    conversao.de_texto(b"a" * (MAXIMO_DE_CARACTERES + 1))
