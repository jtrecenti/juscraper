"""Parses downloaded files from the TJSP Consulta de Processos Originarios do Primeiro Grau (CPOSG)."""
from collections.abc import Iterable, Iterator
from datetime import date
from pathlib import Path

import pandas as pd
from tqdm import tqdm

from ...common.avisos import avisar
from ...common.caminhos import ler_arquivo_ou_pasta
from ...common.datas import e_data_ausente, ler_data_br
from ...core.failures import COLUNA_MOTIVO_FALHA, MOTIVO_RESPOSTA_INESPERADA, descrever_erro, falha_vira_linha
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from .._esaj.cpopg_parse import arquivos_candidatos, nenhum_arquivo_lido, split_incident_header
from .._esaj.falhas_processo import arquivos_e_falhas, avisar_falhas_de_processo, cnj_da_pasta, numero_da_chave
from .._esaj.parse import DATA_AUSENTE
from .._esaj.secoes import linhas_do_historico_de_classes

_FIELD_MAPPING = (
    ('classe', 'classe'),
    ('assunto', 'assunto'),
    ('seção', 'secao'),
    ('órgão julgador', 'orgao_julgador'),
    ('área', 'area'),
    ('relator', 'relator'),
    ('valor da ação', 'valor_da_acao'),
    ('origem', 'origem'),
    ('volume / apenso', 'volume_apenso'),
)

_OUTPUT_COLUMNS = (
    'id_cnj',
    'id_original',
    'processo',
    'status',
    'classe',
    'assunto',
    'secao',
    'orgao_julgador',
    'area',
    'relator',
    'valor_da_acao',
    'origem',
    'volume_apenso',
    'movimentacoes',
    'partes',
    'historico',
    'decisoes',
    'composicao',
    'primeira_inst',
    COLUNA_MOTIVO_FALHA,
)

_DETAIL_TABLE_STYLE = 'margin-left:15px; margin-top:1px;'


def cposg_parse(path: str) -> pd.DataFrame:
    """Interpreta os arquivos HTML do CPOSG em ``path``."""
    return cposg_parse_manager(path)


def cposg_parse_manager(
    path: str, metodo: str = "TJSPScraper.cposg_parse", pedidos: list | None = None,
) -> pd.DataFrame:
    """Interpreta o arquivo HTML do CPOSG em ``path``, ou os da pasta, em um DataFrame.

    A coluna ``motivo_falha`` é ``None`` em cada processo lido. O arquivo que
    não pode ser lido, ou que não é a página de um processo, vira uma linha com ``processo`` (o CNJ da pasta),
    ``motivo_falha`` igual a ``resposta_inesperada`` e as demais colunas
    ``None``. O processo que ``cposg_download`` não baixou nessa pasta vira
    uma linha com ``processo`` e o motivo do download. As falhas também saem
    num ``UserWarning``, aberto por ``metodo``. Com ``pedidos``, só os
    arquivos e as falhas desses CNJs da pasta entram, como em ``cpopg_parse_manager``.

    Raises:
        FileNotFoundError: Quando ``path`` não existe.
        ValueError: Quando a pasta não tem arquivo de processo nem falha de
            download registrada, como em ``cpopg_parse_manager``: a tabela
            vazia passaria por um download sem processo.
    """
    return ler_arquivo_ou_pasta(
        path, lambda arquivo: _tabela([arquivo], {}, metodo), lambda pasta: _tabela_da_pasta(pasta, metodo, pedidos),
    )


def _tabela(arquivos: list[Path], sem_arquivo: dict[str, str], metodo: str) -> pd.DataFrame:
    """As linhas dos ``arquivos`` e das falhas de download (``{CNJ: motivo}``), com o aviso das falhas."""
    with tqdm(arquivos, desc="Processando arquivos") as barra:
        dados, falhas = _linhas(barra, sem_arquivo)
    avisar_falhas_de_processo(sem_arquivo, falhas, metodo, "Eles saem no DataFrame")
    return pd.DataFrame(dados, columns=_OUTPUT_COLUMNS)


def _tabela_da_pasta(raiz: Path, metodo: str, pedidos: list | None) -> pd.DataFrame:
    """A :func:`_tabela` dos arquivos e das falhas registradas na pasta do ``cposg``."""
    # O download grava em <path>/cposg/; o cpopg, no mesmo download_path, em
    # <path>/cpopg/, com os mesmos nomes de arquivo. Só a pasta do cposg entra.
    if (raiz / 'cposg').is_dir():
        raiz = raiz / 'cposg'
    arquivos, sem_arquivo = arquivos_e_falhas(raiz, arquivos_candidatos(raiz), pedidos)
    if not arquivos and not sem_arquivo:
        raise nenhum_arquivo_lido(raiz, 0, [], "CPOSG")
    return _tabela(arquivos, sem_arquivo, metodo)


