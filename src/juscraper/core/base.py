"""Base scraper class for court data extraction."""

from __future__ import annotations

import datetime
import functools
import logging
import sys
import threading
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from numbers import Integral
from types import FunctionType
from typing import TYPE_CHECKING, Any, ParamSpec, TypeVar, cast

from juscraper.common.sob_demanda import modulo_sob_demanda, pd
from juscraper.core.exceptions import ColetaParcialError

if TYPE_CHECKING:
    import pathlib as _pathlib
    import tempfile as _tempfile
    from pathlib import Path

    import numpy as np
    from pydantic import BaseModel

    from juscraper.core import tabelas as _tabelas
else:
    _pathlib = modulo_sob_demanda("pathlib")
    _tempfile = modulo_sob_demanda("tempfile")
    _tabelas = modulo_sob_demanda("juscraper.core.tabelas")

logger = logging.getLogger("juscraper.core.base")

# Serializa a criação sob demanda de ``download_path``: sem ela, threads que
# leem o atributo pela primeira vez ao mesmo tempo criariam um diretório
# cada, e só o último ficaria gravado. Fica no módulo, e não na instância,
# porque um ``Lock`` como atributo impediria ``pickle`` e ``copy`` do raspador.
_TRAVA_DIRETORIO_TEMPORARIO = threading.Lock()


def _e_coluna_de_datas(valores: np.ndarray, ausentes: np.ndarray, primeiro: int) -> bool:
    """Se todos os valores presentes são ``date`` ou ``time``, conferindo o primeiro antes de fatiar."""
    return isinstance(valores[primeiro], (datetime.date, datetime.time)) and all(
        isinstance(valor, (datetime.date, datetime.time)) for valor in valores[~ausentes]
    )


def _troca_coluna_object(coluna: pd.Series) -> np.ndarray | None:
    """Novo array ``object`` com o marcador certo nos ausentes, ou ``None`` se a coluna já está normalizada."""
    ausentes = coluna.isna().to_numpy(dtype=bool, copy=False)
    if not ausentes.any():
        return None
    valores = coluna.to_numpy(copy=False)
    vazios = valores[ausentes]
    primeiro = int(ausentes.argmin(axis=0).item())
    if ausentes[primeiro]:
        # Coluna toda vazia: a de datas já vem em ``NaT`` do conversor; a de texto, em ``None``.
        if all(valor is pd.NaT for valor in vazios) or all(valor is None for valor in vazios):
            return None
        marcador: object = None
    else:
        marcador = pd.NaT if _e_coluna_de_datas(valores, ausentes, primeiro) else None
        if all(valor is marcador for valor in vazios):
            return None
    novo = valores.copy()
    novo[ausentes] = marcador
    return novo


def _coluna_normalizada(coluna: pd.Series) -> np.ndarray | None:
    """Novo array ``object`` para ``coluna``, ou ``None`` quando ela não muda."""
    tipo = coluna.dtype
    if isinstance(tipo, pd.StringDtype):
        return coluna.array.to_numpy(dtype=object, na_value=None) if tipo.na_value is not pd.NA else None
    if pd.api.types.is_object_dtype(tipo):
        return _troca_coluna_object(coluna)
    return None


def _texto_ausente_como_none(tabela: pd.DataFrame) -> pd.DataFrame:
    """Devolve colunas de texto como ``object``, com ``None`` no lugar de ausente, e as de datas com ``NaT``.

    Vale para o ``str`` do pandas 3 e para coluna ``object`` com ``NaN``,
    ``NaT`` ou ``pd.NA``, para que toda versão do pandas devolva o mesmo
    marcador. Ficam de fora o ``"string"`` explícito e as colunas numéricas e
    ``datetime64``. Na coluna ``object`` de datas, o ausente (``None`` da linha
    de falha, ``NaN`` da junção com tabela sem a coluna) sai ``NaT``. Sem nada a
    trocar, a tabela volta sem cópia.
    """
    trocas = [
        (posicao, novo)
        for posicao in range(tabela.shape[1])
        if (novo := _coluna_normalizada(tabela.iloc[:, posicao])) is not None
    ]
    if not trocas:
        return tabela
    tabela = tabela.copy(deep=False)
    for posicao, novo in trocas:
        # Os stubs do pandas não listam ``Series`` em ``isetitem``, que a aceita;
        # ``Series(..., dtype=object)`` impede o pandas 3 de reinferir ``str``.
        tabela.isetitem(posicao, pd.Series(novo, index=tabela.index, dtype=object))  # type: ignore[arg-type]
    return tabela


_P = ParamSpec("_P")
_R = TypeVar("_R")

# Atributo que marca um método já embrulhado, para não embrulhar duas vezes.
_MARCA_SAIDA_NORMALIZADA = "_normaliza_saida"


