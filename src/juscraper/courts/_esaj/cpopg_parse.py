"""Leitura dos arquivos baixados da consulta de primeiro grau (CPOPG) do eSAJ."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import TypeVar
from urllib.parse import parse_qs, urlparse

from juscraper.common.sob_demanda import pd, tqdm

from ...common.avisos import avisar
from ...common.caminhos import ler_arquivo_ou_pasta
from ...common.cnj import CNJ_FORMATADO_RE
from ...common.texto import sem_acento
from ...core.failures import COLUNA_MOTIVO_FALHA, MOTIVO_RESPOSTA_INESPERADA, descrever_erro, falha_vira_linha
from ...core.html import HtmlElement, css_first, css_select, element_classes, element_text, parse_html
from ...core.tabelas import (
    coerce_br_date_and_datetime_columns,
    coerce_br_date_columns,
    colunas_na_ordem,
    esvaziar_data_ausente,
)
from .escolha_da_decisao import SINAL_NAO_ENCONTRADO
from .falhas_processo import (
    arquivos_e_falhas,
    avisar_falhas_de_processo,
    cnj_da_pasta,
    codigo_do_arquivo,
    com_linhas_de_falha,
    numero_da_chave,
)
from .outro_sistema import COLUNA_OUTRO_SISTEMA
from .parse import DATA_AUSENTE
from .pasta import documento_vinculado
from .processo import LISTA_DO_CPOPG, lista_da_pagina
from .secoes import (
    cabecalho_da_tabela,
    linhas_da_tabela,
    tabela_da_delegacia,
    tabela_da_secao,
    tabela_das_audiencias,
    tabela_do_historico_de_classes,
)

_T = TypeVar('_T')

_LinhasDoArquivo = dict[str, list[dict]]
"""As linhas que um arquivo dá a cada tabela do ``cpopg``, pelo nome dela."""

# Mapping from normalized dt/dd labels to canonical dados keys
_CANONICAL_KEYS = {
    'assunto': 'assunto',
    'foro': 'foro',
    'vara': 'orgao_julgador',  # a vara é o órgão julgador do 1º grau (#12)
    'juiz': 'juiz',
    'classe': 'classe',
    'valor_da_acao': 'valor_acao',
    'distribuicao': 'data_distribuicao',
    'data_de_distribuicao': 'data_distribuicao',
    'recebido_em': 'data_distribuicao',
}

_BASIC_SELECTORS = (
    ('processo', 'span', 'numeroProcesso'),
    ('classe', 'span', 'classeProcesso'),
    ('assunto', 'span', 'assuntoProcesso'),
    ('foro', 'span', 'foroProcesso'),
    ('orgao_julgador', 'span', 'varaProcesso'),
    ('juiz', 'span', 'juizProcesso'),
    ('data_distribuicao', 'div', 'dataHoraDistribuicaoProcesso'),
    ('valor_acao', 'div', 'valorAcaoProcesso'),
)
_IDENTIDADE = ('id_cnj', 'cd_processo')
_BASIC_COLUMNS = (
    'file_path',
    *_IDENTIDADE,
    *(field for field, _, _ in _BASIC_SELECTORS),
    'data_hora_distribuicao',
    'situacao',
    COLUNA_OUTRO_SISTEMA,
    'tipo_distribuicao',
)
_PARTY_COLUMNS = ('file_path', 'tipo', 'nome', 'advogados', 'reu_preso')
_MOVEMENT_COLUMNS = (
    'file_path', 'data', 'movimento', 'observacao', 'cd_documento', 'documento_publico', 'caminho_documento',
)
_MISC_PETITION_COLUMNS = ('file_path', 'data', 'tipo')
# Blocos lidos pelo cabeçalho da tabela: cada coluna é o rótulo do ``<th>``
# normalizado (``_normalize_field_name``), salvo os de ``_COLUNA_DO_ROTULO``.
_HEARING_COLUMNS = ('file_path', 'data', 'audiencia', 'situacao', 'qt_pessoas')
_CLASS_HISTORY_COLUMNS = ('file_path', 'data', 'tipo', 'classe', 'area', 'motivo')
_INCIDENT_COLUMNS = ('file_path', 'data', 'classe', 'id_incidente', 'cd_incidente')
_POLICE_COLUMNS = ('file_path', 'documento', 'numero', 'distrito_policial', 'municipio')
_COLUNA_DO_ROTULO = {'recebido_em': 'data'}
# Tabelas do processo além de ``basicos``, com as colunas de cada uma, na ordem do dict do ``cpopg``.
_TABELAS_DO_PROCESSO = {
    'partes': _PARTY_COLUMNS,
    'movimentacoes': _MOVEMENT_COLUMNS,
    'peticoes_diversas': _MISC_PETITION_COLUMNS,
    'audiencias': _HEARING_COLUMNS,
    'historico_classes': _CLASS_HISTORY_COLUMNS,
    'incidentes': _INCIDENT_COLUMNS,
    'delegacia': _POLICE_COLUMNS,
}
# Fora das tuplas acima, que dizem também os rótulos esperados na página (``registros_da_tabela``).
_COLUNAS_NA_SAIDA = {
    nome: ('file_path', *_IDENTIDADE, *colunas[1:]) for nome, colunas in _TABELAS_DO_PROCESSO.items()
}
# Label written as bare text, without the span the eSAJ uses (legacy samples).
_BARE_LAWYER_LABEL = re.compile(r'Advogad[oa]:')


def _normalize_field_name(label: str) -> str:
    """Convert a Portuguese label like 'Processo principal' to 'processo_principal'."""
    text = label.strip().rstrip(":").lower()
    # Tira só os acentos; "º" e "ª" não são acento e saem com o resto dos
    # símbolos, sem virar "o" e "a" (o que ``para_ascii`` faria).
    text = sem_acento(text)
    text = re.sub(r'[^a-z0-9\s]', '', text)
    return re.sub(r'\s+', '_', text.strip())


def cpopg_parse_manager(
    path: str, metodo: str, pedidos: list | None = None, *, sinal: str = SINAL_NAO_ENCONTRADO,
) -> dict[str, pd.DataFrame]:
    """Lê os arquivos baixados da consulta processual de primeiro grau e devolve um dicionário de DataFrames.

    Args:
        path: Arquivo ou diretório com os arquivos baixados.
        metodo: Método público que abre o ``UserWarning`` das falhas (``"TJACScraper.cpopg_parse"``).
        pedidos: CNJs do lote: com eles, só os arquivos e as falhas desses
            números entram no resultado, e o que um download anterior deixou na
            pasta fica de fora. ``None`` lê a pasta inteira.
        sinal: O de :func:`~juscraper.courts._esaj.falhas_processo.avisar_falhas_de_processo`.

    Returns:
        Dicionário cujas chaves são os nomes das tabelas e cujos valores são
            DataFrames com os dados lidos dos processos. Quando ``path`` é um
            diretório, ``basicos`` ganha a coluna ``motivo_falha``: ``None`` em
            cada arquivo lido e ``resposta_inesperada`` no arquivo que o parser
            recusa, que fica numa linha com ``file_path``, ``processo`` (o CNJ
            da pasta do processo) e as demais colunas ``None``. O processo que
            ``cpopg_download`` não baixou nessa pasta ganha uma linha com
            ``processo`` e o motivo do download. As falhas também saem num
            único ``UserWarning``.

    Raises:
        ValueError: Quando ``path`` é um diretório sem falha de download
            registrada e nenhum arquivo dele pôde ser lido, porque todos
            falharam ou porque não há ``.html``. Devolver ``{}`` esconderia uma
            falha de leitura atrás de um resultado vazio. Com falha de download
            registrada, as tabelas saem vazias, com as linhas de falha em
            ``basicos``.
        FileNotFoundError: Quando ``path`` não existe.
    """
    return ler_arquivo_ou_pasta(path, _ler_um_arquivo, lambda pasta: _ler_pasta(pasta, metodo, pedidos, sinal))


def _ler_um_arquivo(arquivo: Path) -> dict[str, pd.DataFrame]:
    """As tabelas do arquivo passado ao :func:`cpopg_parse_manager`; o erro de leitura propaga como veio."""
    unico = cpopg_parse_single(str(arquivo))
    return {**unico, 'basicos': ordenar_basicos(unico['basicos'])}


def _ler_pasta(root: Path, metodo: str, pedidos: list | None, sinal: str) -> dict[str, pd.DataFrame]:
    """As tabelas da pasta passada ao :func:`cpopg_parse_manager`, com as linhas de falha e o aviso delas."""
    root = pasta_do_grau(root, 'cpopg')
    files, sem_arquivo = arquivos_e_falhas(root, arquivos_candidatos(root), pedidos)
    with tqdm(files, desc="Processando documentos") as barra:
        parsed, falhas = ler_arquivos(barra, linhas_do_html)
    if not parsed and not sem_arquivo:
        raise nenhum_arquivo_lido(root, len(files), falhas)
    result = _com_falhas(parsed, falhas, sem_arquivo)
    avisar_falhas_de_processo(
        sem_arquivo,
        [f"{file}: {MOTIVO_RESPOSTA_INESPERADA} ({descrever_erro(error)})" for file, error in falhas],
        metodo,
        "Eles saem na tabela basicos",
        sinal=sinal,
    )
    return result


def tabelas_do_processo(arquivos: list[Path], sem_arquivo: dict[str, str]) -> dict[str, pd.DataFrame]:
    """As tabelas de um processo do lote da retomada, sem aviso: as dos ``arquivos`` dele, ou a linha de falha.

    ``sem_arquivo`` é ``{CNJ: motivo}`` do processo que não foi baixado; o
    arquivo que o parser recusa vira a linha ``resposta_inesperada`` de
    ``basicos``, como em :func:`cpopg_parse_manager`.
    """
    return _com_falhas(*ler_arquivos(arquivos, linhas_do_html), sem_arquivo)


def _com_falhas(
    parsed: list[_LinhasDoArquivo], falhas: list[tuple[Path, Exception]], sem_arquivo: dict[str, str],
) -> dict[str, pd.DataFrame]:
    """As tabelas dos arquivos lidos, com a linha de cada falha (de leitura e de download) em ``basicos``."""
    # Nenhum processo lido: as linhas de falha vão em tabelas vazias.
    result = _montar_tabelas(parsed) if parsed else tabelas_vazias()
    result['basicos'] = com_linhas_de_falha(result['basicos'], [
        *({'file_path': str(file), **_identidade(file), 'processo': cnj_da_pasta(file),
           COLUNA_MOTIVO_FALHA: MOTIVO_RESPOSTA_INESPERADA}
          for file, _ in falhas),
        *({'id_cnj': numero_da_chave(cnj), 'processo': numero_da_chave(cnj), COLUNA_MOTIVO_FALHA: motivo}
          for cnj, motivo in sem_arquivo.items()),
    ])
    result['basicos'] = ordenar_basicos(result['basicos'])
    return result


def ler_arquivos(files: Iterable[Path], ler: Callable[[Path], _T]) -> tuple[list[_T], list[tuple[Path, Exception]]]:
    """O que ``ler`` tira de cada arquivo e o erro de cada arquivo que o parser recusou."""
    lidos = []
    falhas: list[tuple[Path, Exception]] = []
    for file in files:
        try:
            lido = ler(file)
        except Exception as error:
            if not falha_vira_linha(error):
                raise
            falhas.append((file, error))
            continue
        lidos.append(lido)
    return lidos, falhas


def pasta_do_grau(raiz: Path, grau: str) -> Path:
    """A pasta do ``grau`` (``"cpopg"`` ou ``"cposg"``) em ``raiz``, ou a própria ``raiz``, se ela não existe.

    O download de cada grau grava em ``<path>/<grau>/``, com os mesmos nomes no mesmo ``download_path``: havendo a
    pasta do grau, só ela entra.
    """
    do_grau = raiz / grau
    return do_grau if do_grau.is_dir() else raiz


def arquivos_candidatos(root: Path) -> list[Path]:
    """Os ``.html`` de processo sob ``root``, que o parse do ``cpopg`` e o do ``cposg`` leem, em ordem.

    A listagem do sistema de arquivos não tem ordem garantida (o ext4 não
    ordena), e ela decide a ordem das linhas.
    """
    return sorted(file for file in root.rglob("*.html") if file.is_file())


def ordenar_basicos(basicos: pd.DataFrame) -> pd.DataFrame:
    """``basicos`` com as colunas numa ordem que não depende da ordem dos processos lidos.

    Primeiro as fixas (:data:`_BASIC_COLUMNS`), todas, vazias na pasta de
    ``retomada`` gravada antes de uma delas existir; depois os campos de rótulo da
    página (``_fill_extra_fields``), que variam entre processos, em ordem
    alfabética, e ``motivo_falha`` por último. Sem isso, a junção das tabelas
    dos processos poria as colunas na ordem em que aparecem, que muda com a
    ordem dos arquivos (sem ``retomada``) ou com a de ``id_cnj`` (com ela).
    """
    colunas = set(basicos.columns)
    finais = [COLUNA_MOTIVO_FALHA] if COLUNA_MOTIVO_FALHA in colunas else []
    extras = sorted(colunas.difference(_BASIC_COLUMNS, finais))
    return basicos.reindex(columns=[*_BASIC_COLUMNS, *extras, *finais])


def tabelas_vazias() -> dict[str, pd.DataFrame]:
    """As tabelas do ``cpopg`` sem linhas, para o lote em que nenhum processo foi baixado."""
    return {
        'basicos': pd.DataFrame(columns=[*_BASIC_COLUMNS, COLUNA_MOTIVO_FALHA]),
        **{nome: pd.DataFrame(columns=list(colunas)) for nome, colunas in _COLUNAS_NA_SAIDA.items()},
    }


def _identidade(arquivo: Path) -> dict[str, str | None]:
    """O número pedido e o código do eSAJ, do caminho que o download deu ao arquivo; ``None`` fora dele."""
    return {'id_cnj': cnj_da_pasta(arquivo), 'cd_processo': codigo_do_arquivo(arquivo)}


def com_identidade(tabela: pd.DataFrame) -> pd.DataFrame:
    """A ``tabela`` gravada na ``retomada`` com ``id_cnj`` e ``cd_processo``, que a pasta antiga não tem.

    Os dois saem do ``file_path`` gravado; na linha sem arquivo (o processo que não foi baixado), ``id_cnj`` é o
    ``processo``. O valor já gravado fica.
    """
    do_arquivo = {arquivo: _identidade(Path(arquivo)) for arquivo in tabela['file_path'].dropna().unique()}
    sem_arquivo = tabela.reindex(columns=['processo'])['processo'].where(tabela['file_path'].isna(), None)
    tabela = tabela.copy()
    for nome in _IDENTIDADE:
        lidos = [do_arquivo.get(arquivo, {}).get(nome) for arquivo in tabela['file_path']]
        coluna = pd.Series(lidos, index=tabela.index, dtype=object)
        if nome == 'id_cnj':
            coluna = coluna.where(coluna.notna(), sem_arquivo)
        if nome in tabela:
            coluna = tabela[nome].astype(object).where(tabela[nome].notna(), coluna)
        tabela[nome] = coluna
    return colunas_na_ordem(tabela, ['file_path', *_IDENTIDADE])


def nenhum_arquivo_lido(
    root: Path, candidatos: int, falhas: list[tuple[Path, Exception]], consulta: str = "CPOPG",
) -> ValueError:
    """O erro da pasta da ``consulta`` (``"CPOPG"``, ``"CPOSG"``) de que nenhum arquivo de processo foi lido."""
    if candidatos == 0:
        return ValueError(
            f"Nenhum arquivo do {consulta} lido em {root}: nenhum arquivo candidato "
            "(.html de processo) encontrado no diretório."
        )
    arquivo, erro = falhas[0]
    return ValueError(
        f"Nenhum arquivo do {consulta} lido em {root}: {candidatos} arquivo(s) candidato(s), "
        f"{len(falhas)} com erro. Primeiro erro, em {arquivo.name}: {descrever_erro(erro)}"
    )


def cpopg_parse_single(path: str) -> dict[str, pd.DataFrame]:
    """Lê um arquivo baixado da consulta CPOPG do eSAJ."""
    if not path.endswith('.html'):
        raise ValueError(f"Unknown file extension for path: {path}")
    return cpopg_parse_single_html(path)


def _extract_basic_data(doc: HtmlElement, path: str) -> dict:
    """Extract stable identifiers from the standard process header."""
    data = dict.fromkeys(_BASIC_COLUMNS)
    data['file_path'] = path
    for field, tag_name, element_id in _BASIC_SELECTORS:
        tag = css_first(doc, f'{tag_name}#{element_id}')
        if tag is not None:
            data[field] = element_text(tag, strip=True)
    data['situacao'] = _extract_status(doc)
    return data


def _extract_status(doc: HtmlElement) -> str | None:
    """Return the status tag of the process header ("Extinto", "Suspenso"...).

    The main-process header marks it as ``#labelSituacaoProcesso``; the
    incident header puts an unnamed ``unj-tag`` in the same ``div`` as the
    ``unj-larger`` class and number. Other tags of the header, such as
    "Tramitação prioritária", sit outside both places.
    """
    tag = css_first(doc, 'span#labelSituacaoProcesso')
    if tag is None:
        header = css_first(doc, 'div#containerDadosPrincipaisProcesso')
        larger_tag = css_first(header, 'span.unj-larger') if header is not None else None
        parent = larger_tag.getparent() if larger_tag is not None else None
        tag = css_first(parent, 'span.unj-tag') if parent is not None else None
    return element_text(tag, strip=True) if tag is not None else None


def _fill_incident_header(doc: HtmlElement, data: dict) -> None:
    """Fill process number and class from the incident-page header."""
    if data['processo'] is not None:
        return

    larger_tag = css_first(doc, 'span.unj-larger')
    if larger_tag is None:
        return

    cnj, classe = split_incident_header(element_text(larger_tag, strip=True))
    if cnj:
        data['processo'] = cnj
    if data['classe'] is None and classe:
        data['classe'] = classe


def split_incident_header(text: str) -> tuple[str | None, str | None]:
    """Separa o cabeçalho de incidente do eSAJ, "Classe (CNJ)", em ``(cnj, classe)``.

    Usado pelos parsers do cpopg e do cposg; a parte ausente vem ``None``. A
    classe é o texto antes do CNJ, então um número sozinho não gera classe.
    """
    match = CNJ_FORMATADO_RE.search(text)
    head = text[:match.start()] if match else text
    classe = re.sub(r'\s*\(.*$', '', head).strip()
    return (match.group(0) if match else None), (classe or None)


def _find_parent_col(node: HtmlElement) -> HtmlElement | None:
    """Primeiro ancestral ``div`` com classe começando por ``col-``."""
    atual = node.getparent()
    while atual is not None:
        if atual.tag == 'div' and any(cls.startswith('col-') for cls in element_classes(atual)):
            return atual
        atual = atual.getparent()
    return None


def _extract_labeled_value(label_span: HtmlElement) -> tuple[str, str] | None:
    """Resolve one dynamic label and its sibling value."""
    key = _normalize_field_name(element_text(label_span, strip=True))
    if not key:
        return None
    parent_col = _find_parent_col(label_span)
    if parent_col is None:
        return None
    value_div = parent_col.find('.//div')
    if value_div is None or css_first(value_div, 'span.unj-larger') is not None:
        return None
    value = element_text(value_div, strip=True)
    if not value:
        return None
    return _CANONICAL_KEYS.get(key, key), value


def _fill_extra_fields(doc: HtmlElement, data: dict) -> None:
    """Fill dynamic fields represented by visible unj-label spans."""
    sections = (
        section
        for section in (
            css_first(doc, 'div#containerDadosPrincipaisProcesso'),
            css_first(doc, 'div#maisDetalhes'),
        )
        if section is not None
    )
    for section in sections:
        for label_span in css_select(section, 'span.unj-label'):
            extracted = _extract_labeled_value(label_span)
            if extracted is None:
                continue
            canonical, value = extracted
            if canonical not in data or data[canonical] is None:
                data[canonical] = value


def _party_cell_pieces(node: HtmlElement) -> Iterator[tuple[str, bool]]:
    """Os textos da célula da parte, na ordem, cada um dizendo se está num rótulo ``span.mensagemExibindo``.

    A marca "Réu Preso" (``span.reuPreso``) fica de fora, com o que estiver dentro dela.
    """
    if node.tag == 'span' and 'reuPreso' in element_classes(node):
        return
    is_label = node.tag == 'span' and 'mensagemExibindo' in element_classes(node)
    if node.text:
        yield node.text, is_label
    for child in node:
        yield from _party_cell_pieces(child)
        if child.tail:
            yield child.tail, is_label


def _split_party_cell(cell: HtmlElement) -> tuple[str, list[str]]:
    """Separa a célula da parte no nome da parte e nos representantes.

    Cada representante vem depois de um rótulo ``span.mensagemExibindo``, cujo
    texto muda com o papel e o gênero ("Advogado:", "Advogada:", "Soc.
    Advogados:", "Def. Púb:", "Procurador:"); a separação segue o rótulo, e
    não o texto. O texto solto "Advogado:"/"Advogada:" também separa, nas
    páginas sem o rótulo. Comentários ficam de fora, como no ``get_text``.

    A marca "Réu Preso" (``span.reuPreso``) fica fora do nome; quem a lê é
    :func:`_extract_parties`, na coluna ``reu_preso``.
    """
    groups: list[list[str]] = [[]]
    for raw, is_label in _party_cell_pieces(cell):
        stripped = raw.strip()
        if is_label or _BARE_LAWYER_LABEL.fullmatch(stripped):
            groups.append([])
        elif stripped:
            groups[-1].append(stripped)
    party_name, *lawyers = (' '.join(group) for group in groups)
    return party_name, [lawyer for lawyer in lawyers if lawyer]


def _party_rows(table: HtmlElement | None) -> list[list[HtmlElement]]:
    """As células de cada linha de parte da tabela (nenhuma sem a tabela)."""
    if table is None:
        return []
    rows = (list(row.iter('td')) for row in table.iter('tr'))
    return [cells for cells in rows if len(cells) >= 2]


def _extract_parties(doc: HtmlElement, path: str) -> list[dict]:
    """Partes e representantes, na ordem da página.

    Quando o processo tem mais partes do que a página mostra de início, o
    eSAJ põe a lista completa em ``table#tableTodasPartes``, escondida até o
    clique em "Mais", e a ``table#tablePartesPrincipais`` fica só com as
    primeiras; a completa vale quando tem pelo menos tantas linhas quanto a
    principal.

    ``reu_preso`` diz se a célula traz a marca "Réu Preso" (``span.reuPreso``).
    A marca não diz a situação de hoje: fica em processos arquivados há anos e
    indica que o réu esteve preso em algum momento do processo (observação do
    tjsp-criminal, de Thaís Lima).
    """
    rows = max(
        _party_rows(css_first(doc, 'table#tableTodasPartes')),
        _party_rows(css_first(doc, 'table#tablePartesPrincipais')),
        key=len,
    )
    parties = []
    for cells in rows:
        type_tag = css_first(cells[0], 'span.tipoDeParticipacao')
        party_type = element_text(type_tag, strip=True) if type_tag is not None else ''
        party_name, lawyers = _split_party_cell(cells[1])
        if not party_name:
            continue
        parties.append({
            'file_path': path,
            'tipo': party_type,
            'nome': party_name,
            'advogados': lawyers,
            'reu_preso': css_first(cells[1], 'span.reuPreso') is not None,
        })
    return parties


def _movement_rows(doc: HtmlElement, path: str) -> list[HtmlElement]:
    """Return the movement rows of the page, in the order the eSAJ lists them.

    Older pages carry the whole list in ``#tabelaTodasMovimentacoes``. Current
    pages leave ``#containerMovimentacoes`` empty until "Exibir movimentações";
    ``cpopg_download`` fills it with every page of the list. A page without
    the list that still has the button was saved before that, and an empty table
    there would read as a process without movements.
    """
    lista = lista_da_pagina(doc, LISTA_DO_CPOPG)
    if lista is not None:
        return css_select(lista, LISTA_DO_CPOPG.linha)
    if css_first(doc, '#btnExibirMovimentacoes') is not None:
        avisar(
            f"{path}: a página do processo não traz as movimentações, que o eSAJ "
            "carrega à parte; a tabela 'movimentacoes' sai vazia para ele. "
            "Baixe o processo de novo com cpopg_download, que substitui o HTML "
            "salvo sem as movimentações."
        )
    return []


def _movement_description(cell: HtmlElement) -> str:
    """Movement name; rows with a linked document carry it inside the link."""
    link = css_first(cell, 'a.linkMovVincProc')
    if link is not None:
        return element_text(link, ' ', strip=True)
    partes: list[str] = [cell.text.strip()] if cell.text and cell.text.strip() else []
    partes.extend(child.tail.strip() for child in cell if child.tail and child.tail.strip())
    return ' '.join(partes)


def _movement_document(row: HtmlElement) -> dict:
    """Document linked to the movement: code and whether it opens without password.

    Rows without a document get ``None`` in both columns. ``caminho_documento``
    stays ``None`` here: the parser only reads the HTML, and the ``cpopg`` of
    :mod:`.cpopg` fills it with the PDF that ``download_pecas`` saved.
    """
    link = css_first(row, 'a.linkMovVincProc')
    documento = documento_vinculado(link) if link is not None else None
    if documento is None:
        return dict.fromkeys(('cd_documento', 'documento_publico', 'caminho_documento'))
    return {'cd_documento': documento.cd_documento, 'documento_publico': documento.publico, 'caminho_documento': None}


def _extract_movements(doc: HtmlElement, path: str) -> list[dict]:
    """Extract all process movements."""
    movements = []
    for row in _movement_rows(doc, path):
        cells = list(row.iter('td'))
        if len(cells) < 3:
            continue
        description_cell = cells[2]
        italic_span = css_first(description_cell, "span[style='font-style: italic;']")
        movements.append({
            'file_path': path,
            'data': element_text(cells[0], strip=True),
            'movimento': _movement_description(description_cell),
            'observacao': element_text(italic_span, strip=True) if italic_span is not None else '',
            **_movement_document(row),
        })
    return movements


_AS_RE = re.compile(r'\s+às\s+')


def _separar_distribuicao(data_distribuicao: str | None) -> tuple[str | None, str | None]:
    """``("dd/mm/aaaa hh:mm", "Livre")`` de "dd/mm/aaaa às hh:mm - Livre"; ``None`` na parte que falta.

    A primeira é a data e a hora que as colunas de data leem; o " às " vale
    também com outro espaço em volta (``&nbsp;``, quebra de linha). A segunda é
    o tipo de distribuição: o eSAJ escreve "Livre", "Sorteio", "Prevenção",
    "Encaminhamento", "Vinculada" ou "Dependência (<CNJ do processo principal>)",
    entre outros.
    """
    data_e_hora, _, tipo = (data_distribuicao or '').partition(' - ')
    return _AS_RE.sub(' ', data_e_hora).strip() or None, tipo.strip() or None


def registros_da_tabela(
    table: HtmlElement | None, path: str, nome: str, esperadas: tuple[str, ...],
) -> list[tuple[dict, HtmlElement]]:
    """Cada linha de ``table`` como ``{coluna: texto}``, pelos rótulos do cabeçalho, e a própria linha.

    A linha com outro número de células, como a "Não há ... vinculados a este
    processo" (uma célula só, com ``colspan``), fica de fora. O rótulo que não
    é uma das colunas ``esperadas`` da tabela ``nome`` sai num ``UserWarning``:
    sem ele, a coluna viria vazia sem aviso.
    """
    if table is None:
        return []
    columns = [
        _COLUNA_DO_ROTULO.get(name, name)
        for name in map(_normalize_field_name, cabecalho_da_tabela(table))
    ]
    if desconhecidas := [column for column in columns if column not in esperadas]:
        avisar(
            f"eSAJ: a tabela {nome} trouxe colunas que o juscraper não conhece ({', '.join(desconhecidas)}), "
            f"que ficam de fora; as esperadas são {', '.join(esperadas[1:])}."
        )
    return [
        ({'file_path': path, **dict(zip(columns, cells, strict=True))}, row)
        for cells, row in linhas_da_tabela(table)
        if len(cells) == len(columns)
    ]


def codigo_do_link(link: HtmlElement | None) -> str | None:
    """O ``processo.codigo`` do link para a página de um processo; ``None`` sem o link ou sem o código."""
    href = link.get('href', '') if link is not None else ''
    return (parse_qs(urlparse(href).query).get('processo.codigo') or [''])[0] or None


def incidentes_da_pagina(doc: HtmlElement, path: str) -> list[dict]:
    """Incidentes, ações incidentais, recursos e execuções: classe, CNJ e código de cada um.

    A célula da classe traz "Classe (CNJ)" num link para a página do incidente;
    ``cd_incidente`` é o ``processo.codigo`` desse link.
    """
    incidents = []
    for record, row in registros_da_tabela(
        tabela_da_secao(doc, 'Incidentes'), path, 'incidentes', _INCIDENT_COLUMNS,
    ):
        record['id_incidente'], record['classe'] = split_incident_header(record.get('classe') or '')
        record['cd_incidente'] = codigo_do_link(css_first(row, "a[href*='processo.codigo=']"))
        incidents.append(record)
    return incidents


def _records(table: HtmlElement | None, path: str, nome: str) -> list[dict]:
    """As linhas de ``table`` lidas pelo cabeçalho, com as colunas da tabela ``nome`` do ``cpopg``."""
    return [record for record, _ in registros_da_tabela(table, path, nome, _TABELAS_DO_PROCESSO[nome])]


def dados_da_pagina(doc: HtmlElement, path: str) -> dict:
    """O cabeçalho do processo (a linha de ``basicos``), com a data e o tipo da distribuição separados."""
    dados = _extract_basic_data(doc, path)
    _fill_incident_header(doc, dados)
    _fill_extra_fields(doc, dados)
    dados['data_distribuicao'], dados['tipo_distribuicao'] = _separar_distribuicao(dados['data_distribuicao'])
    return dados


def cpopg_parse_single_html(path: str) -> dict[str, pd.DataFrame]:
    """Lê um HTML baixado da consulta CPOPG do eSAJ."""
    return _montar_tabelas([linhas_do_html(path)])


def linhas_do_html(arquivo: str | Path) -> _LinhasDoArquivo:
    """As linhas de cada tabela que o HTML em ``arquivo`` traz, como :func:`_montar_tabelas` as junta."""
    path = str(arquivo)
    doc = parse_html(Path(path).read_text(encoding='utf-8'))
    lidas = {
        'basicos': [dados_da_pagina(doc, path)],
        'partes': _extract_parties(doc, path),
        'movimentacoes': _extract_movements(doc, path),
        'peticoes_diversas': _records(tabela_da_secao(doc, 'Petições diversas'), path, 'peticoes_diversas'),
        'audiencias': _records(tabela_das_audiencias(doc), path, 'audiencias'),
        'historico_classes': _records(tabela_do_historico_de_classes(doc), path, 'historico_classes'),
        'incidentes': incidentes_da_pagina(doc, path),
        'delegacia': _records(tabela_da_delegacia(doc), path, 'delegacia'),
    }
    identidade = _identidade(Path(path))
    return {nome: [{**linha, **identidade} for linha in linhas] for nome, linhas in lidas.items()}


def _montar_tabelas(lidos: list[_LinhasDoArquivo]) -> dict[str, pd.DataFrame]:
    """As tabelas dos arquivos ``lidos``, cada uma montada uma vez: uma por arquivo custava mais que ler o HTML."""
    tabelas = {'basicos': pd.DataFrame([linha for lido in lidos for linha in lido['basicos']])}
    for nome, colunas in _COLUNAS_NA_SAIDA.items():
        tabelas[nome] = pd.DataFrame([linha for lido in lidos for linha in lido[nome]], columns=colunas)
    # A data que falta vem como no cjsg (:data:`~juscraper.courts._esaj.parse.DATA_AUSENTE`, com a medição).
    for tabela in tabelas.values():
        esvaziar_data_ausente(tabela, ['data', 'data_distribuicao'], DATA_AUSENTE)
        coerce_br_date_columns(tabela, ['data'])
    coerce_br_date_and_datetime_columns(tabelas['basicos'], ['data_distribuicao'])
    return tabelas
