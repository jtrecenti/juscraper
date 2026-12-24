"""O portal do inteiro teor do TJPR nos contratos offline: o texto de várias decisões e o arquivo de uma."""
from __future__ import annotations

from urllib.parse import parse_qsl

import pandas as pd
import responses

from juscraper.courts.tjpr.inteiro_teor import SELECIONADAS_URL, url_da_decisao
from tests._helpers import PDF_FALSO, load_sample
from tests.fixtures.capture.tjpr import DECISOES_DO_INTEIRO_TEOR

ACORDAO, MONOCRATICA, EM_SEGREDO, TEXTO_VAZIO = DECISOES_DO_INTEIRO_TEOR.values()
ARQUIVO_URL = "https://portal.tjpr.jus.br/jurisprudencia/publico/visualizacao.do"


def ids_pedidos(request) -> list[str]:
    """Os ``idsSelecionados`` do POST das selecionadas."""
    return [valor for nome, valor in parse_qsl(str(request.body)) if nome == "idsSelecionados"]


def pagina_das_selecionadas(ids: list[str], *, texto: str = '<div id="texto{id}">Voto de {id}.<br/>É como voto.</div>'):
    """Uma página das selecionadas no formato do sample, com um ``texto`` por decisão."""
    trechos = (
        f'<input type="checkbox" name="idsSelecionadosImp" value="{i}">'
        f"<b>Segredo de Justiça:</b>\n Não</td><td>{texto.replace('{id}', i)}\n</td>"
        for i in ids
    )
    return f"<html><body>{''.join(trechos)}</body></html>"


def add_selecionadas(resposta=None) -> None:
    """O POST das selecionadas; ``resposta`` recebe os ids pedidos e devolve o HTML (por padrão, todos com texto)."""

    def responder(request):
        return 200, {}, (resposta or pagina_das_selecionadas)(ids_pedidos(request))

    responses.add_callback(responses.POST, SELECIONADAS_URL, responder, content_type="text/html; charset=UTF-8")


def add_decisao(id_documento: str = MONOCRATICA, sample: str = "cjsg/decisao_com_arquivo.html", **kwargs) -> None:
    """A página da decisão, com o sample, posto no nome dela, ou com o ``body`` de ``kwargs``."""
    kwargs.setdefault("body", load_sample("tjpr", sample).replace(MONOCRATICA, id_documento))
    responses.add(responses.GET, url_da_decisao(id_documento), content_type="text/html; charset=UTF-8", **kwargs)


def add_arquivo(conteudo: bytes = PDF_FALSO) -> None:
    """O arquivo atrás do link da página da decisão."""
    responses.add(responses.GET, ARQUIVO_URL, body=conteudo, content_type="application/octet")


def tabela(*ids: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(ids))], "id_documento": list(ids)})
