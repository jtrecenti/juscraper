"""Base scraper class for court data extraction."""
import datetime
import functools
import inspect
import logging
import tempfile
import threading
from abc import ABC
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from numbers import Integral
from pathlib import Path
from typing import Any, ClassVar, ParamSpec, TypeVar, cast

import pandas as pd
from pydantic import BaseModel

from juscraper.core.exceptions import ColetaParcialError

logger = logging.getLogger("juscraper.core.base")

# Serializa a criação sob demanda de ``download_path``: sem ela, threads que
# leem o atributo pela primeira vez ao mesmo tempo criariam um diretório
# cada, e só o último ficaria gravado. Fica no módulo, e não na instância,
# porque um ``Lock`` como atributo impediria ``pickle`` e ``copy`` do raspador.
_TRAVA_DIRETORIO_TEMPORARIO = threading.Lock()


def _coluna_com_ausente_a_trocar(coluna: pd.Series) -> bool:
    tipo = coluna.dtype
    if isinstance(tipo, pd.StringDtype):
        return tipo.na_value is not pd.NA
    if pd.api.types.is_object_dtype(tipo):
        ausentes = coluna.isna()
        if not ausentes.any() or all(valor is None for valor in coluna[ausentes]):
            return False
        # Coluna de datas em ``object`` (o ``.dt.date`` que os parsers usam) é
        # data, não texto: o ``NaT`` dela fica, como nas colunas ``datetime64``.
        presentes = coluna[~ausentes]
        return presentes.empty or not all(isinstance(valor, (datetime.date, datetime.time)) for valor in presentes)
    return False


def _texto_ausente_como_none(tabela: pd.DataFrame) -> pd.DataFrame:
    """Devolve colunas de texto como ``object``, com ``None`` no lugar de ausente.

    Dois casos entram. O tipo ``str`` do pandas 3, em que o ausente é ``NaN``,
    vira ``object``. E coluna ``object`` com ``NaN``, ``NaT`` ou ``pd.NA``, que
    o pandas 2 também produz quando a chave falta num registro ou vem de
    ``concat``/``merge``, troca esses valores por ``None``. Assim a mesma
    chamada devolve o mesmo marcador em toda versão do Python e do pandas.
    Ficam de fora o ``"string"`` explícito, que usa ``pd.NA`` desde o pandas 1
    e é pedido de propósito, as colunas numéricas e ``datetime64``, e as
    colunas ``object`` de datas (``date``, ``datetime``, ``time``), em que
    ``NaN`` e ``NaT`` são o ausente do próprio tipo. Coluna ``object`` só com
    ausentes não tem tipo a preservar e vira ``None``. Sem nada a trocar, a tabela volta a
    mesma, sem cópia. A troca é por posição, para valer também com nomes de
    coluna repetidos.
    """
    posicoes = [
        posicao for posicao in range(tabela.shape[1]) if _coluna_com_ausente_a_trocar(tabela.iloc[:, posicao])
    ]
    if not posicoes:
        return tabela
    tabela = tabela.copy()
    for posicao in posicoes:
        coluna = tabela.iloc[:, posicao].astype(object)
        # Os stubs do pandas não listam ``Series`` em ``isetitem``, que a aceita.
        tabela.isetitem(posicao, coluna.where(coluna.notna(), None))  # type: ignore[arg-type]
    return tabela


_P = ParamSpec("_P")
_R = TypeVar("_R")

# Atributo que marca um método já embrulhado, para não embrulhar duas vezes.
_MARCA_SAIDA_NORMALIZADA = "_normaliza_saida"


def _normalizar_saida(resultado: object) -> object:
    if isinstance(resultado, pd.DataFrame):
        return _texto_ausente_como_none(resultado)
    # ``TJSPScraper.cpopg`` devolve um dicionário de tabelas.
    if isinstance(resultado, dict) and any(isinstance(valor, pd.DataFrame) for valor in resultado.values()):
        return {
            chave: _texto_ausente_como_none(valor) if isinstance(valor, pd.DataFrame) else valor
            for chave, valor in resultado.items()
        }
    return resultado


# Método público que o usuário chamou, registrado pelo embrulho mais externo.
_METODO_CHAMADO: ContextVar[str | None] = ContextVar("metodo_chamado", default=None)


