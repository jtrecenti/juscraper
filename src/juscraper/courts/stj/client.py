"""Raspador dos acórdãos do Superior Tribunal de Justiça (STJ), pelos dados abertos do tribunal."""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator, Mapping
from itertools import chain
from pathlib import Path
from typing import Any, ClassVar, NamedTuple, TypeVar

import requests
from tqdm import tqdm

from juscraper.common.avisos import avisar
from juscraper.common.caminhos import pasta_de_cache
from juscraper.common.datas import converter_intervalo_usuario, ler_data_e_hora_iso
from juscraper.common.opcoes import Opcao, Opcoes
from juscraper.common.sob_demanda import pd
from juscraper.core.anti_bot import conferir_desafio_cloudflare
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.download import baixar_arquivo
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.tabelas import tabela
from juscraper.utils.cache_de_arquivos import ArquivoRemoto, CacheDeArquivos
from juscraper.utils.lote import DownloadEmLote, baixar_em_lote, rotulo_da_linha
from juscraper.utils.pagination import Chamada
from juscraper.utils.params import normalize_datas, pop_datas_canonicas, validar_entrada

from .catalogo import BASE_URL, CATALOGO_URL, arquivos_do_catalogo, conjunto_do_orgao
from .exceptions import OrgaoForaDoCacheError, PrimeiroDownloadWarning
from .indice import Filtros, IndiceDeEspelhos
from .inteiro_teor import INTEIRO_TEOR_URL, ler_acordao, pdf_da_resposta
from .parse import tabela_de_espelhos
from .pesquisa import conferir_sqlite, traduzir
from .schemas import (
    ORGAOS,
    InputAtualizarEspelhosSTJ,
    InputBaixarAcordaosSTJ,
    InputContarDecisoesSTJ,
    InputListarDecisoesSTJ,
    _InputFiltrosSTJ,
)

logger = logging.getLogger("juscraper.stj")

COLUNAS_DA_ATUALIZACAO = [
    "orgao_julgador", "arquivo", "tamanho", "data_atualizacao", "data_hora_atualizacao", "situacao",
]

_LOTE_ACORDAOS = DownloadEmLote(
    origem="listar_decisoes",
    colunas=("numero_registro", "data_publicacao"),
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "numero_registro"),
    sinal_nao_encontrado="o STJ não tem acórdão com esse registro e essa data de publicação",
)

_NOMES = {opcao.valor: opcao.nome for opcao in ORGAOS.opcoes}

_Input = TypeVar("_Input", bound=_InputFiltrosSTJ)


class _Busca(NamedTuple):
    """A busca pronta: os índices dos órgãos pedidos e o que filtrar em cada um."""

    indices: list[IndiceDeEspelhos]
    filtros: Filtros


def _em_mb(tamanho: int) -> str:
    return f"{tamanho / 1e6:.0f} MB" if tamanho >= 1e6 else f"{tamanho / 1e3:.0f} kB"


def _do_indice(indices: list[IndiceDeEspelhos], filtro: str, nomes: list[str] | None) -> list[str] | None:
    """Os ``nomes`` digitados como o STJ os escreve nos órgãos pedidos."""
    if nomes is None:
        return None
    valores = sorted(set(chain.from_iterable(indice.valores(filtro) for indice in indices)))
    # O nome sem o parêntese leva também "LÁZARO GUIMARÃES (DESEMBARGADOR CONVOCADO DO TRF 5ª REGIÃO)".
    opcoes = [Opcao(valor, valor, apelidos=(valor.split(" (")[0],)) for valor in valores]
    return Opcoes(opcoes, rotulo="STJ", filtro=filtro, onde="nos espelhos dos órgãos pedidos").valores(nomes)


