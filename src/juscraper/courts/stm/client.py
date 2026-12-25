"""Raspador do Superior Tribunal Militar (STM)."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, ClassVar, TypeVar

from pydantic import BaseModel, ValidationError

from juscraper.common.datas import DATE_CANONICAL
from juscraper.common.sob_demanda import np, pd
from juscraper.core.base import PastaDeDownloadMixin, rotulo_do_metodo_chamado
from juscraper.core.download import COLUNA_CAMINHO_INTEIRO_TEOR, baixar_arquivo
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.lote import DownloadEmLote, baixar_em_lote, rotulo_da_linha
from juscraper.utils.pagination import (
    Chamada,
    PastaDeRetomada,
    baixar_com_retomada,
    impressao_dos_itens,
    tabela_da_retomada,
)
from juscraper.utils.params import apply_input_pipeline_search, normalize_paginas, raise_on_extra_kwargs

from ...utils.pagination.retomada import OpcoesDaPasta
from . import modais
from .download import RESULTS_PER_PAGE, avisar_expressao_exata, cjsg_download_manager, conferir_bloqueio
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
from .sessoes_download import RESULTADOS_POR_PAGINA, pautas_download_manager, sessoes_download_manager

logger = logging.getLogger("juscraper.stm")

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


class STMScraper(PastaDeDownloadMixin, HTTPScraper):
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
        politica: Ajustes dos perfis HTTP ``cjsg``, ``modais``, ``processos``, ``movimentacoes``,
            ``inteiro_teor`` e ``sessoes``, por campo de
            :class:`~juscraper.core.http.RequestPolicy`.
    """

    INPUT_CJSG: type[InputCJSGSTM] = InputCJSGSTM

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
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador; os argumentos estão na docstring da classe."""
        super().__init__("STM", sleep_time=sleep_time, politica=politica)
        self.set_download_path(download_path)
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
            pesquisa: Termo de busca, com os operadores do portal: ``E``
                (padrão entre palavras), ``OU``, ``NÃO``, aspas para expressão
                exata e os curingas ``*`` e ``?``.
            paginas: Páginas 1-based, de 200 documentos; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGSTM) de :class:`InputCJSGSTM`.
                Os de "Filtrar por" (``classe``, ``relator``, ``relator_acordao``,
                ``revisor`` e ``assunto``) casam com o valor exato que o portal
                exibe, em maiúsculas.

        Com filtro de data, a busca vai pela pesquisa avançada, a única que
        filtra por intervalo: ela procura ``pesquisa`` como expressão exata no
        campo de ``buscar_em``, sem operadores nem curingas, e aceita
        ``pesquisa=""``. O termo com mais de uma palavra ou com curinga fora de
        aspas emite ``UserWarning``, e o lado que falta do intervalo vira
        01/01/1990 ou hoje, também com aviso.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Data inválida ou início depois do fim; com filtro de data,
                ``pesquisa`` com aspas no meio ou barra invertida; em
                ``buscar_em="numero"``, algo além do número; página sem o
                contador nem o aviso de busca vazia, ou vazia dentro do total
                (:class:`~juscraper.core.exceptions.PaginaInesperadaError`).
            BotChallengeBlockedError: O WAF do portal recusou a requisição.

        Returns:
            Uma linha por documento, do julgamento mais recente ao mais antigo.
                ``processo``, ``classe``, ``relator`` e ``data_julgamento`` vêm em
                todo documento; as demais colunas ficam vazias quando o portal não
                as publica. ``url_inteiro_teor`` vai para :meth:`baixar_inteiro_teor`, e
                ``modais`` lista os modais do acórdão, que :meth:`baixar_modais`
                baixa. Busca sem resultados devolve o DataFrame vazio com as
                mesmas colunas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> df = stm.cjsg("deserção", paginas=1)
            >>> df = stm.cjsg("deserção", data_julgamento_inicio="01/03/2025", data_julgamento_fim="31/03/2025")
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
        """Baixa as páginas da busca de jurisprudência, com os argumentos de :meth:`cjsg`.

        Returns:
            O HTML de cada página, na ordem pedida; com ``retomada``, a pasta,
                que :meth:`cjsg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            self.INPUT_CJSG,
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
            opcoes=OpcoesDaPasta(identidade={"tamanho_pagina": RESULTS_PER_PAGE}),
        )

    def cjsg_parse(self, resultados_brutos: list[str] | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjsg_download`.

        Args:
            resultados_brutos: Lista de :meth:`cjsg_download`, ou a pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`cjsg`.

        Raises:
            BotChallengeBlockedError: Página com a recusa ("Request Rejected") do WAF.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager, tribunal="STM", metodo="cjsg")

    def baixar_inteiro_teor(self, url_inteiro_teor: str, diretorio: str | Path | None = None) -> str:
        """Baixa o PDF do inteiro teor de um acórdão do STM, como o tribunal o publica.

        Um pedido por acórdão, a ``sleep_time`` segundos ou mais do anterior. O
        PDF que já está no destino volta sem pedido. Os PDFs antigos, de
        ``www2``, são digitalizações.

        Args:
            url_inteiro_teor: A coluna ``url_inteiro_teor`` do :meth:`cjsg`: o
                visualizador do eproc, nos acórdãos recentes, ou o PDF em
                ``www2.stm.jus.br``, nos antigos.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                PDF vai para ``<diretorio>/inteiro_teor/<nome>.pdf``, com o
                ``uuid`` do eproc ou, em ``www2``, ano, classe e arquivo
                (``2015_50_10022722``).

        Raises:
            EnderecoInvalidoError: Endereço fora desses formatos, como a célula
                vazia; antes do pedido. Subclasse de ``ValueError``.
            InteiroTeorIndisponivelError: O portal respondeu sem PDF; nada é gravado.
            requests.HTTPError: Erro que não se resolve pedindo de novo, como o 404.
            RetryExhaustedError: Status passageiro (429, 503) depois de todas as
                tentativas; vale pedir mais tarde.
            BotChallengeBlockedError: O WAF do portal recusou a requisição.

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

        return baixar_arquivo(destino, pedir)

    def baixar_inteiros_teores(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o PDF do inteiro teor de cada linha do cjsg; ver :meth:`baixar_inteiro_teor`.

        Um pedido por linha, na ordem da tabela; a linha cujo PDF já está em
        ``diretorio`` não faz pedido, e a falha de uma linha não interrompe o lote.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com a coluna ``url_inteiro_teor``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: cada linha vai para ela assim
                que baixada, e repetir a chamada pede só as que faltam, que
                falharam por motivo passageiro ou cujo PDF não está mais no
                caminho gravado.

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.

        Returns:
            As linhas da entrada com ``caminho_inteiro_teor`` (``None`` na
                falha) e ``motivo_falha``: ``entrada_invalida``, ``nao_pdf`` ou um
                motivo de rede de :data:`~juscraper.core.failures.MOTIVOS_FALHA`,
                num ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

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
            Chamada("STM", "STMScraper.baixar_inteiros_teores"),
            inp=inp,
        )

    def baixar_modais(
        self,
        acordaos: pd.DataFrame | str | Iterable[str],
        tipos: list[TipoModal] | None = None,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Baixa os modais de cada acórdão: referência legislativa, notas e indexação (tesauro).

        Um pedido por modal, com ``sleep_time`` entre eles. Com o DataFrame do
        :meth:`cjsg`, só os modais da coluna ``modais``; com ids, todos os
        ``tipos``, e os que o acórdão não tem saem ``nao_encontrado``. A
        resposta sem texto é pedida de novo numa segunda rodada; o modal que
        continua só com espaços ou tags sai com ``vazio=True``, num aviso à
        parte, e o que continua sem corpo, ``nao_encontrado``. O bloqueio
        do WAF encerra o lote, e os modais seguintes saem ``bloqueio_anti_bot``.

        Args:
            acordaos: O DataFrame do :meth:`cjsg`, uma lista de ``id_documento``
                ou um só. O id fora da forma do portal (32 dígitos
                hexadecimais) sai ``entrada_invalida``, sem pedido.
            tipos: Modais pedidos, entre ``"referencia_legislativa"``,
                ``"notas"`` e ``"thesaurus"``; ``None`` pede os três.
            retomada: Pasta da coleta retomável: repetir a chamada com a mesma
                entrada pede só os modais que faltam ou que falharam por motivo
                passageiro.

        Raises:
            ValidationError: DataFrame sem ``id_documento``, ``acordaos`` que não
                é DataFrame, id nem coleção, ou ``tipos`` vazio ou desconhecido.
            PastaRecusadaError: Pasta de ``retomada`` de outra coleta.
            ColetaParcialError: Com ``retomada``, bloqueio do WAF; repetir a
                chamada pede os modais que faltam.

        Returns:
            Uma linha por acórdão e modal (``tipo``), na ordem da entrada, com
                ``id_documento`` como veio, ``texto`` (sem HTML, um item por linha),
                ``html`` (o fragmento bruto), ``vazio`` (``None`` na falha) e
                ``motivo_falha``: ``nao_encontrado``, ``entrada_invalida``,
                ``resposta_inesperada``, ``bloqueio_anti_bot`` ou um motivo de rede
                de :data:`~juscraper.core.failures.MOTIVOS_FALHA`. As falhas saem
                num ``UserWarning`` ao fim.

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
            opcoes=OpcoesDaPasta(
                unidade="item",
                identidade={"acordaos": impressao_dos_itens([a.id_documento, a.modais] for a in inp.acordaos)},
            ),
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
        """Lista processos do STM e das Auditorias da Justiça Militar da União, na aba "Processos" do portal.

        Args:
            pesquisa: Número do processo, completo ou parcial. Vazio lista o que
                os filtros selecionam; sem filtro, o portal inteiro (159.701
                processos em 05/12/2026).
            paginas: Páginas 1-based, de 200 processos; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputListarProcessosSTM) de :class:`InputListarProcessosSTM`.
                São os de "Filtrar por" e casam com o valor exato que o portal
                exibe, em maiúsculas.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página sem o contador nem o aviso de busca vazia, vazia
                dentro do total, incompleta ou repetida
                (:class:`~juscraper.core.exceptions.PaginaInesperadaError`).
            BotChallengeBlockedError: O WAF do portal recusou a requisição.

        Returns:
            Uma linha por processo, da autuação mais recente à mais antiga, com a
                capa, ``assunto``, ``partes``, ``representantes`` e
                ``feitos_relacionados`` em listas, e o rótulo novo da capa em
                ``outros_campos``. ``processo``, ``classe``, ``orgao``, ``meio`` e
                ``situacao`` vêm em todo processo; o resto da capa, só quando o
                portal o publica (``relator`` e ``revisor`` nos do STM, ``juiz`` e
                ``conselho`` nos das Auditorias, ``data_autuacao`` (``date``) e
                ``data_hora_autuacao`` (``datetime``) nos eletrônicos e em parte
                dos em papel). ``id_processo`` (processos em papel) vai para
                :meth:`movimentacoes`. O mesmo número aparece em classes e
                órgãos diferentes: a chave é ``processo``, ``classe`` e ``orgao``. Busca
                sem resultados devolve o DataFrame vazio com as mesmas colunas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> df = stm.listar_processos("0000002-80.2014.7.10.0010")
            >>> df = stm.listar_processos(orgao="AUDITORIA DA 10ª CJM", meio="FÍSICO", retomada="stm_processos")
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
        """Baixa as páginas da busca de processos, com os argumentos de :meth:`listar_processos`.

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
        """Lê as páginas de :meth:`listar_processos_download`.

        Args:
            resultados_brutos: Lista de :meth:`listar_processos_download`, ou a
                pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`listar_processos`.

        Raises:
            BotChallengeBlockedError: Página com a recusa do WAF.
        """
        return tabela_da_retomada(resultados_brutos, processos_parse_manager, tribunal="STM", metodo="listar_processos")

    def movimentacoes(self, id_processo: str | Iterable[str | None], **kwargs: Any) -> pd.DataFrame:
        """Movimentações dos processos em papel do STM e das Auditorias, uma consulta por processo.

        O portal responde vazio ao processo sem movimentação e à falha
        passageira. Por isso o lote dá uma segunda rodada, depois de uma pausa,
        com o que veio vazio ou falhou por motivo passageiro; o que continua
        vazio vai para um aviso à parte. O bloqueio do WAF encerra o lote, e os
        processos seguintes saem ``bloqueio_anti_bot``.

        Args:
            id_processo: Um id ou uma coleção deles, como a coluna
                ``id_processo`` de :meth:`listar_processos`; os eletrônicos não
                o têm. O id fora da forma do portal (32 dígitos hexadecimais)
                sai ``entrada_invalida``, sem pedido.
            **kwargs: [Filtros](../filtros.md#InputMovimentacoesSTM) de :class:`InputMovimentacoesSTM`.

        Raises:
            TypeError: Argumento desconhecido, ou ``id_processo`` que não é id
                nem coleção (a tabela inteira, um dicionário, bytes).
            ColetaParcialError: Com ``retomada``, bloqueio do WAF; repetir a
                chamada pede os processos que faltam.

        Returns:
            Uma linha por movimentação; ``ordem`` 1 é a mais recente,
                ``complemento`` traz as quebras de linha do portal, e
                ``url_documento``, o PDF anexado à movimentação, quando há. O
                processo sem movimentação sai numa linha com ``vazio=True``, e o
                que falhou, com ``motivo_falha``, num ``UserWarning`` ao fim; nessas
                linhas, ``ordem``, ``data`` e ``data_hora`` saem nulos. ``data``
                sai em ``date``, e ``data_hora``, em ``datetime``, com a hora.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> processos = stm.listar_processos(orgao="AUDITORIA DA 10ª CJM", meio="FÍSICO")
            >>> movs = stm.movimentacoes(processos["id_processo"], retomada="stm_movs")
        """
        return self.movimentacoes_parse(self.movimentacoes_download(id_processo, **kwargs))

    def movimentacoes_download(
        self, id_processo: str | Iterable[str | None], **kwargs: Any
    ) -> list[ConsultaDeMovimentacoes] | str:
        """Baixa o modal de movimentações de cada processo, com os argumentos de :meth:`movimentacoes`.

        Returns:
            Uma consulta por id, na ordem, com o fragmento ou o motivo da falha;
                com ``retomada``, a pasta, que :meth:`movimentacoes_parse` lê.
        """
        inp = _validar(
            InputMovimentacoesSTM, "STMScraper.movimentacoes_download()", {"id_processo": id_processo, **kwargs}
        )
        return baixar_com_retomada(
            inp,
            tribunal="STM",
            metodo="movimentacoes",
            opcoes=OpcoesDaPasta(unidade="item"),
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
        """Lê o que :meth:`movimentacoes_download` baixou.

        Args:
            resultados_brutos: Lista de :meth:`movimentacoes_download`, ou a
                pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`movimentacoes`.

        Raises:
            PaginaInesperadaError: Fragmento fora da forma das movimentações.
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

        A consulta começa em agosto de 2022 (a migração do STM para o eproc) e
        traz também as sessões marcadas. Os processos de cada sessão vêm de
        :meth:`pautas`.

        Args:
            paginas: Páginas 1-based, de 1.000 sessões; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputListarSessoesSTM) de :class:`InputListarSessoesSTM`.
                As datas recortam a data da sessão, e o lado que falta fica aberto
                (sem data, todas as sessões).

        Raises:
            TypeError: Filtro desconhecido.
            ValueError: Data inválida ou início depois do fim; resposta que não é
                a lista do eproc, ou página vazia dentro do total ou repetida
                (:class:`~juscraper.core.exceptions.PaginaInesperadaError`).

        Returns:
            Uma linha por sessão; ``id_sessao`` vai para :meth:`pautas`,
                ``hora_inicio`` é nula na sessão que não começou, ``url_pauta`` e
                ``url_ata`` são os relatórios do eproc, nulos quando ele não os
                publica, e as chaves do eproc sem coluna própria vão para
                ``outros_campos``. Busca sem resultados devolve o DataFrame vazio com as mesmas colunas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> sessoes = stm.listar_sessoes(data_julgamento_inicio="01/01/2025", data_julgamento_fim="31/12/2025")
        """
        return self.listar_sessoes_parse(self.listar_sessoes_download(paginas=paginas, **kwargs))

    def listar_sessoes_download(
        self,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list[dict[str, Any]] | str:
        """Baixa as páginas da lista de sessões, com os argumentos de :meth:`listar_sessoes`.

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
            opcoes=OpcoesDaPasta(identidade={"tamanho_pagina": RESULTADOS_POR_PAGINA}),
        )

    def listar_sessoes_parse(self, resultados_brutos: list[dict[str, Any]] | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`listar_sessoes_download`.

        Args:
            resultados_brutos: Lista de :meth:`listar_sessoes_download`, ou a
                pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`listar_sessoes`.

        Raises:
            PaginaInesperadaError: Página que não é a lista do eproc.
        """
        return tabela_da_retomada(resultados_brutos, sessoes_parse_manager, tribunal="STM", metodo="listar_sessoes")

    def pautas(self, id_sessao: str | Iterable[str | None], **kwargs: Any) -> pd.DataFrame:
        """Processos pautados nas sessões de julgamento do STM, no eproc de 2º grau.

        Pede a pauta de cada sessão e confere que veio o total que o eproc
        anuncia, sem repetição. A sessão sem processo pautado é pedida de novo
        numa segunda rodada; continuando assim, não sai linha, e ela vai para um
        aviso à parte (o eproc responde igual ao id que não conhece).

        Args:
            id_sessao: Um id ou uma coleção deles, como a coluna ``id_sessao``
                de :meth:`listar_sessoes`. O id fora da forma do eproc (30
                dígitos) sai ``entrada_invalida``, sem pedido.
            **kwargs: [Filtros](../filtros.md#InputPautasSTM) de :class:`InputPautasSTM`.

        Raises:
            TypeError: Argumento desconhecido, ou ``id_sessao`` que não é id nem
                coleção (a tabela inteira, um dicionário, bytes).

        Returns:
            Uma linha por processo pautado, na ordem da pauta (``ordem`` é a
                posição); ``processo`` sai no formato CNJ com máscara, e ``sigilo``
                é o nível de sigilo no eproc (0 sem sigilo). A sessão cuja consulta
                falhou sai numa linha com ``motivo_falha`` e os demais campos nulos,
                num ``UserWarning``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stm = jus.scraper("stm")
            >>> sessoes = stm.listar_sessoes(data_julgamento_inicio="01/03/2025", data_julgamento_fim="31/03/2025")
            >>> pautas = stm.pautas(sessoes["id_sessao"], retomada="stm_pautas")
        """
        return self.pautas_parse(self.pautas_download(id_sessao, **kwargs))

    def pautas_download(self, id_sessao: str | Iterable[str | None], **kwargs: Any) -> list[ConsultaDePauta] | str:
        """Baixa a pauta de cada sessão, com os argumentos de :meth:`pautas`.

        Returns:
            Uma consulta por id, na ordem, com as páginas da pauta ou o motivo da
                falha; com ``retomada``, a pasta, que :meth:`pautas_parse` lê.
        """
        inp = _validar(InputPautasSTM, "STMScraper.pautas_download()", {"id_sessao": id_sessao, **kwargs})
        return baixar_com_retomada(
            inp,
            tribunal="STM",
            metodo="pautas",
            opcoes=OpcoesDaPasta(unidade="item"),
            baixar=lambda retomada: pautas_download_manager(
                inp.id_sessao,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
            ),
        )

    def pautas_parse(self, resultados_brutos: list[ConsultaDePauta] | PastaDeRetomada) -> pd.DataFrame:
        """Lê o que :meth:`pautas_download` baixou.

        Args:
            resultados_brutos: Lista de :meth:`pautas_download`, ou a pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`pautas`.

        Raises:
            PaginaInesperadaError: Página que não é a lista do eproc.
        """
        return tabela_da_retomada(resultados_brutos, pautas_parse_manager, tribunal="STM", metodo="pautas")
