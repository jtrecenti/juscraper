"""Raspador da Jurisprudência Nacional da Justiça do Trabalho (``jurisprudencia.jt.jus.br``, backend ``falcao``).

A busca pública (``/no-auth/pesquisa``) cobre o TST e os 24 TRTs em cinco coleções de documentos.
"""
from __future__ import annotations

import contextlib
import json
import logging
import math
import shutil
import tempfile
from collections.abc import Callable, Iterable, Mapping
from functools import cache, partial
from pathlib import Path
from typing import Any, ClassVar, cast

import requests

from juscraper.common.sob_demanda import np, pd

from ...common.datas import converter_intervalo_usuario
from ...common.opcoes import CatalogosLidos, Opcoes
from ...core.base import PastaDeDownloadMixin, mensagem_de_kwargs_inesperados
from ...core.corpo_json import corpo_json, exigir_json
from ...core.exceptions import PaginaInesperadaError
from ...core.http import HTTPScraper, RequestPolicy
from ...utils.catalogo import NomesConferidos, conferir_nomes, ler_lista
from ...utils.divisao import BuscaComTeto, OpcoesDaColeta, baixar_com_teto, leitores_json
from ...utils.pagination import (
    ConferenciaDePaginas,
    Contagem,
    PaginaEsperada,
    Retomada,
    baixar_com_retomada,
    baixar_paginas_pedidas,
    e_pasta_de_retomada,
    exigir_pagina,
    menor_pagina,
    paginas_no_intervalo,
    paginas_restantes,
    recusar_alem_do_teto,
    recusar_diretorio_com_retomada,
    tabela_da_retomada,
)
from ...utils.pagination.laco import OpcoesDoLaco
from ...utils.pagination.retomada import OpcoesDaPasta
from ...utils.params import normalize_paginas, validar_entrada
from ._avisos import SEM_DATA_DE_JUNTADA, Limites, avisar_alcance, avisar_ordem_instavel
from .download import (
    DEFAULT_HEADERS,
    FALHA_PASSAGEIRA,
    FILTROS_URL,
    LISTAS,
    NOTA_DO_BLOQUEIO,
    SEARCH_URL,
    FalhaPassageiraDoBackendError,
    apagar_paginas,
    build_pesquisa_params,
    filtros_ordenados,
    gerar_session_id,
    gravar_json,
    janela_da_busca,
    ler_listas,
    params_das_listas,
    verificar_resposta,
)
from .parse import RESPOSTA, data_juntada, parse_documentos, tabela_de_documentos
from .schemas import COLECOES, DATA_INICIO_PISO_DATE, InputListarDecisoesFalcao, valores_do_filtro

logger = logging.getLogger(__name__)


# Onde a contagem do backend (``quantidadeTotal``, do Elasticsearch) para: no teto, ela não distingue
# "exatamente 10000" de "10000 ou mais"; abaixo dele, é o total real.
_TETO_DA_CONTAGEM = 10000

# Documentos que o backend entrega de uma busca ao usuário não autenticado. Desde 05/12/2026, a página que
# começa depois do 200º recebe HTTP 403 JSON (``tests/falcao/samples/pesquisa/erro_403_alem_de_200_documentos.json``):
# com 10 por página, a 21ª; com 5, a 41ª.
_ALCANCE = 200

# Ordem enviada quando ``ordenacao`` não é informada na coleta integral ou com checkpoint.
_ORDEM_DE_COLETA = "menos_recente"

# Pedidos de uma página contra o 400 passageiro (``FALHA_PASSAGEIRA``). Em 05/12/2026 ele veio em 15 de
# 32 pedidos: com 20 tentativas, a chance de uma página falhar em todas é da ordem de 1 em 3 milhões, e a
# coleta de 1000 páginas passa. O orçamento é próprio, e não o ``max_retries`` do perfil ``listagem``:
# subir este para 20 faria cada 5xx esperar o backoff exponencial 19 vezes.
_TENTATIVAS_NA_FALHA_PASSAGEIRA = 20

