"""Raspador do Tribunal de Justiça do Espírito Santo (TJES)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only, ressalvar
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComCatalogos, CjsgScraper, ConstrutorMixin, sem_cpopg, sem_cposg
from juscraper.utils.pagination._chamada import PastaDeRetomada

if TYPE_CHECKING:
    from juscraper.utils import pagination as _pagination
    from juscraper.utils import params as _params
    from juscraper.utils.pagination import Retomada

    from . import download as _download_mod
    from . import parse
    from .schemas import InputCJPGTJES, InputCJSGTJES

    _CatalogosTJES = CjsgComCatalogos[InputCJSGTJES]
    _BaseTJES = CjsgScraper[InputCJSGTJES]
else:
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _download_mod = modulo_sob_demanda("juscraper.courts.tjes.download")
    parse = modulo_sob_demanda("juscraper.courts.tjes.parse")
    _CatalogosTJES = CjsgComCatalogos
    _BaseTJES = CjsgScraper

_TAMANHO_PAGINA_PADRAO = 250


def _ressalvar_copias() -> None:
    """O ``count_only`` dos cores em que o portal guarda decisões em dobro (:func:`~.parse.conferir_copias`)."""
    ressalvar("maximo", "O TJES guarda em dobro parte destas decisões e conta as duas; a coleta completa tira a cópia.")


def _cjsg_download_tjes(*args: Any, **kwargs: Any) -> list:
    return _download_mod.cjsg_download_manager(*args, **kwargs)


def _cjsg_parse_tjes(raw_pages: list) -> pd.DataFrame:
    return parse.cjsg_parse(raw_pages)


class TJESScraper(ConstrutorMixin, _CatalogosTJES, _BaseTJES):
    """Raspador do Tribunal de Justiça do Espírito Santo."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJES"
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJES]
        INPUT_CJPG: type[InputCJPGTJES]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjes.schemas:InputCJSGTJES")
        INPUT_CJPG = atributo_sob_demanda("juscraper.courts.tjes.schemas:InputCJPGTJES")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos do PJe, do 2º grau e das turmas recursais (`core`, `segundo_grau`, `turmas_recursais`)",
        por_pagina="250",
        le_o_termo="Qualquer uma das palavras; `AND` exige todas, e aspas (ou `busca_exata`) buscam a frase exata. `E` "
        "não liga as palavras",
        monocraticas=False,
        palavras="qualquer",
        padrao={"core": "pje2g"},
    )
    _cjsg_parse = staticmethod(_cjsg_parse_tjes)

    BASE_URL = "https://sistemas.tjes.jus.br/consulta-jurisprudencia/api"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60, expect_json=True),
    }

    _cjsg_download = staticmethod(_cjsg_download_tjes)

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as respostas JSON de :meth:`cjsg`, com os mesmos argumentos.

        Returns:
            Respostas JSON brutas, uma por página; com ``retomada``, a pasta,
                que :meth:`cjsg_parse` lê.
        """
        _params.trocar_datas_renomeadas(
            kwargs, "TJES", "cjsg",
            "Nos cores do PJe, o portal só filtra a data da juntada; a do julgamento, só nos legados.",
        )
        return super().cjsg_download(pesquisa, paginas, **kwargs)

    def _baixar_cjsg(self, inp: InputCJSGTJES, retomada: Retomada | None) -> list:
        if inp.core == "pje2g_mono":
            _ressalvar_copias()
        return super()._baixar_cjsg(inp, retomada)

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Converte os resultados de :meth:`cjsg_download` em tabela e avisa das cópias da mesma decisão.

        As cópias ficam na tabela, como o portal as entrega; :meth:`cjsg` as tira na coleta completa.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download` ou
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por resultado do portal, com as colunas descritas em :meth:`cjsg`.
        """
        return parse.conferir_copias(super().cjsg_parse(resultados_brutos), "cjsg", tirar=False)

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
        """Busca acórdãos do PJe no TJES, com as turmas recursais; monocráticas e bases antigas, só com ``core``.

        Args:
            pesquisa: Termo de busca. Palavras soltas trazem as decisões com
                qualquer uma delas; para exigir todas, ligue-as com ``AND``
                (``"dano AND moral"``); aspas buscam a frase exata, como
                ``busca_exata``. ``E`` não liga as palavras.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJES) de :class:`InputCJSGTJES`.

        O portal filtra uma data só em cada core. Nos legados, é a do julgamento,
        ``data_julgamento_*``. Nos do PJe (``pje2g`` e ``pje2g_mono``), é a da
        juntada, ``data_juntada_*``, com o dia em UTC, e ``dt_juntada`` sai no dia
        de Brasília: a juntada das 21:00 às 23:59 de Brasília entra na janela do dia
        seguinte. Neles, ``data_julgamento_*`` é o nome antigo desse filtro: faz a
        mesma busca, com ``DeprecationWarning``, e sai na 0.9.0. Para o 1º grau, use
        :meth:`cjpg`.

        O portal guarda em dobro parte das monocráticas (``pje2g_mono``), com o
        mesmo processo, ``id_bin`` e texto, outro ``id`` e, às vezes, outra
        ``dt_juntada``. A coleta completa (``paginas=None``) deixa uma linha de
        cada, a que traz ``localizacao``; com ``paginas``, as cópias ficam. Nos
        dois casos, um :class:`~juscraper.courts.tjes.exceptions.DecisoesRepetidasWarning`
        diz quantas são. A tabela do ``ColetaParcialError`` as traz, sem o
        aviso. Os cores legados não têm ``id_bin`` e saem como vêm.

        ``relator``, ``orgao_julgador``, ``classe`` e ``assunto`` são conferidos
        nas listas do formulário, lidas num pedido só por ``core``, na primeira
        busca que usa um deles.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``data_publicacao_*``.
            ValueError: Nome fora da lista do formulário, quando ela é completa,
                antes da busca; ou, num core do PJe, ``data_julgamento_*``, o nome
                antigo, junto de ``data_juntada_*``.
            ValidationError: Filtro inválido, ``core`` fora dos de 2º grau,
                ``ordenacao`` ou data de outro core ou filtro que o core não tem,
                que o Solr trataria como busca no texto.
            PaginaInesperadaError: Primeira página sem ``total``, ou página
                dentro do total sem ``docs``, vazia ou com os de outra.

        Returns:
            Uma linha por decisão, salvo as cópias acima. ``instancia`` diz de quem ela é,
                ``"segundo_grau"`` ou ``"turma_recursal"``. ``tipo_decisao`` é ``"acordao"`` no
                ``pje2g``, ``"monocratica"`` no ``pje2g_mono`` e vazia nas bases antigas,
                que não dizem o tipo. O texto sai em ``ementa`` e ``acordao`` no
                ``pje2g`` e em ``inteiro_teor`` no ``pje2g_mono``. ``dt_juntada``
                é a juntada do documento, distinta de ``data_julgamento``, e
                ``data_hora_juntada``, a juntada com a hora de Brasília; nos
                cores legados, a data vem só em ``data_julgamento`` (e em
                ``data_publicacao``, no ``legado``). No ``turma_recursal_legado``,
                ``data_hora_julgamento`` traz a hora de Brasília, e
                ``processo`` sai no formato CNJ, completado com os zeros à
                esquerda que o portal tira, quando o número completado é do TJES
                e o dígito verificador confere. No ``legado``, ``processo`` traz
                só o CNJ, e ``numero_antigo``, os outros números que o portal
                junta a ele (o anterior ao CNJ e, em parte das decisões, o do
                inquérito ou o de origem), separados por ``" | "``; sem outro
                número, ``None``. As colunas de nome saem sem o
                espaço nas pontas que o índice guarda em parte dos nomes.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjes = jus.scraper("tjes")
            >>> df = tjes.cjsg("dano moral", paginas=1,
            ...                data_juntada_inicio="2024-01-01")
        """
        brutos = self.cjsg_download(pesquisa, paginas, **kwargs)
        return parse.conferir_copias(super().cjsg_parse(brutos), "cjsg", tirar=paginas is None)

    # --- cjpg (1º grau) ---

    def cjpg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tamanho_pagina: int = _TAMANHO_PAGINA_PADRAO,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as respostas JSON de :meth:`cjpg`, sem montar a tabela.

        Returns:
            Respostas JSON brutas, uma por página; com ``retomada``, a pasta,
                que :meth:`cjpg_parse` lê.
        """
        _params.trocar_datas_renomeadas(kwargs, "TJES", "cjpg", "O portal só filtra as sentenças pela data da juntada.")
        inp = _params.apply_input_pipeline_search(
            self.INPUT_CJPG,
            "TJESScraper.cjpg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            tamanho_pagina=tamanho_pagina,
        )
        _ressalvar_copias()
        baixar_com_retomada = _pagination.baixar_com_retomada
        return baixar_com_retomada(
            inp,
            tribunal="TJES",
            metodo="cjpg",
            baixar=self._com_catalogos(_download_mod.cjsg_download_manager, inp),
        )

    def cjpg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as respostas de :meth:`cjpg_download` e avisa das cópias da mesma sentença, que ficam na tabela.

        Args:
            resultados_brutos: Respostas de :meth:`cjpg_download`, ou a pasta de
                ``retomada``.

        Returns:
            O DataFrame de :meth:`cjpg`, com as cópias.
        """
        return self._ler_cjpg(resultados_brutos, tirar_copias=False)

    @staticmethod
    def _ler_cjpg(resultados_brutos: list | PastaDeRetomada, *, tirar_copias: bool) -> pd.DataFrame:
        tabela_da_retomada = _pagination.tabela_da_retomada
        tabela = tabela_da_retomada(resultados_brutos, parse.cjpg_parse, tribunal="TJES", metodo="cjpg")
        return parse.conferir_copias(tabela, "cjpg", tirar=tirar_copias)

    @overload
    def cjpg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tamanho_pagina: int = _TAMANHO_PAGINA_PADRAO,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> TotalDeResultados: ...

    @overload
    def cjpg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tamanho_pagina: int = _TAMANHO_PAGINA_PADRAO,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @com_count_only
    def cjpg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tamanho_pagina: int = _TAMANHO_PAGINA_PADRAO,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca sentenças de 1º grau do TJES, no core ``pje1g``.

        Args:
            pesquisa: Termo de busca.
            paginas: Páginas 1-based; ``None`` baixa todas.
            tamanho_pagina: Resultados por página.
            **kwargs: [Filtros](../filtros.md#InputCJPGTJES) de :class:`InputCJPGTJES`.

        O portal só filtra pela data da juntada, a da coluna ``dt_juntada``:
        ``data_juntada_*``, com o dia em UTC; ``dt_juntada`` e
        ``data_hora_juntada`` saem no horário de Brasília, como em :meth:`cjsg`.
        ``data_julgamento_*``, o nome antigo do mesmo filtro, faz a mesma busca,
        com ``DeprecationWarning``, e sai na 0.9.0.

        O portal guarda em dobro muitas sentenças, com o mesmo processo,
        ``id_bin`` e texto e outro ``id``, e o total dele conta as duas: em
        dezembro de 2026, perto de um quarto das linhas eram cópias. A coleta
        completa (``paginas=None``) deixa uma linha de cada, a que traz
        ``localizacao``; com ``paginas``, as cópias ficam. Nos dois casos, um
        :class:`~juscraper.courts.tjes.exceptions.DecisoesRepetidasWarning` diz
        quantas são. A tabela do ``ColetaParcialError`` traz as cópias, sem
        o aviso.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``data_publicacao_*``,
                ``core`` e ``jurisdicao``.
            ValueError: Nome fora da lista do formulário, quando ela é completa,
                antes da busca, ou ``data_julgamento_*``, o nome antigo, junto de
                ``data_juntada_*``.
            ValidationError: Filtro inválido.
            PaginaInesperadaError: Primeira página sem ``total``, ou página
                dentro do total sem ``docs``, vazia ou com os de outra.

        Returns:
            Uma linha por sentença, salvo as cópias acima, com o texto em ``inteiro_teor``, a comarca
                em ``comarca`` e ``id_comarca`` e as colunas de nome sem o espaço
                nas pontas que o índice guarda em parte dos nomes.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjes = jus.scraper("tjes")
            >>> df = tjes.cjpg("dano moral", paginas=1, data_juntada_inicio="2024-01-01")
        """
        brutos = self.cjpg_download(pesquisa, paginas, tamanho_pagina, **kwargs)
        return self._ler_cjpg(brutos, tirar_copias=paginas is None)
