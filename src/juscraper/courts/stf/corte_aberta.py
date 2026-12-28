"""As tabelas de dados abertos do Corte Aberta, com cópia local; a conversa com o portal está em ``_qlik.py``."""
from __future__ import annotations

import contextlib
import csv
import functools
import json
import re
import warnings
from collections.abc import Iterable, Iterator
from dataclasses import asdict
from datetime import time
from pathlib import Path
from time import monotonic

import requests
from tqdm import tqdm

from juscraper.common.caminhos import pasta_de_cache
from juscraper.common.opcoes import Opcao, Opcoes
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import chave_de_comparacao
from juscraper.core.download import gravar_textos
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError, PastaRecusadaError
from juscraper.core.http import HTTPScraper
from juscraper.core.tabelas import coerce_br_date_and_datetime_columns
from juscraper.utils.cache_de_arquivos import ArquivoRemoto, CacheDeArquivos

from ._qlik import (
    CATALOGO_URL,
    HOST,
    PAINEL_URL,
    Descricao,
    TabelaDoPainel,
    Tipo,
    abrir_tabela,
    ler_catalogo,
    levantar_recusa,
)
from .schemas import InputListarDadosAbertosSTF

# Tira os cabeçalhos da API de jurisprudência, que a sessão manda por padrão.
_HEADERS = {"Accept": "*/*", "Origin": None, "Referer": None}
# A sessão do Qlik cai depois de um tempo parada, e o portal recusa com 403 a conexão com a vencida.
_VALIDADE_DA_SESSAO = 10 * 60
# ``*NI*`` é "não informado".
_VAZIOS = ["", "-", "*NI*"]
# O número com zero à esquerda ou mais de 15 algarismos é código (o número único do CNJ), e a conversão o estragaria.
_NUMERO = r"-?(0|[1-9]\d{0,14}|[1-9]\d{0,2}(\.\d{3}){1,4})(,\d+)?"
_DESCRICAO = "descricao.json"


class TabelaForaDoCacheError(LookupError):
    """A chamada com ``atualizar=False`` pede uma tabela que ainda não foi baixada."""


