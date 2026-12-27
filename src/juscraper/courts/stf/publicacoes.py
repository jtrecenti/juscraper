"""O que o STF publica fora da busca de jurisprudência: os informativos, as estatísticas e as notícias."""
from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Any, Literal, TypeVar

from juscraper.common.sob_demanda import modulo_sob_demanda, np, pd, requests
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import HTTPScraper

if TYPE_CHECKING:
    from collections.abc import Callable

    from juscraper.core import planilha as _planilha
    from juscraper.core import tabelas as _tabelas
    from juscraper.utils import pagination as _pagination
    from juscraper.utils import params as _params
    from juscraper.utils.pagination import Retomada
    from juscraper.utils.pagination import laco as _laco
    from juscraper.utils.pagination import repasse as _repasse
    from juscraper.utils.pagination import retomada as _retomada

    from . import estatisticas as _estatisticas
    from . import informativos as _informativos
    from . import noticias as _noticias
    from . import schemas as _schemas
    from .schemas import InputListarNoticiasSTF
else:
    _planilha = modulo_sob_demanda("juscraper.core.planilha")
    _tabelas = modulo_sob_demanda("juscraper.core.tabelas")
    _laco = modulo_sob_demanda("juscraper.utils.pagination.laco")
    _repasse = modulo_sob_demanda("juscraper.utils.pagination.repasse")
    _retomada = modulo_sob_demanda("juscraper.utils.pagination.retomada")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _estatisticas = modulo_sob_demanda("juscraper.courts.stf.estatisticas")
    _informativos = modulo_sob_demanda("juscraper.courts.stf.informativos")
    _noticias = modulo_sob_demanda("juscraper.courts.stf.noticias")
    _schemas = modulo_sob_demanda("juscraper.courts.stf.schemas")

_T = TypeVar("_T")

# Tiram os cabeçalhos da API de jurisprudência, que a sessão manda por padrão.
_HEADERS_DAS_NOTICIAS = {"Accept": "application/json", "Origin": None, "Referer": None}
_HEADERS_DE_ARQUIVO = {"Accept": "*/*", "Origin": None, "Referer": None}
_INICIO_DA_PAGINA_SALVA = b"MIME-Version:"


