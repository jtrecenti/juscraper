"""O eproc no ``cjpg`` e no ``cjsg`` do TJSP: o pedido, a coleta, as pastas e a junção com o eSAJ.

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
import functools
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

from ....core.avisos import avisar
from ....core.exceptions import ColetaParcialError, PastaRecusadaError
from ....core.failures import descrever_erro
from ....core.http import HTTPScraper
from ....utils.divisao_por_data import hoje
from ....utils.pagination import (
    baixar_com_retomada,
    e_pasta_de_retomada,
    levantar_coleta_parcial,
    recusar_alem_do_teto,
    tabela_da_retomada,
)
from ....utils.pagination.retomada import fins_abertos_da_pasta, metodo_da_pasta
from ....utils.params import apply_input_pipeline_search, ler_data_usuario
from ..._esaj.download import pasta_da_chamada
from ..._esaj.janelas import BuscaDoEsaj, Janela, validar_intervalo_do_esaj
from ..._esaj.parse import ler_arquivo_ou_diretorio
from ..._esaj.retomada import baixar_no_esaj
from ..cobertura import aviso_fora_do_esaj
from ..exceptions import DecisoesNoEprocWarning
from .busca import (
    ORIGEM_COLEGIO_RECURSAL,
    ORIGEM_PRIMEIRO_GRAU,
    ORIGEM_SEGUNDO_GRAU,
    PISO,
    TIPO_ACORDAO,
    TIPO_MONOCRATICA,
    URL,
    BuscaNoEproc,
    corpo_da_busca,
)
from .coleta import ColetaNoEproc, baixar_paginas_do_eproc, dia_da_pasta
from .parse import COLUNAS, TRIBUNAL, Endpoint, com_fonte, ler_pagina, tabela_do_eproc
from .parse import ler_tabela as _ler_tabela
from .schemas import InputCJPGEprocTJSP, InputCJSGEprocTJSP

if TYPE_CHECKING:
    from pydantic import BaseModel

    from ....utils.pagination import Retomada
    from ..schemas import InputCJPGTJSP, InputCJSGTJSP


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


class EprocTJSPMixin(HTTPScraper):
    """A busca de jurisprudência no eproc do TJSP, para o ``fonte`` do ``cjpg`` e do ``cjsg``."""

    def _pedir_ao_eproc(self, corpo: list[tuple[str, str]]) -> bytes:
        """O ``POST`` da busca, espaçado do pedido anterior por ``sleep_time``."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._request_with_retry("POST", URL, perfil="eproc", data=corpo).content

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
            return BuscaNoEproc(ORIGEM_PRIMEIRO_GRAU, inp.pesquisa, (inp.id_processo or "").strip())
        return BuscaNoEproc(
            ORIGEM_SEGUNDO_GRAU if inp.baixar_sg else ORIGEM_COLEGIO_RECURSAL,
            inp.pesquisa,
            (inp.numero_recurso or "").strip(),
            TIPO_ACORDAO if inp.tipo_decisao == "acordao" else TIPO_MONOCRATICA,
        )

    @staticmethod
    def _julgamento_no_eproc(inp: InputCJPGEprocTJSP | InputCJSGEprocTJSP) -> tuple[date | None, date | None]:
        """O intervalo pedido, com o início levado ao :data:`~.busca.PISO`: antes dele, o eproc não tem decisão."""
        inicio, fim = ler_data_usuario(inp.data_julgamento_inicio), ler_data_usuario(inp.data_julgamento_fim)
        return (None if inicio is None else max(inicio, PISO)), fim

    def _contar_no_eproc(self, endpoint: Endpoint, inp: BaseModel) -> int:
        """O total da busca no eproc, num pedido só (o ``count_only``)."""
        entrada = self._entrada_do_eproc(endpoint, inp)
        inicio, fim = self._julgamento_no_eproc(entrada)
        if inicio is not None and fim is not None and fim < inicio:
            return 0
        corpo = corpo_da_busca(self._busca_no_eproc(entrada), inicio, fim, tamanho=10)
        return ler_pagina(self._pedir_ao_eproc(corpo), url=URL).total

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
        busca = self._busca_no_eproc(entrada)
        inicio, fim = self._julgamento_no_eproc(entrada)
        integral = entrada.paginas_normalizadas is None and entrada.auto_chunk

        def baixar(retomada: Retomada | None) -> list[dict]:
            if not integral:
                if inicio is not None and fim is not None and fim < inicio:
                    return []  # o fim antes do piso: o eproc não tem decisão no intervalo
                return baixar_paginas_do_eproc(
                    self._pedir_ao_eproc, busca, inicio, fim, entrada.paginas_normalizadas,
                    ler=_ler_tabela, retomada=retomada, pasta_bruta=pasta_bruta,
                )
            ultimo = fim or hoje()
            if retomada is not None and fim is None:
                # Sem fim, a busca vai até o dia da primeira sessão da pasta, e não até hoje.
                ultimo = dia_da_pasta(retomada.fixar_fim(ultimo.isoformat()))
            primeiro = inicio or PISO
            if ultimo < primeiro:
                return []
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
        try:
            eproc = self._buscar_no_eproc(endpoint, inp)
        except ColetaParcialError as erro:
            erro.ajustar_resultado(lambda linhas: juntar_fontes([esaj, linhas]))
            raise
        except Exception as exc:
            mensagem = (
                f"{TRIBUNAL}: a busca no eSAJ terminou, e a do eproc parou ({descrever_erro(exc)}). As linhas do "
                "eSAJ vão no atributo .resultado; com retomada=, a repetição baixa só o que falta."
            )
            levantar_coleta_parcial(lambda _: esaj, [esaj], exc, lambda: mensagem)
            raise
        return juntar_fontes([esaj, eproc])

    @staticmethod
    def _tabela_do_lote(tabela: pd.DataFrame, colunas: tuple[str, ...]) -> pd.DataFrame:
        """A tabela só do eproc (toda linha com ``fonte="eproc"``) com os códigos do eSAJ que faltam, vazios.

        Sem eles, o download em lote do eSAJ a recusaria inteira; com eles
        vazios, cada linha do eproc volta com ``motivo_falha``, sem pedido, como
        em ``fonte="ambos"``. A tabela com linha do eSAJ passa como veio, e a
        coluna que falta nela continua recusada.
        """
        if "fonte" not in tabela.columns or not tabela["fonte"].eq("eproc").all():
            return tabela
        return tabela.assign(**{coluna: None for coluna in colunas if coluna not in tabela.columns})

    def _schema_da_busca(self, endpoint: Endpoint) -> type[InputCJPGTJSP | InputCJSGTJSP]:
        """O schema público do ``endpoint`` (o ``INPUT_CJPG`` ou o ``INPUT_CJSG`` do raspador)."""
        raise NotImplementedError

    if TYPE_CHECKING:
        def _run_search(
            self, busca: BuscaDoEsaj, *, pesquisa: str, paginas: object, kwargs: dict
        ) -> pd.DataFrame | int: ...

        def _executar_busca(
            self,
            busca: BuscaDoEsaj,
            inp: BaseModel,
            janelas: list[Janela],
            *,
            intervalo: tuple[date | None, date | None] | None = None,
        ) -> pd.DataFrame | int: ...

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
        divisão segue o da chamada (:meth:`_buscar_por_fonte`).
        """
        entrada = inp.model_copy(
            update={"retomada": subpasta(inp.retomada, "esaj"), "fonte": "esaj", "auto_chunk": True},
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
        coluna = busca.coluna_data
        intervalo = (
            (ler_data_usuario(kwargs.get(f"{coluna}_inicio")), ler_data_usuario(kwargs.get(f"{coluna}_fim")))
            if coluna
            else None
        )
        inp = self._entrada_por_fonte(busca.endpoint, pesquisa, paginas, kwargs)
        if inp.fonte == "eproc":
            if inp.count_only:
                _avisar_paginas_na_contagem(inp)
                return self._contar_no_eproc(busca.endpoint, inp)
            return self._buscar_no_eproc(busca.endpoint, inp)
        entrada_esaj = self._entrada_do_esaj(inp)
        return self._juntar_com_o_esaj(
            busca.endpoint,
            inp,
            lambda: self._executar_busca(
                busca, entrada_esaj, validar_intervalo_do_esaj(entrada_esaj, dividir=inp.auto_chunk), intervalo=intervalo,
            ),
        )

    def _baixar_por_fonte(  # noqa: PLR0913 - a chamada pública e o download do eSAJ
        self,
        busca: BuscaDoEsaj,
        pesquisa: str,
        paginas: object,
        diretorio: str | Path | None,
        kwargs: dict,
        do_esaj: Callable[..., str],
    ) -> str:
        """O ``*_download`` público: com ``fonte="eproc"`` ou ``"ambos"``, cada fonte na sua subpasta.

        Com ``fonte="esaj"``, delega a ``do_esaj`` (o ``*_download`` privado do
        eSAJ). Com ``"ambos"``, valida a entrada uma única vez e baixa a parte
        do eSAJ direto por :func:`baixar_no_esaj`, sem passar outra vez pelo
        pipeline.
        """
        if kwargs.get("fonte", "esaj") == "esaj":
            return do_esaj(pesquisa=pesquisa, paginas=paginas, diretorio=diretorio, **kwargs)
        inp = self._entrada_por_fonte(busca.endpoint, pesquisa, paginas, kwargs)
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
                baixar_no_esaj(
                    entrada_esaj,
                    tribunal=TRIBUNAL,
                    metodo=busca.endpoint,
                    baixar=functools.partial(busca.baixar, entrada_esaj, diretorio=pasta_esaj),
                )
            self._baixar_no_eproc(busca.endpoint, inp, pasta_bruta=pasta_bruta)
        return str(pasta)


def subpasta(retomada: str | Path | None, fonte: str) -> Path | None:
    """A subpasta de ``fonte`` (``"eproc"`` ou ``"esaj"``) na pasta de ``retomada``; ``None`` sem ela."""
    return None if retomada is None else Path(retomada) / fonte


def fins_da_chamada(retomada: str | Path | None) -> dict[str, str]:
    """O fim aberto da ``retomada`` com ``fonte="eproc"`` ou ``"ambos"``: um só, lido uma vez, para as duas fontes.

    Vem da subpasta ``esaj``, a primeira que ``"ambos"`` grava, ou, sem ela,
    da ``eproc`` (a pasta começada com ``fonte="eproc"``). Lido de cada
    subpasta para a sua fonte, a parte do eSAJ e a do eproc podiam cobrir
    intervalos diferentes: a sessão seguinte que só achasse o fim numa delas
    completaria a outra com a data de hoje.
    """
    return fins_abertos_da_pasta(subpasta(retomada, "esaj")) or fins_abertos_da_pasta(subpasta(retomada, "eproc"))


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


def _avisar_paginas_na_contagem(inp: BaseModel) -> None:
    if getattr(inp, "paginas", None) is not None:
        avisar("paginas e ignorado quando count_only=True (probe sempre olha so a pagina 1).", UserWarning)
