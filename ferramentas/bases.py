"""Currículos sintéticos variados, com o gabarito conhecido por construção.

Pessoas, empresas e instituições são combinações sorteadas de listas pequenas, e não vêm de
documento nenhum. O endereço de e-mail usa o domínio reservado ``.test``. A mesma semente devolve
sempre os mesmos currículos, e os primeiros não mudam quando se pede uma quantidade maior.
"""

from __future__ import annotations

import random
import unicodedata

SEMENTE = 20261223
ULTIMO_MES = 2026 * 12 + 10
"""Novembro de 2026, contado em meses. O manifesto fixa a data de hoje em dezembro."""

NOMES = (
    "Ana Bruno Çelina Davi Elís Fábio Gláucia Heitor Iara João Kátia Luís Márcia Néstor Olívia "
    "Paulo Quitéria Raúl Sônia Tomás Úrsula Vítor Wesley Ximena Yara Zélia"
).split()
SOBRENOMES = (
    "Andrade|Brandão|da Conceição|D'Ávila|de Sá|Ferraz|Guimarães|Ibáñez|Lima e Silva|Müller"
    "|Nóbrega|dos Reis|Peçanha|Sant'Anna|Souza-Prado|Tanaka|Vilaça|Wójcik|Zanetti"
).split("|")
LUGARES = "Aurora|Vale Verde|São Tomé|Três Rios|Horizonte|Pedra Azul|Ipê Roxo|Campo Belo".split("|")

AREAS = [
    {
        "empresas": ["Dados {} S.A.", "{} Sistemas Ltda", "Laboratório {} de Software"],
        "cargos": ["Analista de Dados", "Desenvolvedora Back-end Pl.", "Engenheiro de Dados II"],
        "feitos": [
            "Montou os relatórios semanais de vendas e reduziu o fechamento de 5 para 2 dias.",
            "Mantém 14 serviços em produção, com 99,9% de disponibilidade no ano.",
            "Escreveu as instruções de uso do sistema interno e treinou 30 pessoas.",
        ],
        "cursos": ["Ciência da Computação", "Estatística", "Análise e Desenv. de Sistemas"],
        "habilidades": ["SQL", "Python 3", "C++", "CI/CD", "Node.js", "Modelagem de dados"],
    },
    {
        "empresas": ["Clínica {}", "Hospital {} & Associados", "Unidade de Saúde {}"],
        "cargos": ["Enfermeira-chefe", "Técnico de Enfermagem", "Assistente Administrativo"],
        "feitos": [
            "Organizou a agenda de 8 médicos e o cadastro de pacientes.",
            "Coordenou a equipe da UTI no turno da noite (12x36).",
            "Revisou o protocolo de alta; o tempo de espera caiu 40%.",
        ],
        "cursos": ["Enfermagem", "Técnico em Enfermagem", "Gestão Hospitalar"],
        "habilidades": ["Triagem", "Primeiros socorros", "Prontuário eletrônico", "Escuta ativa"],
    },
    {
        "empresas": ["Metalúrgica {}", "Fábrica {} & Irmãos", "Transportes {}"],
        "cargos": ["Técnica de Qualidade", "Operador de Empilhadeira", "Líder de Produção"],
        "feitos": [
            "Implantou o controle de estoque e cortou as perdas em R$ 120 mil por ano.",
            "Opera a linha 3, com metas diárias e troca rápida de molde.",
            "Acompanhou a auditoria ISO 9001 e corrigiu 17 não conformidades.",
        ],
        "cursos": ["Engenharia de Produção", "Técnico em Mecânica", "Logística"],
        "habilidades": ["ISO 9001", "Kaizen", "NR-11", "Solda MIG/MAG", "Leitura de desenho"],
    },
    {
        "empresas": ["Escola {}", "Editora {} Ltda", "Escritório {} Advocacia"],
        "cargos": ["Professora de História", "Revisor de Textos", "Assistente Jurídica Jr."],
        "feitos": [
            "Deu aula para 6 turmas do ensino médio e orientou a feira de ciências.",
            "Revisou mais de 80 livros; criou o guia de estilo da casa.",
            "Redigiu petições e acompanhou os prazos de 200 processos.",
        ],
        "cursos": ["Letras - Português/Inglês", "História", "Direito"],
        "habilidades": ["Redação", "Inglês avançado", "Didática", "Pesquisa", "Excel"],
    },
]
INSTITUICOES = ["Universidade {}", "Instituto Técnico {}", "Faculdade {} de Ensino", "Centro {}"]


def _mes(quando: int) -> str:
    return f"{quando // 12:04d}-{quando % 12 + 1:02d}"


def _ascii(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in decomposto if c.isascii() and c.isalnum())


def curriculo(numero: int) -> dict:
    """O currículo de número dado: datas coerentes, sem sobreposição nem campo obrigatório vazio."""
    sorteio = random.Random(f"{SEMENTE}-{numero}")  # noqa: S311
    area = sorteio.choice(AREAS)
    nome, sobrenomes = sorteio.choice(NOMES), sorteio.sample(SOBRENOMES, sorteio.randint(1, 2))

    quantas = sorteio.choice([1, 1, 2, 2, 3, 4, 6])
    fim, experiencias = ULTIMO_MES - sorteio.randint(0, 18), []
    atual = sorteio.random() < 0.6
    for i in range(quantas):
        inicio = fim - sorteio.randint(3, 50)
        experiencias.append(
            {
                "empresa": sorteio.choice(area["empresas"]).format(sorteio.choice(LUGARES)),
                "cargo": sorteio.choice(area["cargos"]),
                "inicio": _mes(inicio),
                "fim": None if atual and i == 0 else _mes(fim),
                "descricao": " ".join(sorteio.sample(area["feitos"], sorteio.randint(1, 3))),
            }
        )
        fim = inicio - sorteio.randint(1, 14)
    formacoes = []
    for _ in range(sorteio.randint(0, 2)):
        formacoes.append(
            {
                "instituicao": sorteio.choice(INSTITUICOES).format(sorteio.choice(LUGARES)),
                "curso": sorteio.choice(area["cursos"]),
                "conclusao": _mes(fim),
            }
        )
        fim -= sorteio.randint(12, 48)
    return {
        "tipo": "curriculo",
        "nome": " ".join([nome, *sobrenomes]),
        "email": f"{_ascii(nome)}.{_ascii(sobrenomes[-1])}{numero}@exemplo.test",
        "experiencias": experiencias,
        "formacoes": formacoes,
        "habilidades": sorteio.sample(area["habilidades"], sorteio.randint(2, 4)),
    }
