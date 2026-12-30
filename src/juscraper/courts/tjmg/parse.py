"""Parsing helpers for the TJMG jurisprudence search."""
from __future__ import annotations

import re
from datetime import date
from html import unescape
from urllib.parse import parse_qs, urlsplit

from juscraper.common.cnj import CNJ_FORMATADO_RE
from juscraper.common.datas import ler_data_br
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import clean_html, html_para_texto
from juscraper.core.exceptions import BuscaRecusadaError, HTTPSemanticError, PaginaInesperadaError
from juscraper.core.tabelas import coerce_br_date_columns

_INTERNAL_RE = re.compile(r"(\d\.\d{4}\.\d{2}\.\d{6}-\d/\d{3})")
_TIPO_RE = re.compile(r"\d+\s*-\s*Processo:\s*([^<\n]+?)(?:<br|</)", re.IGNORECASE)
_RELATOR_RE = re.compile(
    r"<strong>\s*Relator\(a\):\s*</strong>\s*([^<\n]+)", re.IGNORECASE
)
_DJULG_RE = re.compile(
    r"<strong>\s*Data de Julgamento:\s*</strong>\s*(\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)
_DPUBL_RE = re.compile(
    r"Data da publica[^<]*?</strong>\s*(\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)
_EMENTA_RE = re.compile(
    r"<strong>\s*Ementa:\s*</strong>(.*?)</div>", re.DOTALL | re.IGNORECASE
)
# Erro do banco do portal, mostrado no aviso da página no lugar dos resultados,
# como em "Ocorreu um erro na busca por Palavras - ORA-20000: Oracle Text error:
# DRG-10599: a coluna não está indexada".
_ERRO_DE_BUSCA_RE = re.compile(
    r'<p class="aviso">\s*(Ocorreu um erro na busca[^<]*)', re.IGNORECASE
)
# Com acórdãos de repetitivos entre os resultados, o portal mostra só a contagem
# por categoria, com um link para cada lista, e nenhum resultado.
_CATEGORIZADA_RE = re.compile(r"<h1>\s*Resultado da busca \(Categorizada\)", re.IGNORECASE)
_CATEGORIA_RE = re.compile(
    r"<td>([^<]+?):</td>\s*<td><a ([^>]*)>(\d+) documento\(s\) encontrado\(s\)</a>",
    re.IGNORECASE,
)
# A busca comum com resultados demais, no aviso da página no lugar da lista: "Sua pesquisa encontrou muitos
# resultados (11.170) e não pode ser exibida". Só no aviso: a ementa que cite a expressão não é a recusa.
MUITOS_RESULTADOS_RE = re.compile(r'<p class="aviso">[^<]*?muitos resultados\s*\(([\d.,]+)\)', re.IGNORECASE)
_HREF_RE = re.compile(r"""href=["']([^"']*)["']""", re.IGNORECASE)
_PROC_ID_RE = re.compile(
    r"procAno=(\d+)&procCodigo=(\d+)&procCodigoOrigem=(\d+)"
    r"&procNumero=(\d+)&procSequencial=(\d+)&procSeqAcordao=(\d+)"
)


class TJMGBuscaSemListaError(HTTPSemanticError):
    """O portal respondeu à busca sem a lista de resultados.

    Duas páginas observadas ao vivo viravam um DataFrame vazio, como se não
    houvesse resultados: o erro ``ORA-20000 ... DRG-10599: a coluna não está
    indexada``, visto em 15/11/2026 nas buscas sem filtro de data e em algumas
    faixas longas, e a busca categorizada, quando há acórdãos de repetitivos
    no resultado.

    O ``cjsg_download`` levanta o erro do banco logo depois da página 1 e
    segue as listas da busca categorizada; o parse levanta os dois, para as
    páginas baixadas antes disso.
    """


def listas_da_busca_categorizada(html: str) -> list[tuple[str, dict[str, list[str]]]]:
    """``(categoria, parâmetros do link)`` de cada lista da busca categorizada.

    Vazia quando ``html`` não é a busca categorizada. Os parâmetros são os da
    query do link, cada um com todos os valores, na ordem: como
    ``{"excluirRepetitivos": ["true"], ...}`` para os acórdãos e
    ``{"listaClasse": ["600"], ...}`` para os de repetitivos. O link repete os
    filtros de lista da busca (``listaClasse=8&listaClasse=600``, 18/12/2026).
    """
    if not _CATEGORIZADA_RE.search(html):
        return []
    listas = []
    for nome, atributos, _ in _CATEGORIA_RE.findall(html):
        href = _HREF_RE.search(atributos)
        link = href.group(1) if href else ""
        listas.append((clean_html(nome) or nome, parse_qs(urlsplit(unescape(link)).query)))
    return listas


def _busca_sem_lista(html: str) -> str | None:
    """Explica por que a página não traz a lista de resultados, ou ``None`` se traz."""
    erro = _ERRO_DE_BUSCA_RE.search(html)
    if erro:
        return (
            f"TJMG devolveu um erro de busca: {clean_html(erro.group(1))!r}. "
            "O portal pode falhar assim sem filtro de data e em algumas faixas longas; "
            "informe um filtro de data com uma faixa menor."
        )
    if _CATEGORIZADA_RE.search(html):
        categorias = "; ".join(
            f"{clean_html(nome)}: {n}" for nome, _, n in _CATEGORIA_RE.findall(html)
        )
        return (
            f"TJMG devolveu a busca categorizada ({categorias}), que separa os "
            "acórdãos de repetitivos e não lista resultados. O formato dos links "
            "das categorias não foi reconhecido, ou a página foi baixada antes de "
            "o cjsg_download passar a seguir essas listas."
        )
    return None


def total_de_muitos_resultados(html: str) -> int | None:
    """O total da busca comum que o portal recusa por ter resultados demais ("muitos resultados (N)").

    ``None`` quando ``html`` não traz esse aviso (``p.aviso``) no lugar da lista. O ``N`` é o total real:
    medido em 30/11/2026, os 11.170 de "dano moral" de 01/01 a 31/03/2025 são a
    soma das buscas de cada mês (1.905, 5.124 e 4.141).
    """
    m = MUITOS_RESULTADOS_RE.search(html)
    return int(m.group(1).replace(".", "").replace(",", "")) if m else None


def total_da_busca_categorizada(html: str) -> int | None:
    """A soma das contagens das categorias da busca categorizada; ``None`` quando ``html`` não é ela."""
    if not _CATEGORIZADA_RE.search(html):
        return None
    return sum(int(n) for _, _, n in _CATEGORIA_RE.findall(html))


def levantar_se_muitos_resultados(html: str) -> None:
    """Levanta ``ValueError`` se a busca comum teve resultados demais para o portal listar.

    É um limite do portal à consulta, e não um erro disfarçado como os de
    :func:`levantar_se_sem_lista`: o download e o parse o checam à parte. O
    ``cjsg`` com ``paginas=None`` e ``auto_chunk=True`` não chega aqui: divide a
    busca por data de julgamento.
    """
    total = total_de_muitos_resultados(html)
    if total is None:
        return
    raise ValueError(
        f"TJMG: a busca tem {total} resultados, mais do que o portal lista (\"muitos resultados\"). Com paginas=None e "
        "auto_chunk=True (o padrão), o cjsg divide a busca por data de julgamento e a baixa inteira; ou "
        "restrinja a busca por data_julgamento_inicio/data_julgamento_fim ou pelos termos."
    )


# Validação do formulário (Struts): sem nenhum campo do grupo obrigatório, a
# busca volta ao formulário com "Informe o(a) Critério de pesquisa "palavras".
# Informe o(a) Órgão Julgador. ..." em ``p.erro`` e a nota "* pelo menos um dos
# campos é obrigatório." (30/11/2026).
_RECUSA_DO_FORMULARIO_RE = re.compile(r'<p class="erro">(.*?)</p>', re.DOTALL | re.IGNORECASE)
_NOTA_DO_FORMULARIO_RE = re.compile(r'class="comentario"[^>]*>\s*(\*[^<]*)', re.IGNORECASE)


def recusa_do_formulario(html: str) -> str | None:
    """A mensagem com que o formulário recusa a busca, numa linha; ``None`` sem ela."""
    erro = _RECUSA_DO_FORMULARIO_RE.search(html)
    texto = clean_html(erro.group(1)) if erro else None
    if not texto:
        return None
    nota = _NOTA_DO_FORMULARIO_RE.search(html)
    return f"{texto} {clean_html(nota.group(1))}" if nota else texto


def levantar_se_sem_lista(html: str) -> None:
    """Levanta se ``html`` não traz a lista de resultados.

    Raises:
        BuscaRecusadaError: O formulário de volta, com a recusa do portal
            (:func:`recusa_do_formulario`).
        TJMGBuscaSemListaError: O erro do banco ou a busca categorizada.
    """
    if mensagem := recusa_do_formulario(html):
        raise BuscaRecusadaError(mensagem, tribunal="TJMG", etapa="cjsg")
    motivo = _busca_sem_lista(html)
    if motivo:
        raise TJMGBuscaSemListaError(motivo)


#: Abertura de cada acórdão da lista; o download conta os acórdãos por ela.
INICIO_DO_ACORDAO = '<div class="caixa_processo"'


def id_do_acordao(bloco: str) -> str | None:
    """O identificador interno de um acórdão da lista (``procAno=...&procSeqAcordao=...``), estável entre buscas.

    ``bloco`` é o trecho de um acórdão, depois de :data:`INICIO_DO_ACORDAO`.
    Diferente do ``numeroRegistro``, que é a posição na busca.
    """
    m = _PROC_ID_RE.search(bloco)
    return m.group(0) if m else None


def data_de_julgamento(bloco: str) -> date | None:
    """A data de julgamento de um acórdão da lista; ``None`` quando o trecho não a traz."""
    m = _DJULG_RE.search(bloco)
    return ler_data_br(m.group(1)) if m else None


def _split_blocks(html: str) -> list:
    parts = html.split(INICIO_DO_ACORDAO)
    if len(parts) <= 1:
        return []
    # Each caixa_processo marks the start of a result. End at next caixa_processo.
    return list(parts[1:])


def _parse_block(block: str) -> dict:
    tipo_match = _TIPO_RE.search(block)
    relator_match = _RELATOR_RE.search(block)
    djulg_match = _DJULG_RE.search(block)
    dpubl_match = _DPUBL_RE.search(block)
    ementa_match = _EMENTA_RE.search(block)
    return _linha(
        block,
        tipo_ato=clean_html(tipo_match.group(1)) if tipo_match else None,
        relator=clean_html(relator_match.group(1)) if relator_match else None,
        data_julgamento=djulg_match.group(1) if djulg_match else None,
        data_publicacao=dpubl_match.group(1) if dpubl_match else None,
        ementa=ementa_match.group(1) if ementa_match else None,
        chave=_PROC_ID_RE.search(block),
    )


def _linha(numeros: str, *, ementa: str | None, chave: re.Match[str] | None, **campos: str | None) -> dict:
    """A linha de um acórdão: os números de processo saem do trecho ``numeros``.

    ``chave`` traz os seis números de ``id_acordao``, na ordem (``24-1-0-506095-1-0``). :func:`id_do_acordao` tem os
    mesmos na forma do portal, que as pastas de ``retomada`` já guardam e por isso não muda.
    """
    cnj_match = CNJ_FORMATADO_RE.search(numeros)
    internal_match = _INTERNAL_RE.search(numeros)
    ementa = html_para_texto(ementa) if ementa else None
    if ementa:
        # Strip leading "EMENTA:" label that appears in the body text.
        ementa = re.sub(r"^EMENTA:\s*", "", ementa, flags=re.IGNORECASE)

    return {
        "processo": cnj_match.group(0) if cnj_match else None,
        "processo_interno": internal_match.group(1) if internal_match else None,
        **campos,
        "ementa": ementa,
        "proc_ano": chave.group(1) if chave else None,
        "proc_numero": chave.group(4) if chave else None,
        "id_acordao": "-".join(chave.groups()) if chave else None,
        "instancia": "segundo_grau",  # o formulário de acórdãos não tem as turmas recursais
        "tipo_decisao": "acordao",
    }


# A página de um acórdão só, com que a pesquisa por número responde no lugar da lista: cada campo é um ``div`` depois
# do ``div`` com o nome dele, e a chave do acórdão está só no botão do PDF.
_ESPELHO_RE = re.compile(r'<span id="tabelaEspelho">')
_CAMPO_DO_ESPELHO_RE = re.compile(
    r'<div class="cabecalho">\s*([^<]*?)\s*</div>\s*<div[^>]*>(.*?)</div>', re.DOTALL | re.IGNORECASE
)
_CHAVE_DO_ESPELHO_RE = re.compile(
    r"inteiroTeor=true&ano=(\d+)&ttriCodigo=(\d+)&codigoOrigem=(\d+)&numero=(\d+)&sequencial=(\d+)&sequencialAcordao=(\d+)"
)


def e_espelho(html: str) -> bool:
    """Se ``html`` é a página de um acórdão (o "Espelho do Acórdão"), e não a lista."""
    return bool(_ESPELHO_RE.search(html))


def _parse_espelho(html: str) -> dict:
    """A linha de um acórdão pela página dele, com as mesmas colunas da lista."""
    campos = {unescape(nome): valor for nome, valor in _CAMPO_DO_ESPELHO_RE.findall(html)}
    processo = campos.get("Processo", "")
    chave = _CHAVE_DO_ESPELHO_RE.search(html)
    if not processo or chave is None:
        raise PaginaInesperadaError(
            "TJMG: a página do acórdão veio sem o processo ou sem a chave do acórdão; o portal pode ter mudado.",
            tribunal="TJMG",
            etapa="espelho do acórdão",
        )
    return _linha(
        processo,
        tipo_ato=clean_html(processo.split("<a ", 1)[0]),
        relator=clean_html(campos.get("Relator(a)", "")),
        data_julgamento=clean_html(campos.get("Data de Julgamento", "")),
        data_publicacao=clean_html(campos.get("Data da publicação da súmula", "")),
        ementa=campos.get("Ementa"),
        chave=chave,
    )


# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "processo_interno", "tipo_ato", "relator", "data_julgamento",
    "data_publicacao", "ementa", "proc_ano", "proc_numero", "id_acordao", "instancia",
    "tipo_decisao",
]


def cjsg_parse(raw_pages: list) -> pd.DataFrame:
    """Transform raw TJMG HTML pages into a tidy DataFrame."""
    rows: list = []
    for html in raw_pages:
        if not html:
            continue
        levantar_se_muitos_resultados(html)
        levantar_se_sem_lista(html)
        if e_espelho(html):
            rows.append(_parse_espelho(html))
        else:
            rows.extend(_parse_block(block) for block in _split_blocks(html))
    df = pd.DataFrame(rows, columns=_COLUNAS)
    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])
    return df
