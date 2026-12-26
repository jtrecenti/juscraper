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

from juscraper.common.sob_demanda import pd

from ....common.avisos import avisar
from ....common.datas import ler_data_usuario
from ....core.download import baixar_arquivo
from ....core.exceptions import BotChallengeBlockedError, ColetaParcialError, PastaRecusadaError
from ....utils.divisao.coleta import hoje
from ....utils.pagination import (
    baixar_com_retomada,
    e_pasta_de_retomada,
    fins_abertos_da_pasta,
    metodo_da_pasta,
    recusar_alem_do_teto,
    recusar_diretorio_com_retomada,
    tabela_da_retomada,
)
from ....utils.params import apply_input_pipeline_search
from ..._esaj.base import EsajSearchScraper
from ..._esaj.download import pasta_da_chamada
from ..._esaj.janelas import BuscaDoEsaj, avisar_paginas_na_contagem, baixar_entrada, validar_intervalo_do_esaj
from ..._esaj.parse import ler_arquivo_ou_diretorio
from ..cobertura import aviso_fora_do_esaj
from ..duas_consultas import somar_a_segunda, subpasta
from ..exceptions import DecisoesNoEprocWarning
from .acordao import URL_DO_DOCUMENTO, conteudo_do_documento, id_da_linha
from .busca import (
    ESPERA_DEPOIS_DA_RECUSA,
    INTERVALO_MINIMO_DO_EPROC,
    ORIGEM_COLEGIO_RECURSAL,
    ORIGEM_PRIMEIRO_GRAU,
    ORIGEM_SEGUNDO_GRAU,
    PISO,
    TIPO_ACORDAO,
    TIPO_MONOCRATICA,
    TIPO_SENTENCA,
    URL,
    BuscaNoEproc,
    FiltroDeFacetas,
    Periodo,
    conferir_bloqueio,
    corpo_da_busca,
)
from .coleta import ColetaNoEproc, baixar_paginas_do_eproc, dia_da_pasta, pagina_do_eproc
from .filtros import conferir_filtro, nomes_pedidos, resolver_filtro, tabela_das_facetas
from .parse import COLUNAS, TRIBUNAL, Endpoint, PaginaDoEproc, com_fonte, ler_pagina, tabela_do_eproc
from .parse import ler_tabela as _ler_tabela
from .schemas import InputCJPGEprocTJSP, InputCJSGEprocTJSP

