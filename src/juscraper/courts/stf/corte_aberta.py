"""As tabelas de dados abertos do Corte Aberta, com cópia local; a conversa com o portal está em ``_qlik.py``."""
from __future__ import annotations

import contextlib
import csv
import functools
import json
import re
from collections.abc import Iterator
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
from juscraper.core.exceptions import PaginaInesperadaError, PastaRecusadaError
from juscraper.core.http import HTTPScraper
from juscraper.core.tabelas import coerce_br_date_and_datetime_columns, coerce_br_date_columns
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
_ARQUIVO = "tabela.csv"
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
            requests.ConnectionError: A exportação ou o download não terminou.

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
        nome = self._atualizar_tabela(inp.tabela) if inp.atualizar else self._tabela_gravada(inp.tabela)
        cache = CacheDeArquivos(self._pasta / nome)
        gravada = ler_descricao(cache)
        if gravada is None:  # alguém apagou o arquivo depois da conferência desta sessão
            self._tabelas_conferidas.discard(nome)
            raise TabelaForaDoCacheError(f"STF: a cópia de {nome} saiu de {cache.pasta}; repita a chamada.")
        try:
            return ler_tabela(cache.pasta / _ARQUIVO, gravada)
        except PaginaInesperadaError:
            (cache.pasta / _ARQUIVO).unlink()  # a próxima chamada a exporta de novo
            self._tabelas_conferidas.discard(nome)
            raise

    @property
    def _pasta(self) -> Path:
        return self.cache_path / "dados_abertos"

    def _tabela_gravada(self, tabela: str) -> str:
        gravadas = sorted(pasta.name for pasta in self._pasta.glob("*") if ler_descricao(CacheDeArquivos(pasta)))
        try:
            return _opcoes(gravadas, "entre as tabelas já baixadas").valor(tabela)
        except ValueError as exc:
            raise TabelaForaDoCacheError(
                f"STF: {tabela!r} ainda não está em {self._pasta}. Chame sem atualizar=False para baixá-la. "
                f"Já baixadas: {', '.join(gravadas) or 'nenhuma'}."
            ) from exc

    def _atualizar_tabela(self, tabela: str) -> str:
        """Baixa a ``tabela`` se a do portal é outra; devolve o nome dela."""
        with contextlib.suppress(ValueError):  # a já conferida dispensa o catálogo
            return _opcoes(sorted(self._tabelas_conferidas), "entre as tabelas conferidas").valor(tabela)
        tabelas = self._tabelas_do_portal()
        do_portal = {item.nome: item for item in tabelas}
        nome = _opcoes(list(do_portal), "no painel de dados abertos").valor(tabela)
        cache = CacheDeArquivos(self._pasta / nome)
        with cache.atualizando():
            self._baixar_se_mudou(do_portal[nome], cache)
        self._painel = (monotonic(), tabelas)
        self._tabelas_conferidas.add(nome)
        return nome

    def _tabelas_do_portal(self) -> list[TabelaDoPainel]:
        """O catálogo do painel, cujo pedido também abre a sessão do Qlik; relido quando ela pode ter vencido."""
        if self._painel and monotonic() - self._painel[0] < _VALIDADE_DA_SESSAO:
            return self._painel[1]
        with contextlib.suppress(KeyError):  # sem o cookie vencido, o portal abre outra sessão
            self.session.cookies.clear(HOST)
        with self._pedir(CATALOGO_URL, {}) as resposta:
            tabelas = ler_catalogo(resposta)
        self._painel = (monotonic(), tabelas)
        return tabelas

    def _baixar_se_mudou(self, tabela: TabelaDoPainel, cache: CacheDeArquivos) -> None:
        with self.intervalo_entre_pedidos.pedido(self.sleep_time), abrir_tabela(tabela, self.session) as conexao:
            descricao = conexao.descrever()
            if (gravada := ler_descricao(cache)) and gravada.versao == descricao.versao:
                return
            url = conexao.exportar()
        # O CSV vem em pedaços, sem o tamanho, que só a resposta a um trecho informa. Com gzip, o portal
        # não responde ao pedido de um trecho (27/12/2026).
        with self._pedir(url, {"Range": "bytes=0-0", "Accept-Encoding": "identity"}) as resposta:
            tamanho = resposta.headers.get("Content-Range", "").rpartition("/")[2]
        if not tamanho.isdecimal():
            raise PaginaInesperadaError(
                f"STF: o portal não informou o tamanho de {tabela.nome}.",
                tribunal="STF", etapa="dados abertos", url=PAINEL_URL,
            )
        remoto = ArquivoRemoto(nome=_ARQUIVO, url=url, tamanho=int(tamanho), versao=descricao.versao)
        with tqdm(total=remoto.tamanho, desc=f"STF: {tabela.nome}", unit="B", unit_scale=True) as barra:
            cache.baixar(remoto, self._pedir, barra.update)
        gravar_textos({cache.pasta / _DESCRICAO: json.dumps(asdict(descricao), ensure_ascii=False, indent=1)})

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


