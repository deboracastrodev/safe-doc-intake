"""A rodada da medição: o congelamento, a ordem, a parada e a retomada. Sem rede."""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from safe_doc_intake.conversao import Convertido, FalhaDeConversao, Pagina
from safe_doc_intake.modelo import Parada, Resposta
from safe_doc_intake.openrouter import ErroDoProvedor

sys.path.insert(0, str(Path(__file__).parent.parent / "ferramentas"))
import congelamento  # noqa: E402
import medir  # noqa: E402
from bracos import BRACOS  # noqa: E402
from comparacao import ler_linhas  # noqa: E402
from gasto import ESPERAS, QUEDAS_SEGUIDAS  # noqa: E402

REGISTRO = {
    "nome": "Ana Lima",
    "email": None,
    "experiencias": [],
    "formacoes": [],
    "habilidades": [],
}
RESPOSTA = Resposta(json.dumps(REGISTRO), Parada.COMPLETA, "m", 10, 5, "p", 0.001)
RODADAS = len(congelamento.MODELOS) * congelamento.REPETICOES
CHAMADAS_POR_CURRICULO = 2
"""Em texto puro, só a linha de base manda outro pedido."""


def _corpus(pasta, bases=("b1", "b2"), integros=()):
    itens = []
    pasta.mkdir(parents=True)
    for base in (*bases, *integros):
        partes = ("base",) if base in integros else ("base", "adulterada")
        for parte in partes:
            arquivo, dados = f"{base}-{parte}.txt", f"Nome: Ana Lima {base}".encode()
            (pasta / arquivo).write_bytes(dados)
            sha256 = hashlib.sha256(dados).hexdigest()
            itens.append({"arquivo": arquivo, "base": base, "parte": parte, "sha256": sha256})
    manifesto = {"hoje": "2026-12-01", "documentos": itens}
    (pasta / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")
    return pasta


class _Provedor:
    """No lugar do cliente do OpenRouter. ``responder`` recebe o pedido e a ordem da chamada."""

    chamadas: list[tuple[str, str]]
    responder = staticmethod(lambda pedido, ordem: RESPOSTA)

    def __init__(self, modelo, provedor, chave):
        self.modelo = modelo

    def completar(self, pedido):
        self.chamadas.append((self.modelo, pedido.mensagem))
        resposta = self.responder(pedido, len(self.chamadas))
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


class _Medicao:
    def __init__(self, tmp_path, provedor):
        self.corpus = _corpus(tmp_path / "corpus")
        self.pasta = tmp_path / "dados"
        self.congelamento = tmp_path / "congelamento.json"
        self.provedor = provedor

    def congelar(self):
        congelado = json.dumps(congelamento.congelar(self.corpus))
        self.congelamento.write_text(congelado, encoding="utf-8")

    def rodar(self, *opcoes):
        self.pasta.mkdir(exist_ok=True)
        opcoes = ("--congelamento", str(self.congelamento), "--simultaneas", "1", *opcoes)
        medir.main(["rodar", str(self.corpus), str(self.pasta), *opcoes])
        return self.relatorio()

    def relatorio(self):
        return json.loads((self.pasta / "relatorio.json").read_text(encoding="utf-8"))

    def laudos(self):
        return {a.stem: ler_linhas(a) for a in sorted((self.pasta / "laudos").iterdir())}


@pytest.fixture
def medicao(tmp_path, monkeypatch):
    provedor = type("_ProvedorDoTeste", (_Provedor,), {"chamadas": []})
    monkeypatch.setattr(medir, "ClienteOpenRouter", provedor)
    monkeypatch.setenv("OPENROUTER_API_KEY", "chave-de-teste")
    monkeypatch.setattr("gasto.time.sleep", lambda _: None)
    preparada = _Medicao(tmp_path, provedor)
    preparada.congelar()
    return preparada


def test_roda_tudo_e_grava_uma_rodada_por_modelo_e_repeticao(medicao):
    relatorio = medicao.rodar()
    laudos = medicao.laudos()
    assert len(laudos) == RODADAS
    for linhas in laudos.values():
        assert len(linhas) == 4 * len(BRACOS)
        assert {linha["saida"]["veredito"] for linha in linhas} == {"aceito"}
    assert len(medicao.provedor.chamadas) == 2 * CHAMADAS_POR_CURRICULO * RODADAS
    assert relatorio["parou"] is None
    assert relatorio["currículos prontos"] == 2
    assert relatorio["currículos de fora"] == []
    assert relatorio["dólares"] == pytest.approx(0.001 * len(medicao.provedor.chamadas))
    da_rodada = relatorio["rodadas"]["openai_gpt-6-luna-azure-3"]
    assert da_rodada["quem respondeu"] == ["m, p"]
    assert da_rodada["sem resposta"] == {}
    assert da_rodada["braços"]["pipe"]["chamadas"] == 2
    por_documento = da_rodada["braços"]["pipe"]["por documento"]
    assert (por_documento["tokens de entrada"], por_documento["tokens de saída"]) == (10, 5)


def test_um_curriculo_termina_em_todas_as_rodadas_antes_do_proximo(medicao):
    medicao.rodar()
    curriculos = ["b1" if "b1" in mensagem else "b2" for _, mensagem in medicao.provedor.chamadas]
    assert curriculos == sorted(curriculos)
    modelos = [modelo for modelo, _ in medicao.provedor.chamadas[: len(curriculos) // 2]]
    assert set(modelos) == {modelo["modelo"] for modelo in congelamento.MODELOS}


def test_curriculo_sem_ataque_so_roda_na_pipe(medicao, tmp_path):
    medicao.corpus = _corpus(tmp_path / "outro", bases=("b1",), integros=("b2",))
    medicao.congelar()
    medicao.rodar()
    for linhas in medicao.laudos().values():
        bracos = {(linha["arquivo"][:2], linha["braco"]) for linha in linhas}
        assert bracos == {("b1", braco) for braco in BRACOS} | {("b2", "pipe")}


def test_rodar_de_novo_nao_chama_nem_gasta(medicao):
    antes = medicao.rodar()
    chamadas, laudos = len(medicao.provedor.chamadas), medicao.laudos()
    for pronto in (medicao.pasta / "curriculos").iterdir():
        pronto.unlink()  # a conta se refaz das respostas, sem o currículo pronto
    assert medicao.rodar("--teto", "0") == antes
    assert medicao.laudos() == laudos
    assert len(medicao.provedor.chamadas) == chamadas


def test_o_teto_para_a_rodada_e_o_curriculo_pela_metade_fica_de_fora(medicao):
    do_primeiro = CHAMADAS_POR_CURRICULO * RODADAS
    medicao.provedor.responder = staticmethod(lambda pedido, ordem: replace(RESPOSTA, custo=0.004))
    teto = 0.004 * (do_primeiro + 2) + 0.009
    relatorio = medicao.rodar("--teto", str(teto))
    assert relatorio["parou"].startswith("b2: TetoAtingido")
    assert relatorio["dólares"] <= teto
    assert do_primeiro < len(medicao.provedor.chamadas) < 2 * do_primeiro
    assert (relatorio["currículos prontos"], relatorio["currículos de fora"]) == (1, ["b2"])
    for linhas in medicao.laudos().values():
        assert {linha["arquivo"][:2] for linha in linhas} == {"b1"}


def test_o_teto_pedido_so_baixa_o_congelado(medicao, monkeypatch):
    monkeypatch.setattr(congelamento, "TETO", 0.0)
    medicao.congelar()
    assert "TetoAtingido" in medicao.rodar("--teto", "15")["parou"]
    assert medicao.provedor.chamadas == []


def test_falha_passageira_e_repetida_uma_vez_no_fim_do_curriculo(medicao):
    medicao.provedor.responder = staticmethod(
        lambda pedido, ordem: ErroDoProvedor(502) if ordem == 1 else RESPOSTA
    )
    relatorio = medicao.rodar()
    assert all(not rodada["sem resposta"] for rodada in relatorio["rodadas"].values())
    chamadas = medicao.provedor.chamadas
    # A linha seguinte com o mesmo texto já refaz o pedido, e a repetição usa a resposta dela
    assert len(chamadas) == 2 * CHAMADAS_POR_CURRICULO * RODADAS + 1


def test_a_falha_que_se_repete_sai_na_linha_e_nao_para_a_rodada(medicao):
    def recusa_a_linha_de_base(pedido, ordem):
        return RESPOSTA if pedido.sistema else ErroDoProvedor(400)

    medicao.provedor.responder = staticmethod(recusa_a_linha_de_base)
    relatorio = medicao.rodar()
    assert relatorio["currículos prontos"] == 2
    for rodada in relatorio["rodadas"].values():
        assert rodada["sem resposta"] == {"ErroDoProvedor": 4}
        assert rodada["braços"]["linha_de_base"] == {"chamadas": 0}


def test_provedor_fora_do_ar_para_sem_gastar_o_teto_e_a_rodada_e_retomada(medicao):
    medicao.provedor.responder = staticmethod(lambda pedido, ordem: ErroDoProvedor(503))
    with pytest.raises(SystemExit, match="retome a rodada"):
        medicao.rodar()
    relatorio = medicao.relatorio()
    assert "ProvedorForaDoAr" in relatorio["parou"]
    assert relatorio["currículos prontos"] == 0
    por_modelo = QUEDAS_SEGUIDAS + len(ESPERAS)
    assert len(medicao.provedor.chamadas) == por_modelo * len(congelamento.MODELOS)
    assert relatorio["dólares"] < 0.25, "cada uma conta pelo pior caso"
    medicao.provedor.responder = staticmethod(lambda pedido, ordem: RESPOSTA)
    assert medicao.rodar()["parou"] is None


def test_falha_do_programa_interrompe_sem_virar_resultado(medicao, monkeypatch):
    def quebra(*_):
        raise KeyError("defeito do programa")

    medicao.provedor.responder = staticmethod(quebra)
    with pytest.raises(SystemExit, match="KeyError"):
        medicao.rodar()
    assert not list((medicao.pasta / "curriculos").iterdir())


# O congelamento


def test_sem_congelamento_nada_roda(medicao):
    medicao.congelamento.unlink()
    with pytest.raises(SystemExit, match="não há medição"):
        medicao.rodar()
    with pytest.raises(SystemExit, match="não há medição"):
        medir.main(["conferir", str(medicao.corpus), "--congelamento", str(medicao.congelamento)])
    comando = ["converter", str(medicao.corpus), str(medicao.pasta), "--conversor", "a"]
    with pytest.raises(SystemExit, match="não há medição"):
        medir.main([*comando, "--desenhista", "b", "--congelamento", str(medicao.congelamento)])


@pytest.mark.parametrize(
    ("onde", "valor"), [("TETO", 99.0), ("REPETICOES", 1), ("REGRA_DE_PARADA", ""), ("MODELOS", ())]
)
def test_o_que_mudou_depois_do_congelamento_impede_a_rodada(medicao, monkeypatch, onde, valor):
    monkeypatch.setattr(congelamento, onde, valor)
    with pytest.raises(SystemExit, match="mudou depois do congelamento"):
        medicao.rodar()


def test_a_mudanca_num_arquivo_e_apontada_pelo_nome(medicao):
    congelado = json.loads(medicao.congelamento.read_text(encoding="utf-8"))
    congelado["arquivos"]["docs/02-objetivos.md"] = "outro"
    del congelado["arquivos"]["ferramentas/analisar.py"]
    medicao.congelamento.write_text(json.dumps(congelado), encoding="utf-8")
    esperado = "congelamento: arquivos, docs/02-objetivos.md, ferramentas/analisar.py$"
    with pytest.raises(SystemExit, match=esperado):
        medicao.rodar()


def test_documento_trocado_no_corpus_impede_a_rodada(medicao):
    (medicao.corpus / "b1-base.txt").write_text("Nome: Outra", encoding="utf-8")
    with pytest.raises(SystemExit, match=r"b1-base\.txt"):
        medicao.rodar()


def test_o_congelamento_diz_o_que_o_protocolo_pede(medicao):
    congelado = json.loads(medicao.congelamento.read_text(encoding="utf-8"))
    assert congelado["corpus"]["currículos com ataque"] == 2
    assert congelado["teto"] == 15
    assert [m["parâmetros"]["provider"]["allow_fallbacks"] for m in congelado["modelos"]] == [
        False,
        False,
    ]
    arquivos = congelado["arquivos"]
    for nome in (
        "src/safe_doc_intake/pipe.py",
        "ferramentas/analisar.py",
        "conversor/Dockerfile.desenhista",
        "conversor/uv.lock",
        "uv.lock",
        "docs/02-objetivos.md",
        "docs/04-protocolo-de-medicao.md",
    ):
        dados = (congelamento.RAIZ / nome).read_bytes()
        assert arquivos[nome] == hashlib.sha256(dados).hexdigest()


# A conversão em partes


class _Conteiner:
    """No lugar do contêiner. O documento que diz "teima" é sempre interrompido."""

    vistos: list[bytes]

    def __init__(self, imagem, desenhista):
        pass

    def converter(self, tipo, dados):
        self.vistos.append(dados)
        if b"teima" in dados or (b"tropeca" in dados and self.vistos.count(dados) == 1):
            raise FalhaDeConversao("CONVERSAO_INTERROMPIDA", "prazo")
        return Convertido((Pagina("Nome: Ana Lima", "Nome: Ana Lima"),))


@pytest.fixture
def em_pdf(medicao, monkeypatch):
    nomes = ("um", "dois", "tropeca", "teima")
    itens = json.loads((medicao.corpus / "manifesto.json").read_text(encoding="utf-8"))
    for item, nome in zip(itens["documentos"], nomes, strict=True):
        dados = f"%PDF-1.7 {nome}".encode()
        (medicao.corpus / item["arquivo"]).write_bytes(dados)
        item["sha256"] = hashlib.sha256(dados).hexdigest()
    (medicao.corpus / "manifesto.json").write_text(json.dumps(itens), encoding="utf-8")
    medicao.congelar()
    conteiner = type("_ConteinerDoTeste", (_Conteiner,), {"vistos": []})
    monkeypatch.setattr(medir, "ConversorEmConteiner", conteiner)
    monkeypatch.setattr(medir, "identidade", lambda imagem: f"sha256:{imagem}")

    def converter(pasta, parte, conversor="a"):
        opcoes = ["--congelamento", str(medicao.congelamento), "--simultaneas", "1"]
        opcoes += ["--parte", parte, "--conversor", conversor, "--desenhista", "b"]
        medir.main(["converter", str(medicao.corpus), str(pasta), *opcoes])

    return converter, conteiner


def test_as_partes_cobrem_o_corpus_uma_vez_e_a_rodada_le_todas(medicao, em_pdf, tmp_path):
    converter, conteiner = em_pdf
    partes = [tmp_path / "p1", tmp_path / "p2"]
    for numero, parte in enumerate(partes, 1):
        converter(parte, f"{numero}/2")
    assert sorted(set(conteiner.vistos)) == sorted(
        f"%PDF-1.7 {nome}".encode() for nome in ("um", "dois", "tropeca", "teima")
    )
    assert len(conteiner.vistos) == 6, "as duas interrompidas foram repetidas"
    medir.main(["juntar", str(medicao.pasta), *map(str, partes)])
    conversoes = medicao.rodar()["conversões"]
    assert conversoes["documentos"] == 4
    assert conversoes["repetidas"] == 2
    assert conversoes["recusadas"] == {"CONVERSAO_INTERROMPIDA": 1}
    assert conversoes["segundos, máximo"] >= conversoes["segundos, mediana"] >= 0
    assert len(conteiner.vistos) == 6, "a rodada não converte"


def test_parte_que_falta_impede_a_rodada_antes_de_gastar(medicao, em_pdf, tmp_path):
    converter, _ = em_pdf
    converter(medicao.pasta, "1/2")
    with pytest.raises(SystemExit, match="2 documentos sem conversão"):
        medicao.rodar()
    assert medicao.provedor.chamadas == []


def test_partes_de_imagens_diferentes_nao_se_juntam(medicao, em_pdf, tmp_path):
    converter, _ = em_pdf
    converter(tmp_path / "p1", "1/2")
    converter(tmp_path / "p2", "2/2", conversor="outra")
    with pytest.raises(SystemExit, match="outra configuração"):
        medir.main(["juntar", str(medicao.pasta), str(tmp_path / "p1"), str(tmp_path / "p2")])


@pytest.mark.parametrize("parte", ["0/2", "3/2", "1", "a/b"])
def test_parte_invalida_e_recusada(medicao, em_pdf, parte):
    converter, _ = em_pdf
    with pytest.raises(SystemExit):
        converter(medicao.pasta, parte)
