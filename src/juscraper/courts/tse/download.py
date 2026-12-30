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
``HCAPTCHA_DO_TSE`` em :mod:`juscraper.courts.tse.client`). Na busca, só ``tse`` e ``tres``
respondem; o caminho de um TRE (``tre-sp``) devolve HTTP 403, e o TRE se
filtra pelo campo ``siglaTribunalJE`` dentro de ``tres``. Sondas de 22/12/2026.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from typing import Any

from juscraper.common.celula import texto_da_celula
from juscraper.common.contagem_previa import tamanho_da_pagina
from juscraper.common.opcoes import CatalogosLidos, Opcao, Opcoes
from juscraper.common.sob_demanda import np, pd, requests
from juscraper.core.corpo_json import exigir_json
from juscraper.core.download import RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from juscraper.core.exceptions import BuscaRecusadaError, CaptchaEsgotadoError, RetryExhaustedError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_LIMITE_DE_REQUISICOES, EntradaInvalidaError, ErroComMotivo
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.token_no_navegador import TOKENS_POR_RECUSA
from juscraper.schemas.cjsg import informado
from juscraper.utils.catalogo import ler_lista
from juscraper.utils.pagination import Contagem, RespostaJson, Retomada, baixar_paginas_pedidas
from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.pagination.repasse import Repasse

from .parse import COLUNAS_CLASSES, cjsg_tabela, parse_registros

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
# O que o formulário manda no lugar da pesquisa em branco; com o texto vazio, a API responde zero, sem erro. Em
# 26/12/2026, só com as datas de 2020 e todos os tipos, vieram as 7.033 decisões do ano.
SEM_TERMO = "*"

# O campo que a caixa "Incluir inteiro teor" soma aos de cima.
CAMPO_INTEIRO_TEOR = "inteiroTeor"

# O texto com que a API recusa o token ausente, inválido ou já usado.
FALHA_ANTIRROBO = "Falha na verificação antirrobô"

# Passadas extras da busca inteira. A API desempata a cada pedido as decisões da mesma data: em 23/12/2026,
# "propaganda antecipada" julgada em 2024 (68 decisões, páginas de 10) trouxe 67 distintas numa passada, com
# uma repetida; a segunda passada trouxe a que faltava, mas noutra coleta nem três passadas a trouxeram. Como no
# TJBA, duas passadas seguidas sem decisão nova encerram o repasse antes do máximo.
REPASSADAS = 4

# Sem o corpo ``[]`` a rota responde HTTP 500.
CATALOGO_BODY: list[Any] = []

# Segundos entre dois pedidos da busca: 30 buscas seguidas, uma por segundo,
# vieram todas com resultado (22/12/2026).
INTERVALO_BUSCA = 1.0

# Segundos entre dois pedidos de inteiro teor: o serviço aceitou pedidos a cada
# 10 s e recusou a 5 s com "Excesso de requisições".
INTERVALO_INTEIRO_TEOR = 10.0

EXCESSO_DE_REQUISICOES = "Excesso de requisições"

COLUNA_TEM_PDF = "temInteiroTeorPDF"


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
    """A API do TSE respondeu com status retentável (429, 5xx) em todas as tentativas de uma página.

    É :class:`~juscraper.core.exceptions.RetryExhaustedError`, com o motivo
    ``retry_esgotado_<status>``; a mensagem diz que a falha foi do servidor, e
    não da verificação antirrobô.
    """

    def __init__(self, status_code: int | None, attempts: int, pagina: int) -> None:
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
    """A consulta que o portal monta com os filtros de ``inp``, as datas já em ``dd/mm/aaaa`` e ``classe`` em siglas.

    Cada intervalo de data vai numa cláusula própria do ``must``, como o
    formulário o manda; os dois juntos se somam (E).
    """
    campos = [*CAMPOS_DA_BUSCA, CAMPO_INTEIRO_TEOR] if inp.buscar_em == "inteiro_teor" else list(CAMPOS_DA_BUSCA)
    termo = inp.pesquisa if informado(inp.pesquisa) else SEM_TERMO
    must: list[dict[str, Any]] = [
        {"query_string": {"query": termo, "default_operator": "AND", "fields": campos}},
        {"terms": {"descricaoTipoDecisao.keyword": list(inp.tipo_decisao or TIPOS_DECISAO_DO_PORTAL)}},
    ]
    if inp.classe:
        must.append({"terms": {"siglaClasse.keyword": inp.classe}})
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
        "tamanho": tamanho_da_pagina(inp.tamanho_pagina),
        "tribunais": ["tse"] if inp.tribunal == "tse" else ["tre-*"],
        "captchaToken": token,
        "ordenacao": "dj_desc",
        "refinamento": [],
    }


