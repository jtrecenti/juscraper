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
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
import requests

from ....core.avisos import avisar
from ....core.exceptions import ColetaParcialError, PastaRecusadaError
from ....core.failures import descrever_erro, falha_vira_linha, repetir_resolve
from ....core.http import HTTPScraper
from ....utils.divisao_por_data import hoje
from ....utils.pagination import (
    baixar_com_retomada,
    e_pasta_de_retomada,
    recusar_alem_do_teto,
    tabela_da_retomada,
)
from ....utils.params import apply_input_pipeline_search, ler_data_usuario
from ..._esaj.download import pasta_da_chamada
from .busca import (
    ORIGEM_COLEGIO_RECURSAL,
    ORIGEM_PRIMEIRO_GRAU,
    ORIGEM_SEGUNDO_GRAU,
    PISO,
    TIPO_ACORDAO,
    TIPO_MONOCRATICA,
    URL,
    USER_AGENT,
    BuscaNoEproc,
    corpo_da_busca,
)
from .coleta import ColetaNoEproc, baixar_paginas_do_eproc, dia_da_pasta
from .parse import TRIBUNAL, Endpoint, com_fonte, ler_pagina, tabela_do_eproc
from .parse import ler_tabela as _ler_tabela
from .schemas import InputCJPGEprocTJSP, InputCJSGEprocTJSP

if TYPE_CHECKING:
    from pydantic import BaseModel

    from ....utils.pagination import Retomada
    from ..schemas import InputCJPGTJSP, InputCJSGTJSP


SUBPASTAS = ("esaj", "eproc")
"""As subpastas de cada fonte, no download e na ``retomada`` com ``fonte="eproc"`` ou ``"ambos"``."""

_SO_O_ESAJ: ContextVar[bool] = ContextVar("_SO_O_ESAJ", default=False)


@contextlib.contextmanager
def so_o_esaj() -> Iterator[None]:
    """A parte do eSAJ de ``fonte="ambos"``: as janelas da divisão do eSAJ ficam no eSAJ, e o aviso do eproc não sai."""
    marca = _SO_O_ESAJ.set(True)
    try:
        yield
    finally:
        _SO_O_ESAJ.reset(marca)


