"""O que o STF publica pronto em arquivo, fora da busca de jurisprudência: os informativos e as estatísticas."""
from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Literal

from juscraper.common.sob_demanda import modulo_sob_demanda, pd
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import HTTPScraper

if TYPE_CHECKING:
    from juscraper.core import tabelas as _tabelas
    from juscraper.utils import params as _params

    from . import estatisticas as _estatisticas
    from . import informativos as _informativos
    from . import schemas as _schemas
else:
    _tabelas = modulo_sob_demanda("juscraper.core.tabelas")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _estatisticas = modulo_sob_demanda("juscraper.courts.stf.estatisticas")
    _informativos = modulo_sob_demanda("juscraper.courts.stf.informativos")
    _schemas = modulo_sob_demanda("juscraper.courts.stf.schemas")

# Tira os cabeçalhos da API de jurisprudência, que a sessão manda por padrão.
_HEADERS_DE_ARQUIVO = {"Accept": "*/*", "Origin": None, "Referer": None}
# Como começam a planilha e a página salva.
_INICIO_DOS_ARQUIVOS = (b"PK\x03\x04", b"MIME-Version:")


class PublicacoesMixin(HTTPScraper):
    """Os arquivos do site do STF, cada um baixado uma vez por raspador."""

    @functools.cached_property
    def _arquivos_baixados(self) -> dict[str, bytes]:
        return {}

    def _arquivo_publicado(self, url: str) -> bytes:
        """O conteúdo do arquivo, pedido só na primeira vez que este raspador o usa."""
        if url not in self._arquivos_baixados:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry("GET", url, perfil="documento", headers=_HEADERS_DE_ARQUIVO)
            if not resposta.content.startswith(_INICIO_DOS_ARQUIVOS):
                raise PaginaInesperadaError(
                    f"STF: {url} respondeu {resposta.headers.get('Content-Type')!r} no lugar do arquivo; "
                    "tente de novo mais tarde.",
                    tribunal="STF", etapa="arquivo", url=url,
                )
            self._arquivos_baixados[url] = resposta.content
        return self._arquivos_baixados[url]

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
        return _informativos.parse_informativos(self._arquivo_publicado(_informativos.INFORMATIVOS_URL))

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
        conteudo = self._arquivo_publicado(_estatisticas.SERIES[inp.serie].url)
        return _tabelas.tabela(
            _estatisticas.parse_estatisticas(conteudo, inp.serie), _estatisticas.COLUNAS_ESTATISTICAS
        )