class STJScraper(PastaDeDownloadMixin, HTTPScraper):
    """Raspador do STJ: os espelhos dos acórdãos, dos dados abertos do tribunal, e o PDF do inteiro teor.

    O STJ publica os espelhos em arquivos, por órgão julgador. A primeira busca
    num órgão baixa os arquivos dele para o computador, e as seguintes baixam só
    o que o tribunal publicou ou alterou desde então. A busca roda no
    computador, sem passar pela pesquisa de jurisprudência do site.
    """

    BASE_URL = BASE_URL

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "catalogo": RequestPolicy(timeout=60, expect_json=True),
        # O prazo vale por leitura do socket: o maior arquivo passa de 100 MB.
        "espelhos": RequestPolicy(timeout=(30, 120)),
        "documento": RequestPolicy(timeout=(30, 180)),
    }

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        cache_path: str | Path | None = None,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Intervalo mínimo, em segundos, entre o fim de um pedido
                e o começo do seguinte.
            download_path: Pasta dos PDFs baixados; ``None`` usa uma temporária.
            cache_path: Pasta dos espelhos e do índice da busca, que ficam de uma
                sessão para a outra; ``None`` usa ``~/.cache/juscraper/stj`` (ou
                ``$XDG_CACHE_HOME/juscraper/stj``).
            **kwargs: Repassados a :class:`~juscraper.core.http.HTTPScraper`
                (``politica``); nome desconhecido levanta ``TypeError``.
        """
        super().__init__("STJ", sleep_time=sleep_time, **kwargs)
        self.set_download_path(download_path)
        self.cache_path = Path(cache_path).expanduser() if cache_path is not None else pasta_de_cache("stj")
        self._conferidos: set[str] = set()

    def listar_decisoes(
        self, pesquisa: str | None = None, *, orgao_julgador: str | list[str], **kwargs: Any
    ) -> pd.DataFrame:
        """Busca nos espelhos dos acórdãos do STJ, no computador.

        Args:
            pesquisa: Termos procurados na ementa, na decisão e nos campos de
                indexação do espelho (não no inteiro teor), sem diferença de acento nem de
                maiúscula. Palavras soltas são todas exigidas; valem ``e``,
                ``ou``, ``não``, parênteses, aspas para a expressão exata e
                ``$`` no fim da palavra (``terceiriz$``). ``None`` traz tudo o
                que os filtros selecionam.
            orgao_julgador: Um órgão (``"Terceira Turma"``, ``"3ª Turma"``), uma
                lista deles ou ``"todos"``.
            **kwargs: [Filtros](../filtros.md#InputListarDecisoesSTJ) de :class:`InputListarDecisoesSTJ`.

        O primeiro uso de um órgão avisa o tamanho (``PrimeiroDownloadWarning``) e
        baixa os arquivos dele; o download interrompido continua de onde parou.

        Raises:
            TypeError: Filtro desconhecido, ou falta ``orgao_julgador``.
            ValidationError: Filtro inválido.
            ValueError: ``pesquisa`` que não se lê (também a com ``adj`` ou
                ``prox``, que só existem no site); data inválida; classe ou
                relator que os órgãos pedidos não têm, com os nomes mais parecidos.
            OrgaoForaDoCacheError: ``atualizar=False`` com órgão nunca baixado, ou cujo
                primeiro download não terminou.
            PastaRecusadaError: A pasta do cache está em uso por outra execução ou corrompida.
            requests.ConnectionError: O download não terminou; repetir a chamada o continua.

        Returns:
            Uma linha por espelho, do julgamento mais recente ao mais antigo. O
                STJ só faz espelho do acórdão que traz novidade à jurisprudência:
                os de mesmo teor aparecem em ``acordaos_similares``, e a contagem
                não é a de acórdãos julgados. ``numero_registro`` e
                ``data_publicacao`` vão para :meth:`baixar_acordaos`.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stj = jus.scraper("stj")
            >>> df = stj.listar_decisoes('"dano moral" voo$', orgao_julgador="Terceira Turma",
            ...                          data_julgamento_inicio="01/01/2024")
        """
        kwargs["orgao_julgador"] = orgao_julgador
        busca = self._preparar(InputListarDecisoesSTJ, "STJScraper.listar_decisoes()", pesquisa, kwargs)
        return tabela_de_espelhos(chain.from_iterable(indice.buscar(busca.filtros) for indice in busca.indices))

    def contar_decisoes(
        self, pesquisa: str | None = None, *, orgao_julgador: str | list[str], **kwargs: Any
    ) -> dict[str, int]:
        """Conta os espelhos de uma busca, sem montar a tabela.

        Args:
            pesquisa: Termos, como em :meth:`listar_decisoes`.
            orgao_julgador: Um órgão, uma lista deles ou ``"todos"``.
            **kwargs: [Filtros](../filtros.md#InputContarDecisoesSTJ) de :class:`InputContarDecisoesSTJ`.

        Raises:
            TypeError: Filtro desconhecido, ou falta ``orgao_julgador``.
            ValidationError: Filtro inválido.
            ValueError: Como em :meth:`listar_decisoes`.
            OrgaoForaDoCacheError: Como em :meth:`listar_decisoes`.

        Returns:
            ``{"acordaos": n}``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stj = jus.scraper("stj")
            >>> stj.contar_decisoes("terceiriz$", orgao_julgador="todos")["acordaos"]
        """
        kwargs["orgao_julgador"] = orgao_julgador
        busca = self._preparar(InputContarDecisoesSTJ, "STJScraper.contar_decisoes()", pesquisa, kwargs)
        return {"acordaos": sum(indice.contar(busca.filtros) for indice in busca.indices)}

    def atualizar_espelhos(self, orgao_julgador: str | list[str]) -> pd.DataFrame:
        """Baixa os espelhos novos ou alterados dos órgãos, sem buscar nada.

        A busca já faz isso uma vez por raspador; use este método para deixar o
        cache pronto antes, ou para conferir de novo o portal com o mesmo raspador.

        Args:
            orgao_julgador: Um órgão, uma lista deles ou ``"todos"``.

        Raises:
            ValidationError: Órgão desconhecido.
            PastaRecusadaError: A pasta do cache está em uso por outra execução ou corrompida.
            PaginaInesperadaError: O catálogo do portal veio sem os arquivos.
            requests.ConnectionError: O download não terminou; repetir a chamada o continua.

        Returns:
            Uma linha por arquivo do portal: ``orgao_julgador``, ``arquivo``,
                ``tamanho`` em bytes, ``data_atualizacao``, ``data_hora_atualizacao``
                e ``situacao``: ``novo``, ``alterado`` ou ``inalterado`` (que não foi baixado).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stj = jus.scraper("stj")
            >>> arquivos = stj.atualizar_espelhos(["Terceira Turma", "Quarta Turma"])
        """
        inp = InputAtualizarEspelhosSTJ.model_validate({"orgao_julgador": orgao_julgador})
        conferir_sqlite()
        return tabela(self._atualizar(inp.orgao_julgador), COLUNAS_DA_ATUALIZACAO)

    def baixar_acordao(
        self, numero_registro: str, data_publicacao: object, diretorio: str | Path | None = None
    ) -> str:
        """Baixa o PDF do inteiro teor de um acórdão.

        Um pedido por acórdão, a ``sleep_time`` segundos ou mais do anterior. O
        PDF que já está no destino volta sem pedido. Os antigos são digitalizações.

        Args:
            numero_registro: A coluna ``numero_registro`` do :meth:`listar_decisoes`.
            data_publicacao: A coluna ``data_publicacao``, como data ou texto (``"12/11/2020"``).
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O PDF
                vai para ``<diretorio>/acordaos/<registro>_<AAAAMMDD>.pdf``.

        Raises:
            AcordaoInvalidoError: Registro ou data que não serve; nada é pedido. Subclasse de ``ValueError``.
            AcordaoNaoEncontradoError: O STJ não tem o acórdão.
            AcordaoIndisponivelError: O STJ respondeu sem PDF; nada é gravado.
            BotChallengeBlockedError: O Cloudflare desafiou o pedido.

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stj = jus.scraper("stj")
            >>> caminho = stj.baixar_acordao("201902820898", "12/11/2020")
        """
        registro, publicacao = ler_acordao(numero_registro, data_publicacao)

        def pedir() -> bytes:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry(
                    "GET",
                    INTEIRO_TEOR_URL,
                    params={"num_registro": registro, "dt_publicacao": f"{publicacao:%d/%m/%Y}"},
                    perfil="documento",
                    on_response=lambda resp: conferir_desafio_cloudflare(resp, "STJ"),
                )
            return pdf_da_resposta(resposta, registro, publicacao)

        destino = Path(diretorio or self.download_path) / "acordaos" / f"{registro}_{publicacao:%Y%m%d}.pdf"
        return baixar_arquivo(destino, pedir)

    def baixar_acordaos(
        self, decisoes: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o PDF do inteiro teor de cada linha do :meth:`listar_decisoes`; ver :meth:`baixar_acordao`.

        Baixa todas as linhas que recebe: filtre antes a tabela. A linha cujo PDF
        já está em ``diretorio`` não faz pedido, e a falha de uma linha não
        interrompe o lote.

        Args:
            decisoes: Saída de :meth:`listar_decisoes`, inteira ou filtrada, ou
                tabela com as colunas ``numero_registro`` e ``data_publicacao``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: repetir a chamada pede só as
                linhas que faltam, que falharam por motivo passageiro ou cujo
                PDF não está mais no caminho gravado.

        Raises:
            pydantic.ValidationError: ``decisoes`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.

        Returns:
            As linhas da entrada com ``caminho_acordao`` (``None`` na falha) e
                ``motivo_falha``: ``entrada_invalida``, ``nao_encontrado``, ``nao_pdf`` ou um
                motivo de rede de :data:`~juscraper.core.failures.MOTIVOS_FALHA`,
                num ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stj = jus.scraper("stj")
            >>> df = stj.listar_decisoes("transexual$", orgao_julgador="Quarta Turma")
            >>> df = stj.baixar_acordaos(df.head(5), diretorio="stj")
        """
        inp = InputBaixarAcordaosSTJ(decisoes=decisoes, diretorio=diretorio, retomada=retomada)
        return baixar_em_lote(
            inp.decisoes,
            lambda linha: self.baixar_acordao(linha.numero_registro, linha.data_publicacao, inp.diretorio),
            _LOTE_ACORDAOS,
            Chamada("STJ", "STJScraper.baixar_acordaos"),
            inp=inp,
        )

    def _preparar(self, schema: type[_Input], metodo: str, pesquisa: str | None, kwargs: dict[str, Any]) -> _Busca:
        """Valida a entrada, põe os órgãos em dia e resolve os nomes; nada é pedido se a entrada não serve."""
        datas = normalize_datas(**kwargs)
        pop_datas_canonicas(kwargs)
        limites = {
            eixo: converter_intervalo_usuario(datas, f"data_{eixo}", schema.BACKEND_DATE_FORMAT)
            for eixo in ("julgamento", "publicacao")
        }
        informadas = {nome: valor for nome, valor in datas.items() if valor is not None}
        inp = validar_entrada(schema, metodo, {"pesquisa": pesquisa, **informadas, **kwargs})
        conferir_sqlite()
        expressao = traduzir(inp.pesquisa) if inp.pesquisa else None
        indices = self._indices(inp.orgao_julgador, atualizar=inp.atualizar)
        filtros = Filtros(
            expressao=expressao,
            classe=_do_indice(indices, "classe", inp.classe),
            relator=_do_indice(indices, "relator", inp.relator),
            **limites,
        )
        return _Busca(indices, filtros)

    def _cache(self, orgao: str) -> CacheDeArquivos:
        return CacheDeArquivos(self.cache_path / orgao)

    def _indice(self, orgao: str) -> IndiceDeEspelhos:
        return IndiceDeEspelhos(self._cache(orgao))

    def _indices(self, orgaos: list[str], *, atualizar: bool) -> list[IndiceDeEspelhos]:
        """O índice de cada órgão; com ``atualizar``, conferido no portal uma vez por raspador."""
        if atualizar:
            self._atualizar([orgao for orgao in orgaos if orgao not in self._conferidos])
        indices = [self._indice(orgao) for orgao in orgaos]
        if faltam := [_NOMES[indice.cache.pasta.name] for indice in indices if not indice.pronto()]:
            raise OrgaoForaDoCacheError(
                f"STJ: os espelhos de {', '.join(faltam)} ainda não estão completos em {self.cache_path}. Busque sem "
                "atualizar=False para baixar o que falta."
            )
        for indice in indices:
            if not indice.em_dia():  # chegou arquivo novo, e a sessão caiu antes do índice
                with indice.cache.atualizando():
                    indice.atualizar()
        if ilegiveis := [str(indice.cache.pasta / nome) for indice in indices for nome in indice.ilegiveis()]:
            avisar(
                f"STJ: o portal publicou arquivo que não se lê, e os espelhos dele ficam fora da busca: "
                f"{', '.join(ilegiveis)}. Se o portal o corrigir, a próxima atualização o baixa de novo."
            )
        return indices

    def _atualizar(self, orgaos: list[str]) -> list[dict[str, Any]]:
        """Baixa e indexa o que falta de cada órgão; devolve uma linha por arquivo do portal."""
        do_portal = {orgao: self._arquivos_do_portal(orgao) for orgao in orgaos}
        pendentes = {orgao: self._cache(orgao).pendentes(arquivos) for orgao, arquivos in do_portal.items()}
        faltam = {
            orgao: sum(map(self._cache(orgao).falta_baixar, arquivos)) for orgao, arquivos in pendentes.items()
        }
        if novos := [orgao for orgao in orgaos if faltam[orgao] and not self._indice(orgao).pronto()]:
            avisar(
                f"STJ: o primeiro uso de {', '.join(_NOMES[orgao] for orgao in novos)} baixa "
                f"{_em_mb(sum(faltam[orgao] for orgao in novos))} de espelhos para {self.cache_path}. As próximas "
                "buscas baixam só o que o tribunal publicar ou alterar.",
                PrimeiroDownloadWarning,
            )
        linhas = []
        total = sum(faltam.values())
        with tqdm(total=total, desc="STJ: espelhos", unit="B", unit_scale=True, disable=not total) as barra:
            for orgao in orgaos:
                linhas += self._atualizar_orgao(orgao, do_portal[orgao], barra)
        return linhas

    def _atualizar_orgao(self, orgao: str, arquivos: list[ArquivoRemoto], barra: tqdm) -> list[dict[str, Any]]:
        cache = self._cache(orgao)
        with cache.atualizando():
            pendentes, antes = cache.pendentes(arquivos), {arquivo.nome for arquivo in cache.gravados()}
            for arquivo in pendentes:
                cache.baixar(arquivo, self._pedir_arquivo, barra.update)
            IndiceDeEspelhos(cache).atualizar()
        self._conferidos.add(orgao)

        def linha(arquivo: ArquivoRemoto) -> dict[str, Any]:
            situacao = "inalterado"
            if arquivo in pendentes:
                situacao = "alterado" if arquivo.nome in antes else "novo"
            valores = (_NOMES[orgao], arquivo.nome, arquivo.tamanho, *ler_data_e_hora_iso(arquivo.versao), situacao)
            return dict(zip(COLUNAS_DA_ATUALIZACAO, valores, strict=True))

        return list(map(linha, arquivos))

    def _arquivos_do_portal(self, orgao: str) -> list[ArquivoRemoto]:
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            resposta = self._request_with_retry(
                "GET", CATALOGO_URL, params={"id": conjunto_do_orgao(orgao)}, perfil="catalogo"
            )
        return arquivos_do_catalogo(resposta)

    @contextlib.contextmanager
    def _pedir_arquivo(self, url: str, cabecalhos: dict[str, str]) -> Iterator[requests.Response]:
        with (
            self.intervalo_entre_pedidos.pedido(self.sleep_time),
            self._request_with_retry("GET", url, headers=cabecalhos, stream=True, perfil="espelhos") as resposta,
        ):
            yield resposta
