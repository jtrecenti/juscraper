"""Raspador do Tribunal Regional Federal da 3ª Região (TRF3).

``cpopg`` e ``cposg`` usam a API JSON da consulta pública do PJe (família
:mod:`juscraper.courts._pje_api`, com o TRF1). ``cjsg`` pesquisa
``web.trf3.jus.br/jurisprudencia``, aplicação separada, com sessão própria a
cada busca (:mod:`.cjsg_download`).
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from ...core.http import RequestPolicy
from ...utils.pagination import PastaDeRetomada, Retomada, baixar_com_retomada, tabela_da_retomada
from ...utils.params import apply_input_pipeline_search
from .._pje_api.base import PJeAPIScraper
from .._pje_api.download import AplicacaoPJe
from .._pje_api.schemas import CnjInputPJe
from .cjsg_download import PERFIL_CJSG, build_cjsg_session, cjsg_download_manager
from .cjsg_parse import cjsg_parse_manager
from .cjsg_schemas import InputCJSGTRF3
from .download import APLICACAO_1G, APLICACAO_2G, BASE_URL_1G, BASE_URL_2G, TRIBUNAL
from .schemas import InputCpopgTRF3, InputCposgTRF3

# Parte das requisições fica sem resposta atrás do Akamai até o cliente
# desistir; uma nova tentativa costuma responder em menos de um segundo. Por
# isso o timeout de leitura é curto e timeout e erro de conexão são retentados.
_PERFIS_HTTP: dict[str, RequestPolicy] = {
    "api": RequestPolicy(
        timeout=(10.0, 20.0),
        max_retries=4,
        retry_on_timeout=True,
        retry_on_connection_error=True,
        expect_json=True,
    ),
    "documento": RequestPolicy(
        timeout=(10.0, 60.0),
        max_retries=3,
        retry_on_timeout=True,
        retry_on_connection_error=True,
    ),
    # Busca de jurisprudência: parte das requisições ao portal também fica
    # pendurada atrás do Akamai; o timeout curto com nova tentativa recupera
    # esses casos em segundos.
    PERFIL_CJSG: RequestPolicy(
        timeout=(10, 60),
        max_retries=4,
        retry_on_timeout=True,
        retry_on_connection_error=True,
    ),
}


class TRF3Scraper(PJeAPIScraper):
    """Raspador do TRF3: consulta pública do PJe (1º e 2º grau) e jurisprudência.

    ``cpopg`` e ``cposg`` exigem o extra ``juscraper[tls]``: o Akamai só
    responde a TLS de navegador. Em 15/11/2026, a API do 1º grau respondia 403
    a qualquer cliente, e o ``cpopg`` saía ``bloqueio_anti_bot``.

    Perfis HTTP ajustáveis com ``politica=``: ``"api"`` (busca e detalhe,
    timeout de leitura de 20 s, 4 tentativas), ``"documento"`` (PDF das
    peças, timeout de leitura de 60 s, 3 tentativas) e ``"cjsg"`` (busca de
    jurisprudência, timeout de leitura de 60 s, 4 tentativas).
    """

    #: Raiz da aplicação de 1º grau, só informativa: o ``cpopg`` consulta :attr:`APLICACAO_1G`.
    BASE_URL: str = BASE_URL_1G
    #: Raiz da aplicação de 2º grau, só informativa: o ``cposg`` consulta :attr:`APLICACAO_2G`.
    BASE_URL_2G: str = BASE_URL_2G
    TRIBUNAL_NAME: str = TRIBUNAL
    APLICACAO_1G: ClassVar[AplicacaoPJe] = APLICACAO_1G
    APLICACAO_2G: ClassVar[AplicacaoPJe] = APLICACAO_2G
    INPUT_CPOPG: type[CnjInputPJe] = InputCpopgTRF3
    INPUT_CPOSG: type[CnjInputPJe] = InputCposgTRF3
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = _PERFIS_HTTP

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa jurisprudência no portal do TRF3 (``web.trf3.jus.br/jurisprudencia``).

        A lista resumida já traz ementa e inteiro teor; a busca custa três
        requisições e mais uma por página. Instale o extra ``juscraper[tls]``:
        sem o TLS de navegador, o Akamai do portal costuma deixar a busca sem
        resposta até o timeout.

        Args:
            pesquisa: Texto da pesquisa livre, com os operadores do
                portal (operador padrão ``e``). Pode ficar vazio quando outro
                critério for informado.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Páginas além do total são ignoradas sem requisição.
            **kwargs: Filtros aceitos por :class:`InputCJSGTRF3`:

                * ``base`` (BaseCJSGTRF3): ``"acordaos"`` (default; acórdãos do TRF3),
                  ``"turmas_recursais"`` (acórdãos das Turmas Recursais dos
                  JEFs), ``"monocraticas"`` (decisões monocráticas do TRF3) ou
                  ``"monocraticas_turmas_recursais"`` (decisões monocráticas
                  das Turmas Recursais).
                * ``numero_processo`` (str | None): Número do processo, com ou sem
                  máscara.
                * ``relator`` (str | None): Nome do relator ou do relator para o
                  acórdão, como o portal indexa (ex.: ``"NERY JUNIOR"``, a
                  forma do dropdown do formulário). O portal casa nomes
                  parciais.
                * ``classe`` (str | None): Classe como no dropdown, com sigla (ex.:
                  ``"AI - AGRAVO DE INSTRUMENTO"``).
                * ``orgao_julgador`` (str | None): Órgão julgador, pelo rótulo do
                  dropdown do formulário (``"3ª Turma"``,
                  ``"11ª Turma Recursal da Seção Judiciária de São Paulo"``)
                  ou pelo nome indexado da opção (``"TERCEIRA TURMA"``,
                  ``"11ª TURMA RECURSAL DE SÃO PAULO"``), sem diferença de
                  acento, caixa e espaços. O valor da coluna ``orgao_julgador``
                  do resultado também serve: "1a. seção" vira "1A", como no
                  formulário, então ``"QUINTA TURMA - 1A. SEÇÃO"`` casa com
                  a opção ``QUINTA TURMA - 1a. SEÇÃO``. A busca manda o par
                  que o navegador mandaria, rótulo e nome indexado da opção,
                  lido do formulário da aba, e traz os documentos gravados
                  com qualquer dos dois (medido com "medicamento":
                  ``"QUINTA TURMA"`` traz 576 documentos, contra 443 do
                  rótulo sozinho e 133 do nome indexado sozinho). Rótulo de
                  mais de uma opção, como ``"5ª Turma"`` nos acórdãos, levanta
                  ``ValueError``; texto que não casa com nenhuma opção vai
                  como está e só encontra o que o portal grava com essa
                  grafia. Não existe nas bases de monocráticas.
                * ``ementa`` (str | None): Texto pesquisado só na ementa. Não existe
                  nas bases de monocráticas.
                * ``indexacao`` (str | None): Texto pesquisado na indexação ("Objeto
                  do Processo" nas Turmas Recursais). Não existe nas bases de
                  monocráticas.
                * ``numero_classe`` (str | None): Número do processo dentro da
                  classe, o que vem depois da classe na coluna ``classe`` dos
                  acórdãos antigos (``"1708075"`` em
                  ``"Ap - APELAÇÃO CÍVEL - 1708075"``). Só na base
                  ``"acordaos"``.
                * ``sistema_interamericano`` (int | str | None): Caso da Corte IDH
                  do dropdown "Sistema Interamericano" do formulário, pelo ID
                  da opção ou por um trecho do nome (em 15/11/2026, ``1`` era
                  o caso Trabalhadores da Fazenda Brasil Verde e ``2``, o caso
                  Gomes Lund, "Guerrilha do Araguaia"; ``"Gomes Lund"`` acha o
                  ``2``). O nome é comparado sem acento, aspas e travessões
                  tipográficos, caixa ou espaços extras com as opções lidas
                  da aba e tem que corresponder a uma só; senão,
                  ``ValueError`` lista as opções. Nome sem letra nem número
                  levanta ``ValidationError`` antes de qualquer requisição.
                  Texto só de dígitos vale como ID. Só na base
                  ``"acordaos"``.
                * ``legislacao`` (str | None): Texto pesquisado nas referências
                  legislativas dos documentos (ex.: ``"LEI-8080"``, ou
                  ``"LEI PELÉ FED LEI 9615 1998"``, o texto que o painel de
                  legislações do formulário escreve). Só na base
                  ``"acordaos"``.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): Data de julgamento; nas monocráticas,
                  data da decisão. Aceita ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): Data de publicação, nos mesmos
                  formatos. Não combina com ``data_julgamento_*``.
                * ``tamanho_pagina`` (Literal[10, 30, 50]): 10 (default), 30 ou 50 documentos
                  por página.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro com valor inválido.
            ValueError: Datas de julgamento e de publicação juntas, filtro que a
                base não tem, nenhum critério ou ``orgao_julgador`` que casa
                com mais de uma opção.
            BotChallengeBlockedError: O Akamai bloqueou o IP (HTTP 403).
            requests.Timeout: O portal não respondeu depois das tentativas.
            PaginaInesperadaError: O portal devolveu a sessão expirada, outra
                página no lugar da lista ou uma página repetida. Busca sem
                resultados devolve DataFrame vazio.
            ColetaParcialError: Falha depois de alguma página baixada; traz as
                páginas já lidas.

        Returns:
            Uma linha por documento, com ``processo``, ``classe``,
                ``orgao_julgador``, ``relator``, ``relator_acordao``,
                ``data_julgamento``, ``data_publicacao``, ``meio_publicacao``,
                ``ementa`` (nas monocráticas, o texto da decisão), ``base``,
                ``url_inteiro_teor`` (vazio nas monocráticas) e
                ``inteiro_teor``. Parte dos acórdãos antigos das Turmas
                Recursais vem sem ementa, que o portal manda vazia.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf3 = jus.scraper("trf3")
            >>> df = trf3.cjsg(
            ...     "medicamento", base="turmas_recursais", paginas=range(1, 3),
            ...     data_julgamento_inicio="2026-01-01", data_julgamento_fim="2026-06-30",
            ... )

        See Also:
            :class:`InputCJSGTRF3`: fonte dos filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa=pesquisa, paginas=paginas, **kwargs))

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list[str] | str:
        """Baixa as páginas da lista resumida da busca de jurisprudência do TRF3.

        Aceita os mesmos parâmetros de :meth:`cjsg`.

        Returns:
            HTML de cada página baixada, na ordem pedida; com ``retomada``, a
                pasta, que :meth:`cjsg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTRF3,
            "TRF3Scraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            nullable_pesquisa=True,
        )

        def baixar(retomada: Retomada | None) -> list[str]:
            with build_cjsg_session() as session:
                return cjsg_download_manager(
                    inp,
                    request_fn=self._request_with_retry,
                    session=session,
                    sleep_time=self.sleep_time,
                    retomada=retomada,
                )

        return baixar_com_retomada(inp, tribunal="TRF3", metodo="cjsg", baixar=baixar)

    def cjsg_parse(self, resultados_brutos: list[str] | PastaDeRetomada) -> pd.DataFrame:
        """Converte as páginas de :meth:`cjsg_download` em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por documento; colunas descritas em :meth:`cjsg`.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager, tribunal="TRF3", metodo="cjsg")
