"""A base do Justiça em Números: o link na página do CNJ, o ZIP e a leitura dos dois CSVs dele."""
from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urljoin, urlsplit

from juscraper.common.opcoes import Opcao, Opcoes
from juscraper.common.sob_demanda import pd
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.html import css_select, decodificar_html, element_text, parse_html

if TYPE_CHECKING:
    from .schemas import InputListarJusticaEmNumerosCNJ

PAGINA_URL = "https://www.cnj.jus.br/pesquisas-judiciarias/justica-em-numeros/"

_TEXTO_DO_LINK = "base de dados para download"

#: O nome da coluna da base -> o da tabela. As demais, os indicadores, saem com a sigla do CNJ.
_RENOMEAR = {"justica": "ramo", "sigla": "tribunal", "dsc_tribunal": "nome_tribunal"}
#: As colunas que identificam a linha, sempre presentes.
COLUNAS_DA_LINHA = ["ano", "ramo", "tribunal", "nome_tribunal"]

# A soma do ramo tem este código no lugar do código do tribunal, ou o seguinte (a Justiça Militar da União).
_CODIGO = "seq_orgao"
_PRIMEIRO_CODIGO_DE_TOTAL = 999991

# "nd" é "não disponível". O ``Inf`` (a divisão por zero) fica infinito.
_VAZIOS = ["nd", "n/a"]
# A mesma Justiça sai com as duas grafias (28/12/2026).
_GRAFIAS_DO_RAMO = {"Militar Uniao": "Militar da União"}

# O nome visto, ``JN_23-Jun-2026.csv``, serve às duas línguas.
_MESES = {
    "jan": 1, "fev": 2, "feb": 2, "mar": 3, "abr": 4, "apr": 4, "mai": 5, "may": 5, "jun": 6, "jul": 7,
    "ago": 8, "aug": 8, "set": 9, "sep": 9, "out": 10, "oct": 10, "nov": 11, "dez": 12, "dec": 12,
}
_NOME_DA_BASE = re.compile(r"JN_(\d{1,2})-([^\W\d_]{3,})-(\d{4})\.csv", re.IGNORECASE)


class BaseForaDoCacheError(LookupError):
    """A chamada com ``atualizar=False`` precisa da base, que ainda não foi baixada."""


def _inesperado(problema: str, url: str = PAGINA_URL) -> PaginaInesperadaError:
    return PaginaInesperadaError(f"CNJ: {problema}.", tribunal="CNJ", etapa="Justiça em Números", url=url)


def ler_link(pagina: str | bytes) -> str:
    """O endereço do ZIP da edição mais recente, a primeira da página.

    Raises:
        PaginaInesperadaError: Nenhum link "Base de dados para download" leva a um ZIP.
    """
    for link in css_select(parse_html(pagina), "a[href]"):
        url = urljoin(PAGINA_URL, link.get("href"))
        # O menu da página tem um link de mesmo texto, para outra página.
        texto = " ".join(element_text(link).lower().split())
        if texto == _TEXTO_DO_LINK and urlsplit(url).path.lower().endswith(".zip"):
            return url
    raise _inesperado("a página do Justiça em Números não tem o link do ZIP da base")


def nome_do_arquivo(url: str) -> str:
    """O nome do ZIP na pasta local, com o ano e o mês do endereço: cada versão da base tem o seu.

    Examples: Exemplo
        >>> nome_do_arquivo("https://www.cnj.jus.br/wp-content/uploads/2026/09/17-set-2026.zip")
        '2026-09-17-set-2026.zip'
    """
    return re.sub(r"[^A-Za-z0-9._]+", "-", "-".join(unquote(urlsplit(url).path).split("/")[-3:]))


def ultima_baixada(pasta: Path) -> Path:
    """O ZIP da ``pasta`` usado por último numa chamada que leu a página do CNJ.

    Raises:
        BaseForaDoCacheError: Não há nenhum.
    """
    baixados = list(pasta.glob("*.zip"))
    if not baixados:
        raise BaseForaDoCacheError(
            f"CNJ: a base do Justiça em Números ainda não está em {pasta}. Chame sem atualizar=False para baixá-la."
        )
    return max(baixados, key=lambda arquivo: arquivo.stat().st_mtime)


def conferir_zip(conteudo: bytes, url: str) -> None:
    """Levanta ``PaginaInesperadaError`` se ``conteudo`` não é o ZIP com a base e o dicionário das variáveis."""
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as arquivo:
            _nomes(arquivo)
    except zipfile.BadZipFile as exc:
        raise _inesperado("o arquivo da base não é um ZIP; nada foi gravado", url) from exc


