"""Raspador do Tribunal de Justiça de Minas Gerais (TJMG)."""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.cnj import cnj_da_entrada
from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.sob_demanda import (
    atributo_sob_demanda,
    modulo_sob_demanda,
    np,
    pd,
    pydantic,
    requests,
    valor_sob_demanda,
)
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.download import COLUNA_CAMINHO_SENTENCA, baixar_arquivo, baixar_com_extensao
from juscraper.core.failures import COLUNA_MOTIVO_FALHA
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, sem_cpopg
from juscraper.utils.lote import DownloadEmLote, baixar_em_lote, recusar_monocratica, rotulo_da_linha
from juscraper.utils.pagination._chamada import Chamada, PastaDeRetomada

if TYPE_CHECKING:
    from juscraper.utils import pagination as _pagination
    from juscraper.utils import params as _params
    from juscraper.utils.pagination.retomada import Retomada

    from ... import schemas as _schemas_gerais
    from ...core import tabelas as _tabelas
    from ...utils import vinculos as _vinculos_mod
    from ...utils.consulta_padrao import Padronizar
    from ...utils.pagination import retomada as _retomada_mod
    from . import acordao as _acordao
    from . import cposg_download as _cposg_download_mod
    from . import cposg_parse as _cposg_parse_mod
    from . import decisoes as _decisoes_mod
    from . import decisoes_parse as _decisoes_parse_mod
    from . import documento as _documento_mod
    from . import download as _download_mod
    from . import numero as _numero_mod
    from . import padrao as _padrao_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas_mod
    from . import vinculos_parse as _vinculos_parse_mod
    from .cposg_download import ConsultaDoTJMG
    from .decisoes import Consulta
    from .schemas import InputCJPGTJMG, InputCJSGTJMG

    _BaseTJMG = CjsgDownloadScraper[InputCJSGTJMG]
else:
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _retomada_mod = modulo_sob_demanda("juscraper.utils.pagination.retomada")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _schemas_gerais = modulo_sob_demanda("juscraper.schemas")
    _tabelas = modulo_sob_demanda("juscraper.core.tabelas")
    _vinculos_mod = modulo_sob_demanda("juscraper.utils.vinculos")
    _acordao = modulo_sob_demanda("juscraper.courts.tjmg.acordao")
    _cposg_download_mod = modulo_sob_demanda("juscraper.courts.tjmg.cposg_download")
    _cposg_parse_mod = modulo_sob_demanda("juscraper.courts.tjmg.cposg_parse")
    _decisoes_mod = modulo_sob_demanda("juscraper.courts.tjmg.decisoes")
    _decisoes_parse_mod = modulo_sob_demanda("juscraper.courts.tjmg.decisoes_parse")
    _documento_mod = modulo_sob_demanda("juscraper.courts.tjmg.documento")
    _download_mod = modulo_sob_demanda("juscraper.courts.tjmg.download")
    _numero_mod = modulo_sob_demanda("juscraper.courts.tjmg.numero")
    _padrao_mod = modulo_sob_demanda("juscraper.courts.tjmg.padrao")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjmg.parse")
    _schemas_mod = modulo_sob_demanda("juscraper.courts.tjmg.schemas")
    _vinculos_parse_mod = modulo_sob_demanda("juscraper.courts.tjmg.vinculos_parse")
    _BaseTJMG = CjsgDownloadScraper

_PERFIL_CJSG = "cjsg"
_PERFIL_CPOSG = "cposg"
_PERFIL_ACORDAO = "acordao"

logger = logging.getLogger("juscraper.tjmg")

_LOTE_ACORDAOS = DownloadEmLote(
    colunas=("id_acordao",),
    logger=logger,
    # O id antes do processo, que é o mesmo nos acórdãos de um recurso.
    rotulo=lambda linha: rotulo_da_linha(linha, "id_acordao", "processo"),
    sinal_nao_encontrado='o portal respondeu "Acórdão não encontrado."',
    opcionais=("base",),
)

_LOTE_SENTENCAS = DownloadEmLote(
    origem="cjpg",
    colunas=("id_sentenca",),
    coluna_caminho=COLUNA_CAMINHO_SENTENCA,
    descricao="download(s) de sentença",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "id_sentenca", "processo"),
)


@cache
def _consulta_vinculos() -> ConsultaDoTJMG:
    return _cposg_download_mod.ConsultaDoTJMG(
        nome="vinculos",
        digitos=(20,),
        com_partes=False,
        tabela_do_item=_vinculos_parse_mod.vinculos_do_item,
        onde_saem_as_falhas=f"Cada uma sai com situacao nao_informado e o motivo em {COLUNA_MOTIVO_FALHA}.",
    )


