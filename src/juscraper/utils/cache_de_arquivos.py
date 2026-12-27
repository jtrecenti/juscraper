"""Cópia local dos arquivos que uma fonte publica prontos, baixando só o que é novo ou mudou.

Para a fonte que entrega a base em arquivos (os dados abertos do STJ), e não
em páginas de busca. O raspador diz que arquivos existem agora
(:class:`ArquivoRemoto`) e como pedir cada um; :class:`CacheDeArquivos` compara
com o registro da pasta, baixa o que falta e continua o download interrompido
do byte em que parou.
"""
from __future__ import annotations

import contextlib
import json
import logging
import zlib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import requests

from juscraper.common.caminhos import safe_path_component
from juscraper.core.download import erro_de_gravacao, gravar_textos
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.core.http import ERROS_DE_REDE
from juscraper.utils.pagination.pasta import travar_pasta

if TYPE_CHECKING:
    from typing import BinaryIO

logger = logging.getLogger("juscraper.utils.cache_de_arquivos")

REGISTRO = "arquivos.json"
"""O registro dos arquivos completos da pasta, com a versão de cada um."""

TENTATIVAS_SEM_AVANCO = 3
"""Quedas seguidas sem nenhum byte novo que encerram o download; a que avançou não conta."""

_PEDACO = 256 * 1024

Pedir = Callable[[str, dict[str, str]], contextlib.AbstractContextManager[requests.Response]]
"""Faz o GET da URL com os cabeçalhos dados e ``stream=True``; o pedido só acaba, e a pausa só conta, na saída do
contexto, com o corpo lido."""


@dataclass(frozen=True)
class ArquivoRemoto:
    """Um arquivo que a fonte publica.

    Attributes:
        nome: Nome do arquivo na pasta, único nela.
        url: Endereço do download.
        tamanho: Tamanho em bytes, que o download completo tem de ter.
        versao: Texto que muda quando o arquivo muda, como a data de modificação que a fonte informa.
    """

    nome: str
    url: str
    tamanho: int
    versao: str


