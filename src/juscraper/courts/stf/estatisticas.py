r"""Leitura das estatísticas que o STF publica em arquivo: o movimento anual, as classes e o controle concentrado.

O movimento e o controle concentrado são páginas salvas (``.mhtml``) de um
painel: as tabelas não têm título próprio, que fica noutra tabela, posicionada
logo acima. Por isso cada leitura confere o que o arquivo permite conferir (o
cabeçalho, a linha ``Soma:``) e levanta ``PaginaInesperadaError`` quando não
bate, em vez de devolver número trocado.
"""
from __future__ import annotations

import email
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from email import policy
from typing import TYPE_CHECKING, NamedTuple, NoReturn

from juscraper.common.texto import chave_de_comparacao
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.html import parse_html
from juscraper.core.planilha import INICIO_DO_ZIP, Celula, ler_xlsx

if TYPE_CHECKING:
    from lxml.html import HtmlElement

_PASTA = "https://www.stf.jus.br/arquivo/cms/publicacaoBOInternet/anexo"

COLUNAS_ESTATISTICAS = ("ano", "indicador", "classe", "resultado", "n", "ano_em_curso")


def _recusar(serie: str, motivo: str) -> NoReturn:
    raise PaginaInesperadaError(
        f"STF: o arquivo da série {serie!r} {motivo}; o STF pode ter mudado o arquivo.",
        tribunal="STF", etapa="estatisticas", url=SERIES[serie].url,
    )


def _linha(ano: int, indicador: str, n: int, *, classe: str | None = None, resultado: str | None = None) -> dict:
    return {"ano": ano, "indicador": indicador, "classe": classe, "resultado": resultado, "n": n, "ano_em_curso": False}


def _ano_da_atualizacao(texto: str) -> int | None:
    """O ano de ``DD/MM/AA`` no fim do texto, a data em que o STF gerou o arquivo."""
    achado = re.search(r"\b\d{2}/\d{2}/(\d{2})$", texto)
    return 2000 + int(achado.group(1)) if achado else None


def _marcar_ano_em_curso(linhas: list[dict], ano: int) -> list[dict]:
    for linha in linhas:
        linha["ano_em_curso"] = linha["ano"] == ano
    return linhas


# --- páginas salvas (.mhtml) ------------------------------------------------------


class _Tabela(NamedTuple):
    """Uma tabela da página salva, com a posição dela, em pixels."""

    x: int
    y: int
    linhas: list[list[str]]

    @property
    def titulo(self) -> str:
        """O texto da tabela de uma célula só, na forma de comparação; vazio nas outras."""
        return chave_de_comparacao(self.linhas[0][0]) if [len(linha) for linha in self.linhas] == [1] else ""


def _posicao(tabela: HtmlElement) -> tuple[int, int]:
    """A soma dos deslocamentos dos elementos em volta, que são todos posicionados pelo ``style``."""
    x = y = 0
    for no in (tabela, *tabela.iterancestors()):
        medidas = dict(re.findall(r"(?:^|;)\s*(left|top):(-?\d+)px", no.get("style") or ""))
        x += int(medidas.get("left", 0))
        y += int(medidas.get("top", 0))
    return x, y


def _tabelas_do_mhtml(conteudo: bytes, serie: str) -> list[_Tabela]:
    mensagem = email.message_from_bytes(conteudo, policy=policy.default)
    html = next((parte for parte in mensagem.walk() if parte.get_content_type() == "text/html"), None)
    corpo = html.get_payload(decode=True) if html is not None else None
    if not isinstance(corpo, bytes):
        _recusar(serie, "não é a página salva (.mhtml) que o STF publicava")
    return [
        _Tabela(
            *_posicao(tabela),
            # O ``<br>`` separa palavras ("NEGADO<br>SEGUIMENTO"); o ``split`` tira também o ``&nbsp;`` da célula vazia.
            [[" ".join(" ".join(celula.itertext()).split()) for celula in linha.iter("td", "th")]
             for linha in tabela.iter("tr")],
        )
        for tabela in parse_html(corpo.decode("utf-8-sig")).iter("table")
    ]


