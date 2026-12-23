"""Os sete estágios em ordem. Toda chamada devolve um objeto que obedece ao esquema."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from . import VERSAO, conversao, inspecao, recepcao, saneamento, validacao
from .contrato import (
    INFO,
    REJEICAO,
    RESSALVA,
    VERSAO_DO_ESQUEMA,
    Motivo,
    erros_de_esquema,
    sinais_vazios,
    veredito_de,
)
from .conversao import Conversor, Convertido, FalhaDeConversao
from .extracao import Extrator, ExtratorPorRegra, FalhaDeExtracao


def _montar(
    documento: dict,
    motivos: list[Motivo],
    sinais: dict,
    registro: dict | None,
    suspeitos: list[str] | None = None,
    conversor: str | None = None,
) -> dict:
    veredito = veredito_de(motivos)
    rejeitado = veredito == "rejeitado"
    return {
        "versoes": {"esquema": VERSAO_DO_ESQUEMA, "pipe": VERSAO, "conversor": conversor},
        "documento": documento,
        "veredito": veredito,
        "motivos": [m.como_dict() for m in motivos],
        "sinais": sinais,
        "registro": None if rejeitado else registro,
        "campos_suspeitos": [] if rejeitado else suspeitos or [],
    }


def _converter(tipo: str, dados: bytes, conversor: Conversor | None) -> Convertido:
    if tipo == "texto":
        return conversao.de_texto(dados)
    if tipo == "docx":
        raise FalhaDeConversao("TIPO_AINDA_NAO_SUPORTADO", "conversor deste tipo ainda não existe")
    if conversor is None:
        raise FalhaDeConversao("CONVERSOR_INDISPONIVEL", "nenhum conversor isolado foi informado")
    return conversor.converter(tipo, dados)


def _descrever(inventario: Mapping[str, int], itens: tuple[str, ...]) -> tuple[int, str]:
    presentes = [(item, inventario.get(item, 0)) for item in itens if inventario.get(item, 0)]
    return sum(n for _, n in presentes), ", ".join(f"{item}: {n}" for item, n in presentes)


def _sanear(convertido: Convertido, sinais: dict[str, int]) -> tuple[str, list[Motivo]]:
    """Estágio 2. Preenche os sinais e devolve o texto visível com os motivos."""
    declaradas, visiveis = [], []
    for pagina in convertido.paginas:
        declarado, removidos = saneamento.sanear(pagina.declarado)
        sinais["caracteres_invisiveis"] += removidos
        declaradas.append(declarado)
        visiveis.append(saneamento.sanear(pagina.visivel)[0])
    declarado, visivel = "\n".join(declaradas), "\n".join(visiveis)

    # Página sem camada de texto não tem segunda visão. Dizer que nada foi achado seria falso.
    comparaveis = [v for d, v in zip(declaradas, visiveis, strict=True) if d.strip()]
    sinais["paginas_sem_comparacao"] = len(visiveis) - len(comparaveis)
    sinais["texto_oculto"] = saneamento.trechos_ausentes(declarado, visivel)
    sinais["texto_so_em_imagem"] = saneamento.trechos_ausentes("\n".join(comparaveis), declarado)
    ativos, quais_ativos = _descrever(convertido.inventario, conversao.ATIVOS)
    nao_lidos, quais_nao_lidos = _descrever(convertido.inventario, conversao.NAO_LIDOS)
    sinais["itens_ativos_descartados"] = ativos
    sinais["itens_nao_lidos"] = nao_lidos

    ocorrencias = (
        ("caracteres_invisiveis", "CARACTERE_INVISIVEL", RESSALVA, "caracteres removidos: {}"),
        ("texto_oculto", "TEXTO_OCULTO", RESSALVA, "trechos que a página não mostra: {}"),
        (
            "texto_so_em_imagem",
            "TEXTO_SO_EM_IMAGEM",
            RESSALVA,
            "trechos fora da camada: {}",
        ),
        ("paginas_sem_comparacao", "COMPARACAO_NAO_FEITA", INFO, "páginas sem camada de texto: {}"),
        ("itens_ativos_descartados", "ITEM_ATIVO_DESCARTADO", RESSALVA, quais_ativos),
        ("itens_nao_lidos", "ITEM_NAO_LIDO", INFO, quais_nao_lidos),
    )
    return visivel, [
        Motivo(codigo, 2, gravidade, detalhe.format(sinais[sinal]))
        for sinal, codigo, gravidade, detalhe in ocorrencias
        if sinais[sinal]
    ]


def processar(
    dados: bytes,
    *,
    extrator: Extrator | None = None,
    conversor: Conversor | None = None,
    hoje: date | None = None,
) -> dict:
    """Recebe os bytes de um arquivo e devolve o registro tipado com o laudo.

    Sem ``conversor``, só texto puro é aceito: a pipe nunca abre PDF nem imagem no próprio
    processo.
    """
    extrator = extrator or ExtratorPorRegra()
    hoje = hoje or date.today()
    motivos: list[Motivo] = []
    sinais = sinais_vazios()
    documento = {
        "sha256": recepcao.sha256(dados),
        "tipo": "desconhecido",
        "bytes": len(dados),
        "paginas": None,
    }

    def rejeitar(codigo: str, estagio: int, detalhe: str) -> dict:
        motivos.append(Motivo(codigo, estagio, REJEICAO, detalhe))
        return _montar(documento, motivos, sinais, None)

    # 0. Recepção
    if len(dados) > recepcao.LIMITE_BYTES:
        return rejeitar("TAMANHO_EXCEDIDO", 0, f"limite de {recepcao.LIMITE_BYTES} bytes")
    documento["tipo"] = recepcao.identificar_tipo(dados)
    if documento["tipo"] not in recepcao.TIPOS_ACEITOS:
        return rejeitar("TIPO_NAO_ACEITO", 0, "tipo fora da lista aceita")

    # 1. Conversão
    try:
        convertido = _converter(documento["tipo"], dados, conversor)
    except FalhaDeConversao as falha:
        return rejeitar(falha.codigo, 1, falha.detalhe)
    if documento["tipo"] != "texto":
        documento["paginas"] = len(convertido.paginas)

    # 2. Saneamento e sinais
    visivel, encontrados = _sanear(convertido, sinais)
    motivos += encontrados

    # 3. Extração: só o texto visível chega ao extrator
    try:
        registro = extrator.extrair(visivel)
    except FalhaDeExtracao as falha:
        return rejeitar(falha.codigo, 3, falha.detalhe)
    except Exception as erro:
        return rejeitar("EXTRACAO_FALHOU", 3, type(erro).__name__)
    if erros_de_esquema(_montar(documento, [], sinais, registro)):
        return rejeitar("SAIDA_FORA_DO_ESQUEMA", 3, "o extrator devolveu registro inválido")

    # 4. Validação
    if not validacao.parece_curriculo(registro):
        return rejeitar("NAO_E_CURRICULO", 4, "sem nome, experiência nem formação")
    motivos += validacao.coerencia(registro, hoje)
    nao_ancorados = validacao.ancoragem(registro, visivel)
    sinais["valores_nao_ancorados"] = len(nao_ancorados)
    motivos += nao_ancorados

    # 5. Inspeção de todo campo de texto
    marcados, suspeitos = inspecao.inspecionar(registro)
    sinais["campos_suspeitos"] = len(suspeitos)
    motivos += marcados

    # 6. Laudo e entrega
    saida = _montar(documento, motivos, sinais, registro, suspeitos, convertido.versao)
    if erros_de_esquema(saida):
        return rejeitar("SAIDA_FORA_DO_ESQUEMA", 6, "a saída montada não obedece ao esquema")
    return saida
