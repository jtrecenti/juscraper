"""Coleta retomável: cada unidade lida vai para uma pasta, e a mesma chamada continua de onde parou.

É o motor único da retomada (``retomada="pasta"``), para todo método público
que faz mais de uma requisição. A unidade de progresso (:data:`UNIDADES`) é a
página de uma busca, o item de uma lista (processo ou documento) ou a página
de uma busca por cursor; o resto (pasta, trava, manifesto, índice, coleta
parcial e leitura) é o mesmo. A pasta de ``retomada=`` guarda:

- ``manifest.json``: o formato, a identidade da busca (tribunal, método e os
  parâmetros validados), a unidade, os ``*_fim`` que o pipeline preencheu com
  hoje na primeira sessão, a versão do juscraper que a criou, os totais lidos
  na última sessão, a ordem das páginas pedidas, na busca dividida por data
  o fim fixado das janelas e a regra de corte delas e as partes que
  chegaram ao fim (a busca por cursor, a janela conferida);
- ``indice.jsonl`` (:mod:`._indice`): uma linha por unidade concluída (com
  quantos itens e as chaves dela, para a conferência de repetição, o motivo
  do item que falhou, o cursor da página seguinte e o tamanho e o sha256 do
  arquivo da tabela, que a abertura da pasta confere); na busca dividida, uma
  por janela visitada (com o total dela) e, no portal que responde com um
  índice de listas, uma com as listas da janela e uma com o total de cada
  lista; na tentativa que recomeça, uma que descarta as unidades gravadas da
  parte. O arquivo só recebe linhas no fim, e a última linha de uma unidade vale;
- ``paginas/`` e ``partes/``: a tabela de cada unidade, já lida pelo parse
  do raspador, em JSON com gzip (:mod:`._tabelas`); ``partes/`` guarda as das
  janelas, das listas e das partes (:meth:`Retomada.parte`). A unidade que
  dá várias tabelas (as quatro do ``cpopg`` do TJSP) grava cada uma no seu
  arquivo (:func:`arquivo_da_tabela`);
- ``.lock``: a trava contra duas execuções na mesma pasta (:func:`travar_pasta`).

A unidade só conta como concluída com a tabela gravada (por troca atômica) e a
linha do índice depois dela: a queda entre os dois passos faz a retomada pedir
a unidade de novo. O laço comum (:func:`~juscraper.utils.pagination.baixar_paginas_pedidas`),
a divisão por data (:func:`~juscraper.utils.divisao_por_data.baixar_dividindo_por_data`)
e o laço de itens (:func:`~juscraper.core.failures.consultar_em_lote`)
recebem a :class:`Retomada` que :func:`baixar_com_retomada` abre no ``*_download``
do raspador, que devolve então a pasta; o ``*_parse`` a lê por
:func:`tabela_da_retomada`.
"""
from __future__ import annotations

import copy
import functools
import json
import os
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO, TypeVar

from ...core.avisos import avisar, listar_com_resto
from ...core.download import gravar_arquivo, temporario
from ...core.exceptions import ColetaParcialError, PastaRecusadaError
from ...core.failures import descrever_erro, repetir_resolve
from . import _tabelas
from ._identidade import campos_de_caminho, diferencas_da_busca, identidade_da_busca
from ._indice import INDICE, Indice, PaginaGravada, conferencia_do_arquivo
from .chaves import chave_da_parte, chaves_canonicas

if TYPE_CHECKING:
    import pandas as pd
    from pydantic import BaseModel

    from .conferencia import ItensDaPagina

MANIFESTO = "manifest.json"
TRAVA = ".lock"
FORMATO = 5
"""Versão do formato da pasta; a 2 separa as partes (``partes/``, ``ordem`` e ``totais`` por parte), a 4
grava o tamanho e o sha256 de cada arquivo de tabela no índice, e a 5 grava as tabelas em JSON com gzip, e não
em Parquet."""

PastaDeRetomada = str | os.PathLike[str]
# A regra de corte da busca dividida, gravada em ``divisao`` no manifesto (:func:`corte_proporcional_gravado`).
CORTE_PROPORCIONAL = "proporcional"
_Brutos = TypeVar("_Brutos")


def fins_abertos_da_pasta(pasta: PastaDeRetomada | None) -> dict[str, str]:
    """Os ``*_fim`` que a primeira sessão da pasta preencheu com hoje; vazio sem pasta ou manifesto.

    O pipeline de parâmetros os põe no lugar de hoje, para a retomada em
    outro dia repetir a mesma busca. O manifesto ilegível dá vazio aqui e
    levanta ao abrir a pasta (:class:`Retomada`).
    """
    if pasta is None:
        return {}
    try:
        manifesto = json.loads((Path(pasta) / MANIFESTO).read_text(encoding="utf-8"))
        fins = manifesto.get("fins_abertos") or {}
    except (OSError, ValueError, AttributeError):
        return {}
    return {str(chave): str(valor) for chave, valor in fins.items()} if isinstance(fins, dict) else {}


UNIDADES: dict[str, tuple[str, str, str]] = {
    "pagina": ("página", "páginas", "as"),
    "item": ("item", "itens", "os"),
    "cursor": ("busca", "buscas", "as"),
}
"""A unidade de progresso da coleta (o que cada linha do índice grava) e como as mensagens a chamam.

- ``pagina``: a página numerada de uma busca (o laço comum e a divisão por data);
- ``item``: um processo ou documento de uma lista (:func:`~juscraper.core.failures.consultar_em_lote`);
- ``cursor``: uma requisição de uma busca por cursor, gravada com o cursor da seguinte (no DataJud,
  depois do fallback de 504, uma página vem em várias).
"""


@functools.cache
def _versao() -> str:
    try:
        return metadata.version("juscraper")
    except metadata.PackageNotFoundError:  # pragma: no cover - instalação sem metadados
        return "desconhecida"