# O nome que o portal dá à sigla sem cadastro, comum a mais de 200 das listas dos TREs (27/12/2026).
SEM_DESCRICAO = "Descrição inexistente"


def _ler_classes(request_fn: RequestFn, tribunal: str) -> Opcoes[str]:
    """As classes do formulário de ``tribunal``: cada nome e cada sigla levam a todas as siglas daquele nome.

    O portal guarda a mesma classe com mais de uma sigla, conforme o sistema de
    origem: em 26/12/2026, das 92 consultas julgadas pelo TSE em 2020, 59 eram
    ``CTA`` e 33, ``CtaEl``. A sigla :data:`SEM_DESCRICAO` só leva a ela mesma.

    A lista é completa: em 27/12/2026, tinha todas as siglas do acervo, contadas
    pela própria busca, no TSE (141), nos TREs juntos (692) e no TRE-SP (129).
    """
    tabela = parse_registros(ler_catalogo(request_fn, "classes", tribunal), "classes", COLUNAS_CLASSES)
    pares = [
        (sigla if nome.strip() == SEM_DESCRICAO else nome, sigla)
        for nome, sigla in zip(tabela["descricao_classe"], tabela["sigla_classe"], strict=True)
    ]

    def _opcoes(opcoes: list[Opcao[str]]) -> Opcoes[str]:
        return Opcoes(opcoes, rotulo="TSE cjsg", filtro="classe", onde="na lista do formulário (listar_classes)")

    pelo_nome = _opcoes([Opcao(nome, sigla) for nome, sigla in pares])
    return _opcoes([Opcao(nome, sigla, apelidos=tuple(pelo_nome.valores(nome))) for nome, sigla in pares])


def conferir_classe(inp: InputCJSGTSE, request_fn: RequestFn, catalogos: CatalogosLidos) -> InputCJSGTSE:
    """Troca os nomes e siglas de ``classe`` pelas siglas da lista do formulário, que filtram pelo valor exato.

    A lista custa um pedido, sem captcha, na primeira busca com o filtro em cada
    ``tribunal``, e fica em ``catalogos``, da instância do raspador.

    Raises:
        ValueError: Uma classe fora da lista, com as mais parecidas.
        PaginaInesperadaError: A lista veio vazia.
    """
    if not inp.classe:
        return inp
    classes = ler_lista(catalogos, inp.tribunal, "classe", lambda: {"classe": _ler_classes(request_fn, inp.tribunal)})
    return inp.model_copy(update={"classe": classes.valores(inp.classe)})


def _corpo_com_token_novo(
    inp: InputCJSGTSE, pagina: int, primeiro_token: str, gerar_token: Callable[[], str]
) -> Callable[[int], dict[str, Any]]:
    """O ``kwargs_da_tentativa`` do pedido da ``pagina`` (1-based): cada tentativa da camada HTTP com o seu token.

    A primeira leva ``primeiro_token``, gerado antes da pausa entre as páginas,
    que abate o tempo do hCaptcha; cada nova tentativa gera outro depois do
    backoff, que pode passar da validade do token. Repetir o mesmo token não
    serve: o servidor pode gastá-lo e responder erro, e a repetição voltaria
    com "Falha na verificação antirrobô".
    """

    def corpo(tentativa: int) -> dict[str, Any]:
        token = primeiro_token if tentativa == 1 else gerar_token()
        return {"json": build_cjsg_payload(inp, pagina - 1, token)}

    return corpo


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("totalRegistros",), ("content",), "codigoDecisao")


