"""O eproc no TJSP: a busca do ``cjpg`` e do ``cjsg``, as pastas, a junção com o eSAJ e o inteiro teor do acórdão.

:class:`EprocTJSPMixin` dá ao :class:`~juscraper.courts.tjsp.client.TJSPScraper`
a busca no eproc, que o ``fonte`` dos métodos públicos escolhe. Cada fonte tem a
sua pasta: com ``fonte="eproc"`` ou ``"ambos"``, o que é do eproc vai para a
subpasta ``eproc`` (do download ou da ``retomada``), e o do eSAJ, com
``"ambos"``, para a ``esaj``; com ``fonte="esaj"``, o eSAJ fica na pasta, como
antes. O ``*_parse`` lê as duas subpastas, cada uma com o seu leitor, e a pasta
sem elas como a do eSAJ.
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from juscraper.common.sob_demanda import modulo_sob_demanda, pd

from ....common.avisos import avisar
from ....common.contagem_previa import TotalDeResultados, avisar_dos_ignorados, avisar_se_inexato, somar_totais
from ....core.exceptions import BotChallengeBlockedError, ColetaParcialError, PastaRecusadaError
from ..._esaj.base import EsajSearchScraper
from ..exceptions import DecisoesNoEprocWarning

if TYPE_CHECKING:
    import requests
    from pydantic import BaseModel

    from ....common import datas as _datas
    from ....core import download as _core_download
    from ....utils import pagination as _pagination
    from ....utils import params as _params
    from ....utils.divisao import coleta as _divisao_coleta
    from ....utils.pagination import Retomada
    from ..._esaj import download as _esaj_download
    from ..._esaj import janelas as _esaj_janelas
    from ..._esaj import parse as _esaj_parse
    from ..._esaj.janelas import BuscaDoEsaj
    from .. import cobertura as _cobertura
    from .. import duas_consultas as _duas_consultas
    from ..schemas import InputCJPGTJSP, InputCJSGTJSP
    from . import acordao as _eproc_acordao
    from . import busca as _eproc_busca
    from . import coleta as _eproc_coleta
    from . import filtros as _eproc_filtros
    from . import parse as _eproc_parse
    from . import schemas as _schemas
    from .busca import BuscaNoEproc, Periodo
    from .parse import Endpoint, PaginaDoEproc
    from .schemas import InputCJPGEprocTJSP, InputCJSGEprocTJSP
else:
    _datas = modulo_sob_demanda("juscraper.common.datas")
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _divisao_coleta = modulo_sob_demanda("juscraper.utils.divisao.coleta")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _esaj_download = modulo_sob_demanda("juscraper.courts._esaj.download")
    _esaj_janelas = modulo_sob_demanda("juscraper.courts._esaj.janelas")
    _esaj_parse = modulo_sob_demanda("juscraper.courts._esaj.parse")
    _cobertura = modulo_sob_demanda("juscraper.courts.tjsp.cobertura")
    _duas_consultas = modulo_sob_demanda("juscraper.courts.tjsp.duas_consultas")
    _eproc_acordao = modulo_sob_demanda("juscraper.courts.tjsp.eproc.acordao")
    _eproc_busca = modulo_sob_demanda("juscraper.courts.tjsp.eproc.busca")
    _eproc_coleta = modulo_sob_demanda("juscraper.courts.tjsp.eproc.coleta")
    _eproc_filtros = modulo_sob_demanda("juscraper.courts.tjsp.eproc.filtros")
    _eproc_parse = modulo_sob_demanda("juscraper.courts.tjsp.eproc.parse")
    _schemas = modulo_sob_demanda("juscraper.courts.tjsp.eproc.schemas")

logger = logging.getLogger("juscraper.tjsp.eproc")


class ChamadaPublica(NamedTuple):
    """Os argumentos do ``cjpg_download`` ou do ``cjsg_download`` públicos, como chegaram."""

    pesquisa: str
    paginas: object
    diretorio: str | Path | None
    kwargs: dict


SUBPASTAS = ("esaj", "eproc")
"""As subpastas de cada fonte, no download e na ``retomada`` com ``fonte="eproc"`` ou ``"ambos"``."""


def juntar_fontes(tabelas: list[pd.DataFrame]) -> pd.DataFrame:
    """As tabelas das fontes, uma depois da outra, com as colunas de todas (vazia na fonte que não a tem)."""
    colunas = list(dict.fromkeys(coluna for tabela_ in tabelas for coluna in tabela_.columns))
    cheias = [tabela_ for tabela_ in tabelas if not tabela_.empty]
    return pd.concat(cheias or tabelas, ignore_index=True).reindex(columns=colunas)


def recusar_pasta_do_esaj(pasta: Path) -> None:
    """Recusa a pasta de ``retomada`` só do eSAJ como pasta de ``fonte="eproc"`` ou ``"ambos"``, antes da rede."""
    if _pagination.e_pasta_de_retomada(pasta):
        raise PastaRecusadaError(
            f"A pasta de retomada {pasta} guarda uma coleta com fonte='esaj'. Com fonte='eproc' ou 'ambos', a "
            "retomada usa as subpastas 'eproc' e 'esaj'; use outra pasta. Nada foi apagado."
        )


_MARCA_DO_EPROC = b'id="frmJurisprudenciaResultado"'
"""O formulário da página de resultados do eproc: marca a resposta dele, que o ``*_parse`` lê sem o eSAJ."""

_FILTRO_NA_PASTA = "filtro_de_facetas"
"""A anotação da pasta de ``retomada`` com os valores de faceta achados na primeira sessão."""


class EprocTJSPMixin(EsajSearchScraper):
    """O eproc do TJSP: a busca, para o ``fonte`` do ``cjpg`` e do ``cjsg``, e o inteiro teor do acórdão."""

    def _resposta_do_eproc(self, metodo: str, url: str, **kwargs: Any) -> requests.Response:
        """Um pedido a ``sleep_time`` do anterior, ou ao mínimo do eproc; o que o firewall recusa se repete uma vez.

        O firewall ora recusa um pedido isolado, ora bloqueia o IP por horas. A repetição, depois de
        :data:`~.busca.ESPERA_DEPOIS_DA_RECUSA`, separa os dois; a segunda recusa seguida levanta.
        """
        intervalo = self.intervalo_entre_pedidos
        pedir = partial(
            self._request_with_retry, metodo, url, perfil="eproc", on_response=_eproc_busca.conferir_bloqueio, **kwargs
        )
        with intervalo.pedido(max(self.sleep_time, _eproc_busca.INTERVALO_MINIMO_DO_EPROC)):
            try:
                return pedir()
            except BotChallengeBlockedError:
                logger.warning(
                    "%s eproc: o firewall do portal recusou o pedido (HTTP 403). O juscraper espera %.0f minutos e "
                    "repete uma vez; se for recusado de novo, a coleta para.",
                    _eproc_parse.TRIBUNAL,
                    _eproc_busca.ESPERA_DEPOIS_DA_RECUSA / 60,
                )
            intervalo.marcar_pedido()
            # dentro do outro: nenhuma thread pede durante a espera
            with intervalo.pedido(_eproc_busca.ESPERA_DEPOIS_DA_RECUSA):
                return pedir()

    def _pedir_ao_eproc(self, corpo: list[tuple[str, str]]) -> bytes:
        """O ``POST`` da busca."""
        return self._resposta_do_eproc("POST", _eproc_busca.URL, data=corpo).content

    def baixar_acordao_eproc(self, id_jurisprudencia: str, diretorio: str | Path | None = None) -> str:
        """Baixa o inteiro teor de uma decisão do eproc, em HTML, como o portal o serve.

        Nos acórdãos, o :meth:`cjsg` com ``fonte="eproc"`` traz só a ementa e o
        resultado; aqui vêm também o relatório, os votos e, quando há, o
        extrato da ata. Vale também para as monocráticas, cujo texto a busca
        já traz. O portal entrega uma página HTML (ISO-8859-1), e não um PDF, com
        os nomes de pessoas físicas ocultados por ele. O arquivo é gravado como
        veio; o texto sai, por exemplo, com
        ``juscraper.common.texto.html_para_texto``.

        Um pedido por documento, a 3 s ou mais do anterior (``sleep_time``, se
        maior). O arquivo que já está no destino volta sem pedido.

        Args:
            id_jurisprudencia: Coluna ``id_jurisprudencia`` do :meth:`cjsg`, em
                texto: são 30 dígitos, que um número arredonda.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                HTML vai para ``<diretorio>/acordaos/<id_jurisprudencia>.html``.

        Raises:
            EntradaInvalidaError: ``id_jurisprudencia`` vazio ou sem os 30
                dígitos; antes do pedido. Subclasse de ``ValueError``.
            PaginaInesperadaError: O portal respondeu com outra página, como a
                de erro, que ele dá ao id que não conhece; nada é gravado.
            BotChallengeBlockedError: O portal recusou o pedido duas vezes, com 5 minutos entre elas.

        Returns:
            Caminho do HTML gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.cjsg("usucapião", fonte="eproc", paginas=1)
            >>> caminho = tjsp.baixar_acordao_eproc(df["id_jurisprudencia"].iloc[0])
        """
        codigo = _eproc_acordao.id_da_linha(id_jurisprudencia)
        destino = Path(diretorio or self.download_path) / "acordaos" / f"{codigo}.html"
        return _core_download.baixar_arquivo(
            destino,
            lambda: _eproc_acordao.conteudo_do_documento(
                self._resposta_do_eproc("GET", f"{_eproc_acordao.URL_DO_DOCUMENTO}{codigo}"), codigo
            ),
        )

    @staticmethod
    def _entrada_do_eproc(endpoint: Endpoint, inp: BaseModel) -> InputCJPGEprocTJSP | InputCJSGEprocTJSP:
        """Os campos que o eproc entende, com a ``retomada`` na subpasta ``eproc``."""
        modelo: type[InputCJPGEprocTJSP | InputCJSGEprocTJSP] = (
            _schemas.InputCJPGEprocTJSP if endpoint == "cjpg" else _schemas.InputCJSGEprocTJSP
        )
        dados = inp.model_dump(include=set(modelo.model_fields))
        dados["retomada"] = _duas_consultas.subpasta(getattr(inp, "retomada", None), "eproc")
        entrada = modelo.model_validate(dados)
        entrada.registrar_fins_abertos(getattr(inp, "fins_abertos", {}))
        return entrada

    @staticmethod
    def _busca_no_eproc(inp: InputCJPGEprocTJSP | InputCJSGEprocTJSP) -> BuscaNoEproc:
        if isinstance(inp, _schemas.InputCJPGEprocTJSP):
            tipos = {None: None, "sentenca": _eproc_busca.TIPO_SENTENCA, "monocratica": _eproc_busca.TIPO_MONOCRATICA}
            return _eproc_busca.BuscaNoEproc(
                (_eproc_busca.ORIGEM_PRIMEIRO_GRAU,),
                inp.pesquisa,
                (inp.id_processo or "").strip(),
                tipos[inp.tipo_decisao],
            )
        origens = {
            "segundo_grau": _eproc_busca.ORIGEM_SEGUNDO_GRAU,
            "turma_recursal": _eproc_busca.ORIGEM_COLEGIO_RECURSAL,
        }
        return _eproc_busca.BuscaNoEproc(
            tuple(origens[instancia] for instancia in inp.instancias),
            inp.pesquisa,
            (inp.numero_recurso or "").strip(),
            _eproc_busca.TIPO_ACORDAO if inp.tipo_decisao == "acordao" else _eproc_busca.TIPO_MONOCRATICA,
        )

    @staticmethod
    def _julgamento_no_eproc(inp: InputCJPGEprocTJSP | InputCJSGEprocTJSP) -> Periodo:
        """O intervalo pedido, com o início levado ao :data:`~.busca.PISO`: antes dele, o eproc não tem decisão."""
        inicio = _datas.ler_data_usuario(inp.data_julgamento_inicio)
        fim = _datas.ler_data_usuario(inp.data_julgamento_fim)
        return _eproc_busca.Periodo(None if inicio is None else max(inicio, _eproc_busca.PISO), fim)

    def _primeiras_do_eproc(self, busca: BuscaNoEproc, periodo: Periodo) -> PaginaDoEproc:
        """A resposta mais leve da busca (10 decisões), para o total e as facetas, que vêm inteiros nela."""
        return _eproc_parse.ler_pagina(
            self._pedir_ao_eproc(_eproc_busca.corpo_da_busca(busca, periodo, tamanho=10)), url=_eproc_busca.URL
        )

    def _com_filtro(
        self,
        endpoint: Endpoint,
        entrada: InputCJPGEprocTJSP | InputCJSGEprocTJSP,
        periodo: Periodo,
        retomada: Retomada | None = None,
    ) -> BuscaNoEproc:
        """A busca com os filtros por nome levados aos valores das facetas dela, num pedido a mais.

        Com ``retomada``, a pasta guarda os valores, e depois da primeira
        contagem as sessões seguintes os repetem, sem outro pedido: a grafia
        nova que entrasse na faceta no meio da coleta valeria só em parte dos
        pedaços. Antes dela, os nomes são procurados de novo, para que a
        contagem seja conferida.
        """
        busca = self._busca_no_eproc(entrada)
        pedidos = _eproc_filtros.nomes_pedidos(endpoint, entrada)
        if not pedidos:
            return busca
        contada = retomada is not None and retomada.total() is not None
        gravado = retomada.parte(_FILTRO_NA_PASTA).anotacao() if retomada is not None and contada else None
        if isinstance(gravado, dict):
            return replace(
                busca,
                filtro=_eproc_busca.FiltroDeFacetas({campo: tuple(nomes) for campo, nomes in gravado.items()}),
            )
        filtro = _eproc_filtros.resolver_filtro(endpoint, pedidos, self._primeiras_do_eproc(busca, periodo))
        if retomada is not None:
            retomada.parte(_FILTRO_NA_PASTA).anotar(dict(filtro.valores))
        return replace(busca, filtro=filtro)

    def _resposta_leve(
        self, endpoint: Endpoint, entrada: InputCJPGEprocTJSP | InputCJSGEprocTJSP
    ) -> PaginaDoEproc:
        """As primeiras decisões da busca com os filtros pelo nome, conferidos; vazia, sem pedido, antes do eproc."""
        periodo = self._julgamento_no_eproc(entrada)
        if _antes_do_eproc(periodo):
            return _eproc_parse.PaginaDoEproc(0, [])
        busca = self._com_filtro(endpoint, entrada, periodo)
        pagina = self._primeiras_do_eproc(busca, periodo)
        _eproc_filtros.conferir_filtro(busca.filtro, pagina.total)
        return pagina

    def _contar_no_eproc(self, endpoint: Endpoint, inp: BaseModel) -> TotalDeResultados:
        """O total da busca no eproc (o ``count_only``): um pedido, e mais um com filtro pelo nome."""
        return TotalDeResultados(self._resposta_leve(endpoint, self._entrada_do_eproc(endpoint, inp)).total)

    def listar_facetas_eproc(self, pesquisa: str = "", *, grau: str = "1", **kwargs: Any) -> pd.DataFrame:
        """Lista os assuntos, classes, órgãos e magistrados de uma busca no eproc do TJSP, com as contagens.

        São os nomes que os filtros ``assunto_eproc``, ``classe_eproc``,
        ``vara_eproc``, ``orgao_julgador_eproc`` e ``relator_eproc`` de
        :meth:`cjpg` e :meth:`cjsg` aceitam. O portal não publica a lista à
        parte: ela sai da própria busca e só traz o que tem alguma decisão
        nela. O mesmo tema costuma aparecer com vários nomes ("Usucapião
        Extraordinária", "Usucapião Extraordinária (Direito Civil)"); quem
        filtra por um só perde as decisões dos outros.

        Args:
            pesquisa: Termo livre, como no :meth:`cjpg` e no :meth:`cjsg`.
            grau: ``"1"``, as decisões do :meth:`cjpg`; ``"2"``, as do
                :meth:`cjsg`, do tribunal e do Colégio Recursal (só as de um,
                com ``turmas_recursais=False`` ou ``segundo_grau=False``).
            **kwargs: Os filtros do eproc de :meth:`cjpg` ou de :meth:`cjsg`,
                como ``data_julgamento_inicio`` e ``tipo_decisao``. Com um
                filtro pelo nome, as listas dos outros campos contam só as
                decisões dele, e a do próprio campo vem inteira, como no
                portal.

        Returns:
            Uma linha por valor, com ``filtro`` (o parâmetro que o recebe),
                ``valor`` e ``n`` (decisões), na ordem do portal, da maior
                contagem para a menor; vazia quando a busca não acha nada.

        Raises:
            TypeError: Quando um filtro desconhecido é passado, ou ``paginas``,
                ``retomada``, ``count_only`` ou ``auto_chunk``, que não valem aqui.
            ValueError: Quando ``grau`` não é ``"1"`` nem ``"2"``, quando
                falta o termo, o número e a data, ou quando um filtro pelo
                nome não existe na busca.
            BotChallengeBlockedError: Quando o portal recusa o pedido duas vezes, com 5 minutos entre elas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> facetas = tjsp.listar_facetas_eproc("usucapião", data_julgamento_inicio="01/12/2026")
            >>> assuntos = facetas[facetas["filtro"] == "assunto_eproc"]
            >>> nomes = assuntos.loc[assuntos["valor"].str.contains("Usucapião"), "valor"].tolist()
            >>> df = tjsp.cjpg("usucapião", fonte="eproc", assunto_eproc=nomes,
            ...                data_julgamento_inicio="01/12/2026")
        """
        if grau not in ("1", "2"):
            raise ValueError(f'grau deve ser "1" ou "2", recebido {grau!r}.')
        if sem_uso := sorted({"paginas", "retomada", "count_only", "auto_chunk", "fonte"} & kwargs.keys()):
            raise TypeError(f"listar_facetas_eproc() não aceita {', '.join(sem_uso)}: ele só lê as facetas da busca.")
        endpoint: Endpoint = "cjpg" if grau == "1" else "cjsg"
        entrada = self._entrada_do_eproc(
            endpoint, self._entrada_por_fonte(endpoint, pesquisa, None, {**kwargs, "fonte": "eproc"})
        )
        return _eproc_filtros.tabela_das_facetas(endpoint, self._resposta_leve(endpoint, entrada))

    def _baixar_no_eproc(
        self, endpoint: Endpoint, inp: BaseModel, pasta_bruta: Path | None = None
    ) -> list[dict] | str:
        """A coleta no eproc: as linhas, ou, com ``retomada``, a subpasta ``eproc`` dela.

        Com ``paginas=None`` e ``auto_chunk=True``, a busca inteira, partida em
        pedaços de até 100 (:class:`~.coleta.ColetaNoEproc`); senão, as páginas
        pedidas, pelo laço comum, com o teto na página 1
        (:func:`~.coleta.baixar_paginas_do_eproc`). Com ``pasta_bruta``, as
        respostas vão para ela como vieram, e não para as linhas.
        """
        entrada = self._entrada_do_eproc(endpoint, inp)
        periodo = self._julgamento_no_eproc(entrada)
        integral = entrada.paginas_normalizadas is None and entrada.auto_chunk

        def baixar(retomada: Retomada | None) -> list[dict]:
            if not integral:
                if _antes_do_eproc(periodo):
                    return []
                busca = self._com_filtro(endpoint, entrada, periodo, retomada)
                buscar = partial(
                    _eproc_coleta.pagina_do_eproc, self._pedir_ao_eproc, busca, periodo, pasta_bruta=pasta_bruta,
                )
                return _eproc_coleta.baixar_paginas_do_eproc(
                    buscar, entrada.paginas_normalizadas, ler=_eproc_parse.ler_tabela, retomada=retomada,
                )
            ultimo = periodo.fim or _divisao_coleta.hoje()
            if retomada is not None and periodo.fim is None:
                # Sem fim, a busca vai até o dia da primeira sessão da pasta, e não até hoje.
                ultimo = _eproc_coleta.dia_da_pasta(retomada.fixar_fim(ultimo.isoformat()))
            primeiro = periodo.inicio or _eproc_busca.PISO
            if ultimo < primeiro:
                return []
            busca = self._com_filtro(endpoint, entrada, _eproc_busca.Periodo(primeiro, ultimo), retomada)
            coleta = _eproc_coleta.ColetaNoEproc(
                self._pedir_ao_eproc, busca, primeiro, ultimo, pasta_bruta=pasta_bruta
            )
            return coleta.coletar(retomada, _eproc_parse.ler_tabela)

        try:
            return _pagination.baixar_com_retomada(
                entrada, tribunal=_eproc_parse.TRIBUNAL, metodo=f"{endpoint}_eproc", baixar=baixar
            )
        except ColetaParcialError as erro:
            erro.ajustar_resultado(lambda linhas: _eproc_parse.tabela_do_eproc(endpoint, linhas))
            raise

    def _buscar_no_eproc(self, endpoint: Endpoint, inp: BaseModel) -> pd.DataFrame:
        """A tabela da busca no eproc, com as colunas do endpoint e ``fonte``."""
        brutos = self._baixar_no_eproc(endpoint, inp)
        linhas = _pagination.tabela_da_retomada(
            brutos, _eproc_parse.ler_tabela, tribunal=_eproc_parse.TRIBUNAL, metodo=f"{endpoint}_eproc"
        )
        return _eproc_parse.tabela_do_eproc(endpoint, linhas)

    @staticmethod
    def _ler_pasta_do_eproc(endpoint: Endpoint, pasta: Path) -> pd.DataFrame:
        """A subpasta ``eproc`` (ou um arquivo dela): a da ``retomada`` ou a das respostas baixadas.

        As respostas baixadas são lidas como as do eSAJ (:func:`~juscraper.courts._esaj.parse.ler_diretorio`).

        Raises:
            ColetaParcialError: Quando parte das respostas não pode ser lida;
                ``.resultado`` traz a tabela das demais.
        """
        if _pagination.e_pasta_de_retomada(pasta):
            linhas = _pagination.tabela_da_retomada(
                str(pasta), _eproc_parse.ler_tabela, tribunal=_eproc_parse.TRIBUNAL, metodo=f"{endpoint}_eproc"
            )
            return _eproc_parse.tabela_do_eproc(endpoint, linhas)
        try:
            lidas = _esaj_parse.ler_arquivo_ou_diretorio(
                pasta,
                _ler_resposta,
                list(_eproc_parse.COLUNAS),
                endpoint=f"{_eproc_parse.TRIBUNAL} eproc {endpoint}_parse",
            )
        except ColetaParcialError as erro:
            erro.ajustar_resultado(lambda linhas: _eproc_parse.tabela_do_eproc(endpoint, linhas))
            raise
        return _eproc_parse.tabela_do_eproc(endpoint, lidas)

    def _ler_por_fonte(
        self, endpoint: Endpoint, path: str | Path, ler_do_esaj: Callable[[str | Path], pd.DataFrame]
    ) -> pd.DataFrame:
        """O ``*_parse``: o arquivo ou a pasta do eproc, as subpastas de cada fonte, ou o eSAJ, como antes."""
        caminho = Path(path)
        if _e_do_eproc(caminho, endpoint):
            return self._ler_pasta_do_eproc(endpoint, caminho)
        subpastas = [nome for nome in SUBPASTAS if (caminho / nome).is_dir()] if caminho.is_dir() else []
        if not subpastas:
            return _eproc_parse.com_fonte(ler_do_esaj(path), "esaj")
        recusar_pasta_do_esaj(caminho)
        leitores = {"esaj": lambda pasta: _eproc_parse.com_fonte(ler_do_esaj(pasta), "esaj"),
                    "eproc": lambda pasta: self._ler_pasta_do_eproc(endpoint, pasta)}
        return juntar_fontes([leitores[nome](caminho / nome) for nome in subpastas])

    @staticmethod
    def _do_esaj(chamar: Callable[[], pd.DataFrame | TotalDeResultados]) -> pd.DataFrame | TotalDeResultados:
        """O resultado do eSAJ com a coluna ``fonte``, também no ``.resultado`` da coleta parcial."""
        try:
            resultado = chamar()
        except ColetaParcialError as erro:
            erro.ajustar_resultado(lambda linhas: _eproc_parse.com_fonte(linhas, "esaj"))
            raise
        return resultado if isinstance(resultado, int) else _eproc_parse.com_fonte(resultado, "esaj")

    def _juntar_com_o_esaj(
        self, endpoint: Endpoint, inp: BaseModel, do_esaj: Callable[[], pd.DataFrame | TotalDeResultados]
    ) -> pd.DataFrame | TotalDeResultados:
        """``fonte="ambos"``: o eSAJ e depois o eproc, somados, sem tirar a decisão que estiver nos dois.

        A falha no eproc depois do eSAJ sai como ``ColetaParcialError``, com as
        linhas do eSAJ (e as do eproc já baixadas) em ``.resultado``.
        """
        esaj = self._do_esaj(do_esaj)
        if isinstance(esaj, TotalDeResultados):
            total = somar_totais([esaj, self._contar_no_eproc(endpoint, inp)])
            return avisar_se_inexato(f"{type(self).__name__}.{endpoint}(count_only=True)", total)
        return _duas_consultas.somar_a_segunda(
            esaj, lambda: self._buscar_no_eproc(endpoint, inp), lambda eproc: juntar_fontes([esaj, eproc]),
            "a busca no eSAJ terminou, e a do eproc parou", "eSAJ",
        )

    def _schema_da_busca(self, endpoint: Endpoint) -> type[InputCJPGTJSP | InputCJSGTJSP]:
        """O schema público do ``endpoint`` (o ``INPUT_CJPG`` ou o ``INPUT_CJSG`` do raspador)."""
        raise NotImplementedError

    def _entrada_por_fonte(
        self, endpoint: Endpoint, pesquisa: str, paginas: object, kwargs: dict, *, sufixo: str = ""
    ) -> InputCJPGTJSP | InputCJSGTJSP:
        """A entrada validada pelo schema público, com ``fonte``, antes de qualquer pedido.

        A pasta de ``retomada`` só do eSAJ é recusada com ``fonte="eproc"`` ou
        ``"ambos"``, que usam as subpastas ``esaj`` e ``eproc``. O fim aberto
        é um só para as duas fontes (:func:`fins_da_chamada`), e o
        ``fins_abertos`` da entrada o leva à parte do eSAJ de ``"ambos"`` e à do
        eproc. A página além do teto do eproc é recusada aqui, antes da parte do
        eSAJ de ``"ambos"``. ``sufixo`` é ``"_download"`` na chamada do
        ``*_download``, para as mensagens de erro dizerem o método.
        """
        retomada = kwargs.get("retomada")
        if retomada is not None:
            recusar_pasta_do_esaj(Path(retomada))
        inp = _params.apply_input_pipeline_search(
            self._schema_da_busca(endpoint),
            f"{type(self).__name__}.{endpoint}{sufixo}()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=dict(kwargs),
            conferir_pesquisa=True,
            nullable_pesquisa=True,
            fins_da_retomada=fins_da_chamada(retomada),
        )
        _pagination.recusar_alem_do_teto(inp.paginas_normalizadas, 1, tribunal=f"{_eproc_parse.TRIBUNAL} eproc")
        return inp

    @staticmethod
    def _entrada_do_esaj(inp: InputCJPGTJSP | InputCJSGTJSP) -> InputCJPGTJSP | InputCJSGTJSP:
        """A entrada validada do TJSP ajustada para a parte do eSAJ de ``fonte="ambos"``.

        Usa ``model_copy`` para não reexecutar os validadores (o que repetiria
        avisos como o de ``max_passadas``) e preservar os campos com
        ``exclude=True`` (``max_passadas``, ``tentativas_no_zero``). A
        ``retomada`` passa à subpasta ``esaj``, e ``fins_abertos`` vai só com
        ela. ``auto_chunk`` volta ao default, como na busca só do eSAJ, que o
        tira antes do schema: a identidade da subpasta não muda com ele, e a
        divisão segue o da chamada (:meth:`_buscar_por_fonte`). No ``cjpg``, a
        data do julgamento, que só o eproc filtra, fica fora dela.
        """
        so_do_eproc = (
            {} if inp.FILTRO_DE_DATA == "data_julgamento"
            else {"data_julgamento_inicio": None, "data_julgamento_fim": None}
        )
        entrada = inp.model_copy(
            update={
                "retomada": _duas_consultas.subpasta(inp.retomada, "esaj"),
                "fonte": "esaj",
                "auto_chunk": True,
                **so_do_eproc,
            },
        )
        entrada.registrar_fins_abertos(inp.fins_abertos if inp.retomada is not None else {})
        return entrada

    def _buscar_por_fonte(
        self,
        busca: BuscaDoEsaj,
        pesquisa: str,
        paginas: object,
        kwargs: dict,
    ) -> pd.DataFrame | TotalDeResultados:
        """O ``cjpg``/``cjsg`` público: o eSAJ como antes, o eproc ou os dois, pelo ``fonte``.

        Só o eSAJ avisa, uma vez por chamada, que parte das decisões pedidas
        está no eproc (:class:`~juscraper.courts.tjsp.exceptions.DecisoesNoEprocWarning`):
        antes da contagem, da divisão em janelas e da validação, que pode
        recusar a entrada. Com ``"ambos"``, a entrada validada uma única vez
        em :meth:`_entrada_por_fonte` vai às duas fontes.
        """
        if kwargs.get("fonte", "esaj") == "esaj":
            if aviso := _cobertura.aviso_fora_do_esaj(busca.endpoint, kwargs):
                avisar(aviso, DecisoesNoEprocWarning)
            return self._do_esaj(lambda: self._run_search(busca, pesquisa=pesquisa, paginas=paginas, kwargs=kwargs))
        if kwargs.get("count_only", False):
            # Antes da validação, que leria da pasta o fim aberto da busca.
            avisar_dos_ignorados(paginas=paginas, retomada=kwargs.pop("retomada", None))
            paginas = None
        inp = self._entrada_por_fonte(busca.endpoint, pesquisa, paginas, kwargs)
        if inp.fonte == "eproc":
            if inp.count_only:
                return self._contar_no_eproc(busca.endpoint, inp)
            return self._buscar_no_eproc(busca.endpoint, inp)
        entrada_esaj = self._entrada_do_esaj(inp)
        intervalo = busca.intervalo_pedido(kwargs)
        return self._juntar_com_o_esaj(
            busca.endpoint,
            inp,
            lambda: self._executar_busca(
                busca,
                entrada_esaj,
                _esaj_janelas.validar_intervalo_do_esaj(entrada_esaj, dividir=inp.auto_chunk),
                intervalo=intervalo,
            ),
        )

    def _baixar_por_fonte(
        self,
        busca: BuscaDoEsaj,
        chamada: ChamadaPublica,
        do_esaj: Callable[..., str],
    ) -> str:
        """O ``*_download`` público: com ``fonte="eproc"`` ou ``"ambos"``, cada fonte na sua subpasta.

        Com ``fonte="esaj"``, delega a ``do_esaj`` (o ``*_download`` privado do
        eSAJ). Com ``"ambos"``, valida a entrada uma única vez e baixa a parte
        do eSAJ direto por :func:`~juscraper.courts._esaj.janelas.baixar_entrada`,
        sem passar outra vez pelo pipeline.
        """
        pesquisa, paginas, diretorio, kwargs = chamada
        if kwargs.get("fonte", "esaj") == "esaj":
            return do_esaj(pesquisa=pesquisa, paginas=paginas, diretorio=diretorio, **kwargs)
        inp = self._entrada_por_fonte(busca.endpoint, pesquisa, paginas, kwargs, sufixo="_download")
        _pagination.recusar_diretorio_com_retomada(diretorio, inp.retomada)
        entrada_esaj = self._entrada_do_esaj(inp) if inp.fonte == "ambos" else None
        if entrada_esaj is not None:
            _esaj_janelas.validar_intervalo_do_esaj(entrada_esaj, dividir=False)
        with contextlib.ExitStack() as pilha:
            if inp.retomada is not None:
                pasta, pasta_bruta, pasta_esaj = Path(inp.retomada), None, None
            else:
                pasta = pilha.enter_context(
                    _esaj_download.pasta_da_chamada(str(diretorio or self.download_path), busca.endpoint)
                )
                pasta_bruta, pasta_esaj = pasta / "eproc", pasta / "esaj"
            if entrada_esaj is not None:
                _esaj_janelas.baixar_entrada(busca, entrada_esaj, tribunal=self.tribunal_name, diretorio=pasta_esaj)
            self._baixar_no_eproc(busca.endpoint, inp, pasta_bruta=pasta_bruta)
        return str(pasta)


def _antes_do_eproc(periodo: Periodo) -> bool:
    """O fim pedido antes do :data:`~.busca.PISO`, a que o início foi levado: o eproc não tem decisão no intervalo."""
    return periodo.inicio is not None and periodo.fim is not None and periodo.fim < periodo.inicio


def fins_da_chamada(retomada: str | Path | None) -> dict[str, str]:
    """O fim aberto da ``retomada`` com ``fonte="eproc"`` ou ``"ambos"``: um só, lido uma vez, para as duas fontes.

    Vem da subpasta ``esaj``, a primeira que ``"ambos"`` grava, ou, sem ela,
    da ``eproc`` (a pasta começada com ``fonte="eproc"``). Lido de cada
    subpasta para a sua fonte, a parte do eSAJ e a do eproc podiam cobrir
    intervalos diferentes: a sessão seguinte que só achasse o fim numa delas
    completaria a outra com a data de hoje. No ``cjpg``, o filtro de cada fonte
    tem o seu nome, e o fim que a pasta guarda com um só vale para os dois.
    """
    fins = (
        _pagination.fins_abertos_da_pasta(_duas_consultas.subpasta(retomada, "esaj"))
        or _pagination.fins_abertos_da_pasta(_duas_consultas.subpasta(retomada, "eproc"))
    )
    fim = next(iter(fins.values()), None)
    return {"data_disponibilizacao_fim": fim, "data_julgamento_fim": fim, **fins} if fim else {}


def _ler_resposta(arquivo: Path) -> pd.DataFrame:
    """Uma resposta do eproc baixada pelo ``*_download``."""
    return _eproc_parse.ler_tabela(_eproc_parse.ler_pagina(arquivo.read_bytes(), url=str(arquivo)).linhas)


def _e_do_eproc(caminho: Path, endpoint: Endpoint) -> bool:
    """O arquivo ou a pasta do eproc passado direto ao ``*_parse``, pelo conteúdo, e não pelo nome."""
    if caminho.is_file():
        return _MARCA_DO_EPROC in caminho.read_bytes()
    if not caminho.is_dir():
        return False
    if _pagination.e_pasta_de_retomada(caminho):
        return _pagination.metodo_da_pasta(caminho) == f"{endpoint}_eproc"
    primeira = min(caminho.glob("*.html"), default=None)
    return primeira is not None and _MARCA_DO_EPROC in primeira.read_bytes()
