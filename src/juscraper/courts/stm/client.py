"""Raspador do Superior Tribunal Militar (STM)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import DATE_CANONICAL, apply_input_pipeline_search

from . import modais
from .download import avisar_expressao_exata, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputBaixarModaisSTM, InputCJSGSTM


class STMScraper(HTTPScraper):
    """Raspador do Superior Tribunal Militar.

    Usa a Consulta Judicial Unificada da Justiça Militar da União
    (``jurisprudencia.stm.jus.br``), na aba de jurisprudência, que reúne os
    acórdãos do STM. A aba de processos do mesmo portal, que cobre também as
    Auditorias das Circunscrições Judiciárias Militares, não está
    implementada.

    O portal fica atrás de um WAF que recusa pedidos conforme o IP de origem
    (em 16/11/2026, recusou todos os de um IP de datacenter fora do Brasil);
    nesse caso a busca levanta
    :class:`~juscraper.core.exceptions.BotChallengeBlockedError`.

    Args:
        sleep_time: Segundos entre duas páginas de resultados (default 1).
        download_path: Pasta de downloads. ``None`` usa um diretório temporário.
        verbose: Nível de detalhe do log.
        politica: Ajustes dos perfis HTTP ``cjsg`` e ``modais``, por campo de
            :class:`~juscraper.core.http.RequestPolicy`.
    """

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60),
        "modais": RequestPolicy(timeout=60),
    }

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        verbose: int = 0,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador; os argumentos estão na docstring da classe."""
        super().__init__(
            "STM", sleep_time=sleep_time, download_path=download_path, verbose=verbose, politica=politica
        )

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência do STM.

        Args:
            pesquisa: Termo de busca. Aceita os operadores do portal:
                ``E`` (padrão entre palavras), ``OU``, ``NÃO``, aspas para
                expressão exata, ``*`` e ``?`` como curingas.
            paginas: Páginas 1-based, de 100
                documentos cada; ``None`` baixa todas. Default ``None``.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGSTM`.
                Os cinco últimos são os da coluna "Filtrar por" do portal:
                opcionais (``None`` = sem filtro) e comparados com o valor
                exato que o portal exibe, em maiúsculas.

                * ``buscar_em`` (Literal["ementa", "inteiro_teor", "numero"]): Onde procurar ``pesquisa``:
                  ``"ementa"`` (default), ``"inteiro_teor"`` (texto integral
                  do acórdão, que inclui a ementa) ou ``"numero"`` (número do
                  processo, completo ou parcial; só o STM tem essa opção).
                * ``classe`` (str | None): Classe processual
                  (``"APELAÇÃO"``).
                * ``relator`` (str | None): Ministro relator
                  (``"CARLOS VUYK DE AQUINO"``).
                * ``relator_acordao`` (str | None): Ministro relator para o
                  acórdão.
                * ``revisor`` (str | None): Ministro revisor.
                * ``assunto`` (str | None): Assunto (``"PECULATO"``).
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): Intervalo de data de julgamento, em
                  ``DD/MM/AAAA`` ou ``AAAA-MM-DD``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): Intervalo de data de publicação.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

                Com filtro de data, a busca vai pela pesquisa avançada do
                portal, a única que filtra por intervalo. Ela procura
                ``pesquisa`` como expressão exata no campo de ``buscar_em``
                (``"corrupção ativa"`` só casa com as duas palavras juntas,
                nessa ordem), não aplica ``E``, ``OU``, ``NÃO`` nem os
                curingas, e aceita ``pesquisa=""`` para trazer tudo o que
                está no intervalo. Termo com mais de uma palavra ou com
                curinga, fora de aspas, emite ``UserWarning``. Informado só um lado do intervalo, o
                outro é preenchido (01/01/1990 ou hoje), com ``UserWarning``.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem valor inválido, como um
                ``buscar_em`` fora das três opções.
            ValueError: Quando uma data é inválida ou o início vem depois do
                fim; quando há filtro de data e ``pesquisa`` tem aspas no
                meio ou barra invertida, ou, em ``buscar_em="numero"``, algo além
                do número do processo; quando a página devolvida não traz o
                contador de documentos nem o aviso de busca vazia, ou uma
                página dentro do total vem sem documentos
                (:class:`~juscraper.core.exceptions.PaginaInesperadaError`,
                subclasse de ``ValueError``).
            BotChallengeBlockedError: Quando o WAF do portal recusa a
                requisição.

        Returns:
            Uma linha por documento, do julgamento mais recente para o mais
                antigo, com ``processo``, ``classe``, ``relator``,
                ``relator_acordao``, ``revisor``, ``assunto``,
                ``data_autuacao``, ``data_julgamento``, ``data_publicacao``,
                ``ementa``, ``url_inteiro_teor`` (endereço do inteiro teor),
                ``id_documento`` e ``modais`` (lista dos modais que o painel
                do acórdão oferece, entre ``"referencia_legislativa"``,
                ``"notas"`` e ``"thesaurus"``, que :meth:`baixar_modais`
                baixa). Busca sem resultados devolve o DataFrame vazio com as
                mesmas colunas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> df = stm.cjsg("deserção", paginas=1)
            >>> df = stm.cjsg("deserção", data_julgamento_inicio="01/03/2025", data_julgamento_fim="31/03/2025")

        See Also:
            :class:`InputCJSGSTM` — schema pydantic é a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            **kwargs,
        ))

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list[str] | str:
        """Baixa as páginas de resultados da busca de jurisprudência do STM.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            O HTML de cada página, na ordem pedida; com ``retomada``, a pasta,
                que :meth:`cjsg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputCJSGSTM,
            "STMScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
        )
        datas = inp.model_dump(include=set(DATE_CANONICAL))
        if any(datas.values()):
            avisar_expressao_exata(inp.pesquisa, inp.buscar_em)
        return baixar_com_retomada(
            inp,
            tribunal="STM",
            metodo="cjsg",
            baixar=lambda retomada: cjsg_download_manager(
                inp.pesquisa,
                inp.paginas_normalizadas,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
                buscar_em=inp.buscar_em,
                datas=datas,
                classe=inp.classe,
                relator=inp.relator,
                relator_acordao=inp.relator_acordao,
                revisor=inp.revisor,
                assunto=inp.assunto,
            ),
        )

    def cjsg_parse(self, resultados_brutos: list[str] | PastaDeRetomada) -> pd.DataFrame:
        """Extrai os documentos das páginas baixadas por :meth:`cjsg_download`.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            O DataFrame descrito em :meth:`cjsg`.

        Raises:
            BotChallengeBlockedError: Quando uma página é a "Request Rejected"
                do WAF, como em :meth:`cjsg`.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager)

    def baixar_modais(
        self,
        acordaos: pd.DataFrame | str | Iterable[str],
        tipos: list[modais.TipoModal] | None = None,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Baixa os modais de cada acórdão: referência legislativa, notas e indexação (tesauro).

        Cada modal é um pedido ao portal, com ``sleep_time`` entre um e outro.
        Com o DataFrame do :meth:`cjsg`, só são pedidos os modais da coluna
        ``modais``, os que o painel do acórdão oferece; com uma lista de
        ``id_documento``, são pedidos todos os ``tipos`` de cada acórdão, e os
        que ele não tem saem ``nao_encontrado``.

        A resposta sem texto é pedida mais uma vez. O modal que continua só com
        espaços sai com ``vazio=True`` e ``texto`` ``None``: o portal oferece o
        botão e serve o modal vazio (na coleta de 05/12/2026, 0,5% dos 71.597
        modais, quase todos de notas). O que continua sem corpo sai
        ``nao_encontrado``. A falha de um modal não interrompe o lote; o
        bloqueio do WAF, sim, e os modais seguintes saem
        ``bloqueio_anti_bot``, sem pedido.

        Args:
            acordaos: O DataFrame do :meth:`cjsg` (colunas ``id_documento`` e
                ``modais``), uma lista de ``id_documento`` ou um só.
            tipos: Os modais pedidos, entre ``"referencia_legislativa"``,
                ``"notas"`` e ``"thesaurus"`` (a indexação). ``None``, o
                default, pede os três.
            retomada: Pasta da coleta retomável. Cada modal baixado vai para
                ela, e repetir a chamada com a mesma entrada e a mesma pasta
                baixa só os que faltam e os que falharam por motivo
                passageiro. Detalhes em ``docs/api-conventions.qmd``,
                "Resumable collection".

        Raises:
            ValidationError: Quando ``acordaos`` não tem ``id_documento``, traz
                um vazio, ou ``tipos`` tem um modal desconhecido.
            PastaRecusadaError: Quando a pasta de ``retomada`` é de outra
                coleta.

        Returns:
            Uma linha por acórdão e modal, na ordem da entrada e, em cada
                acórdão, na de referência legislativa, notas e indexação, com
                ``id_documento``, ``tipo``, ``texto`` (o modal sem HTML, um
                item por linha; ``None`` no vazio e na falha), ``html`` (o
                fragmento bruto), ``vazio`` e ``motivo_falha`` (``None`` no
                sucesso, ``nao_encontrado``, ``resposta_inesperada``,
                ``bloqueio_anti_bot`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`). As falhas
                saem também num único ``UserWarning`` ao fim.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> acordaos = stm.cjsg("deserção", paginas=1)
            >>> modais = stm.baixar_modais(acordaos, tipos=["referencia_legislativa"])
        """
        # O validador do schema converte ``acordaos`` (DataFrame, lista ou um id) na lista de acórdãos.
        inp = InputBaixarModaisSTM.model_validate({"acordaos": acordaos, "tipos": tipos, "retomada": retomada})
        pedidos = modais.pedidos_de_modal([(a.id_documento, a.modais) for a in inp.acordaos], inp.tipos)
        baixado = baixar_com_retomada(
            inp,
            tribunal="STM",
            metodo="baixar_modais",
            unidade="item",
            baixar=lambda pasta: modais.baixar_modais(
                pedidos, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=pasta
            ),
        )
        if isinstance(baixado, str):
            tabela = tabela_da_retomada(baixado, modais.tabela_vazia)
        else:
            tabela = modais.tabela_de_modais(pedidos, baixado)
        modais.avisar_falhas_de_modais(tabela, "STMScraper.baixar_modais")
        return tabela