def _tabela_normalizada(tabela: pd.DataFrame) -> pd.DataFrame:
    """A tabela como o usuário a recebe: o texto limpo e um só marcador do ausente."""
    return _texto_ausente_como_none(_tabelas.limpar_textos(tabela))


def _normalizar_saida(resultado: object) -> object:
    # Sem o pandas carregado não existe tabela a normalizar, e o ``pd.DataFrame`` abaixo o carregaria à toa.
    if "pandas" not in sys.modules:
        return resultado
    if isinstance(resultado, pd.DataFrame):
        return _tabela_normalizada(resultado)
    # ``TJSPScraper.cpopg`` devolve um dicionário de tabelas.
    if isinstance(resultado, dict) and any(isinstance(valor, pd.DataFrame) for valor in resultado.values()):
        return {
            chave: _tabela_normalizada(valor) if isinstance(valor, pd.DataFrame) else valor
            for chave, valor in resultado.items()
        }
    return resultado


# Método público que o usuário chamou, registrado pelo embrulho mais externo.
_METODO_CHAMADO: ContextVar[str | None] = ContextVar("metodo_chamado", default=None)


def rotulo_do_metodo_chamado(rotulo: str) -> str:
    """Troca ``X.<metodo>_download()`` por ``X.<metodo>()`` quando o usuário chamou ``<metodo>``.

    Assim o ``TypeError`` validado em ``cjsg_download`` cita o ``cjsg`` que o
    usuário chamou. Os demais rótulos voltam inalterados.
    """
    chamado = _METODO_CHAMADO.get()
    sufixo = f".{chamado}_download()"
    if chamado is not None and rotulo.endswith(sufixo):
        return f"{rotulo.removesuffix(sufixo)}.{chamado}()"
    return rotulo


def chamou_o_download() -> bool:
    """Se o método público que o usuário chamou é um ``*_download``."""
    return (_METODO_CHAMADO.get() or "").endswith("_download")


