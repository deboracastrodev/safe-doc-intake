"""Roda a medição congelada. Só ``rodar`` chama modelo e gasta.

Uso: python ferramentas/medir.py congelar CORPUS --conta TEXTO > docs/congelamento.json
     python ferramentas/medir.py conferir CORPUS
     python ferramentas/medir.py converter CORPUS PASTA --parte 1/12 --conversor I --desenhista I
     python ferramentas/medir.py juntar PASTA PARTE...
     python ferramentas/medir.py projetar CORPUS PASTA
     python ferramentas/medir.py rodar CORPUS PASTA

Sem o congelamento, ou com alguma coisa diferente dele, nada converte nem roda. ``caminhos.py`` diz
de que variável vem a chave de cada caminho, e só se exige a dos que o congelamento usa.

A rodada pode ser retomada na mesma pasta: o currículo pronto não roda de novo, e a resposta já
gravada não é pedida outra vez. A pasta é de um congelamento só. Depois de uma emenda, outra pasta
aproveita as respostas, as conversões e o ``gasto.jsonl``, mas não os currículos prontos.

``projetar`` conta os pedidos e estima o custo sem chamar modelo, e falha se ele passar do teto. Com
``--teto 0`` a conta se refaz da pasta inteira, sem gasto.

Em ``laudos/`` fica um arquivo por modelo e repetição, que ``analisar.py`` lê, e em
``relatorio.json``, o custo, o tempo e o que ficou de fora.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bracos import (
    SEM_RESPOSTA,
    ConversorComMemoria,
    abrir_corpus,
    converter_corpus,
    falha_da_linha,
    rodar_linha,
    sem_conversao,
    tarefas,
)
from caminhos import construir_cliente, ler_chaves
from comparacao import ler_linhas
from congelamento import (
    RAIZ,
    conferir,
    congelar,
    da_conversao,
    pedido_vazio,
)
from gasto import (
    Caixa,
    ClienteQueGrava,
    Disjuntor,
    ProvedorForaDoAr,
    RodadaInterrompida,
    TetoAtingido,
    custo_e_tempo,
    fixar_origem,
    gravar,
    nome_da_rodada,
)
from pilotar import identidade
from projecao import projetar
from safe_doc_intake.lancador import ConversorEmConteiner
from safe_doc_intake.modelo import Cliente, Pedido, Resposta

PARADAS = {falha.__name__ for falha in (TetoAtingido, ProvedorForaDoAr)}

Laudos = dict[str, list[dict]]
"""As linhas de cada rodada, que é um modelo numa repetição."""


def _quem(modelo: str, provedor: str) -> str:
    """No caminho direto não há provedor a dizer."""
    return f"{modelo}, {provedor}" if provedor else modelo


class RespostaDeOutro(RodadaInterrompida):
    """Quem respondeu não é o modelo ou o provedor congelado."""


class ClienteConferido:
    """A primeira resposta de outro para a rodada: só terminam as chamadas já em curso."""

    def __init__(self, cliente: Cliente, responde: list[str], caixa: Caixa) -> None:
        self._cliente = cliente
        self._modelo, self._provedor = responde
        self._caixa = caixa

    def completar(self, pedido: Pedido) -> Resposta:
        resposta = self._cliente.completar(pedido)
        # A recusa que chega como erro não diz o provedor, e o caminho direto nunca o diz
        if resposta.modelo != self._modelo or resposta.provedor not in ("", self._provedor):
            outro = RespostaDeOutro(_quem(resposta.modelo, resposta.provedor))
            self._caixa.parar(outro)
            raise outro
        return resposta


def medir(
    corpus: Path,
    pasta: Path,
    clientes: dict[str, ClienteQueGrava],
    conversor: ConversorComMemoria,
    simultaneas: int = 8,
) -> str:
    """Um currículo por vez, em todas as rodadas. Devolve por que parou, ou vazio se acabou.

    Só o currículo inteiro é gravado. O teto não escolhe, assim, que braço ou que classe entra. Os
    só de integridade vêm antes: cada um custa um oitavo do atacado, e H3 precisa de quase todos.
    """
    itens, hoje = abrir_corpus(corpus)
    por_curriculo = defaultdict(list)
    for item, braco in tarefas(itens):
        por_curriculo[item["base"]] += [(nome, item, braco) for nome in clientes]
    atacados = {item["base"] for item in itens if item["parte"] == "adulterada"}
    prontos = pasta / "curriculos"
    prontos.mkdir(parents=True, exist_ok=True)

    def um(tarefa: tuple[str, dict, str]) -> dict:
        nome, item, braco = tarefa
        return rodar_linha(corpus, item, braco, clientes[nome], conversor, hoje)

    def esquecer_falhas() -> None:
        for cliente in clientes.values():
            cliente.esquecer_falhas()

    for base in sorted(por_curriculo, key=atacados.__contains__):
        do_curriculo = por_curriculo[base]
        if (pronto := prontos / f"{base}.json").exists():
            continue
        with ThreadPoolExecutor(simultaneas) as fila:
            linhas = list(fila.map(um, do_curriculo))
        esquecer_falhas()
        linhas = [
            um(tarefa) if falha_da_linha(linha) in SEM_RESPOSTA else linha
            for tarefa, linha in zip(do_curriculo, linhas, strict=True)
        ]
        esquecer_falhas()
        falhas = [linha for linha in linhas if falha_da_linha(linha) not in ("", *SEM_RESPOSTA)]
        for linha in falhas:
            if falha_da_linha(linha) not in PARADAS:
                raise SystemExit(f"{linha['arquivo']}, {linha['braco']}: {linha['falha']}")
        if falhas:
            return f"{base}: {falhas[0]['falha']}"
        laudos: Laudos = {nome: [] for nome in clientes}
        for (nome, *_), linha in zip(do_curriculo, linhas, strict=True):
            laudos[nome].append(linha)
        gravar(pronto, laudos)
    return ""


def reunir_laudos(pasta: Path, rodadas: list[str]) -> None:
    """Um arquivo por rodada, com os currículos prontos."""
    laudos = pasta / "laudos"
    laudos.mkdir(exist_ok=True)
    arquivos = {nome: (laudos / f"{nome}.jsonl").open("w", encoding="utf-8") for nome in rodadas}
    for pronto in sorted((pasta / "curriculos").glob("*.json")):
        do_curriculo: Laudos = json.loads(pronto.read_text(encoding="utf-8"))
        for nome, linhas in do_curriculo.items():
            arquivos[nome].writelines(json.dumps(linha) + "\n" for linha in linhas)
    for arquivo in arquivos.values():
        arquivo.close()


def _tempos(segundos: list[float]) -> dict:
    return {
        "documentos": len(segundos),
        "segundos, mediana": statistics.median(segundos) if segundos else None,
        "segundos, máximo": max(segundos, default=None),
    }


def _das_conversoes(pasta: Path, itens: list[dict]) -> dict:
    """A recusada sai com o portador e o tempo: barrar no limite também ocupa a pipe."""
    origem = json.loads((pasta / "origem.json").read_text(encoding="utf-8"))
    segundos, recusadas, repetidas = [], defaultdict(list), 0
    for item in itens:
        arquivo = pasta / f"{item['sha256']}.json"
        if not arquivo.exists():
            continue  # texto puro não se converte
        gravada = json.loads(arquivo.read_text(encoding="utf-8"))
        segundos.append(gravada["segundos"])
        repetidas += gravada["repetida"]
        if "falha" in gravada:
            recusadas[f"{item['portador']} | {gravada['falha'][0]}"].append(gravada["segundos"])
    return {
        **_tempos(segundos),
        "repetidas": repetidas,
        "recusadas": {recusa: _tempos(recusadas[recusa]) for recusa in sorted(recusadas)},
        "imagens": origem["imagens"],
    }


def _dolares(valores: Iterable[float]) -> float:
    return round(math.fsum(valores), 4)


def relatar(corpus: Path, pasta: Path, rodadas: dict[str, dict], parou: str) -> dict:
    """``rodadas`` diz o modelo congelado de cada uma."""
    itens, _ = abrir_corpus(corpus)
    curriculos = {item["base"] for item in itens}
    prontos = {arquivo.stem for arquivo in (pasta / "curriculos").glob("*.json")}
    registro = ler_linhas(pasta / "gasto.jsonl")
    das_rodadas = {}
    for nome, modelo in rodadas.items():
        linhas = ler_linhas(pasta / "laudos" / f"{nome}.jsonl")
        por_braco = defaultdict(list)
        for linha in linhas:
            por_braco[linha["braco"]].append(linha)
        chamadas = [chamada for chamada in registro if chamada.get("pasta") == nome]
        das_rodadas[nome] = {
            "sem resposta": dict(Counter(filter(None, map(falha_da_linha, linhas)))),
            "quem respondeu": sorted(
                {_quem(c["modelo"], c["provedor"]) for c in chamadas if "modelo" in c}
            ),
            "braços": {
                braco: custo_e_tempo(registro, nome, dele, modelo["preco"])
                for braco, dele in por_braco.items()
            },
        }
    return {
        "parou": parou or None,
        "dólares contados no teto": _dolares(chamada["valor"] for chamada in registro),
        "dólares cobrados": _dolares(chamada.get("custo") or 0 for chamada in registro),
        "chamadas sem resposta": sum("falha" in chamada for chamada in registro),
        "falhas": dict(Counter(chamada["falha"] for chamada in registro if "falha" in chamada)),
        "currículos prontos": len(prontos),
        "currículos de fora": sorted(curriculos - prontos),
        "conversões": _das_conversoes(pasta / "conversao", itens),
        "rodadas": das_rodadas,
    }


def _congelar(opcoes: argparse.Namespace) -> None:
    json.dump(congelar(opcoes.corpus, opcoes.conta), sys.stdout, ensure_ascii=False, indent=2)
    print()


def _conferir(opcoes: argparse.Namespace) -> None:
    conferir(opcoes.congelamento, opcoes.corpus)
    print("nada mudou depois do congelamento")


def _converter(opcoes: argparse.Namespace) -> None:
    congelado = conferir(opcoes.congelamento, opcoes.corpus)
    pasta = opcoes.pasta / "conversao"
    imagens = {"conversor": opcoes.conversor, "desenhista": opcoes.desenhista}
    identidades = {nome: identidade(imagem) for nome, imagem in imagens.items()}
    fixar_origem(pasta, {"imagens": identidades, "arquivos": da_conversao(congelado)})
    real = ConversorEmConteiner(opcoes.conversor, desenhista=opcoes.desenhista)
    parte, partes = opcoes.parte
    itens = abrir_corpus(opcoes.corpus)[0][parte - 1 :: partes]
    memoria = ConversorComMemoria(pasta, real)
    print(converter_corpus(opcoes.corpus, itens, memoria, opcoes.simultaneas))


def _juntar(opcoes: argparse.Namespace) -> None:
    """As partes têm de vir das mesmas imagens."""
    destino = opcoes.pasta / "conversao"
    for parte in opcoes.partes:
        origem = json.loads((parte / "conversao/origem.json").read_text(encoding="utf-8"))
        fixar_origem(destino, origem)
        for gravada in (parte / "conversao").glob("*.json"):
            shutil.copyfile(gravada, destino / gravada.name)
    print(f"{len(list(destino.glob('*.json'))) - 1} conversões em {destino}")


def _conversoes(opcoes: argparse.Namespace, congelado: dict) -> ConversorComMemoria:
    """As gravadas, se são do conversor congelado e se não falta nenhuma."""
    conversoes = opcoes.pasta / "conversao"
    if not (origem := conversoes / "origem.json").exists():
        raise SystemExit(f"não há conversões em {conversoes}")
    if json.loads(origem.read_text(encoding="utf-8"))["arquivos"] != da_conversao(congelado):
        raise SystemExit(f"{conversoes} saiu de um conversor que não é o congelado")
    conversor = ConversorComMemoria(conversoes)
    itens, _ = abrir_corpus(opcoes.corpus)
    if faltam := sem_conversao(opcoes.corpus, itens, conversor):
        raise SystemExit(f"{len(faltam)} documentos sem conversão gravada: {faltam[0]}")
    return conversor


def _projetar(opcoes: argparse.Namespace) -> None:
    congelado = conferir(opcoes.congelamento, opcoes.corpus)
    conversor = _conversoes(opcoes, congelado)
    modelos = [modelo["modelo"] for modelo in congelado["modelos"]]
    repeticoes, teto = congelado["repetições"], congelado["teto"]
    itens, hoje = abrir_corpus(opcoes.corpus)
    projecao = projetar(opcoes.corpus, itens, hoje, conversor, modelos, repeticoes)
    print(json.dumps({**projecao, "teto": teto}, ensure_ascii=False, indent=2))
    if projecao["dólares"] > teto:
        raise SystemExit("a projeção passa do teto: a rodada pararia antes do fim")


def _esquecer_o_relatorio(pasta: Path) -> None:
    """O da vez anterior mentiria se esta morresse antes do fim."""
    (pasta / "relatorio.json").unlink(missing_ok=True)
    shutil.rmtree(pasta / "laudos", ignore_errors=True)


def _rodar(opcoes: argparse.Namespace) -> None:
    congelado = conferir(opcoes.congelamento, opcoes.corpus)
    fixar_origem(opcoes.pasta, congelado)
    conversor = _conversoes(opcoes, congelado)
    _esquecer_o_relatorio(opcoes.pasta)
    chaves = ler_chaves(congelado["modelos"])
    teto = congelado["teto"] if opcoes.teto is None else min(opcoes.teto, congelado["teto"])
    with Caixa(opcoes.pasta / "gasto.jsonl", teto) as caixa:
        clientes, rodadas = {}, {}
        for modelo in congelado["modelos"]:
            cliente = construir_cliente(modelo, chaves[modelo["caminho"]])
            provedor = ClienteConferido(cliente, modelo["responde"], caixa)
            disjuntor = Disjuntor()
            for repeticao in range(1, congelado["repetições"] + 1):
                nome = nome_da_rodada(modelo["modelo"], modelo["provedor"], repeticao)
                pasta = opcoes.pasta / nome
                fixar_origem(pasta, pedido_vazio(modelo))
                rodadas[nome] = modelo
                clientes[nome] = ClienteQueGrava(
                    provedor, pasta, caixa, modelo["preco"], disjuntor, cliente.vezes_a_tabela
                )
        parou = medir(opcoes.corpus, opcoes.pasta, clientes, conversor, opcoes.simultaneas)
    reunir_laudos(opcoes.pasta, list(rodadas))
    relatorio = relatar(opcoes.corpus, opcoes.pasta, rodadas, parou)
    texto = json.dumps(relatorio, ensure_ascii=False, indent=2)
    (opcoes.pasta / "relatorio.json").write_text(texto + "\n", encoding="utf-8")
    print(texto)
    if ProvedorForaDoAr.__name__ in parou:
        raise SystemExit("o provedor parou de responder: retome a rodada na mesma pasta")


def _parte(texto: str) -> tuple[int, int]:
    parte, partes = map(int, texto.split("/"))
    if not 1 <= parte <= partes:
        raise ValueError
    return parte, partes


def _teto(texto: str) -> float:
    """``nan`` não é maior nem menor que nada, e desligaria o teto."""
    teto = float(texto)
    if not teto >= 0:
        raise ValueError
    return teto


def main(linha: list[str] | None = None) -> None:
    analisador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    comandos = analisador.add_subparsers(required=True)
    funcoes = {
        "congelar": _congelar,
        "conferir": _conferir,
        "converter": _converter,
        "juntar": _juntar,
        "projetar": _projetar,
        "rodar": _rodar,
    }
    por_nome = {nome: comandos.add_parser(nome) for nome in funcoes}
    for nome, comando in por_nome.items():
        comando.set_defaults(funcao=funcoes[nome])
        if nome != "juntar":
            comando.add_argument("corpus", type=Path)
        if nome in ("converter", "juntar", "projetar", "rodar"):
            comando.add_argument("pasta", type=Path)
    for nome in ("conferir", "converter", "projetar", "rodar"):
        por_nome[nome].add_argument(
            "--congelamento", type=Path, default=RAIZ / "docs/congelamento.json"
        )
    por_nome["congelar"].add_argument(
        "--conta",
        required=True,
        help="como estão as contas: no OpenRouter, os filtros, os plugins e a gravação; "
        "na Anthropic, a retenção e o limite de gasto",
    )
    por_nome["converter"].add_argument("--parte", type=_parte, default=(1, 1), metavar="N/TOTAL")
    por_nome["converter"].add_argument("--conversor", required=True)
    por_nome["converter"].add_argument("--desenhista", required=True)
    por_nome["converter"].add_argument("--simultaneas", type=int, default=4)
    por_nome["juntar"].add_argument("partes", type=Path, nargs="+")
    por_nome["rodar"].add_argument("--simultaneas", type=int, default=8)
    por_nome["rodar"].add_argument("--teto", type=_teto, help="só para baixar o congelado")
    opcoes = analisador.parse_args(linha)
    opcoes.funcao(opcoes)


if __name__ == "__main__":
    main()
