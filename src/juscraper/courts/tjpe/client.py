"""Scraper for the Tribunal de Justica de Pernambuco (TJPE)."""


from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.avisos import avisar
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, sem_cposg
from juscraper.utils.pagination import PastaDeRetomada, tabela_da_retomada

from .._trf.schemas import InputCpopgTRF
from .consulta_publica import TJPEConsultaPublicaScraper
from .download import BASE_URL as _CJSG_URL
from .download import cjsg_download
from .parse import cjsg_parse
from .schemas import InputCJSGTJPE, TipoDecisao


class TJPEScraper(CjsgDownloadScraper[InputCJSGTJPE]):
    """Raspador do Tribunal de Justiça de Pernambuco."""

    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJPE
    _cjsg_download = staticmethod(cjsg_download)

    BASE_URL = _CJSG_URL
    #: Schema do ``cpopg``, o mesmo da família PJe ConsultaPública dos TRFs.
    INPUT_CPOPG = InputCpopgTRF

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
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

    def cpopg_download(self, id_cnj: str | Iterable[str], **kwargs: Any) -> list[str | None] | str:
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
        id_cnj: str | Iterable[str],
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

    def cjsg_parse(self, raw_pages: list | PastaDeRetomada, tipo_decisao: TipoDecisao | None = None) -> pd.DataFrame:
        """Parseia as páginas brutas de :meth:`cjsg_download` em DataFrame.

        Args:
            raw_pages: Lista devolvida por :meth:`cjsg_download`, ou a pasta
                de ``retomada``, cujas tabelas são juntadas.
            tipo_decisao: Deprecado, sem efeito. A consulta antiga só dizia o
                tipo nas colunas, e a busca vazia precisava dele para tê-las; a
                API nova traz o tipo em cada decisão (coluna ``tipo_decisao``),
                e as colunas são sempre as mesmas. Emite ``DeprecationWarning``.

        Returns:
            Uma linha por decisão, com as colunas descritas em :meth:`cjsg`.

        Raises:
            PaginaInesperadaError: Quando uma página não traz a lista de decisões.
        """
        if tipo_decisao is not None:
            avisar(
                "TJPEScraper.cjsg_parse(tipo_decisao=...) não tem mais efeito e será removido: "
                "as colunas não dependem mais do tipo, que sai na coluna tipo_decisao. Retire o argumento.",
                DeprecationWarning,
            )
        return tabela_da_retomada(raw_pages, cjsg_parse, tribunal="TJPE", metodo="cjsg")

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPE, no +Jurisprudência.

        Wrapper trivial (``download → parse``) sobre :meth:`cjsg_download`.
        Desde dezembro de 2026, a pesquisa é a do +Jurisprudência
        (``consultajurisprudencia.app.tjpe.jus.br``), uma API JSON; a consulta
        JSF antiga responde "Nenhum documento encontrado" a toda busca.

        Args:
            pesquisa: Termo de busca livre, até 100 caracteres, com os
                operadores do portal (``E``, ``OU``, ``NAO``, ``PROX``, aspas e
                ``*``).
            paginas: Páginas 1-based, de 100 decisões; ``None`` baixa todas.
                Default ``None``. O portal entrega no máximo 10.000 decisões por
                busca (100 páginas): a página além da 100 levanta
                ``ValueError`` antes de qualquer requisição, e ``None`` numa
                busca que chega a esse teto divide a busca por data de
                julgamento (ver ``auto_chunk``).
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``data_julgamento_inicio`` (str | date | None): Data inicial de julgamento
                  (``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``,
                  :class:`datetime.date` ou :class:`datetime.datetime`).
                * ``data_julgamento_fim`` (str | date | None): Data final de julgamento (mesmos
                  formatos de ``data_julgamento_inicio``), inclusiva.
                * ``relator`` (str | None): Nome do relator, como na lista do
                  formulário; sem diferença de caixa nem de acento, mas
                  inteiro. Fora da lista, ``ValueError``.
                * ``classe`` (str | None): Código CNJ da classe, como na lista do
                  formulário (``"198"``, apelação cível). Fora dela, ``ValueError``.
                * ``assunto`` (str | None): Código CNJ do assunto, como na lista
                  do formulário. Fora dela, ``ValueError``.
                * ``meio_tramitacao`` (Literal["FISICO", "ELETRONICO"] | None):
                  Sem ele (ou em branco), os dois meios, numa busca só.
                * ``tipo_decisao`` (Literal["acordaos", "monocraticas", "todos"]):
                  ``"acordaos"`` (default), ``"monocraticas"`` ou ``"todos"``,
                  numa busca só.
                * ``auto_chunk`` (bool): Default ``True``. Com ``paginas=None``,
                  a busca cuja contagem chega ao teto de 10.000 é dividida em
                  janelas de data de julgamento que caibam nele, da mais recente
                  para a mais antiga, e baixada inteira; a primeira divisão
                  emite ``UserWarning``. Sem data inicial, as janelas começam
                  em 01/01/1979 (a decisão mais antiga do acervo é de
                  22/10/1979). O dia que sozinho chega ao teto vem até 10.000
                  decisões, com ``UserWarning``. Se uma requisição falha depois
                  de outra página baixada, levanta ``ColetaParcialError``:
                  ``.resultado`` traz o que foi baixado, e a mensagem, o
                  intervalo ou as páginas. Com ``False``, ``None`` baixa a lista
                  até o teto e emite ``UserWarning`` quando a busca chega a ele.
                  Sem efeito com ``paginas`` explícito.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam; na busca dividida por data, a janela
                  completa não é aberta de novo. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValueError: Quando uma página pedida passa da 100, a última do
                teto de 10.000 decisões, ou quando ``relator``, ``classe`` ou
                ``assunto`` não está na lista do formulário (a API responderia
                zero decisões sem erro) ou casa com mais de uma opção dela (sem
                diferença de caixa, acento e espaços); antes da busca.
            ValidationError: Quando um filtro tem formato inválido (data fora
                dos formatos aceitos, ``tipo_decisao`` ou ``meio_tramitacao``
                fora do enum, ``pesquisa`` com mais de 100 caracteres), ou sem
                ``pesquisa`` nem filtro, busca que traria o acervo inteiro.
            PaginaInesperadaError: Quando uma página vem sem o cabeçalho
                ``X-Total-Count``, ou, dentro do total, sem decisões, com
                decisões a menos ou repetindo outra. Subclasse de
                ``ValueError``; com outra página pedida já baixada, vem dentro
                do ``ColetaParcialError``.
            ColetaParcialError: Quando uma página falha depois de outra já
                baixada, inclusive depois da divisão por data de
                ``auto_chunk``. ``resultado`` traz as linhas já lidas, e a
                mensagem diz as páginas ou o intervalo a pedir de novo.
                Também quando duas decisões da mesma página falham (ver
                ``Avisos``).

        Avisos:
            ``UserWarning``: Quando a busca chega ao teto de 10.000 decisões:
                na primeira divisão por data, ou, com ``auto_chunk=False``,
                porque a coleta para no teto. Também quando a API não serve
                uma decisão: a página que a contém responde HTTP 500 sempre
                (uma nas 2.000 primeiras decisões de "dano moral", em 18 e
                19/12/2026). Essa página vem uma decisão por vez, sem a que
                falha, e o aviso diz a posição dela na busca.

        Returns:
            Uma linha por decisão. Colunas: ``processo`` (o NPU, ou o número
                antigo do processo físico sem NPU), ``numero_antigo``,
                ``classe``, ``assunto``, ``relator``, ``orgao_julgador``,
                ``data_julgamento``, ``data_publicacao``, ``ementa``,
                ``acordao``, ``decisao``, ``meio_tramitacao`` (``"FISICO"`` ou
                ``"ELETRONICO"``), ``tipo_decisao`` (``"acordao"`` ou
                ``"monocratica"``) e ``id_documento`` (a chave da decisão na
                API). Os textos vêm como a API os dá, sem as entidades HTML: o
                inteiro teor sai em ``acordao`` (nas monocráticas, em
                ``decisao``); nos físicos, ``decisao`` traz o dispositivo. A
                ``ementa`` sai ``None`` quando a API não a tem, o que acontece
                em parte dos acórdãos eletrônicos e em todas as monocráticas.
                A API não tem link para o inteiro teor.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpe = jus.scraper("tjpe")
            >>> df = tjpe.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="01/03/2025",
            ...                data_julgamento_fim="31/03/2025")

        See Also:
            :class:`InputCJSGTJPE` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