def _com_saida_normalizada(metodo: Callable[_P, _R]) -> Callable[_P, _R]:
    @functools.wraps(metodo)
    def embrulhado(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        token = _METODO_CHAMADO.set(metodo.__name__) if _METODO_CHAMADO.get() is None else None
        try:
            return cast("_R", _normalizar_saida(metodo(*args, **kwargs)))
        except ColetaParcialError as erro:
            # O parcial que sobe no erro sai normalizado como o retorno tabular.
            erro.ajustar_resultado(_tabela_normalizada)
            raise
        finally:
            if token is not None:
                _METODO_CHAMADO.reset(token)

    setattr(embrulhado, _MARCA_SAIDA_NORMALIZADA, True)
    return embrulhado


def _e_classe_do_juscraper(classe: type) -> bool:
    return issubclass(classe, BaseScraper) or classe.__module__.split(".")[0] == "juscraper"


def _embrulhar_atributo(atributo: object) -> object | None:
    """Devolve o atributo embrulhado, ou ``None`` se não for método a embrulhar."""
    if isinstance(atributo, (staticmethod, classmethod)):
        funcao = atributo.__func__
        if isinstance(funcao, FunctionType) and not getattr(funcao, _MARCA_SAIDA_NORMALIZADA, False):
            return type(atributo)(_com_saida_normalizada(funcao))
        return None
    if isinstance(atributo, FunctionType) and not getattr(atributo, _MARCA_SAIDA_NORMALIZADA, False):
        return _com_saida_normalizada(atributo)
    return None


def recusar_argumentos_desconhecidos(classe: type, kwargs: Mapping[str, Any], dica: str = "") -> None:
    """Levanta ``TypeError`` quando o construtor de ``classe`` recebeu argumento que não conhece.

    ``dica`` entra depois da mensagem, com a opção a usar no lugar.
    """
    if kwargs:
        nomes = ", ".join(repr(nome) for nome in kwargs)
        raise TypeError(f"{classe.__name__}() não aceita o(s) argumento(s) {nomes}.{dica}")


def exigir_inteiro_positivo(nome: str, valor: object, *, aceita_none: bool = False) -> None:
    """Levanta ``TypeError`` se ``valor`` não é inteiro (numpy sim, ``bool`` não) e ``ValueError`` se é menor que 1."""
    if aceita_none and valor is None:
        return
    esperado = f"{nome} deve ser {'None ou ' if aceita_none else ''}um inteiro maior que zero, não {valor!r}."
    if isinstance(valor, bool) or not isinstance(valor, Integral):
        raise TypeError(esperado)
    if valor < 1:
        raise ValueError(esperado)


def mensagem_de_kwargs_inesperados(metodo: str, nomes: list[str]) -> str:
    """O texto canônico do ``TypeError`` de kwarg desconhecido; ``nomes`` já vêm formatados."""
    return f"{metodo} got unexpected keyword argument(s): {', '.join(nomes)}"


def recusar_kwargs_sem_efeito(
    kwargs: Mapping[str, Any], schema: type[BaseModel], campos: tuple[str, ...], metodo: str, dica: str
) -> None:
    """``TypeError`` de kwarg desconhecido para campo do ``schema`` que este método ignoraria.

    Serve aos ``*_download`` que validam pelo schema do método composto. O
    default do campo continua aceito; ``dica`` fecha a mensagem, entre parênteses.
    """
    recusados = [
        repr(nome) for nome, valor in kwargs.items() if nome in campos and valor != schema.model_fields[nome].default
    ]
    if recusados:
        raise TypeError(f"{mensagem_de_kwargs_inesperados(metodo, recusados)} ({dica})")


class BaseScraper:
    """Base scraper class for court data extraction."""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Embrulha os métodos públicos: o texto sai limpo (:func:`limpar_textos`), e o ausente, como ``None``.

        Vale também para o ``resultado`` de um ``ColetaParcialError``, e o
        embrulho registra o método chamado para :func:`rotulo_do_metodo_chamado`.

        O embrulho é gravado na classe que define o método (para
        ``mock.patch.object`` e ``pickle`` funcionarem), e só em raspadores e
        classes do pacote ``juscraper``: uma classe de fora misturada ao
        raspador não é alterada, porque o embrulho valeria para o processo inteiro.
        """
        super().__init_subclass__(**kwargs)
        for nome in dir(cls):
            if nome.startswith("_"):
                continue
            dono = next(classe for classe in cls.__mro__ if nome in vars(classe))
            if not _e_classe_do_juscraper(dono):
                continue
            embrulhado = _embrulhar_atributo(vars(dono)[nome])
            if embrulhado is not None:
                setattr(dono, nome, embrulhado)

    def __init__(self, tribunal_name: str) -> None:
        """Guarda o nome do tribunal.

        Args:
            tribunal_name: Sigla do tribunal ou nome do agregador.
        """
        self.tribunal_name = tribunal_name


class PastaDeDownloadMixin:
    """Raspador que grava arquivos: ``download_path`` no construtor e :meth:`set_download_path`.

    Só herda desta classe o raspador cujos métodos gravam em
    :attr:`download_path` (páginas brutas, peças, PDFs); o construtor dele
    recebe ``download_path`` e chama :meth:`set_download_path`. O
    ``tests/core/test_download_path.py`` confere a lista.
    """

    # ``None`` enquanto ninguém informou caminho nem leu ``download_path``.
    _download_path: str | None = None

    @property
    def download_path(self) -> str:
        """Diretório de download; sem caminho informado, um temporário criado na primeira leitura."""
        if self._download_path is None:
            with _TRAVA_DIRETORIO_TEMPORARIO:
                # Segunda checagem: outra thread pode ter criado o diretório
                # enquanto esta esperava a trava.
                if self._download_path is None:
                    self._download_path = _tempfile.mkdtemp()
                    logger.info("Caminho de download definido como '%s'.", self._download_path)
        return self._download_path

    @download_path.setter
    def download_path(self, path: str) -> None:
        self._download_path = path

    def _pasta_das_pecas(
        self, *, diretorio: str | Path | None, download_pecas: bool, com_retomada: bool
    ) -> str | None:
        """A pasta, já criada, onde o método composto grava as peças; ``None`` sem ``download_pecas``.

        ``diretorio`` vale sobre :attr:`download_path`, que só é lido quando há peças a baixar.
        ``com_retomada``, ela sai absoluta: os caminhos das peças vão para a pasta da coleta, e retomar de
        outra pasta corrente acha as gravadas.
        """
        if not download_pecas:
            return None
        pasta = _pathlib.Path(diretorio if diretorio is not None else self.download_path)
        if com_retomada:
            pasta = pasta.absolute()
        pasta.mkdir(parents=True, exist_ok=True)
        return str(pasta)

    def set_download_path(self, path: str | None) -> None:
        """Define a pasta dos downloads.

        Args:
            path: Pasta onde os ``*_download`` gravam os arquivos; com ``None``,
                uma pasta temporária é criada no primeiro uso.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> tse.set_download_path("dados/tse")
        """
        if path is None:
            self._download_path = None
            return
        caminho = _pathlib.Path(path)
        if not caminho.is_dir():
            logger.info("O caminho de download '%s' não é um diretório. Criando esse diretório...", path)
            caminho.mkdir(parents=True, exist_ok=True)
        self._download_path = path
        logger.info("Caminho de download definido como '%s'.", path)
