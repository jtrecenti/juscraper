"""Raspador do Superior Tribunal Militar (STM)."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, ClassVar, TypeVar

import numpy as np
import pandas as pd
from pydantic import BaseModel, ValidationError

from juscraper.core.base import rotulo_do_metodo_chamado
from juscraper.core.download import baixar_pdf
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.lote import DownloadEmLote, baixar_em_lote, rotulo_da_linha
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, impressao_dos_itens, tabela_da_retomada
from juscraper.utils.params import (
    DATE_CANONICAL,
    apply_input_pipeline_search,
    normalize_paginas,
    raise_on_extra_kwargs,
)

from . import modais
from .download import avisar_expressao_exata, cjsg_download_manager, conferir_bloqueio
from .inteiro_teor import endereco_e_nome, pdf_da_resposta
from .listar_processos_download import processos_download_manager
from .listar_processos_parse import processos_parse_manager
from .listar_sessoes_parse import sessoes_parse_manager
from .movimentacoes_download import movimentacoes_download_manager
from .movimentacoes_parse import ConsultaDeMovimentacoes, movimentacoes_parse_manager
from .parse import cjsg_parse_manager
from .pautas_parse import ConsultaDePauta, pautas_parse_manager
from .schemas import (
    InputBaixarInteirosTeoresSTM,
    InputBaixarModaisSTM,
    InputCJSGSTM,
    InputListarProcessosSTM,
    InputListarSessoesSTM,
    InputMovimentacoesSTM,
    InputPautasSTM,
    TipoModal,
)
from .sessoes_download import pautas_download_manager, sessoes_download_manager

logger = logging.getLogger("juscraper.stm")

COLUNA_CAMINHO_INTEIRO_TEOR = "caminho_inteiro_teor"
"""Coluna do caminho do PDF em :meth:`STMScraper.baixar_inteiros_teores`."""


_LOTE_INTEIRO_TEOR = DownloadEmLote(
    origem="cjsg",
    colunas=("url_inteiro_teor",),
    coluna_caminho=COLUNA_CAMINHO_INTEIRO_TEOR,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "url_inteiro_teor"),
)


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
    (``jurisprudencia.stm.jus.br``): a aba de jurisprudência, que reúne os
    acórdãos do STM (:meth:`cjsg`), com os modais (:meth:`baixar_modais`) e o
    PDF do inteiro teor de cada acórdão (:meth:`baixar_inteiro_teor` e
    :meth:`baixar_inteiros_teores`), e a aba de processos, que cobre também as
    Auditorias das Circunscrições Judiciárias Militares
    (:meth:`listar_processos`), com as movimentações dos processos em papel
    (:meth:`movimentacoes`). As sessões de julgamento e as pautas
    (:meth:`listar_sessoes` e :meth:`pautas`) vêm do eproc de 2º grau, que
    não fica atrás do WAF.

    O portal fica atrás de um WAF que recusa pedidos conforme o IP de origem
    (em 16/11/2026, recusou todos os de um IP de datacenter fora do Brasil);
    nesse caso a busca levanta
    :class:`~juscraper.core.exceptions.BotChallengeBlockedError`.

    Args:
        sleep_time: Segundos entre duas páginas de resultados e entre dois
            pedidos de inteiro teor (default 1).
        download_path: Pasta de downloads. ``None`` usa um diretório temporário.
        verbose: Nível de detalhe do log.
        politica: Ajustes dos perfis HTTP ``cjsg``, ``modais``, ``processos``, ``movimentacoes``,
            ``inteiro_teor`` e ``sessoes``, por campo de
            :class:`~juscraper.core.http.RequestPolicy`.
    """

    # A Consulta Judicial Unificada fecha a conexão ociosa perto de 5 s, e o pedido que sai nesse instante pela
    # conexão reaproveitada cai com ``ConnectionError`` (a 4,9 s, em 07/12/2026), como pode acontecer com um
    # ``sleep_time`` perto disso. Os quatro perfis dela são GET, que o ``HTTPScraper`` repete uma vez nessa queda.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60),
        "modais": RequestPolicy(timeout=60),
        # A página de processos passa de 2 MB (200 processos) e o portal leva até 30 s para servi-la.
        "processos": RequestPolicy(timeout=90),
        "movimentacoes": RequestPolicy(timeout=60),
        # Os PDFs digitalizados de ``www2`` passam de 10 MB, e o servidor leva de 1 a 3 s para começar a servi-los.
        # A conexão tem prazo curto: o host que não responde falha em 30 s, e não em 180 s por linha.
        "inteiro_teor": RequestPolicy(timeout=(30, 180)),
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
        # Separa os pedidos de inteiro teor desta instância, também no lote.
        self._intervalo_inteiro_teor = IntervaloEntrePedidos()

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
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager, tribunal="STM", metodo="cjsg")

    def baixar_inteiro_teor(self, url_inteiro_teor: str, diretorio: str | Path | None = None) -> str:
        """Baixa o PDF do inteiro teor de um acórdão do STM.

        Um pedido por acórdão, sem login e sem captcha, a ``sleep_time``
        segundos ou mais do pedido de inteiro teor anterior. Devolve o PDF como o
        tribunal o publica; a extração de texto fica com quem usa a
        biblioteca (os PDFs antigos, de ``www2``, são digitalizações).

        O PDF que já está no destino (o arquivo começa com ``%PDF-``) volta
        sem pedido; o arquivo que não começa assim (vazio, uma página HTML) é
        baixado outra vez.

        Args:
            url_inteiro_teor: Endereço do inteiro teor, como vem na coluna
                ``url_inteiro_teor`` do :meth:`cjsg`: o visualizador do eproc
                (``https://eproc2g.stm.jus.br/...&uuid=...``), nos acórdãos
                recentes, ou o PDF em
                ``https://www2.stm.jus.br/pesquisa/acordao/...``, nos antigos.
                O endereço de ``www2`` que o portal publica sem a barra entre
                a pasta e o arquivo (``.../01.000014501.0000145.pdf``, que dá
                404) é pedido com a barra reposta.
            diretorio: Pasta de destino. Default :attr:`download_path`. O PDF
                vai para ``<diretorio>/inteiro_teor/<nome>.pdf``, em que
                ``<nome>`` é o ``uuid`` do endereço do eproc ou, em ``www2``,
                o ano, a classe e o nome do arquivo (``2015_50_10022722``).

        Raises:
            EnderecoInvalidoError: Endereço fora desses dois formatos (a
                célula vazia de um acórdão sem inteiro teor, por exemplo),
                antes de qualquer pedido. Herda de ``ValueError``.
            InteiroTeorIndisponivelError: O portal respondeu sem PDF (o corpo
                não começa com ``%PDF-``); nada é gravado. As duas exceções
                ficam em ``juscraper.courts.stm.inteiro_teor``.
            requests.HTTPError: O portal respondeu com erro que não se
                resolve pedindo de novo, como o 404 de um arquivo fora do ar.
            RetryExhaustedError: O portal seguiu respondendo com status
                passageiro (429, 503) depois de todas as tentativas; vale
                pedir de novo mais tarde.
            BotChallengeBlockedError: Quando o WAF do portal recusa a
                requisição.

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> df = stm.cjsg("deserção", paginas=1)
            >>> caminho = stm.baixar_inteiro_teor(df["url_inteiro_teor"].dropna().iloc[0])
        """
        url, nome = endereco_e_nome(url_inteiro_teor)
        destino = Path(diretorio or self.download_path) / "inteiro_teor" / nome

        def pedir() -> bytes:
            with self._intervalo_inteiro_teor.pedido(self.sleep_time):
                resposta = self._request_with_retry("GET", url, perfil="inteiro_teor", on_response=conferir_bloqueio)
            return pdf_da_resposta(resposta, url)

        return baixar_pdf(destino, pedir)

    def baixar_inteiros_teores(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o PDF do inteiro teor de cada linha do cjsg; ver :meth:`baixar_inteiro_teor`.

        Um pedido por linha, na ordem da tabela, com ``sleep_time`` entre os
        pedidos; a linha cujo PDF já está em ``diretorio`` não faz pedido. A
        falha de uma linha não interrompe o lote.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou qualquer tabela com a coluna
                ``url_inteiro_teor``.
            diretorio: Pasta de destino. Default :attr:`download_path`.
            retomada: Pasta da coleta retomável. Com ela, cada linha vai para a
                pasta assim que baixada, e repetir a chamada com a mesma tabela e
                a mesma pasta baixa só as que faltam ou que falharam por motivo
                passageiro; a tabela devolvida é a da pasta, com índice novo. A
                pasta com outra tabela levanta ``PastaRecusadaError`` antes de
                qualquer pedido. Ver ``docs/api-conventions.qmd`` > "Resumable
                collection".

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.

        Returns:
            As linhas de entrada com ``caminho_inteiro_teor`` (``None`` quando
                falhou) e ``motivo_falha``. O motivo é ``entrada_invalida``
                (a célula vazia de um acórdão sem inteiro teor, ou endereço
                fora dos formatos do cjsg; nada é pedido), ``nao_pdf`` (o
                portal respondeu sem PDF) ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, como
                ``http_404``; as falhas saem também num único ``UserWarning``
                ao fim. O primeiro ``bloqueio_anti_bot`` encerra o lote: as
                linhas seguintes saem com o mesmo motivo, sem pedido. O mesmo
                vale para o ``erro_de_gravacao``, do PDF que chegou e não pôde
                ser gravado (disco cheio, pasta sem permissão).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> df = stm.cjsg("deserção", paginas=1)
            >>> df = stm.baixar_inteiros_teores(df, diretorio="stm", retomada="stm_inteiro_teor")
        """
        inp = InputBaixarInteirosTeoresSTM(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_em_lote(
            inp.cjsg,
            lambda linha: self.baixar_inteiro_teor(linha.url_inteiro_teor, inp.diretorio),
            _LOTE_INTEIRO_TEOR,
            "STMScraper.baixar_inteiros_teores",
            inp=inp,
            tribunal="STM",
        )

    def baixar_modais(
        self,
        acordaos: pd.DataFrame | str | Iterable[str],
        tipos: list[TipoModal] | None = None,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Baixa os modais de cada acórdão: referência legislativa, notas e indexação (tesauro).

        Cada modal é um pedido ao portal, com ``sleep_time`` entre um e outro.
        Com o DataFrame do :meth:`cjsg`, só são pedidos os modais da coluna
        ``modais``, os que o painel do acórdão oferece; com uma lista de
        ``id_documento``, são pedidos todos os ``tipos`` de cada acórdão, e os
        que ele não tem saem ``nao_encontrado``.

        A resposta sem texto é pedida de novo numa segunda rodada, depois de
        uma pausa, como em :meth:`movimentacoes` e :meth:`pautas`. O modal
        que continua sem texto (só espaços ou tags) sai com ``vazio=True``,
        ``texto`` ``None`` e sem ``motivo_falha``, num aviso à parte: o
        portal oferece o botão e serve o modal vazio (na coleta de
        05/12/2026, 0,5% dos 71.597 modais, quase todos de notas). O que vem
        sem corpo também na segunda rodada sai ``nao_encontrado``. A falha de um modal
        não interrompe o lote; o bloqueio do WAF, sim, e os modais seguintes
        saem ``bloqueio_anti_bot``, sem pedido (com ``retomada``, o bloqueio
        levanta ``ColetaParcialError``).

        Args:
            acordaos: O DataFrame do :meth:`cjsg` (colunas ``id_documento`` e
                ``modais``), uma lista de ``id_documento`` ou um só. O id fora
                da forma do portal (32 dígitos hexadecimais), como a célula
                vazia, sai numa linha ``entrada_invalida``, sem pedido.
            tipos: Os modais pedidos, entre ``"referencia_legislativa"``,
                ``"notas"`` e ``"thesaurus"`` (a indexação), em qualquer
                ordem. ``None``, o default, pede os três.
            retomada: Pasta da coleta retomável. Cada modal baixado vai para
                ela, e repetir a chamada com a mesma entrada e a mesma pasta
                baixa só os que faltam e os que falharam por motivo
                passageiro. Detalhes em ``docs/api-conventions.qmd``,
                "Resumable collection".

        Raises:
            ValidationError: Quando o DataFrame não tem a coluna
                ``id_documento``, ``acordaos`` não é DataFrame, id nem
                coleção (como um dicionário ou bytes), ou ``tipos`` é vazio
                ou tem um modal desconhecido.
            PastaRecusadaError: Quando a pasta de ``retomada`` é de outra
                coleta.
            ColetaParcialError: Com ``retomada``, quando o bloqueio do WAF
                encerra o lote; a pasta guarda os modais já baixados, e
                repetir a chamada pede os que faltam.

        Returns:
            Uma linha por acórdão e modal, na ordem da entrada e, em cada
                acórdão, na de referência legislativa, notas e indexação, com
                ``id_documento``, ``tipo``, ``texto`` (o modal sem HTML, um
                item por linha; ``None`` no vazio e na falha), ``html`` (o
                fragmento bruto), ``vazio`` e ``motivo_falha`` (``None`` no
                sucesso, ``nao_encontrado``, ``entrada_invalida``,
                ``resposta_inesperada``, ``bloqueio_anti_bot`` ou um motivo
                de rede de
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
        pedidos = modais.pedidos_de_modal(inp.acordaos, inp.tipos)
        baixado = baixar_com_retomada(
            inp,
            tribunal="STM",
            metodo="baixar_modais",
            unidade="item",
            identidade={"acordaos": impressao_dos_itens([a.id_documento, a.modais] for a in inp.acordaos)},
            baixar=lambda pasta: modais.baixar_modais(
                pedidos, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=pasta
            ),
        )
        # A pasta sem item gravado é a do lote sem pedido, e ``tabela_de_modais([], [])`` é a tabela vazia.
        tabela = tabela_da_retomada(
            baixado,
            lambda consultas: modais.tabela_de_modais(pedidos, consultas),
            tribunal="STM",
            metodo="baixar_modais",
        )
        modais.avisar_falhas_de_modais(tabela)
        return tabela

    def listar_processos(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Lista processos do STM e das Auditorias da Justiça Militar da União.

        Usa a aba "Processos" do portal, com a capa de cada processo, os
        assuntos, as partes, os representantes e os feitos relacionados.

        Args:
            pesquisa: Número do processo, completo ou parcial
                (``"7000374-06.2020.7.00.0000"``). ``None`` ou vazio lista os
                processos que os filtros selecionam; sem filtro, o portal
                inteiro (159.701 processos em 05/12/2026, 799 páginas).
            paginas: Páginas 1-based, de 200 processos cada; ``None`` baixa
                todas. Default ``None``.
            **kwargs: Filtros aceitos pelo schema
                :class:`InputListarProcessosSTM`, os da coluna "Filtrar por"
                do portal: opcionais (``None`` = sem filtro) e comparados com
                o valor exato que o portal exibe, em maiúsculas.

                * ``meio`` (Literal["ELETRÔNICO", "FÍSICO"] | None): Meio de
                  tramitação.
                * ``cjm`` (str | None): Circunscrição Judiciária Militar, pelo
                  nome inteiro (``"4ª CIRCUNSCRIÇÃO JUDICIÁRIA MILITAR -
                  MG"``).
                * ``orgao`` (str | None): Órgão (``"SUPERIOR TRIBUNAL
                  MILITAR"``, ``"AUDITORIA DA 10ª CJM"``), sem o ``" - UF"``
                  que a coluna ``orgao`` do resultado traz nas Auditorias.
                * ``conselho`` (str | None): Conselho de Justiça
                  (``"CONSELHO PERMANENTE DE JUSTIÇA - EXÉRCITO"``).
                * ``classe`` (str | None): Classe processual
                  (``"DESERÇÃO DE PRAÇA"``).
                * ``assunto`` (str | None): Assunto, como o portal o lista no
                  filtro.
                * ``situacao`` (str | None): Situação do processo
                  (``"ARQUIVADO"``).
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem valor inválido, como um
                ``meio`` fora das duas opções.
            ValueError: Quando a página devolvida não traz o contador de
                documentos nem o aviso de busca vazia, quando uma página
                dentro do total vem sem processos, quando a primeira de várias
                não vem cheia (200 processos) ou quando uma página repete
                processos de outra
                (:class:`~juscraper.core.exceptions.PaginaInesperadaError`,
                subclasse de ``ValueError``).
            BotChallengeBlockedError: Quando o WAF do portal recusa a
                requisição.

        Returns:
            Uma linha por processo, da autuação mais recente para a mais
                antiga, com os campos da capa (``processo``, ``classe``,
                ``orgao``, ``conselho``, ``relator``, ``relator_acordao``,
                ``revisor``, ``juiz``, ``situacao``, ``data_autuacao``, com a
                hora, ``data_crime``, ``decisao``, ``observacao``,
                ``autos_findos``, ``origem``, ``cidade_origem``,
                ``encarregado``, ``requerente`` e ``requerido``), ``meio``
                (``"ELETRÔNICO"`` ou ``"FÍSICO"``), ``titulo``, ``assunto``
                (lista dos assuntos, sem o número "1) " com que o portal
                abre cada um; lista vazia no processo sem assunto),
                ``partes`` (lista de dicionários com ``tipo``, ``nome`` e
                ``qualificacao``, o posto e a força do ícone do portal),
                ``representantes`` (lista de dicionários com ``tipo``,
                ``nome`` e ``partes``, os nomes de quem ele representa),
                ``feitos_relacionados`` (lista de dicionários com
                ``descricao`` e ``processo``, nos processos em papel),
                ``outros_campos`` (rótulo novo da capa, que não tem coluna:
                o rótulo e a lista dos valores; ``{}`` sem rótulo novo),
                ``id_processo`` (identificador das movimentações dos
                processos em papel) e ``url_processo`` (endereço dos
                eletrônicos no eproc). O mesmo número aparece em classes e
                órgãos diferentes: a chave de um processo é ``processo``,
                ``classe`` e ``orgao``. Busca sem resultados devolve o
                DataFrame vazio com as mesmas colunas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> df = stm.listar_processos("0000002-80.2014.7.10.0010")
            >>> df = stm.listar_processos(orgao="AUDITORIA DA 10ª CJM", meio="FÍSICO", retomada="stm_processos")

        See Also:
            :class:`InputListarProcessosSTM` — schema pydantic é a fonte da
            verdade dos filtros aceitos.
        """
        return self.listar_processos_parse(self.listar_processos_download(
            pesquisa=pesquisa,
            paginas=paginas,
            **kwargs,
        ))

    def listar_processos_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list[str] | str:
        """Baixa as páginas de resultados da busca de processos do STM.

        Aceita os mesmos parâmetros de :meth:`listar_processos`; veja lá a
        lista completa.

        Returns:
            O HTML de cada página, na ordem pedida; com ``retomada``, a pasta,
                que :meth:`listar_processos_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputListarProcessosSTM,
            "STMScraper.listar_processos_download()",
            pesquisa="" if pesquisa is None else pesquisa,
            paginas=paginas,
            kwargs=kwargs,
        )
        filtros = inp.model_dump(exclude={"pesquisa", "paginas", "retomada"})
        return baixar_com_retomada(
            inp,
            tribunal="STM",
            metodo="listar_processos",
            baixar=lambda retomada: processos_download_manager(
                inp.pesquisa.strip(),
                inp.paginas_normalizadas,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
                **filtros,
            ),
        )

    def listar_processos_parse(self, resultados_brutos: list[str] | PastaDeRetomada) -> pd.DataFrame:
        """Extrai os processos das páginas baixadas por :meth:`listar_processos_download`.

        Args:
            resultados_brutos: Lista devolvida por
                :meth:`listar_processos_download`, ou a pasta de
                ``retomada``, cujas tabelas são juntadas.

        Returns:
            O DataFrame descrito em :meth:`listar_processos`.

        Raises:
            BotChallengeBlockedError: Quando uma página é a "Request Rejected"
                do WAF.
        """
        return tabela_da_retomada(resultados_brutos, processos_parse_manager, tribunal="STM", metodo="listar_processos")

    def movimentacoes(self, id_processo: str | Iterable[str | None], **kwargs: Any) -> pd.DataFrame:
        """Movimentações dos processos físicos (em papel) do STM e das Auditorias.

        Pede o modal de movimentações de cada processo, um por vez, pelo
        ``id_processo`` que :meth:`listar_processos` traz nos processos em
        papel; os eletrônicos tramitam no eproc e não têm esse id.

        O portal responde vazio tanto ao processo sem movimentação quanto a
        uma falha passageira. Por isso o lote dá duas rodadas: a segunda,
        depois de uma pausa, pede de novo o que veio vazio ou falhou por motivo
        passageiro, e o que continua vazio sai com ``vazio=True``, num aviso
        à parte.

        Args:
            id_processo: Um id ou uma coleção deles, como a coluna
                ``id_processo`` de :meth:`listar_processos`. O id fora da forma
                do portal (32 dígitos hexadecimais), como a célula vazia de um
                processo eletrônico, sai numa linha ``entrada_invalida``, sem
                pedido.
            **kwargs: Parâmetros aceitos pelo schema
                :class:`InputMovimentacoesSTM`.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada processo vai para ela, e repetir a chamada
                  com os mesmos ids e a mesma pasta pede só os que faltam, os
                  que falharam por motivo passageiro e os que vieram vazios.
                  Detalhes em ``docs/api-conventions.qmd``, "Resumable
                  collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado, ou
                ``id_processo`` não é um id nem uma coleção, como a tabela
                inteira (passe a coluna), um dicionário ou bytes.
            ColetaParcialError: Com ``retomada``, quando o bloqueio do WAF
                encerra o lote; a pasta guarda os processos já consultados,
                e repetir a chamada pede os que faltam. Sem ``retomada``, o
                bloqueio sai como ``motivo_falha="bloqueio_anti_bot"`` nos
                processos seguintes.

        Returns:
            Uma linha por movimentação, com ``id_processo``, ``ordem`` (1 é a
                mais recente, a primeira do portal), ``data`` (com a hora),
                ``descricao``, ``complemento`` (o texto da movimentação, com
                as quebras de linha do portal), ``url_documento`` (o PDF
                anexado, quando há), ``vazio`` e ``motivo_falha``. O processo
                sem movimentação sai numa linha com ``vazio=True``; o que
                falhou, numa linha com ``motivo_falha``. As falhas saem também
                num ``UserWarning`` ao fim.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> processos = stm.listar_processos(orgao="AUDITORIA DA 10ª CJM", meio="FÍSICO")
            >>> movs = stm.movimentacoes(processos["id_processo"], retomada="stm_movs")

        See Also:
            :class:`InputMovimentacoesSTM` — schema pydantic é a fonte
            da verdade dos parâmetros aceitos.
        """
        return self.movimentacoes_parse(self.movimentacoes_download(id_processo, **kwargs))

    def movimentacoes_download(
        self, id_processo: str | Iterable[str | None], **kwargs: Any
    ) -> list[ConsultaDeMovimentacoes] | str:
        """Baixa o modal de movimentações de cada processo.

        Aceita os mesmos parâmetros de :meth:`movimentacoes`; veja lá
        a lista completa.

        Returns:
            Uma consulta por id, na ordem, com o fragmento do modal ou o
                motivo da falha; com ``retomada``, a pasta, que
                :meth:`movimentacoes_parse` lê.
        """
        inp = _validar(
            InputMovimentacoesSTM, "STMScraper.movimentacoes_download()", {"id_processo": id_processo, **kwargs}
        )
        return baixar_com_retomada(
            inp,
            tribunal="STM",
            metodo="movimentacoes",
            unidade="item",
            baixar=lambda retomada: movimentacoes_download_manager(
                inp.id_processo,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
            ),
        )

    def movimentacoes_parse(
        self, resultados_brutos: list[ConsultaDeMovimentacoes] | PastaDeRetomada
    ) -> pd.DataFrame:
        """Extrai as movimentações do que :meth:`movimentacoes_download` baixou.

        Args:
            resultados_brutos: Lista devolvida por
                :meth:`movimentacoes_download`, ou a pasta de
                ``retomada``, cujas tabelas são juntadas.

        Returns:
            O DataFrame descrito em :meth:`movimentacoes`.

        Raises:
            PaginaInesperadaError: Um fragmento fora da forma das
                movimentações.
        """
        return tabela_da_retomada(
            resultados_brutos, movimentacoes_parse_manager, tribunal="STM", metodo="movimentacoes",
        )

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
                ``outros_campos`` (as chaves do eproc sem coluna própria;
                ``{}`` sem chave nova). Busca sem resultados devolve o DataFrame vazio com as mesmas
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
        return tabela_da_retomada(resultados_brutos, sessoes_parse_manager, tribunal="STM", metodo="listar_sessoes")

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
                  com os mesmos ids e a mesma pasta pede só as que faltam, as
                  que falharam por motivo passageiro e as que vieram sem
                  pauta. Detalhes em ``docs/api-conventions.qmd``,
                  "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado, ou
                ``id_sessao`` não é um id nem uma coleção, como a tabela
                inteira (passe a coluna), um dicionário ou bytes.

        Returns:
            Uma linha por processo pautado, na ordem da pauta, com
                ``id_sessao``, ``ordem`` (a posição na pauta), ``processo``
                (CNJ com máscara), ``assunto`` (o assunto principal),
                ``sigilo`` (o nível de sigilo no eproc, 0 sem sigilo),
                ``sigla_orgao`` (a do órgão julgador, como em
                :meth:`listar_sessoes`), ``cod_status``, ``url_processo`` (a consulta
                pública do processo), ``url_acompanhar``, ``id_item``,
                ``id_processo_eproc``, ``outros_campos`` (as chaves do eproc
                sem coluna própria; ``{}`` sem chave nova) e
                ``motivo_falha``. A sessão cuja consulta falhou sai numa
                linha com ``motivo_falha``; as falhas saem também num
                ``UserWarning``. A sessão sem processo pautado é pedida de
                novo numa segunda rodada, depois de uma pausa, e,
                continuando assim, não sai linha e sai num aviso à parte.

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
        return tabela_da_retomada(resultados_brutos, pautas_parse_manager, tribunal="STM", metodo="pautas")