def rotulo_do_metodo_chamado(rotulo: str) -> str:
    """Troca ``X.<metodo>_download()`` por ``X.<metodo>()`` quando o usuário chamou ``<metodo>``.

    ``cjsg`` delega a ``cjsg_download``, onde os kwargs são validados; sem a
    troca, o ``TypeError`` por kwarg desconhecido citaria um método que o
    usuário não chamou (#263). Os demais rótulos voltam inalterados.
    """
    chamado = _METODO_CHAMADO.get()
    sufixo = f".{chamado}_download()"
    if chamado is not None and rotulo.endswith(sufixo):
        return f"{rotulo.removesuffix(sufixo)}.{chamado}()"
    return rotulo


def _com_saida_normalizada(metodo: Callable[_P, _R]) -> Callable[_P, _R]:
    @functools.wraps(metodo)
    def embrulhado(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        token = _METODO_CHAMADO.set(metodo.__name__) if _METODO_CHAMADO.get() is None else None
        try:
            return cast("_R", _normalizar_saida(metodo(*args, **kwargs)))
        except ColetaParcialError as erro:
            # O parcial que sobe no erro sai normalizado como o retorno tabular.
            erro.ajustar_resultado(_texto_ausente_como_none)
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
        if inspect.isfunction(funcao) and not getattr(funcao, _MARCA_SAIDA_NORMALIZADA, False):
            return type(atributo)(_com_saida_normalizada(funcao))
        return None
    if inspect.isfunction(atributo) and not getattr(atributo, _MARCA_SAIDA_NORMALIZADA, False):
        return _com_saida_normalizada(atributo)
    return None


def recusar_argumentos_desconhecidos(classe: type, kwargs: Mapping[str, Any], dica: str = "") -> None:
    """Levanta ``TypeError`` quando o construtor de ``classe`` recebeu argumento que não conhece.

    Um nome digitado errado (``sleep_tim=``) passaria calado se fosse guardado.
    ``dica`` entra depois da mensagem, com a opção a usar no lugar.
    """
    if kwargs:
        nomes = ", ".join(repr(nome) for nome in kwargs)
        raise TypeError(f"{classe.__name__}() não aceita o(s) argumento(s) {nomes}.{dica}")


def conferir_opcoes(funcao: str, opcoes: Mapping[str, object], tipo: type[Mapping[str, object]]) -> None:
    """Levanta ``TypeError`` para a opção que o ``TypedDict`` ``tipo`` não declara ou que falta e é obrigatória.

    Para a função que recebe as opções por ``**opcoes: Unpack[tipo]``: o mypy confere os nomes na chamada, mas
    em execução um nome errado (``sleep_tme=``) cairia no padrão, e a opção obrigatória ausente daria
    ``KeyError``. Os dois erros saem como o Python os escreveria com a assinatura explícita.
    """
    desconhecidas = [repr(nome) for nome in opcoes if nome not in tipo.__annotations__]
    if desconhecidas:
        raise TypeError(mensagem_de_kwargs_inesperados(f"{funcao}()", desconhecidas))
    faltam = sorted(tipo.__required_keys__ - opcoes.keys())  # type: ignore[attr-defined]  # atributo do TypedDict, que o typeshed não dá a type[Mapping]
    if faltam:
        raise TypeError(f"{funcao}() missing required keyword-only argument(s): {', '.join(map(repr, faltam))}")


def exigir_inteiro_positivo(nome: str, valor: object, *, aceita_none: bool = False) -> None:
    """Levanta ``TypeError`` se ``valor`` não é inteiro (``bool`` não conta) e ``ValueError`` se é menor que 1.

    Aceita inteiros do numpy, como ``RequestPolicy.max_retries``.
    """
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

    Serve aos ``*_download`` que validam pelo schema do método composto, em que
    ``campos`` só têm efeito no composto; sem isto, o pedido some em silêncio.
    O default do campo no ``schema``, que não pede nada, continua aceito.
    ``dica`` diz onde o campo tem efeito e fecha a mensagem, entre parênteses.
    """
    recusados = [
        repr(nome) for nome, valor in kwargs.items() if nome in campos and valor != schema.model_fields[nome].default
    ]
    if recusados:
        raise TypeError(f"{mensagem_de_kwargs_inesperados(metodo, recusados)} ({dica})")


class BaseScraper(ABC):
    """Base scraper class for court data extraction."""

    # Prefixo do diretório temporário criado quando o usuário não informa
    # ``download_path``. ``None`` usa o padrão do ``tempfile``.
    PREFIXO_DIRETORIO_TEMPORARIO: ClassVar[str | None] = None

    # ``None`` enquanto ninguém informou caminho nem leu ``download_path``.
    _download_path: str | None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Embrulha os métodos públicos para que texto ausente saia como ``None``.

        Vale também para o ``resultado`` de um ``ColetaParcialError`` que o
        método levante.

        O embrulho também registra o método público chamado pelo usuário, que
        :func:`rotulo_do_metodo_chamado` usa nas mensagens de erro.

        Vale para todo método público alcançável pela classe, inclusive
        ``staticmethod``, ``classmethod`` e os herdados de mixins que não
        derivam de ``BaseScraper``. O embrulho é gravado na classe que define
        o método, e não na subclasse: assim ``mock.patch.object`` no mixin
        continua alcançando as subclasses pelo MRO, e o ``pickle`` do método,
        que procura a função pelo ``__qualname__``, encontra o mesmo objeto.
        O marcador ``_normaliza_saida`` impede embrulhar duas vezes.

        Só entram métodos de raspadores (subclasses de ``BaseScraper``, inclusive
        as do usuário) e de classes do pacote ``juscraper``. Uma classe de fora
        misturada ao raspador, como um mixin do usuário ou ``threading.Thread``,
        não é alterada, porque o embrulho gravado nela valeria para o processo
        inteiro.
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
        """Guarda o nome do tribunal; o nível de log começa em ``0`` e a pasta de download, vazia.

        Args:
            tribunal_name: Sigla do tribunal ou nome do agregador.
        """
        self.tribunal_name = tribunal_name
        self.verbose = 0
        self._download_path = None

    @property
    def download_path(self) -> str:
        """Diretório de download.

        Sem caminho informado, o diretório temporário é criado na primeira
        leitura, e não na construção: a maior parte dos raspadores nunca
        grava nele, e um ``mkdtemp`` por construção deixava um diretório
        vazio para trás a cada instância.
        """
        if self._download_path is None:
            with _TRAVA_DIRETORIO_TEMPORARIO:
                # Segunda checagem: outra thread pode ter criado o diretório
                # enquanto esta esperava a trava.
                if self._download_path is None:
                    self._download_path = tempfile.mkdtemp(prefix=self.PREFIXO_DIRETORIO_TEMPORARIO)
                    if self.verbose:
                        logger.info(
                            "Caminho de download definido como '%s'.",
                            self._download_path
                        )
        return self._download_path

    @download_path.setter
    def download_path(self, path: str) -> None:
        self._download_path = path

    def _pasta_das_pecas(self, *, diretorio: str | Path | None, download_pecas: bool) -> str | None:
        """A pasta, já criada, onde o método composto grava as peças; ``None`` sem ``download_pecas``.

        ``diretorio`` vale sobre :attr:`download_path`, que só é lido (e, sem
        caminho informado, criado) quando há peças a baixar. O ``diretorio``
        sem ``download_pecas=True`` já foi avisado pelo schema
        (:class:`~juscraper.schemas.DownloadPecasMixin`).
        """
        if not download_pecas:
            return None
        pasta = diretorio if diretorio is not None else self.download_path
        Path(pasta).mkdir(parents=True, exist_ok=True)
        return str(pasta)

    def set_verbose(self, verbose: int) -> None:
        """Define o nível de detalhe das mensagens do raspador.

        Args:
            verbose: Nível de detalhe; ``0`` não registra nada.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrs = jus.scraper("tjrs")
            >>> tjrs.set_verbose(1)
        """
        self.verbose = verbose

    def set_download_path(self, path: str | None) -> None:
        """Define a pasta dos downloads.

        Args:
            path: Pasta onde os ``*_download`` gravam os arquivos; com ``None``,
                uma pasta temporária é criada no primeiro uso.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrs = jus.scraper("tjrs")
            >>> tjrs.set_download_path("dados/tjrs")
        """
        if path is None:
            self._download_path = None
            return
        if not Path(path).is_dir():
            if self.verbose:
                logger.info(
                    "O caminho de download '%s' não é um diretório. Criando esse diretório...",
                    path
                )
            Path(path).mkdir(parents=True, exist_ok=True)
        self._download_path = path
        if self.verbose:
            logger.info(
                "Caminho de download definido como '%s'.",
                path
            )