if TYPE_CHECKING:
    import requests
    from pydantic import BaseModel

    from ....utils.pagination import Retomada
    from ..schemas import InputCJPGTJSP, InputCJSGTJSP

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
    if e_pasta_de_retomada(pasta):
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
        pedir = partial(self._request_with_retry, metodo, url, perfil="eproc", on_response=conferir_bloqueio, **kwargs)
        with intervalo.pedido(max(self.sleep_time, INTERVALO_MINIMO_DO_EPROC)):
            try:
                return pedir()
            except BotChallengeBlockedError:
                logger.warning(
                    "%s eproc: o firewall do portal recusou o pedido (HTTP 403). O juscraper espera %.0f minutos e "
                    "repete uma vez; se for recusado de novo, a coleta para.", TRIBUNAL, ESPERA_DEPOIS_DA_RECUSA / 60,
                )
            intervalo.marcar_pedido()
            with intervalo.pedido(ESPERA_DEPOIS_DA_RECUSA):  # dentro do outro: nenhuma thread pede durante a espera
                return pedir()

    def _pedir_ao_eproc(self, corpo: list[tuple[str, str]]) -> bytes:
        """O ``POST`` da busca."""
        return self._resposta_do_eproc("POST", URL, data=corpo).content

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
        codigo = id_da_linha(id_jurisprudencia)
        destino = Path(diretorio or self.download_path) / "acordaos" / f"{codigo}.html"
        return baixar_arquivo(
            destino,
            lambda: conteudo_do_documento(self._resposta_do_eproc("GET", f"{URL_DO_DOCUMENTO}{codigo}"), codigo),
        )

    @staticmethod
    def _entrada_do_eproc(endpoint: Endpoint, inp: BaseModel) -> InputCJPGEprocTJSP | InputCJSGEprocTJSP:
        """Os campos que o eproc entende, com a ``retomada`` na subpasta ``eproc``."""
        modelo = InputCJPGEprocTJSP if endpoint == "cjpg" else InputCJSGEprocTJSP
        dados = inp.model_dump(include=set(modelo.model_fields))
        dados["retomada"] = subpasta(getattr(inp, "retomada", None), "eproc")
        entrada = modelo.model_validate(dados)
        entrada.registrar_fins_abertos(getattr(inp, "fins_abertos", {}))
        return entrada

    @staticmethod
    def _busca_no_eproc(inp: InputCJPGEprocTJSP | InputCJSGEprocTJSP) -> BuscaNoEproc:
        if isinstance(inp, InputCJPGEprocTJSP):
            tipos = {None: None, "sentenca": TIPO_SENTENCA, "monocratica": TIPO_MONOCRATICA}
            return BuscaNoEproc(
                (ORIGEM_PRIMEIRO_GRAU,), inp.pesquisa, (inp.id_processo or "").strip(), tipos[inp.tipo_decisao]
            )
        origens = {"segundo_grau": ORIGEM_SEGUNDO_GRAU, "turma_recursal": ORIGEM_COLEGIO_RECURSAL}
        return BuscaNoEproc(
            tuple(origens[instancia] for instancia in inp.instancias),
            inp.pesquisa,
            (inp.numero_recurso or "").strip(),
            TIPO_ACORDAO if inp.tipo_decisao == "acordao" else TIPO_MONOCRATICA,
        )

    @staticmethod
    def _julgamento_no_eproc(inp: InputCJPGEprocTJSP | InputCJSGEprocTJSP) -> Periodo:
        """O intervalo pedido, com o início levado ao :data:`~.busca.PISO`: antes dele, o eproc não tem decisão."""
        inicio, fim = ler_data_usuario(inp.data_julgamento_inicio), ler_data_usuario(inp.data_julgamento_fim)
        return Periodo(None if inicio is None else max(inicio, PISO), fim)

    def _primeiras_do_eproc(self, busca: BuscaNoEproc, periodo: Periodo) -> PaginaDoEproc:
        """A resposta mais leve da busca (10 decisões), para o total e as facetas, que vêm inteiros nela."""
        return ler_pagina(self._pedir_ao_eproc(corpo_da_busca(busca, periodo, tamanho=10)), url=URL)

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
        pedidos = nomes_pedidos(endpoint, entrada)
        if not pedidos:
            return busca
        contada = retomada is not None and retomada.total() is not None
        gravado = retomada.parte(_FILTRO_NA_PASTA).anotacao() if retomada is not None and contada else None
        if isinstance(gravado, dict):
            return replace(busca, filtro=FiltroDeFacetas({campo: tuple(nomes) for campo, nomes in gravado.items()}))
        filtro = resolver_filtro(endpoint, pedidos, self._primeiras_do_eproc(busca, periodo))
        if retomada is not None:
            retomada.parte(_FILTRO_NA_PASTA).anotar(dict(filtro.valores))
        return replace(busca, filtro=filtro)

    def _resposta_leve(
        self, endpoint: Endpoint, entrada: InputCJPGEprocTJSP | InputCJSGEprocTJSP
    ) -> PaginaDoEproc:
        """As primeiras decisões da busca com os filtros pelo nome, conferidos; vazia, sem pedido, antes do eproc."""
        periodo = self._julgamento_no_eproc(entrada)
        if _antes_do_eproc(periodo):
            return PaginaDoEproc(0, [])
        busca = self._com_filtro(endpoint, entrada, periodo)
        pagina = self._primeiras_do_eproc(busca, periodo)
        conferir_filtro(busca.filtro, pagina.total)
        return pagina

    def _contar_no_eproc(self, endpoint: Endpoint, inp: BaseModel) -> int:
        """O total da busca no eproc (o ``count_only``): um pedido, e mais um com filtro pelo nome."""
        return self._resposta_leve(endpoint, self._entrada_do_eproc(endpoint, inp)).total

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
        return tabela_das_facetas(endpoint, self._resposta_leve(endpoint, entrada))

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
                    pagina_do_eproc, self._pedir_ao_eproc, busca, periodo, pasta_bruta=pasta_bruta,
                )
                return baixar_paginas_do_eproc(
                    buscar, entrada.paginas_normalizadas, ler=_ler_tabela, retomada=retomada,
                )
            ultimo = periodo.fim or hoje()
            if retomada is not None and periodo.fim is None:
                # Sem fim, a busca vai até o dia da primeira sessão da pasta, e não até hoje.
                ultimo = dia_da_pasta(retomada.fixar_fim(ultimo.isoformat()))
            primeiro = periodo.inicio or PISO
            if ultimo < primeiro:
                return []
            busca = self._com_filtro(endpoint, entrada, Periodo(primeiro, ultimo), retomada)
            coleta = ColetaNoEproc(self._pedir_ao_eproc, busca, primeiro, ultimo, pasta_bruta=pasta_bruta)
            return coleta.coletar(retomada, _ler_tabela)

        try:
            return baixar_com_retomada(entrada, tribunal=TRIBUNAL, metodo=f"{endpoint}_eproc", baixar=baixar)
        except ColetaParcialError as erro:
            erro.ajustar_resultado(lambda linhas: tabela_do_eproc(endpoint, linhas))
            raise

    def _buscar_no_eproc(self, endpoint: Endpoint, inp: BaseModel) -> pd.DataFrame:
        """A tabela da busca no eproc, com as colunas do endpoint e ``fonte``."""
        brutos = self._baixar_no_eproc(endpoint, inp)
        linhas = tabela_da_retomada(brutos, _ler_tabela, tribunal=TRIBUNAL, metodo=f"{endpoint}_eproc")
        return tabela_do_eproc(endpoint, linhas)

    @staticmethod
    def _ler_pasta_do_eproc(endpoint: Endpoint, pasta: Path) -> pd.DataFrame:
        """A subpasta ``eproc`` (ou um arquivo dela): a da ``retomada`` ou a das respostas baixadas.

        As respostas baixadas são lidas como as do eSAJ (:func:`~juscraper.courts._esaj.parse.ler_diretorio`).

        Raises:
            ColetaParcialError: Quando parte das respostas não pode ser lida;
                ``.resultado`` traz a tabela das demais.
        """
        if e_pasta_de_retomada(pasta):
            linhas = tabela_da_retomada(str(pasta), _ler_tabela, tribunal=TRIBUNAL, metodo=f"{endpoint}_eproc")
            return tabela_do_eproc(endpoint, linhas)
        try:
            lidas = ler_arquivo_ou_diretorio(
                pasta, _ler_resposta, list(COLUNAS), endpoint=f"{TRIBUNAL} eproc {endpoint}_parse",
            )
        except ColetaParcialError as erro:
            erro.ajustar_resultado(lambda linhas: tabela_do_eproc(endpoint, linhas))
            raise
        return tabela_do_eproc(endpoint, lidas)

    def _ler_por_fonte(
        self, endpoint: Endpoint, path: str | Path, ler_do_esaj: Callable[[str | Path], pd.DataFrame]
    ) -> pd.DataFrame:
        """O ``*_parse``: o arquivo ou a pasta do eproc, as subpastas de cada fonte, ou o eSAJ, como antes."""
        caminho = Path(path)
        if _e_do_eproc(caminho, endpoint):
            return self._ler_pasta_do_eproc(endpoint, caminho)
        subpastas = [nome for nome in SUBPASTAS if (caminho / nome).is_dir()] if caminho.is_dir() else []
        if not subpastas:
            return com_fonte(ler_do_esaj(path), "esaj")
        recusar_pasta_do_esaj(caminho)
        leitores = {"esaj": lambda pasta: com_fonte(ler_do_esaj(pasta), "esaj"),
                    "eproc": lambda pasta: self._ler_pasta_do_eproc(endpoint, pasta)}
        return juntar_fontes([leitores[nome](caminho / nome) for nome in subpastas])

    @staticmethod
    def _do_esaj(chamar: Callable[[], pd.DataFrame | int]) -> pd.DataFrame | int:
        """O resultado do eSAJ com a coluna ``fonte``, também no ``.resultado`` da coleta parcial."""
        try:
            resultado = chamar()
        except ColetaParcialError as erro:
            erro.ajustar_resultado(lambda linhas: com_fonte(linhas, "esaj"))
            raise
        return resultado if isinstance(resultado, int) else com_fonte(resultado, "esaj")

    def _juntar_com_o_esaj(
        self, endpoint: Endpoint, inp: BaseModel, do_esaj: Callable[[], pd.DataFrame | int]
    ) -> pd.DataFrame | int:
        """``fonte="ambos"``: o eSAJ e depois o eproc, somados, sem tirar a decisão que estiver nos dois.

        A falha no eproc depois do eSAJ sai como ``ColetaParcialError``, com as
        linhas do eSAJ (e as do eproc já baixadas) em ``.resultado``.
        """
        esaj = self._do_esaj(do_esaj)
        if isinstance(esaj, int):
            return esaj + self._contar_no_eproc(endpoint, inp)
        return somar_a_segunda(
            esaj, lambda: self._buscar_no_eproc(endpoint, inp), lambda eproc: juntar_fontes([esaj, eproc]),
            "a busca no eSAJ terminou, e a do eproc parou", "eSAJ",
        )

    def _schema_da_busca(self, endpoint: Endpoint) -> type[InputCJPGTJSP | InputCJSGTJSP]:
        """O schema público do ``endpoint`` (o ``INPUT_CJPG`` ou o ``INPUT_CJSG`` do raspador)."""
        raise NotImplementedError

    def _entrada_por_fonte(
        self, endpoint: Endpoint, pesquisa: str, paginas: object, kwargs: dict
    ) -> InputCJPGTJSP | InputCJSGTJSP:
        """A entrada validada pelo schema público, com ``fonte``, antes de qualquer pedido.

        A pasta de ``retomada`` só do eSAJ é recusada com ``fonte="eproc"`` ou
        ``"ambos"``, que usam as subpastas ``esaj`` e ``eproc``. O fim aberto
        é um só para as duas fontes (:func:`fins_da_chamada`), e o
        ``fins_abertos`` da entrada o leva à parte do eSAJ de ``"ambos"`` e à do
        eproc. A página além do teto do eproc é recusada aqui, antes da parte do
        eSAJ de ``"ambos"``.
        """
        retomada = kwargs.get("retomada")
        if retomada is not None:
            recusar_pasta_do_esaj(Path(retomada))
        inp = apply_input_pipeline_search(
            self._schema_da_busca(endpoint),
            f"{type(self).__name__}.{endpoint}()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=dict(kwargs),
            conferir_pesquisa=True,
            nullable_pesquisa=True,
            fins_da_retomada=fins_da_chamada(retomada),
        )
        if not inp.count_only:
            recusar_alem_do_teto(inp.paginas_normalizadas, 1, tribunal=f"{TRIBUNAL} eproc")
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
            update={"retomada": subpasta(inp.retomada, "esaj"), "fonte": "esaj", "auto_chunk": True, **so_do_eproc},
        )
        entrada.registrar_fins_abertos(inp.fins_abertos if inp.retomada is not None else {})
        return entrada

    def _buscar_por_fonte(
        self,
        busca: BuscaDoEsaj,
        pesquisa: str,
        paginas: object,
        kwargs: dict,
    ) -> pd.DataFrame | int:
        """O ``cjpg``/``cjsg`` público: o eSAJ como antes, o eproc ou os dois, pelo ``fonte``.

        Só o eSAJ avisa, uma vez por chamada, que parte das decisões pedidas
        está no eproc (:class:`~juscraper.courts.tjsp.exceptions.DecisoesNoEprocWarning`):
        antes da contagem, da divisão em janelas e da validação, que pode
        recusar a entrada. Com ``"ambos"``, a entrada validada uma única vez
        em :meth:`_entrada_por_fonte` vai às duas fontes.
        """
        if kwargs.get("fonte", "esaj") == "esaj":
            if aviso := aviso_fora_do_esaj(busca.endpoint, kwargs):
                avisar(aviso, DecisoesNoEprocWarning)
            return self._do_esaj(lambda: self._run_search(busca, pesquisa=pesquisa, paginas=paginas, kwargs=kwargs))
        inp = self._entrada_por_fonte(busca.endpoint, pesquisa, paginas, kwargs)
        if inp.count_only:
            avisar_paginas_na_contagem(inp.paginas)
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
                validar_intervalo_do_esaj(entrada_esaj, dividir=inp.auto_chunk),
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
        inp = self._entrada_por_fonte(busca.endpoint, pesquisa, paginas, kwargs)
        recusar_diretorio_com_retomada(diretorio, inp.retomada)
        entrada_esaj = self._entrada_do_esaj(inp) if inp.fonte == "ambos" else None
        if entrada_esaj is not None:
            validar_intervalo_do_esaj(entrada_esaj, dividir=False)
        with contextlib.ExitStack() as pilha:
            if inp.retomada is not None:
                pasta, pasta_bruta, pasta_esaj = Path(inp.retomada), None, None
            else:
                pasta = pilha.enter_context(pasta_da_chamada(str(diretorio or self.download_path), busca.endpoint))
                pasta_bruta, pasta_esaj = pasta / "eproc", pasta / "esaj"
            if entrada_esaj is not None:
                baixar_entrada(busca, entrada_esaj, tribunal=self.tribunal_name, diretorio=pasta_esaj)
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
    fins = fins_abertos_da_pasta(subpasta(retomada, "esaj")) or fins_abertos_da_pasta(subpasta(retomada, "eproc"))
    fim = next(iter(fins.values()), None)
    return {"data_disponibilizacao_fim": fim, "data_julgamento_fim": fim, **fins} if fim else {}


def _ler_resposta(arquivo: Path) -> pd.DataFrame:
    """Uma resposta do eproc baixada pelo ``*_download``."""
    return _ler_tabela(ler_pagina(arquivo.read_bytes(), url=str(arquivo)).linhas)


def _e_do_eproc(caminho: Path, endpoint: Endpoint) -> bool:
    """O arquivo ou a pasta do eproc passado direto ao ``*_parse``, pelo conteúdo, e não pelo nome."""
    if caminho.is_file():
        return _MARCA_DO_EPROC in caminho.read_bytes()
    if not caminho.is_dir():
        return False
    if e_pasta_de_retomada(caminho):
        return metodo_da_pasta(caminho) == f"{endpoint}_eproc"
    primeira = min(caminho.glob("*.html"), default=None)
    return primeira is not None and _MARCA_DO_EPROC in primeira.read_bytes()