def tabela_vazia() -> pd.DataFrame:
    """A tabela do ``cposg`` sem linhas, para a pasta da retomada sem processo gravado."""
    return pd.DataFrame(columns=_OUTPUT_COLUMNS)


def linhas_do_processo(arquivos: list[Path], sem_arquivo: dict[str, str]) -> pd.DataFrame:
    """As linhas de um processo do lote da retomada, sem aviso: as dos ``arquivos`` dele, ou a linha de falha.

    ``sem_arquivo`` é ``{CNJ: motivo}`` do processo que não foi baixado; o
    arquivo que o parser recusa vira a linha ``resposta_inesperada``, como em
    :func:`cposg_parse_manager`.
    """
    return pd.DataFrame(_linhas(arquivos, sem_arquivo)[0], columns=_OUTPUT_COLUMNS)


def _linhas(arquivos: Iterable[Path], sem_arquivo: dict[str, str]) -> tuple[list[dict], list[str]]:
    """As linhas dos ``arquivos`` e das falhas de download, e uma entrada do aviso por arquivo recusado."""
    dados: list[dict] = []
    falhas = []
    for arq in arquivos:
        try:
            linhas = cposg_parse_single_html(arq)
        except Exception as e:
            if not falha_vira_linha(e):
                raise
            linhas, erro = [], descrever_erro(e)
        else:
            # Todo arquivo do download é a página de um processo; a que não
            # rende linha (página de erro do eSAJ gravada como processo) é falha.
            erro = "não é a página de um processo"
        # ``id_cnj`` é o número pedido, o da pasta: o cabeçalho do incidente pode não trazer o CNJ.
        pedido = cnj_da_pasta(arq)
        if linhas:
            dados.extend({**linha, 'id_cnj': pedido} for linha in linhas)
            continue
        dados.append({'id_cnj': pedido, 'processo': pedido, COLUNA_MOTIVO_FALHA: MOTIVO_RESPOSTA_INESPERADA})
        falhas.append(f"{arq}: {MOTIVO_RESPOSTA_INESPERADA} ({erro})")
    dados.extend(
        {'id_cnj': numero_da_chave(cnj), 'processo': numero_da_chave(cnj), COLUNA_MOTIVO_FALHA: motivo}
        for cnj, motivo in sem_arquivo.items()
    )
    return dados, falhas


def _extract_header(doc: HtmlElement) -> dict:
    """Extract process identifiers and status tags."""
    result = {}
    # No cabeçalho atual, o número fica em span#numeroProcesso.
    numero = css_first(doc, 'span#numeroProcesso')
    texto_numero = element_text(numero, strip=True) if numero is not None else None
    if texto_numero:
        result['id_original'] = result['processo'] = texto_numero
    else:
        result.update(_extract_header_sem_numero(doc))

    status_tags = css_select(doc, 'span.unj-tag')
    if status_tags:
        result['status'] = ' / '.join(element_text(tag, strip=True) for tag in status_tags)
    return result


def _extract_header_sem_numero(doc: HtmlElement) -> dict:
    """Lê o cabeçalho de uma página sem ``span#numeroProcesso``.

    Na página de incidente, span.unj-larger traz "Embargos de Declaração
    Criminal (CNJ)". Sem CNJ ali, o primeiro link para processo.codigo pode ser
    de um incidente ("Embargos de Declaração - 50000") ou do processo de 1ª
    instância.
    """
    processo_tag = css_first(doc, 'span.unj-larger')
    texto = element_text(processo_tag, strip=True) if processo_tag is not None else ''
    cnj, classe = split_incident_header(texto)
    if cnj:
        return {'id_original': cnj, 'processo': cnj, 'classe': classe}

    fields = {}
    id_link = css_first(doc, "a[href*='processo.codigo']")
    if id_link is not None:
        fields['id_original'] = element_text(id_link, strip=True)
    if processo_tag is not None:
        fields['processo'] = texto
    return fields


def _extract_labeled_fields(doc: HtmlElement) -> dict:
    """Map visible CPOSG labels to canonical result fields."""
    fields = {}
    for div in doc.iter('div'):
        label_span = css_first(div, 'span.unj-label')
        if label_span is None:
            continue
        label_text = element_text(label_span, strip=True).lower()
        value_div = div.find('.//div')
        if value_div is None:
            continue
        field_name = next((field for label, field in _FIELD_MAPPING if label in label_text), None)
        if field_name:
            fields[field_name] = element_text(value_div, strip=True)
    return fields


def _e_span_italico(node: HtmlElement) -> bool:
    return node.tag == 'span' and 'italic' in (node.get('style') or '')


