"""Raspador do Tribunal de Justiça do Rio Grande do Norte (TJRN)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from juscraper.common.sob_demanda import np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, ConstrutorMixin, sem_cpopg, sem_cposg
from juscraper.utils.pagination.retomada import Retomada

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRN


class TJRNScraper(ConstrutorMixin, CjsgScraper[InputCJSGTJRN]):
    """Raspador do Tribunal de Justiça do Rio Grande do Norte (TJRN).

    Usa a API JSON do TJRN, sobre Elasticsearch, em ``jurisprudencia.tjrn.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJRN"
    INPUT_CJSG = InputCJSGTJRN
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://jurisprudencia.tjrn.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
    }

    def _baixar_cjsg(self, inp: InputCJSGTJRN, retomada: Retomada | None) -> list:
        return self._com_pedidos(cjsg_download_manager, inp, catalogos=self._catalogos)(retomada)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJRN.

        Args:
            pesquisa: Termo procurado no campo de ``buscar_em`` (por padrão, a
                ementa). O portal ignora as preposições e as conjunções ``e`` e
                ``ou`` em minúsculas: termo só com elas, como ``"de"``, conta
                como busca vazia.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJRN) de :class:`InputCJSGTJRN`.

        As combinações a que o portal responderia zero resultados sem erro
        levantam ``ValidationError``: graus diferentes entre ``decisoes``,
        ``jurisdicoes`` e ``grau`` e, com termo na ementa,
        ``decisoes="Sentença"``, ``grau="1"`` ou ``decisoes="Decisão"`` com
        ``jurisdicoes`` ou ``sistema="PJE"``; nesses casos, busque o termo com
        ``buscar_em="inteiro_teor"``. ``decisoes="Decisão"`` sem esses filtros
        passa, mas só algumas monocráticas do SAJ, de 2008, têm ementa.

        ``classe``, ``orgao_julgador``, ``relator`` e ``colegiado`` são conferidos
        nas listas do formulário, um pedido por filtro na primeira busca que o
        usa. Elas não têm todos os nomes do SAJ: o nome fora delas vai como foi
        escrito, e um ``UserWarning`` traz os mais parecidos se a busca não
        trouxer nada.

        Raises:
            InvalidJSONResponseError: Resposta sem JSON (corpo vazio ou HTML)
                depois das tentativas do perfil ``"cjsg"``, ou JSON que não é objeto.
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, combinação que o portal não
                atende, ou id no lugar do nome em ``classe``,
                ``orgao_julgador``, ``relator`` ou ``colegiado``.

        Returns:
            Uma linha por decisão. ``instancia`` diz de quem ela é
                (``"segundo_grau"``, ``"turma_recursal"`` ou, no 1º grau, vazia).
                ``relator`` é o ``magistrado`` do portal (o juiz,
                na sentença); no 2º grau do SAJ, em que esse campo quase nunca é o
                relator, é o nome escrito no cabeçalho ou na assinatura da decisão,
                como o texto o traz (``Des. Joao Reboucas``,
                ``Desembargador João Rebouças``), ou ``None`` sem ele. ``tipo_decisao``
                é ``"Acórdão"``, ``"Decisão"``
                (monocrática) ou ``"Sentença"``. O texto completo sai em
                ``inteiro_teor``, com um parágrafo por linha: nas monocráticas e
                nas sentenças, que em geral não têm ``ementa``, é o único texto, e
                nos acórdãos do SAJ, cuja ``ementa`` o portal corta em 2.000
                caracteres, traz a ementa inteira, às vezes sem acentos.
                As datas saem vazias quando o índice grava 30/12/1899 no lugar da
                que falta, nas decisões do SAJ. O índice grava a hora em UTC, e
                ``data_publicacao`` e, no 2º grau, ``data_julgamento`` saem no dia
                de Brasília, com a hora em ``data_hora_publicacao`` e
                ``data_hora_julgamento``; a assinatura sem hora (1º grau) é o dia
                em UTC, como o portal a mostra. O filtro de ``data_julgamento_*``
                compara o dia em UTC: a decisão assinada das 21:00 às 23:59 de
                Brasília entra na janela do dia seguinte.
                ``id_documento`` é o número do documento do texto no sistema de
                origem (o ``id_documento_teor`` do portal); o PJe e o SAJ numeram
                cada um os seus, então ele só identifica a decisão junto de
                ``sistema``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrn = jus.scraper("tjrn")
            >>> df = tjrn.cjsg("dano moral", paginas=1, buscar_em="inteiro_teor")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