class CacheDeArquivos:
    """A pasta com a cópia local; use :meth:`atualizando` para gravar nela.

    O arquivo que a fonte deixa de listar fica na pasta: a lista incompleta, de
    um portal com defeito, não apaga nada.
    """

    def __init__(self, pasta: Path) -> None:
        """Aponta para ``pasta``, que só é criada quando há o que gravar."""
        self.pasta = pasta

    @contextlib.contextmanager
    def atualizando(self) -> Iterator[None]:
        """Trava a pasta contra outra execução; levanta ``PastaRecusadaError`` se ela estiver em uso."""
        try:
            self.pasta.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise erro_de_gravacao(exc) from exc
        with contextlib.closing(travar_pasta(self.pasta, descricao="do cache")):
            yield

    def gravados(self) -> list[ArquivoRemoto]:
        """Os arquivos completos da pasta, menos os que alguém apagou ou cortou.

        Raises:
            PastaRecusadaError: O registro da pasta não se lê.
        """
        registro = self.pasta / REGISTRO
        if not registro.is_file():
            return []
        try:
            arquivos = [ArquivoRemoto(**item) for item in json.loads(registro.read_text(encoding="utf-8"))]
        except (TypeError, ValueError) as exc:
            raise PastaRecusadaError(
                f"O registro {registro} está corrompido: apague a pasta {self.pasta} para baixar os arquivos de novo."
            ) from exc
        return [arquivo for arquivo in arquivos if _tamanho(self.caminho(arquivo)) == arquivo.tamanho]

    def caminho(self, arquivo: ArquivoRemoto) -> Path:
        """Onde ``arquivo`` fica na pasta."""
        return self.pasta / safe_path_component(arquivo.nome, field="nome do arquivo")

    def pendentes(self, remotos: Iterable[ArquivoRemoto]) -> list[ArquivoRemoto]:
        """Os ``remotos`` que não estão na pasta ou que estão em outra versão ou com outro tamanho."""
        gravados = {arquivo.nome: arquivo for arquivo in self.gravados()}
        return [
            remoto for remoto in remotos
            if (local := gravados.get(remoto.nome)) is None
            or (local.versao, local.tamanho) != (remoto.versao, remoto.tamanho)
        ]

    def falta_baixar(self, remoto: ArquivoRemoto) -> int:
        """Quantos bytes faltam de um arquivo pendente, descontado o que um download interrompido deixou."""
        return remoto.tamanho - min(_tamanho(self._parcial(remoto)), remoto.tamanho)

    def baixar(self, remoto: ArquivoRemoto, pedir: Pedir, ao_receber: Callable[[int], object] | None = None) -> None:
        """Baixa ``remoto`` para a pasta, a partir do que um download interrompido deixou.

        A versão anterior só sai quando a nova está completa.

        Args:
            remoto: O arquivo.
            pedir: Ver :data:`Pedir`.
            ao_receber: Chamada com o número de bytes de cada pedaço gravado, para a barra de progresso.

        Raises:
            requests.ConnectionError: O arquivo não chega inteiro: o que veio fica, e a próxima chamada continua dali.
                Ou a fonte entrega inteiro um arquivo de outro tamanho, que é descartado.
            ErroDeGravacaoError: O ``OSError`` da gravação.
        """
        parcial = self._parcial(remoto)
        self._completar(remoto, parcial, pedir, ao_receber or (lambda _bytes: None))
        try:
            parcial.replace(self.caminho(remoto))
            for sobra in self.pasta.glob(f"{remoto.nome}.*.parcial"):  # de uma versão que não chegou ao fim
                sobra.unlink()
        except OSError as exc:
            raise erro_de_gravacao(exc) from exc
        outros = [arquivo for arquivo in self.gravados() if arquivo.nome != remoto.nome]
        registro = [asdict(arquivo) for arquivo in (*outros, remoto)]
        gravar_textos({self.pasta / REGISTRO: json.dumps(registro, ensure_ascii=False, indent=1)})

    def _completar(
        self, remoto: ArquivoRemoto, parcial: Path, pedir: Pedir, ao_receber: Callable[[int], object]
    ) -> None:
        """Pede até ``parcial`` ter o tamanho de ``remoto``; desiste depois de quedas seguidas sem avanço."""
        quedas, maior = 0, _tamanho(parcial)
        while not parcial.is_file() or _tamanho(parcial) != remoto.tamanho:
            inicio = _tamanho(parcial)
            try:
                self._continuar(remoto, inicio, pedir, ao_receber)
            except ERROS_DE_REDE as exc:
                motivo = str(exc)
            else:
                if (veio := _tamanho(parcial)) == remoto.tamanho:
                    return
                # A resposta acabou sem erro e não é o arquivo: uma página do portal, ou o arquivo já trocado.
                motivo = f"veio com {veio} bytes, e a fonte informa {remoto.tamanho}"
                parcial.unlink()
                ao_receber(-veio)
                if not inicio:  # do começo, pedir de novo traria o mesmo; do meio, a emenda pode ser o defeito
                    raise requests.ConnectionError(
                        f"{remoto.url} {motivo}; nada dele foi guardado. O portal pode estar em manutenção ou trocando "
                        "o arquivo: repita a chamada mais tarde."
                    )
            avancou = _tamanho(parcial) > maior
            quedas, maior = (0, _tamanho(parcial)) if avancou else (quedas + 1, maior)
            logger.warning("%s: download interrompido em %d bytes (%s).", remoto.url, _tamanho(parcial), motivo)
            if quedas >= TENTATIVAS_SEM_AVANCO:
                raise requests.ConnectionError(
                    f"{remoto.url} não chegou inteiro ({motivo}). Repita a chamada: o que já veio está guardado, e o "
                    "download continua dali."
                )

    def _parcial(self, remoto: ArquivoRemoto) -> Path:
        """O download em curso, com a versão no nome: o pedaço de uma versão não continua o de outra."""
        marca = zlib.crc32(f"{remoto.url} {remoto.versao} {remoto.tamanho}".encode())
        return self.pasta / f"{self.caminho(remoto).name}.{marca:08x}.parcial"

    def _continuar(
        self, remoto: ArquivoRemoto, inicio: int, pedir: Pedir, ao_receber: Callable[[int], object]
    ) -> None:
        """Pede o que falta de ``remoto`` e o grava; sem ``206``, a resposta é o arquivo inteiro e o recomeça."""
        # Do começo, o corpo pode vir comprimido (o JSON encolhe a um sexto); do meio, os bytes são os do arquivo.
        cabecalhos = {"Range": f"bytes={inicio}-", "Accept-Encoding": "identity"} if inicio else {}
        with pedir(remoto.url, cabecalhos) as resposta:
            continua = resposta.status_code == requests.codes.partial_content
            if inicio and not continua:
                logger.info("%s: o servidor não continua o download; recomeçando.", remoto.url)
                ao_receber(-inicio)
            with _aberto(self._parcial(remoto), "ab" if continua else "wb") as arquivo:
                for pedaco in resposta.iter_content(_PEDACO):
                    _gravar(arquivo, pedaco)
                    ao_receber(len(pedaco))


def _tamanho(caminho: Path) -> int:
    try:
        return caminho.stat().st_size
    except OSError:
        return 0


def _aberto(caminho: Path, modo: str) -> BinaryIO:
    try:
        return caminho.open(modo)  # type: ignore[return-value]  # o modo é sempre binário
    except OSError as exc:
        raise erro_de_gravacao(exc) from exc


def _gravar(arquivo: BinaryIO, pedaco: bytes) -> None:
    """Grava ``pedaco``; o ``OSError`` do disco não se confunde com o da rede, que também é ``OSError``."""
    try:
        arquivo.write(pedaco)
    except OSError as exc:
        raise erro_de_gravacao(exc) from exc
