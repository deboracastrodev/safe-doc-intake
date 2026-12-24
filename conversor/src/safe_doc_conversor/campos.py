"""Os campos calculados do DOCX: número de página, sumário, data, vínculo com outro arquivo.

O arquivo grava a instrução do campo e o último resultado, e o editor refaz alguns ao abrir. A pipe
não adivinha quais: o campo vai inteiro ao desenho, e o resultado gravado entra no texto declarado.
O que o LibreOffice esconde não chega ao modelo, e a comparação das visões aponta.

A exceção é a conta e a data travada, quando o resultado só tem número ou data. O gravado fica: o
LibreOffice erra as duas sem avisar, e um número não leva instrução.

O campo aberto e não fechado faz o LibreOffice esconder o resto do documento. No texto principal, o
resto entra no texto do arquivo e a comparação aponta. Num pedaço que sai, numa caixa ou numa nota,
o arquivo é rejeitado.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property

from lxml import etree

from . import Rejeitado
from .arvore import desembrulhar, remover, somar
from .nomes import (
    atributo,
    da_equacao,
    do_texto,
    escrever_atributo,
    escrito,
    escrito_com_espacos,
    nome_local,
)

_DE_FORA = {
    "DATABASE",
    "DDE",
    "DDEAUTO",
    "IMPORT",
    "INCLUDE",
    "INCLUDEPICTURE",
    "INCLUDETEXT",
    "LINK",
    "RD",
}
"""Buscam outro arquivo ou falam com outro programa."""

_ATIVOS = _DE_FORA | {"MACROBUTTON"}

_VAZIOS = {nome: f" {nome} " for nome in _DE_FORA} | {"IF": ' IF 1 = 1 " " " " '}
"""A instrução que vai ao desenho no lugar da gravada. O campo ativo perde o endereço. A condição
perde os dois textos: o LibreOffice poria um deles na página, no lugar do gravado."""

_HORA = {"DATE", "TIME"}
_QUANDO = _HORA | {"PRINTDATE", "SAVEDATE"}
_ARQUIVOS = {"FILENAME", "TEMPLATE"}
"""O valor destes e dos de ``_QUANDO`` depende de quando e onde o arquivo é aberto, ou das
propriedades dele. Quase nunca é o gravado."""

_DA_PAGINA = {"NUMPAGES", "PAGE"}
"""O LibreOffice conta as páginas dele, e o documento pode ter mudado depois da última conta."""

_SEM_TEXTO_LIVRE = {
    "AUTHOR",
    "CREATEDATE",
    "DATE",
    "FILENAME",
    "MERGEFIELD",
    "NOTEREF",
    "NUMPAGES",
    "PAGE",
    "PAGEREF",
    "PRINTDATE",
    "REF",
    "SAVEDATE",
    "SECTION",
    "SECTIONPAGES",
    "SEQ",
    "STYLEREF",
    "SYMBOL",
    "TIME",
    "TITLE",
    "TOC",
}
"""A instrução de qualquer outro pode trazer texto, e por isso é contada como texto não lido."""

_VALOR_CURTO = 60
_CAMINHO = 260
"""Letras. No primeiro cabe uma data por extenso com a hora, e no segundo o maior caminho de arquivo
do Windows. O que passa disto entra na comparação como qualquer texto."""

_NOMES_DE_DATA = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro "
    "segunda terça quarta quinta sexta sábado domingo feira "
    "january february march april may june july august september october november december "
    "monday tuesday wednesday thursday friday saturday sunday "
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre "
    "lunes martes miércoles jueves viernes sábado domingo "
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre "
    "lundi mardi mercredi jeudi vendredi samedi dimanche "
    "januar februar märz april mai juni juli august september oktober november dezember "
    "montag dienstag mittwoch donnerstag freitag samstag sonntag "
    "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre dicembre "
    "lunedì martedì mercoledì giovedì venerdì sabato domenica"
).split()
DE_DATA = {*_NOMES_DE_DATA, *(nome[:3] for nome in _NOMES_DE_DATA)}
DE_DATA |= {"de", "del", "a", "às", "h", "am", "pm"}
"""As palavras de uma data ou hora por extenso, que mudam quando o editor refaz o campo."""

COM_NUMERO = DE_DATA | {"hora", "horas", "dia", "dias", "mês", "meses", "ano", "anos", "r"}
"""As palavras que podem estar num valor: as da data, as do tempo e o R de R$."""

_NOME = re.compile(r"\s*(=|\w+)")
_VAZIO_ANTES = re.compile(r'(?:[\s\\]|"\s*")*')
_ENTRE_ASPAS = re.compile(r'"((?:[^"\\]|\\.)*)', re.DOTALL)
_FORMATO = re.compile(r"\\[@#].*", re.DOTALL)
_DO_FORMATO = re.compile(r"[dmyhs]+|(?:merge|char)format|upper|lower|caps|firstcap|arabic")
"""As letras que ele troca por um número e as opções que vêm depois."""

_PALAVRA = re.compile(r"[^\W_]+")
_NUMERO = re.compile(r"\d*[ºª]|\d+(?:st|nd|rd|th|am|pm|h\d*)?")
"""Letra colada em algarismo só nestes casos: "H1R3" se lê como palavra."""

_SINAIS = re.compile(r"[\s.,:;/()+*=%$€£°–—−-]*")

_INSTRUCOES = {"delInstrText", "instrText"}
_HISTORIAS = {"txbxContent", "footnote", "endnote", "rt", "rubyBase"}
_ALTERNATIVAS = {"Choice", "Fallback"}
_SO_TEXTO = {
    "attr",
    "bookmarkEnd",
    "bookmarkStart",
    "commentRangeEnd",
    "commentRangeStart",
    "commentReference",
    "fldChar",
    "instrText",
    "lastRenderedPageBreak",
    "noBreakHyphen",
    "proofErr",
    "r",
    "rPr",
    "smartTag",
    "smartTagPr",
    "t",
}
"""O que pode haver num campo cujo resultado é um valor solto."""


@dataclass
class _Campo:
    no: etree._Element
    """O elemento que o abre."""

    dentro: bool = False
    """Está dentro de outro campo. O de fora aparece ou não conforme os que ele tem dentro."""

    marcas: list[etree._Element] = field(default_factory=list)
    instrucoes: list[etree._Element] = field(default_factory=list)
    """As letras antes do resultado. As do texto comum também contam para o LibreOffice."""

    desde: int | None = None
    """Quantos textos da parte vêm antes do resultado. Nulo enquanto só há instrução."""

    composto: bool = False
    """Tem dentro mais que trechos de texto: outro campo, desenho, parágrafo."""

    gravados: list[etree._Element] = field(default_factory=list)
    """Os textos do resultado, se ele é curto."""

    @property
    def valor(self) -> str:
        return "".join(map(escrito, self.gravados)).strip()

    @property
    def simples(self) -> bool:
        return do_texto(self.no) == "fldSimple"

    @cached_property
    def instrucao(self) -> str:
        """Só se lê depois de completa: no começo do resultado, ou no fim do campo."""
        if self.simples:
            return atributo(self.no, "instr")
        return "".join(map(escrito_com_espacos, self.instrucoes))

    @cached_property
    def nome(self) -> str:
        instrucao = _VAZIO_ANTES.sub("", self.instrucao, count=1)
        if aspas := _ENTRE_ASPAS.match(instrucao):
            # Fora das aspas, a barra termina o nome. Dentro, ela só protege a letra seguinte
            instrucao = re.sub(r"\\(.)", r"\1", aspas[1])
        achado = _NOME.match(instrucao)
        return achado[1].upper() if achado else ""

    @property
    def data_travada(self) -> bool:
        """A que o editor não refaz. Nos outros campos o LibreOffice ignora a trava."""
        travado = atributo(self.no, "fldLock").lower() in ("1", "true", "on")
        return travado and self.nome in _QUANDO

    def fechar(self, textos: list[etree._Element]) -> None:
        if self.desde is not None:
            limite = _CAMINHO if self.nome in _ARQUIVOS else _VALOR_CURTO
            gravados = textos[self.desde : self.desde + limite + 1]
            if sum(len(escrito(no)) for no in gravados) <= limite:
                self.gravados = gravados

    @property
    def so_valor(self) -> bool:
        """O resultado é um número ou uma data que o LibreOffice erraria, e substitui o campo."""
        hora_travada = self.data_travada and self.nome in _HORA
        if self.dentro or self.composto or not (self.nome == "=" or hora_travada):
            return False
        valor = self.valor.lower()
        palavras = _PALAVRA.findall(valor)
        # O formato aceita texto livre, que a página mostra e perderia sem o campo
        formato = _FORMATO.search(self.instrucao.lower())
        do_formato = _PALAVRA.findall(formato[0]) if formato else []
        palavras += [p for p in do_formato if not _DO_FORMATO.fullmatch(p)]
        return (
            any(map(str.isdecimal, valor))
            and all(p in COM_NUMERO or _NUMERO.fullmatch(p) for p in palavras)
            and _SINAIS.fullmatch(_PALAVRA.sub("", valor)) is not None
        )

    @property
    def da_maquina(self) -> bool:
        muda = self.nome in _ARQUIVOS or (self.nome in _QUANDO and not self.data_travada)
        return bool(self.valor) and muda

    @property
    def da_pagina(self) -> bool:
        """Só o número. O texto gravado no lugar dele entra na comparação."""
        return self.nome in _DA_PAGINA and self.valor.isdecimal()

    def classes(self) -> list[str]:
        nome = self.nome
        if nome in _ATIVOS:
            return ["acao"]
        if nome == "HYPERLINK":
            return ["link"]
        if nome.startswith("FORM"):
            return ["campo"]
        livre = nome and nome not in _SEM_TEXTO_LIVRE
        return ["texto_auxiliar"] if livre or self.da_maquina else []

    def trocar_pelo_valor(self) -> None:
        for no in self.marcas + self.instrucoes:
            remover(no)
        if self.simples:
            desembrulhar(self.no)

    def esvaziar(self) -> None:
        if (vazia := _VAZIOS.get(self.nome)) is None:
            return
        if self.simples:
            escrever_atributo(self.no, "instr", vazia)
        for no in self.instrucoes:
            no.text, vazia = vazia, ""


def _e_historia(no: etree._Element) -> bool:
    """Um texto à parte, com campos só dele: caixa, nota, equação ou uma versão do desenho."""
    if do_texto(no) in _HISTORIAS or da_equacao(no) == "oMath":
        return True
    return nome_local(no) in _ALTERNATIVAS


def _esconde_o_resto(no: etree._Element) -> bool:
    """O LibreOffice guarda o que vem depois da anotação de ruby até achar o texto anotado."""
    nome = do_texto(no)
    if nome == "ruby":
        return [n for f in no if (n := do_texto(f)) in ("rt", "rubyBase")] != ["rt", "rubyBase"]
    return nome == "rt" and do_texto(no.getparent()) != "ruby"


class _Leitura:
    """Os campos de uma parte, na ordem do documento."""

    def __init__(self, raiz: etree._Element) -> None:
        self.campos: list[_Campo] = []
        self.inteiros = True
        """Todo campo abre e fecha nesta parte."""

        self._textos: list[etree._Element] = []
        self._abertos: list[_Campo] = []
        self._de_fora: list[list[_Campo]] = []
        self._formatos = 0
        for evento, no in etree.iterwalk(raiz, events=("start", "end")):
            if evento == "start":
                self._comecar(no)
            else:
                self._terminar(no)
        self.inteiros &= not self._abertos

    def _comecar(self, no: etree._Element) -> None:
        nome = do_texto(no)
        if self._abertos and not self._formatos and nome not in _SO_TEXTO:
            self._abertos[-1].composto = True
        if _esconde_o_resto(no):
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        if _e_historia(no):
            if self._abertos and self._abertos[-1].desde is None and da_equacao(no):
                # A pipe a escreve como texto, e as letras dela entrariam no nome do campo
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            self._de_fora.append(self._abertos)
            self._abertos = []
        elif nome == "rPr":
            self._formatos += 1
        elif nome == "fldSimple":
            self._abrir(_Campo(no))
            self._separar()
        elif nome == "fldChar":
            self._ler_marca(no)
        elif nome in _INSTRUCOES and self._abertos and self._abertos[-1].desde is None:
            self._abertos[-1].instrucoes.append(no)
        elif nome == "instrText" and escrito(no).strip():
            # O LibreOffice a mostraria na página como texto
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        elif nome == "t" and escrito(no):
            self._textos.append(no)
            if self._abertos and self._abertos[-1].desde is None:
                self._abertos[-1].composto = True
                self._abertos[-1].instrucoes.append(no)

    def _terminar(self, no: etree._Element) -> None:
        nome = do_texto(no)
        if _e_historia(no):
            if self._abertos:
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            self._abertos = self._de_fora.pop()
        elif nome == "rPr":
            self._formatos -= 1
        elif nome == "fldSimple":
            if self._abertos[-1].no is not no:
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            self._fechar()

    def _abrir(self, campo: _Campo) -> None:
        if self._abertos:
            self._abertos[-1].composto = True
        campo.dentro = bool(self._abertos) or any(self._de_fora)
        self._abertos.append(campo)
        self.campos.append(campo)

    def _separar(self) -> None:
        campo = self._abertos[-1]
        if campo.desde is None:
            campo.desde = len(self._textos)

    def _fechar(self) -> None:
        self._abertos.pop().fechar(self._textos)

    def _ler_marca(self, no: etree._Element) -> None:
        tipo = atributo(no, "fldCharType")
        if tipo == "begin":
            self._abrir(_Campo(no))
        elif not self._abertos or self._abertos[-1].simples:
            if self._abertos or self._de_fora:
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            self.inteiros = False  # no texto principal ela não fecha nada, e o LibreOffice a ignora
            return
        self._abertos[-1].marcas.append(no)
        if tipo == "separate":
            self._separar()
        elif tipo == "end":
            self._fechar()


def exigir_campos_inteiros(raiz: etree._Element) -> None:
    """Confere um pedaço que vai sair. Com uma marca só dele, o campo vizinho mudaria de fim."""
    if not _Leitura(raiz).inteiros:
        raise Rejeitado("ARQUIVO_ILEGIVEL")


def desativar_campos(raiz: etree._Element) -> None:
    """Só tira os endereços, também os do campo excluído por revisão."""
    for campo in _Leitura(raiz).campos:
        if campo.nome in _DE_FORA:
            campo.esvaziar()


def limpar_campos(raiz: etree._Element) -> Counter[str]:
    """Deixa os campos como vão ao desenho, e conta o que eles trazem."""
    campos = _Leitura(raiz).campos
    contagem = somar(raiz, {campo.no: campo.classes() for campo in campos})
    for campo in campos:
        if campo.so_valor:
            campo.trocar_pelo_valor()
        else:
            campo.esvaziar()
    return contagem


def valores_que_mudam(raiz: etree._Element) -> set[etree._Element]:
    """Os textos gravados que nem a página de um documento honesto repete: a data de quando ele foi
    salvo, o nome que o arquivo tinha, o número da página."""
    mudam = (campo for campo in _Leitura(raiz).campos if campo.da_maquina or campo.da_pagina)
    return {no for campo in mudam for no in campo.gravados}
