"""Raspador do Tribunal Regional Federal da 4ª Região (TRF4): a jurisprudência do eproc."""
from __future__ import annotations

import functools
from datetime import date
from typing import Any, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.sob_demanda import np, pd
from juscraper.courts._cjsg import CjsgComCatalogos, CjsgScraper, ConstrutorComPastaMixin
from juscraper.courts._eproc.trf import EprocTRFMixin
from juscraper.courts._eproc.trf_download import PortalDoTRF
from juscraper.courts._eproc.trf_parse import ler_cjpg, ler_cjsg
from juscraper.schemas.cjsg import EscopoDoCjsg
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .schemas import InputCJPGTRF4, InputCJSGTRF4


# ``cpopg`` e ``cposg`` vêm da família e só levantam, com o motivo do tribunal; o resto do ``cjsg`` são mixins.
class TRF4Scraper(  # pylint: disable=abstract-method,too-many-ancestors
    EprocTRFMixin, ConstrutorComPastaMixin, CjsgComCatalogos[InputCJSGTRF4], CjsgScraper[InputCJSGTRF4]
):
    """Raspador do Tribunal Regional Federal da 4ª Região (TRF4).

    Usa a pesquisa de jurisprudência em ``jurisprudencia.trf4.jus.br``, com decisões do tribunal, da Turma Regional
    de Uniformização, das turmas recursais do RS, de SC e do PR e, no ``cjpg``, algumas sentenças.
    Os perfis de ``politica`` são ``"cjsg"`` e ``"acordao"``.
    """

    TRIBUNAL_NAME = "TRF4"
    BASE_URL = "https://jurisprudencia.trf4.jus.br"
    CONTROLADOR = "https://jurisprudencia.trf4.jus.br/eproc2trf4/externo_controlador.php"
    # A decisão mais antiga é de 11/05/1989; a única de antes, de 17/06/1977, foi publicada em 1997 (26/12/2026).
    PISO_DATA_JULGAMENTO = date(1989, 1, 1)
    MOTIVO_SEM_CONSULTA_PROCESSUAL = (
        "O juscraper não consulta processos do TRF4, só a jurisprudência (cjsg e cjpg): a consulta pública do eproc "
        "está desativada, e a consulta processual unificada (consulta.trf4.jus.br, 2º grau e 1º grau do RS, de SC e do "
        "PR) exige um token do Cloudflare Turnstile, validado no servidor, e o desafio pede o clique de uma pessoa, "
        "também num navegador controlado por automação; com token inválido, o portal responde 'Captcha inválido' "
        "(revalidado em 10/12/2026). Diagnóstico em "
        "https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/trf4_captcha.md e na issue #374."
    )
    INPUT_CJSG = InputCJSGTRF4
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Todos os tipos, do 2º grau e das turmas recursais (`segundo_grau`, `turmas_recursais`), desde 1989",
        por_pagina="500",
        le_o_termo="No inteiro teor, e só na ementa ou no caput com `buscar_em`; todas as palavras; aspas buscam a "
        "frase exata",
        monocraticas=True,
        procura="inteiro teor",
    )
    _cjsg_parse = staticmethod(functools.partial(ler_cjsg, tribunal=TRIBUNAL_NAME))
    _cjsg_download = staticmethod(PortalDoTRF(TRIBUNAL_NAME, CONTROLADOR, PISO_DATA_JULGAMENTO, _cjsg_parse).baixar)
    INPUT_CJPG = InputCJPGTRF4
    _cjpg_parse = staticmethod(functools.partial(ler_cjpg, tribunal=TRIBUNAL_NAME))
    _cjpg_download = staticmethod(PortalDoTRF(TRIBUNAL_NAME, CONTROLADOR, PISO_DATA_JULGAMENTO, _cjpg_parse).baixar)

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
        """Busca acórdãos, monocráticas e decisões da Vice-Presidência no TRF4, com as turmas recursais.

        O padrão é o do site do TRF4: o termo é procurado no inteiro teor, em todos
        os tipos de documento. A diferença é ``agrupar_resultados``, que lá vem
        marcado: a contagem do navegador sai menor que a daqui.

        O acervo começa em 1989, com volume cheio a partir de 2007; o das turmas
        recursais, em 2006. As sentenças das varas federais ficam em :meth:`cjpg`.

        O portal só ordena pela data, e as decisões do mesmo dia trocam de lugar
        entre um pedido e outro: uma página pode repetir uma decisão de outra e
        deixar de fora uma terceira. A busca inteira (``paginas=None``) tira as
        repetidas e, se faltam decisões para o total, pede as páginas de novo, até
        completá-lo ou até quatro vezes. A busca de mais de 500 decisões é
        dividida por data de julgamento, e só o período com falta se repete; com
        ``agrupar_resultados``, não se divide, e a busca toda se repete. Com
        ``paginas``, a tabela sai como o portal a entrega; para achar as
        repetidas, compare ``id_jurisprudencia``.

        Args:
            pesquisa: Termo de busca livre, procurado no lugar de
                ``buscar_em``. Palavras soltas trazem as decisões com todas
                elas; aspas buscam a frase exata; ``ou``, ``não``, ``prox`` e
                ``*`` são os operadores do portal. Pode ficar vazio.
            paginas: Páginas 1-based, de 500 decisões; ``None`` baixa todas. A
                página cheia pesa de 7 a 11 MB.
            **kwargs: [Filtros](../filtros.md#InputCJSGTRF4) de :class:`InputCJSGTRF4`.

        ``classe``, ``relator`` e ``orgao_julgador`` são conferidos nas listas do
        formulário, lidas num pedido só, na primeira busca que usa um deles. A
        lista de órgãos junta as turmas e as varas: o nome de uma vara é aceito, mas
        aqui não acha nada; as sentenças dela vêm por :meth:`cjpg`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Classe, relator ou órgão fora da lista do formulário,
                com os mais parecidos, antes da busca.
            PaginaInesperadaError: Página sem "N documentos encontrados", como
                depois de uma mudança do portal. Subclasse de ``ValueError``.
            RuntimeError: O portal redireciona a busca (mudança de endereço).
            ColetaParcialError: A coleta para depois de alguma página baixada;
                ``resultado`` traz as que vieram.

        Avisos:
            ``TermoSoNaEmentaWarning``: Termo procurado fora do inteiro teor em
            monocráticas ou decisões da Vice-Presidência, que quase nunca têm
            ementa. Subclasse de ``UserWarning``, em ``juscraper.common.exceptions``.

        Returns:
            Uma linha por documento. ``tipo_documento`` traz o tipo como o
                portal o escreve; ``tipo_decisao``, tirada dele, é
                ``"acordao"``, ``"monocratica"`` ou, nas decisões e nos
                despachos da Vice-Presidência, ``"decisao_presidencia"``; ``instancia``, do nome do órgão, é
                ``"segundo_grau"`` ou ``"turma_recursal"``. Nos acórdãos,
                ``decisao`` é o parágrafo do resultado, e o texto inteiro vem
                por :meth:`baixar_acordaos`; nos outros tipos, é o texto da
                decisão. ``ementa`` sai vazia onde o portal não a mostra: nas
                monocráticas, nas decisões da Vice-Presidência e em quase
                todos os acórdãos das turmas recursais. ``id_jurisprudencia``
                é o código que :meth:`baixar_acordaos` recebe.
                Nos documentos anteriores ao eproc podem vir também ``revisor``,
                ``fonte``, ``indexacao``, ``referencia_legislativa`` e outras
                colunas, com o nome do rótulo no portal.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf4 = jus.scraper("trf4")
            >>> df = trf4.cjsg("dano moral", data_julgamento_inicio="01/12/2026",
            ...                data_julgamento_fim="05/12/2026", tipo_documento="Acórdão")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    # --- cjpg (varas federais) ---

    def cjpg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas HTML de :meth:`cjpg`, com os mesmos argumentos.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: Os filtros de :meth:`cjpg`.

        Returns:
            Uma string HTML por página; com ``retomada``, a pasta, que
                :meth:`cjpg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            self.INPUT_CJPG,
            "TRF4Scraper.cjpg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
        )
        return baixar_com_retomada(
            inp,
            tribunal=self.TRIBUNAL_NAME,
            metodo="cjpg",
            baixar=self._com_catalogos(self._cjpg_download, inp),
            opcoes=self._opcoes_da_pasta,
        )

    def cjpg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjpg_download`.

        Args:
            resultados_brutos: Lista de :meth:`cjpg_download`, ou a pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`cjpg`.
        """
        return tabela_da_retomada(resultados_brutos, self._cjpg_parse, tribunal=self.TRIBUNAL_NAME, metodo="cjpg")

    @overload
    def cjpg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> TotalDeResultados: ...

    @overload
    def cjpg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @com_count_only
    def cjpg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca as sentenças das varas federais que o TRF4 pôs na pesquisa de jurisprudência.

        São poucas, e não uma amostra do primeiro grau: 279 em 26/12/2026, de 23
        varas e núcleos do RS, de SC e do PR, 266 delas julgadas em 2026. A busca
        inteira cabe num pedido.

        Args:
            pesquisa: Termo de busca livre, procurado no texto da sentença, com
                as regras de :meth:`cjsg`. Pode ficar vazio.
            paginas: Páginas 1-based, de 500 sentenças; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJPGTRF4) de :class:`InputCJPGTRF4`.
                O nome de uma turma passa em ``orgao_julgador``, mas não acha nada.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Classe, magistrado ou vara fora da lista do formulário,
                com os mais parecidos, antes da busca.
            PaginaInesperadaError: Página sem "N documentos encontrados".
                Subclasse de ``ValueError``.
            ColetaParcialError: A coleta para depois de alguma página baixada;
                ``resultado`` traz as que vieram.

        Returns:
            Uma linha por sentença. ``relator`` traz o magistrado,
                ``orgao_julgador``, a vara, e ``inteiro_teor``, a sentença
                inteira. ``assunto`` sai vazia, porque o portal não o mostra. O
                HTML da sentença vem por :meth:`baixar_acordaos`, com
                ``id_jurisprudencia``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf4 = jus.scraper("trf4")
            >>> df = trf4.cjpg("aposentadoria")
        """
        return self.cjpg_parse(self.cjpg_download(pesquisa, paginas, **kwargs))
