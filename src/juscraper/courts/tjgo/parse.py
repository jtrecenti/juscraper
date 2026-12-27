"""Leitura das páginas da busca de jurisprudência do TJGO (Projudi)."""
from __future__ import annotations

import re

from juscraper.common.avisos import avisar
from juscraper.common.cnj import format_cnj, numero_de_processo_valido
from juscraper.common.datas import ler_data_e_hora_br
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import html_para_texto
from juscraper.schemas.cjsg import Instancia, instancia_do_orgao

# Abertura de cada resultado. No HTML atual do portal a div traz atributos
# (``data-realizador``, ``data-id-arquivo``) depois da classe; o literal
# ``<div class="search-result">`` deixava de casar e o cjsg voltava vazio.
# Os valores podem conter ``>`` (``data-classe-acao='... -> Recursos -> ...'``),
# entao a tag so termina fora das aspas.
_RESULT_OPEN_RE = re.compile(
    r'<div class="search-result"'
    r"""(?:\s+[\w-]+(?:=(?:"[^"]*"|'[^']*'|[^\s>]+))?)*\s*>"""
)
# O número que identifica a decisão abre o ``<h4>`` do bloco; o resto do bloco (a ementa, os trechos do inteiro
# teor) pode citar outros processos. As decisões até maio de 2020, ao menos, o trazem com ponto no
# lugar do hífen (``5447441.46.2017.8.09.0051``); as de agosto de 2020 em diante, com hífen (25/12/2026).
_TITULO_RE = re.compile(r"\s*<h4>\s*([^<]*?)\s*<")
_ID_ARQUIVO_RE = re.compile(
    r"abrirArquivo\('ConsultaJurisprudencia',\s*'(\d+)'\)"
)
# Paragrafo da data, rotulado "Julgado em ..." desde nov/2026 (antes, "Publicado em", com a mesma data). É a data da
# publicação, a que o filtro do formulário compara, e não a do julgamento (medido em 26/12/2026).
_DATA_RE = re.compile(r"Julgado em\s*(\d{2}/\d{2}/\d{4}(?:\s+\d{2}:\d{2}:\d{2})?)?")


# Os órgãos do tribunal no seletor "Órgão" do formulário.
_DO_TRIBUNAL_RE = re.compile(r"câmara|seção|seções|órgão especial|conselho superior", re.IGNORECASE)
_MENSAGEM_DE_ERRO_RE = re.compile(r"var mensagemErro = '([^']*)'")


def mensagem_do_portal(html: str) -> str:
    """O aviso que o Projudi mostra numa janela (``mensagemErro``); vazio na busca atendida, com ou sem resultados."""
    achada = _MENSAGEM_DE_ERRO_RE.search(html)
    return "" if achada is None or achada.group(1) == "null" else achada.group(1)


def n_resultados(html: str) -> int | None:
    """Blocos de resultado da página; ``None`` quando ela não é a página da busca.

    A página da busca, com resultados ou vazia, traz o ``fieldset`` do
    formulário (``id="formLocalizar"``); a busca vazia, ou recusada pelo
    Turnstile (:func:`~juscraper.courts.tjgo.turnstile.recusou`), conta ``0``.
    """
    if 'id="formLocalizar"' not in html:
        return None
    return len(_RESULT_OPEN_RE.findall(html))


def resultados_da_pagina(html: str) -> tuple[int, list[str]] | None:
    """Blocos de resultado da página (:func:`n_resultados`) e o id do arquivo (``abrirArquivo``) de cada um."""
    n_itens = n_resultados(html)
    return None if n_itens is None else (n_itens, _ID_ARQUIVO_RE.findall(html))


def _instancia(orgao: str | None) -> Instancia | None:
    """De quem é a decisão; ``None`` no 1º grau (varas, juizados, UPJs), que a busca das duas instâncias também traz."""
    if instancia_do_orgao(orgao) == "turma_recursal":
        return "turma_recursal"
    return "segundo_grau" if _DO_TRIBUNAL_RE.search(orgao or "") else None


def _split_blocks(html: str) -> list:
    # Cada resultado comeca num <div class="search-result">, e o bloco vai ate o
    # proximo. Os resultados ficam dentro do <fieldset id="formLocalizar">; o
    # ultimo bloco termina no </fieldset>, para nao levar a paginacao, os modais
    # e os scripts do rodape da pagina.
    blocks = _RESULT_OPEN_RE.split(html)[1:]
    if blocks:
        blocks[-1] = blocks[-1].partition("</fieldset>")[0]
    return blocks


def _parse_block(block: str) -> dict:
    titulo_match = _TITULO_RE.match(block)
    titulo = titulo_match.group(1) if titulo_match else None
    processo = format_cnj(titulo) if numero_de_processo_valido(titulo) else None

    id_arquivo_match = _ID_ARQUIVO_RE.search(block)
    id_arquivo = id_arquivo_match.group(1) if id_arquivo_match else None

    # O bloco traz os paragrafos nesta ordem:
    # <p><b>serventia</b></p>  (a câmara ou turma: sai em ``orgao_julgador``, #12)
    # <p><b><i>relator</i></b></p>
    # <p><b><i>Julgado em ...</i></b></p>
    # <p class="conteudoTexto ementa">texto</p>  (sai em ``texto`` e, com o nome dos outros tribunais, em ``ementa``)
    # Depois do texto vem o bloco de trechos do INTEIRO TEOR, que nao entra.
    paragraphs = re.findall(r"<p([^>]*)>(.*?)</p>", block, re.DOTALL)
    orgao_julgador: str | None = None
    relator: str | None = None
    data_raw: str | None = None
    texto: str | None = None
    for attrs, content in paragraphs:
        if "conteudoTexto" in attrs:
            texto = html_para_texto(content)
            break
        # Campo curto, numa linha só. O clean_html poria espaço no lugar das tags
        # inline (``<b>foo</b>,`` -> ``"foo ,"``).
        cleaned = (html_para_texto(content) or "").replace("\n", " ")
        if not cleaned:
            continue
        data_match = _DATA_RE.match(cleaned)
        if data_match:
            data_raw = data_match.group(1)
            continue
        if orgao_julgador is None:
            orgao_julgador = cleaned
        elif relator is None:
            relator = cleaned

    data_publicacao, data_hora_publicacao = ler_data_e_hora_br(data_raw)
    return {
        "processo": processo,
        "id_arquivo": id_arquivo,
        "orgao_julgador": orgao_julgador,
        "instancia": _instancia(orgao_julgador),
        "relator": relator,
        "data_publicacao": data_publicacao,
        "data_hora_publicacao": data_hora_publicacao,
        "texto": texto,
        "ementa": texto,
    }


# Colunas do DataFrame (os campos de ``OutputCJSGTJGO``), para a busca sem
# resultado tambem as trazer.
_COLUNAS = list(_parse_block(""))


def cjsg_parse(raw_pages: list) -> pd.DataFrame:
    """Lê as páginas HTML da busca numa tabela, uma linha por decisão."""
    rows: list = []
    for html in raw_pages:
        if not html:
            continue
        rows.extend(_parse_block(block) for block in _split_blocks(html))
    sem_processo = [row["id_arquivo"] for row in rows if row["processo"] is None]
    if sem_processo:
        avisar(
            f"TJGO cjsg: {len(sem_processo)} de {len(rows)} decisão(ões) sem número de processo reconhecível no título "
            "do resultado, que o portal pode ter mudado; nessas linhas, processo sai None. "
            f"A primeira: id_arquivo {sem_processo[0]}."
        )
    return pd.DataFrame(rows, columns=_COLUNAS)