def arquivos_alheios(pasta: Path) -> list[str]:
    """Os nomes que impedem começar uma coleta na ``pasta`` sem manifesto; vazio na pasta livre.

    A pasta livre não existe, está vazia ou só tem o que uma coleta que caiu
    antes de gravar o primeiro manifesto deixou: a trava e o temporário do
    manifesto (:func:`~juscraper.core.download.temporario`). Qualquer outro
    arquivo é de outra coisa, e a pasta não é usada.
    """
    if not pasta.is_dir():
        return []
    sobras = {TRAVA, temporario(pasta / MANIFESTO).name}
    return sorted(item.name for item in pasta.iterdir() if item.name not in sobras)


class TravaDaPasta:
    """A trava exclusiva do arquivo :data:`TRAVA`, de :func:`travar_pasta` até :meth:`close`."""

    def __init__(self, arquivo: TextIO) -> None:
        """Trava ``arquivo`` sem esperar; a do sistema termina também quando o processo morre.

        Raises:
            OSError: Outra execução já trava o arquivo.
        """
        self._arquivo = arquivo
        self._processo = os.getpid()
        self._trancar(travar=True)

    def close(self) -> None:
        """Solta a trava e fecha o arquivo; de novo, não faz nada.

        O ``flock`` é da abertura do arquivo, que o filho de ``fork`` herda: só
        fechar deixaria a pasta travada enquanto ele tivesse a cópia. O
        ``LOCK_UN`` solta todas as cópias, e só o processo que travou o manda.
        """
        if self._arquivo.closed:
            return
        try:
            if os.getpid() == self._processo:
                self._trancar(travar=False)
        finally:
            self._arquivo.close()

    def _trancar(self, *, travar: bool) -> None:
        if sys.platform == "win32":  # pragma: no cover - Windows
            import msvcrt  # noqa: PLC0415 - só no Windows

            if travar:  # fechar solta a trava do Windows, e o filho não herda o arquivo
                msvcrt.locking(self._arquivo.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # noqa: PLC0415 - só em Unix; no topo, quebraria o import no Windows

            fcntl.flock(self._arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB if travar else fcntl.LOCK_UN)


def travar_pasta(pasta: Path) -> TravaDaPasta:
    """Trava a ``pasta`` (pelo arquivo :data:`TRAVA`) contra outra execução; feche a trava devolvida para liberar.

    Raises:
        PastaRecusadaError: Outra execução já trava a pasta.
    """
    arquivo = (pasta / TRAVA).open("a", encoding="utf-8")
    try:
        return TravaDaPasta(arquivo)
    except OSError as exc:
        arquivo.close()
        raise PastaRecusadaError(f"A pasta de retomada {pasta} já está em uso por outra execução.") from exc


def arquivo_da_tabela(arquivo: str, nome: str) -> str:
    """O arquivo da tabela ``nome`` da unidade gravada em ``arquivo``: ``0000001.<nome>.json.gz``."""
    return f"{arquivo.removesuffix(_tabelas.EXTENSAO)}.{chave_da_parte(nome)}{_tabelas.EXTENSAO}"


@dataclass
class _Pasta:
    """O estado de uma pasta aberta, que a pasta e todas as partes dela (:meth:`Retomada.parte`) compartilham."""

    caminho: Path
    identidade: dict[str, Any]
    unidade: str
    manifesto: dict[str, Any]
    indice: Indice
    trava: TravaDaPasta | None
    _arquivo_do_indice: TextIO | None = field(default=None, init=False)

    @property
    def tribunal(self) -> str:
        return str(self.identidade["tribunal"])

    def gravar_manifesto(self) -> None:
        conteudo = json.dumps(self.manifesto, ensure_ascii=False, indent=2).encode("utf-8")
        gravar_arquivo(conteudo, self.caminho / MANIFESTO)

    def acrescentar(self, registro: dict[str, Any]) -> None:
        """Acrescenta a linha ao ``indice.jsonl`` e ao índice em memória.

        O ``indice.jsonl`` abre na primeira linha e fica aberto até :meth:`fechar`.
        Cada linha sai do processo na hora (``flush``), como o arquivo da
        tabela, gravado antes dela: a coleta que morre (interrupção, erro,
        processo derrubado) não perde nenhuma das duas. O ``fsync`` fica para
        o fechamento, também o da coleta parcial; a queda do sistema no meio
        da sessão pode levar linhas (a retomada pede as unidades delas de
        novo) ou arquivos já indexados, e a conferência da abertura
        (:func:`_conferir_arquivos`) recusa a pasta com esses arquivos.
        """
        if self._arquivo_do_indice is None:
            self._arquivo_do_indice = (self.caminho / INDICE).open("a", encoding="utf-8")
        indice = self._arquivo_do_indice
        if self.indice.linha_cortada:  # a linha cortada por uma queda fica sozinha
            indice.write("\n")
            self.indice.linha_cortada = False
        indice.write(json.dumps(registro, ensure_ascii=False) + "\n")
        indice.flush()
        self.indice.aplicar(registro)

    def fechar(self) -> None:
        """Leva o ``indice.jsonl`` ao disco (``fsync``), fecha-o e libera a trava; sem apagar nada."""
        indice, self._arquivo_do_indice = self._arquivo_do_indice, None
        trava, self.trava = self.trava, None
        try:
            if indice is not None:
                with indice:
                    indice.flush()
                    os.fsync(indice.fileno())
        finally:
            if trava is not None:
                trava.close()


def _abrir_pasta(
    pasta: Path, identidade: dict[str, Any], fins_abertos: dict[str, str], unidade: str, caminhos: Iterable[str]
) -> _Pasta:
    """Confere a pasta, trava-a e lê o manifesto e o índice, antes de qualquer requisição.

    Raises:
        PastaRecusadaError: Ver :class:`Retomada`.
    """
    if unidade not in UNIDADES:
        raise ValueError(f"unidade={unidade!r}: use uma de {sorted(UNIDADES)}.")
    if pasta.exists() and not pasta.is_dir():
        raise PastaRecusadaError(f"retomada={str(pasta)!r} é um arquivo, não uma pasta.")
    if not (pasta / MANIFESTO).exists() and (alheios := arquivos_alheios(pasta)):
        raise PastaRecusadaError(
            f"A pasta {pasta} não é de uma retomada: tem {listar_com_resto(alheios[:5], len(alheios))}. "
            "Use uma pasta vazia ou nova."
        )
    pasta.mkdir(parents=True, exist_ok=True)
    trava = travar_pasta(pasta)
    try:
        estado = _Pasta(pasta, identidade, unidade, {}, Indice(pasta), trava)
        estado.manifesto = _manifesto_da_pasta(estado, fins_abertos, caminhos)
        _conferir_arquivos(estado)
    except BaseException:
        trava.close()
        raise
    anterior = estado.manifesto.get("juscraper")
    if estado.indice.n_paginas and anterior != _versao():
        avisar(
            f"{estado.tribunal}: a pasta {pasta} foi gravada pelo juscraper {anterior}, e esta sessão usa a "
            f"versão {_versao()}. As colunas das tabelas de cada versão podem diferir; confira o resultado."
        )
        estado.manifesto["juscraper"] = _versao()
        estado.gravar_manifesto()
    return estado


def _conferir_arquivos(estado: _Pasta) -> None:
    """Levanta se o arquivo de alguma unidade que vale não confere com o tamanho e o sha256 da linha dela.

    Lê cada arquivo de tamanho certo uma vez (:meth:`~._indice.Indice.danificados`). A mensagem
    diz os arquivos e o que fazer: apagá-los faz a retomada pedir de novo as
    unidades deles, salvo na busca por cursor e na parte concluída
    (:meth:`Retomada.concluir`), que não voltam a ser pedidas; aí, a saída é
    restaurar o arquivo ou usar outra pasta.

    Raises:
        PastaRecusadaError: Algum arquivo não confere; nada é apagado.
    """
    danificados = estado.indice.danificados(estado.caminho)
    if not danificados:
        return
    concluidas = estado.manifesto.get("concluidas", [])
    nao_volta = estado.unidade == "cursor" or any(
        concluida == parte or not concluida or parte.startswith(f"{concluida}/")
        for parte, _ in danificados.values()
        for concluida in concluidas
    )
    if nao_volta:
        saida = (
            "Restaure esses arquivos de uma cópia, ou use outra pasta: a parte deles já foi concluída (ou é uma "
            "busca por cursor), e a retomada não pediria de novo a unidade do arquivo apagado."
        )
    else:
        saida = (
            "Apague esses arquivos e repita a mesma chamada: a retomada pede de novo as unidades deles (a parte "
            "de cada um pode ser contada de novo e, se o total dela mudou, baixada inteira)."
        )
    descritos = [f"{arquivo} ({defeito})" for arquivo, (_, defeito) in sorted(danificados.items())]
    raise PastaRecusadaError(
        f"A pasta de retomada {estado.caminho} tem arquivo danificado, que não confere com o que a coleta gravou: "
        f"{listar_com_resto(descritos[:5], len(descritos))}. Nada foi apagado nem requisitado. {saida}"
    )


def corte_proporcional_gravado(divisao: object, pasta: Path) -> bool:
    """Se a divisão gravada no manifesto da ``pasta`` corta as janelas na proporção do total.

    É a regra de corte da pasta de retomada comum e da pasta antiga do Falcao,
    gravada em ``divisao`` (``"corte"``) na sessão que divide a busca. A pasta
    ainda não dividida vai gravar a regra proporcional; a dividida antes dela
    não tem a chave e parte ao meio, para refazer as mesmas janelas e não
    pedir de novo o que já está gravado.

    Raises:
        PastaRecusadaError: A pasta grava uma regra de corte que esta versão não conhece.
    """
    if not isinstance(divisao, dict):
        return True
    corte = divisao.get("corte")
    if corte not in (None, CORTE_PROPORCIONAL):
        raise PastaRecusadaError(
            f"A pasta de retomada {pasta} divide a busca pela regra de corte {corte!r}, que esta versão do "
            "juscraper não conhece; retome com a versão que a criou, ou use outra pasta."
        )
    return corte is not None


def _conferir_mesma_busca(estado: _Pasta, manifesto: dict[str, Any]) -> None:
    """Levanta se a pasta da mesma busca grava outra unidade ou uma regra de corte desconhecida."""
    if manifesto["unidade"] != estado.unidade:
        raise PastaRecusadaError(
            f"A pasta de retomada {estado.caminho} guarda {UNIDADES[manifesto['unidade']][1]}, e esta "
            f"coleta grava {UNIDADES[estado.unidade][1]}; use outra pasta."
        )
    corte_proporcional_gravado(manifesto.get("divisao"), estado.caminho)


def _ler_manifesto(arquivo: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """O manifesto em ``arquivo`` e a identidade, que o de outro formato pode não ter; o ilegível é recusado."""
    try:
        manifesto: dict[str, Any] = json.loads(arquivo.read_text(encoding="utf-8"))
        formato = manifesto["formato"]
        identidade = dict(manifesto["identidade"]) if formato == FORMATO else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise PastaRecusadaError(f"Manifesto de retomada corrompido em {arquivo}: {descrever_erro(exc)}") from exc
    if formato != FORMATO:
        raise PastaRecusadaError(f"A pasta {arquivo.parent} é de outro formato de retomada ({formato}).")
    return manifesto, identidade


def _manifesto_da_pasta(estado: _Pasta, fins_abertos: dict[str, str], caminhos: Iterable[str]) -> dict[str, Any]:
    """O manifesto da pasta, conferido contra a busca de agora; o novo, gravado, na pasta sem unidade gravada."""
    arquivo = estado.caminho / MANIFESTO
    if arquivo.exists():
        manifesto, anterior = _ler_manifesto(arquivo)
        diferencas = diferencas_da_busca(anterior, estado.identidade, caminhos)
        if diferencas is None:
            _conferir_mesma_busca(estado, manifesto)
            return manifesto
        if estado.indice.n_paginas or estado.indice.janelas:
            raise PastaRecusadaError(
                f"A pasta de retomada {estado.caminho} guarda outra busca "
                f"({diferencas}). Repita os mesmos parâmetros, inclusive paginas, "
                "ou use outra pasta."
            )
        # nada gravado: a chamada anterior parou antes, e esta recomeça
    estado.manifesto = {
        "formato": FORMATO,
        "identidade": estado.identidade,
        "unidade": estado.unidade,
        "fins_abertos": fins_abertos,
        "juscraper": _versao(),
        "totais": {},
        "ordem": {},
        "divisao": None,
        "caminhos": {},
        "concluidas": [],
    }
    estado.gravar_manifesto()
    return estado.manifesto


class Retomada:
    """A pasta de uma coleta retomável, aberta e travada, ou uma parte dela (:meth:`parte`); feche com :meth:`fechar`.

    Args:
        pasta: A pasta. Ausente, vazia ou só com o que uma coleta derrubada
            antes do primeiro manifesto deixou (:func:`arquivos_alheios`),
            começa uma coleta; com o manifesto da mesma busca, continua; com
            outra busca, levanta.
        identidade: A busca (:func:`identidade_da_busca`).
        fins_abertos: Os ``*_fim`` que o pipeline preencheu com hoje.
        unidade: A unidade de progresso (:data:`UNIDADES`).
        campos_de_caminho: Os campos de caminho da busca, normalizados também na gravada (:func:`diferencas_da_busca`).

    Raises:
        PastaRecusadaError: A pasta é um arquivo, guarda outra busca, tem
            arquivos que não são de uma retomada, o manifesto está corrompido
            ou é de outro formato, o arquivo de alguma unidade gravada não
            confere com o tamanho e o sha256 do índice, ou outra execução a
            usa. Subclasse de ``ValueError``; nada na pasta é apagado.
    """

    def __init__(
        self,
        pasta: Path,
        identidade: dict[str, Any],
        fins_abertos: dict[str, str] | None = None,
        *,
        unidade: str = "pagina",
        campos_de_caminho: Iterable[str] = (),
    ) -> None:
        """Abre a pasta, trava-a e confere o manifesto, antes de qualquer requisição."""
        self._estado = _abrir_pasta(pasta, identidade, dict(fins_abertos or {}), unidade, campos_de_caminho)
        self.prefixo: tuple[str, ...] = ()

    @property
    def pasta(self) -> Path:
        """A pasta aberta (a mesma em todas as partes)."""
        return self._estado.caminho

    @property
    def tribunal(self) -> str:
        """A sigla da busca, para as mensagens."""
        return self._estado.tribunal

    @property
    def manifesto(self) -> dict[str, Any]:
        """O manifesto da pasta, compartilhado pelas partes."""
        return self._estado.manifesto

    def fechar(self) -> None:
        """Leva o índice ao disco e libera a trava, sem apagar nada; numa :meth:`parte`, não faz nada."""
        if not self.prefixo:
            self._estado.fechar()

    def parte(self, nome: str) -> Retomada:
        """A mesma pasta, com as unidades, os totais e as janelas gravados na parte ``nome``, separados dos demais.

        Para a coleta feita de várias buscas, cada uma com o seu laço ou a sua
        divisão: as listas do índice (``listas_da_janela``), os meios de
        tramitação do TJPE, os aliases do DataJud. A parte de uma parte soma
        os nomes. O estado (manifesto, índice, trava) é um só, o da pasta
        aberta; a leitura (:func:`tabela_da_retomada`, :meth:`coleta_parcial`)
        pega a pasta inteira, as partes na ordem em que apareceram, e
        :meth:`fechar` só vale na pasta aberta.
        """
        vista = copy.copy(self)  # rasa: o estado é o mesmo objeto
        vista.prefixo = (*self.prefixo, chave_da_parte(nome))
        return vista

    def _chave(self, janela: str | None = None) -> str:
        """A chave da ``janela`` nesta parte; ``""`` é a raiz (o laço comum da pasta aberta)."""
        return "/".join((*self.prefixo, janela) if janela else self.prefixo)

    @property
    def _indice(self) -> Indice:
        return self._estado.indice

    # ------------------------------------------------------------------ unidades

    def gravadas(self, janela: str | None = None) -> dict[int, PaginaGravada]:
        """As unidades concluídas desta parte, sem janela (laço comum) ou da ``janela`` dada."""
        return dict(self._indice.paginas.get(self._chave(janela), {}))

    def _com_as_partes(self) -> list[str]:
        """As chaves com unidade gravada desta parte e das partes dela."""
        prefixo = self._chave()
        dentro = f"{prefixo}/"
        return [chave for chave in self._indice.paginas if not prefixo or chave == prefixo or chave.startswith(dentro)]

    def tem_itens(self) -> bool:
        """Se alguma página gravada nesta parte, ou nas partes dela, traz item."""
        paginas = self._indice.paginas
        return any(gravada.n_itens for chave in self._com_as_partes() for gravada in paginas[chave].values())

    def gravar(  # noqa: PLR0913 - a unidade, a tabela, as chaves e os campos de cada unidade
        self,
        pagina: int,
        tabela: pd.DataFrame | Mapping[str, pd.DataFrame],
        lidos: ItensDaPagina | None,
        *,
        janela: str | None = None,
        motivo: str | None = None,
        cursor: object = None,
    ) -> None:
        """Grava a tabela da unidade e, depois dela, a linha do índice.

        Args:
            pagina: O número da unidade: a página, a posição do item na lista
                (1-based) ou a página da busca por cursor.
            tabela: A tabela que o parse do raspador dá para a unidade, ou as
                tabelas dela por nome, quando o método público devolve várias
                (o ``cpopg`` do TJSP), cada uma no seu arquivo; a primeira é a
                principal, a que a coleta parcial lê.
            lidos: ``(n_itens, chaves)`` canônicas, para a conferência de repetição.
            janela: A janela da divisão por data, ou ``None`` no laço comum.
            motivo: Do item que falhou (:data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`).
            cursor: O cursor da página seguinte, na busca por cursor (JSON).

        A linha grava o tamanho e o sha256 dos bytes da tabela, tirados antes
        da gravação, sem reler o arquivo: a abertura da pasta os confere
        (:func:`_conferir_arquivos`). A unidade que já vale (o item que falhou
        e é pedido de novo) sai antes do índice, numa linha ``descartar`` só
        dela: o arquivo novo grava por cima do dela, e a queda antes da linha
        nova faz a retomada pedi-la de novo, e não recusar a pasta pelo
        arquivo que não confere com a linha antiga.

        Raises:
            ErroDeGravacaoError: O ``OSError`` da gravação da tabela.
        """
        chave = self._chave(janela)
        if chave:
            arquivo = f"partes/{chave}/{pagina:05d}{_tabelas.EXTENSAO}"
        else:
            arquivo = f"paginas/{pagina // 1000:04d}/{pagina:07d}{_tabelas.EXTENSAO}"
        if pagina in self._indice.paginas.get(chave, {}):
            self._estado.acrescentar({"janela": chave, "descartar": True, "pagina": pagina})
        if isinstance(tabela, Mapping):
            tabelas = {nome: self._gravar_tabela(uma, arquivo_da_tabela(arquivo, nome)) for nome, uma in tabela.items()}
            conferencia: dict[str, Any] = {"tabelas": tabelas}
        else:
            conferencia = self._gravar_tabela(tabela, arquivo)
        # Chegam canônicas; de novo aqui, para a chave longa nunca ir ao índice (só confere o tamanho da canônica).
        n_itens, chaves = chaves_canonicas(lidos) or (None, [])
        registro: dict[str, Any] = {
            "pagina": pagina, "janela": chave, "itens": n_itens, "chaves": list(chaves), "arquivo": arquivo,
            **conferencia,
        }
        if motivo is not None:
            registro["motivo"] = motivo
        if cursor is not None:
            registro["cursor"] = cursor
        self._estado.acrescentar(registro)

    def _gravar_tabela(self, tabela: pd.DataFrame, arquivo: str) -> dict[str, Any]:
        """Grava ``tabela`` em ``arquivo`` (relativo à pasta) e devolve o que vai para a linha do índice."""
        conteudo = _tabelas.em_bytes(tabela)
        gravar_arquivo(conteudo, self.pasta / arquivo)
        return {"arquivo": arquivo, **conferencia_do_arquivo(conteudo)}

    def descartar(self, janela: str | None = None) -> int:
        """Tira do índice e da leitura as unidades gravadas desta parte (ou da ``janela``), sem apagar arquivos.

        Para a coleta cuja tentativa recomeça: a parte incompleta cujo total
        mudou entre as sessões é baixada de novo desde a primeira unidade, e as
        unidades da tentativa anterior não entram na tabela, na coleta parcial
        nem em :meth:`gravadas`. Vai para o ``indice.jsonl`` uma linha, que
        vale no ponto em que está: as unidades gravadas depois dela são as da
        nova tentativa. Os arquivos ficam na pasta, e a nova tentativa grava
        por cima dos de mesmo número; a queda entre o arquivo novo e a linha
        dele faz a retomada pedir a unidade de novo, como em :meth:`gravar`. O
        total, as listas e a conclusão da parte não mudam. Sem unidade
        gravada, não grava nada.

        Returns:
            Quantas unidades saíram.
        """
        return self._descartar_chave(self._chave(janela))

    def _descartar_chave(self, chave: str) -> int:
        """:meth:`descartar` pela chave inteira (com o prefixo da parte); sem unidade, não grava nada."""
        n_unidades = len(self._indice.paginas.get(chave, {}))
        if n_unidades:
            self._estado.acrescentar({"janela": chave, "descartar": True})
        return n_unidades

    def ultima(self) -> tuple[int, PaginaGravada] | None:
        """A maior unidade gravada nesta parte e o registro dela (com o ``cursor``); ``None`` sem nenhuma."""
        gravadas = self._indice.paginas.get(self._chave(), {})
        if not gravadas:
            return None
        pagina = max(gravadas)
        return pagina, gravadas[pagina]

    def retomar_cursor(self) -> tuple[int, object] | None:
        """Onde a busca por cursor desta parte continua: ``(unidade seguinte, cursor da última gravada)``.

        ``(1, None)`` na parte sem unidade gravada; ``None`` na concluída
        (:meth:`concluir`), que não se pede de novo, e na que gravou a última
        unidade sem cursor da seguinte (a sessão caiu entre a gravação e
        :meth:`concluir`), que esta chamada conclui.
        """
        if self.concluida:
            return None
        ultima = self.ultima()
        if ultima is None:
            return 1, None
        if ultima[1].cursor is None:
            self.concluir()
            return None
        return ultima[0] + 1, ultima[1].cursor

    @property
    def concluida(self) -> bool:
        """Se a coleta desta parte chegou ao fim numa sessão anterior (:meth:`concluir`)."""
        return self._chave() in self.manifesto["concluidas"]

    def concluir(self) -> None:
        """Registra que a coleta desta parte chegou ao fim: a retomada não a pede de novo.

        A busca por cursor a conclui na última página; a coleta que confere
        cada parte no fim (a contagem de novo, as chaves), depois da conferência.
        """
        if not self.concluida:
            self.manifesto["concluidas"].append(self._chave())
            self._estado.gravar_manifesto()

    def total_da_janela(self, janela: str) -> int | None:
        """O total que a janela (ou a lista dela) informou na sessão que a visitou; ``None`` se não foi visitada."""
        return self._indice.janelas.get(self._chave(janela))

    def registrar_janela(self, janela: str, total: int | None) -> None:
        """Registra o total da janela visitada, que decide se ela se parte, antes de gravar as páginas dela.

        Vale também para a lista de uma janela (``janela/lista``), com o total
        que a lista informou. A janela completa ou partida não volta a ser
        contada (a divisão usa o total gravado); a incompleta, sim, e o total
        novo substitui o gravado: é ele que decide as páginas baixadas e,
        depois, se ela está completa. ``None`` esquece o total gravado: a
        parte é contada de novo (:meth:`trocar_total`).
        """
        chave = self._chave(janela)
        if self._indice.janelas.get(chave) != total:
            self._estado.acrescentar({"janela": chave, "total": total})

    def trocar_total(self, janela: str, total: int, partes: Iterable[str] = ()) -> tuple[int | None, int]:
        """Registra o ``total`` da janela contada de novo; se ele mudou desde a sessão anterior, ela recomeça.

        Saem da leitura as unidades gravadas da janela e das ``partes`` dela
        (as listas do índice; :meth:`descartar`, sem apagar arquivos), e o
        total gravado de cada parte é esquecido, para que ela seja contada de
        novo, também a que estava completa com total 0. O total novo da janela
        vai por último: a queda no meio faz a sessão seguinte recomeçá-la de novo.

        Returns:
            O total anterior (``None`` na janela não contada antes) e quantas unidades saíram.
        """
        anterior, n_unidades = self.total_da_janela(janela), 0
        if anterior is not None and anterior != total:
            n_unidades = self.descartar(janela)
            for parte in partes:
                n_unidades += self.descartar(parte)
                self.registrar_janela(parte, None)
        self.registrar_janela(janela, total)
        return anterior, n_unidades

    def listas(self, janela: str) -> list[str | None] | None:
        """As chaves das listas que o índice da janela ofereceu; ``None`` se ele não foi lido.

        ``[None]`` é a janela cuja página já era a lista, e ``[]``, o índice sem lista a pedir.
        """
        return self._indice.listas.get(self._chave(janela))

    def registrar_listas(self, janela: str, listas: list[str | None]) -> None:
        """Registra as listas do índice da janela (:meth:`listas`), para a retomada pular a janela completa.

        O índice relido com outras listas (uma que o portal criou depois)
        substitui o gravado, para que a janela só passe por completa com todas
        as listas de agora.
        """
        chave = self._chave(janela)
        if self._indice.listas.get(chave) != listas:
            self._estado.acrescentar({"janela": chave, "listas": listas})

    @property
    def totais(self) -> tuple[int, int | None] | None:
        """``(n_pags, n_resultados)`` da última sessão desta parte; ``None`` na primeira."""
        totais = self.manifesto["totais"].get(self._chave())
        return None if totais is None else (totais["n_pags"], totais["n_resultados"])

    def observar(self, n_pags: int, n_resultados: int | None) -> None:
        """Registra os totais desta sessão; se mudaram desde a sessão anterior, a parte recomeça (:meth:`trocar_total`).

        As unidades gravadas dela saem (:meth:`descartar`), com ``UserWarning``,
        e quem chamou baixa de novo as pedidas. O descarte vai antes dos totais
        novos: a queda no meio faz a sessão seguinte recomeçar de novo.
        """
        texto = self.mudanca_de_total(n_pags, n_resultados)
        if texto is not None and (n_unidades := self.descartar()):
            avisar(
                f"{texto} As {n_unidades} página(s) gravadas em {self.pasta} saem do resultado (os arquivos "
                "ficam), e a busca é baixada de novo desde a primeira página pedida."
            )
        self.registrar_totais(n_pags, n_resultados)

    def registrar_totais(self, n_pags: int, n_resultados: int | None) -> None:
        """Grava os totais desta sessão no manifesto, sem recomeçar; os mesmos não gravam nada."""
        if self.totais != (n_pags, n_resultados):
            self.manifesto["totais"][self._chave()] = {"n_pags": n_pags, "n_resultados": n_resultados}
            self._estado.gravar_manifesto()

    def mudanca_de_total(self, n_pags: int, n_resultados: int | None) -> str | None:
        """O aviso de que os totais desta parte mudaram desde a sessão anterior; ``None`` se não, ou na primeira."""
        anterior = self.totais
        if anterior is None or anterior == (n_pags, n_resultados):
            return None
        antes = anterior[1] if anterior[1] is not None else f"{anterior[0]} páginas"
        agora = n_resultados if n_resultados is not None else f"{n_pags} páginas"
        return f"{self.tribunal}: o total da busca mudou de {antes} para {agora} desde a sessão anterior."

    def ordenar(self, ordem: list[int]) -> None:
        """Registra a ordem das páginas pedidas, a da leitura da pasta; a crescente não precisa."""
        ordens, parte = self.manifesto["ordem"], self._chave()
        valor = None if ordem == sorted(ordem) else ordem
        if ordens.get(parte) == valor:
            return
        if valor is None:
            del ordens[parte]
        else:
            ordens[parte] = valor
        self._estado.gravar_manifesto()

    def fixar_fim(self, fim: str) -> str:
        """O fim das janelas da busca dividida: o da primeira sessão, gravado no manifesto, ou ``fim``.

        A retomada em outro dia refaz as mesmas janelas; o que entrar no
        portal depois desse fim fica de fora.
        """
        divisao = self.manifesto.get("divisao")
        if divisao is None:
            self.manifesto["divisao"] = {"fim": fim, "corte": CORTE_PROPORCIONAL}
            self._estado.gravar_manifesto()
            return fim
        return str(divisao["fim"])

    @property
    def corte_proporcional(self) -> bool:
        """Se a busca dividida desta pasta corta as janelas na proporção do total (:func:`corte_proporcional_gravado`).

        A regra é a da sessão que fixou o fim (:meth:`fixar_fim`); a regra
        desconhecida já recusou a pasta ao abri-la.
        """
        return corte_proporcional_gravado(self.manifesto.get("divisao"), self.pasta)

    @property
    def caminho(self) -> str | None:
        """O caminho da coleta desta parte, gravado na sessão que a começou: ``"divisao"``, ``"laco"`` ou ``None``.

        A raiz sem caminho gravado e com o fim da divisão fixado (:meth:`fixar_fim`) é a pasta da busca que cabia
        no teto, gravada pela divisão antes de a página 1 decidir (até 12/2026): o caminho dela é a divisão. Só a
        raiz: o fim é um só na pasta, e a parte de outra busca (o meio do TJPE) sem caminho ainda não começou.
        """
        anterior: str | None = self.manifesto["caminhos"].get(self._chave())
        if anterior is None and not self.prefixo and self.manifesto.get("divisao") is not None:
            return "divisao"
        return anterior

    def manter_divisao(self, *, dividir: bool) -> bool:
        """Se a coleta desta parte é dividida por data: o caminho da sessão que começou a pasta, ou ``dividir``.

        A dividida segue dividida, também quando a busca agora cabe no teto: a
        busca original tem o total gravado e se parte nas mesmas janelas. A
        baixada sem divisão que agora passa do teto mudou de total e recomeça
        (:meth:`observar`), dividida, também a completa: as unidades gravadas
        da parte e das partes dela (as listas do índice) saem da leitura, sem apagar
        arquivos, com ``UserWarning``; sem isso, a divisão as baixaria de
        novo, em outras partes, e a pasta juntaria as duas. O caminho é o de
        :attr:`caminho`.
        """
        caminhos, parte, anterior = self.manifesto["caminhos"], self._chave(), self.caminho
        if anterior == "divisao":
            return True
        # A tentativa que recomeça: as páginas do laço saem antes do caminho novo, que a queda no meio refaz.
        if anterior == "laco" and dividir and (n_paginas := sum(map(self._descartar_chave, self._com_as_partes()))):
            avisar(
                f"{self.tribunal}: a busca passou do teto desde a sessão que começou a pasta {self.pasta}, que a "
                f"baixava sem divisão. As {n_paginas} página(s) gravadas saem do resultado (os arquivos ficam), e "
                "a busca é baixada de novo, dividida por data."
            )
        if anterior != (caminho := "divisao" if dividir else "laco"):
            caminhos[parte] = caminho
            self._estado.gravar_manifesto()
        return dividir

    # ------------------------------------------------------------------ leitura

    def coleta_parcial(
        self, exc: Exception, vazia: Callable[[], pd.DataFrame] | None = None, mensagem: str | None = None
    ) -> ColetaParcialError | None:
        """O ``ColetaParcialError`` da falha ``exc``, com tudo o que está na pasta; ``None`` sem unidade gravada.

        As tabelas são lidas no primeiro acesso a ``.resultado``, e não aqui:
        numa coleta de dezenas de milhares de unidades, ler a pasta inteira
        atrasaria o erro também para quem não usa o parcial. A lista dos
        arquivos é a de agora, e eles têm de continuar na pasta até o acesso;
        a falha da leitura sobe no acesso, com uma nota, e a da unidade
        continua no erro (``__cause__`` e ``falhas``). A falha que
        :func:`~juscraper.core.failures.repetir_resolve` recusa não vira
        coleta parcial: repetir a chamada não a resolve.
        """
        if not self._indice.n_paginas or not repetir_resolve(exc):
            return None
        singular, plural, artigo = UNIDADES[self._estado.unidade]
        texto = (
            f"{self.tribunal}: a coleta parou ({descrever_erro(exc)}). O que está gravado em {self.pasta} "
            f"({self._indice.n_paginas} {singular if self._indice.n_paginas == 1 else plural}) vai para o atributo "
            ".resultado do erro, lido da pasta no primeiro acesso; repita a mesma chamada, com a mesma retomada=, "
            f"para baixar só {artigo} que faltam."
        )
        if mensagem:
            texto = f"{texto} {mensagem}"
        # Os nomes, já no índice: a lista guardada no erro custa só as referências.
        # Absoluta: o acesso pode vir depois de um ``os.chdir``.
        pasta, arquivos = self.pasta.absolute(), self._indice.arquivos(self.manifesto["ordem"])
        vazia = vazia or _tabela_vazia

        def ler() -> pd.DataFrame:
            try:
                tabela: pd.DataFrame = _tabelas.juntar(pasta, arquivos, vazia)
            except Exception as erro_de_leitura:
                erro_de_leitura.add_note(
                    f"O que está gravado em {pasta} não pôde ser lido; repita a mesma chamada, "
                    "com a mesma retomada=, para baixar só o que falta."
                )
                raise
            return tabela

        return ColetaParcialError(texto, resultado=ler, falhas=[(None, None, exc)])

    def levantar_parcial(
        self, exc: Exception, vazia: Callable[[], pd.DataFrame] | None = None, mensagem: str | None = None
    ) -> None:
        """Levanta o :meth:`coleta_parcial` da falha ``exc``; volta sem levantar quando não há o que guardar.

        As falhas que :func:`~juscraper.core.failures.repetir_resolve` recusa
        voltam também: quem chamou relança ``exc``.

        Raises:
            ColetaParcialError: Com o que está na pasta.
        """
        erro = self.coleta_parcial(exc, vazia, mensagem)
        if erro is not None:
            raise erro from exc


def _tabela_vazia() -> pd.DataFrame:
    import pandas as pd  # noqa: PLC0415 - o pacote de paginação não carrega o pandas no import

    return pd.DataFrame()


@contextmanager
def abrir_retomada(
    inp: BaseModel, *, tribunal: str, metodo: str, unidade: str = "pagina", identidade: dict[str, Any] | None = None
) -> Iterator[Retomada | None]:
    """Abre a pasta ``inp.retomada`` para o ``*_download``; ``None`` sem ela.

    A identidade da busca sai de ``inp`` (:func:`identidade_da_busca`, com
    ``identidade`` como ``extra``). A falha que sai da coleta com alguma
    unidade gravada vira ``ColetaParcialError`` com o que está na pasta
    (:meth:`Retomada.levantar_parcial`), também a que o laço não converteu
    (a abertura da busca, o login); a interrupção manual e a falha sem
    unidade gravada ganham uma nota com a pasta. No fim, o índice vai ao
    disco e a trava é liberada; com um erro já subindo, a falha de disco
    desse fechamento entra nele como nota, em vez de tomar o lugar dele.
    """
    pasta = getattr(inp, "retomada", None)
    if pasta is None:
        yield None
        return
    retomada = Retomada(
        Path(pasta),
        identidade_da_busca(inp, tribunal=tribunal, metodo=metodo, extra=identidade),
        getattr(inp, "fins_abertos", None),
        unidade=unidade,
        campos_de_caminho=campos_de_caminho(type(inp)),
    )
    try:
        try:
            yield retomada
        except Exception as erro:
            retomada.levantar_parcial(erro)
            _anotar_pasta(erro, retomada)
            raise
        except BaseException as erro:  # a interrupção manual: sobe como veio, com a pasta
            _anotar_pasta(erro, retomada)
            raise
    except BaseException as erro:
        _fechar_sem_esconder(retomada, erro)
        raise
    retomada.fechar()


def _fechar_sem_esconder(retomada: Retomada, erro: BaseException) -> None:
    """Fecha a pasta com ``erro`` já subindo; o erro de disco do fechamento vai numa nota dele, sem trocá-lo."""
    try:
        retomada.fechar()
    except OSError as exc:
        erro.add_note(f"O índice de {retomada.pasta} não foi levado ao disco ao fechar a pasta: {descrever_erro(exc)}.")


def _anotar_pasta(erro: BaseException, retomada: Retomada) -> None:
    if repetir_resolve(erro):
        erro.add_note(
            f"A coleta está em {retomada.pasta}: repita a mesma chamada, com a mesma retomada=, "
            "para baixar só o que falta."
        )


def baixar_com_retomada(  # noqa: PLR0913 - a busca, o laço e os ganchos da pasta
    inp: BaseModel,
    *,
    tribunal: str,
    metodo: str,
    baixar: Callable[[Retomada | None], _Brutos],
    unidade: str = "pagina",
    identidade: dict[str, Any] | None = None,
) -> _Brutos | str:
    """O retorno do ``*_download``: ``baixar(None)`` sem ``inp.retomada``; com ela, ``baixar(retomada)`` e a pasta.

    Abre a pasta por :func:`abrir_retomada` (que confere a busca, trava a
    pasta e converte a falha em coleta parcial) e passa a :class:`Retomada` a
    ``baixar``, que a repassa ao laço (``retomada=``). O que muda entre
    raspadores fica em ``baixar``, que recebe ``None`` sem a pasta (por
    exemplo, um ``ler_parcial`` que depende dela), e ``metodo`` pode vir da
    chamada. ``unidade`` é a de :data:`UNIDADES`; ``identidade`` acrescenta à
    busca o que não está no schema.
    """
    with abrir_retomada(inp, tribunal=tribunal, metodo=metodo, unidade=unidade, identidade=identidade) as retomada:
        brutos = baixar(retomada)
    return brutos if retomada is None else str(retomada.pasta)


def tabela_da_retomada(
    brutos: list[Any] | PastaDeRetomada, ler: Callable[[list[Any]], pd.DataFrame], *, tribunal: str, metodo: str
) -> pd.DataFrame:
    """O que o ``*_parse`` devolve: ``ler(brutos)`` das unidades brutas, ou as tabelas da pasta de ``retomada``.

    Com a pasta (o retorno do ``*_download`` com ``retomada``), junta as
    tabelas gravadas, na ordem da coleta; sem unidade gravada (busca vazia),
    devolve ``ler([])``. Na pasta de várias tabelas por unidade, a principal
    (as outras: :func:`tabelas_da_retomada`). ``tribunal`` e ``metodo`` são os
    que o ``*_download`` passou a :func:`baixar_com_retomada`.

    Raises:
        ValueError: O caminho não é de uma pasta de retomada.
        PastaRecusadaError: Ver :func:`_pasta_para_ler`.
    """
    if not isinstance(brutos, (str, os.PathLike)):
        return ler(brutos)
    pasta, manifesto = _pasta_para_ler(brutos, tribunal=tribunal, metodo=metodo)
    lida: pd.DataFrame = _tabelas.juntar(pasta, Indice(pasta).arquivos(manifesto["ordem"]), lambda: ler([]))
    return lida


def tabelas_da_retomada(
    caminho: PastaDeRetomada, vazias: Mapping[str, Callable[[], pd.DataFrame]], *, tribunal: str, metodo: str
) -> dict[str, pd.DataFrame]:
    """Cada tabela por nome (``vazias``: a tabela sem unidade gravada) da pasta de várias, com o índice lido uma vez.

    A conferência e as exceções são as de :func:`tabela_da_retomada`.
    """
    pasta, manifesto = _pasta_para_ler(caminho, tribunal=tribunal, metodo=metodo)
    indice, juntar = Indice(pasta), _tabelas.juntar
    return {nome: juntar(pasta, indice.arquivos(manifesto["ordem"], nome), vazia) for nome, vazia in vazias.items()}


def _pasta_para_ler(caminho: PastaDeRetomada, *, tribunal: str, metodo: str) -> tuple[Path, dict[str, Any]]:
    """A pasta de ``caminho`` e o manifesto dela, conferidos antes da leitura; nada é apagado nem gravado.

    Sem a conferência, a pasta de outra coleta (a do ``cposg`` no ``cpopg_parse``) voltaria vazia.

    Raises:
        ValueError: Falta o manifesto: não é uma pasta de retomada.
        PastaRecusadaError: O manifesto é ilegível, de outro formato ou de outra coleta.
    """
    pasta = Path(caminho)
    arquivo = pasta / MANIFESTO
    if not arquivo.exists():
        raise ValueError(f"{pasta} não é uma pasta de retomada: falta o {MANIFESTO}.")
    manifesto, identidade = _ler_manifesto(arquivo)
    gravada = (identidade.get("tribunal"), identidade.get("metodo"))
    if gravada != (tribunal, metodo):
        raise PastaRecusadaError(
            f"A pasta de retomada {pasta} guarda a coleta de {gravada[0]}.{gravada[1]}, e esta leitura é a de "
            f"{tribunal}.{metodo}; leia-a pelo método que a gravou. Nada foi apagado."
        )
    return pasta, manifesto