def _ler_cjsg(paginas: list) -> pd.DataFrame:
    """As páginas de uma busca do ``cjsg``: de acórdãos ou de uma das outras bases."""
    formatos = {_decisoes_parse_mod.e_lista_de_decisoes(html) for html in paginas}
    if len(formatos) > 1:
        raise ValueError("TJMG cjsg: as páginas são de acórdãos e de outra base; leia cada busca à parte.")
    return _decisoes_parse_mod.decisoes_parse(paginas) if formatos == {True} else _parse_mod.cjsg_parse(paginas)


class TJMGScraper(PastaDeDownloadMixin, _BaseTJMG):
    """Raspador do Tribunal de Justiça de Minas Gerais.

    A busca de jurisprudência pede um captcha de 5 dígitos, que o raspador
    resolve com o `txtcaptcha <https://github.com/jtrecenti/txtcaptcha>`_
    uma vez por busca; o ``cposg`` pede o mesmo captcha em parte do dia.
    Quando a validação expira (HTTP 401, depois de 15 páginas de resultado), o
    raspador resolve de novo e repete o pedido. O ``baixar_acordaos`` e o
    ``baixar_sentencas`` não pedem captcha. Os perfis HTTP ``"cjsg"``,
    ``"cposg"`` e ``"acordao"`` repetem a requisição em timeout, conexão
    derrubada e status 403, 429 e 5xx, que os portais dão de forma
    intermitente (#440); ajuste-os com ``politica=``.
    """

    #: Leva a saída do ``cposg`` ao formato comum de ``jus.cposg`` (:mod:`juscraper.utils.consulta_padrao`).
    cpopg = sem_cpopg
    if TYPE_CHECKING:
        PADRAO_DA_CONSULTA: ClassVar[Mapping[str, Padronizar]]
        INPUT_CJSG: type[InputCJSGTJMG]
        INPUT_CJPG: type[InputCJPGTJMG]
    else:
        PADRAO_DA_CONSULTA = valor_sob_demanda(lambda: {"cposg": _padrao_mod.padronizar_cposg})
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjmg.schemas:InputCJSGTJMG")
        INPUT_CJPG = atributo_sob_demanda("juscraper.courts.tjmg.schemas:InputCJPGTJMG")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos de 2º grau, com um aviso de que as turmas recursais ficam de fora; elas, as "
        "monocráticas e a Vice-Presidência, com `base` no `cjsg` do TJMG",
        por_pagina="50",
        le_o_termo="Na ementa; todas as palavras; aspas buscam a frase exata",
        monocraticas=False,
        turmas_recursais=False,
        procura="ementa",
        padrao={"base": "acordaos"},
    )

    BASE_URL = "https://www5.tjmg.jus.br/jurisprudencia"
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    )

    #: Prazo de conexao curto para o portal fora do ar falhar logo; leitura
    #: longa porque a busca do cjsg chega a demorar mais de um minuto.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        _PERFIL_CJSG: RequestPolicy(
            timeout=(10, 120),
            retry_on_timeout=True,
            retry_on_connection_error=True,
        ),
        _PERFIL_CPOSG: RequestPolicy(
            timeout=(10, 30),
            retry_on_timeout=True,
            retry_on_connection_error=True,
        ),
        _PERFIL_ACORDAO: RequestPolicy(
            timeout=(10, 60),
            retry_on_timeout=True,
            retry_on_connection_error=True,
        ),
    }

    def __init__(
        self,
        sleep_time: float = 1.0,
        *,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, entre páginas do ``cjsg`` e do
                ``cjpg``, entre uma busca e a seguinte, entre requisições do ``cposg`` e entre dois arquivos.
            download_path: Pasta de :meth:`baixar_acordaos` e de :meth:`baixar_sentencas`. ``None`` usa um
                diretório temporário.
            politica: Ajustes por campo dos perfis HTTP ``"cjsg"``, ``"cposg"`` e ``"acordao"``
                (:class:`~juscraper.core.http.RequestPolicy`), como
                ``{"cjsg": {"timeout": 180, "max_retries": 5}}``.
        """
        super().__init__("TJMG", sleep_time=sleep_time, politica=politica)
        self.set_download_path(download_path)

    def _configure_session(self, session: requests.Session) -> None:
        """O portal recusa pedidos sem o User-Agent do Chrome."""
        session.headers.update({"User-Agent": self.USER_AGENT})

    def _baixar_cjsg(self, inp: InputCJSGTJMG, retomada: Retomada | None) -> list:
        if inp.numero_processo is not None:
            return self._baixar_a_busca(_numero_mod.numero_download, inp, retomada)
        if inp.base != "acordaos":
            return self._baixar_decisoes(_decisoes_mod.Consulta.do_cjsg(inp), retomada)
        return self._baixar_a_busca(_download_mod.cjsg_download, inp, retomada)

    def _baixar_decisoes(self, consulta: Consulta, retomada: Retomada | None) -> list[str]:
        return self._baixar_a_busca(_decisoes_mod.decisoes_download, consulta, retomada)

    def _baixar_a_busca(self, baixar: Callable[..., list], busca: object, retomada: Retomada | None) -> list:
        # Só o primeiro pedido espera o anterior do raspador: os do captcha saem em seguida, como no navegador, e a
        # pausa entre as páginas é a do laço. A pasta de retomada completa não pede nada, e não espera.
        pausa = self.sleep_time

        def pedir(method: str, url: str, **kwargs: Any) -> requests.Response:
            nonlocal pausa
            with self.intervalo_entre_pedidos.pedido(pausa):
                pausa = 0
                return self._request_with_retry(method, url, **kwargs)

        return self._com_pedidos(baixar, busca, session=self.session, request_fn=pedir)(retomada)

    def cjsg_parse(self, raw_pages: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjsg_download`.

        Args:
            raw_pages: Páginas de :meth:`cjsg_download`, ou a pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`cjsg`.

        Raises:
            ValueError: Página "muitos resultados", ou páginas de acórdãos e de outra base juntas.
            TJMGBuscaSemListaError: Página com erro de busca ou com a busca categorizada.
            BuscaRecusadaError: Página com a recusa do formulário ("Informe o(a) ...").
        """
        tabela_da_retomada = _pagination.tabela_da_retomada
        return _decisoes_parse_mod.sem_documento_repetido(
            tabela_da_retomada(raw_pages, _ler_cjsg, tribunal="TJMG", metodo="cjsg")
        )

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
        """Busca acórdãos do 2º grau no TJMG; monocráticas, Vice-Presidência e turmas recursais, só com ``base``.

        Args:
            pesquisa: Termo de busca livre, procurado na ementa. Palavras
                soltas trazem as decisões com todas elas; aspas buscam a frase
                exata. Fora dos acórdãos, quem escolhe é ``modo_busca``.
            paginas: Páginas 1-based; ``None`` baixa todas. Na busca
                categorizada (acórdãos de repetitivos), uma lista por categoria,
                vale para cada lista.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJMG) de :class:`InputCJSGTJMG`.

        ``base`` escolhe a busca do portal. Fora de ``"acordaos"``, o portal
        exige ``pesquisa``, filtra só a data de publicação e aceita um nome por
        filtro; o nome de juiz com mais de um código no formulário levanta
        ``ValueError`` com as opções. Nas turmas recursais, ele repete documentos
        entre as páginas e muda o total durante a busca: a coleta vai até a
        página vazia, tira os repetidos e avisa que pode faltar decisão. No PJe,
        parte dos processos tem o voto ou a ementa também em arquivo separado, com
        o texto que já está no acórdão; a página menor traz mais desses arquivos, e
        não mais processos. Nenhuma delas tem o teto de 5.000 dos acórdãos, e
        ``auto_chunk=False`` é recusado. A busca das turmas no PJe diferencia o
        acento do termo, ao contrário das outras.

        O número do processo vai em ``numero_processo``, com ``pesquisa=""``, e não
        no termo, que não o acha. Vêm todos os acórdãos do processo, num pedido. As
        decisões das outras bases ficam de fora: a tabela vazia não quer dizer que o
        processo não foi decidido, por exemplo, por monocrática.

        ``orgao_julgador``, ``relator``, ``classe`` e ``assunto`` seguem a regra
        dos [filtros pelo nome da opção](../api-conventions.md#filtros-pelo-nome-da-opcao),
        conferida antes do captcha; o último nível de assunto que se repete na
        árvore também levanta ``ValueError``.

        O portal recusa a busca de acórdãos com mais de 5.000 resultados ("muitos
        resultados"), salvo a categorizada. Com ``paginas=None`` e
        ``auto_chunk``, ela vira janelas de data de julgamento de até 5.000
        resultados, da mais recente para a mais antiga (sem data, de 01/01/1990
        até hoje), com ``UserWarning`` na primeira divisão; a ordem de
        ``order_by`` vale dentro de cada janela. O dia que sozinho
        passa de 5.000 não é baixado, também com aviso. Cada ``retomada`` abre
        a sessão do captcha e pede a página 1.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, ou ``pesquisa`` vazia sem
                ``orgao_julgador``, ``relator`` nem ``numero_processo``.
            BuscaRecusadaError: O formulário volta com a recusa do portal
                ("Informe o(a) ...").
            ValueError: "Muitos resultados" com ``paginas`` explícito ou
                ``auto_chunk=False``; nome fora do formulário.
            ColetaParcialError: Página que falha depois de outra baixada;
                ``.resultado`` traz as anteriores, e a mensagem, as páginas ou o
                intervalo que faltam. Sem página antes, sobe o erro original.
            TJMGBuscaSemListaError: A página 1 traz o erro do banco
                (``ORA-20000 ... DRG-10599``), visto sem data e em faixas longas.
            CaptchaEsgotadoError: O portal recusou o captcha em todas as tentativas.
            TxtcaptchaAusenteError: O pacote opcional ``txtcaptcha`` não está instalado.
            PaginaInesperadaError: O formulário do captcha não veio, ou uma
                página não é a lista, vem sem total, vazia dentro do total ou
                repetida.

        Returns:
            Uma linha por acórdão. O portal não traz o órgão julgador nem o assunto;
                ``processo_interno``, ``proc_ano`` e ``proc_numero`` são números do
                sistema interno do TJMG. ``id_acordao`` é a chave do acórdão, que
                :meth:`baixar_acordaos` recebe para baixar o inteiro teor: a busca só
                traz a ``ementa``. Nas outras bases, as colunas são ``processo``,
                ``processo_interno``, ``relator``, ``data_julgamento`` (só nas
                monocráticas), ``data_publicacao``, ``ementa`` (vazia),
                ``inteiro_teor``, ``tipo_documento``, ``id_acordao`` e ``base``. ``instancia``
                é ``"turma_recursal"`` nas bases das turmas e ``"segundo_grau"`` nas
                demais. ``tipo_decisao`` é ``"acordao"`` na base dos acórdãos e nos arquivos
                "Acórdão" das turmas, ``"monocratica"`` na das monocráticas e
                ``"decisao_presidencia"`` na da Vice-Presidência; nos outros arquivos
                das turmas, é ``"voto"``, ``"ata"`` ou ``"ementa"``. As
                monocráticas e a Vice-Presidência trazem a decisão inteira em
                ``inteiro_teor``; as turmas recursais só dão o arquivo, que
                :meth:`baixar_acordaos` baixa, numa linha por arquivo: até 2018,
                parte dos processos tem o voto e a ata em arquivos separados
                (coluna ``tipo_documento``).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
            >>> mono = tjmg.cjsg("dano moral", paginas=1, base="monocraticas",
            ...                  data_publicacao_inicio="2024-06-01", data_publicacao_fim="2024-06-30")
            >>> processo = tjmg.cjsg("", numero_processo="0002215-93.2017.8.13.0331")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    def baixar_acordao(self, id_acordao: str, diretorio: str | Path | None = None) -> str:
        """Baixa o PDF do inteiro teor de um acórdão da busca.

        É o arquivo do botão "Inteiro Teor PDF" da página do acórdão, com a
        ementa, o relatório, os votos e a súmula, num pedido só e sem captcha. Nas
        turmas recursais, é o arquivo da decisão, em PDF ou em HTML, conforme o
        sistema de origem. O que já está no destino volta sem pedido.

        Args:
            id_acordao: Coluna ``id_acordao`` do :meth:`cjsg`. O número do
                processo não serve: um recurso pode ter mais de um acórdão.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                arquivo vai para ``<diretorio>/acordaos/<id_acordao>.pdf`` (ou
                ``.html``).

        Raises:
            EntradaInvalidaError: ``id_acordao`` vazio ou fora da forma da
                coluna; antes do pedido. Subclasse de ``ValueError``.
            InteiroTeorIndisponivelError: O portal respondeu sem PDF; nada é
                gravado. ``AcordaoNaoEncontradoError``, a subclasse, quando ele
                responde "Acórdão não encontrado.".
            ArquivoIndisponivelError: O mesmo, para o arquivo das turmas recursais.

        Returns:
            Caminho do arquivo gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.cjsg("dano moral", paginas=1, data_julgamento_inicio="2025-01-01",
            ...                data_julgamento_fim="2025-01-31")
            >>> caminho = tjmg.baixar_acordao(df["id_acordao"].iloc[0])
        """
        chave = _acordao.id_da_linha(id_acordao)
        pasta = Path(diretorio if diretorio is not None else self.download_path) / "acordaos"
        if pedido := _documento_mod.pedido_do_documento(chave):
            return self._baixar_documento(chave, pedido, pasta)

        def pedir() -> bytes:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry(
                    "GET",
                    _acordao.INTEIRO_TEOR_URL,
                    params=_acordao.parametros_do_pdf(chave),
                    perfil=_PERFIL_ACORDAO,
                )
            return _acordao.conteudo_do_pdf(resposta, chave)

        return baixar_arquivo(pasta / f"{chave}.pdf", pedir)

    def _baixar_documento(self, chave: str, pedido: tuple[str, dict[str, str]], pasta: Path) -> str:
        """O caminho do arquivo de ``chave`` em ``pasta``, pedido só se ainda não está lá; a resposta diz a extensão."""
        rota, params = pedido

        def pedir() -> tuple[bytes, str]:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry("GET", rota, params=params, perfil=_PERFIL_ACORDAO)
            return resposta.content, _documento_mod.extensao_do_documento(resposta, chave)

        return baixar_com_extensao(pasta, chave, _documento_mod.EXTENSOES, pedir)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o inteiro teor de cada linha da busca; ver :meth:`baixar_acordao`.

        Um pedido por linha, a ``sleep_time`` segundos ou mais do anterior. A
        falha de uma linha não interrompe o lote. A pasta de ``retomada`` do
        :meth:`cjsg` começada antes de a coluna ``id_acordao`` existir não a
        traz nas páginas já gravadas: refaça a busca numa pasta nova.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com a coluna ``id_acordao``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: cada linha vai para ela assim
                que baixada, e repetir a chamada pede só as que faltam, que
                falharam por motivo passageiro ou cujo arquivo não está mais no
                caminho gravado.

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.

        Returns:
            As linhas da entrada com ``caminho_acordao`` (``None`` na falha) e
                ``motivo_falha``: ``entrada_invalida`` (sem pedido),
                ``nao_encontrado``, ``nao_pdf``, ``sem_acordao`` (linha das
                monocráticas ou da Vice-Presidência, sem pedido: o texto já está em
                ``inteiro_teor``) ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.cjsg("dano moral", paginas=1, data_julgamento_inicio="2025-01-01",
            ...                data_julgamento_fim="2025-01-31")
            >>> df = tjmg.baixar_acordaos(df, diretorio="tjmg", retomada="tjmg_acordaos")
        """
        inp = _schemas_mod.InputBaixarAcordaosTJMG(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_em_lote(
            inp.cjsg,
            recusar_monocratica(
                lambda linha: self.baixar_acordao(linha.id_acordao, inp.diretorio),
                "TJMG",
                _acordao.BASES_SEM_ACORDAO.__contains__,
            ),
            _LOTE_ACORDAOS,
            Chamada("TJMG", "TJMGScraper.baixar_acordaos"),
            inp=inp,
        )

    # --- cjpg (1o grau) ---

    def cjpg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas HTML de :meth:`cjpg`, com os mesmos argumentos.

        Returns:
            O HTML de cada página; com ``retomada``, a pasta, que :meth:`cjpg_parse` lê.
        """
        inp = _params.apply_input_pipeline_search(
            self.INPUT_CJPG,
            "TJMGScraper.cjpg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
        )
        baixar_com_retomada = _pagination.baixar_com_retomada
        return baixar_com_retomada(
            inp,
            tribunal="TJMG",
            metodo="cjpg",
            baixar=lambda retomada: self._baixar_decisoes(_decisoes_mod.Consulta.do_cjpg(inp), retomada),
        )

    def cjpg_parse(self, raw_pages: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjpg_download`.

        Args:
            raw_pages: Páginas de :meth:`cjpg_download`, ou a pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`cjpg`.
        """
        tabela_da_retomada = _pagination.tabela_da_retomada
        return tabela_da_retomada(raw_pages, _decisoes_parse_mod.sentencas_parse, tribunal="TJMG", metodo="cjpg")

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
        """Busca sentenças de 1º grau no TJMG.

        O portal não mostra o texto na lista, só o arquivo: ``inteiro_teor`` sai
        vazio, e :meth:`baixar_sentencas` baixa o arquivo de cada linha. A base
        tem quase só sentenças antigas: "dano moral" traz 71.112 publicadas em
        2016 e 3 em 2025.

        Args:
            pesquisa: Termo de busca, obrigatório no portal. Procura no texto da
                sentença; o acento não faz diferença.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJPGTJMG) de :class:`InputCJPGTJMG`.
                O portal só filtra a data de publicação, ``data_publicacao_*``.

        O captcha é o do :meth:`cjsg`. ``comarca``, ``orgao_julgador`` e
        ``relator`` seguem a regra dos
        [filtros pelo nome da opção](../api-conventions.md#filtros-pelo-nome-da-opcao);
        o nome de juiz com mais de um código no formulário levanta ``ValueError``
        com as opções, como ``"FULANO (123)"``.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, ``pesquisa`` vazia ou
                ``orgao_julgador`` sem ``comarca``.
            ValueError: Nome fora do formulário, ou de mais de um código.
            ColetaParcialError: Página que falha depois de outra baixada;
                ``.resultado`` traz as anteriores.
            CaptchaEsgotadoError: O portal recusou o captcha em todas as tentativas.
            TxtcaptchaAusenteError: O pacote opcional ``txtcaptcha`` não está instalado.
            PaginaInesperadaError: A resposta não é a lista de resultados, ou
                uma página dentro do total vem vazia ou repetida.

        Returns:
            Uma linha por arquivo, com o juiz em ``relator`` e a chave do arquivo
                em ``id_sentenca``; ``tipo_documento`` é o que o portal escreve,
                como ``Sentença`` ou ``Conclusão``. ``data_julgamento``,
                ``classe``, ``assunto``, ``orgao_julgador`` e ``inteiro_teor`` saem
                vazias, porque a lista não as traz.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.cjpg("dano moral", paginas=1, data_publicacao_inicio="2016-03-01",
            ...                data_publicacao_fim="2016-03-31")
        """
        return self.cjpg_parse(self.cjpg_download(pesquisa, paginas, **kwargs))

    def baixar_sentenca(self, id_sentenca: str, diretorio: str | Path | None = None) -> str:
        """Baixa o arquivo de uma sentença da busca, em PDF ou em HTML, sem captcha.

        O portal guarda a sentença como o sistema de origem a gravou. O arquivo
        que já está no destino volta sem pedido.

        Args:
            id_sentenca: Coluna ``id_sentenca`` do :meth:`cjpg`. O número do
                processo não serve.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                arquivo vai para ``<diretorio>/sentencas/<id_sentenca>.pdf`` (ou
                ``.html``).

        Raises:
            EntradaInvalidaError: ``id_sentenca`` vazio ou fora da forma da
                coluna; antes do pedido. Subclasse de ``ValueError``.
            ArquivoIndisponivelError: O portal respondeu sem o arquivo; nada é
                gravado. Acontece com parte das sentenças antigas, também no
                navegador.

        Returns:
            Caminho do arquivo gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.cjpg("dano moral", paginas=1, data_publicacao_inicio="2016-03-01",
            ...                data_publicacao_fim="2016-03-31")
            >>> caminho = tjmg.baixar_sentenca(df["id_sentenca"].iloc[0])
        """
        chave, pedido = _documento_mod.id_da_sentenca(id_sentenca)
        pasta = Path(diretorio if diretorio is not None else self.download_path) / "sentencas"
        return self._baixar_documento(chave, pedido, pasta)

    def baixar_sentencas(
        self, cjpg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o arquivo da sentença de cada linha da busca; ver :meth:`baixar_sentenca`.

        Um pedido por linha, a ``sleep_time`` segundos ou mais do anterior. A
        falha de uma linha não interrompe o lote.

        Args:
            cjpg: Saída de :meth:`cjpg`, ou tabela com a coluna ``id_sentenca``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: cada linha vai para ela assim
                que baixada, e repetir a chamada pede só as que faltam, que
                falharam por motivo passageiro ou cujo arquivo não está mais no
                caminho gravado.

        Raises:
            pydantic.ValidationError: ``cjpg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.

        Returns:
            As linhas da entrada com ``caminho_sentenca`` (``None`` na falha) e
                ``motivo_falha``: ``entrada_invalida`` (sem pedido), ``nao_pdf``
                (o portal respondeu sem o arquivo) ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.cjpg("dano moral", paginas=1, data_publicacao_inicio="2016-03-01",
            ...                data_publicacao_fim="2016-03-31")
            >>> df = tjmg.baixar_sentencas(df, diretorio="tjmg", retomada="tjmg_sentencas")
        """
        inp = _schemas_mod.InputBaixarSentencasTJMG(cjpg=cjpg, diretorio=diretorio, retomada=retomada)
        return baixar_em_lote(
            inp.cjpg,
            lambda linha: self.baixar_sentenca(linha.id_sentenca, inp.diretorio),
            _LOTE_SENTENCAS,
            Chamada("TJMG", "TJMGScraper.baixar_sentencas"),
            inp=inp,
        )

    def _download_cposg(self, id_cnj: str | Iterable[str], kwargs: dict[str, Any], metodo: str) -> list[dict] | str:
        """Corpo comum de :meth:`cposg_download` e :meth:`cposg`; com ``retomada``, devolve a pasta.

        O aviso de falhas cita ``TJMGScraper.<metodo>``; com ``retomada``, sai
        das linhas da pasta.
        """
        try:
            inp = _schemas_mod.InputCPOSGTJMG.model_validate({"id_cnj": id_cnj, **kwargs})
        except pydantic.ValidationError as exc:
            _params.raise_on_extra_kwargs(exc, "TJMGScraper.cposg")
            raise
        numeros = [cnj_da_entrada(c, _schemas_mod.DIGITOS_TJMG) for c in inp.id_cnj]
        if inp.retomada is None:
            return _cposg_download_mod.cposg_download(
                numeros,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                metodo=f"TJMGScraper.{metodo}",
            )
        parada = ""

        def baixar(retomada: Retomada | None) -> None:
            nonlocal parada
            _itens, parada = _cposg_download_mod.baixar_numeros(
                numeros,
                self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
            )

        baixar_com_retomada = _pagination.baixar_com_retomada
        pasta = str(
            baixar_com_retomada(
                inp,
                tribunal="TJMG",
                metodo="cposg",
                opcoes=_retomada_mod.OpcoesDaPasta(unidade="item"),
                baixar=baixar,
            )
        )
        _cposg_download_mod.avisar_falhas_do_lote(
            _cposg_download_mod.falhas_da_tabela(self.cposg_parse(pasta)), parada, f"TJMGScraper.{metodo}"
        )
        return pasta

    def cposg_download(self, id_cnj: str | Iterable[str], **kwargs: Any) -> list[dict] | str:
        """Baixa o HTML de resultado e de partes de cada processo, com os argumentos de :meth:`cposg`.

        Returns:
            Um dicionário por número, na ordem, que :meth:`cposg_parse` lê:
                ``id_cnj``, ``resultado`` (HTML ou ``None``; de vários números, a
                parte de cada um na página pedida para todos), ``partes``
                (``{número TJMG: HTML ou None}``), ``motivo_falha`` (da página de
                resultado) e ``motivo_falha_partes`` (``{número TJMG: motivo}``).
                Com ``retomada``, a pasta.
        """
        return self._download_cposg(id_cnj, kwargs, "cposg_download")

    def cposg_parse(self, raw: list[dict] | PastaDeRetomada) -> pd.DataFrame:
        """Lê a saída de :meth:`cposg_download`, sem aviso (ele sai no download).

        Args:
            raw: Lista de :meth:`cposg_download`, ou a pasta de ``retomada``.

        Returns:
            Uma linha por recurso, como em :meth:`cposg`.
        """
        tabela_da_retomada = _pagination.tabela_da_retomada
        return tabela_da_retomada(raw, _cposg_parse_mod.cposg_parse, tribunal="TJMG", metodo="cposg")

    def cposg(self, id_cnj: str | Iterable[str], **kwargs: Any) -> pd.DataFrame:
        """Consulta processos de 2º grau do TJMG, com partes e advogados; uma linha por recurso.

        Usa a consulta pública de 2ª instância (``www4.tjmg.jus.br/juridico/sf``).
        Em parte do dia, o portal pede o captcha do :meth:`cjsg`, que o
        raspador resolve com o ``txtcaptcha`` (extra ``[captcha]``). Os recursos
        de até 20 números vêm num pedido, refeito um número por vez se falhar; as
        partes, num pedido por recurso.

        Args:
            id_cnj: CNJ (20 dígitos), que traz todos os recursos vinculados, ou
                número TJMG (17 dígitos, como ``"1.0000.26.408376-7/001"``, a
                coluna ``processo_interno`` do :meth:`cjsg`), que traz só
                aquele. Máscara opcional.
            **kwargs: [Filtros](../filtros.md#InputCPOSGTJMG) de :class:`InputCPOSGTJMG`.
                Na ``retomada``, ``nao_encontrado`` não é pedido de novo.

        Raises:
            TypeError: Argumento desconhecido.
            ValidationError: Número sem 17 nem 20 dígitos.
            TxtcaptchaAusenteError: O portal pede o captcha e o ``txtcaptcha``
                não está instalado.

        Returns:
            Uma linha por recurso; ``partes`` é uma lista de dicts com ``tipo``,
                ``nome``, ``baixa`` e ``advogados``, e cada advogado, um dict com
                ``oab`` (``None`` quando ausente) e ``nome``. O número sem recurso
                sai numa linha só com ``id_cnj`` e ``motivo_falha``
                (:data:`~juscraper.core.failures.MOTIVOS_FALHA`). Recurso com
                ``partes=None`` e ``motivo_falha`` teve a página de partes
                falhando; sem motivo, está em segredo de justiça
                (``segredo_justica=True``). ``documento_origem`` é de onde o
                recurso veio, como o portal escreve: o CNJ do processo, o número
                antigo dele ou o número TJMG de outro recurso. ``principal`` diz
                se a página traz a marca "Principal", que sai em todo recurso de
                que outro dependa (``None`` em segredo de justiça).

        Avisos:
            ``UserWarning``: Consulta que falhou, número que o portal não tem ou
            página de resultado fora do formato, com a contagem e os três
            primeiros números. Com o captcha falhando em 3 páginas seguidas, o
            lote para, as páginas seguintes saem ``captcha_esgotado`` e o aviso
            diz quantas ficaram sem consulta. O HTTP 401 que persiste depois do
            captcha aceito conta como falha de captcha; a falha de rede na imagem
            ou na validação do captcha conta como falha de rede e não para o lote.
            Com a consulta fora do ar, o que o portal diz acontecer todo dia das
            23h às 3h, o lote para na primeira página que esgota as tentativas, e
            o aviso diz isso.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.cposg("5000344-57.2025.8.13.0461")
            >>> advs = df.explode("partes").dropna(subset=["partes"])
        """
        return self.cposg_parse(self._download_cposg(id_cnj, kwargs, "cposg"))

    def vinculos(
        self,
        processos: str | Iterable[str],
        *,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Lista os processos ligados a cada número, lidos da consulta de 2º grau: os recursos e o principal deles.

        Pede só a página de resultado do :meth:`cposg`, sem as de partes, a de
        até 20 números num pedido; o pedido que falha é refeito um número por
        vez. Nada é inferido por partes ou assunto. O que corre só
        no 1º grau, como o cumprimento de sentença, não aparece. Segue um nível
        só: para os embargos de um agravo que tem número próprio, chame de novo
        com o número do agravo.

        Args:
            processos: Número CNJ (20 dígitos) ou coleção deles; o repetido é
                consultado uma vez. O número TJMG, de 17 dígitos, não serve aqui.
            retomada: Pasta da coleta retomável, como no :meth:`cposg`.

        Raises:
            TypeError: Quando ``processos`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            pydantic.ValidationError: Quando o número solto é inválido, antes
                de qualquer pedido.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução, antes de qualquer pedido. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando um bloqueio para o lote
                com número por consultar; ``.resultado`` traz a tabela da pasta.
            TxtcaptchaAusenteError: O portal pede o captcha e o ``txtcaptcha``
                não está instalado.

        Returns:
            Uma linha por vínculo, com as mesmas colunas em todo tribunal; todo
                número pedido aparece. ``situacao`` é ``vinculado`` ou
                ``nao_informado``, quando a consulta não respondeu (o motivo
                fica em ``motivo_falha``) ou a página só traz o próprio
                processo; nunca ``sem_vinculo``, que o portal não declara.
                ``sentido`` é ``derivado``, no recurso com o número pedido ou
                cujo "Documento Origem" é ele; ``principal``, no processo de
                origem do agravo ou de outro que tem número próprio do
                tribunal; ou ``relacionado``, quando a busca lista o processo de
                outro número sem dizer a origem (o segredo de justiça).
                ``tipo`` é ``recurso``, ``cumprimento`` ou ``outro``, só pela
                classe. ``processo_vinculado`` é o CNJ do outro processo, ou o
                número antigo do principal, se a página só traz esse. O recurso
                com o número pedido traz esse mesmo número e se distingue por
                ``id_vinculado``, o número TJMG (``1.0000.26.149284-7/001``).
                ``relacao`` é o campo da página, com o tipo do
                documento de origem, e ``data``, a do cadastramento. As falhas
                saem também num ``UserWarning``. Com a consulta fora do ar (o
                portal diz que todo dia, das 23h às 3h), o lote para, e o aviso
                diz isso.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmg = jus.scraper("tjmg")
            >>> df = tjmg.vinculos("5000344-57.2025.8.13.0461")
            >>> df[["sentido", "tipo", "id_vinculado", "classe"]]
        """
        inp = _schemas_gerais.InputVinculos.model_validate({"processos": processos, "retomada": retomada})
        # Pelo repr: a entrada inválida da coleção pode ser de qualquer tipo.
        numeros = list({repr(numero): numero for numero in map(cnj_da_entrada, inp.processos)}.values())
        parada = ""
        consulta = _consulta_vinculos()

        def baixar(pasta: Retomada | None) -> list[dict]:
            nonlocal parada
            itens, parada = _cposg_download_mod.baixar_numeros(
                numeros,
                self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=pasta,
                consulta=consulta,
            )
            return itens

        baixar_com_retomada = _pagination.baixar_com_retomada
        tabela_da_retomada = _pagination.tabela_da_retomada
        tabela = tabela_da_retomada(
            baixar_com_retomada(
                inp,
                tribunal="TJMG",
                metodo="vinculos",
                opcoes=_retomada_mod.OpcoesDaPasta(unidade="item"),
                baixar=baixar,
            ),
            lambda itens: _tabelas.juntar_tabelas(
                map(_vinculos_parse_mod.vinculos_do_item, itens), _vinculos_mod.tabela_de_vinculos([])
            ),
            tribunal="TJMG",
            metodo="vinculos",
        )
        _cposg_download_mod.avisar_falhas_do_lote(
            _cposg_download_mod.falhas_da_tabela(tabela), parada, "TJMGScraper.vinculos", consulta=consulta
        )
        return tabela