def _iterar_textos_sem_italico(el: HtmlElement) -> Iterator[str]:
    if _e_span_italico(el):
        return
    if el.text:
        yield el.text
    for child in el:
        yield from _iterar_textos_sem_italico(child)
        if child.tail:
            yield child.tail


def _texto_sem_italico(node: HtmlElement, *, separator: str = '', strip: bool = True) -> str:
    """Texto de ``node`` ignorando qualquer ``<span>`` com ``style`` itálico."""
    textos = _iterar_textos_sem_italico(node)
    if strip:
        return separator.join(val for t in textos if (val := t.strip()))
    return separator.join(textos)


def _extract_movement_text(desc_cell: HtmlElement) -> str:
    """Extract a movement label without its italic description."""
    movimento_link = css_first(desc_cell, 'a.linkMovVincProc')
    if movimento_link is not None:
        return element_text(movimento_link, strip=True)

    antes_br: list[str] = []
    tem_br = False
    if desc_cell.text:
        antes_br.append(desc_cell.text)
    for child in desc_cell:
        if child.tag == 'br':
            tem_br = True
            break
        if not _e_span_italico(child):
            antes_br.append(_texto_sem_italico(child, strip=False))
        if child.tail:
            antes_br.append(child.tail)

    if not tem_br:
        return _texto_sem_italico(desc_cell, strip=True)

    movimento = ''.join(antes_br).strip()
    if movimento:
        return movimento
    return _texto_sem_italico(desc_cell, separator=' ', strip=True).split('\n')[0].strip()


def _data(texto: str) -> date | None:
    """``DD/MM/AAAA`` em ``date``; ``None`` fora do formato e na data que falta (``DATA_AUSENTE``, 30/12/1899)."""
    return None if e_data_ausente(texto, DATA_AUSENTE) else ler_data_br(texto)


def _extract_movements(movs_table: HtmlElement) -> list[dict]:
    """Extract the movement table in displayed order; ``data`` em ``date`` (``None`` fora de ``DD/MM/AAAA``)."""
    movements = []
    for row in css_select(movs_table, 'tr.movimentacaoProcesso'):
        cells = list(row.iter('td'))
        if len(cells) < 3 or not element_text(cells[0], strip=True):
            continue
        desc_cell = cells[2]
        descricao_span = next((span for span in desc_cell.iter('span') if _e_span_italico(span)), None)
        movements.append({
            'data': _data(element_text(cells[0], strip=True)),
            'movimento': _extract_movement_text(desc_cell),
            'descricao': element_text(descricao_span, strip=True) if descricao_span is not None else '',
        })
    return movements


_NON_TEXT_TAGS = frozenset({'input', 'script', 'style'})


def _split_party_cell(cell: HtmlElement) -> list[str]:
    """Split a party cell at ``br`` boundaries without joining adjacent labels."""
    segments: list[str] = []
    pieces: list[str] = []

    def _flush() -> None:
        segment = ' '.join(pieces).strip()
        if segment:
            segments.append(segment)
        pieces.clear()

    if cell.text and cell.text.strip():
        pieces.append(cell.text.strip())
    for child in cell:
        if child.tag == 'br':
            _flush()
        elif child.tag not in _NON_TEXT_TAGS:
            text = element_text(child, ' ', strip=True)
            if text:
                pieces.append(text)
        if child.tail and child.tail.strip():
            pieces.append(child.tail.strip())

    _flush()
    return segments


def _extract_parties(doc: HtmlElement) -> list[dict]:
    """Extract parties and their roles."""
    partes_table = css_first(doc, '#tableTodasPartes')
    if partes_table is None:
        partes_table = css_first(doc, '#tablePartesPrincipais')
    if partes_table is None or any("Não há Partes" in texto for texto in doc.itertext()):
        return []

    parties = []
    for index, row in enumerate(partes_table.iter('tr')):
        cells = list(row.iter('td'))
        if len(cells) < 2:
            continue
        party_type = element_text(cells[0], ' ', strip=True).removesuffix(':').strip()
        segments = _split_party_cell(cells[1])
        if not segments:
            continue
        party_id = index + 1
        parties.append({
            'id_parte': party_id,
            'nome': segments[0],
            'parte': party_type,
            'papel': party_type,
        })
        for segment in segments[1:]:
            role, separator, name = segment.partition(':')
            if separator and name.strip():
                parties.append({
                    'id_parte': party_id,
                    'nome': name.strip(),
                    'parte': party_type,
                    'papel': role.strip(),
                })
    return parties


