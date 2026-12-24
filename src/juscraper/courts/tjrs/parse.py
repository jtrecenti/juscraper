"""Lê as respostas da pesquisa de jurisprudência do TJRS."""
import base64
import json
import re

import pandas as pd

from juscraper.common.cnj import format_cnj
from juscraper.common.texto import html_para_texto, normalizar_texto
from juscraper.core.exceptions import HTTPSemanticError, _RecriaSemInit
from juscraper.core.tabelas import coerce_iso_date_columns, normalizar_colunas_texto


class TJRSBuscaError(_RecriaSemInit, HTTPSemanticError):
    """O portal respondeu HTTP 200 sem ``response``: o Solr recusou a consulta.

    Acontece com aspas sem fechar e operador solto em ``pesquisa`` (código 400
    do Solr) e com página absurda (código 500): o corpo vem como
    ``{"error": "<JSON do Solr em texto>", ...}``, e a busca pareceria vazia.

    ``codigo`` é o código do Solr (``None`` se o envelope não o trouxer) e
    ``mensagem``, o texto do erro.
    """

    def __init__(self, mensagem: str, codigo: int | None = None) -> None:
        """Guarda ``mensagem`` e ``codigo`` e monta o texto do erro."""
        self.mensagem = mensagem
        self.codigo = codigo
        super().__init__(
            f"TJRS: a busca de jurisprudência devolveu erro em vez de resultados (código {codigo}): {mensagem}"
        )


def exigir_resultados(dados: object) -> dict:
    """Devolve ``dados`` se trouxer ``response``; senão, levanta :class:`TJRSBuscaError`."""
    if isinstance(dados, dict) and isinstance(dados.get("response"), dict):
        return dados
    raise _erro_da_busca(dados)


def _erro_da_busca(dados: object) -> TJRSBuscaError:
    """Monta o erro a partir do envelope sem ``response``."""
    erro = dados.get("error") if isinstance(dados, dict) else None
    if isinstance(erro, str):
        try:
            erro = json.loads(erro)
        except ValueError:
            return TJRSBuscaError(erro[:500])
    detalhe = erro.get("error") if isinstance(erro, dict) else None
    if isinstance(detalhe, dict) and detalhe.get("msg"):
        return TJRSBuscaError(str(detalhe["msg"]), detalhe.get("code"))
    return TJRSBuscaError("resposta sem a chave 'response'")


def clean_value(val: object) -> object:
    """Primeiro item de um campo multivalorado do Solr; o próprio valor nos demais."""
    if isinstance(val, list):
        return val[0] if val else None
    return val


# ``documento_text`` do eproc: Base64 de um ``<fieldSet>`` HTML por peça, com quebra de linha no fim.
_BASE64_RE = re.compile(r"[A-Za-z0-9+/]+={0,2}")
# ``<fieldSet`` em Base64: o começo do campo em todas as 158 decisões do eproc vistas em 24/12/2026.
_FIELDSET_EM_BASE64 = "PGZpZWxkU2V0"
_ESPACOS_RE = re.compile(r"\s+")
# ``<?xml ...?>`` abre o HTML de cada peça; ``html_para_texto`` só tira tag que começa por letra, ``/`` ou ``!``.
_DECLARACAO_XML_RE = re.compile(r"<\?xml[^>]*\?>")


def _inteiro_teor(documento: object) -> str | None:
    """O texto de ``documento_text``, com um parágrafo por linha; ``None`` sem ele.

    No eproc, o campo é o HTML das peças em Base64: o acórdão traz o voto, a
    ementa com o acórdão e o extrato da ata. Os bytes vêm em ISO-8859-1, ainda
    que o HTML declare UTF-8. O Base64 do eproc cortado não se lê e sai ``None``.
    No Themis, o campo é o texto puro, com as quebras de linha, que só se
    normaliza: o leitor de HTML tiraria um ``<...>`` do texto e leria ``&sect``.
    """
    if not isinstance(documento, str) or not documento.strip():
        return None
    compacto = _ESPACOS_RE.sub("", documento)
    html = _html_do_base64(compacto)
    if html is not None:
        return html_para_texto(_DECLARACAO_XML_RE.sub("", html)) or None
    if compacto.startswith(_FIELDSET_EM_BASE64):
        return None
    linhas = (" ".join(linha.split()) for linha in normalizar_texto(documento).split("\n"))
    return "\n".join(linha for linha in linhas if linha) or None


def _html_do_base64(compacto: str) -> str | None:
    """O HTML que ``compacto`` (sem espaços) traz em Base64; ``None`` se não for Base64 de HTML."""
    if len(compacto) % 4 or not _BASE64_RE.fullmatch(compacto):
        return None
    bruto = base64.b64decode(compacto)
    if not bruto.lstrip().startswith(b"<"):
        return None
    try:
        return bruto.decode("utf-8")
    except UnicodeDecodeError:
        return bruto.decode("latin-1")


# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    'processo', 'relator', 'orgao_julgador', 'data_julgamento', 'data_publicacao',
    'classe', 'assunto', 'tribunal', 'tipo_processo', 'url', 'ementa', 'inteiro_teor',
    'documento_text', 'documento_tiff', 'ementa_text', 'mes_ano_publicacao', 'origem',
    'secao', 'ano_julgamento', 'nome_relator', 'nome_redator', 'ind_segredo_justica',
    'ementa_referencia', 'cod_ementa', 'cod_classe_cnj', 'cod_org_julg', 'cod_redator',
    'cod_tipo_documento', 'cod_tribunal', 'cod_assunto_cnj', 'cod_relator',
    'cod_recurso', 'tipo_documento', 'dthr_criacao', '_version_',
]


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por decisão das respostas JSON da busca.

    Raises:
        TJRSBuscaError: Um item é o envelope de erro do Solr, e não uma página
            de resultados; uma nota do erro diz a posição dele na lista.
    """
    resultados = []
    for posicao, bruto in enumerate(resultados_brutos):
        try:
            data = exigir_resultados(bruto)
        except TJRSBuscaError as exc:
            exc.add_note(f"cjsg_parse: é o item {posicao} da lista de páginas brutas.")
            raise
        docs = data['response'].get('docs', [])
        for doc in docs:
            processo = clean_value(doc.get('numero_processo'))
            documento = clean_value(doc.get('documento_text'))
            # O Solr não traz o endereço da decisão: ``url`` é o da busca pelo número.
            url = (
                f"https://www.tjrs.jus.br/buscas/jurisprudencia/?numero_processo={processo}"
                if doc.get('numero_processo') else None
            )
            resultado = {
                'processo': processo,
                'relator': clean_value(doc.get('nome_relator')),
                'orgao_julgador': clean_value(doc.get('orgao_julgador')),
                'data_julgamento': clean_value(doc.get('data_julgamento')),
                'data_publicacao': clean_value(doc.get('data_publicacao')),
                'classe': clean_value(doc.get('nome_classe_cnj')),
                'assunto': clean_value(doc.get('nome_assunto_cnj')),
                'tribunal': clean_value(doc.get('nome_tribunal')),
                'tipo_processo': clean_value(doc.get('tipo_processo')),
                'url': url,
                'ementa': clean_value(doc.get('ementa_completa')),
                'inteiro_teor': _inteiro_teor(documento),
                'documento_text': documento,
                'documento_tiff': clean_value(doc.get('documento_tiff')),
                'ementa_text': clean_value(doc.get('ementa_text')),
                'mes_ano_publicacao': clean_value(doc.get('mes_ano_publicacao')),
                'origem': clean_value(doc.get('origem')),
                'secao': clean_value(doc.get('secao')),
                'ano_julgamento': clean_value(doc.get('ano_julgamento')),
                'nome_relator': clean_value(doc.get('nome_relator')),
                'nome_redator': clean_value(doc.get('nome_redator')),
                'ind_segredo_justica': clean_value(doc.get('ind_segredo_justica')),
                'ementa_referencia': clean_value(doc.get('ementa_referencia')),
                'cod_ementa': clean_value(doc.get('cod_ementa')),
                'cod_classe_cnj': clean_value(doc.get('cod_classe_cnj')),
                'cod_org_julg': clean_value(doc.get('cod_org_julg')),
                'cod_redator': clean_value(doc.get('cod_redator')),
                'cod_tipo_documento': clean_value(doc.get('cod_tipo_documento')),
                'cod_tribunal': clean_value(doc.get('cod_tribunal')),
                'cod_assunto_cnj': clean_value(doc.get('cod_assunto_cnj')),
                'cod_relator': clean_value(doc.get('cod_relator')),
                'cod_recurso': clean_value(doc.get('cod_recurso')),
                'tipo_documento': clean_value(doc.get('tipo_documento')),
                'dthr_criacao': clean_value(doc.get('dthr_criacao')),
                '_version_': clean_value(doc.get('_version_')),
            }
            resultados.append(resultado)
    df = pd.DataFrame(resultados, columns=_COLUNAS)
    # O portal manda só os 20 dígitos; ``processo`` sai no formato CNJ, como nos outros tribunais.
    df["processo"] = df["processo"].apply(lambda v: format_cnj(v, strict=False))
    coerce_iso_date_columns(df, ["data_julgamento", "data_publicacao"], com_hora=True)
    normalizar_colunas_texto(df, ["ementa", "ementa_text", "ementa_referencia"])
    return df
