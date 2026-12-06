"""Raspador do Superior Tribunal Militar (STM)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.download import gravar_arquivo
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.lote import DownloadEmLote, baixar_em_lote
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import DATE_CANONICAL, apply_input_pipeline_search

from .download import avisar_expressao_exata, cjsg_download_manager, conferir_bloqueio
from .inteiro_teor import endereco_e_nome, pdf_da_resposta, pdf_ja_baixado
from .parse import cjsg_parse_manager
from .schemas import InputBaixarInteirosTeoresSTM, InputCJSGSTM

logger = logging.getLogger("juscraper.stm")

COLUNA_CAMINHO_INTEIRO_TEOR = "caminho_inteiro_teor"
"""Coluna do caminho do PDF em :meth:`STMScraper.baixar_inteiros_teores`."""

_LOTE_INTEIRO_TEOR = DownloadEmLote(
    origem="cjsg",
    colunas=("url_inteiro_teor",),
    coluna_caminho=COLUNA_CAMINHO_INTEIRO_TEOR,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: _rotulo(getattr(linha, "processo", None), linha.url_inteiro_teor),
)


def _rotulo(processo: object, url_inteiro_teor: object) -> str:
    """O processo da linha, ou o endereço quando a célula do processo está vazia (``None``, ``NaN``)."""
    return str(processo if isinstance(processo, str) and processo else url_inteiro_teor)


class STMScraper(HTTPScraper):
    """Raspador do Superior Tribunal Militar.

    Usa a Consulta Judicial Unificada da Justiça Militar da União
    (``jurisprudencia.stm.jus.br``), na aba de jurisprudência, que reúne os
    acórdãos do STM (:meth:`cjsg`), com o PDF do inteiro teor de cada acórdão
    (:meth:`baixar_inteiro_teor` e :meth:`baixar_inteiros_teores`). A aba de
    processos do mesmo portal, que cobre também as Auditorias das
    Circunscrições Judiciárias Militares, não está implementada.

    O portal fica atrás de um WAF que recusa pedidos conforme o IP de origem
    (em 16/11/2026, recusou todos os de um IP de datacenter fora do Brasil);
    nesse caso a busca levanta
    :class:`~juscraper.core.exceptions.BotChallengeBlockedError`.

    Args:
        sleep_time: Segundos entre duas páginas de resultados e entre dois
            pedidos de inteiro teor (default 1).
        download_path: Pasta de downloads. ``None`` usa um diretório temporário.
        verbose: Nível de detalhe do log.
        politica: Ajustes dos perfis HTTP ``cjsg`` e ``inteiro_teor``, por campo de
            :class:`~juscraper.core.http.RequestPolicy`.
    """

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60),
        # Os PDFs digitalizados de ``www2`` passam de 10 MB, e o servidor leva de 1 a 3 s para começar a servi-los.
        # A conexão tem prazo curto: o host que não responde falha em 30 s, e não em 180 s por linha.
        "inteiro_teor": RequestPolicy(timeout=(30, 180)),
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

    def baixar_inteiro_teor(self, url_inteiro_teor: str, diretorio: str | None = None) -> str:
        """Baixa o PDF do inteiro teor de um acórdão do STM.

        Um pedido por acórdão, sem login e sem captcha, a ``sleep_time``
        segundos ou mais do pedido de inteiro teor anterior. Devolve o PDF como o
        tribunal o publica; a extração de texto fica com quem usa a
        biblioteca (os PDFs antigos, de ``www2``, são digitalizações).

        O PDF que já está no destino (o arquivo começa com ``%PDF-``) não é
        baixado de novo: o caminho volta sem pedido. O arquivo que não começa
        com ``%PDF-`` (vazio, uma página HTML, cortado antes do cabeçalho) é
        baixado outra vez; o PDF cortado no meio não é reconhecido, mas a
        gravação da biblioteca não o deixa (arquivo temporário renomeado).
        Vale também no lote, com ou sem ``retomada``.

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
        if pdf_ja_baixado(destino):
            return str(destino)
        with self._intervalo_inteiro_teor.pedido(self.sleep_time):
            resposta = self._request_with_retry("GET", url, perfil="inteiro_teor", on_response=conferir_bloqueio)
        return str(gravar_arquivo(pdf_da_resposta(resposta, url), destino))

    def baixar_inteiros_teores(
        self, cjsg: pd.DataFrame, diretorio: str | None = None, *, retomada: str | Path | None = None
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
        return baixar_em_lote(
            cjsg,
            lambda linha: self.baixar_inteiro_teor(linha.url_inteiro_teor, diretorio),
            _LOTE_INTEIRO_TEOR,
            "STMScraper.baixar_inteiros_teores",
            inp=None if retomada is None else InputBaixarInteirosTeoresSTM(
                cjsg=cjsg, diretorio=diretorio, retomada=retomada
            ),
            tribunal="STM",
        )