class DadosAbertosMixin(HTTPScraper):
    """As tabelas do Corte Aberta, cada uma conferida no portal uma vez por raspador."""

    cache_path: Path
    _painel: tuple[float, list[TabelaDoPainel]] | None = None
    """O catálogo já lido, com a hora do último pedido feito na sessão que ele abriu."""

    def _definir_cache(self, cache_path: str | Path | None) -> None:
        self.cache_path = Path(cache_path).expanduser() if cache_path is not None else pasta_de_cache("stf")

    @functools.cached_property
    def _tabelas_conferidas(self) -> set[str]:
        return set()

    def listar_dados_abertos(self, tabela: str, *, atualizar: bool = True) -> pd.DataFrame:
        """Lista uma tabela inteira dos dados abertos do STF (Corte Aberta), com cópia no computador.

        São as tabelas de https://transparencia.stf.jus.br/extensions/dados_abertos/dados_abertos.html:
        acervo, decisões, processos recebidos, distribuídos e baixados, repercussão
        geral, controle concentrado, reclamações e pautas. A primeira chamada baixa
        a tabela; as de outra sessão perguntam ao portal se ela mudou e só então a
        baixam de novo. O STF recarrega os dados todo dia.

        Args:
            tabela: O nome da tabela, como ``"controle_concentrado_legitimados"`` ou
                ``"decisoes_2026"``. A lista está na página do STF na documentação, e o nome
                desconhecido levanta erro com os parecidos.
            atualizar: ``False`` lê a cópia que já está em ``cache_path``, sem nenhum pedido.

        Raises:
            ValidationError: Parâmetro de tipo errado.
            ValueError: O portal não tem a tabela.
            TabelaForaDoCacheError: Com ``atualizar=False``, a tabela não está no computador.
            BotChallengeBlockedError: O portal recusou o pedido (403); não há nova tentativa.
            PaginaInesperadaError: O portal mudou, ou o arquivo veio sem todas as linhas.
            PastaRecusadaError: A pasta da tabela está em uso por outra execução ou corrompida.
            ErroDeGravacaoError: Falha ao gravar a cópia.
            requests.ConnectionError: A exportação ou o download não terminou; repetir a chamada continua o download.
            requests.HTTPError: O portal respondeu com erro; o 5xx, depois das tentativas, é ``RetryExhaustedError``.

        Returns:
            Uma linha por linha da tabela, com as colunas dela em minúsculas e sem
                acento (``"Relator atual"`` é ``relator_atual``). O ``-`` e o ``*NI*`` do portal
                saem vazios. A coluna de data ou de número sai nesse tipo se todas as células
                se lerem assim; senão, em texto. A data com hora ganha ao lado a ``data_hora_*``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> temas = stf.listar_dados_abertos("repercussao_geral_temas")
        """
        inp = InputListarDadosAbertosSTF(tabela=tabela, atualizar=atualizar)
        if not inp.atualizar:
            return self._ler_gravada(inp.tabela)
        conferida = _opcoes(self._tabelas_conferidas).procurar(inp.tabela)
        if conferida and (copia := _ler_copia(self._cache(conferida))) is not None:
            return copia
        return self._atualizar_tabela(inp.tabela)

    @property
    def _pasta(self) -> Path:
        return self.cache_path / "dados_abertos"

    def _cache(self, nome: str) -> CacheDeArquivos:
        return CacheDeArquivos(self._pasta / nome)

    def _ler_gravada(self, tabela: str) -> pd.DataFrame:
        """A cópia local da ``tabela``, sem pedido."""
        gravadas = sorted(arquivo.parent.name for arquivo in self._pasta.glob(f"*/{_DESCRICAO}"))
        nome = _opcoes(gravadas).procurar(tabela)
        if nome is None or (copia := _ler_copia(self._cache(nome))) is None:
            raise TabelaForaDoCacheError(
                f"STF: {tabela!r} ainda não está em {self._pasta}. Chame sem atualizar=False para baixá-la. "
                f"Já baixadas: {', '.join(gravadas) or 'nenhuma'}."
            )
        return copia

    def _atualizar_tabela(self, tabela: str) -> pd.DataFrame:
        """A ``tabela`` em dia com o portal, baixada de novo só se ele a recarregou."""
        tabelas = self._tabelas_do_portal()
        do_portal = {item.nome: item for item in tabelas}
        nome = _opcoes(do_portal).valor(tabela)
        cache = self._cache(nome)
        try:
            with cache.atualizando():
                em_dia = self._baixar_se_mudou(do_portal[nome], cache)
        except BotChallengeBlockedError:
            self._painel = None  # pode ser só a sessão, que a próxima chamada abre de novo
            raise
        self._painel = (monotonic(), tabelas)
        self._tabelas_conferidas.add(nome)
        return em_dia

    def _tabelas_do_portal(self) -> list[TabelaDoPainel]:
        """O catálogo do painel, cujo pedido também abre a sessão do Qlik; relido quando ela pode ter vencido."""
        if self._painel and 0 <= monotonic() - self._painel[0] < _VALIDADE_DA_SESSAO:
            return self._painel[1]
        with contextlib.suppress(KeyError):  # sem o cookie vencido, o portal abre outra sessão
            self.session.cookies.clear(HOST)
        with self._pedir(CATALOGO_URL, {}) as resposta:
            tabelas = ler_catalogo(resposta)
        self._painel = (monotonic(), tabelas)
        return tabelas

    def _baixar_se_mudou(self, tabela: TabelaDoPainel, cache: CacheDeArquivos) -> pd.DataFrame:
        gravada = _ler_descricao(cache)
        with self.intervalo_entre_pedidos.pedido(self.sleep_time), abrir_tabela(tabela, self.session) as conexao:
            descricao = conexao.descrever()
            mudou = gravada is None or gravada.versao != descricao.versao
            url = conexao.exportar() if mudou else ""
        if not mudou and (copia := _ler_copia(cache)) is not None:
            return copia
        # O CSV vem em pedaços, sem o tamanho, que só a resposta a um trecho informa. Com gzip, o portal
        # não responde ao pedido de um trecho (27/12/2026).
        with self._pedir(url, {"Range": "bytes=0-0", "Accept-Encoding": "identity"}) as resposta:
            tamanho = resposta.headers.get("Content-Range", "").rpartition("/")[2]
        if not tamanho.isdecimal():
            raise _inesperado(f"o portal não informou o tamanho de {tabela.nome}")
        # O endereço da exportação muda a cada uma, e os bytes da mesma versão, não: com um endereço fixo no lugar
        # dele, o download interrompido continua na chamada seguinte.
        remoto = ArquivoRemoto(
            nome=_nome_do_csv(descricao), url=f"{PAINEL_URL}#{tabela.nome}", tamanho=int(tamanho),
            versao=descricao.versao,
        )
        with tqdm(total=remoto.tamanho, desc=f"STF: {tabela.nome}", unit="B", unit_scale=True) as barra:
            cache.baixar(remoto, lambda _url, cabecalhos: self._pedir(url, cabecalhos), barra.update)
        arquivo = cache.caminho(remoto)
        try:
            lida = ler_tabela(arquivo, descricao)
        except PaginaInesperadaError:
            arquivo.unlink()  # a cópia anterior continua valendo, e a próxima chamada exporta de novo
            raise
        gravar_textos({cache.pasta / _DESCRICAO: json.dumps(asdict(descricao), ensure_ascii=False, indent=1)})
        for anterior in cache.pasta.glob("*.csv*"):
            if anterior != arquivo:
                with contextlib.suppress(PermissionError):  # aberto por outra execução, no Windows
                    anterior.unlink()
        return lida

    @contextlib.contextmanager
    def _pedir(self, url: str, cabecalhos: dict[str, str]) -> Iterator[requests.Response]:
        with (
            self.intervalo_entre_pedidos.pedido(self.sleep_time),
            self._request_with_retry(
                "GET", url, headers={**_HEADERS, **cabecalhos}, stream=True, perfil="documento",
                on_response=lambda resp: levantar_recusa(resp.status_code, url),
            ) as resposta,
        ):
            yield resposta


