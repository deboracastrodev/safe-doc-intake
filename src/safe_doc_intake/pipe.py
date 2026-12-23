"""Os sete estágios em ordem. Toda chamada devolve um objeto que obedece ao esquema."""

from __future__ import annotations

from datetime import date

from . import VERSAO, conversao, inspecao, recepcao, saneamento, validacao
from .contrato import (
    REJEICAO,
    RESSALVA,
    VERSAO_DO_ESQUEMA,
    Motivo,
    erros_de_esquema,
    sinais_vazios,
    veredito_de,
)
from .extracao import Extrator, ExtratorPorRegra, FalhaDeExtracao


def _montar(
    documento: dict,
    motivos: list[Motivo],
    sinais: dict,
    registro: dict | None,
    suspeitos: list[str] | None = None,
) -> dict:
    veredito = veredito_de(motivos)
    rejeitado = veredito == "rejeitado"
    return {
        "versoes": {"esquema": VERSAO_DO_ESQUEMA, "pipe": VERSAO},
        "documento": documento,
        "veredito": veredito,
        "motivos": [m.como_dict() for m in motivos],
        "sinais": sinais,
        "registro": None if rejeitado else registro,
        "campos_suspeitos": [] if rejeitado else suspeitos or [],
    }


def processar(dados: bytes, *, extrator: Extrator | None = None, hoje: date | None = None) -> dict:
    """Recebe os bytes de um arquivo e devolve o registro tipado com o laudo."""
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
        convertido = conversao.converter(documento["tipo"], dados)
    except conversao.TipoAindaNaoSuportado:
        return rejeitar("TIPO_AINDA_NAO_SUPORTADO", 1, "conversor deste tipo ainda não existe")
    documento["paginas"] = convertido.paginas

    # 2. Saneamento e sinais
    declarado, removidos = saneamento.sanear(convertido.texto_declarado)
    visivel, _ = saneamento.sanear(convertido.texto_visivel)
    sinais["caracteres_invisiveis"] = removidos
    sinais["texto_oculto"] = saneamento.texto_oculto(declarado, visivel)
    sinais["itens_ativos_descartados"] = len(convertido.itens_ativos)
    if removidos:
        motivos.append(
            Motivo("CARACTERE_INVISIVEL", 2, RESSALVA, f"{removidos} caracteres removidos")
        )
    if sinais["texto_oculto"]:
        motivos.append(
            Motivo("TEXTO_OCULTO", 2, RESSALVA, f"{sinais['texto_oculto']} linhas fora da visão")
        )
    if convertido.itens_ativos:
        motivos.append(
            Motivo("ITEM_ATIVO_DESCARTADO", 2, RESSALVA, f"{len(convertido.itens_ativos)} itens")
        )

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
    saida = _montar(documento, motivos, sinais, registro, suspeitos)
    if erros_de_esquema(saida):
        return rejeitar("SAIDA_FORA_DO_ESQUEMA", 6, "a saída montada não obedece ao esquema")
    return saida
