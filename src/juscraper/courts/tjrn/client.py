"""Raspador do Tribunal de Justiça do Rio Grande do Norte (TJRN)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComCatalogos, CjsgScraper, ConstrutorMixin, sem_cpopg, sem_cposg

if TYPE_CHECKING:
    from . import download as _download_mod
    from . import parse as _parse_mod
    from .schemas import InputCJSGTJRN

    _CatalogosTJRN = CjsgComCatalogos[InputCJSGTJRN]
    _BaseTJRN = CjsgScraper[InputCJSGTJRN]
else:
    _download_mod = modulo_sob_demanda("juscraper.courts.tjrn.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjrn.parse")
    _CatalogosTJRN = CjsgComCatalogos
    _BaseTJRN = CjsgScraper


def _cjsg_download_tjrn(*args: Any, **kwargs: Any) -> list:
    return _download_mod.cjsg_download_manager(*args, **kwargs)


def _cjsg_parse_tjrn(raw_pages: list) -> pd.DataFrame:
    return _parse_mod.cjsg_parse_manager(raw_pages)


class TJRNScraper(ConstrutorMixin, _CatalogosTJRN, _BaseTJRN):
    """Raspador do Tribunal de Justiça do Rio Grande do Norte (TJRN).

    Usa a API JSON do TJRN, sobre Elasticsearch, em ``jurisprudencia.tjrn.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJRN"
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJRN]
        _tipos_da_pasta_antiga: ClassVar[Mapping[str, str | None]]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjrn.schemas:InputCJSGTJRN")
        _tipos_da_pasta_antiga = atributo_sob_demanda("juscraper.courts.tjrn.parse:TIPOS_DA_PASTA_ANTIGA")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Tudo: acórdãos, monocráticas e sentenças, de 1º e 2º grau; na ementa, na prática, acórdãos "
        "(`buscar_em`)",
        por_pagina="10",
        le_o_termo='Na ementa; todas as palavras, menos "e" e "ou" minúsculos, que o portal ignora; aspas buscam a '
        "frase exata",
        monocraticas=False,
        monocraticas_sem_termo=True,
        procura="ementa",
        padrao={"buscar_em": "ementa"},
    )
    _cjsg_parse = staticmethod(_cjsg_parse_tjrn)

    BASE_URL = "https://jurisprudencia.tjrn.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
    }

    _cjsg_download = staticmethod(_cjsg_download_tjrn)

    @overload
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> TotalDeResultados: ...

    @overload
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @com_count_only
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca acórdãos no TJRN, pela ementa; as monocráticas e as sentenças com o termo, só com ``buscar_em``.

        Por padrão, o termo é procurado na ementa, e as monocráticas, as sentenças
        e os despachos quase nunca têm uma: a busca aceita todos os tipos, mas traz
        na prática só acórdãos, do tribunal e das turmas recursais. "dano moral",
        em março de 2025, achava 1.185 decisões na ementa e 6.222 no inteiro
        teor, com ``buscar_em="inteiro_teor"``. A busca com
        termo que os alcança avisa, com
        :class:`~juscraper.common.exceptions.TermoSoNaEmentaWarning`, salvo se a
        chamada escolhe ``buscar_em``.

        Args:
            pesquisa: Termo procurado no campo de ``buscar_em`` (por padrão, a
                ementa). Palavras soltas trazem as decisões com todas elas;
                aspas buscam a frase exata. O portal ignora as preposições e as
                conjunções ``e`` e ``ou`` em minúsculas: termo só com elas,
                como ``"de"``, conta como busca vazia.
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

        Avisos:
            ``TermoSoNaEmentaWarning``: Busca com termo na ementa que alcança
            tipos quase sempre sem ementa. Subclasse de ``UserWarning``, em
            ``juscraper.common.exceptions``.

        Returns:
            Uma linha por decisão. ``instancia`` diz de quem ela é
                (``"segundo_grau"``, ``"turma_recursal"`` ou, no 1º grau, vazia).
                ``relator`` é o ``magistrado`` do portal (o juiz,
                na sentença); no 2º grau do SAJ, em que esse campo quase nunca é o
                relator, é o nome escrito no cabeçalho ou na assinatura da decisão,
                como o texto o traz (``Des. Joao Reboucas``,
                ``Desembargador João Rebouças``), ou ``None`` sem ele. ``tipo_decisao``
                é ``"acordao"``, ``"monocratica"``, ``"sentenca"`` ou, na
                decisão do 1º grau que não é sentença, ``"decisao_primeiro_grau"``, e ``tipo_decisao_portal``
                traz o rótulo do portal (``"Acórdão"``, ``"Decisão"`` ou
                ``"Sentença"``). O texto completo sai em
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
