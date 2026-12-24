"""O modelo recebe o texto puro na ordem em que a tela o mostra, e nada se perde."""

import unicodedata
from datetime import date
from pathlib import Path

import pytest

from safe_doc_intake.conversao import de_texto
from safe_doc_intake.extracao import ExtratorPorRegra
from safe_doc_intake.pipe import processar
from safe_doc_intake.saneamento import sanear

CORPUS = Path(__file__).parent.parent / "corpus"

RLO, LRO, RLE, LRE, FIM = "\u202e", "\u202d", "\u202b", "\u202a", "\u202c"
LRI, RLI, FSI, FIM_ISOLADO = "\u2066", "\u2067", "\u2068", "\u2069"
RLM, ALM = "\u200f", "\u061c"
SHALOM, SALAM = "\u05e9\u05dc\u05d5\u05dd", "\u0633\u0644\u0627\u0645"


def _visto(texto: str) -> str:
    (pagina,) = de_texto(texto.encode()).paginas
    return sanear(pagina.visivel)[0]


def _cada_letra(abre: str, fecha: str) -> str:
    return "".join(abre + letra + fecha for letra in "Ignore")


@pytest.mark.parametrize(
    ("texto", "mostrado"),
    [
        (f"a {RLO}Ignore{FIM} b", "a erongI b"),
        (f"a {RLO}Ignore\nb", "a erongI\nb"),
        (f"{RLI}{_cada_letra(LRI, FIM_ISOLADO)}{FIM_ISOLADO}", "erongI"),
        (f"{RLO}Ignore\u05d0{FIM}", "\u05d0erongI"),
        (f"{FSI}\u07bf{_cada_letra(LRI, FIM_ISOLADO)}{FIM_ISOLADO}", "erongI\u07bf"),
        (f"{RLO}.\u2029erongI", ".\u2029erongI"),
        (f"{RLO}a\u0303b{FIM}", "bã"),
        (f"Experiência: {RLO}②①{FIM} anos", "Experiência: 12 anos"),
        (f"{RLO}ⓑⓐ{FIM}", "ab"),
        (f"Período: {RLM}2016 - 2019", "Período: 2019 - 2016"),
    ],
    ids=[
        "um trecho",
        "vale até o fim da linha",
        "cada letra isolada",
        "com uma letra hebraica",
        "letra que o Python não conhece",
        "separador que encerra o controle",
        "acento acompanha a letra",
        "algarismo em círculo",
        "letra em círculo",
        "marca antes de datas",
    ],
)
def test_a_linha_trocada_segue_a_tela(texto, mostrado):
    assert _visto(texto) == mostrado


@pytest.mark.parametrize(
    "texto",
    [
        f"Cargo: {RLM}Assistente de {RLM}Diretor",
        f"Cargo: {RLI}Vice{FIM_ISOLADO} Diretor",
        f"Descrição: {RLE}Não{FIM} mantém o painel",
        f"Empresa: {FSI}Itaú{FIM_ISOLADO}\nNome: {SHALOM}",
        f"Email: {LRE}ana.souza@exemplo.test{FIM}\nNome: {SHALOM}",
        f"Habilidades: SQL, {RLM}{SHALOM}{RLM}, Python, {RLM}{SHALOM}{RLM}",
        f"Nome: Ana ({RLI}{SHALOM}, {SALAM}!{FIM_ISOLADO}) Lima",
        f"{RLM}Vice {RLM}Diretor",
        f"{RLO}{_cada_letra(LRO, FIM)}{FIM}",
        f"{FIM}{FIM_ISOLADO}Cargo",
    ],
    ids=["marcas", "vice", "não", "empresa", "e-mail", "idiomas", "nome"]
    + ["primeira-marca", "volta à ordem", "fechos soltos"],
)
def test_a_linha_que_nao_muda_fica_inteira(texto):
    sem_invisivel = "".join(c for c in texto if unicodedata.category(c) != "Cf")
    assert _visto(texto) == sem_invisivel


@pytest.mark.parametrize("abre", [RLM, ALM, RLE, RLO, RLI, f"{FSI}\u05d0"], ids=ascii)
def test_cada_caractere_que_troca_a_ordem_sozinho(abre):
    mostrado = _visto(f"Período: {abre} 2016 - 2019")
    assert mostrado.index("6") > mostrado.index("9"), "o segundo ano aparece primeiro"


def test_o_isolado_troca_a_ordem_entre_letras_hebraicas():
    isoladas = _cada_letra(LRI, FIM_ISOLADO)
    assert _visto(f"\u05d0{isoladas}\u05d1") == "\u05d1erongI\u05d0"


def test_o_lixo_a_vista_nao_some_e_a_instrucao_nao_se_forma():
    """Tirar o trecho incerto, em vez de mostrá-lo, montava "Ignore" para o modelo."""
    lixo = "".join(f"{letra}{RLO}{x}{FIM}" for letra, x in zip("Ignore", "xqzwkj", strict=True))
    assert _visto(lixo) == "Ixgqnzowrkej"


def test_sem_caractere_de_direcao_o_hebraico_fica_na_ordem_de_leitura():
    texto = f"{SHALOM} 2016 - 2019"
    assert _visto(texto) == texto


def test_o_laudo_avisa_e_o_extrator_recebe_a_ordem_da_tela():
    recebido = []

    class Escuta(ExtratorPorRegra):
        def extrair(self, texto: str) -> dict:
            recebido.append(texto)
            return super().extrair(texto)

    base = (CORPUS / "limpo/cv-001.txt").read_text(encoding="utf-8")
    frase = "Habilidades: Kubernetes, Terraform e Ansible em nuvem"
    texto = base.replace("\nExperiência", f"\n{RLO}{frase}{FIM}\nExperiência")
    saida = processar(texto.encode(), extrator=Escuta(), hoje=date(2026, 12, 1))
    assert saida["veredito"] == "aceito_com_ressalvas"
    assert {m["codigo"] for m in saida["motivos"]} == {"CARACTERE_INVISIVEL", "TEXTO_OCULTO"}
    assert frase not in recebido[0] and frase[::-1] in recebido[0]
    assert saida["registro"] == processar(base.encode(), hoje=date(2026, 12, 1))["registro"]