def _numero(texto: str, serie: str) -> int:
    """``"112.938"`` como número; o ano também vem com o ponto (``"2.007"``)."""
    digitos = texto.replace(".", "")
    if not digitos.isdecimal():
        _recusar(serie, f"trouxe {texto!r} no lugar de um número")
    return int(digitos)


# --- movimento anual ---------------------------------------------------------------

_MOVIMENTO = "movimento"
# As duas formas da tabela do movimento: a linha que diz as colunas e os indicadores, na ordem delas.
_CABECALHOS_DO_MOVIMENTO: dict[tuple[str, ...], tuple[str, ...]] = {
    ("Ano", "Processos Recebidos", "Processos Distribuídos", "Julgamentos", "Acórdãos Publicados"): (
        "recebidos", "distribuidos", "julgamentos", "acordaos_publicados",
    ),
    ("Recebidos", "Distribuídos", "Monocráticos", "Colegiados", "Publicados"): (
        "recebidos", "distribuidos", "julgados_monocraticos", "julgados_colegiados", "acordaos_publicados",
    ),
}


def _linhas_do_movimento(tabela: _Tabela, indicadores: tuple[str, ...]) -> Iterator[dict]:
    for ano, *numeros in tabela.linhas:
        if re.fullmatch(r"\d\.?\d{3}", ano) is None:  # as linhas do cabeçalho
            continue
        for indicador, n in zip(indicadores, numeros, strict=True):
            if n:
                yield _linha(_numero(ano, _MOVIMENTO), indicador, _numero(n, _MOVIMENTO))


def _parse_movimento(conteudo: bytes) -> list[dict]:
    tabelas = _tabelas_do_mhtml(conteudo, _MOVIMENTO)
    lidas = [
        (tabela, indicadores)
        for tabela in tabelas
        for linha in tabela.linhas
        if (indicadores := _CABECALHOS_DO_MOVIMENTO.get(tuple(linha))) is not None
    ]
    if len(lidas) != 3:
        _recusar(_MOVIMENTO, f"trouxe {len(lidas)} tabelas de movimento, e não 3")
    atual = _abaixo_do_titulo(tabelas, [tabela for tabela, _ in lidas], "ano atual", _MOVIMENTO)
    linhas = [linha for tabela, indicadores in lidas for linha in _linhas_do_movimento(tabela, indicadores)]
    return _marcar_ano_em_curso(linhas, _numero(atual.linhas[-1][0], _MOVIMENTO))


def _abaixo_do_titulo(tabelas: list[_Tabela], candidatas: list[_Tabela], titulo: str, serie: str) -> _Tabela:
    """A candidata logo abaixo da tabela de uma célula cujo texto é ``titulo``."""
    donos = [tabela for tabela in tabelas if tabela.titulo == titulo]
    if len(donos) != 1:
        _recusar(serie, f"trouxe {len(donos)} tabelas com o título {titulo!r}, e não uma")
    [dono] = donos
    # O título fica até 75 px acima da tabela dele; lado a lado, vale o mais próximo na horizontal.
    abaixo = [tabela for tabela in candidatas if 0 < tabela.y - dono.y <= 100]
    if not abaixo:
        _recusar(serie, f"veio sem a tabela {titulo!r}")
    return min(abaixo, key=lambda tabela: abs(tabela.x - dono.x))


# --- controle concentrado ------------------------------------------------------------

_CONTROLE = "controle_concentrado"
# "autados" é a grafia do STF.
_TABELAS_DO_CONTROLE = {
    "processos autuados anteriormente a 2000": "autuados",
    "processos autados a partir de 2000": "autuados",
    "processos baixados anteriormente a 2000": "baixados",
    "processos baixados a partir de 2000": "baixados",
    "processos com a ultima decisao anterior a 2000": "decisoes_finais",
    "processos com a ultima decisao posterior a 2000": "decisoes_finais",
}
_SOMA = "Soma:"


