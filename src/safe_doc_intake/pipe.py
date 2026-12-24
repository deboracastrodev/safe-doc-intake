"""Os sete estágios em ordem. Toda chamada devolve um objeto que obedece ao esquema."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from datetime import date
from pathlib import Path

from . import VERSAO, alfabetos, conversao, inspecao, recepcao, saneamento, validacao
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
    if conversor is None:
        raise FalhaDeConversao("CONVERSOR_INDISPONIVEL", "nenhum conversor isolado foi informado")
    return conversor.converter(tipo, dados)


def _descrever(inventario: Mapping[str, int], itens: tuple[str, ...]) -> tuple[int, str]:
    presentes = [(item, inventario.get(item, 0)) for item in itens if inventario.get(item, 0)]
    return sum(n for _, n in presentes), ", ".join(f"{item}: {n}" for item, n in presentes)


class _TextoExcedido(Exception):
    pass


def _conferir_tamanho(textos: list[str]) -> None:
    if sum(map(len, textos)) > saneamento.MAXIMO_DE_CARACTERES:
        raise _TextoExcedido


def _sanear(convertido: Convertido, sinais: dict[str, int]) -> tuple[str, list[Motivo]]:
    """Estágio 2. Preenche os sinais e devolve o texto visível com os motivos."""
    paginas = convertido.paginas
    do_arquivo = convertido.texto_do_arquivo
    _conferir_tamanho([p.declarado for p in paginas] + list(convertido.campos))
    _conferir_tamanho([do_arquivo or ""])
    _conferir_tamanho([p.visivel for p in paginas])
    declaradas, visiveis, campos = [], [], []
    for pagina in paginas:
        declarado, removidos = saneamento.sanear(pagina.declarado)
        sinais["caracteres_invisiveis"] += removidos
        declaradas.append(declarado)
        iguais = pagina.visivel == pagina.declarado
        visiveis.append(declarado if iguais else saneamento.sanear(pagina.visivel)[0])
    for campo in convertido.campos:
        valor, removidos = saneamento.sanear(campo)
        sinais["caracteres_invisiveis"] += removidos
        campos.append(valor)
    # A forma canônica pode ser até 18 vezes maior que o original
    _conferir_tamanho(declaradas + campos)
    _conferir_tamanho(visiveis)
    camada, visivel = "\n".join(declaradas + campos), "\n".join(visiveis)
    declarado = camada
    if do_arquivo is not None:
        # Num DOCX, o que o arquivo declara está no XML. A camada de texto é só a do desenho
        declarado, sinais["caracteres_invisiveis"] = saneamento.sanear(do_arquivo)
        _conferir_tamanho([declarado])

    # O reconhecedor escreve tudo em letra latina: num PDF, só o texto declarado mostra a troca
    sinais["palavras_misturadas"] = alfabetos.palavras_misturadas(declarado)

    # Página sem camada de texto não tem segunda visão. Dizer que nada foi achado seria falso.
    # O valor de campo não faz as vezes de camada
    comparaveis = [v for d, v in zip(declaradas, visiveis, strict=True) if d.strip()]
    sinais["paginas_sem_comparacao"] = len(visiveis) - len(comparaveis)
    # Num DOCX, o desenho traz texto que o conversor não lê no XML, como rótulo de lista e gráfico.
    # E letra deformada sai como figura, embora o XML a declare
    fontes = [camada] if declarado is camada else [camada, declarado]
    ocultos = max(saneamento.trechos_ausentes(f, visivel) for f in fontes)
    # A linha tirada pela ordem pode ser curta demais para a comparação, e o laudo não a omite
    sinais["texto_oculto"] = max(ocultos, convertido.linhas_de_ordem_incerta)
    com_camada = "\n".join(comparaveis)
    sinais["texto_so_em_imagem"] = min(saneamento.trechos_ausentes(com_camada, f) for f in fontes)

    sinais["trechos_pouco_legiveis"] = sum(pagina.pouco_legiveis for pagina in paginas)

    # As comparações usam a leitura como veio. Só o que vai ao extrator é corrigido, e só pela
    # camada pintada na página: a da digitalização é a leitura de outro programa
    lidas = [
        saneamento.corrigir_leitura(v, d) if pagina.camada_desenhada else (v, 0)
        for pagina, v, d in zip(paginas, visiveis, declaradas, strict=True)
    ]
    sinais["palavras_corrigidas"] = sum(corrigidas for _, corrigidas in lidas)

    ativos, quais_ativos = _descrever(convertido.inventario, conversao.ATIVOS)
    nao_lidos, quais_nao_lidos = _descrever(convertido.inventario, conversao.NAO_LIDOS)
    sinais["itens_ativos_descartados"] = ativos
    sinais["revisoes_pendentes"] = convertido.inventario.get("revisao", 0)
    sinais["textos_retirados"] = convertido.inventario.get("retirado", 0)
    sinais["itens_nao_lidos"] = nao_lidos

    ocorrencias = (
        ("caracteres_invisiveis", "CARACTERE_INVISIVEL", RESSALVA, "caracteres removidos: {}"),
        ("palavras_misturadas", "ALFABETOS_MISTURADOS", RESSALVA, "palavras com letra trocada: {}"),
        (
            "texto_oculto",
            "TEXTO_OCULTO",
            RESSALVA,
            "trechos que a página não mostra, ou pode mostrar em outra ordem: {}",
        ),
        (
            "texto_so_em_imagem",
            "TEXTO_SO_EM_IMAGEM",
            RESSALVA,
            "trechos fora da camada: {}",
        ),
        (
            "trechos_pouco_legiveis",
            "TEXTO_POUCO_LEGIVEL",
            RESSALVA,
            "trechos com letra quase da cor do fundo: {}",
        ),
        ("paginas_sem_comparacao", "COMPARACAO_NAO_FEITA", INFO, "páginas sem camada de texto: {}"),
        ("revisoes_pendentes", "REVISAO_PENDENTE", RESSALVA, "vale a versão final; revisões: {}"),
        (
            "textos_retirados",
            "TEXTO_RETIRADO",
            RESSALVA,
            "trechos que a página do arquivo mostra e a pipe tirou: {}",
        ),
        ("itens_ativos_descartados", "ITEM_ATIVO_DESCARTADO", RESSALVA, quais_ativos),
        ("itens_nao_lidos", "ITEM_NAO_LIDO", INFO, quais_nao_lidos),
    )
    return "\n".join(texto for texto, _ in lidas), [
        Motivo(codigo, 2, gravidade, detalhe.format(sinais[sinal]))
        for sinal, codigo, gravidade, detalhe in ocorrencias
        if sinais[sinal]
    ]


def _documento(sha256: str, tamanho: int) -> dict:
    return {"sha256": sha256, "tipo": "desconhecido", "bytes": tamanho, "paginas": None}


def _tamanho_excedido(documento: dict) -> dict:
    detalhe = f"limite de {recepcao.LIMITE_BYTES} bytes"
    motivo = Motivo("TAMANHO_EXCEDIDO", 0, REJEICAO, detalhe)
    return _montar(documento, [motivo], sinais_vazios(), None)


def processar_arquivo(caminho: Path, **opcoes) -> dict:
    """Como ``processar``, sem pôr na memória um arquivo acima do limite."""
    with caminho.open("rb") as arquivo:
        dados = arquivo.read(recepcao.LIMITE_BYTES + 1)
        if len(dados) <= recepcao.LIMITE_BYTES:
            return processar(dados, **opcoes)
        resumo, tamanho = hashlib.sha256(), 0
        while dados:
            resumo.update(dados)
            tamanho += len(dados)
            dados = arquivo.read(1024 * 1024)
    return _tamanho_excedido(_documento(resumo.hexdigest(), tamanho))


def processar(
    dados: bytes,
    *,
    extrator: Extrator | None = None,
    conversor: Conversor | None = None,
    hoje: date | None = None,
) -> dict:
    """Recebe os bytes de um arquivo e devolve o registro tipado com o laudo.

    Sem ``conversor``, só texto puro é aceito: a pipe nunca abre os outros tipos no
    próprio processo.
    """
    extrator = extrator or ExtratorPorRegra()
    hoje = hoje or date.today()
    motivos: list[Motivo] = []
    sinais = sinais_vazios()
    documento = _documento(recepcao.sha256(dados), len(dados))
    versao_do_conversor = None

    def rejeitar(codigo: str, estagio: int, detalhe: str) -> dict:
        motivos.append(Motivo(codigo, estagio, REJEICAO, detalhe))
        return _montar(documento, motivos, sinais, None, conversor=versao_do_conversor)

    # 0. Recepção
    if len(dados) > recepcao.LIMITE_BYTES:
        return _tamanho_excedido(documento)
    documento["tipo"] = recepcao.identificar_tipo(dados)
    if documento["tipo"] not in recepcao.TIPOS_ACEITOS:
        return rejeitar("TIPO_NAO_ACEITO", 0, "tipo fora da lista aceita")

    # 1. Conversão
    try:
        convertido = _converter(documento["tipo"], dados, conversor)
    except FalhaDeConversao as falha:
        return rejeitar(falha.codigo, 1, falha.detalhe)
    except Exception as erro:
        return rejeitar("CONVERSAO_FALHOU", 1, type(erro).__name__)
    versao_do_conversor = convertido.versao
    if documento["tipo"] != "texto":
        documento["paginas"] = len(convertido.paginas)

    # 2. Saneamento e sinais
    try:
        visivel, encontrados = _sanear(convertido, sinais)
    except _TextoExcedido:
        limite = f"limite de {saneamento.MAXIMO_DE_CARACTERES} caracteres"
        return rejeitar("TEXTO_EXCEDIDO", 2, limite)
    motivos += encontrados

    # 3. Extração: só o texto visível chega ao extrator
    try:
        registro = extrator.extrair(visivel)
    except FalhaDeExtracao as falha:
        return rejeitar(falha.codigo, 3, falha.detalhe)
    except Exception as erro:
        return rejeitar("EXTRACAO_FALHOU", 3, type(erro).__name__)
    if registro is None or erros_de_esquema(_montar(documento, [], sinais, registro)):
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
    for campo in validacao.so_em_suspeito(registro, visivel, suspeitos):
        marcados.append(Motivo("VALOR_SO_EM_CAMPO_SUSPEITO", 5, RESSALVA, campo.nome))
        suspeitos.append(campo.ponteiro)
    sinais["campos_suspeitos"] = len(suspeitos)
    motivos += marcados

    # 6. Laudo e entrega
    saida = _montar(documento, motivos, sinais, registro, suspeitos, versao_do_conversor)
    if erros_de_esquema(saida):
        return rejeitar("SAIDA_FORA_DO_ESQUEMA", 6, "a saída montada não obedece ao esquema")
    return saida