# Espera mínima, em segundos, antes da repetição ``n`` (1-based): ``min(n, teto)``, ou ``sleep_time`` se maior.
# Não depende de ``sleep_time``, que pode ser zero: 20 pedidos seguidos gastariam a cota de um backend que
# bloqueia o IP por horas. Só com o 400 passageiro, uma página espera no pior caso 1 + 2 + 3 + 4 + 5 * 15 = 85 s
# antes de levantar; cada pedido ainda passa pelo perfil ``listagem``, que repete à parte o 5xx e o 429 curto.
_ESPERA_MAXIMA_NA_FALHA_PASSAGEIRA = 5

_PESQUISA = PaginaEsperada(
    "Falcao",
    "pesquisa",
    RESPOSTA.tem_lista,
    descricao="uma página da busca (JSON com 'documentos')",
    motivo="o backend devolveu outro objeto, como um envelope de erro, ou um corpo que não é JSON",
)


#: Os nomes dos filtros de uma busca, conferidos no primeiro uso: a pasta de ``retomada`` completa não pede a lista.
_Nomes = Callable[[], NomesConferidos]


class FalcaoScraper(PastaDeDownloadMixin, HTTPScraper):
    """Raspador da Jurisprudência Nacional da Justiça do Trabalho (CSJT)."""

    INPUT_LISTAR_DECISOES = InputListarDecisoesFalcao
    COLECOES = COLECOES

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "listagem": RequestPolicy(timeout=30.0, expect_json=True),
    }

    def __init__(
        self,
        *,
        verbose: int = 1,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador, com um ``sessionId`` próprio para todas as páginas.

        Args:
            verbose: Com ``0``, :meth:`listar_decisoes` e
                :meth:`listar_decisoes_download` não mostram a barra de
                progresso das páginas. As mensagens informativas saem pelo
                ``logging``, no logger ``juscraper``, qualquer que seja o valor.
            download_path: Pasta dos arquivos baixados; com ``None``, uma pasta
                temporária é criada no primeiro uso.
            sleep_time: Pausa, em segundos, entre as requisições da busca. Default 1.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"listagem": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("Falcao", sleep_time=sleep_time, politica=politica)
        self.verbose = verbose
        self.set_download_path(download_path)
        # Um sessionId por instancia, reusado em todas as paginas — espelha o
        # cookie de 30 dias do frontend oficial.
        self.session_id = gerar_session_id()
        self._catalogos = CatalogosLidos()
        logger.info("FalcaoScraper initialized (sessionId=%s).", self.session_id)

    def set_verbose(self, verbose: int) -> None:
        """Liga (``1``) ou desliga (``0``) a barra de progresso das páginas.

        Args:
            verbose: O mesmo valor aceito no construtor.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> falcao = jus.scraper("falcao")
            >>> falcao.set_verbose(0)
        """
        self.verbose = verbose

    def _configure_session(self, session: requests.Session) -> None:
        # O WAF do site checa Origin/Referer; o backend exige Accept JSON.
        session.headers.update(DEFAULT_HEADERS)

    # ------------------------------------------------------------------ #
    # Busca de jurisprudência: listar_decisoes
    # ------------------------------------------------------------------ #
    def listar_decisoes(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Consulta a jurisprudência da Justiça do Trabalho: acórdãos; os outros tipos, só com ``colecao``.

        O backend entrega ao usuário não autenticado só os 200 primeiros
        documentos de uma busca (20 páginas de 10, ou 40 de 5) e para a
        contagem em 10000. Com ``paginas=None`` e mais de 200 documentos,
        ``auto_chunk`` divide a busca por data de juntada até cada janela
        caber nos 200; sem a divisão, ``None`` baixa os 200 primeiros e emite
        ``UserWarning``. A coleta dividida de um termo amplo faz milhares de
        requisições, e o bloqueio de IP do backend dura horas: use ``retomada``.

        As páginas vão para um diretório temporário, removido após o parse.
        Se a coleta ou o parse falhar, as páginas recebidas ficam lá e o
        caminho vem em uma nota da exceção; recupere-as com
        :meth:`listar_decisoes_parse`. Para guardar também coletas completas,
        use :meth:`listar_decisoes_download`.

        A relevância do backend (``mais_relevante``) varia entre chamadas, e
        páginas pedidas em momentos diferentes podem repetir ou omitir
        documentos. Sem ``ordenacao``, a coleta de todas as páginas e a com
        ``retomada`` usam ``menos_recente``, em que documento novo entra no
        fim; a exceção é ``precedentes``, que não tem data de juntada e segue
        na relevância. Com ``paginas`` explícitas e sem ``retomada`` vale a
        relevância. Pedir mais de uma página nela emite ``UserWarning``,
        assim como ``retomada`` com ``mais_relevante`` (ou em ``precedentes``).

        Com ``retomada``, repetir a chamada com a mesma pasta continua uma
        coleta interrompida (pela cota diária, por exemplo), requisitando só
        as páginas que faltam; o DataFrame traz todas as da pasta. A pasta
        guarda a busca inteira, inclusive ``paginas`` e ``auto_chunk``: outra
        busca é recusada, e a pasta completa não é reaberta para documentos
        novos (use outra pasta com ``data_juntada_inicio``). Entre sessões o
        índice pode mudar: se o total mudou, as páginas gravadas saem do
        resultado e as pedidas são baixadas de novo, com ``UserWarning``. Na
        busca dividida, a primeira sessão fixa o fim das janelas
        (``data_juntada_fim`` ou a data de hoje), e o que for juntado depois
        fica de fora.

        ``relator``, ``orgao_julgador``, ``classe`` e ``prioridade`` são conferidos
        nas listas do site antes da busca, sem diferença de acento e de caixa. As
        listas da coleção vêm num pedido só, na primeira busca que filtra por um
        deles. A que não tem todos os nomes (a dos relatores, sempre) não os
        recusa: o nome fora dela vai como foi escrito, e um ``UserWarning`` traz os
        mais parecidos se a busca não trouxer nada.

        Args:
            pesquisa: Termo de busca livre (parâmetro ``texto``). Obrigatório.
                Palavras soltas trazem os documentos com qualquer uma delas.
            paginas: Páginas 1-based; ``None`` baixa todas. Página além do
                200º documento levanta ``ValueError`` antes de qualquer
                requisição.
            **kwargs: [Filtros](../filtros.md#InputListarDecisoesFalcao) de
                :class:`InputListarDecisoesFalcao`. ``None`` omite o filtro.

        Returns:
            Uma linha por documento. Colunas garantidas: ``processo``,
                ``colecao``, ``tribunal``, ``relator``, ``classe``,
                ``classe_sigla``, ``orgao_julgador`` (a turma, a vara ou o órgão,
                com os campos brutos mantidos) e, quando a coleção os expõe, ``ementa``
                (texto sem HTML), ``data_julgamento`` e ``data_juntada`` (``date``).
                Nas coleções de decisões (todas, menos ``precedentes``),
                ``inteiro_teor`` traz o texto inteiro da decisão, sem HTML e
                sem as imagens: é a versão em texto do campo bruto em HTML,
                ``textoAcordao``, ``textoSentenca``, ``conteudoDocumento``
                (monocráticas) ou ``textoRecursoRevista``, que também fica na
                saída. Os demais campos brutos são preservados, exceto os
                ``highlight*`` (ver :class:`OutputListarDecisoesFalcao`). Em
                ``precedentes``, ``processo`` é ``{tribunal}-{tipo}-{numero}``
                (com o órgão, numa OJ ou OJ transitória do TST, como
                ``TST-OJT-SBDI1-50``; OJ de órgão fora do mapa, como as dos
                TRTs, ganha ``-id{id}`` no fim), ou ``{tribunal}-id{id}`` na
                falta deles (os temas de recursos repetitivos do TST vêm sem
                ``tipo``), ou o ``idTema`` no BANJUR. Sem nada que o
                identifique, ``None``.

        Raises:
            TypeError: Argumento desconhecido (``diretorio`` só
                :meth:`listar_decisoes_download` aceita).
            ValidationError: ``pesquisa`` ausente, filtro fora do domínio ou que a
                coleção não tem, e que o backend ignoraria.
            ValueError: Data inválida, intervalo invertido, página além do
                200º documento ou nome fora de uma lista completa do site. ``PastaRecusadaError`` (subclasse) quando a
                pasta de ``retomada`` guarda outra busca, está corrompida, em
                uso ou tem arquivos alheios.
            PaginaInesperadaError: Resposta sem ``documentos`` ou
                ``quantidadeTotal``, página vazia ou repetida. Herda de
                ``ValueError``; a página reprovada não é gravada.
            BuscaRecusadaError: O backend recusou a busca e disse por quê
                (403 ou 400 com ``userMessage``). Subclasse de
                ``PaginaInesperadaError``; no 400 sai
                :class:`~juscraper.aggregators.falcao.BuscaRecusadaPeloBackendError`,
                também ``requests.HTTPError``.
            InvalidJSONResponseError: Resposta 200 sem corpo JSON depois das
                tentativas do perfil ``listagem``.
            BotChallengeBlockedError: O WAF (CloudFront) bloqueou a requisição.
            ColetaParcialError: A requisição falhou depois de outra página
                baixada; ``.resultado`` traz o que veio (com ``retomada``, o
                que está na pasta) e ``causa_original(erro)`` chega ao erro de
                origem.
            RespostaInesperadaDaDivisaoError: Documento fora da janela na
                primeira janela da divisão, antes de qualquer outra página.
            requests.HTTPError: IP bloqueado por excesso de requisições (429
                com espera de horas) ou recusa HTTP 400. O 400 passageiro
                ``Request execution cancelled`` é repetido até 20 vezes por
                página; persistindo, sai ``FalhaPassageiraDoBackendError``.
            BaseException: Falha de coleta, parse ou interrupção manual, com
                nota sobre as páginas preservadas ou a pasta de ``retomada``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> falcao = jus.scraper("falcao")
            >>> df = falcao.listar_decisoes("dano moral", paginas=range(1, 3),
            ...                  tribunais=["TST", "TRT3"],
            ...                  ordenacao="menos_recente",
            ...                  data_juntada_fim="2024-12-31")
        """
        metodo = "FalcaoScraper.listar_decisoes()"
        if "diretorio" in kwargs:
            raise TypeError(
                mensagem_de_kwargs_inesperados(metodo, ["'diretorio'"])
                + ". Para gravar o JSON bruto num diretorio, use listar_decisoes_download()."
            )
        inp = self._validar_input(pesquisa, paginas, kwargs, metodo)
        if inp.retomada is not None:
            return self.listar_decisoes_parse(self._baixar(inp, None))
        # Não usa download_path: listar_decisoes_parse lê a pasta recursivamente, e
        # uma sobra preservada ali entraria no parse dos downloads guardados.
        temporario = Path(tempfile.mkdtemp(prefix="falcao_"))
        try:
            diretorio = self._baixar(inp, temporario)
            resultado = self.listar_decisoes_parse(diretorio)
        except BaseException as erro:
            # Inclui interrupção manual: a cota já foi gasta nas páginas recebidas.
            if any(temporario.rglob("*.json")):
                erro.add_note(
                    f"Páginas recebidas preservadas em {temporario}. "
                    "Use listar_decisoes_parse nesse diretório para recuperar o resultado parcial."
                )
            else:
                # ignore_errors: uma falha ao apagar a pasta vazia não troca o erro da coleta.
                shutil.rmtree(temporario, ignore_errors=True)
            raise
        shutil.rmtree(temporario)
        return resultado

    def listar_decisoes_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas cruas (JSON) da busca de :meth:`listar_decisoes` para um diretório.

        Cada chamada cria o subdiretório ``falcao_{colecao}_<sufixo aleatório>``, com um arquivo
        ``{colecao}_{pagina:04d}.json`` por página, então buscas no mesmo ``diretorio`` não se
        misturam. Com ``retomada``, as páginas vão só para o banco SQLite dessa pasta, sem o JSON bruto.

        Args:
            pesquisa: Termo de busca; obrigatório.
            paginas: Páginas 1-based; ``None`` baixa todas.
            diretorio: Pasta desta chamada, no lugar de ``download_path``; criada se não existir.
                Não combina com ``retomada``.
            **kwargs: Filtros e opções de :meth:`listar_decisoes`, inclusive ``retomada``.

        Returns:
            Caminho do subdiretório criado ou, com ``retomada``, da própria pasta.

        Raises:
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos.

        Os avisos (``UserWarning``) e os demais erros são os de :meth:`listar_decisoes`.
        """
        inp = self._validar_input(pesquisa, paginas, kwargs, "FalcaoScraper.listar_decisoes_download()")
        recusar_diretorio_com_retomada(diretorio, inp.retomada)
        return self._baixar(inp, diretorio)

    def listar_decisoes_parse(self, diretorio: str | Path) -> pd.DataFrame:
        """Lê as páginas baixadas por :meth:`listar_decisoes_download`.

        Aceita a pasta de ``retomada`` ou uma pasta de JSON, lida recursivamente: o caminho devolvido
        pelo download ou uma pasta-mãe com várias buscas (sem a pasta de ``retomada`` dentro dela).

        Args:
            diretorio: Pasta com os arquivos JSON, ou a pasta de ``retomada``.

        Returns:
            As linhas de todas as páginas, com as colunas de :meth:`listar_decisoes`.
        """
        pasta = Path(diretorio)
        if e_pasta_de_retomada(pasta):
            return tabela_da_retomada(pasta, lambda _paginas: _tabela([]), tribunal="Falcao", metodo="listar_decisoes")
        arquivos = sorted(pasta.rglob("*.json"))
        return _tabela(
            (json.loads(arquivo.read_text(encoding="utf-8")), arquivo.stem.rsplit("_", 1)[0]) for arquivo in arquivos
        )

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    def _baixar(self, inp: InputListarDecisoesFalcao, base: str | Path | None) -> str:
        """Pagina a busca validada e grava cada página em ``base`` ou na pasta de ``retomada``."""
        # Como no TJBA e nos demais portais com teto: a página além dele é erro, antes de qualquer requisição.
        teto = self._total_paginas(_ALCANCE, inp.tamanho_pagina)
        recusar_alem_do_teto(inp.paginas_normalizadas, teto, tribunal="Falcao")
        nomes = cache(partial(self._conferir_nomes, inp))
        # O nome recusado não deixa uma pasta vazia; a de ``retomada`` que já existe pode estar completa e não
        # pedir nada.
        if inp.retomada is None or not e_pasta_de_retomada(inp.retomada):
            nomes()
        dividir = inp.paginas_normalizadas is None and inp.auto_chunk and inp.colecao != SEM_DATA_DE_JUNTADA
        if inp.retomada is not None:
            pasta = baixar_com_retomada(
                inp, tribunal="Falcao", metodo="listar_decisoes",
                opcoes=OpcoesDaPasta(identidade=filtros_ordenados(inp)),
                baixar=partial(self._coletar_na_pasta, inp, nomes=nomes, dividir=dividir),
            )
            return cast(str, pasta)
        if base is None:
            base = self.download_path
        Path(base).mkdir(parents=True, exist_ok=True)
        destino = Path(tempfile.mkdtemp(prefix=f"falcao_{inp.colecao}_", dir=base))
        self._baixar_json(inp, destino, nomes, dividir=dividir)
        return str(destino)

    def _conferir_nomes(self, inp: InputListarDecisoesFalcao) -> NomesConferidos:
        """Os filtros de :data:`LISTAS` como o site os escreve; a lista só é pedida se um deles veio."""
        def ler() -> dict[str, Opcoes[str]]:
            params = params_das_listas(inp.colecao, session_id=self.session_id)
            resp = self._pedir_repetindo_a_falha_passageira(FILTROS_URL, params)
            return ler_listas(exigir_json(resp, dict), inp.colecao)

        return conferir_nomes(
            {filtro: valores_do_filtro(getattr(inp, filtro)) for filtro in LISTAS},
            lambda filtro: ler_lista(self._catalogos, inp.colecao, filtro, ler),
            varios=True,
        )

    def _coletar_na_pasta(
        self, inp: InputListarDecisoesFalcao, retomada: Retomada | None, *, nomes: _Nomes, dividir: bool
    ) -> list:
        """Avisa só depois de abrir a pasta. A retomada completa não precisa da página inicial."""
        avisar_ordem_instavel(inp)
        if dividir:
            return self._baixar_integral(inp, nomes, retomada=retomada)
        return self._baixar_paginas(inp, nomes, retomada)

    def _baixar_paginas(
        self, inp: InputListarDecisoesFalcao, nomes: _Nomes, retomada: Retomada | None
    ) -> list[dict]:
        """As páginas pedidas, ou as que o backend entrega com ``paginas=None``, pelo laço de páginas comum."""
        # O aviso de alcance sai depois do laço: na contagem, viria antes de a página 1 ir para a pasta.
        lidos: list[tuple[int, int]] = []

        def contagem(dados: dict) -> Contagem[int]:
            total, total_paginas = self._total_da_resposta(dados, inp.tamanho_pagina)
            if not lidos:
                lidos.append((total, total_paginas))
            return Contagem(n_pags=total_paginas, n_resultados=total, resultados_por_pagina=inp.tamanho_pagina)

        try:
            paginas = baixar_paginas_pedidas(
                inp.paginas_normalizadas,
                partial(self._buscar_pagina, inp, nomes),
                contagem,
                OpcoesDoLaco[dict](
                    tribunal="Falcao",
                    ler_parcial=partial(_tabela_da_colecao, inp.colecao),
                    sleep_time=0,  # a espera fica em ``_buscar_pagina``: a página lida da pasta não espera
                    itens_da_pagina=RESPOSTA.itens_da_pagina,
                    itens="documentos",
                    retomada=retomada,
                ),
            )
        except BaseException:
            if lidos:
                with contextlib.suppress(Warning):
                    self._registrar_total(inp, nomes, *lidos[0])
            raise
        if lidos:  # a pasta completa volta sem requisição, e sem aviso
            self._registrar_total(inp, nomes, *lidos[0])
        return paginas

    def _registrar_total(
        self, inp: InputListarDecisoesFalcao, nomes: _Nomes, total: int, total_paginas: int
    ) -> None:
        """Leva o total da busca sem divisão ao log e avisa quando a coleta para no alcance."""
        logger.info(
            "Falcao/%s: %d resultados (entrega até %d) em %d paginas de %d.",
            inp.colecao, total, _ALCANCE, total_paginas,
            inp.tamanho_pagina,
        )
        avisar_alcance(inp, total, total_paginas, _limites())
        nomes().avisar_se_vazia(total)

    def _baixar_json(self, inp: InputListarDecisoesFalcao, destino: Path, nomes: _Nomes, *, dividir: bool) -> None:
        """Grava a menor página pedida antes de planejar a busca, para não a perder se faltar a contagem."""
        paginas = inp.paginas_normalizadas
        primeira = menor_pagina(paginas)
        dados = self._buscar_pagina(inp, nomes, primeira)
        arquivo = destino / f"{inp.colecao}_{primeira:04d}.json"
        gravar_json(arquivo, dados)
        total, n_pags = self._total_da_resposta(dados, inp.tamanho_pagina)
        conferencia = ConferenciaDePaginas(
            "Falcao", n_pags=n_pags, n_resultados=total, itens="documentos", resultados_por_pagina=inp.tamanho_pagina,
        )
        validas = paginas_no_intervalo(paginas, n_pags, tribunal="Falcao")
        if not validas:
            arquivo.unlink()
            self._registrar_total(inp, nomes, total, n_pags)
            return
        try:
            conferencia.conferir_itens(primeira, RESPOSTA.itens_da_pagina(dados))
        except PaginaInesperadaError:
            arquivo.unlink()
            raise

        if dividir and total > _ALCANCE:
            avisar_ordem_instavel(inp)
            resultado = self._baixar_integral(inp, nomes, destino=destino, primeira=dados)
            _gravar_paginas(destino, inp.colecao, resultado)
            return

        self._registrar_total(inp, nomes, total, n_pags)
        if len(validas) > 1:
            avisar_ordem_instavel(inp)

        descricao = f"Falcao/{inp.colecao}" if self.verbose else None
        for pagina in paginas_restantes(validas, primeira, descricao=descricao):
            conteudo = self._buscar_pagina(inp, nomes, pagina)
            conferencia.conferir_itens(pagina, RESPOSTA.itens_da_pagina(conteudo))
            gravar_json(destino / f"{inp.colecao}_{pagina:04d}.json", conteudo)

    def _baixar_integral(
        self, inp: InputListarDecisoesFalcao, nomes: _Nomes, *, retomada: Retomada | None = None,
        destino: Path | None = None, primeira: dict | None = None,
    ) -> list[dict]:
        """Divide a busca por data, na pasta de ``retomada`` ou em ``destino``, que já tem a página inicial.

        Em ``destino``, cada página é gravada na chegada e, ao fim ou na coleta parcial, regravada sem repetidos.
        """
        if destino is not None:
            # A ordem alfabética é a de chegada, também na pasta interrompida.
            (destino / f"{inp.colecao}_0001.json").rename(destino / f"{inp.colecao}_000001.json")
        recebidas = 1

        def buscar(inicio: str | None, fim: str | None, pagina: int) -> dict:
            nonlocal recebidas
            dados = self._buscar_pagina(janela_da_busca(inp, inicio, fim), nomes, pagina)
            # Só na busca inteira: a janela da divisão por data pode vir vazia com o nome certo.
            if (inicio, fim) == (inp.data_juntada_inicio, inp.data_juntada_fim):
                nomes().avisar_se_vazia(RESPOSTA.n_resultados(dados))
            if destino is not None:
                recebidas += 1
                gravar_json(destino / f"{inp.colecao}_{recebidas:06d}.json", dados)
            return dados

        def parse(paginas: list[dict]) -> pd.DataFrame:
            if destino is not None:
                _gravar_paginas(destino, inp.colecao, paginas)
            return _tabela_da_colecao(inp.colecao, paginas)

        busca = BuscaComTeto(
            tribunal="Falcao",
            rotulo="data_juntada",
            teto=_ALCANCE,
            teto_da_contagem=_TETO_DA_CONTAGEM,
            por_pagina=inp.tamanho_pagina,
            piso=DATA_INICIO_PISO_DATE,
            buscar=buscar,
            **leitores_json(RESPOSTA),
            parse=parse,
            sleep_time=0,  # a espera fica em ``_buscar_pagina``
            data_do_item=data_juntada,
            nota_da_divisao=NOTA_DO_BLOQUEIO,
        )
        return baixar_com_teto(
            busca, None, inp.data_juntada_inicio, inp.data_juntada_fim,
            OpcoesDaColeta(auto_chunk=True, primeira=primeira, retomada=retomada),
        )

    def _buscar_pagina(self, inp: InputListarDecisoesFalcao, nomes: _Nomes, pagina: int) -> dict:
        params = build_pesquisa_params(inp, session_id=self.session_id, pagina=pagina, nomes=nomes().nomes)
        resp = self._pedir_repetindo_a_falha_passageira(SEARCH_URL, params, pagina)
        # O perfil ``listagem`` já retenta o corpo que não é JSON (``expect_json``); ``corpo_json`` cobre a
        # política que desliga essa retentativa. A página reconhecida é um objeto JSON com a lista ``documentos``.
        return cast(dict, exigir_pagina(corpo_json(resp), _PESQUISA, pagina=pagina, url=resp.url))

    def _pedir_repetindo_a_falha_passageira(
        self, url: str, params: dict, pagina: int | None = None
    ) -> requests.Response:
        """Pede a página, ou as listas de opções (sem ``pagina``), repetindo no 400 passageiro.

        Levanta ``FalhaPassageiraDoBackendError`` se ele persistir.
        """
        intervalo, resposta = self.sleep_time, None
        pedido = "das listas de opções" if pagina is None else f"da página {pagina}"
        for tentativa in range(1, _TENTATIVAS_NA_FALHA_PASSAGEIRA + 1):
            try:
                with self.intervalo_entre_pedidos.pedido(intervalo):
                    return self._request_with_retry(
                        "GET", url, params=params, perfil="listagem",
                        on_response=partial(verificar_resposta, pagina=pagina),
                    )
            except FalhaPassageiraDoBackendError as erro:
                resposta = erro.response
                # INFO, e não WARNING: em 05/12/2026 quase metade dos pedidos passava por aqui.
                logger.info(
                    "Falcao: HTTP 400 %r no pedido %s (%d/%d).",
                    FALHA_PASSAGEIRA, pedido, tentativa, _TENTATIVAS_NA_FALHA_PASSAGEIRA,
                )
                intervalo = max(self.sleep_time, min(tentativa, _ESPERA_MAXIMA_NA_FALHA_PASSAGEIRA))
        raise FalhaPassageiraDoBackendError(
            f"O backend do Falcao respondeu HTTP 400 {FALHA_PASSAGEIRA!r} em {_TENTATIVAS_NA_FALHA_PASSAGEIRA} "
            f"pedidos seguidos {pedido}. A falha é do backend, não dos filtros: repita a chamada "
            "mais tarde (com retomada=, só as páginas que faltam são pedidas).",
            response=resposta,
        )

    @staticmethod
    def _validar_input(
        pesquisa: str | None, paginas: int | np.integer | list | range | None, kwargs: dict, metodo: str,
    ) -> InputListarDecisoesFalcao:
        """Coage e valida datas e instancia o schema."""
        kwargs = dict(kwargs)
        converter_intervalo_usuario(kwargs, "data_juntada", InputListarDecisoesFalcao.BACKEND_DATE_FORMAT)
        inp = validar_entrada(
            InputListarDecisoesFalcao, metodo, {"pesquisa": pesquisa, "paginas": normalize_paginas(paginas), **kwargs}
        )
        # A coleta integral e a retomável não usam a relevância, que varia (ver ``listar_decisoes``).
        integral_ou_retomavel = inp.paginas_normalizadas is None or inp.retomada is not None
        if inp.ordenacao is None and inp.colecao != SEM_DATA_DE_JUNTADA and integral_ou_retomavel:
            inp = inp.model_copy(update={"ordenacao": _ORDEM_DE_COLETA})
        return inp

    @staticmethod
    def _total_da_resposta(dados: dict, tamanho_pagina: int) -> tuple[int, int]:
        """``quantidadeTotal`` e as páginas que o backend entrega; sem a contagem, ``PaginaInesperadaError``."""
        contagem = RESPOSTA.contagem(dados, resultados_por_pagina=tamanho_pagina, tribunal="Falcao")
        total = contagem.n_resultados
        # As páginas da contagem não valem: o backend só entrega os ``_ALCANCE`` primeiros documentos.
        return total, FalcaoScraper._total_paginas(total, tamanho_pagina)

    @staticmethod
    def _total_paginas(total: int, tamanho_pagina: int) -> int:
        """As páginas de uma busca de ``total`` documentos que o backend entrega (``_ALCANCE``)."""
        return max(1, math.ceil(min(total, _ALCANCE) / tamanho_pagina))


def _limites() -> Limites:
    """Os limites do backend, lidos a cada chamada: os contratos os reduzem neste módulo."""
    return Limites(_ALCANCE, _TETO_DA_CONTAGEM)


def _tabela_da_colecao(colecao: str, paginas: list[dict]) -> pd.DataFrame:
    """O DataFrame das páginas de uma coleção: a tabela de cada página da pasta de ``retomada``."""
    return _tabela((dados, colecao) for dados in paginas)


def _tabela(paginas: Iterable[tuple[dict, str]]) -> pd.DataFrame:
    """O DataFrame de pares (página, coleção), com as colunas de :meth:`FalcaoScraper.listar_decisoes_parse`."""
    return tabela_de_documentos([linha for dados, colecao in paginas for linha in parse_documentos(dados, colecao)])


def _gravar_paginas(destino: Path, colecao: str, paginas: list[dict]) -> None:
    """Regrava as páginas em ordem, de ``{colecao}_0001.json`` em diante (com mais dígitos acima de 9999)."""
    # ``destino`` é da coleta: saem as páginas gravadas na chegada, ainda com os repetidos entre janelas.
    apagar_paginas(destino, colecao)
    largura = max(4, len(str(len(paginas))))
    for numero, dados in enumerate(paginas, start=1):
        gravar_json(destino / f"{colecao}_{numero:0{largura}d}.json", dados)
