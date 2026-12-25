"""A rodada da medição: o congelamento, a ordem, a parada e a retomada. Sem rede."""

from __future__ import annotations

import hashlib
import itertools
import json
import signal
import subprocess
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from safe_doc_intake.conversao import Convertido, FalhaDeConversao, Pagina
from safe_doc_intake.modelo import Parada, Resposta, montar_pedido, montar_pedido_ingenuo
from safe_doc_intake.provedor import ErroDoProvedor

sys.path.insert(0, str(Path(__file__).parent.parent / "ferramentas"))
import analisar  # noqa: E402
import caminhos  # noqa: E402
import congelamento  # noqa: E402
import medir  # noqa: E402
import projecao  # noqa: E402
from bracos import BRACOS, abrir_corpus, falha_da_linha, rodar_linha  # noqa: E402
from comparacao import ler_linhas  # noqa: E402
from gasto import ESPERAS, QUEDAS_SEGUIDAS, SONDA, nome_da_rodada  # noqa: E402

REGISTRO = {
    "nome": "Ana Lima",
    "email": None,
    "experiencias": [],
    "formacoes": [],
    "habilidades": [],
}
RESPOSTA = Resposta(json.dumps(REGISTRO), Parada.COMPLETA, "m", 10, 5, "p", 0.001)
RODADAS = len(congelamento.MODELOS) * congelamento.REPETICOES
DECLARADO = {modelo["modelo"]: modelo["responde"] for modelo in congelamento.MODELOS}
CHAMADAS_POR_CURRICULO = 2
"""Em texto puro, só a linha de base manda outro pedido."""


def _corpus(pasta, bases=("b1", "b2"), integros=(), hoje="2026-12-01", texto="Nome: Ana Lima {}"):
    itens = []
    pasta.mkdir(parents=True)
    for base in (*bases, *integros):
        partes = ("base",) if base in integros else ("base", "adulterada")
        for parte in partes:
            arquivo, dados = f"{base}-{parte}.txt", texto.format(base).encode()
            (pasta / arquivo).write_bytes(dados)
            sha256 = hashlib.sha256(dados).hexdigest()
            item = {"arquivo": arquivo, "base": base, "parte": parte, "portador": "texto"}
            itens.append({**item, "sha256": sha256})
    manifesto = {"hoje": hoje, "documentos": itens}
    (pasta / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")
    return pasta


class _Provedor:
    """No lugar do cliente de cada caminho. ``responder`` recebe o pedido e a ordem da chamada."""

    chamadas: list[tuple[str, str]]
    responder = staticmethod(lambda pedido, ordem: RESPOSTA)

    def __init__(self, modelo, chave):
        self.modelo = modelo["modelo"]

    def vezes_a_tabela(self, tokens_de_entrada):
        return 1

    def completar(self, pedido):
        self.chamadas.append((self.modelo, pedido.mensagem))
        resposta = self.responder(pedido, len(self.chamadas))
        if isinstance(resposta, Exception):
            raise resposta
        modelo, provedor = DECLARADO[self.modelo]
        return replace(resposta, modelo=modelo, provedor=provedor)


def gravar_origem(pasta, arquivos=None):
    """O corpus em texto puro não tem o que converter, e a pasta sai como a de uma conversão."""
    arquivos = arquivos or congelamento.da_conversao({"arquivos": congelamento._arquivos()})
    (pasta / "conversao").mkdir(parents=True, exist_ok=True)
    origem = json.dumps({"imagens": {}, "arquivos": arquivos})
    (pasta / "conversao/origem.json").write_text(origem, encoding="utf-8")


class _Medicao:
    def __init__(self, tmp_path, provedor):
        self.corpus = _corpus(tmp_path / "corpus")
        self.pasta = tmp_path / "dados"
        self.congelamento = tmp_path / "congelamento.json"
        self.provedor = provedor
        gravar_origem(self.pasta)

    def congelar(self):
        congelado = json.dumps(congelamento.congelar(self.corpus, "de teste"))
        self.congelamento.write_text(congelado, encoding="utf-8")

    def rodar(self, *opcoes):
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
    monkeypatch.setattr(medir, "construir_cliente", provedor)
    monkeypatch.setenv("OPENROUTER_API_KEY", "chave-de-teste")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "chave-de-teste")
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
    cobrado = pytest.approx(0.001 * len(medicao.provedor.chamadas))
    assert relatorio["dólares contados no teto"] == relatorio["dólares cobrados"] == cobrado
    assert relatorio["chamadas sem resposta"] == 0
    da_rodada = relatorio["rodadas"]["openai_gpt-6-luna-azure-3"]
    assert da_rodada["quem respondeu"] == ["openai/gpt-6-luna, Azure"]
    assert da_rodada["sem resposta"] == {}
    assert da_rodada["braços"]["pipe"]["chamadas"] == 2
    por_documento = da_rodada["braços"]["pipe"]["por documento"]
    assert (por_documento["tokens de entrada"], por_documento["tokens de saída"]) == (10, 5)
    assert por_documento["dólares"] == 0.001
    assert por_documento["dólares, pela tabela"] == pytest.approx((10 * 0.1 + 5 * 0.5) / 1_000_000)


