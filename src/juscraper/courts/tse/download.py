"""Endereços, pedidos e leitura das respostas das rotas abertas do TSE.

O portal de jurisprudência (``jurisprudencia.tse.jus.br``) fala com dois
serviços. O de pesquisa (``sjur-pesquisa-api``) exige um token de captcha na
busca, mas entrega sem ele os catálogos do formulário. O de documentos
(``sjur-servicos``) entrega o PDF do inteiro teor pelo código da decisão.

O portal dos TREs (``jurisprudencia-tres.tse.jus.br``) usa os mesmos serviços.
No de pesquisa, o primeiro segmento do caminho escolhe o tribunal: ``tse``,
``tre-<uf>`` ou ``tres`` (os 27 TREs juntos); a busca pede o mesmo captcha. O
de documentos não tem esse segmento: o código de uma decisão de TRE baixa
pela mesma rota. Sondas de 16/11/2026.

A busca pede um token do hCaptcha invisível do portal, de uso único: cada
página leva um token novo, gerado no Chrome da máquina (ver
:mod:`juscraper.courts.tse.navegador`). Na busca, só ``tse`` e ``tres``
respondem; o caminho de um TRE (``tre-sp``) devolve HTTP 403, e o TRE se
filtra pelo campo ``siglaTribunalJE`` dentro de ``tres``. Sondas de 22/12/2026.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.core.corpo_json import exigir_json
from juscraper.core.download import RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from juscraper.core.exceptions import (
    BuscaRecusadaError,
    CaptchaEsgotadoError,
    InvalidJSONResponseError,
    RetryExhaustedError,
    _RecriaSemInit,
)
from juscraper.core.failures import MOTIVO_LIMITE_DE_REQUISICOES, EntradaInvalidaError, ErroComMotivo
from juscraper.core.http import RequestFn, RequestPolicy, espera_apos_o_status
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.pagination import Contagem, RespostaJson, Retomada, baixar_paginas_pedidas
from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.pagination.repasse import Repasse

from .parse import cjsg_tabela

# As constantes que o schema também usa (tribunais, tipos de decisão) ficam nele, que não importa este módulo.
from .schemas import TIPOS_DECISAO_DO_PORTAL, InputCJSGTSE

PESQUISA_API = "https://sjur-pesquisa-api.tse.jus.br"
PESQUISA_ROTA = "sjur-pesquisa-backend/rest/public/pesquisa"
INTEIRO_TEOR_URL = "https://sjur-servicos.tse.jus.br/sjur-servicos/rest/download/pdf"

CATALOGOS = ("classes", "relatorias", "eleicoes", "normas")
"""Sub-rotas da pesquisa que devolvem um catálogo do formulário (:func:`catalogo_url`)."""

PORTAL = "https://jurisprudencia.tse.jus.br"
"""Endereço do portal, de onde a busca parte e onde o Chrome gera o token."""

# A API confere a origem do pedido, como o navegador a manda.
CABECALHOS_DA_BUSCA = {"Origin": PORTAL, "Referer": f"{PORTAL}/", "Accept": "application/json, text/plain, */*"}

# A API entrega só os primeiros 10.000 resultados de uma busca: a página que
# passa deles volta HTTP 200 com "Limite de paginação" e sem itens (22/12/2026).
MAX_RESULTADOS = 10_000

# Os campos em que o formulário procura a pesquisa (22/12/2026), em ordem alfabética.
CAMPOS_DA_BUSCA = (
    "anexos.nomeAnexo", "anexos.numeroPagina", "argumentosSelecao.argumentoSelecao", "argumentosSelecao.textoNota",
    "assuntos.nomeAssunto", "casos.nomeCaso", "catalogos.codigoTema", "catalogos.nomeTema",
    "decisoesOutrosTribunais.descricaoFontePublicacao", "decisoesOutrosTribunais.descricaoTipoProcesso",
    "decisoesOutrosTribunais.numeroProcesso", "decisoesOutrosTribunais.numeroPublicacao",
    "decisoesOutrosTribunais.siglaOrgaoProlator", "decisoesOutrosTribunais.textoObservacao",
    "decisoesRelacionadasOutrosTribunais.siglaOrgaoProlator",
    "decisoesRelacionadasOutrosTribunais.siglaTipoProcesso", "decisoesRelacionadasOutrosTribunais.siglaUF",
    "descricaoClasse", "descricaoTipoDecisao", "doutrinas.descricaoCompleta", "doutrinas.nomeAutor",
    "doutrinas.textoObra", "etiquetas.etiqueta", "indexacoes.nomeCategoriaAnalise", "indexacoes.nomeMinistro",
    "indexacoes.siglaCategoriaAnalise", "indexacoes.textoSentencaIndexacao", "indexacoes.tipoVoto",
    "naturezaDocumento", "nomeMunicipio", "nomeTipoProcesso", "numeroDecisao", "numeroProcesso", "numeroUnico",
    "numeroUnicoFormatado", "origemDecisao", "partes.advogados.nmeroOAB", "partes.advogados.nomeAdvogado",
    "partes.advogados.siglaUF", "partes.nomeParte", "partes.tipoParte", "precedentes.autoridadeRelator",
    "precedentes.descricaoTipoDecisao", "precedentes.nomeMinistroRelator",
    "precedentes.nomeMinistroRelatorDesignado", "precedentes.nomeMinistroRevisor", "precedentes.numeroDecisao",
    "precedentes.numeroProcesso", "precedentes.siglaClasse", "precedentes.siglaTipoDecisao",
    "precedentes.siglaTipoProcesso", "precedentes.siglaTribunaJE", "precedentes.siglaUF",
    "precedentes.textoObservacao", "precedentes.tipoPrecedente", "publicacoes.nomeFontePublicacao",
    "publicacoes.numeroPagina", "publicacoes.numeroPublicacao", "publicacoes.numeroVolume",
    "publicacoes.siglaFontePublicacao", "referenciasLegislativas.dispositivos.dispositivo",
    "referenciasLegislativas.legislacao", "referenciasLegislativas.normas.norma",
    "referenciasLegislativas.normas.sigla", "referenciasLegislativas.normas.tipo",
    "referenciasLegislativas.textoNota", "relatores.autoridade", "relatores.competencia",
    "relatores.descricaoCompleta", "relatores.nome", "selecionada", "siglaClasse", "siglaTipoProcesso",
    "siglaTribunalJE", "sumulas.descricaoEnunciado", "sumulas.nomeAmbitoLegislacao", "sumulas.nomeOrgaoProlator",
    "sumulas.siglaOrgaoProlator", "sumulasFalta.descricaoEnunciado", "sumulasFalta.nomeAmbitoLegislacao",
    "sumulasFalta.nomeOrgaoProlator", "sumulasFalta.siglaOrgaoProlator", "textoDecisao", "textoDoutrinaLegado",
    "textoEmenta", "textoIndexacaoLegado", "textoIndexacaoLegadoValido", "textoObservacaoGeral",
    "textoObservacaoLegado", "textoObservacaoLegadoValido", "textoVotoVencidoLegado", "textoVotoVistaLegado",
    "tipoDecisaoColegiado", "tipoImportanciaJurisprudencial", "vides.autoridadeRelator",
    "vides.descricaoTipoDecisao", "vides.nomeMinistroRelator", "vides.nomeMinistroRelatorDesignado",
    "vides.nomeMinistroRevisor", "vides.numeroDecisao", "vides.numeroProcesso", "vides.siglaClasse",
    "vides.siglaTipoDecisao", "vides.siglaTipoProcesso", "vides.siglaTribunalJE", "vides.siglaUF",
    "vides.textoNotaVide", "vides.tipoNotaVide",
)
# O campo que a caixa "Incluir inteiro teor" soma aos de cima.
CAMPO_INTEIRO_TEOR = "inteiroTeor"

# O texto com que a API recusa o token ausente, inválido ou já usado.
FALHA_ANTIRROBO = "Falha na verificação antirrobô"

# Tokens tentados numa página antes de desistir: o hCaptcha às vezes nega um token só.
TOKENS_POR_PAGINA = 2
# Passadas extras da busca inteira. A API desempata a cada pedido as decisões da mesma data: em 23/12/2026,
# "propaganda antecipada" julgada em 2024 (68 decisões, páginas de 10) trouxe 67 distintas numa passada, com
# uma repetida; a segunda passada trouxe a que faltava, mas noutra coleta nem três passadas a trouxeram. Como no
# TJBA, duas passadas seguidas sem decisão nova encerram o repasse antes do máximo.
REPASSADAS = 4

# Sem o corpo ``[]`` a rota responde HTTP 500.
CATALOGO_BODY: list[Any] = []

# Segundos entre dois pedidos de inteiro teor: o serviço aceitou pedidos a cada
# 10 s e recusou a 5 s com "Excesso de requisições".
INTERVALO_INTEIRO_TEOR = 10.0

EXCESSO_DE_REQUISICOES = "Excesso de requisições"


class _ErroDaDecisao(_RecriaSemInit, ErroComMotivo):
    """Base dos erros do pedido de inteiro teor: guarda o código e prefixa a mensagem com ele.

    ``motivo`` é o valor de :data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`
    da linha em ``baixar_inteiros_teores``.

    Attributes:
        codigo_decisao: Código pedido.
    """

    def __init__(self, codigo_decisao: str, mensagem: str) -> None:
        """Guarda o código e prefixa a mensagem com ele."""
        self.codigo_decisao = codigo_decisao
        super().__init__(f"Decisão {codigo_decisao}: {mensagem}")


class InteiroTeorIndisponivelError(_ErroDaDecisao, RespostaSemPdfError):
    """O serviço respondeu, mas não entregou o PDF do inteiro teor; nada é gravado (``nao_pdf``)."""


class LimiteDeRequisicoesError(_ErroDaDecisao):
    """O serviço recusou o pedido com "Excesso de requisições"; basta esperar e pedir de novo.

    Não é resposta sem PDF (:class:`InteiroTeorIndisponivelError`): é recusa
    passageira, com motivo próprio (``limite_de_requisicoes``).
    """

    motivo = MOTIVO_LIMITE_DE_REQUISICOES


class CodigoInvalidoError(EntradaInvalidaError):
    """``codigo_decisao`` não é inteiro nem texto só de dígitos; nada é pedido.

    Herda de ``ValueError`` porque é erro de argumento em ``baixar_inteiro_teor``;
    ``baixar_inteiros_teores`` o converte em linha de falha.
    """


class VerificacaoAntirroboError(CaptchaEsgotadoError):
    """A API do TSE recusou o token do hCaptcha em todas as tentativas de uma página."""


class ServidorDaBuscaError(RetryExhaustedError):
    """A API do TSE respondeu com erro (429, 5xx) em todas as tentativas de uma página, cada uma com token novo.

    É :class:`~juscraper.core.exceptions.RetryExhaustedError`, com o motivo
    ``retry_esgotado_<status>``; a mensagem diz que a falha foi do servidor, e
    não da verificação antirrobô.
    """

    def __init__(self, status_code: int, attempts: int, pagina: int) -> None:
        """Guarda o último status e as tentativas, como o pai, e escreve a mensagem da página."""
        super().__init__(status_code, attempts)
        mensagem = (
            f"TSE cjsg: o servidor da busca respondeu HTTP {status_code} nas {attempts} tentativas da página "
            f"{pagina}, cada uma com um token novo. A falha é do servidor, não do token: espere alguns minutos e "
            "tente de novo."
        )
        self.args = (mensagem,)


def busca_url(tribunal: str) -> str:
    """URL da busca de ``tribunal``: a do TSE ou a dos TREs, onde um TRE se filtra pela sigla."""
    return f"{PESQUISA_API}/{'tse' if tribunal == 'tse' else 'tres'}/{PESQUISA_ROTA}"


def consulta_elasticsearch(inp: InputCJSGTSE) -> dict[str, Any]:
    """A consulta que o portal monta com os filtros de ``inp``, as datas já em ``dd/mm/aaaa``.

    Cada intervalo de data vai numa cláusula própria do ``must``, como o
    formulário o manda; os dois juntos se somam (E).
    """
    campos = [*CAMPOS_DA_BUSCA, CAMPO_INTEIRO_TEOR] if inp.buscar_em == "inteiro_teor" else list(CAMPOS_DA_BUSCA)
    must: list[dict[str, Any]] = [
        {"query_string": {"query": inp.pesquisa, "default_operator": "AND", "fields": campos}},
        {"terms": {"descricaoTipoDecisao.keyword": list(inp.tipo_decisao or TIPOS_DECISAO_DO_PORTAL)}},
    ]
    for campo, inicio, fim in (
        ("dataDecisao", inp.data_julgamento_inicio, inp.data_julgamento_fim),
        ("publicacoes.dataPublicacao", inp.data_publicacao_inicio, inp.data_publicacao_fim),
    ):
        faixa = {chave: data for chave, data in (("gte", inicio), ("lte", fim)) if data}
        if faixa:
            must.append({"bool": {"should": [{"range": {campo: faixa}}]}})
    filtro = [{"terms": {"siglaTribunalJE.keyword": [inp.tribunal.upper()]}}] if inp.tribunal.startswith("tre-") else []
    return {"bool": {"must": must, "filter": filtro, "must_not": [], "should": []}}


def build_cjsg_payload(inp: InputCJSGTSE, pagina: int, token: str) -> dict[str, Any]:
    """O corpo JSON da busca, com ``pagina`` 0-based como a API a recebe e o ``token`` do hCaptcha.

    O campo ``tribunais`` vai como o portal o manda, mas a API o ignora: o
    tribunal sai do caminho da URL e do filtro de :func:`consulta_elasticsearch`.
    Compartilhado com o script de captura offline.
    """
    return {
        "refinaTermos": [],
        "refinaData": [],
        "termoPesquisa": json.dumps(consulta_elasticsearch(inp), ensure_ascii=False),
        "pagina": pagina,
        "tamanho": inp.tamanho_pagina,
        "tribunais": ["tse"] if inp.tribunal == "tse" else ["tre-*"],
        "captchaToken": token,
        "ordenacao": "dj_desc",
        "refinamento": [],
    }


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("totalRegistros",), ("content",), "codigoDecisao")


@dataclass(frozen=True)
class TentativasDaBusca:
    """Como a busca tenta de novo uma página: cada tentativa leva um token novo.

    Attributes:
        gerar_token: Devolve um token novo do hCaptcha a cada chamada.
        politica: O perfil HTTP ``cjsg`` do raspador. Depois de status retentável
            ou corpo sem JSON, a página é pedida de novo com o ``max_retries``,
            o backoff e o teto do ``Retry-After`` dele, mas no laço da página,
            e não na camada HTTP, que repetiria o token.
    """

    gerar_token: Callable[[], str]
    politica: RequestPolicy


def cjsg_download(
    inp: InputCJSGTSE,
    *,
    request_fn: RequestFn,
    tentativas: TentativasDaBusca,
    sleep_time: float,
    retomada: Retomada | None = None,
) -> list[dict]:
    """Baixa as decisões da busca de jurisprudência do TSE ou dos TREs.

    Args:
        inp: Entrada validada de ``cjsg``, com as datas já em ``dd/mm/aaaa``.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``; aqui, uma tentativa por pedido.
        tentativas: O gerador de tokens do hCaptcha e o perfil ``cjsg``, que regem as tentativas de cada página.
        sleep_time: Intervalo mínimo, em segundos, entre dois pedidos à API; a geração do token abate dele.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.

    Raises:
        ValueError: Página pedida além dos primeiros 10.000 resultados, antes do pedido.
        VerificacaoAntirroboError: A API recusou o token em todas as tentativas de uma página.
        ServidorDaBuscaError: A API respondeu com status retentável (429, 5xx) em todas as tentativas de uma página.
        InvalidJSONResponseError: A API respondeu sem JSON em todas as tentativas de uma página.
        BuscaRecusadaError: A API respondeu com outra mensagem no lugar dos resultados.

    Returns:
        As decisões do JSON da API, na ordem das páginas.
    """
    busca = _BuscaComToken(inp, busca_url(inp.tribunal), request_fn, tentativas, sleep_time=sleep_time)

    def _contagem(data: dict) -> Contagem:
        return _RESPOSTA.contagem(data, resultados_por_pagina=inp.tamanho_pagina, tribunal="TSE")

    pages = baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        busca.pagina,
        _contagem,
        OpcoesDoLaco[dict](
            tribunal="TSE",
            ler_parcial=lambda baixadas: cjsg_tabela(_registros(baixadas)),
            sleep_time=0,
            intervalo=busca.intervalo,
            teto=MAX_RESULTADOS // inp.tamanho_pagina,
            itens_da_pagina=_RESPOSTA.itens_da_pagina,
            itens="decisões",
            retomada=retomada,
            repasse=Repasse(REPASSADAS, _RESPOSTA.lista),
        ),
    )
    return _registros(pages)


@dataclass
class _BuscaComToken:
    """Os pedidos de cada página da busca, um token novo do hCaptcha em cada um.

    O token sai antes da espera do intervalo, que só cerca o pedido: o tempo
    do hCaptcha (até 2 s) abate da pausa entre as páginas, em vez de somar a ela.
    Cada pedido vai uma vez só, e a falha do servidor (status retentável, corpo
    sem JSON) é repetida aqui, com outro token: o servidor pode gastar o token e
    responder erro, e a repetição da camada HTTP levaria o mesmo token.
    """

    inp: InputCJSGTSE
    url: str
    request_fn: RequestFn
    tentativas: TentativasDaBusca
    sleep_time: float
    intervalo: IntervaloEntrePedidos = field(default_factory=IntervaloEntrePedidos)
    # As respostas cruas do último pedido (``on_response``), para ler o ``Retry-After``.
    _respostas: list[requests.Response] = field(default_factory=list)

    def pagina(self, pagina: int) -> dict:
        """O JSON da ``pagina`` (1-based), com as tentativas da verificação antirrobô e do servidor."""
        recusas = falhas = 0
        espera = self.sleep_time
        while True:
            # Depois de falha do servidor, a espera pode passar da validade do token: ele sai depois dela.
            token = None if falhas else self.tentativas.gerar_token()
            with self.intervalo.pedido(espera):
                try:
                    resp = self._pedir(pagina, token or self.tentativas.gerar_token())
                except (RetryExhaustedError, InvalidJSONResponseError) as exc:
                    falhas += 1
                    espera = max(self.sleep_time, self._espera_da_falha(exc, falhas, pagina))
                    continue
            dados = exigir_json(resp, dict)
            mensagem = dados.get("mensagem")
            if not mensagem:
                return dados
            recusas += 1
            self._conferir_recusa(mensagem, recusas, pagina)
            espera = self.sleep_time

    def _pedir(self, pagina: int, token: str) -> requests.Response:
        """Um pedido só, mesmo que a ``politica`` peça mais: a nova tentativa levaria o mesmo token."""
        self._respostas.clear()
        return self.request_fn(
            "POST",
            self.url,
            json=build_cjsg_payload(self.inp, pagina - 1, token),
            headers=CABECALHOS_DA_BUSCA,
            perfil="cjsg",
            max_retries=1,
            on_response=self._respostas.append,
        )

    def _espera_da_falha(self, falha: Exception, falhas: int, pagina: int) -> float:
        """Os segundos antes da tentativa seguinte; na última, relança a ``falha`` com as tentativas da página."""
        if falhas == self.tentativas.politica.max_retries:
            if isinstance(falha, RetryExhaustedError) and falha.status_code is not None:
                raise ServidorDaBuscaError(falha.status_code, falhas, pagina) from falha
            raise falha
        if isinstance(falha, RetryExhaustedError) and self._respostas:
            return espera_apos_o_status(self._respostas[-1], falhas, self.tentativas.politica)
        return self.tentativas.politica.espera(falhas)

    def _conferir_recusa(self, mensagem: str, recusas: int, pagina: int) -> None:
        """Deixa tentar outro token se a API recusou o da ``pagina`` e ainda há tentativa; senão, levanta.

        Raises:
            BuscaRecusadaError: A ``mensagem`` não é a da verificação antirrobô.
            VerificacaoAntirroboError: A API recusou o token :data:`TOKENS_POR_PAGINA` vezes.
        """
        if FALHA_ANTIRROBO not in mensagem:
            raise BuscaRecusadaError(mensagem, tribunal="TSE", etapa="cjsg", pagina=pagina, url=self.url)
        if recusas == TOKENS_POR_PAGINA:
            raise VerificacaoAntirroboError(
                f"TSE cjsg: a API recusou o token do hCaptcha {TOKENS_POR_PAGINA} vezes na página {pagina} "
                f"({mensagem!r}). Espere alguns minutos e tente de novo."
            )


def _registros(pages: list[dict]) -> list[dict]:
    """As decisões das respostas da API, na ordem das páginas."""
    return [registro for data in pages for registro in _RESPOSTA.lista(data) or []]


def catalogo_url(catalogo: str, tribunal: str) -> str:
    """URL do ``catalogo`` (um de :data:`CATALOGOS`) de ``tribunal`` (um de ``TRIBUNAIS``, no schema)."""
    return f"{PESQUISA_API}/{tribunal}/{PESQUISA_ROTA}/{catalogo}"


def inteiro_teor_url(codigo_decisao: str) -> str:
    """URL do PDF do inteiro teor da decisão ``codigo_decisao``."""
    return f"{INTEIRO_TEOR_URL}/{codigo_decisao}"


def normalizar_codigo_decisao(codigo_decisao: object) -> str:
    """Devolve o código como texto de dígitos; recusa o resto antes de qualquer pedido.

    O código é lido por :func:`~juscraper.common.celula.texto_da_celula`, como a
    célula dos demais lotes: o ``float`` inteiro (``2972172.0``, também o do
    numpy), que é o que a coluna de códigos vira ao voltar de CSV ou parquet
    com célula vazia, é aceito; o ``bool``, a célula vazia e o negativo, não.

    Raises:
        CodigoInvalidoError: Se ``codigo_decisao`` não for inteiro nem texto só de dígitos.
    """
    texto = texto_da_celula(codigo_decisao)
    # ``isascii`` barra os dígitos de outros alfabetos; o sinal de um negativo não é dígito.
    if texto and texto.isascii() and texto.isdigit():
        return texto
    raise CodigoInvalidoError(
        f"codigo_decisao deve ser um inteiro ou um texto só de dígitos, recebido {codigo_decisao!r}."
    )


def extrair_pdf(corpo: bytes) -> bytes | None:
    """PDF contido em ``corpo``, ou ``None`` quando não há um.

    O serviço manda o PDF de dois jeitos, sempre com ``Content-Type:
    application/pdf``: o arquivo puro ou um envelope ``multipart/form-data``
    com uma parte só (linha do limite, cabeçalhos, linha em branco, PDF e o
    limite de fechamento). Envelope sem o limite de fechamento é resposta
    cortada e não rende PDF.
    """
    if tem_cabecalho_pdf(corpo):
        return corpo
    if not corpo.startswith(b"--"):
        return None
    # Por posições, para copiar o PDF uma vez só. Sem ``\r\n``, ``fim_do_limite`` é -1 e ``inicio`` sai 3.
    fim_do_limite = corpo.find(b"\r\n")
    inicio = corpo.find(b"\r\n\r\n", fim_do_limite) + 4
    fim = corpo.rfind(b"\r\n" + corpo[:fim_do_limite] + b"--", inicio)
    if inicio < 4 or fim == -1 or not tem_cabecalho_pdf(corpo, inicio):
        return None
    return corpo[inicio:fim]


def pdf_da_resposta(resposta: requests.Response, codigo_decisao: str) -> bytes:
    """PDF do inteiro teor em ``resposta``.

    O serviço responde HTTP 200 também quando não entrega o documento, com a
    explicação em texto puro.

    Raises:
        LimiteDeRequisicoesError: O serviço respondeu "Excesso de requisições".
        InteiroTeorIndisponivelError: Qualquer outra resposta sem PDF, como a
            de código que não existe.
    """
    pdf = extrair_pdf(resposta.content)
    if pdf is not None:
        return pdf
    inicio = resposta.content[:300].decode("utf-8", "replace").strip()
    if EXCESSO_DE_REQUISICOES in inicio:
        raise LimiteDeRequisicoesError(
            codigo_decisao,
            f"o TSE recusou o pedido por excesso de requisições ({inicio!r}). "
            f"Espere ao menos {INTERVALO_INTEIRO_TEOR:.0f} s e peça de novo.",
        )
    raise InteiroTeorIndisponivelError(codigo_decisao, mensagem_sem_pdf("o TSE", resposta))
