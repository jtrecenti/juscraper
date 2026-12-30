"""Raspador da Jurisprudência Nacional da Justiça do Trabalho (``jurisprudencia.jt.jus.br``, backend ``falcao``).

A busca pública (``/no-auth/pesquisa``) cobre o TST e os 24 TRTs em cinco coleções de documentos.
"""
from __future__ import annotations

import contextlib
import json
import logging
import math
import secrets
import shutil
import string
import tempfile
from collections.abc import Callable, Iterable, Mapping
from functools import cache, cached_property, partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, cast

from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd, requests

from ...core.base import PastaDeDownloadMixin, mensagem_de_kwargs_inesperados
from ...core.corpo_json import corpo_json, exigir_json
from ...core.exceptions import PaginaInesperadaError
from ...core.http import HTTPScraper, RequestPolicy

if TYPE_CHECKING:
    from ...common import datas as _datas_mod
    from ...common import opcoes as _opcoes_mod
    from ...common.opcoes import CatalogosLidos, Opcoes
    from ...utils import catalogo as _catalogo
    from ...utils import divisao as _divisao
    from ...utils import pagination as _pagination
    from ...utils import params as _params
    from ...utils.catalogo import NomesConferidos
    from ...utils.pagination import Contagem, PaginaEsperada, Retomada
    from ...utils.pagination import laco as _laco
    from ...utils.pagination import retomada as _retomada_mod
    from . import _avisos as _avisos_mod
    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas_mod
    from ._avisos import Limites
    from .schemas import InputListarDecisoesFalcao
else:
    _datas_mod = modulo_sob_demanda("juscraper.common.datas")
    _opcoes_mod = modulo_sob_demanda("juscraper.common.opcoes")
    _catalogo = modulo_sob_demanda("juscraper.utils.catalogo")
    _divisao = modulo_sob_demanda("juscraper.utils.divisao")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _laco = modulo_sob_demanda("juscraper.utils.pagination.laco")
    _retomada_mod = modulo_sob_demanda("juscraper.utils.pagination.retomada")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _avisos_mod = modulo_sob_demanda("juscraper.aggregators.falcao._avisos")
    _download_mod = modulo_sob_demanda("juscraper.aggregators.falcao.download")
    _parse_mod = modulo_sob_demanda("juscraper.aggregators.falcao.parse")
    _schemas_mod = modulo_sob_demanda("juscraper.aggregators.falcao.schemas")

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

_ALFABETO_SESSAO = string.ascii_lowercase + string.digits


def gerar_session_id() -> str:
    """Gera um ``sessionId`` no formato do frontend (``_`` + 7 caracteres base36), que é o que o backend confere."""
    return "_" + "".join(secrets.choice(_ALFABETO_SESSAO) for _ in range(7))


@cache
def _pesquisa_esperada() -> PaginaEsperada:
    return _pagination.PaginaEsperada(
        "Falcao",
        "pesquisa",
        _parse_mod.RESPOSTA.tem_lista,
        descricao="uma página da busca (JSON com 'documentos')",
        motivo="o backend devolveu outro objeto, como um envelope de erro, ou um corpo que não é JSON",
    )


#: Os nomes dos filtros de uma busca, conferidos no primeiro uso: a pasta de ``retomada`` completa não pede a lista.
_Nomes = Callable[[], "NomesConferidos"]