def _nomes(arquivo: zipfile.ZipFile) -> tuple[re.Match[str], str]:
    """O nome da base, já separado, e o do dicionário. O terceiro CSV, da Justiça Federal por seção, não é lido."""
    base = next(filter(None, map(_NOME_DA_BASE.fullmatch, arquivo.namelist())), None)
    dicionario = next((nome for nome in arquivo.namelist() if nome.lower().startswith("vari")), None)
    if base is None or dicionario is None:
        raise _inesperado(f"o ZIP da base mudou, e traz {arquivo.namelist()}")
    return base, dicionario


def _data_da_versao(base: re.Match[str]) -> date | None:
    """A data do nome da base (``JN_23-Jun-2026.csv``); ``None`` se o mês não se lê."""
    dia, mes, ano = base.groups()
    numero = _MESES.get(mes[:3].lower())
    return date(int(ano), numero, int(dia)) if numero else None


def _texto(arquivo: zipfile.ZipFile, nome: str) -> str:
    return decodificar_html(arquivo.read(nome)).removeprefix("\ufeff")


def _ler_csv(texto: str, **opcoes: Any) -> pd.DataFrame:
    # Com ``low_memory``, a coluna que mistura texto e número sairia com os dois tipos.
    tabela: pd.DataFrame = pd.read_csv(
        io.StringIO(texto), sep=";", decimal=",", na_values=_VAZIOS, low_memory=False, **opcoes
    )
    return tabela


def _com_a_versao(tabela: pd.DataFrame, base: re.Match[str], caminho: Path) -> pd.DataFrame:
    versao = pd.DataFrame(
        {"data_versao": _data_da_versao(base), "arquivo_versao": caminho.name}, index=tabela.index, dtype="object"
    )
    return pd.concat([tabela, versao], axis=1)


def ler_indicadores(caminho: Path) -> pd.DataFrame:
    """O dicionário das variáveis do ZIP ``caminho``, com a sigla como sai na tabela da base."""
    with zipfile.ZipFile(caminho) as arquivo:
        base, nome = _nomes(arquivo)
        dicionario = _ler_csv(_texto(arquivo, nome), dtype=str, keep_default_na=False)
    dicionario.columns = pd.Index(["indicador", "descricao"])
    dicionario["indicador"] = dicionario["indicador"].replace(_RENOMEAR)
    return _com_a_versao(dicionario, base, caminho)


def ler_base(caminho: Path, inp: InputListarJusticaEmNumerosCNJ) -> pd.DataFrame:
    """As linhas e colunas da base que ``inp`` pede.

    Raises:
        ValueError: Ano, ramo, tribunal ou indicador que não está na base.
    """
    with zipfile.ZipFile(caminho) as arquivo:
        base, _ = _nomes(arquivo)
        texto = _texto(arquivo, base.group())
    cabecalho = [_RENOMEAR.get(coluna, coluna) for coluna in _ler_csv(texto, nrows=0).columns]
    if faltam := {*COLUNAS_DA_LINHA, _CODIGO}.difference(cabecalho):
        raise _inesperado(f"a base do Justiça em Números não traz {sorted(faltam)}")
    pedidos = cabecalho if inp.indicadores is None else _opcoes(cabecalho, "indicadores").valores(inp.indicadores)
    colunas = list(dict.fromkeys([*COLUNAS_DA_LINHA, *pedidos]))
    lidas = {*colunas, _CODIGO}
    tabela = _ler_csv(texto, names=cabecalho, header=0, usecols=lidas.__contains__)
    tabela["ramo"] = tabela["ramo"].replace(_GRAFIAS_DO_RAMO)
    return _com_a_versao(_filtrar(tabela, inp)[colunas].reset_index(drop=True), base, caminho)


def _filtrar(tabela: pd.DataFrame, inp: InputListarJusticaEmNumerosCNJ) -> pd.DataFrame:
    escolhidas = pd.Series(data=True, index=tabela.index)
    anos = None if inp.ano is None else [str(ano) for ano in inp.ano]
    for filtro, nomes in (("ano", anos), ("ramo", inp.ramo), ("tribunal", inp.tribunal)):
        if nomes is not None:
            coluna = tabela[filtro]
            escolhidas &= coluna.isin(_opcoes(coluna.dropna().unique(), filtro).valores(nomes))
    # A soma pedida pela sigla ("TJ", "TRT") foi pedida.
    if not inp.totais and inp.tribunal is None:
        escolhidas &= tabela[_CODIGO] < _PRIMEIRO_CODIGO_DE_TOTAL
    return tabela[escolhidas]


def _opcoes(valores: Iterable[Any], filtro: str) -> Opcoes[Any]:
    dica = "As siglas e as descrições estão em listar_indicadores()." if filtro == "indicadores" else ""
    return Opcoes(
        [Opcao(str(valor), valor) for valor in valores],
        rotulo="CNJ", filtro=filtro, onde="na base do Justiça em Números", dica=dica,
    )