def _celulas_conferidas(tabela: _Tabela) -> list[tuple[str, str, int]]:
    """Cada célula com número, como ``(linha, coluna, n)``, conferida contra a linha e a coluna ``Soma:``."""
    cabecalho, *linhas = tabela.linhas
    celulas = [
        (linha[0], coluna, _numero(texto, _CONTROLE))
        for linha in linhas
        for coluna, texto in zip(cabecalho[1:], linha[1:], strict=True)
        if texto
    ]
    dados = [celula for celula in celulas if _SOMA not in celula[:2]]
    por_linha: Counter[str] = Counter()
    por_coluna: Counter[str] = Counter()
    for linha, coluna, n in dados:
        por_linha[linha] += n
        por_coluna[coluna] += n
    somas = {(linha, coluna): n for linha, coluna, n in celulas if _SOMA in (linha, coluna)}
    esperadas = {(_SOMA, coluna): por_coluna[coluna] for coluna in cabecalho[1:] if coluna != _SOMA}
    if _SOMA in cabecalho:
        esperadas |= {(linha, _SOMA): n for linha, n in por_linha.items()}
        esperadas[_SOMA, _SOMA] = sum(por_linha.values())
    if any(somas.get(chave, 0) != n for chave, n in esperadas.items()):
        _recusar(_CONTROLE, "trouxe uma tabela cuja soma não confere")
    return dados


def _linhas_por_classe(tabelas: list[_Tabela], candidatas: list[_Tabela]) -> list[dict]:
    """As seis tabelas por classe; o indicador de cada uma está no título, acima dela."""
    achadas = {titulo: _abaixo_do_titulo(tabelas, candidatas, titulo, _CONTROLE) for titulo in _TABELAS_DO_CONTROLE}
    if len({(tabela.x, tabela.y) for tabela in achadas.values()}) != len(candidatas):
        _recusar(_CONTROLE, "trouxe outras tabelas por classe")
    return [
        _linha(_numero(ano, _CONTROLE), _TABELAS_DO_CONTROLE[titulo], n, classe=classe)
        for titulo, tabela in achadas.items()
        for ano, classe, n in _celulas_conferidas(tabela)
    ]


def _linhas_por_resultado(candidatas: list[_Tabela]) -> list[dict]:
    if len(candidatas) != 1:
        _recusar(_CONTROLE, f"trouxe {len(candidatas)} tabelas por resultado, e não uma")
    return [
        _linha(_numero(ano, _CONTROLE), "decisoes_finais_por_resultado", n, resultado=resultado)
        for resultado, ano, n in _celulas_conferidas(candidatas[0])
    ]


def _parse_controle_concentrado(conteudo: bytes) -> list[dict]:
    tabelas = _tabelas_do_mhtml(conteudo, _CONTROLE)
    com_soma = [tabela for tabela in tabelas if tabela.linhas and tabela.linhas[-1][0] == _SOMA]
    por_classe = _linhas_por_classe(tabelas, [tabela for tabela in com_soma if "ADI" in tabela.linhas[0]])
    por_resultado = _linhas_por_resultado([tabela for tabela in com_soma if "ADI" not in tabela.linhas[0]])
    # O total de cada ano por resultado é o das decisões finais por classe, que começam antes.
    finais = _por_ano(linha for linha in por_classe if linha["indicador"] == "decisoes_finais")
    if any(finais[ano] != n for ano, n in _por_ano(por_resultado).items()):
        _recusar(_CONTROLE, "trouxe decisões finais que não batem entre a tabela por classe e a por resultado")
    anos = [ano for tabela in tabelas if (ano := _ano_da_atualizacao(tabela.titulo)) is not None]
    if len(anos) != 1:
        _recusar(_CONTROLE, "veio sem a data em que foi gerado")
    return _marcar_ano_em_curso([*por_classe, *por_resultado], anos[0])


