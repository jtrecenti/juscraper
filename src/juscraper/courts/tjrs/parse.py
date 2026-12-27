"""Lê as respostas da pesquisa de jurisprudência do TJRS."""

from __future__ import annotations

import binascii
import json
import re

from juscraper.common.cnj import CNJ_FORMATADO, format_cnj
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import html_para_texto, texto_em_linhas
from juscraper.core.exceptions import HTTPSemanticError, _RecriaSemInit
from juscraper.core.html import decodificar_html
from juscraper.core.tabelas import coerce_iso_date_and_datetime_columns, coerce_iso_date_columns
from juscraper.schemas.cjsg import Instancia, TipoDaDecisao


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


#: ``<fieldSet`` em Base64: o começo de ``documento_text`` em todas as 158 decisões do eproc vistas em 24/12/2026.
FIELDSET_EM_BASE64 = "PGZpZWxkU2V0"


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
    compacto = "".join(documento.split())
    if compacto.startswith(FIELDSET_EM_BASE64):
        try:
            html = decodificar_html(binascii.a2b_base64(compacto, strict_mode=True))
        except binascii.Error:
            return None
        return html_para_texto(html) or None
    return texto_em_linhas(documento) or None


#: O número do Themis, o sistema anterior ao eproc: 11 dígitos (``70068814219``).
_NUMERO_DO_THEMIS_RE = re.compile(r"\d{11}")
#: O cabeçalho do texto que liga o número do Themis ao CNJ, ``Nº 70068814219 (Nº CNJ:
#: 0091615-08.2016.8.21.7000)``, com as grafias ``Nº``, ``N°``, ``nº.`` e ``No``.
_CABECALHO_DO_THEMIS_RE = re.compile(
    rf"N[º°o]\.?\s*(\d{{11}})\W{{0,5}}N[º°o]\.?\s*CNJ\s*:?\s*({CNJ_FORMATADO})", re.IGNORECASE
)


def _processo_e_numero_do_themis(numero: object, documento: object) -> tuple[object, str | None]:
    """``processo`` e ``numero_themis`` da decisão: o CNJ do cabeçalho do texto e o número antigo.

    O registro do Solr não traz o CNJ da decisão do Themis em campo nenhum (#12); o
    CNJ citado para outro número não conta. Sem o cabeçalho (as decisões de 2010 e
    antes, em 24/12/2026), ``processo`` fica com o número do Themis. Fora do Themis,
    ``numero_themis`` é ``None``.
    """
    if not isinstance(numero, str) or not _NUMERO_DO_THEMIS_RE.fullmatch(numero):
        return numero, None
    cnj = None
    if isinstance(documento, str) and numero in documento:
        cnj = next((m[2] for m in _CABECALHO_DO_THEMIS_RE.finditer(documento) if m[1] == numero), None)
    return cnj or numero, numero


# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    'processo', 'numero_themis', 'relator', 'orgao_julgador', 'data_julgamento', 'data_hora_julgamento',
    'data_publicacao',
    'classe', 'assunto', 'nome_tribunal', 'instancia', 'tipo_decisao', 'tipo_processo', 'url', 'ementa', 'inteiro_teor',
    'documento_text', 'documento_tiff', 'ementa_text', 'mes_ano_publicacao', 'origem',
    'secao', 'ano_julgamento', 'nome_relator', 'nome_redator', 'ind_segredo_justica',
    'ementa_referencia', 'cod_ementa', 'cod_classe_cnj', 'cod_org_julg', 'cod_redator',
    'cod_tipo_documento', 'cod_tribunal', 'cod_assunto_cnj', 'cod_relator',
    'cod_recurso', 'tipo_documento', 'dthr_criacao', '_version_',
]

#: Coluna -> campo do Solr, nas que saem com outro nome. As demais têm o nome do campo, menos as que o parse monta.
_CAMPO_DO_SOLR = {
    'relator': 'nome_relator', 'classe': 'nome_classe_cnj', 'assunto': 'nome_assunto_cnj', 'ementa': 'ementa_completa',
}


#: ``nome_tribunal`` -> ``instancia``. O outro valor, "Tribunal de Alçada do RS", extinto em 1998, fica de fora.
_INSTANCIA_DO_TRIBUNAL: dict[object, Instancia] = {
    'Tribunal de Justiça do RS': 'segundo_grau', 'Turmas Recursais': 'turma_recursal',
}


#: ``tipo_documento`` -> ``tipo_decisao``. A "Admissibilidade" dos recursos aos tribunais superiores fica de fora.
_TIPO_DO_ROTULO: dict[object, TipoDaDecisao] = {'Acordao': 'acordao', 'Monocratica': 'monocratica'}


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
            numero = clean_value(doc.get('numero_processo'))
            documento = clean_value(doc.get('documento_text'))
            processo, numero_themis = _processo_e_numero_do_themis(numero, documento)
            # O Solr não traz o endereço da decisão: ``url`` é o da busca pelo número.
            url = (
                f"https://www.tjrs.jus.br/buscas/jurisprudencia/?numero_processo={numero}"
                if doc.get('numero_processo') else None
            )
            resultados.append({
                **{coluna: clean_value(doc.get(_CAMPO_DO_SOLR.get(coluna, coluna))) for coluna in _COLUNAS},
                'processo': processo,
                'numero_themis': numero_themis,
                'instancia': _INSTANCIA_DO_TRIBUNAL.get(clean_value(doc.get('nome_tribunal'))),
                'tipo_decisao': _TIPO_DO_ROTULO.get(clean_value(doc.get('tipo_documento'))),
                'url': url,
                'inteiro_teor': _inteiro_teor(documento),
            })
    df = pd.DataFrame(resultados, columns=_COLUNAS)
    # O portal manda só os 20 dígitos; ``processo`` sai no formato CNJ, como nos outros tribunais.
    df["processo"] = df["processo"].apply(lambda v: format_cnj(v, strict=False))
    # ``data_julgamento`` traz a hora em alguma decisão do Themis; nas demais, só o dia, como a meia-noite de Brasília
    # em UTC. O ``T03`` vem também no horário de verão (``2016-12-16T03:00:00Z``), em que o fuso daria 01:00.
    # Medido em 26/12/2026: 62 de 63 decisões dos samples trazem só o dia.
    so_o_dia = df["data_julgamento"].astype("string").str.endswith(("T03:00:00Z", "T02:00:00Z"), na=False)
    coerce_iso_date_and_datetime_columns(df, ["data_julgamento"])
    df["data_hora_julgamento"] = df["data_hora_julgamento"].mask(so_o_dia)
    coerce_iso_date_columns(df, ["data_publicacao"], com_hora=True)
    return df