def baixar_paginas_da_busca(
    inp: InputCJSGTSE,
    *,
    request_fn: RequestFn,
    gerar_token: Callable[[], str],
    retomada: Retomada | None = None,
    catalogos: CatalogosLidos | None = None,
) -> list[dict]:
    """Baixa as decisões da busca de jurisprudência do TSE ou dos TREs.

    Args:
        inp: Entrada validada de ``cjsg``, com as datas já em ``dd/mm/aaaa``.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        gerar_token: Devolve um token novo do hCaptcha a cada chamada.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.
        catalogos: As listas do formulário já lidas pela instância do raspador;
            com ``None``, são lidas nesta busca.

    Raises:
        ValueError: Página pedida além dos primeiros 10.000 resultados, antes do pedido, ou ``classe`` fora da lista
            do formulário, antes da busca e do Chrome.
        VerificacaoAntirroboError: A API recusou o token em todas as tentativas de uma página.
        ServidorDaBuscaError: A API respondeu com status retentável em todas as tentativas de uma página.
        BuscaRecusadaError: A API respondeu com outra mensagem no lugar dos resultados.

    Returns:
        As decisões do JSON da API, na ordem das páginas.
    """
    url = busca_url(inp.tribunal)
    # O token sai antes da espera do intervalo, que só cerca o pedido: o tempo
    # do hCaptcha (até 2 s) abate da pausa entre as páginas, em vez de somar a ela.
    intervalo = IntervaloEntrePedidos()

    # Na primeira página, e não antes: a pasta de retomada completa não pede nada.
    conferido = functools.cache(
        lambda: conferir_classe(inp, intervalo.em_cada(INTERVALO_BUSCA, request_fn), catalogos or CatalogosLidos())
    )

    def _fetch_page(pagina: int) -> dict:
        com_siglas = conferido()
        for _ in range(TOKENS_POR_RECUSA):
            corpo = _corpo_com_token_novo(com_siglas, pagina, gerar_token(), gerar_token)
            with intervalo.pedido(INTERVALO_BUSCA):
                try:
                    resp = request_fn(
                        "POST", url, headers=CABECALHOS_DA_BUSCA, perfil="cjsg", kwargs_da_tentativa=corpo
                    )
                except RetryExhaustedError as exc:
                    raise ServidorDaBuscaError(exc.status_code, exc.attempts, pagina) from exc
            dados = exigir_json(resp, dict)
            mensagem = dados.get("mensagem")
            if not mensagem:
                return dados
            if FALHA_ANTIRROBO not in mensagem:
                raise BuscaRecusadaError(mensagem, tribunal="TSE", etapa="cjsg", pagina=pagina, url=url)
        raise VerificacaoAntirroboError(
            f"TSE cjsg: a API recusou o token do hCaptcha {TOKENS_POR_RECUSA} vezes na página {pagina} "
            f"({mensagem!r}). Espere alguns minutos e tente de novo."
        )

    def _contagem(data: dict) -> Contagem:
        return _RESPOSTA.contagem(data, resultados_por_pagina=inp.tamanho_pagina, tribunal="TSE")

    pages = baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        _fetch_page,
        _contagem,
        OpcoesDoLaco[dict](
            tribunal="TSE",
            ler_parcial=lambda baixadas: cjsg_tabela(_registros(baixadas)),
            sleep_time=0,
            intervalo=intervalo,
            teto=MAX_RESULTADOS // inp.tamanho_pagina,
            itens_da_pagina=_RESPOSTA.itens_da_pagina,
            itens="decisões",
            retomada=retomada,
            repasse=Repasse(REPASSADAS, _RESPOSTA.lista),
        ),
    )
    return _registros(pages)


def _registros(pages: list[dict]) -> list[dict]:
    """As decisões das respostas da API, na ordem das páginas."""
    return [registro for data in pages for registro in _RESPOSTA.lista(data) or []]


def catalogo_url(catalogo: str, tribunal: str) -> str:
    """URL do ``catalogo`` (um de :data:`CATALOGOS`) de ``tribunal`` (um de ``TRIBUNAIS``, no schema)."""
    return f"{PESQUISA_API}/{tribunal}/{PESQUISA_ROTA}/{catalogo}"


def ler_catalogo(request_fn: RequestFn, catalogo: str, tribunal: str) -> object:
    """O JSON do ``catalogo`` de ``tribunal``, como o portal o devolve."""
    return exigir_json(request_fn("POST", catalogo_url(catalogo, tribunal), json=CATALOGO_BODY, perfil="catalogo"))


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


def sem_pdf_na_busca(tabela: pd.DataFrame) -> np.ndarray:
    """As linhas da tabela do ``cjsg`` que a busca marca como sem PDF, num vetor de ``bool``.

    A marca é a coluna ``temInteiroTeorPDF``, a chave da API com o nome
    dela. A API manda o texto ``"false"``, que volta de CSV como ``False``; a
    coluna ausente ou a célula vazia não diz que falta o PDF. Ao pedido do PDF
    de uma decisão marcada, o serviço responde "Falha ao recuperar arquivo do
    SitDoc" (6 de 6, em 24/12/2026).
    """
    marcas = tabela[COLUNA_TEM_PDF] if COLUNA_TEM_PDF in tabela.columns else [None] * len(tabela)
    return np.array([str(marca).strip().lower() == "false" for marca in marcas], dtype=bool)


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