class PublicacoesMixin(HTTPScraper):
    """Os arquivos do site do STF, cada um baixado uma vez por raspador, e as notícias."""

    @functools.cached_property
    def _arquivos_baixados(self) -> dict[str, bytes]:
        return {}

    def _baixar_publicado(self, url: str) -> bytes:
        """O arquivo cru, num pedido; levanta quando o site responde outra coisa."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            resposta = self._request_with_retry("GET", url, perfil="documento", headers=_HEADERS_DE_ARQUIVO)
        if not resposta.content.startswith((_planilha.INICIO_DO_ZIP, _INICIO_DA_PAGINA_SALVA)):
            raise PaginaInesperadaError(
                f"STF: {url} respondeu {resposta.headers.get('Content-Type')!r} no lugar do arquivo; "
                "tente de novo mais tarde.",
                tribunal="STF", etapa="arquivo", url=url,
            )
        return resposta.content

    def _ler_publicado(self, url: str, ler: Callable[[bytes], _T]) -> _T:
        """O arquivo lido por ``ler``, pedido só na primeira vez que este raspador o usa.

        Só fica guardado o arquivo que ``ler`` conseguiu ler: o que veio cortado é
        pedido de novo na próxima chamada.
        """
        conteudo = self._arquivos_baixados.get(url) or self._baixar_publicado(url)
        try:
            lido = ler(conteudo)
        except PaginaInesperadaError:
            raise
        except (ValueError, LookupError) as erro:
            raise PaginaInesperadaError(
                f"STF: {url} veio cortado ou mudou de formato ({erro}).", tribunal="STF", etapa="arquivo", url=url,
            ) from erro
        self._arquivos_baixados[url] = conteudo
        return lido

    def listar_informativos(self) -> pd.DataFrame:
        """Lista os julgados de todos os Informativos do STF, desde o nº 1, de agosto de 1995.

        Vem da planilha que o STF publica, num pedido só (cerca de 9 MB). O mesmo
        raspador não a baixa de novo; para ver um informativo que saiu depois,
        crie outro. Os filtros ficam por conta do pandas, como no exemplo.

        Raises:
            PaginaInesperadaError: O site respondeu outra coisa no lugar da planilha,
                ou ela mudou de formato.
            requests.HTTPError: O arquivo não está mais no endereço.

        Returns:
            Uma linha por julgado, do informativo mais novo para o mais antigo:
                ``informativo`` (o número), ``processo`` (``"ADI 2945"``), ``classe``,
                ``numero``, ``incidente_julgamento`` (``AgR``, ``MC``), ``uf``,
                ``data_julgamento``, ``relator``, ``relator_acordao``,
                ``orgao_julgador``, ``tipo_julgamento`` (``Presencial`` ou
                ``Virtual``), ``situacao_julgamento``, ``titulo``, ``tese``,
                ``resumo``, ``noticia``, ``noticia_completa``, ``ramo_direito``,
                ``materia``, ``repercussao_geral``, ``tema_repercussao_geral``,
                ``legislacao``, ``ods``, ``covid_19`` e ``observacao``. O mesmo
                processo aparece em mais de uma linha quando saiu em mais de um
                informativo. ``resumo`` só há nos mais novos.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> informativos = stf.listar_informativos()
            >>> penais = informativos[informativos["ramo_direito"].str.contains("Direito Penal", na=False)]
        """
        return self._ler_publicado(_informativos.INFORMATIVOS_URL, _informativos.parse_informativos)

    def listar_estatisticas(
        self, serie: Literal["movimento", "classes", "controle_concentrado"] = "movimento"
    ) -> pd.DataFrame:
        """Lista as estatísticas oficiais do STF por ano, uma série por chamada, num pedido só.

        Args:
            serie: ``movimento`` traz os processos recebidos, distribuídos e julgados
                e os acórdãos publicados desde 1940; ``classes``, os processos de cada
                classe, de 1990 a 2020; ``controle_concentrado``, as ADI, ADC, ADO e
                ADPF autuadas, baixadas e decididas desde 1988, e o resultado das
                decisões finais desde 2000.

        Os números são os que o STF publicou, sem conta nem correção, e cada série
        tem limites próprios, descritos na [página do STF](../stf.md): o arquivo do
        movimento não traz 2020 a 2023, e as séries não batem entre si. O mesmo
        raspador não baixa de novo o arquivo que já baixou.

        Raises:
            ValidationError: ``serie`` que não existe.
            PaginaInesperadaError: O site respondeu outra coisa no lugar do arquivo,
                o arquivo mudou de formato ou uma soma dele não confere.
            requests.HTTPError: O arquivo não está mais no endereço.

        Returns:
            Uma linha por número: ``ano``, ``indicador`` (``recebidos``,
                ``distribuidos``...), ``classe`` (vazia em ``movimento``),
                ``resultado`` (só em ``decisoes_finais_por_resultado``), ``n`` e
                ``ano_em_curso``, que é ``True`` no ano que ainda corria quando o STF
                gerou o arquivo e por isso está incompleto. O número que o STF deixou
                em branco não tem linha.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> movimento = stf.listar_estatisticas()
            >>> movimento.pivot(index="ano", columns="indicador", values="n")
        """
        inp = _params.validar_entrada(
            _schemas.InputListarEstatisticasSTF, "STFScraper.listar_estatisticas()", {"serie": serie}
        )
        linhas = self._ler_publicado(
            _estatisticas.SERIES[inp.serie].url,
            lambda conteudo: _estatisticas.parse_estatisticas(conteudo, inp.serie),
        )
        return _tabelas.tabela(linhas, _estatisticas.COLUNAS_ESTATISTICAS)

    def listar_noticias(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Lista as notícias do portal do STF, com o texto inteiro, da mais nova para a mais antiga.

        O portal tem notícias desde 22/01/2001: eram 65.550 em 27/12/2026, em páginas
        de 100. Sem termo nem período, são mais de 650 pedidos.

        Args:
            pesquisa: Palavras seguidas a procurar no título, no resumo e no texto
                (``"ADI 3510"`` acha ``"(ADI) 3510"`` e ``"ADI 3.510"``). O portal
                acha as notícias com as palavras em qualquer lugar, e o método tira
                as que não as têm seguidas. ``None`` traz todas.
            paginas: Páginas 1-based da busca do portal; com ``pesquisa``, cada
                uma pode dar menos de 100 linhas. ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputListarNoticiasSTF) de :class:`InputListarNoticiasSTF`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Data ilegível ou início depois do fim.
            InvalidJSONResponseError: Resposta sem a lista de notícias.
            PaginaInesperadaError: Resposta sem a contagem, ou página dentro do
                total vazia ou repetida.
            ColetaParcialError: Falha depois de outra página lida; ``.resultado``
                traz as notícias baixadas, com as que ``pesquisa`` tiraria.

        Returns:
            Uma linha por notícia: ``id_noticia``, ``data_publicacao``,
                ``data_hora_publicacao``, ``titulo``, ``resumo`` (vazio em boa parte
                delas), ``texto`` (um parágrafo por linha) e ``url``. A agenda do
                presidente saía como notícia e vem junto.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> df = stf.listar_noticias("ADI 3510")
            >>> maio = stf.listar_noticias(data_publicacao_inicio="01/05/2008", data_publicacao_fim="31/05/2008")
        """
        schema = _schemas.InputListarNoticiasSTF
        datas = ("data_publicacao_inicio", "data_publicacao_fim")
        if kwargs.get("retomada") is not None and all(kwargs.get(data) is None for data in datas):
            # Com o início, o pipeline fixa na pasta o fim aberto: a notícia de amanhã não muda o total de hoje.
            kwargs["data_publicacao_inicio"] = schema.PISO_DA_DATA
        inp = _params.apply_input_pipeline_search(
            schema, "STFScraper.listar_noticias()", pesquisa=pesquisa, paginas=paginas, kwargs=kwargs,
        )
        brutos = _pagination.baixar_com_retomada(
            inp, tribunal="STF", metodo="listar_noticias",
            baixar=lambda retomada: self._baixar_noticias(inp, retomada),
            opcoes=_retomada.OpcoesDaPasta(identidade={"tamanho_pagina": _noticias.POR_PAGINA}),
        )
        df = _pagination.tabela_da_retomada(
            brutos, _noticias.tabela_de_noticias, tribunal="STF", metodo="listar_noticias"
        )
        return _noticias.filtrar_pelo_termo(df, inp.pesquisa) if inp.pesquisa else df

    def _baixar_noticias(self, inp: InputListarNoticiasSTF, retomada: Retomada | None) -> list[dict[str, Any]]:
        def pedir(pagina: int, **params: str) -> dict[str, Any]:
            return _noticias.ler_resposta(self._request_with_retry(
                "GET", _noticias.NOTICIAS_URL, params=_noticias.build_noticias_params(inp, pagina) | params,
                perfil="noticias", headers=_HEADERS_DAS_NOTICIAS,
            ))

        def buscar(pagina: int) -> dict[str, Any]:
            try:
                return pedir(pagina)
            except requests.HTTPError as erro:
                if pagina == 1 or not _noticias.e_alem_da_ultima(erro):
                    raise
            # A resposta da página que não existe vem sem o total: a primeira o diz.
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                return {**pedir(1, _fields="id"), "noticias": []}

        return _pagination.baixar_paginas_pedidas(
            inp.paginas_normalizadas,
            buscar,
            functools.partial(
                _noticias.RESPOSTA.contagem, resultados_por_pagina=_noticias.POR_PAGINA, tribunal="STF"
            ),
            _laco.OpcoesDoLaco(
                tribunal="STF",
                ler_parcial=_noticias.tabela_de_noticias,
                sleep_time=self.sleep_time,
                itens_da_pagina=_noticias.RESPOSTA.itens_da_pagina,
                itens="notícias",
                retomada=retomada,
                intervalo=self.intervalo_entre_pedidos,
                # Notícias do mesmo minuto não têm ordem certa, e uma pode sair em duas páginas no lugar de outra.
                repasse=_repasse.Repasse(1, _noticias.RESPOSTA.lista),
            ),
        )