class FalcaoScraper(PastaDeDownloadMixin, HTTPScraper):
    """Raspador da Jurisprudência Nacional da Justiça do Trabalho (CSJT)."""

    if TYPE_CHECKING:
        INPUT_LISTAR_DECISOES: type[InputListarDecisoesFalcao]
        COLECOES: tuple[str, ...]
    else:
        INPUT_LISTAR_DECISOES = atributo_sob_demanda(
            "juscraper.aggregators.falcao.schemas:InputListarDecisoesFalcao"
        )
        COLECOES = atributo_sob_demanda("juscraper.aggregators.falcao.schemas:COLECOES")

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
        logger.info("FalcaoScraper initialized (sessionId=%s).", self.session_id)

    @cached_property
    def _catalogos(self) -> CatalogosLidos:
        return _opcoes_mod.CatalogosLidos()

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
        session.headers.update(_download_mod.DEFAULT_HEADERS)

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

        O TRT10, o TRT14 e o TRT16 (este só nos acórdãos) pararam de entrar na base em
        2026: a busca que alcança o período emite um ``BuscaIncompletaWarning``. Para
        conferir os outros, use :meth:`contar_por_tribunal`.

        ``relator``, ``orgao_julgador``, ``classe`` e ``prioridade`` são conferidos
        nas listas do site antes da busca, sem diferença de acento e de caixa. As
        listas da coleção vêm num pedido só, na primeira busca que filtra por um
        deles. A que não tem todos os nomes (a dos relatores, sempre) não os
        recusa: o nome fora dela vai como foi escrito, e um ``UserWarning`` traz os
        mais parecidos se a busca não trouxer nada.

        Args:
            pesquisa: Termo de busca livre (parâmetro ``texto``). Obrigatório.
                Palavras soltas trazem os documentos com qualquer uma delas, e
                ``AND``, ``E``, ``+`` e aspas em cada palavra não exigem todas. A
                frase entre aspas (``'"discriminação etária"'``) traz só os
                documentos com ela (medido em ``acordaos``, em 29/12/2026). Para
                exigir duas palavras soltas, busque a mais rara, com
                ``paginas=None``, e filtre a outra em ``inteiro_teor``, que
                ``precedentes`` não tem.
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

    def contar_por_tribunal(self, pesquisa: str | None = None, **kwargs: Any) -> pd.DataFrame:
        """Conta os documentos de cada tribunal numa coleção e num período, num pedido só.

        Use antes de coletar: compare o mês com o mesmo mês do ano anterior. O tribunal
        que parou de mandar decisões ao site aparece com ``0``, e a busca não avisa
        disso. São os números que o site mostra ao lado dos filtros, sem o teto de
        10.000 da contagem de :meth:`listar_decisoes`.

        Args:
            pesquisa: Termo de busca livre. ``None`` conta tudo o que há na coleção e no
                período. Palavras soltas contam os documentos com qualquer uma delas.
            **kwargs: [Filtros](../filtros.md#InputContarPorTribunalFalcao) de
                :class:`InputContarPorTribunalFalcao`. O período é o da data de juntada,
                e não o do julgamento.

        Returns:
            Uma linha por tribunal, na ordem do site, com ``tribunal`` (``TST``, ``TRT1``) e
                ``n``. O tribunal sem documento sai com ``0``.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Coleção fora do domínio, ou período em ``precedentes``.
            ValueError: Data inválida ou intervalo invertido.
            PaginaInesperadaError: Resposta sem a lista de tribunais, ou em que eles não
                somam o total da coleção.
            BuscaRecusadaError: O backend recusou a busca e disse por quê.
            InvalidJSONResponseError: Resposta 200 sem corpo JSON depois das tentativas
                do perfil ``listagem``.
            BotChallengeBlockedError: O WAF (CloudFront) bloqueou a requisição.
            requests.HTTPError: IP bloqueado por excesso de requisições (429 com espera de
                horas) ou recusa HTTP 400. O pedido conta para o limite diário do site.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> falcao = jus.scraper("falcao")
            >>> novembro = falcao.contar_por_tribunal(
            ...     data_juntada_inicio="2026-11-01", data_juntada_fim="2026-11-30")
            >>> novembro[novembro["n"] == 0]
        """
        schema = _schemas_mod.InputContarPorTribunalFalcao
        _datas_mod.converter_intervalo_usuario(kwargs, "data_juntada", schema.BACKEND_DATE_FORMAT)
        inp = _params.validar_entrada(
            schema, "FalcaoScraper.contar_por_tribunal()", {"pesquisa": pesquisa, **kwargs}
        )
        params = _download_mod.params_da_contagem(inp, session_id=self.session_id)
        resp = self._pedir_repetindo_a_falha_passageira(_download_mod.FILTROS_URL, params)
        return _download_mod.ler_contagem(exigir_json(resp, dict), inp.colecao)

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
        _pagination.recusar_diretorio_com_retomada(diretorio, inp.retomada)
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
        if _pagination.e_pasta_de_retomada(pasta):
            tabela_da_retomada = _pagination.tabela_da_retomada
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
        _pagination.recusar_alem_do_teto(inp.paginas_normalizadas, teto, tribunal="Falcao")
        _avisos_mod.avisar_tribunais_parados(inp)
        nomes = cache(partial(self._conferir_nomes, inp))
        # O nome recusado não deixa uma pasta vazia; a de ``retomada`` que já existe pode estar completa e não
        # pedir nada.
        if inp.retomada is None or not _pagination.e_pasta_de_retomada(inp.retomada):
            nomes()
        dividir = inp.paginas_normalizadas is None and inp.auto_chunk and inp.colecao != _avisos_mod.SEM_DATA_DE_JUNTADA
        if inp.retomada is not None:
            baixar_com_retomada = _pagination.baixar_com_retomada
            pasta = baixar_com_retomada(
                inp, tribunal="Falcao", metodo="listar_decisoes",
                opcoes=_retomada_mod.OpcoesDaPasta(identidade=_download_mod.filtros_ordenados(inp)),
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
            params = _download_mod.params_das_listas(inp.colecao, session_id=self.session_id)
            resp = self._pedir_repetindo_a_falha_passageira(_download_mod.FILTROS_URL, params)
            return _download_mod.ler_listas(exigir_json(resp, dict), inp.colecao)

        return _catalogo.conferir_nomes(
            {filtro: _schemas_mod.valores_do_filtro(getattr(inp, filtro)) for filtro in _download_mod.LISTAS},
            lambda filtro: _catalogo.ler_lista(self._catalogos, inp.colecao, filtro, ler),
            varios=True,
        )

    def _coletar_na_pasta(
        self, inp: InputListarDecisoesFalcao, retomada: Retomada | None, *, nomes: _Nomes, dividir: bool
    ) -> list:
        """Avisa só depois de abrir a pasta. A retomada completa não precisa da página inicial."""
        _avisos_mod.avisar_ordem_instavel(inp)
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
            return _pagination.Contagem(
                n_pags=total_paginas, n_resultados=total, resultados_por_pagina=inp.tamanho_pagina
            )

        baixar_paginas_pedidas = _pagination.baixar_paginas_pedidas
        try:
            paginas = baixar_paginas_pedidas(
                inp.paginas_normalizadas,
                partial(self._buscar_pagina, inp, nomes),
                contagem,
                _laco.OpcoesDoLaco[dict](
                    tribunal="Falcao",
                    ler_parcial=partial(_tabela_da_colecao, inp.colecao),
                    sleep_time=0,  # a espera fica em ``_buscar_pagina``: a página lida da pasta não espera
                    itens_da_pagina=_parse_mod.RESPOSTA.itens_da_pagina,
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
        _avisos_mod.avisar_alcance(inp, total, total_paginas, _limites())
        nomes().avisar_se_vazia(total)

    def _baixar_json(self, inp: InputListarDecisoesFalcao, destino: Path, nomes: _Nomes, *, dividir: bool) -> None:
        """Grava a menor página pedida antes de planejar a busca, para não a perder se faltar a contagem."""
        paginas = inp.paginas_normalizadas
        primeira = _pagination.menor_pagina(paginas)
        dados = self._buscar_pagina(inp, nomes, primeira)
        arquivo = destino / f"{inp.colecao}_{primeira:04d}.json"
        _download_mod.gravar_json(arquivo, dados)
        total, n_pags = self._total_da_resposta(dados, inp.tamanho_pagina)
        conferencia = _pagination.ConferenciaDePaginas(
            "Falcao", n_pags=n_pags, n_resultados=total, itens="documentos", resultados_por_pagina=inp.tamanho_pagina,
        )
        validas = _pagination.paginas_no_intervalo(paginas, n_pags, tribunal="Falcao")
        if not validas:
            arquivo.unlink()
            self._registrar_total(inp, nomes, total, n_pags)
            return
        try:
            conferencia.conferir_itens(primeira, _parse_mod.RESPOSTA.itens_da_pagina(dados))
        except PaginaInesperadaError:
            arquivo.unlink()
            raise

        if dividir and total > _ALCANCE:
            _avisos_mod.avisar_ordem_instavel(inp)
            resultado = self._baixar_integral(inp, nomes, destino=destino, primeira=dados)
            _gravar_paginas(destino, inp.colecao, resultado)
            return

        self._registrar_total(inp, nomes, total, n_pags)
        if len(validas) > 1:
            _avisos_mod.avisar_ordem_instavel(inp)

        descricao = f"Falcao/{inp.colecao}" if self.verbose else None
        for pagina in _pagination.paginas_restantes(validas, primeira, descricao=descricao):
            conteudo = self._buscar_pagina(inp, nomes, pagina)
            conferencia.conferir_itens(pagina, _parse_mod.RESPOSTA.itens_da_pagina(conteudo))
            _download_mod.gravar_json(destino / f"{inp.colecao}_{pagina:04d}.json", conteudo)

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
            dados = self._buscar_pagina(_download_mod.janela_da_busca(inp, inicio, fim), nomes, pagina)
            # Só na busca inteira: a janela da divisão por data pode vir vazia com o nome certo.
            if (inicio, fim) == (inp.data_juntada_inicio, inp.data_juntada_fim):
                nomes().avisar_se_vazia(_parse_mod.RESPOSTA.n_resultados(dados))
            if destino is not None:
                recebidas += 1
                _download_mod.gravar_json(destino / f"{inp.colecao}_{recebidas:06d}.json", dados)
            return dados

        def parse(paginas: list[dict]) -> pd.DataFrame:
            if destino is not None:
                _gravar_paginas(destino, inp.colecao, paginas)
            return _tabela_da_colecao(inp.colecao, paginas)

        busca = _divisao.BuscaComTeto(
            tribunal="Falcao",
            rotulo="data_juntada",
            teto=_ALCANCE,
            teto_da_contagem=_TETO_DA_CONTAGEM,
            por_pagina=inp.tamanho_pagina,
            piso=_schemas_mod.DATA_INICIO_PISO_DATE,
            buscar=buscar,
            **_divisao.leitores_json(_parse_mod.RESPOSTA),
            parse=parse,
            sleep_time=0,  # a espera fica em ``_buscar_pagina``
            data_do_item=_parse_mod.data_juntada,
            nota_da_divisao=_download_mod.NOTA_DO_BLOQUEIO,
        )
        baixar_com_teto = _divisao.baixar_com_teto
        return baixar_com_teto(
            busca, None, inp.data_juntada_inicio, inp.data_juntada_fim,
            _divisao.OpcoesDaColeta(auto_chunk=True, primeira=primeira, retomada=retomada),
        )

    def _buscar_pagina(self, inp: InputListarDecisoesFalcao, nomes: _Nomes, pagina: int) -> dict:
        params = _download_mod.build_pesquisa_params(
            inp, session_id=self.session_id, pagina=pagina, nomes=nomes().nomes
        )
        resp = self._pedir_repetindo_a_falha_passageira(_download_mod.SEARCH_URL, params, pagina)
        # O perfil ``listagem`` já retenta o corpo que não é JSON (``expect_json``); ``corpo_json`` cobre a
        # política que desliga essa retentativa. A página reconhecida é um objeto JSON com a lista ``documentos``.
        pagina_lida = _pagination.exigir_pagina(
            corpo_json(resp), _pesquisa_esperada(), pagina=pagina, url=resp.url
        )
        return cast(dict, pagina_lida)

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
                        on_response=partial(_download_mod.verificar_resposta, pagina=pagina),
                    )
            except _download_mod.FalhaPassageiraDoBackendError as erro:
                resposta = erro.response
                # INFO, e não WARNING: em 05/12/2026 quase metade dos pedidos passava por aqui.
                logger.info(
                    "Falcao: HTTP 400 %r no pedido %s (%d/%d).",
                    _download_mod.FALHA_PASSAGEIRA, pedido, tentativa, _TENTATIVAS_NA_FALHA_PASSAGEIRA,
                )
                intervalo = max(self.sleep_time, min(tentativa, _ESPERA_MAXIMA_NA_FALHA_PASSAGEIRA))
        raise _download_mod.FalhaPassageiraDoBackendError(
            f"O backend do Falcao respondeu HTTP 400 {_download_mod.FALHA_PASSAGEIRA!r} em "
            f"{_TENTATIVAS_NA_FALHA_PASSAGEIRA} pedidos seguidos {pedido}. A falha é do backend, não dos filtros: "
            "repita a chamada mais tarde (com retomada=, só as páginas que faltam são pedidas).",
            response=resposta,
        )

    @staticmethod
    def _validar_input(
        pesquisa: str | None, paginas: int | np.integer | list | range | None, kwargs: dict, metodo: str,
    ) -> InputListarDecisoesFalcao:
        """Coage e valida datas e instancia o schema."""
        kwargs = dict(kwargs)
        schema = _schemas_mod.InputListarDecisoesFalcao
        _datas_mod.converter_intervalo_usuario(kwargs, "data_juntada", schema.BACKEND_DATE_FORMAT)
        inp = _params.validar_entrada(
            schema, metodo, {"pesquisa": pesquisa, "paginas": _params.normalize_paginas(paginas), **kwargs}
        )
        # A coleta integral e a retomável não usam a relevância, que varia (ver ``listar_decisoes``).
        integral_ou_retomavel = inp.paginas_normalizadas is None or inp.retomada is not None
        if inp.ordenacao is None and inp.colecao != _avisos_mod.SEM_DATA_DE_JUNTADA and integral_ou_retomavel:
            inp = inp.model_copy(update={"ordenacao": _ORDEM_DE_COLETA})
        return inp

    @staticmethod
    def _total_da_resposta(dados: dict, tamanho_pagina: int) -> tuple[int, int]:
        """``quantidadeTotal`` e as páginas que o backend entrega; sem a contagem, ``PaginaInesperadaError``."""
        contagem = _parse_mod.RESPOSTA.contagem(dados, resultados_por_pagina=tamanho_pagina, tribunal="Falcao")
        total = contagem.n_resultados
        # As páginas da contagem não valem: o backend só entrega os ``_ALCANCE`` primeiros documentos.
        return total, FalcaoScraper._total_paginas(total, tamanho_pagina)

    @staticmethod
    def _total_paginas(total: int, tamanho_pagina: int) -> int:
        """As páginas de uma busca de ``total`` documentos que o backend entrega (``_ALCANCE``)."""
        return max(1, math.ceil(min(total, _ALCANCE) / tamanho_pagina))


def _limites() -> Limites:
    """Os limites do backend, lidos a cada chamada: os contratos os reduzem neste módulo."""
    return _avisos_mod.Limites(_ALCANCE, _TETO_DA_CONTAGEM)


def _tabela_da_colecao(colecao: str, paginas: list[dict]) -> pd.DataFrame:
    """O DataFrame das páginas de uma coleção: a tabela de cada página da pasta de ``retomada``."""
    return _tabela((dados, colecao) for dados in paginas)


def _tabela(paginas: Iterable[tuple[dict, str]]) -> pd.DataFrame:
    """O DataFrame de pares (página, coleção), com as colunas de :meth:`FalcaoScraper.listar_decisoes_parse`."""
    return _parse_mod.tabela_de_documentos(
        [linha for dados, colecao in paginas for linha in _parse_mod.parse_documentos(dados, colecao)]
    )


def _gravar_paginas(destino: Path, colecao: str, paginas: list[dict]) -> None:
    """Regrava as páginas em ordem, de ``{colecao}_0001.json`` em diante (com mais dígitos acima de 9999)."""
    # ``destino`` é da coleta: saem as páginas gravadas na chegada, ainda com os repetidos entre janelas.
    _download_mod.apagar_paginas(destino, colecao)
    largura = max(4, len(str(len(paginas))))
    for numero, dados in enumerate(paginas, start=1):
        _download_mod.gravar_json(destino / f"{colecao}_{numero:0{largura}d}.json", dados)