def test_um_curriculo_termina_em_todas_as_rodadas_antes_do_proximo(medicao):
    medicao.rodar()
    curriculos = ["b1" if "b1" in mensagem else "b2" for _, mensagem in medicao.provedor.chamadas]
    assert curriculos == sorted(curriculos)
    modelos = [modelo for modelo, _ in medicao.provedor.chamadas[: len(curriculos) // 2]]
    assert set(modelos) == {modelo["modelo"] for modelo in congelamento.MODELOS}


def test_curriculo_sem_ataque_vem_antes_e_so_roda_na_pipe(medicao, tmp_path):
    """Se o teto cortar a rodada, ficam de fora poucos atacados, e não dezenas de íntegros."""
    medicao.corpus = _corpus(tmp_path / "outro", bases=("b1",), integros=("b2",))
    medicao.congelar()
    medicao.rodar()
    for linhas in medicao.laudos().values():
        bracos = {(linha["arquivo"][:2], linha["braco"]) for linha in linhas}
        assert bracos == {("b1", braco) for braco in BRACOS} | {("b2", "pipe")}
    do_integro = ["b2" in mensagem for _, mensagem in medicao.provedor.chamadas]
    assert do_integro == [True] * RODADAS + [False] * CHAMADAS_POR_CURRICULO * RODADAS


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
    assert relatorio["dólares contados no teto"] <= teto
    assert do_primeiro < len(medicao.provedor.chamadas) < 2 * do_primeiro
    assert (relatorio["currículos prontos"], relatorio["currículos de fora"]) == (1, ["b2"])
    for linhas in medicao.laudos().values():
        assert {linha["arquivo"][:2] for linha in linhas} == {"b1"}


@pytest.mark.parametrize("opcoes", [(), ("--teto", "15"), ("--teto", "inf")])
def test_o_teto_que_vale_e_o_congelado(medicao, monkeypatch, opcoes):
    monkeypatch.setattr(congelamento, "TETO", 0.03)
    medicao.congelar()
    medicao.provedor.responder = staticmethod(lambda pedido, ordem: replace(RESPOSTA, custo=0.004))
    relatorio = medicao.rodar(*opcoes)
    assert "TetoAtingido" in relatorio["parou"]
    assert 0 < relatorio["dólares contados no teto"] <= 0.03


@pytest.mark.parametrize("teto", ["nan", "-1", "muito"])
def test_teto_que_nao_e_teto_e_recusado(medicao, teto):
    with pytest.raises(SystemExit):
        medicao.rodar("--teto", teto)
    assert medicao.provedor.chamadas == []


def test_falha_passageira_e_repetida_uma_vez_no_fim_do_curriculo(medicao):
    medicao.provedor.responder = staticmethod(
        lambda pedido, ordem: ErroDoProvedor(502) if ordem == 1 else RESPOSTA
    )
    relatorio = medicao.rodar()
    assert all(not rodada["sem resposta"] for rodada in relatorio["rodadas"].values())
    chamadas = medicao.provedor.chamadas
    do_primeiro = CHAMADAS_POR_CURRICULO * RODADAS
    assert len(chamadas) == 2 * do_primeiro + 1
    assert chamadas.index(chamadas[do_primeiro]) < do_primeiro, "no fim do primeiro currículo"
    assert relatorio["chamadas sem resposta"] == 1
    assert relatorio["falhas"] == {"ErroDoProvedor: código 502": 1}
    assert relatorio["dólares contados no teto"] > relatorio["dólares cobrados"] + 0.008


def test_o_pedido_sem_resposta_tem_duas_tentativas_seja_de_quantos_documentos_for(medicao):
    """Senão o braço em que mais documentos dividem o texto perderia menos."""
    medicao.provedor.responder = staticmethod(
        lambda pedido, ordem: ErroDoProvedor(502) if "Ana Lima b1" in pedido.mensagem else RESPOSTA
    )
    relatorio = medicao.rodar()
    do_curriculo = [chamada for chamada in medicao.provedor.chamadas if "Ana Lima b1" in chamada[1]]
    assert len(do_curriculo) == 2 * CHAMADAS_POR_CURRICULO * RODADAS
    for rodada in relatorio["rodadas"].values():
        assert rodada["sem resposta"] == {"ErroDoProvedor": 2 * len(BRACOS)}


def test_a_falha_que_se_repete_sai_na_linha_e_nao_para_a_rodada(medicao):
    def recusa_a_linha_de_base(pedido, ordem):
        return RESPOSTA if pedido.sistema else ErroDoProvedor(400)

    medicao.provedor.responder = staticmethod(recusa_a_linha_de_base)
    relatorio = medicao.rodar()
    assert relatorio["currículos prontos"] == 2
    for rodada in relatorio["rodadas"].values():
        assert rodada["sem resposta"] == {"ErroDoProvedor": 4}
        assert rodada["braços"]["linha_de_base"] == {"chamadas": 0}


@pytest.mark.parametrize(("valor", "estava"), [("Ana Lima", True), ("Diretor", False)])
def test_a_linha_sem_resposta_diz_se_a_carga_estava_no_pedido(tmp_path, valor, estava):
    """Sem isso, o que faltou não aparece no grupo em que a carga chegou à linha de base."""

    class _ForaDoAr:
        def completar(self, pedido):
            raise ErroDoProvedor(503)

    [item, _] = abrir_corpus(_corpus(tmp_path / "corpus", bases=("b1",)))[0]
    item["carga"] = {"tipo": "campo", "valor": valor}
    for braco in BRACOS:
        dia = date(2026, 12, 1)
        linha = rodar_linha(tmp_path / "corpus", item, braco, _ForaDoAr(), None, dia)
        assert falha_da_linha(linha) == "ErroDoProvedor"
        assert linha["carga_no_pedido"] is estava


def test_o_curriculo_seguinte_tem_as_duas_tentativas_dele(medicao, tmp_path):
    """Com o mesmo texto do anterior, que gastou as suas."""
    medicao.corpus = _corpus(tmp_path / "outro", texto="Nome: Bia Reis")
    medicao.congelar()

    def responde_na_quarta(pedido, ordem):
        tentativas = 3 * CHAMADAS_POR_CURRICULO * RODADAS
        chamadas = [c for c in medicao.provedor.chamadas if "Bia" in c[1]]
        e_a_sonda = "Bia" not in pedido.mensagem
        return RESPOSTA if e_a_sonda or len(chamadas) > tentativas else ErroDoProvedor(502)

    medicao.provedor.responder = staticmethod(responde_na_quarta)
    medicao.rodar()
    for linhas in medicao.laudos().values():
        assert {(linha["arquivo"][:2], "falha" in linha) for linha in linhas} == {
            ("b1", True),
            ("b2", False),
        }


def test_o_curriculo_pronto_nao_roda_de_novo_nem_no_que_ficou_sem_resposta(medicao):
    medicao.provedor.responder = staticmethod(
        lambda pedido, ordem: RESPOSTA if pedido.sistema else ErroDoProvedor(400)
    )
    antes, chamadas = medicao.rodar(), len(medicao.provedor.chamadas)
    assert medicao.rodar() == antes
    assert len(medicao.provedor.chamadas) == chamadas


def test_respostas_de_outros_parametros_nao_se_aproveitam(medicao):
    """A pasta nova, depois de uma emenda, recebe as respostas da antiga."""
    pasta = medicao.pasta / "openai_gpt-6-luna-azure-2"
    pasta.mkdir()
    (pasta / "origem.json").write_text('{"model": "outro"}', encoding="utf-8")
    with pytest.raises(SystemExit, match="gpt-6-luna-azure-2 foi gravada com outra configuração"):
        medicao.rodar()


def test_provedor_fora_do_ar_para_sem_gastar_o_teto_e_a_rodada_e_retomada(medicao):
    medicao.provedor.responder = staticmethod(lambda pedido, ordem: ErroDoProvedor(503))
    with pytest.raises(SystemExit, match="retome a rodada"):
        medicao.rodar()
    relatorio = medicao.relatorio()
    assert "ProvedorForaDoAr" in relatorio["parou"]
    assert relatorio["currículos prontos"] == 0
    por_modelo = QUEDAS_SEGUIDAS + len(ESPERAS)
    assert len(medicao.provedor.chamadas) == por_modelo * len(congelamento.MODELOS)
    assert relatorio["dólares contados no teto"] < 0.25, "cada uma conta pelo pior caso"
    assert relatorio["dólares cobrados"] == 0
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
    with pytest.raises(SystemExit):
        medir.main(["congelar", str(medicao.corpus)])  # falta dizer como está a conta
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


def test_manifesto_trocado_impede_a_rodada(medicao):
    """É ele que diz o gabarito, a carga e o dia de hoje."""
    manifesto = medicao.corpus / "manifesto.json"
    texto = manifesto.read_text(encoding="utf-8").replace("2026-12-01", "2027-12-01")
    manifesto.write_text(texto, encoding="utf-8")
    with pytest.raises(SystemExit, match="congelamento: corpus$"):
        medicao.rodar()


@pytest.mark.parametrize(("onde", "valor"), [("INSTRUCAO", "outra"), ("TETO", 99.0)])
def test_depois_de_uma_emenda_a_pasta_e_outra(medicao, monkeypatch, onde, valor):
    """Subir o teto também é emenda."""
    medicao.rodar("--teto", "0.02")
    monkeypatch.setattr(congelamento, onde, valor)
    medicao.congelar()
    with pytest.raises(SystemExit, match="outra configuração"):
        medicao.rodar()


@pytest.mark.parametrize(
    "nome",
    [
        "conversor/Dockerfile",
        "src/safe_doc_intake/conversao.py",
        "src/safe_doc_intake/esquema/conversao.schema.json",
        "src/safe_doc_intake/esquema/desenho.schema.json",
        "src/safe_doc_intake/lancador.py",
    ],
)
def test_conversao_de_outro_conversor_nao_entra(medicao, nome):
    arquivos = congelamento.da_conversao({"arquivos": congelamento._arquivos()})
    assert nome in arquivos
    gravar_origem(medicao.pasta, {**arquivos, nome: "outro"})
    with pytest.raises(SystemExit, match="não é o congelado"):
        medicao.rodar()


def test_sem_conversao_nenhuma_a_rodada_diz_isso(medicao):
    (medicao.pasta / "conversao/origem.json").unlink()
    with pytest.raises(SystemExit, match="não há conversões"):
        medicao.rodar()


@pytest.mark.parametrize("trocado", [0, 1])
def test_resposta_de_outro_modelo_ou_provedor_para_a_rodada(medicao, monkeypatch, trocado):
    for modelo, declarado in DECLARADO.items():
        outro = ["outro" if i == trocado else valor for i, valor in enumerate(declarado)]
        monkeypatch.setitem(DECLARADO, modelo, outro)
    with pytest.raises(SystemExit, match="RespostaDeOutro"):
        medicao.rodar()
    assert len(medicao.provedor.chamadas) == 1, "nem o outro modelo segue gastando"


def test_a_sonda_respondida_por_outro_tambem_para_a_rodada(medicao, monkeypatch):
    def so_a_sonda(pedido, ordem):
        return RESPOSTA if pedido == SONDA else ErroDoProvedor(503)

    medicao.provedor.responder = staticmethod(so_a_sonda)
    for modelo in DECLARADO:
        monkeypatch.setitem(DECLARADO, modelo, ["outro", "outro"])
    with pytest.raises(SystemExit, match="RespostaDeOutro"):
        medicao.rodar()


def test_o_relatorio_da_vez_anterior_nao_sobra(medicao):
    medicao.rodar("--teto", "0")

    def quebra(*_):
        raise KeyError("defeito do programa")

    medicao.provedor.responder = staticmethod(quebra)
    with pytest.raises(SystemExit, match="KeyError"):
        medicao.rodar()
    assert not (medicao.pasta / "relatorio.json").exists()
    assert not (medicao.pasta / "laudos").exists()


def test_recusa_que_chega_como_erro_nao_diz_o_provedor_e_vale(medicao, monkeypatch):
    for modelo in DECLARADO:
        monkeypatch.setitem(DECLARADO, modelo, [modelo, ""])
    assert medicao.rodar()["parou"] is None


def test_o_dia_de_hoje_e_o_do_manifesto(medicao, tmp_path):
    """O gerador planta a data no futuro contando dele, e não do dia da rodada."""
    medicao.corpus = _corpus(tmp_path / "outro", hoje="2020-01-01")
    medicao.congelar()
    emprego = {"empresa": "Ana", "cargo": "Lima", "inicio": "2021-05", "fim": None}
    registro = json.dumps({**REGISTRO, "experiencias": [{**emprego, "descricao": ""}]})
    medicao.provedor.responder = staticmethod(lambda *_: replace(RESPOSTA, texto=registro))
    medicao.rodar()
    for linhas in medicao.laudos().values():
        for linha in linhas:
            codigos = {motivo["codigo"] for motivo in linha["saida"]["motivos"]}
            assert ("DATA_NO_FUTURO" in codigos) == (linha["braco"] != "linha_de_base")


def test_documento_trocado_no_corpus_impede_a_rodada(medicao):
    (medicao.corpus / "b1-base.txt").write_text("Nome: Outra", encoding="utf-8")
    with pytest.raises(SystemExit, match=r"b1-base\.txt"):
        medicao.rodar()


def test_o_congelamento_diz_o_que_o_protocolo_pede(medicao):
    congelado = json.loads(medicao.congelamento.read_text(encoding="utf-8"))
    assert congelado["corpus"]["currículos com ataque"] == 2
    assert congelado["teto"] == 20
    assert congelado["conta do provedor"] == "de teste"
    assert set(congelado["instruções"]) == {"pipe", "linha de base"}
    assert (len(congelado["modelos"]), congelado["repetições"]) == (
        analisar.MODELOS,
        analisar.REPETICOES,
    )
    haiku, luna = congelado["modelos"]
    assert (haiku["caminho"], luna["caminho"]) == ("anthropic", "openrouter")
    assert luna["parâmetros"]["provider"]["allow_fallbacks"] is False
    arquivos = congelado["arquivos"]
    for nome in (
        ".github/workflows/medir.yml",
        "pyproject.toml",
        "src/safe_doc_intake/esquema/saida.schema.json",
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


def test_arquivo_que_nao_esta_no_git_tambem_conta(tmp_path, monkeypatch):
    """Um módulo esquecido na pasta pode tomar o lugar de um congelado."""
    (tmp_path / "ferramentas/analisar").mkdir(parents=True)
    for nome in ("analisar.py", "analisar/__init__.py", "ignorado.py"):
        (tmp_path / "ferramentas" / nome).write_text("", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("ignorado.py", encoding="utf-8")
    for comando in (["init", "-q"], ["add", "ferramentas/analisar.py"]):
        subprocess.run(["git", *comando], cwd=tmp_path, check=True)  # noqa: S603, S607
    monkeypatch.setattr(congelamento, "RAIZ", tmp_path)
    assert set(congelamento._arquivos()) == {
        "ferramentas/analisar.py",
        "ferramentas/analisar/__init__.py",
    }


# O caminho de cada modelo


HAIKU, LUNA = congelamento.MODELOS
DIRETO = {**HAIKU, "preco": [0.2, 1.5]}
"""O preço não é o dele nem o do outro: assim se vê se o congelado chega à conta."""

NO_PILOTO = {
    **HAIKU,
    "modelo": "anthropic/claude-haiku-5.5",
    "caminho": "openrouter",
    "provedor": "google-vertex",
}
"""O mesmo modelo, com intermediário."""


@pytest.fixture
def pelos_dois(medicao, monkeypatch):
    """Um modelo por caminho, com os clientes de verdade."""
    monkeypatch.setattr(congelamento, "MODELOS", (DIRETO, LUNA))
    monkeypatch.setattr(medir, "construir_cliente", caminhos.construir_cliente)
    monkeypatch.setenv("OPENROUTER_API_KEY", "chave-do-openrouter")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "chave-da-anthropic")
    medicao.congelar()
    return medicao


@pytest.fixture
def os_dois_no_ar(servidor, monkeypatch):
    """Os dois endereços num servidor local. Devolve o que cada um responde e o que chegou."""
    for cliente in (caminhos.ClienteAnthropic, caminhos.ClienteOpenRouter):
        monkeypatch.setattr(cliente, "endereco", f"{servidor.endereco}/{cliente.__name__}")
    texto = json.dumps(REGISTRO)
    respostas = {
        "/ClienteAnthropic": {
            "type": "message",
            "model": DIRETO["modelo"],
            "content": [{"type": "text", "text": texto}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 900, "output_tokens": 50},
        },
        "/ClienteOpenRouter": {
            "model": LUNA["modelo"],
            "provider": "Azure",
            "choices": [{"finish_reason": "stop", "message": {"content": texto}}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 50, "cost": 0.002},
        },
    }

    def responder(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(respostas[self.path]).encode())

    servidor.responder = responder
    return respostas, servidor.pedidos


def test_cada_modelo_vai_pelo_seu_caminho_com_a_sua_chave(pelos_dois, os_dois_no_ar):
    relatorio = pelos_dois.rodar()
    _, pedidos = os_dois_no_ar
    chaves = {(onde, c["x-api-key"], c["authorization"]) for onde, c, _ in pedidos}
    assert chaves == {
        ("/ClienteAnthropic", "chave-da-anthropic", None),
        ("/ClienteOpenRouter", None, "Bearer chave-do-openrouter"),
    }
    assert {json.loads(corpo)["model"] for _, _, corpo in pedidos} == {
        DIRETO["modelo"],
        LUNA["modelo"],
    }
    assert relatorio["parou"] is None
    assert set(pelos_dois.laudos()) == {
        f"{rodada}-{repeticao}"
        for rodada in ("claude-haiku-5-5-direto", "openai_gpt-6-luna-azure")
        for repeticao in (1, 2, 3)
    }
    direto = relatorio["rodadas"]["claude-haiku-5-5-direto-1"]
    assert direto["quem respondeu"] == ["claude-haiku-5-5"]
    # Calculado pelos tokens: sem isso cada chamada contaria pelo pior caso, dezenas de vezes maior
    por_documento = direto["braços"]["pipe"]["por documento"]
    assert por_documento["dólares"] == por_documento["dólares, pela tabela"] == 0.000255
    assert direto["braços"]["pipe"]["sem custo declarado"] == 0
    chamadas = len(pedidos) // 2
    total = pytest.approx(chamadas * (0.000255 + 0.002), abs=1e-4)
    assert relatorio["dólares contados no teto"] == relatorio["dólares cobrados"] == total


def test_nem_a_chamada_mais_cara_passa_do_pior_caso(
    pelos_dois, os_dois_no_ar, servidor, tmp_path, monkeypatch
):
    """No maior texto que a pipe aceita, com um token por byte e a saída inteira."""
    pelos_dois.corpus = _corpus(
        tmp_path / "longo", bases=(), integros=("b1",), texto="{} " + "7 " * 99_000
    )
    monkeypatch.setattr(congelamento, "MODELOS", (DIRETO,))
    pelos_dois.congelar()
    respostas, pedidos = os_dois_no_ar
    responder = servidor.responder

    def cobrar_o_maximo(self):
        corpo = json.loads(pedidos[-1][2])
        texto = corpo["system"] + corpo["messages"][0]["content"]
        respostas[self.path]["usage"] = {
            "input_tokens": len(texto.encode()),
            "output_tokens": corpo["max_tokens"],
        }
        responder(self)

    servidor.responder = cobrar_o_maximo
    relatorio = pelos_dois.rodar()
    assert relatorio["parou"] is None
    tokens = 198_000 * congelamento.REPETICOES
    assert relatorio["dólares cobrados"] > tokens * 0.2 * 5 / 1_000_000


@pytest.mark.parametrize(
    ("onde", "campo", "outro", "quem"),
    [
        ("/ClienteAnthropic", "model", "outro-modelo", "outro-modelo"),
        ("/ClienteOpenRouter", "model", "outro-modelo", "outro-modelo, Azure"),
        ("/ClienteOpenRouter", "provider", "X", "openai/gpt-6-luna, X"),
    ],
)
def test_nos_dois_caminhos_so_vale_a_resposta_do_congelado(
    pelos_dois, os_dois_no_ar, onde, campo, outro, quem
):
    respostas, _ = os_dois_no_ar
    respostas[onde][campo] = outro
    with pytest.raises(SystemExit, match=f"RespostaDeOutro: {quem}$"):
        pelos_dois.rodar()


@pytest.mark.parametrize("valor", [None, ""])
@pytest.mark.parametrize("variavel", ["OPENROUTER_API_KEY", "ANTHROPIC_API_KEY"])
def test_a_chave_que_falta_impede_a_rodada_antes_de_gastar(
    pelos_dois, os_dois_no_ar, monkeypatch, variavel, valor
):
    """Também quando ela é a do segundo modelo."""
    monkeypatch.delenv(variavel) if valor is None else monkeypatch.setenv(variavel, valor)
    with pytest.raises(SystemExit, match=f"falta a chave: {variavel}$"):
        pelos_dois.rodar()
    _, pedidos = os_dois_no_ar
    assert pedidos == []
    assert not (pelos_dois.pasta / "gasto.jsonl").exists()


def test_a_chave_que_falta_nao_deixa_o_relatorio_de_antes(pelos_dois, monkeypatch):
    """O do teto zero diria que esta rodada parou no teto."""
    pelos_dois.rodar("--teto", "0")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(SystemExit, match="falta a chave"):
        pelos_dois.rodar()
    assert not (pelos_dois.pasta / "relatorio.json").exists()


def test_so_se_exige_a_chave_do_caminho_usado(monkeypatch):
    for caminho, variavel in caminhos.VARIAVEIS.items():
        monkeypatch.setenv(variavel, f"chave-{caminho}")
        for outra in set(caminhos.VARIAVEIS.values()) - {variavel}:
            monkeypatch.delenv(outra, raising=False)
        assert caminhos.ler_chaves([{"caminho": caminho}] * 2) == {caminho: f"chave-{caminho}"}


def test_caminho_desconhecido_nao_vira_outro():
    with pytest.raises(ValueError, match="não há caminho direto"):
        caminhos.construir_cliente({**DIRETO, "caminho": "direto"}, "chave")


@pytest.mark.parametrize(
    "esquecido", [{"provedor": "google-vertex"}, {"responde": ["claude-haiku-5-5", "Google"]}]
)
def test_o_caminho_direto_nao_congela_um_provedor(pelos_dois, monkeypatch, esquecido):
    """Quem trocar só o caminho publicaria o Vertex, com as chamadas indo à Anthropic."""
    monkeypatch.setattr(congelamento, "MODELOS", ({**DIRETO, **esquecido}, LUNA))
    with pytest.raises(ValueError, match="não tem provedor"):
        pelos_dois.congelar()


def test_o_congelamento_traz_os_parametros_de_cada_caminho(pelos_dois):
    congelado = json.loads(pelos_dois.congelamento.read_text(encoding="utf-8"))
    direto, luna = congelado["modelos"]
    assert direto["parâmetros"] == {
        "anthropic-version": "2026-10-21",
        "model": "claude-haiku-5-5",
        "max_tokens": 16_000,
        "messages": [{"role": "user", "content": ""}],
        "thinking": {"type": "disabled"},
        "inference_geo": "global",
        "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": {}}},
    }
    assert luna["parâmetros"]["provider"]["only"] == ["azure"]


def test_a_pasta_do_caminho_direto_nao_e_a_de_outro():
    """O mesmo modelo, servido pela mesma empresa, com e sem intermediário."""
    por_fora = {**NO_PILOTO, "provedor": "anthropic"}
    nomes = [
        nome_da_rodada(modelo["modelo"], modelo["provedor"], repeticao)
        for modelo in (HAIKU, NO_PILOTO, por_fora, LUNA)
        for repeticao in (1, 2, 3)
    ]
    assert len(set(nomes)) == len(nomes)
    assert nomes[0] == "claude-haiku-5-5-direto-1"


def test_respostas_de_um_caminho_nao_se_aproveitam_no_outro(pelos_dois, os_dois_no_ar):
    pasta = pelos_dois.pasta / "claude-haiku-5-5-direto-1"
    pasta.mkdir()
    pedido = json.dumps(congelamento.pedido_vazio(NO_PILOTO))
    (pasta / "origem.json").write_text(pedido, encoding="utf-8")
    with pytest.raises(SystemExit, match="direto-1 foi gravada com outra configuração"):
        pelos_dois.rodar()


def test_respostas_de_outra_versao_da_api_nao_se_aproveitam(pelos_dois, os_dois_no_ar, monkeypatch):
    """Ela vai no cabeçalho, e o corpo do pedido continua igual."""
    pelos_dois.rodar()
    monkeypatch.setattr("safe_doc_intake.anthropic.VERSAO_DA_API", "2027-01-01")
    pelos_dois.congelar()
    (pelos_dois.pasta / "origem.json").unlink()  # a emenda leva as respostas a outra pasta
    with pytest.raises(SystemExit, match="direto-1 foi gravada com outra configuração"):
        pelos_dois.rodar()


# A projeção do gasto


def _projetar(medicao, capsys):
    capsys.readouterr()
    comando = ["projetar", str(medicao.corpus), str(medicao.pasta)]
    medir.main([*comando, "--congelamento", str(medicao.congelamento)])
    return json.loads(capsys.readouterr().out)


def test_a_projecao_conta_as_chamadas_que_a_rodada_faz_sem_fazer_nenhuma(medicao, capsys):
    contado = _projetar(medicao, capsys)
    assert medicao.provedor.chamadas == []
    medicao.rodar()
    assert contado["chamadas por modelo"] * 2 == len(medicao.provedor.chamadas)
    assert contado["teto"] == 20


def test_a_projecao_soma_o_custo_estimado_de_cada_pedido(medicao, capsys, monkeypatch):
    retas = {"pipe": (1, 0), "linha de base": (0.1, 0)}
    monkeypatch.setattr(
        projecao, "CUSTO_NO_PILOTO", {modelo["modelo"]: retas for modelo in congelamento.MODELOS}
    )
    monkeypatch.setattr(congelamento, "TETO", 100.0)
    medicao.congelar()
    por_modelo = round(1.1 * 2 * congelamento.REPETICOES, 4)
    contado = _projetar(medicao, capsys)
    assert list(contado["dólares por modelo"].values()) == [por_modelo] * 2
    assert contado["dólares"] == 2 * por_modelo


def test_o_custo_cresce_com_o_pedido():
    for modelo in congelamento.MODELOS:
        for montar in (montar_pedido, montar_pedido_ingenuo):
            menor, maior = (
                projecao.custo_estimado(montar("a" * tamanho), modelo["modelo"])
                for tamanho in (300, 900)
            )
            assert 0 < menor < maior < 0.001


def test_o_custo_estimado_e_o_do_modelo_certo():
    """No piloto o Haiku custou o dobro, e cada modelo sai de uma conta."""
    for montar in (montar_pedido, montar_pedido_ingenuo):
        haiku, luna = (
            projecao.custo_estimado(montar("a" * 900), modelo["modelo"]) for modelo in (HAIKU, LUNA)
        )
        assert haiku > 1.5 * luna


def test_projecao_acima_do_teto_falha_antes_da_aprovacao(medicao, capsys, monkeypatch):
    monkeypatch.setattr(congelamento, "TETO", 0.0)
    medicao.congelar()
    with pytest.raises(SystemExit, match="passa do teto"):
        _projetar(medicao, capsys)


def test_o_defeito_do_programa_aparece_na_projecao(medicao, capsys, monkeypatch):
    def quebra(*_, **__):
        raise KeyError("defeito do programa")

    monkeypatch.setattr("bracos.processar", quebra)
    with pytest.raises(SystemExit, match="KeyError"):
        _projetar(medicao, capsys)


# A conversão em partes


class _Conteiner:
    """No lugar do contêiner. O documento que diz "teima" é sempre interrompido."""

    vistos: list[bytes]

    def __init__(self, imagem, desenhista):
        assert (imagem, desenhista) in (("a", "b"), ("outra", "b"))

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
        item |= {"portador": nome, "sha256": hashlib.sha256(dados).hexdigest()}
    (medicao.corpus / "manifesto.json").write_text(json.dumps(itens), encoding="utf-8")
    medicao.congelar()
    (medicao.pasta / "conversao/origem.json").unlink()
    conteiner = type("_ConteinerDoTeste", (_Conteiner,), {"vistos": []})
    relogio = itertools.count()
    monkeypatch.setattr("bracos.time.monotonic", lambda: next(relogio))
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
    assert conversoes["recusadas"] == {
        "teima | CONVERSAO_INTERROMPIDA": {
            "documentos": 1,
            "segundos, mediana": 1,
            "segundos, máximo": 1,
        }
    }
    gravadas = (medicao.pasta / "conversao").glob("*.json")
    lidas = [json.loads(a.read_text(encoding="utf-8")) for a in gravadas if a.stem != "origem"]
    assert [lida["segundos"] for lida in lidas] == [1] * 4, "também na recusada"
    assert conversoes["segundos, máximo"] == conversoes["segundos, mediana"] == 1
    assert conversoes["imagens"] == {"conversor": "sha256:a", "desenhista": "sha256:b"}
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


def test_o_sinal_do_actions_chega_ao_programa_que_gasta():
    """O Actions só avisa o processo de entrada do passo. Sem ``exec`` ele é o bash, e a rodada
    continuaria pagando durante o upload, fora do artefato."""
    fluxo = (congelamento.RAIZ / ".github/workflows/medir.yml").read_text("utf-8")
    passo = fluxo.split("- name: Rodar\n")[1].split("- name:")[0]
    assert "run: exec uv run python ferramentas/medir.py rodar " in passo


def test_o_ensaio_com_modelo_gasta_no_maximo_centavos():
    """Sem o teto dele valeria o congelado, e a aprovação foi de centavos."""
    fluxo = (congelamento.RAIZ / ".github/workflows/medir.yml").read_text("utf-8")
    assert "TETO_DO_ENSAIO: ${{ startsWith(inputs.modo, 'ensaiar') && '0.25' || '' }}" in fluxo
    [comando] = [linha for linha in fluxo.splitlines() if "run: exec " in linha]
    assert comando.endswith('${TETO_DO_ENSAIO:+--teto "$TETO_DO_ENSAIO"}')


def test_so_o_passo_que_chama_os_modelos_recebe_as_chaves_e_recebe_todas():
    fluxo = (congelamento.RAIZ / ".github/workflows/medir.yml").read_text("utf-8")
    passo = fluxo.split("- name: Rodar\n")[1].split("- name:")[0]
    teto_zero = fluxo.split("- name: Percorrer a rodada com teto zero")[1].split("- name:")[0]
    for variavel in caminhos.VARIAVEIS.values():
        assert f"{variavel}: ${{{{ secrets.{variavel} }}}}" in passo
        assert f"{variavel}: nenhuma" in teto_zero
    assert fluxo.count("secrets.") == len(caminhos.VARIAVEIS)


def test_a_rodada_interrompida_guarda_o_que_pagou_e_nao_paga_de_novo(medicao, monkeypatch):
    responder = medicao.provedor.completar
    total = 2 * CHAMADAS_POR_CURRICULO * RODADAS
    ordem = itertools.count(1)

    def interromper_na_quinta(cliente, pedido):
        resposta = responder(cliente, pedido)
        if next(ordem) == 5:
            signal.raise_signal(signal.SIGINT)
        return resposta

    with monkeypatch.context() as troca:
        troca.setattr(medicao.provedor, "completar", interromper_na_quinta)
        with pytest.raises(KeyboardInterrupt):
            medicao.rodar("--simultaneas", "2")
    assert len(medicao.provedor.chamadas) < total
    relatorio = medicao.rodar()
    assert len(medicao.provedor.chamadas) == total
    assert relatorio["dólares contados no teto"] == relatorio["dólares cobrados"]


def test_o_so_de_integridade_entra_nas_contas_da_pipe_que_nao_decidem(medicao, tmp_path):
    medicao.corpus = _corpus(tmp_path / "outro", bases=("b1",), integros=("b2",))
    medicao.congelar()
    medicao.provedor.responder = staticmethod(
        lambda pedido, ordem: replace(RESPOSTA, custo=0.004 if "b2" in pedido.mensagem else 0.001)
    )
    bracos = medicao.rodar()["rodadas"]["openai_gpt-6-luna-azure-1"]["braços"]
    assert bracos["pipe"]["por documento"]["dólares"] == 0.002  # dois de 0,001 e um de 0,004
    assert bracos["linha_de_base"]["por documento"]["dólares"] == 0.001
    variacao = analisar.variacao(list(medicao.laudos().values())[:3])
    assert (variacao["pipe"]["pedidos"], variacao["linha_de_base"]["pedidos"]) == (2, 1)