def _inesperado(problema: str) -> PaginaInesperadaError:
    return PaginaInesperadaError(f"STF: {problema}.", tribunal="STF", etapa="dados abertos", url=PAINEL_URL)


def _opcoes(nomes: Iterable[str]) -> Opcoes[str]:
    """As tabelas pelo nome, que também vale com espaço no lugar do ``_``."""
    opcoes = [Opcao(nome, nome, apelidos=(nome.replace("_", " "),)) for nome in nomes]
    return Opcoes(opcoes, rotulo="STF", filtro="tabela", onde="no painel de dados abertos")


def _nome_do_csv(descricao: Descricao) -> str:
    """Um arquivo por versão: quem lê a anterior não vê a troca no meio."""
    return f"{re.sub(r'[^0-9A-Za-z]', '', descricao.versao)}.csv"


def _ler_descricao(cache: CacheDeArquivos) -> Descricao | None:
    """A descrição da cópia local, gravada só depois de o CSV dela ser conferido; ``None`` se falta um dos dois."""
    arquivo = cache.pasta / _DESCRICAO
    if not arquivo.is_file():
        return None
    try:
        descricao = Descricao(**json.loads(arquivo.read_text(encoding="utf-8")))
    except (TypeError, ValueError) as exc:
        raise PastaRecusadaError(f"{arquivo} está corrompido: apague a pasta {cache.pasta}.") from exc
    return descricao if _nome_do_csv(descricao) in {gravado.nome for gravado in cache.gravados()} else None


