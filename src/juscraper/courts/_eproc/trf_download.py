"""A busca de jurisprudência do eproc do TRF2 e do TRF4: o formulário, as listas dele e a coleta.

As medições são de 26/12/2026, sem captcha nem bloqueio, com pausa entre os pedidos:

- a página 1 é ``listar_resultados`` e as seguintes, ``ajax_paginar_resultado``, com o mesmo corpo. O portal não
  corta a busca: a última página de "dano moral" veio nos dois (a 2.001ª de 100 no TRF4);
- ``classe``, ``relator`` e ``orgao_julgador`` comparam o valor exato, também na caixa ("apelação criminal" dá zero), e
  somam os vários valores de um campo. A lista de cada um vem de ``ajax_carregar_listas_pesquisa``, num pedido só, e
  bate com as contagens ao lado dos resultados;
- ``selOrigem[]`` diz de quem é o documento (:data:`~.trf_schemas.ORIGENS_DA_INSTANCIA`); 4 são as varas federais, que
  só o TRF4 tem, com sentenças;
- ``chkCaput`` vale sozinho: com ``rdoCampo`` em "E" ou em "I", o total é o mesmo.
"""
from __future__ import annotations

import functools
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date

from juscraper.common.datas import to_br_date
from juscraper.common.opcoes import CatalogosLidos, Opcoes
from juscraper.common.sob_demanda import pd
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.catalogo import conferir_nomes, ler_lista, opcoes_do_portal
from juscraper.utils.pagination import Retomada

from .busca import PERFIL_BUSCA, PortalDoEproc, endereco
from .trf_schemas import InputEprocTRFBase

# O formulário oferece até 100 por página, e o servidor aceita mais. Medido em 26/12/2026: 500 documentos do inteiro
# teor vieram em 2,6 a 6,7 s, com 6,7 a 10,6 MB, e 1.000, em 6,3 s, com 16,3 MB. Com 500, a janela de até 500 vem num
# pedido só, em que a ordem instável dos empates de data não perde nem repete documento.
RESULTS_PER_PAGE = 500
LIMITE_DA_JANELA = 500
# Os documentos do mesmo dia trocam de lugar entre um pedido e outro. "direito" julgado em 06/03/2024, no TRF4 (1.566
# documentos): a primeira passada, de quatro páginas de 500, trouxe 1.553, e a segunda completou os 1.566.
REPASSADAS = 4

#: O filtro, a chave da lista dele no JSON e o campo do formulário.
_LISTAS = {
    "classe": ("arrClasse", "selClasse[]"),
    "relator": ("arrRelator", "selRelator[]"),
    "orgao_julgador": ("arrOrgao", "selOrgao[]"),
}


def _ler_listas(request_fn: RequestFn, tribunal: str, controlador: str) -> dict[str, Opcoes[str]]:
    """As opções de classe, relator e órgão julgador do formulário, num pedido."""
    resposta = request_fn("POST", endereco(controlador, "ajax_carregar_listas_pesquisa"), perfil=PERFIL_BUSCA)
    dados = exigir_json(resposta, dict)
    listas = {filtro: lista for filtro, (chave, _) in _LISTAS.items() if isinstance(lista := dados.get(chave), dict)}
    if fora := sorted(_LISTAS.keys() - listas):
        raise PaginaInesperadaError(
            f"{tribunal}: a resposta das listas do formulário não traz as opções de {', '.join(fora)}.",
            tribunal=tribunal, etapa="listas do formulário", url=resposta.url,
        )
    return {
        filtro: opcoes_do_portal(lista, rotulo=tribunal, filtro=filtro, onde="na lista do formulário")
        for filtro, lista in listas.items()
    }


def montar_corpo(inp: InputEprocTRFBase, nomes: Mapping[str, list[str]], pagina: int) -> dict[str, str | list[str]]:
    """O corpo do formulário da busca; o filtro ausente vai vazio, e a lista sem valor não vai.

    Args:
        inp: Entrada validada, com as datas em ``DD/MM/AAAA``.
        nomes: Os nomes de ``classe``, ``relator`` e ``orgao_julgador``, como a lista do formulário os escreve.
        pagina: Página pedida, 1-based.
    """
    return {
        "txtPesquisa": inp.pesquisa,
        "txtProcesso": inp.processo or "",
        "dtDecisaoInicio": inp.data_julgamento_inicio or "",
        "dtDecisaoFim": inp.data_julgamento_fim or "",
        "dtPublicacaoInicio": inp.data_publicacao_inicio or "",
        "dtPublicacaoFim": inp.data_publicacao_fim or "",
        **{_LISTAS[filtro][1]: valores for filtro, valores in nomes.items()},
        **inp.filtros_da_busca,
        # Do mais recente ao mais antigo, a ordem que a divisão por data supõe.
        "selOrdenacao": "1",
        "hdnPaginaAtual": str(pagina),
        "selTamanhoPagina": str(RESULTS_PER_PAGE),
    }


@dataclass(frozen=True)
class PortalDoTRF:
    """A busca de um dos dois tribunais.

    Attributes:
        tribunal: Sigla.
        controlador: Endereço do ``externo_controlador.php``.
        piso: Início das janelas da divisão por data.
        parse: Lê as páginas numa tabela; a do ``cjsg`` ou a do ``cjpg``.
    """

    tribunal: str
    controlador: str
    piso: date
    parse: Callable[[list[str]], pd.DataFrame]

    def baixar(
        self,
        inp: InputEprocTRFBase,
        *,
        request_fn: RequestFn,
        sleep_time: float,
        catalogos: CatalogosLidos,
        retomada: Retomada | None = None,
    ) -> list[str]:
        """Baixa as páginas pedidas (:meth:`.PortalDoEproc.baixar`), com os nomes conferidos nas listas do formulário.

        Args:
            inp: Entrada validada.
            request_fn: Função HTTP com retentativa, já com a pausa entre os pedidos.
            sleep_time: Pausa, em segundos, entre páginas.
            catalogos: As listas do formulário já lidas pela instância do raspador.
            retomada: A pasta da coleta retomável.

        Raises:
            ValueError: Nome fora da lista do formulário, antes da busca.
        """
        # As listas são lidas no primeiro pedido da busca, e não antes: a retomada completa não pede nada.
        @functools.cache
        def _nomes() -> Mapping[str, list[str]]:
            def _ler(filtro: str) -> Opcoes[str]:
                return ler_lista(
                    catalogos, "formulario", filtro,
                    lambda: _ler_listas(request_fn, self.tribunal, self.controlador),
                )

            return conferir_nomes({filtro: getattr(inp, filtro) for filtro in _LISTAS}, _ler, varios=True).nomes

        def _corpo(inicio: str | None, fim: str | None, pagina: int) -> dict[str, str | list[str]]:
            janela = {"data_julgamento_inicio": to_br_date(inicio), "data_julgamento_fim": to_br_date(fim)}
            return montar_corpo(inp.model_copy(update=janela), _nomes(), pagina)

        portal = PortalDoEproc(
            tribunal=self.tribunal,
            controlador=self.controlador,
            por_pagina=RESULTS_PER_PAGE,
            limite_da_janela=LIMITE_DA_JANELA,
            piso=self.piso,
            repassadas=REPASSADAS,
            parse=self.parse,
        )
        return portal.baixar(inp, _corpo, request_fn=request_fn, sleep_time=sleep_time, retomada=retomada)
