"""Scraper for the Tribunal de Justica de Pernambuco (TJPE)."""


import functools
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .._trf.schemas import InputCpopgTRF
from .consulta_publica import TJPEConsultaPublicaScraper
from .download import cjsg_download_dos_meios
from .parse import cjsg_parse
from .schemas import InputCJSGTJPE, TipoDecisao


class TJPEScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça de Pernambuco."""

    BASE_URL = "https://www.tjpe.jus.br/consultajurisprudenciaweb"
    #: Schema do ``cpopg``, o mesmo da família PJe ConsultaPública dos TRFs.
    INPUT_CPOPG = InputCpopgTRF

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30),
        "cpopg": TJPEConsultaPublicaScraper.perfis_http["cpopg"],
    }

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
        max_renovacoes_falhas_seguidas: int | np.integer | None = 2,
    ) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa entre requisições, em segundos, no ``cjsg`` e no
                ``cpopg``.
            download_path: Diretório das peças do ``cpopg`` quando
                ``diretorio`` é omitido. Default ``None`` (diretório
                temporário).
            politica: Ajustes dos perfis HTTP ``cjsg`` e ``cpopg``.
            max_renovacoes_falhas_seguidas: No ``cpopg``, renovações seguidas
                da sessão do PJe que voltam expiradas e encerram o lote
                (default 2; ``None`` não encerra). Ver
                :class:`juscraper.courts._trf.base.TRFConsultaScraper`.

        Raises:
            TypeError: ``max_renovacoes_falhas_seguidas`` não é ``int`` nem ``None``.
            ValueError: ``max_renovacoes_falhas_seguidas`` menor que 1.
        """
        # Criada antes do ``super().__init__``, que já grava ``sleep_time`` e a
        # pasta de download nas propriedades abaixo. Sessão própria: o cjsg roda
        # em outro host, sem WAF, e não precisa dos cabeçalhos de navegador do PJe.
        self._consulta_publica = TJPEConsultaPublicaScraper(
            sleep_time=sleep_time,
            politica={"cpopg": dict(politica["cpopg"])} if politica and "cpopg" in politica else None,
            max_renovacoes_falhas_seguidas=max_renovacoes_falhas_seguidas,
        )
        super().__init__("TJPE", sleep_time=sleep_time, download_path=download_path, politica=politica)

    # ``sleep_time`` e a pasta de download ficam só na consulta pública: mudados
    # depois da construção (``tjpe.sleep_time = 0``, ``set_download_path``),
    # valem no cjsg e no cpopg, como num raspador sem delegação.
    @property
    def sleep_time(self) -> float:
        """Pausa entre requisições, em segundos, no ``cjsg`` e no ``cpopg``."""
        return self._consulta_publica.sleep_time

    @sleep_time.setter
    def sleep_time(self, valor: float) -> None:
        self._consulta_publica.sleep_time = valor

    @property
    def download_path(self) -> str:
        """Pasta das peças do ``cpopg`` quando ``diretorio`` é omitido, criada no primeiro uso se não foi dada."""
        return self._consulta_publica.download_path

    @download_path.setter
    def download_path(self, path: str) -> None:
        self._consulta_publica.download_path = path

    def set_download_path(self, path: str | None) -> None:
        """Define a pasta das peças do ``cpopg``.

        Args:
            path: Pasta onde o ``cpopg`` grava as peças quando ``diretorio`` é
                omitido; com ``None``, uma pasta temporária é criada no
                primeiro uso.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpe = jus.scraper("tjpe")
            >>> tjpe.set_download_path("dados/tjpe")
        """
        self._consulta_publica.set_download_path(path)

    def cpopg_download(self, id_cnj: str | list[str], **kwargs: Any) -> list[str | None] | str:
        """Baixa o HTML do detalhe de cada ``id_cnj`` na consulta pública do PJe do TJPE.

        Delega a :meth:`juscraper.courts._trf.base.TRFConsultaScraper.cpopg_download`,
        na mesma sessão de :meth:`cpopg`, inclusive o cookie do AWS WAF obtido
        quando o desafio aparece. Não baixa as peças: ``download_pecas=True``
        ou um ``diretorio`` levantam ``TypeError``; para elas, usar
        :meth:`cpopg` com ``download_pecas=True``.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            **kwargs: Só ``retomada``, como em :meth:`cpopg`:
                ``download_pecas=True``, ``diretorio`` ou nome desconhecido
                levantam ``TypeError``.

        Returns:
            Lista na ordem da entrada, com o HTML do detalhe de cada CNJ.
                ``None`` indica processo que a consulta pública não devolveu:
                segredo de justiça, CNJ inexistente ou falha da requisição.
                Falhas individuais não interrompem o lote; um bloqueio do WAF
                encerra o lote, e o CNJ bloqueado e os seguintes saem ``None``.
                As falhas entram num único ``UserWarning`` ao fim;
                :meth:`cpopg` traz o motivo de cada uma em ``motivo_falha``.
                Com ``retomada``, a pasta, com a linha de :meth:`cpopg` de
                cada CNJ, que :meth:`cpopg_parse` lê.

        Raises:
            TypeError: Kwarg desconhecido, ``download_pecas=True`` ou ``diretorio``.
            ValidationError: CNJ em formato inválido.
            ExtraAusenteError: O WAF desafiou e o Playwright não está instalado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpe = jus.scraper("tjpe")
            >>> cnjs = ["0000000-00.0000.8.17.0000"]
            >>> htmls = tjpe.cpopg_download(cnjs)
            >>> df = tjpe.cpopg_parse(htmls, cnjs)

        See Also:
            :class:`InputCpopgTRF` — schema pydantic e a fonte da verdade dos
            parâmetros aceitos.
        """
        return self._consulta_publica.cpopg_download(id_cnj, **kwargs)

    def cpopg_parse(
        self, htmls: list[str | None] | PastaDeRetomada, id_cnj_list: list[str] | None = None
    ) -> pd.DataFrame:
        """Parseia os HTMLs de :meth:`cpopg_download` em DataFrame, uma linha por processo.

        Delega a :meth:`juscraper.courts._trf.base.TRFConsultaScraper.cpopg_parse`,
        o parser da família PJe; não faz requisição.

        Args:
            htmls: HTMLs do detalhe, como
                :meth:`cpopg_download` devolve, ou a pasta de ``retomada``.
            id_cnj_list: CNJs na mesma ordem de ``htmls``; obrigatório com a
                lista, dispensado com a pasta.

        Returns:
            Uma linha por CNJ, com as colunas do detalhe de :meth:`cpopg`,
                exceto ``motivo_falha``: um ``None`` de :meth:`cpopg_download`
                pode ser processo ausente ou requisição que falhou, e só
                :meth:`cpopg` sabe qual. A linha de um ``None`` traz só
                ``id_cnj``; um HTML que o parser recusa também, com
                ``UserWarning``, e o lote continua. A pasta de ``retomada``
                sai como em :meth:`cpopg`, com ``motivo_falha``.

        Raises:
            TypeError: Lista sem ``id_cnj_list``.
            ValueError: ``htmls`` e ``id_cnj_list`` com tamanhos diferentes.
        """
        return self._consulta_publica.cpopg_parse(htmls, id_cnj_list)

    def cpopg(
        self,
        id_cnj: str | list[str],
        *,
        download_pecas: bool = False,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Consulta processos de 1º grau na consulta pública do PJe do TJPE.

        Delega a :class:`TJPEConsultaPublicaScraper`, que reaproveita o fluxo
        dos TRFs (:meth:`juscraper.courts._trf.base.TRFConsultaScraper.cpopg`).
        Processo sob segredo de justiça não aparece na consulta pública e sai
        como linha só com ``id_cnj`` preenchido, igual a processo inexistente.

        O site fica atrás de um AWS WAF que desafia de forma intermitente.
        Quando o desafio aparece, o cookie ``aws-waf-token`` é obtido com o
        Playwright (extra ``juscraper[navegador]``, seguido de
        ``playwright install chromium``); sem desafio, nada disso é preciso.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            download_pecas: Se ``True``, baixa também as peças públicas
                (HTML do visualizador do PJe). Default ``False``.
            diretorio: Onde gravar as peças, em
                ``<diretorio>/<cnj>/<id>.html``. Default ``None``: usa o
                ``download_path`` do construtor ou, sem ele, um diretório
                temporário. Só tem efeito com ``download_pecas=True``.
            **kwargs: Só o argumento abaixo; nome desconhecido levanta
                ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada CNJ vai para ela assim que consultado, e
                  repetir a chamada com os mesmos CNJs e a mesma pasta
                  consulta só os que faltam ou que falharam por motivo
                  passageiro; a tabela devolvida é a da pasta. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Returns:
            Uma linha por CNJ. Colunas: ``id_cnj``, ``processo``,
                ``classe``, ``assunto``, ``data_distribuicao``,
                ``orgao_julgador``, ``jurisdicao``, ``endereco_orgao``,
                ``polo_ativo``, ``polo_passivo``, ``movimentacoes``,
                ``documentos`` e ``motivo_falha``; com ``download_pecas=True``,
                também ``pecas`` e ``pecas_falhas``. ``motivo_falha`` e
                ``pecas_falhas`` seguem a regra de
                :meth:`juscraper.courts._trf.base.TRFConsultaScraper.cpopg`.
                Quando o WAF desafia de novo logo após a renovação do cookie,
                ou o cookie não pôde ser obtido (Chromium do Playwright
                ausente, cookie não emitido no prazo), o lote para ali: as
                linhas anteriores são preservadas, e a bloqueada e as seguintes
                saem com ``motivo_falha`` igual a ``bloqueio_anti_bot``, com um
                :class:`~juscraper.core.exceptions.BloqueioAntiBotWarning`
                (subclasse de ``UserWarning``). Com ``download_pecas=True``, as
                peças de cada processo vêm logo depois do seu detalhe, e os
                processos anteriores ao bloqueio ficam com as peças.

        Raises:
            TypeError: Kwarg desconhecido.
            ExtraAusenteError: O WAF desafiou e o Playwright não está instalado,
                inclusive durante o download das peças.

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``. A
            consulta segue, sem as peças.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpe = jus.scraper("tjpe")
            >>> df = tjpe.cpopg("0000000-00.0000.8.17.0000")

        See Also:
            :class:`InputCpopgTRF` — schema pydantic e a fonte da verdade dos
            parâmetros aceitos.
        """
        return self._consulta_publica.cpopg(
            id_cnj, download_pecas=download_pecas, diretorio=diretorio, **kwargs
        )

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJPE.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2 grau não implementada para TJPE.")

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        relator: str | None = None,
        classe: str | None = None,
        assunto: str | None = None,
        meio_tramitacao: str | None = None,
        tipo_decisao: TipoDecisao = "acordaos",
        *,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas brutas do cjsg do TJPE.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa. Levanta e avisa nos mesmos casos. Sem
        ``meio_tramitacao``, faz a busca dos processos físicos e depois a dos
        eletrônicos, com ``paginas`` valendo para cada uma, como em
        :meth:`cjsg`.

        Returns:
            Lista de strings HTML brutas, uma por página: sem
                ``meio_tramitacao``, as páginas dos físicos e depois as dos
                eletrônicos. Com ``retomada``, a pasta, que :meth:`cjsg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJPE,
            "TJPEScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            relator=relator,
            classe=classe,
            assunto=assunto,
            meio_tramitacao=meio_tramitacao,
            tipo_decisao=tipo_decisao,
            auto_chunk=auto_chunk,
        )
        return baixar_com_retomada(
            inp,
            tribunal="TJPE",
            metodo="cjsg",
            baixar=lambda retomada: cjsg_download_dos_meios(
                inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=retomada
            ),
        )

    def cjsg_parse(self, raw_pages: list | PastaDeRetomada, tipo_decisao: TipoDecisao = "acordaos") -> pd.DataFrame:
        """Parseia as páginas brutas de :meth:`cjsg_download` em DataFrame.

        Args:
            raw_pages: Lista devolvida por :meth:`cjsg_download`, ou a pasta
                de ``retomada``, cujas tabelas são juntadas.
            tipo_decisao: O pedido em :meth:`cjsg_download`. A página sem
                resultado não diz o tipo, e a busca vazia traz as colunas da
                busca com resultados desse tipo (em ``"todos"``, as dos dois).

        Returns:
            Uma linha por decisão, com as colunas descritas em :meth:`cjsg`.

        Raises:
            BuscaRecusadaError: Quando uma página é o formulário com a
                mensagem de validação do portal, como em :meth:`cjsg`.
        """
        return tabela_da_retomada(
            raw_pages, functools.partial(cjsg_parse, tipo_decisao=tipo_decisao), tribunal="TJPE", metodo="cjsg",
        )

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        relator: str | None = None,
        classe: str | None = None,
        assunto: str | None = None,
        meio_tramitacao: str | None = None,
        tipo_decisao: TipoDecisao = "acordaos",
        *,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPE.

        Wrapper trivial (``download → parse``) sobre :meth:`cjsg_download`.
        O backend e JSF/RichFaces: o fluxo carrega o ``ViewState`` da
        ``consulta.xhtml`` e propaga entre requests; a paginação usa
        AJAX RichFaces em ``resultado.xhtml`` retornando XML envolto em
        ``<![CDATA[HTML]]>``.

        Args:
            pesquisa: Termo de busca livre (ementa).
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. O portal entrega no máximo 1000
                documentos por busca (200 páginas de 5), somados acórdãos e
                monocráticas: a página além da 200 levanta ``ValueError``
                antes de qualquer requisição, e ``None`` numa busca que chega
                a esse teto divide a busca por data de julgamento (ver
                ``auto_chunk``).
            data_julgamento_inicio: Data inicial de julgamento
                (``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``,
                :class:`datetime.date` ou :class:`datetime.datetime`).
            data_julgamento_fim: Data final de julgamento (mesmos
                formatos de ``data_julgamento_inicio``).
            relator: Nome do relator (deve bater exatamente com o valor
                do dropdown do formulário; fora dele, ``BuscaRecusadaError``).
            classe: Código CNJ da classe, como no dropdown do formulário.
            assunto: Código CNJ do assunto, como no dropdown do formulário.
            meio_tramitacao: ``"FISICO"`` ou ``"ELETRONICO"``, que faz uma
                busca só; sozinho, não basta como critério. Sem ele (ou em
                branco), o raspador faz duas buscas, a dos processos físicos e depois a
                dos eletrônicos, e junta as linhas; a coluna
                ``meio_tramitacao`` diz de qual veio cada uma. A opção "Ambos"
                do portal não serve: em 01/12/2026, também no navegador,
                "dano moral" e ``classe="202"`` trouxeram com ela só os
                processos físicos (535 agravos, contra 1000 eletrônicos). Com
                as duas buscas, ``paginas`` vale para cada meio
                (``paginas=1`` traz a página 1 dos físicos e a dos
                eletrônicos, até 10 linhas), e o número de requisições
                dobra. Um meio sem documentos é comum (as monocráticas de
                "dano moral" vieram só nos físicos; os acórdãos de "dano"
                julgados em 15/01/2025, só nos eletrônicos) e não gera aviso.
            tipo_decisao: ``"acordaos"`` (default), ``"monocraticas"`` ou
                ``"todos"``. A busca marca sempre os dois tipos e passa pela
                página de escolha (``escolhaResultado.xhtml``), que traz a
                contagem de cada um, e o tipo pedido é escolhido nela. A busca
                de um tipo só perdia documentos: em janeiro de 2010, "dano
                moral" nos físicos dava 38 acórdãos, e pela escolha 39, os
                mesmos e mais um (01/12/2026). Com ``"todos"``, vêm os
                acórdãos e depois as monocráticas de cada busca (de cada meio
                e de cada janela da divisão por data), baixados na mesma
                sessão; ``paginas`` vale para cada tipo (``paginas=1`` traz
                até 5 acórdãos e 5 monocráticas por meio). As linhas de
                acórdão têm ``acordao``, e as de monocrática, ``decisao``.
            auto_chunk: Default ``True``. O portal entrega no máximo 1000
                documentos por busca, somados acórdãos e monocráticas, e só
                depois separa os tipos: a contagem de um tipo só pode ficar
                bem abaixo de 1000, até em zero, numa busca cortada (em
                01/12/2026, as monocráticas de "dano moral" em 2025 davam
                "Nenhum documento encontrado", com 107 só em janeiro). Com
                ``paginas=None``, a busca cuja escolha soma 1000 é dividida
                em janelas de data de julgamento que caibam no teto, da mais
                recente para a mais antiga, e baixada inteira; a primeira
                divisão emite ``UserWarning``. Sem data inicial, as janelas
                começam em 01/01/1979 (o acórdão mais antigo do acervo é de
                22/10/1979). Cada janela abre uma busca nova, com duas
                requisições a mais que a paginação. O dia que sozinho chega
                ao teto vem até 1000 documentos, com ``UserWarning``. Se uma
                requisição falha depois de outra página baixada, também no
                dia único, levanta ``ColetaParcialError``: ``.resultado`` traz
                o que foi baixado, e a mensagem, o intervalo ou as páginas. Com
                ``False``, ``None`` baixa a lista como o portal a entrega e
                emite ``UserWarning`` quando a busca chega ao teto. Sem
                efeito com ``paginas`` explícito. Sem ``meio_tramitacao``,
                vale para cada meio.
            **kwargs: Filtro aceito só por nome; qualquer outro nome levanta
                ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam; na busca dividida por data, a janela
                  completa não é aberta de novo. Sem ``meio_tramitacao``, cada
                  meio grava na sua parte da pasta. Cada retomada abre de novo
                  a busca de cada meio (três requisições), para ler o total
                  de agora. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValueError: Quando uma página pedida passa da 200, a última do
                teto de 1000 documentos do portal, antes de qualquer
                requisição.
            ValidationError: Quando um filtro tem formato inválido (ex.: data
                fora dos formatos aceitos, ``tipo_decisao`` fora do enum), ou
                sem ``pesquisa`` nem filtro, busca que o portal responde com
                "Nenhum documento encontrado".
            BuscaRecusadaError: Quando o portal devolve o formulário com a
                mensagem de validação (``relator``, ``classe``, ``assunto`` ou
                ``meio_tramitacao`` fora das opções do formulário); a mensagem
                do portal vai no erro.
            PaginaInesperadaError: Quando uma etapa do fluxo devolve outra
                página: o formulário de busca, a resposta da busca (nem
                resultados, nem escolha do tipo, nem "Nenhum documento
                encontrado", nem a recusa), a escolha do tipo ou uma página
                da paginação sem a lista de resultados (sessão JSF expirada);
                quando a página de resultados vem sem o cabeçalho "Documentos
                encontrados: N" ou com mais documentos que ele; quando a
                primeira página de uma busca de várias não vem cheia; quando
                uma página dentro do total vem sem documentos ou repete
                outra; ou quando a lista de um tipo de decisão vem com
                blocos do outro tipo. Subclasse de ``ValueError``; com outra página
                pedida já baixada, vem dentro do ``ColetaParcialError``.
            ColetaParcialError: Quando uma página falha depois de outra já
                baixada, inclusive quando a busca dos eletrônicos falha depois
                da dos físicos, ou quando uma requisição falha depois da
                divisão por data de ``auto_chunk``, ou quando, com ``"todos"``,
                a lista das monocráticas falha depois da dos acórdãos.
                ``resultado`` traz as linhas já lidas, e a mensagem diz o
                ``meio_tramitacao`` ou a lista do tipo que falhou e as páginas
                a pedir de novo.

        Avisos:
            ``UserWarning``: Quando a busca chega ao teto de 1000
                documentos: na primeira divisão por data, ou, com
                ``auto_chunk=False``, porque a coleta para no teto; e, sem
                divisão, quando o tipo pedido vem zerado na escolha no teto
                e fica fora do resultado.
            ``UserWarning``: Quando o portal responde "Nenhum documento
                encontrado" (sem ``meio_tramitacao``, nos dois meios); o
                resultado sai vazio. Com a pesquisa fora do ar,
                o portal responde assim mesmo a buscas com documentos, às
                vezes só num tipo de decisão (as monocráticas, com os acórdãos
                respondendo) ou só nas buscas com data de julgamento (com a
                busca só por termo respondendo); nos dois casos, de madrugada.

        Returns:
            Uma linha por decisão. Colunas canônicas:
                ``processo``, ``classe``, ``assunto``, ``relator``,
                ``orgao_julgador``, ``data_julgamento``, ``data_publicacao``,
                ``ementa``, ``acordao``, ``decisao``, ``meio_tramitacao``,
                ``url_inteiro_teor``. As decisões monocráticas não têm
                ementa no portal e saem com ``ementa`` ``None``; o texto
                delas sai em ``decisao``, coluna que só existe quando a
                busca traz monocráticas (nos acórdãos, o texto sai em
                ``acordao``). O portal não publica ``orgao_julgador`` nem
                ``data_julgamento`` das monocráticas, nem a
                ``data_publicacao`` dos processos eletrônicos, que sai
                ``NaT``: as monocráticas eletrônicas ficam sem data. O
                campo que o portal mostra como "-" sai ``None``.
                ``processo`` vem como o portal o mostra, com a classe junto
                do número.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpe = jus.scraper("tjpe")
            >>> df = tjpe.cjsg("dano moral", paginas=range(1, 3),
            ...                tipo_decisao="acordaos")

        See Also:
            :class:`InputCJSGTJPE` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        raw = self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            relator=relator,
            classe=classe,
            assunto=assunto,
            meio_tramitacao=meio_tramitacao,
            tipo_decisao=tipo_decisao,
            auto_chunk=auto_chunk,
            **kwargs,
        )
        return self.cjsg_parse(raw, tipo_decisao=tipo_decisao)