def _opcoes(nomes: list[str], onde: str) -> Opcoes[str]:
    """As tabelas pelo nome, que também vale com espaço no lugar do ``_``."""
    opcoes = [Opcao(nome, nome, apelidos=(nome.replace("_", " "),)) for nome in nomes]
    return Opcoes(opcoes, rotulo="STF", filtro="tabela", onde=onde)


def ler_descricao(cache: CacheDeArquivos) -> Descricao | None:
    """A descrição da cópia local; ``None`` sem o arquivo, ou com um que não é o dela (a sessão caiu entre os dois)."""
    arquivo = cache.pasta / _DESCRICAO
    versoes = [gravado.versao for gravado in cache.gravados() if gravado.nome == _ARQUIVO]
    if not versoes or not arquivo.is_file():
        return None
    try:
        descricao = Descricao(**json.loads(arquivo.read_text(encoding="utf-8")))
    except (TypeError, ValueError) as exc:
        raise PastaRecusadaError(f"{arquivo} está corrompido: apague a pasta {cache.pasta}.") from exc
    return descricao if descricao.versao == versoes[0] else None


def ler_tabela(caminho: Path, descricao: Descricao) -> pd.DataFrame:
    """O CSV exportado como tabela, com os tipos da ``descricao``.

    Raises:
        PaginaInesperadaError: Faltam linhas ou colunas no arquivo.
    """
    with caminho.open(encoding="utf-8", newline="") as arquivo:
        titulos = next(csv.reader(arquivo), [])
    nomes = _nomes_das_colunas(titulos)
    lida = pd.read_csv(
        caminho, dtype=str, header=0, names=nomes, index_col=False, encoding="utf-8",
        keep_default_na=False, na_values=_VAZIOS, skip_blank_lines=False,
    ) if titulos else pd.DataFrame()
    if set(titulos) != set(descricao.tipos) or len(lida) != descricao.linhas:
        raise PaginaInesperadaError(
            f"STF: a tabela exportada tem {len(lida)} linhas e {len(titulos)} colunas, e o painel informa "
            f"{descricao.linhas} e {len(descricao.tipos)}. O arquivo foi descartado: repita a chamada.",
            tribunal="STF", etapa="dados abertos", url=PAINEL_URL,
        )
    for nome, titulo in zip(nomes, titulos, strict=True):
        lida = _converter(lida, nome, descricao.tipos[titulo])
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


def _converter(tabela: pd.DataFrame, coluna: str, tipo: Tipo) -> pd.DataFrame:
    """A ``coluna`` no ``tipo``; fica em texto se alguma célula não se ler assim, para nada sumir."""
    preenchidas = tabela[coluna].dropna()
    if tipo == "numero":
        if not preenchidas.str.fullmatch(_NUMERO).all():
            return tabela
        numeros = pd.to_numeric(preenchidas.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
        inteiros = not preenchidas.str.contains(",", regex=False).any()
        tabela[coluna] = numeros.astype("Int64" if inteiros else "float64").reindex(tabela.index)
        return tabela
    if coluna.startswith("data"):  # com ``*NI*`` em alguma linha, o portal a marca como texto
        convertida = coerce_br_date_and_datetime_columns(tabela.copy(deep=False), [coluna])
    elif tipo == "data":
        convertida = coerce_br_date_columns(tabela.copy(deep=False), [coluna])
    else:
        return tabela
    if convertida[coluna].notna().sum() != len(preenchidas):
        return tabela
    novas = [nome for nome in convertida.columns if nome not in tabela.columns]
    tem_hora = any(hora.time() != time.min for nome in novas for hora in convertida[nome].dropna())
    return convertida if tem_hora else convertida.drop(columns=novas)
