"""Raspador do Tribunal Regional Federal da 2ª Região (TRF2): a jurisprudência do eproc."""
from __future__ import annotations

import functools
from datetime import date
from typing import Any, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.sob_demanda import np, pd
from juscraper.courts._cjsg import CjsgComCatalogos, CjsgScraper, ConstrutorComPastaMixin
from juscraper.courts._eproc.trf import EprocTRFMixin
from juscraper.courts._eproc.trf_download import PortalDoTRF
from juscraper.courts._eproc.trf_parse import ler_cjsg
from juscraper.schemas.cjsg import EscopoDoCjsg

from .schemas import InputCJSGTRF2


# ``cpopg`` e ``cposg`` vêm da família e só levantam, com o motivo do tribunal; o resto do ``cjsg`` são mixins.
class TRF2Scraper(  # pylint: disable=abstract-method,too-many-ancestors
    EprocTRFMixin, ConstrutorComPastaMixin, CjsgComCatalogos[InputCJSGTRF2], CjsgScraper[InputCJSGTRF2]
):
    """Raspador do Tribunal Regional Federal da 2ª Região (TRF2).

    Usa a pesquisa de jurisprudência em ``eproc.trf2.jus.br``, com decisões do tribunal, da Turma Regional de
    Uniformização e das turmas recursais do Rio de Janeiro e do Espírito Santo, desde maio de 2018.
    Os perfis de ``politica`` são ``"cjsg"`` e ``"acordao"``.
    """

    TRIBUNAL_NAME = "TRF2"
    BASE_URL = "https://eproc.trf2.jus.br"
    CONTROLADOR = "https://eproc.trf2.jus.br/eproc/externo_controlador.php"
    # A decisão mais antiga é de 04/05/2018 (26/12/2026).
    PISO_DATA_JULGAMENTO = date(2018, 1, 1)
    MOTIVO_SEM_CONSULTA_PROCESSUAL = (
        "O juscraper não consulta processos do TRF2, só a jurisprudência (cjsg): a consulta processual pública do "
        "eproc (2º grau e 1º grau da JFRJ e da JFES) exige um token do Cloudflare Turnstile, validado no servidor, e "
        "o desafio pede o clique de uma pessoa, também num navegador controlado por automação; sem o token, o portal "
        "responde 'Código da imagem (captcha) incorreto' (revalidado em 10/12/2026). Diagnóstico em "
        "https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/trf2_captcha.md e na issue #373."
    )
    INPUT_CJSG = InputCJSGTRF2
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Todos os tipos, do 2º grau e das turmas recursais (`segundo_grau`, `turmas_recursais`), desde maio de "
        "2018",
        por_pagina="500",
        le_o_termo="No inteiro teor, e só na ementa ou no caput com `buscar_em`; todas as palavras; aspas buscam a "
        "frase exata",
        monocraticas=True,
        procura="inteiro teor",
    )
    _cjsg_parse = staticmethod(functools.partial(ler_cjsg, tribunal=TRIBUNAL_NAME))
    _cjsg_download = staticmethod(PortalDoTRF(TRIBUNAL_NAME, CONTROLADOR, PISO_DATA_JULGAMENTO, _cjsg_parse).baixar)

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
        """Busca acórdãos, monocráticas e decisões da Vice-Presidência no TRF2, com as turmas recursais.

        O padrão é o do site do TRF2: o termo é procurado no inteiro teor, em todos
        os tipos de documento. A diferença é ``agrupar_resultados``, que lá vem
        marcado: a contagem do navegador sai menor que a daqui.

        O acervo começa em maio de 2018, com volume cheio a partir de 2020. O portal
        guarda junto das turmas recursais umas poucas sentenças de varas federais
        (18 em 26/12/2026), que saem aqui.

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
            **kwargs: [Filtros](../filtros.md#InputCJSGTRF2) de :class:`InputCJSGTRF2`.

        ``classe``, ``relator`` e ``orgao_julgador`` são conferidos nas listas do
        formulário, lidas num pedido só, na primeira busca que usa um deles.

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
                ``"acordao"``, ``"monocratica"``, ``"sentenca"`` ou,
                nas decisões e nos despachos da Vice-Presidência,
                ``"decisao_presidencia"``; ``instancia``, do nome do órgão, é
                ``"segundo_grau"`` ou ``"turma_recursal"`` e, nas
                sentenças, vazia. Nos acórdãos,
                ``decisao`` é o parágrafo do resultado, e o texto inteiro vem
                por :meth:`baixar_acordaos`; nos outros tipos, é o texto da
                decisão. ``ementa`` sai vazia onde o portal não a mostra: nas
                monocráticas, nas decisões da Vice-Presidência e em parte dos
                acórdãos das turmas recursais. ``id_jurisprudencia``
                é o código que :meth:`baixar_acordaos` recebe.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf2 = jus.scraper("trf2")
            >>> df = trf2.cjsg("dano moral", data_julgamento_inicio="01/12/2026",
            ...                data_julgamento_fim="05/12/2026", tipo_documento="Acórdão")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