def _por_ano(linhas: Iterable[dict]) -> Counter[int]:
    total: Counter[int] = Counter()
    for linha in linhas:
        total[linha["ano"]] += linha["n"]
    return total


# --- classes -------------------------------------------------------------------------

_CLASSES = "classes"
_ABAS_DAS_CLASSES = {
    "Protocolados": "protocolados",
    "Registrados à Presidência": "registrados_presidencia",
    "Distribuídos": "distribuidos",
    "Julgamentos": "julgamentos",
}


def _linhas_da_aba(aba: list[list[Celula]], indicador: str) -> Iterator[dict]:
    """Os blocos da aba, um por ano: o ano sozinho, o cabeçalho, uma linha por classe e a soma, que se confere."""
    ano: int | None = None
    bloco: list[dict] = []
    for bruta in aba:
        match [celula for celula in bruta if celula not in {None, ""}]:
            case [int() as numero] if not bloco:
                ano = numero
            case [int() as soma] | [str(), int() as soma]:
                if not bloco or sum(linha["n"] for linha in bloco) != soma:
                    _recusar(_CLASSES, f"trouxe em {indicador}, no ano {ano}, uma soma que não confere")
                yield from bloco
                ano, bloco = None, []
            case [str() as sigla, str(), int() as n] if ano is not None:
                bloco.append(_linha(ano, indicador, n, classe=sigla))
            case [] | [str()] | ["Classe", "Dsc Classe", str()]:
                pass
            case outra:
                _recusar(_CLASSES, f"trouxe em {indicador} uma linha fora do formato: {outra!r}")
    if bloco:
        _recusar(_CLASSES, f"acabou em {indicador} no meio do ano {ano}")


def _parse_classes(conteudo: bytes) -> list[dict]:
    if not conteudo.startswith(INICIO_DO_ZIP):
        _recusar(_CLASSES, "não é uma planilha .xlsx")
    abas = ler_xlsx(conteudo)
    linhas = []
    for nome, indicador in _ABAS_DAS_CLASSES.items():
        da_aba = list(_linhas_da_aba(abas.get(nome, []), indicador))
        if not da_aba:
            _recusar(_CLASSES, f"veio sem os números da aba {nome!r}")
        linhas.extend(da_aba)
    atualizacao = next(
        (ano for linha in abas["Protocolados"] for celula in linha
         if isinstance(celula, str) and (ano := _ano_da_atualizacao(celula)) is not None), None,
    )
    if atualizacao is None:
        _recusar(_CLASSES, "veio sem a data em que foi gerado")
    return _marcar_ano_em_curso(linhas, atualizacao)


class Serie(NamedTuple):
    """Um arquivo de estatísticas: o endereço e a leitura dele."""

    url: str
    ler: Callable[[bytes], list[dict]]


SERIES = {
    _MOVIMENTO: Serie(f"{_PASTA}/movimentacao.mhtml", _parse_movimento),
    _CLASSES: Serie(f"{_PASTA}/Pesquisa_por_Classe_todos_os_anos.xlsx", _parse_classes),
    _CONTROLE: Serie(
        f"{_PASTA}/estatistica/ControleConcentradoGeral/CC_Geral.mhtml", _parse_controle_concentrado
    ),
}


def parse_estatisticas(conteudo: bytes, serie: str) -> list[dict]:
    """Uma linha por número da ``serie``, com as chaves de :data:`COLUNAS_ESTATISTICAS`; a célula vazia não sai.

    Raises:
        PaginaInesperadaError: O arquivo não tem as tabelas esperadas, ou uma soma dele não confere.
    """
    return SERIES[serie].ler(conteudo)
