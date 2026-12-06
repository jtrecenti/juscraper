"""Raspador do Superior Tribunal Militar (STM)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, ClassVar, TypeVar

import numpy as np
import pandas as pd
from pydantic import BaseModel, ValidationError

from juscraper.core.base import rotulo_do_metodo_chamado
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import (
    DATE_CANONICAL,
    apply_input_pipeline_search,
    normalize_paginas,
    raise_on_extra_kwargs,
)

from .download import avisar_expressao_exata, cjsg_download_manager
from .listar_sessoes_parse import sessoes_parse_manager
from .parse import cjsg_parse_manager
from .pautas_parse import ConsultaDePauta, pautas_parse_manager
from .schemas import InputCJSGSTM, InputListarSessoesSTM, InputPautasSTM
from .sessoes_download import pautas_download_manager, sessoes_download_manager

_Schema = TypeVar("_Schema", bound=BaseModel)


def _validar(schema: type[_Schema], metodo: str, dados: dict[str, Any]) -> _Schema:
    """``schema`` validado com ``dados``; o kwarg desconhecido sai ``TypeError``, com a sugestão do nome certo."""
    try:
        return schema.model_validate(dados)
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, rotulo_do_metodo_chamado(metodo), schema_cls=schema)
        raise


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
        politica: Ajustes dos perfis HTTP ``cjsg`` e ``sessoes``, por campo de
            :class:`~juscraper.core.http.RequestPolicy`.
    """

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60),
        "sessoes": RequestPolicy(timeout=60),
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
                ``ementa``, ``url_inteiro_teor`` (endereço do inteiro teor) e
                ``id_documento``. Busca sem resultados devolve o DataFrame
                vazio com as mesmas colunas.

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

    def listar_sessoes(
        self,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Sessões de julgamento do STM no eproc de 2º grau, da mais antiga para a mais recente.

        A consulta pública de sessões do eproc começa em agosto de 2022 (a
        migração do STM para o eproc) e traz também as sessões já marcadas,
        ainda por acontecer. Os processos pautados em cada sessão vêm de
        :meth:`pautas`.

        Args:
            paginas: Páginas 1-based, de 100 sessões cada; ``None`` baixa
                todas. Default ``None``.
            **kwargs: Filtros aceitos pelo schema :class:`InputListarSessoesSTM`.

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): Intervalo da data da sessão, em
                  ``DD/MM/AAAA`` ou ``AAAA-MM-DD``. O lado que falta fica
                  aberto, sem aviso: o eproc aceita o intervalo aberto.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValueError: Quando uma data é inválida ou o início vem depois do
                fim; quando a resposta não é a lista do eproc, ou uma página
                dentro do total vem vazia ou repete outra
                (:class:`~juscraper.core.exceptions.PaginaInesperadaError`,
                subclasse de ``ValueError``).

        Returns:
            Uma linha por sessão, com ``id_sessao`` (o id que :meth:`pautas`
                recebe), ``data_sessao``, ``hora_prevista``, ``hora_inicio``
                (nula na sessão que não começou), ``orgao``, ``sigla_orgao``,
                ``tipo`` (``"Ordinária"``, ``"Virtual"`` etc.), ``virtual``,
                ``cod_status``, ``sala``, ``local``, ``presidente``,
                ``participantes`` (a lista dos nomes do quórum),
                ``url_pauta`` e ``url_ata`` (os relatórios do eproc, nulos
                quando ele não os publica), ``id_orgao_julgador`` e
                ``outros_campos`` (as chaves do eproc sem coluna própria).
                Busca sem resultados devolve o DataFrame vazio com as mesmas
                colunas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> sessoes = stm.listar_sessoes(data_julgamento_inicio="01/01/2025", data_julgamento_fim="31/12/2025")

        See Also:
            :class:`InputListarSessoesSTM` — schema pydantic é a fonte da
            verdade dos filtros aceitos.
        """
        return self.listar_sessoes_parse(self.listar_sessoes_download(paginas=paginas, **kwargs))

    def listar_sessoes_download(
        self,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list[dict[str, Any]] | str:
        """Baixa as páginas da lista de sessões de julgamento do eproc de 2º grau.

        Aceita os mesmos parâmetros de :meth:`listar_sessoes`; veja lá a
        lista completa.

        Returns:
            O JSON de cada página, na ordem pedida; com ``retomada``, a pasta,
                que :meth:`listar_sessoes_parse` lê.
        """
        inp = _validar(
            InputListarSessoesSTM,
            "STMScraper.listar_sessoes_download()",
            {"paginas": normalize_paginas(paginas), **kwargs},
        )
        return baixar_com_retomada(
            inp,
            tribunal="STM",
            metodo="listar_sessoes",
            baixar=lambda retomada: sessoes_download_manager(
                inp.paginas_normalizadas,
                intervalo=(inp.data_julgamento_inicio, inp.data_julgamento_fim),
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
            ),
        )

    def listar_sessoes_parse(self, resultados_brutos: list[dict[str, Any]] | PastaDeRetomada) -> pd.DataFrame:
        """Extrai as sessões das páginas baixadas por :meth:`listar_sessoes_download`.

        Args:
            resultados_brutos: Lista devolvida por
                :meth:`listar_sessoes_download`, ou a pasta de ``retomada``,
                cujas tabelas são juntadas.

        Returns:
            O DataFrame descrito em :meth:`listar_sessoes`.

        Raises:
            PaginaInesperadaError: Uma página que não é a lista do eproc.
        """
        return tabela_da_retomada(resultados_brutos, sessoes_parse_manager)

    def pautas(self, id_sessao: str | Iterable[str | None], **kwargs: Any) -> pd.DataFrame:
        """Processos pautados nas sessões de julgamento do STM, no eproc de 2º grau.

        Pede a pauta de cada sessão, uma por vez, pelo ``id_sessao`` de
        :meth:`listar_sessoes`, e confere que veio o total de processos que o
        eproc anuncia, sem repetição. O eproc responde igual à sessão sem
        processo pautado e ao id que não conhece: as duas saem sem linha, num
        ``UserWarning`` à parte.

        Args:
            id_sessao: Um id ou uma coleção deles, como a coluna
                ``id_sessao`` de :meth:`listar_sessoes`. O id fora da forma do
                eproc (30 dígitos) sai numa linha ``entrada_invalida``, sem
                pedido.
            **kwargs: Parâmetros aceitos pelo schema :class:`InputPautasSTM`.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada sessão vai para ela, e repetir a chamada
                  com os mesmos ids e a mesma pasta pede só as que faltam e as
                  que falharam por motivo passageiro. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado, ou
                ``id_sessao`` não é um id nem uma coleção.

        Returns:
            Uma linha por processo pautado, na ordem da pauta, com
                ``id_sessao``, ``ordem`` (a posição na pauta), ``processo``
                (CNJ com máscara), ``assunto`` (o assunto principal),
                ``sigilo`` (o nível de sigilo no eproc, 0 sem sigilo),
                ``sigla_orgao`` (a do órgão julgador, como em
                :meth:`listar_sessoes`), ``cod_status``, ``url_processo`` (a consulta
                pública do processo), ``url_acompanhar``, ``id_item``,
                ``id_processo_eproc``, ``outros_campos`` e ``motivo_falha``.
                A sessão cuja consulta falhou sai numa linha com
                ``motivo_falha``; as falhas saem também num ``UserWarning``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> sessoes = stm.listar_sessoes(data_julgamento_inicio="01/03/2025", data_julgamento_fim="31/03/2025")
            >>> pautas = stm.pautas(sessoes["id_sessao"], retomada="stm_pautas")

        See Also:
            :class:`InputPautasSTM` — schema pydantic é a fonte da verdade
            dos parâmetros aceitos.
        """
        return self.pautas_parse(self.pautas_download(id_sessao, **kwargs))

    def pautas_download(self, id_sessao: str | Iterable[str | None], **kwargs: Any) -> list[ConsultaDePauta] | str:
        """Baixa a pauta de cada sessão de julgamento.

        Aceita os mesmos parâmetros de :meth:`pautas`; veja lá a lista
        completa.

        Returns:
            Uma consulta por id, na ordem, com as páginas da pauta ou o motivo
                da falha; com ``retomada``, a pasta, que :meth:`pautas_parse`
                lê.
        """
        inp = _validar(InputPautasSTM, "STMScraper.pautas_download()", {"id_sessao": id_sessao, **kwargs})
        return baixar_com_retomada(
            inp,
            tribunal="STM",
            metodo="pautas",
            unidade="item",
            baixar=lambda retomada: pautas_download_manager(
                inp.id_sessao,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
            ),
        )

    def pautas_parse(self, resultados_brutos: list[ConsultaDePauta] | PastaDeRetomada) -> pd.DataFrame:
        """Extrai os processos pautados do que :meth:`pautas_download` baixou.

        Args:
            resultados_brutos: Lista devolvida por :meth:`pautas_download`, ou
                a pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            O DataFrame descrito em :meth:`pautas`.

        Raises:
            PaginaInesperadaError: Uma página que não é a lista do eproc.
        """
        return tabela_da_retomada(resultados_brutos, pautas_parse_manager)