def _ler_copia(cache: CacheDeArquivos) -> pd.DataFrame | None:
    """A cópia local; ``None`` sem ela."""
    for _ in range(2):  # outra execução pode trocar a versão entre ler a descrição e abrir o CSV
        if (descricao := _ler_descricao(cache)) is None:
            break
        with contextlib.suppress(FileNotFoundError):
            return ler_tabela(cache.pasta / _nome_do_csv(descricao), descricao)
    return None


def ler_tabela(caminho: Path, descricao: Descricao) -> pd.DataFrame:
    """O CSV exportado como tabela, com os tipos da ``descricao``.

    Raises:
        PaginaInesperadaError: O arquivo não se lê, ou faltam linhas ou colunas nele.
    """
    try:
        with caminho.open(encoding="utf-8", newline="") as arquivo:
            titulos = next(csv.reader(arquivo), [])
        nomes = _nomes_das_colunas(titulos)
        with warnings.catch_warnings():
            warnings.simplefilter("error", pd.errors.ParserWarning)  # a linha com campo a mais, que ele cortaria
            lida = pd.read_csv(
                caminho, dtype=str, header=0, names=nomes, index_col=False, encoding="utf-8",
                keep_default_na=False, na_values=_VAZIOS, skip_blank_lines=False,
            ) if titulos else pd.DataFrame()
    except (pd.errors.ParserError, pd.errors.ParserWarning, UnicodeDecodeError, csv.Error) as exc:
        raise _inesperado(f"a tabela exportada não se lê ({exc}); repita a chamada") from exc
    if set(titulos) != set(descricao.tipos) or len(lida) != descricao.linhas:
        raise _inesperado(
            f"a tabela exportada tem {len(lida)} linhas e {len(titulos)} colunas, e o painel informa "
            f"{descricao.linhas} e {len(descricao.tipos)}; repita a chamada"
        )
    for nome, titulo in zip(nomes, titulos, strict=True):
        _converter(lida, nome, descricao.tipos[titulo])
    return lida


def _nomes_das_colunas(titulos: list[str]) -> list[str]:
    """Os títulos em ``snake_case``; o que repete um anterior ganha um número."""
    nomes: list[str] = []
    for titulo in titulos:
        nome = base = re.sub(r"[^a-z0-9]+", "_", chave_de_comparacao(titulo)).strip("_")
        numero = 2
        while nome in nomes:
            nome, numero = f"{base}_{numero}", numero + 1
        nomes.append(nome)
    return nomes


def _converter(tabela: pd.DataFrame, coluna: str, tipo: Tipo) -> None:
    """Põe a ``coluna`` no ``tipo``; ela fica em texto se alguma célula não se ler assim, para nada sumir."""
    preenchidas = tabela[coluna].dropna()
    if tipo == "numero":
        if preenchidas.str.fullmatch(_NUMERO).all():
            numeros = pd.to_numeric(preenchidas.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
            inteiros = not preenchidas.str.contains(",", regex=False).any()
            tabela[coluna] = numeros.astype("Int64" if inteiros else "float64").reindex(tabela.index)
        return
    de_data = coluna.startswith("data")  # com ``*NI*`` em alguma linha, o portal marca a data como texto
    if tipo != "data" and not de_data:
        return
    lida = coerce_br_date_and_datetime_columns(pd.DataFrame({"data": tabela[coluna]}), ["data"])
    if lida["data"].notna().sum() != len(preenchidas):
        return
    if any(hora.time() != time.min for hora in lida["data_hora"].dropna()):
        coluna_da_hora = f"data_hora{coluna.removeprefix('data')}"
        if not de_data or coluna_da_hora in tabela.columns:
            return
        tabela.insert(list(tabela.columns).index(coluna) + 1, coluna_da_hora, lida["data_hora"])
    tabela[coluna] = lida["data"]