def dentro_do_esaj() -> bool:
    """``True`` durante a parte do eSAJ de ``fonte="ambos"`` (:func:`so_o_esaj`)."""
    return _SO_O_ESAJ.get()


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

    @functools.cached_property
    def _sessao_do_eproc(self) -> requests.Session:
        """Sessão própria do eproc, com o ``User-Agent`` do juscraper.

        O ``cjsg`` do eSAJ põe o ``User-Agent`` de navegador na sessão do
        raspador, e o eproc fecha a conexão desse ``User-Agent`` sem responder
        (conferido em 16 e 17/12/2026).
        """
        sessao = requests.Session()
        sessao.headers["User-Agent"] = USER_AGENT
        return sessao

    def _pedir_ao_eproc(self, corpo: list[tuple[str, str]], pagina: int) -> bytes:  # noqa: ARG002 - pagina é do contrato de Pedir
        """O ``POST`` da busca, na sessão do eproc, espaçado do pedido anterior por ``sleep_time``."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._request_with_retry(
                "POST", URL, session=self._sessao_do_eproc, perfil="eproc", data=corpo,
            ).content

    @staticmethod
    def _entrada_do_eproc(endpoint: Endpoint, inp: BaseModel) -> InputCJPGEprocTJSP | InputCJSGEprocTJSP:
        """Os campos que o eproc entende, com a ``retomada`` na subpasta ``eproc``."""
        modelo = InputCJPGEprocTJSP if endpoint == "cjpg" else InputCJSGEprocTJSP
        dados = inp.model_dump(include=set(modelo.model_fields))
        retomada = getattr(inp, "retomada", None)
        if retomada is not None:
            dados["retomada"] = Path(retomada) / "eproc"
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
        return ler_pagina(self._pedir_ao_eproc(corpo, 1), url=URL).total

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
            if inicio is not None and fim is not None and fim < inicio:
                return []  # o fim antes do piso: o eproc não tem decisão no intervalo
            if not integral:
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

        Como no ``ler_diretorio`` do eSAJ, a resposta que não se lê com erro
        que vira linha (:func:`~juscraper.core.failures.falha_vira_linha`)
        perde só ela, e o resto propaga.

        Raises:
            ColetaParcialError: Quando parte das respostas não pode ser lida;
                ``.resultado`` traz a tabela das demais.
        """
        if e_pasta_de_retomada(pasta):
            linhas = tabela_da_retomada(str(pasta), _ler_tabela, tribunal=TRIBUNAL, metodo=f"{endpoint}_eproc")
            return tabela_do_eproc(endpoint, linhas)
        arquivos = [pasta] if pasta.is_file() else sorted(pasta.glob("*.html"))
        lidas: list[dict] = []
        falhas: list[tuple[str | None, str | None, Exception]] = []
        for arquivo in arquivos:
            try:
                lidas += ler_pagina(arquivo.read_bytes(), url=str(arquivo)).linhas
            except Exception as exc:
                if not falha_vira_linha(exc) or len(arquivos) == 1:
                    raise
                falhas.append((str(arquivo), None, exc))
        resultado = tabela_do_eproc(endpoint, _ler_tabela(lidas))
        if not falhas:
            return resultado
        primeira = falhas[0][2]
        if len(falhas) == len(arquivos):
            raise primeira
        raise ColetaParcialError(
            f"{TRIBUNAL} eproc: {len(falhas)} de {len(arquivos)} respostas em {pasta} não puderam ser lidas "
            f"({', '.join(str(nome) for nome, _, _ in falhas)}). Primeiro erro: {descrever_erro(primeira)}. As "
            "demais vão no atributo .resultado.",
            resultado=resultado,
            falhas=falhas,
        ) from primeira

    def _ler_por_fonte(
        self, endpoint: Endpoint, path: str | Path, ler_do_esaj: Callable[[str | Path], pd.DataFrame]
    ) -> pd.DataFrame:
        """O ``*_parse``: as subpastas de cada fonte, ou a pasta (ou arquivo) do eSAJ, como antes."""
        caminho = Path(path)
        if caminho.is_file() and _MARCA_DO_EPROC in caminho.read_bytes():
            return self._ler_pasta_do_eproc(endpoint, caminho)
        if caminho.is_dir() and caminho.name == "eproc":
            return self._ler_pasta_do_eproc(endpoint, caminho)  # a subpasta do eproc, passada direto
        subpastas = [nome for nome in SUBPASTAS if (caminho / nome).is_dir()] if caminho.is_dir() else []
        if not subpastas:
            return com_fonte(ler_do_esaj(path), "esaj")
        recusar_pasta_do_esaj(caminho)
        partes = []
        if "esaj" in subpastas:
            partes.append(com_fonte(ler_do_esaj(caminho / "esaj"), "esaj"))
        if "eproc" in subpastas:
            partes.append(self._ler_pasta_do_eproc(endpoint, caminho / "eproc"))
        return juntar_fontes(partes)

    def _juntar_com_o_esaj(
        self, endpoint: Endpoint, inp: BaseModel, do_esaj: Callable[[], pd.DataFrame | int]
    ) -> pd.DataFrame | int:
        """``fonte="ambos"``: o eSAJ e depois o eproc, somados, sem tirar a decisão que estiver nos dois.

        A falha no eproc depois do eSAJ sai como ``ColetaParcialError``, com as
        linhas do eSAJ (e as do eproc já baixadas) em ``.resultado``.
        """
        with so_o_esaj():
            try:
                esaj = do_esaj()
            except ColetaParcialError as erro:
                erro.ajustar_resultado(lambda linhas: com_fonte(linhas, "esaj"))
                raise
        if isinstance(esaj, int):
            return esaj + self._contar_no_eproc(endpoint, inp)
        esaj = com_fonte(esaj, "esaj")
        try:
            eproc = self._buscar_no_eproc(endpoint, inp)
        except ColetaParcialError as erro:
            erro.ajustar_resultado(lambda linhas: juntar_fontes([esaj, linhas]))
            raise
        except Exception as exc:
            if not repetir_resolve(exc):
                raise
            raise ColetaParcialError(
                f"{TRIBUNAL}: a busca no eSAJ terminou, e a do eproc parou ({descrever_erro(exc)}). As linhas do "
                "eSAJ vão no atributo .resultado; com retomada=, a repetição baixa só o que falta.",
                resultado=esaj,
                falhas=[(None, None, exc)],
            ) from exc
        return juntar_fontes([esaj, eproc])

    def _schema_da_busca(self, endpoint: Endpoint) -> type[InputCJPGTJSP | InputCJSGTJSP]:
        """O schema público do ``endpoint`` (o ``INPUT_CJPG`` ou o ``INPUT_CJSG`` do raspador)."""
        raise NotImplementedError

    def _entrada_por_fonte(
        self, endpoint: Endpoint, pesquisa: str, paginas: object, kwargs: dict
    ) -> InputCJPGTJSP | InputCJSGTJSP:
        """A entrada validada pelo schema público, com ``fonte``, antes de qualquer pedido.

        A pasta de ``retomada`` só do eSAJ é recusada com ``fonte="eproc"`` ou
        ``"ambos"``, que usam as subpastas ``esaj`` e ``eproc``; o fim aberto
        vem da subpasta ``eproc``, onde a primeira sessão o gravou. A página
        além do teto do eproc é recusada aqui, antes da parte do eSAJ de
        ``"ambos"``.
        """
        retomada = kwargs.get("retomada")
        no_eproc = dict(kwargs)
        if retomada is not None:
            recusar_pasta_do_esaj(Path(retomada))
            no_eproc["retomada"] = Path(retomada) / "eproc"
        inp = apply_input_pipeline_search(
            self._schema_da_busca(endpoint),
            f"{type(self).__name__}.{endpoint}()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=no_eproc,
            conferir_pesquisa=True,
            nullable_pesquisa=True,
        )
        inp.retomada = retomada
        if not inp.count_only:
            recusar_alem_do_teto(inp.paginas_normalizadas, 1, tribunal=f"{TRIBUNAL} eproc")
        return inp

    def _buscar_por_fonte(
        self,
        endpoint: Endpoint,
        pesquisa: str,
        paginas: object,
        kwargs: dict,
        do_esaj: Callable[..., pd.DataFrame | int],
    ) -> pd.DataFrame | int:
        """O ``cjpg``/``cjsg`` público: o eSAJ como antes, o eproc ou os dois, pelo ``fonte``."""
        if kwargs.get("fonte", "esaj") == "esaj" or dentro_do_esaj():
            try:
                resultado = do_esaj(self, pesquisa=pesquisa, paginas=paginas, **kwargs)
            except ColetaParcialError as erro:
                erro.ajustar_resultado(lambda linhas: com_fonte(linhas, "esaj"))
                raise
            return resultado if isinstance(resultado, int) else com_fonte(resultado, "esaj")
        inp = self._entrada_por_fonte(endpoint, pesquisa, paginas, kwargs)
        if inp.fonte == "eproc":
            if inp.count_only:
                self._avisar_paginas_na_contagem(inp)
                return self._contar_no_eproc(endpoint, inp)
            return self._buscar_no_eproc(endpoint, inp)
        no_esaj = dict(kwargs)
        if inp.retomada is not None:
            no_esaj["retomada"] = str(Path(inp.retomada) / "esaj")
        return self._juntar_com_o_esaj(
            endpoint, inp, lambda: do_esaj(self, pesquisa=pesquisa, paginas=paginas, **no_esaj),
        )

    def _baixar_por_fonte(  # noqa: PLR0913 - a chamada pública e o download do eSAJ
        self,
        endpoint: Endpoint,
        pesquisa: str,
        paginas: object,
        diretorio: str | Path | None,
        kwargs: dict,
        do_esaj: Callable[..., str],
    ) -> str:
        """O ``*_download`` público: com ``fonte="eproc"`` ou ``"ambos"``, cada fonte na sua subpasta.

        Na parte do eSAJ de ``fonte="ambos"`` (o ``cjpg``/``cjsg`` baixa por aqui), só o eSAJ.
        """
        if kwargs.get("fonte", "esaj") == "esaj" or dentro_do_esaj():
            return do_esaj(self, pesquisa=pesquisa, paginas=paginas, diretorio=diretorio, **kwargs)
        inp = self._entrada_por_fonte(endpoint, pesquisa, paginas, kwargs)
        ambos = inp.fonte == "ambos"
        if inp.retomada is not None:
            base = Path(inp.retomada)
            if ambos:
                with so_o_esaj():
                    do_esaj(self, pesquisa=pesquisa, paginas=paginas, diretorio=diretorio,
                            **{**kwargs, "retomada": str(base / "esaj")})
            self._baixar_no_eproc(endpoint, inp)
            return str(base)
        with pasta_da_chamada(str(diretorio or self.download_path), endpoint) as pasta:
            if ambos:
                with so_o_esaj():
                    do_esaj(self, pesquisa=pesquisa, paginas=paginas, diretorio=pasta / "esaj", **kwargs)
            self._baixar_no_eproc(endpoint, inp, pasta_bruta=pasta / "eproc")
        return str(pasta)

    def _avisar_paginas_na_contagem(self, inp: BaseModel) -> None:
        if getattr(inp, "paginas", None) is not None:
            avisar("paginas e ignorado quando count_only=True (probe sempre olha so a pagina 1).", UserWarning)
