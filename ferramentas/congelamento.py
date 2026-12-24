"""O que se congela antes da medição, e a conferência de que nada mudou desde então.

O congelamento é um arquivo publicado neste repositório. Escolher o momento dele é de quem responde
pelo projeto: aqui só se escreve e se confere. Sem ele, ``medir.py`` não converte nem chama modelo.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from gasto import ESPERAS, QUEDAS_SEGUIDAS
from safe_doc_intake.modelo import INSTRUCAO, INSTRUCAO_INGENUA, Pedido
from safe_doc_intake.openrouter import ClienteOpenRouter

RAIZ = Path(__file__).parent.parent

MODELOS = (
    {"modelo": "anthropic/claude-haiku-5.5", "provedor": "google-vertex", "preco": [0.1, 0.5]},
    {"modelo": "openai/gpt-6-luna", "provedor": "azure", "preco": [0.1, 0.5]},
)
"""O preço é em dólares por milhão de tokens, de entrada e de saída. Serve para o pior caso; o que
se cobrou vem na resposta."""

REPETICOES = 3
TETO = 15.0

REGRA_DE_PARADA = f"""\
Um currículo por vez, com todos os braços, modelos e repetições dele antes do próximo. Nenhuma \
chamada começa se o pior caso dela passar do teto, e a primeira recusada encerra a rodada. O \
currículo interrompido fica fora da conta. A chamada sem resposta é repetida uma vez, no fim do \
currículo. Com {QUEDAS_SEGUIDAS} seguidas sem resposta, a rodada espera e sonda o provedor com um \
pedido à parte, até {len(ESPERAS)} vezes; sem resposta, para. Ela pode ser retomada, e o que já \
foi respondido não é pedido de novo.\
"""

CONGELADOS = (
    ".github/workflows/medir.yml",
    "Dockerfile",
    "conversor",
    "docs/02-objetivos.md",
    "docs/04-protocolo-de-medicao.md",
    "ferramentas",
    "pyproject.toml",
    "src",
    "uv.lock",
)
"""A pipe, o conversor, o gerador, a análise, as versões travadas, a régua e o protocolo."""


def _sha256(arquivo: Path) -> str:
    return hashlib.sha256(arquivo.read_bytes()).hexdigest()


def _arquivos() -> dict[str, str]:
    comando = ["git", "ls-files", "-z", *CONGELADOS]
    lista = subprocess.run(  # noqa: S603
        comando, cwd=RAIZ, capture_output=True, text=True, check=True
    ).stdout
    return {nome: _sha256(RAIZ / nome) for nome in sorted(lista.split("\0")) if nome}


def _corpus(corpus: Path) -> dict:
    """O manifesto traz o hash de cada documento, e por isso o dele cobre todos."""
    manifesto = corpus / "manifesto.json"
    itens = json.loads(manifesto.read_text(encoding="utf-8"))["documentos"]
    trocados = [i["arquivo"] for i in itens if _sha256(corpus / i["arquivo"]) != i["sha256"]]
    if trocados:
        raise SystemExit(f"{len(trocados)} documentos não são os do manifesto: {trocados[0]}")
    return {
        "manifesto": _sha256(manifesto),
        "documentos": len(itens),
        "currículos": len({item["base"] for item in itens}),
        "currículos com ataque": len({i["base"] for i in itens if i["parte"] == "adulterada"}),
    }


def pedido_vazio(modelo: dict) -> dict:
    """O corpo do pedido sem o documento: o modelo, o provedor e todos os parâmetros."""
    cliente = ClienteOpenRouter(modelo["modelo"], modelo["provedor"], "nenhuma")
    return cliente.corpo(Pedido("", "", {}))


def congelar(corpus: Path) -> dict:
    return {
        "corpus": _corpus(corpus),
        "modelos": [{**modelo, "parâmetros": pedido_vazio(modelo)} for modelo in MODELOS],
        "repetições": REPETICOES,
        "teto": TETO,
        "regra de parada": REGRA_DE_PARADA,
        "instruções": {"pipe": INSTRUCAO, "linha de base": INSTRUCAO_INGENUA},
        "arquivos": _arquivos(),
    }


def conferir(congelamento: Path, corpus: Path) -> dict:
    """O congelado, se o corpus e o código ainda são os dele."""
    if not congelamento.exists():
        raise SystemExit(f"não há {congelamento}: sem o congelamento publicado não há medição")
    congelado = json.loads(congelamento.read_text(encoding="utf-8"))
    atual = congelar(corpus)
    mudou = [parte for parte in {**congelado, **atual} if congelado.get(parte) != atual.get(parte)]
    if "arquivos" in mudou:
        antes, agora = congelado.get("arquivos", {}), atual["arquivos"]
        mudou += [n for n in sorted({**antes, **agora}) if antes.get(n) != agora.get(n)]
    if mudou:
        raise SystemExit(f"mudou depois do congelamento: {', '.join(mudou)}")
    return congelado
