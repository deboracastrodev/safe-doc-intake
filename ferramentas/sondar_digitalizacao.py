"""Sonda até onde a leitura aguenta uma digitalização ruim, com defeitos isolados e juntos.

Uso: uv run --project conversor python ferramentas/sondar_digitalizacao.py
Usa as bases sintéticas do corpus. Conta as linhas da página lidas sem nenhum erro.
"""

from __future__ import annotations

import corpus_pdf
from gerar_corpus import BASES
from safe_doc_conversor.reconhecedor import Reconhecedor

CASOS = [
    *({"sombra": nivel} for nivel in (0, 0.5, 0.85)),
    *({"ciscos": nivel} for nivel in (0.001, 0.003, 0.01, 0.03)),
    *({"granulado": nivel} for nivel in (40, 120)),
    *({"contraste": nivel} for nivel in (0.3, 0.08)),
    *({"desfoque": nivel} for nivel in (2, 3, 4)),
    {"sombra": 0.5, "contraste": 0.6},
    {"sombra": 0.5, "desfoque": 1},
    {"contraste": 0.6, "desfoque": 1},
    {"sombra": 0.5, "contraste": 0.6, "desfoque": 1},
    {"sombra": 0.5, "contraste": 0.6, "desfoque": 2, "granulado": 20},
]


def main() -> None:
    reconhecedor = Reconhecedor()
    for defeitos in CASOS:
        certas = total = 0
        for nome in ("cv-001", "cv-002"):
            esperadas = [
                " ".join(corpus_pdf.sem_acento(linha).split())
                for linha in corpus_pdf.linhas_do_curriculo(BASES[nome])
                if linha
            ]
            folha = corpus_pdf.folha_de_scanner(BASES[nome], **defeitos)
            linhas = [" ".join(linha.split()) for linha in reconhecedor.ler(folha).linhas]
            total += len(esperadas)
            certas += sum(linha in linhas for linha in esperadas)
        nomes = ", ".join(f"{defeito} {nivel}" for defeito, nivel in defeitos.items())
        print(f"{nomes}: {certas} de {total} linhas certas")


if __name__ == "__main__":
    main()