def _extract_decisions(tables: list[HtmlElement]) -> list[dict]:
    """Extract judgment rows after the judgment-status header; ``data`` em ``date`` (``None`` fora do formato)."""
    header_index = next(
        (index for index, table in enumerate(tables) if "Situação do julgamento" in element_text(table)),
        -1,
    )
    if header_index < 0 or header_index + 1 >= len(tables):
        return []

    decisions = []
    for table in tables[header_index + 1:]:
        for row in table.iter('tr'):
            cells = list(row.iter('td'))
            if len(cells) < 3:
                continue
            data = element_text(cells[0], strip=True)
            if data and not data.isalpha():
                decisions.append({
                    'data': _data(data),
                    'situacao': element_text(cells[1], strip=True),
                    'decisao': element_text(cells[2], strip=True),
                })
    return decisions


def _extract_composition(tables: list[HtmlElement]) -> tuple[list[dict], str | None]:
    """Extract chamber composition and the first relator fallback."""
    composition_table = next(
        (table for table in tables if element_text(table).strip().startswith("Relator")),
        None,
    )
    if composition_table is None:
        return [], None

    composition = []
    fallback_relator = None
    for row in composition_table.iter('tr'):
        cells = list(row.iter('td'))
        if len(cells) < 2:
            continue
        participation = element_text(cells[0], strip=True)
        if not participation:
            continue
        magistrate = element_text(cells[1], strip=True)
        composition.append({'participacao': participation, 'magistrado': magistrate})
        if participation == "Relator" and magistrate and fallback_relator is None:
            fallback_relator = magistrate
    return composition, fallback_relator


def tabelas_de_detalhe(doc: HtmlElement) -> list[HtmlElement]:
    """As tabelas das seções da página do processo, na ordem dela."""
    return css_select(doc, f"table[style='{_DETAIL_TABLE_STYLE}']")


def cabecalho_da_pagina(doc: HtmlElement) -> dict:
    """O número, a situação e os campos com rótulo (classe, relator etc.) do cabeçalho do processo."""
    return {**_extract_header(doc), **_extract_labeled_fields(doc)}


def linhas_da_primeira_instancia(tables: list[HtmlElement]) -> list[list[HtmlElement]]:
    """As células de cada linha de "Números de 1ª Instância": número, foro, vara, juiz e observação."""
    header_index = next(
        (index for index, table in enumerate(tables) if "Nº de 1ª instância" in element_text(table)),
        -1,
    )
    if header_index < 0 or header_index + 1 >= len(tables):
        return []

    rows = (list(row.iter('td')) for row in tables[header_index + 1].iter('tr'))
    return [cells for cells in rows if len(cells) >= 5]


def _extract_first_instance(tables: list[HtmlElement]) -> list[dict]:
    """Extract first-instance references linked to the appeal."""
    fields = ('id_1a_inst', 'foro', 'vara', 'juiz', 'obs')
    return [
        {field: element_text(cell, strip=True) for field, cell in zip(fields, cells, strict=False)}
        for cells in linhas_da_primeira_instancia(tables)
    ]


def cposg_parse_single_html(html_path: str | Path) -> list[dict]:
    """Parse a single HTML document from CPOSG."""
    doc = parse_html(Path(html_path).read_text(encoding='utf-8'))

    if css_select(doc, '.linkProcesso'):
        return []
    # Formato antigo: tabelaTodasMovimentacoes. Atual: o eSAJ carrega as
    # movimentações à parte, e cposg_download as grava em tabelaMovimentacoesAjax.
    movs_table = css_first(doc, '#tabelaTodasMovimentacoes')
    if movs_table is None:
        movs_table = css_first(doc, '#tabelaMovimentacoesAjax')
    if movs_table is None:
        if css_first(doc, '#containerMovimentacoesAjax') is None:
            return []
        avisar(
            f"{html_path}: a página do processo não traz as movimentações, que o eSAJ "
            "carrega à parte; a coluna 'movimentacoes' sai vazia para ele. Baixe o "
            "processo de novo com cposg_download, que grava as movimentações no HTML."
        )

    result = cabecalho_da_pagina(doc)
    result['movimentacoes'] = _extract_movements(movs_table) if movs_table is not None else []
    result['partes'] = _extract_parties(doc)
    result['historico'] = linhas_do_historico_de_classes(doc)

    detail_tables = tabelas_de_detalhe(doc)
    result['decisoes'] = _extract_decisions(detail_tables)
    composition, fallback_relator = _extract_composition(detail_tables)
    if fallback_relator and not result.get('relator'):
        result['relator'] = fallback_relator
    result['composicao'] = composition
    result['primeira_inst'] = _extract_first_instance(detail_tables)

    for field in _OUTPUT_COLUMNS:
        result.setdefault(field, None)
    return [{field: result[field] for field in _OUTPUT_COLUMNS}]
