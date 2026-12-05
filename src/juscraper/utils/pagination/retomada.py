"""Coleta retomável: cada página lida vai para uma pasta, e a mesma chamada continua de onde parou.

A pasta de ``retomada=`` guarda:

- ``manifest.json``: o formato, a identidade da busca (tribunal, método e os
  parâmetros validados), os ``*_fim`` que o pipeline preencheu com hoje na
  primeira sessão, a versão do juscraper que a criou, os totais lidos na
  última sessão, a ordem das páginas pedidas e, na busca dividida por data, o
  fim fixado das janelas;
- ``indice.jsonl``: uma linha por página concluída (com quantos itens e as
  chaves dela, para a conferência de repetição); na busca dividida, uma por
  janela visitada (com o total dela) e, no portal que responde com um índice
  de listas, uma com as listas da janela e uma com o total de cada lista. O
  arquivo só recebe linhas no fim;
- ``paginas/`` e ``partes/``: a tabela de cada página, já lida pelo parse
  do raspador, em Parquet; ``partes/`` guarda as das janelas, das listas e
  das partes (:meth:`Retomada.parte`);
- ``.lock``: a trava contra duas execuções na mesma pasta.

A página só conta como concluída com a tabela gravada (por troca atômica) e a
linha do índice depois dela: a queda entre os dois passos faz a retomada pedir
a página de novo. O laço comum (:func:`~juscraper.utils.pagination.baixar_paginas_pedidas`)
e a divisão por data (:func:`~juscraper.utils.divisao_por_data.baixar_dividindo_por_data`)
recebem a :class:`Retomada` que :func:`baixar_com_retomada` abre no ``*_download``
do raspador, que devolve então a pasta; o ``*_parse`` a lê por
:func:`tabela_da_retomada`.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import sys
from collections.abc import Callable, Hashable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import import_module, metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO, TypeVar

from ...core.avisos import avisar
from ...core.download import gravar_arquivo
from ...core.exceptions import ColetaParcialError, ExtraAusenteError, PastaRecusadaError
from ..texto import para_ascii
from .selecao import identificar_selecao

if TYPE_CHECKING:
    import pandas as pd
    import pyarrow as pa
    from pydantic import BaseModel

    from .conferencia import ItensDaPagina

MANIFESTO = "manifest.json"
INDICE = "indice.jsonl"
TRAVA = ".lock"
FORMATO = 2
"""Versão do formato da pasta; a 2 separa as partes (``partes/``, ``ordem`` e ``totais`` por parte)."""
COLUNAS_JSON = b"juscraper:colunas_json"
"""Chave, nos metadados do Parquet, das colunas gravadas em JSON (:func:`_em_parquet`)."""

PastaDeRetomada = str | os.PathLike[str]


_Brutos = TypeVar("_Brutos")


def identidade_da_busca(inp: BaseModel, *, tribunal: str, metodo: str) -> dict[str, Any]:
    """A busca que a pasta guarda: tribunal, método e os parâmetros validados, sem a própria ``retomada``.

    A seleção ``paginas`` entra na forma canônica (``paginas=3`` e
    ``range(1, 4)`` são a mesma), e a pasta só retoma a mesma seleção.
    """
    busca = inp.model_dump(mode="json", exclude={"retomada", "paginas"})
    busca["paginas"] = identificar_selecao(getattr(inp, "paginas_normalizadas", None))
    return {"tribunal": tribunal, "metodo": metodo, "busca": busca}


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


def chave_canonica(chave: Hashable) -> Hashable:
    """A chave de um item como ela volta do ``indice.jsonl``: texto e inteiro ficam, o resto vira texto JSON.

    A conferência de repetição e a retirada dos repetidos entre janelas
    comparam as chaves da página nova com as das páginas gravadas; as duas
    passam por aqui.
    """
    if chave is None or isinstance(chave, (str, int)):
        return chave
    return json.dumps(chave, ensure_ascii=False, sort_keys=True, default=str)


def chaves_canonicas(lidos: ItensDaPagina | None) -> ItensDaPagina | None:
    """``(n_itens, chaves)`` com as chaves por :func:`chave_canonica`."""
    if lidos is None:
        return None
    n_itens, chaves = lidos
    return n_itens, [chave_canonica(chave) for chave in chaves]


def _versao() -> str:
    try:
        return metadata.version("juscraper")
    except metadata.PackageNotFoundError:  # pragma: no cover - instalação sem metadados
        return "desconhecida"


def exigir_pyarrow(tribunal: str | None = None) -> None:
    """Levanta ``ExtraAusenteError`` com a instalação a fazer quando falta o pyarrow, que grava o Parquet.

    Chamada ao abrir a pasta, antes de qualquer requisição.
    """
    try:
        import_module("pyarrow")  # extra opcional `retomada`: só confere a instalação
    except ImportError as exc:
        # O pyarrow instalado que não carrega (o 23 com o numpy 1) também pede o extra, que traz o numpy 2.
        ausente = isinstance(exc, ModuleNotFoundError) and exc.name == "pyarrow"
        raise ExtraAusenteError(
            "pyarrow",
            "retomada",
            uso="a retomada (retomada=), que grava cada página em Parquet,",
            tribunal=tribunal,
            complemento="" if ausente else f"O pyarrow instalado não carregou: {exc}",
        ) from exc


def _travar(arquivo: TextIO) -> None:
    """Trava exclusiva e sem espera; a do sistema termina também quando o processo morre."""
    if sys.platform == "win32":  # pragma: no cover - Windows
        import msvcrt  # noqa: PLC0415 - só no Windows

        msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl  # noqa: PLC0415 - só em Unix; no topo, quebraria o import no Windows

        fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)


def chave_da_janela(inicio: str | None, fim: str | None) -> str:
    """A janela de datas como nome de pasta e chave do índice: ``AAAA-MM-DD_AAAA-MM-DD``, vazio no limite aberto."""
    return f"{inicio or ''}_{fim or ''}"


def chave_da_parte(nome: str) -> str:
    """O nome de uma parte (lista do índice, meio de tramitação) como nome de pasta, em ASCII.

    Os acentos saem (``"Acórdãos"`` vira ``"Acordaos"``): o sistema de
    arquivos que grava o nome acentuado em outra forma Unicode (o HFS+ do
    Mac) devolveria, na listagem da pasta, um nome que o índice não acha. O
    que não é letra, dígito, ``.`` ou ``-`` vira ``_``; a barra separa as
    partes na chave, e não pode vir do nome.
    """
    return re.sub(r"[^A-Za-z0-9.-]+", "_", para_ascii(nome)).strip("_.") or "_"


def chaves_das_listas(nomes: list[str]) -> list[str]:
    """As chaves (:func:`chave_da_parte`) das listas de um índice, sem repetir.

    Nomes diferentes que dão a mesma chave (``"A/B"`` e ``"A_B"``) levam todos
    um sufixo tirado do nome, e não da posição: a ordem do índice pode mudar
    entre sessões, e cada lista tem de voltar à sua parte. Só o nome repetido
    igual leva a posição.
    """
    simples = [chave_da_parte(nome) for nome in nomes]
    nomes_por_chave: dict[str, set[str]] = {}
    for nome, chave in zip(nomes, simples, strict=True):
        nomes_por_chave.setdefault(chave, set()).add(nome)
    chaves: list[str] = []
    usadas: set[str] = set()
    for posicao, (nome, simples_do_nome) in enumerate(zip(nomes, simples, strict=True)):
        chave = simples_do_nome
        if len(nomes_por_chave[chave]) > 1:
            chave = f"{chave}-{hashlib.sha1(nome.encode('utf-8'), usedforsecurity=False).hexdigest()[:8]}"
        if chave in usadas:
            chave = f"{chave}-{posicao + 1}"
        usadas.add(chave)
        chaves.append(chave)
    return chaves


@dataclass(frozen=True)
class PaginaGravada:
    """Uma página concluída: quantos itens, as chaves (canônicas) e o arquivo da tabela."""

    n_itens: int | None
    chaves: tuple[Hashable, ...]
    arquivo: str


class _Indice:
    """O ``indice.jsonl`` de uma pasta: as páginas concluídas, os totais das janelas visitadas e as listas delas."""

    def __init__(self, pasta: Path) -> None:
        # parte -> página -> gravada: cada parte se lê sem varrer as páginas das outras.
        self.paginas: dict[str | None, dict[int, PaginaGravada]] = {}
        self.janelas: dict[str, int] = {}
        self.listas: dict[str, list[str | None]] = {}
        # A ordem em que cada parte (janela, lista ou ``None``, a do laço comum) aparece: a ordem da coleta.
        self.partes: dict[str | None, int] = {}
        arquivo = pasta / INDICE
        if not arquivo.exists():
            return
        texto = arquivo.read_text(encoding="utf-8")
        if texto and not texto.endswith("\n"):
            # A linha cortada por uma queda fica sozinha: a próxima gravação não cola nela.
            with arquivo.open("a", encoding="utf-8") as indice:
                indice.write("\n")
        # Uma listagem só, e não um ``exists()`` por linha: em pasta sincronizada, cada consulta custa caro.
        gravados = {
            arquivo.relative_to(pasta).as_posix()
            for sub in ("paginas", "partes")
            for arquivo in (pasta / sub).rglob("*.parquet")
        }
        for linha in texto.splitlines():
            try:
                registro = json.loads(linha)
            except ValueError:
                continue  # a linha cortada por uma queda no meio da gravação: a página é pedida de novo
            # O total e as listas de uma janela valem pelo último registro: a sessão que os relê e acha outros os grava.
            if "total" in registro:
                self.janelas[registro["janela"]] = registro["total"]
            elif "listas" in registro:
                self.listas[registro["janela"]] = registro["listas"]
            elif registro["arquivo"] in gravados:
                gravada = PaginaGravada(registro["itens"], tuple(registro["chaves"]), registro["arquivo"])
                self.paginas.setdefault(registro["janela"], {})[registro["pagina"]] = gravada
            else:
                continue
            self.partes.setdefault(registro["janela"], len(self.partes))

    def arquivos(self, ordens: dict[str, list[int]]) -> list[str]:
        """Os arquivos das páginas, relativos à pasta, na ordem da coleta: parte a parte, na ordem em que apareceram.

        Dentro de cada parte, na ``ordens[parte]`` pedida (``""`` é a parte ``None``) ou crescente.
        """
        arquivos: list[str] = []
        for parte in sorted(self.paginas, key=lambda parte: self.partes.get(parte, len(self.partes))):
            paginas = self.paginas[parte]
            arquivos += [paginas[pagina].arquivo for pagina in _na_ordem(paginas, ordens.get(parte or "", []))]
        return arquivos

    @property
    def n_paginas(self) -> int:
        """Quantas páginas concluídas a pasta tem, somadas as partes."""
        return sum(len(paginas) for paginas in self.paginas.values())


def _na_ordem(paginas: Iterable[int], ordem: list[int]) -> list[int]:
    """As ``paginas`` na ``ordem`` pedida; as que ela não traz vão depois, em ordem crescente."""
    posicao = {pagina: indice for indice, pagina in enumerate(ordem)}
    return sorted(paginas, key=lambda pagina: posicao.get(pagina, pagina + len(ordem)))


class Retomada:
    """A pasta de uma coleta retomável, aberta e travada; feche com :meth:`fechar`.

    Args:
        pasta: A pasta. Ausente ou vazia, começa uma coleta; com o manifesto
            da mesma busca, continua; com outra busca, levanta.
        identidade: A busca (:func:`identidade_da_busca`).

    Raises:
        ExtraAusenteError: Sem o pyarrow (subclasse de ``ImportError``).
        ValueError: A pasta guarda outra busca, tem arquivos que não são de
            uma retomada, o manifesto está corrompido ou outra execução a usa.
    """

    def __init__(self, pasta: Path, identidade: dict[str, Any], fins_abertos: dict[str, str] | None = None) -> None:
        """Abre a pasta, trava-a e confere o manifesto, antes de qualquer requisição."""
        exigir_pyarrow(identidade.get("tribunal"))
        self.pasta = pasta
        self.identidade = identidade
        self.fins_abertos = dict(fins_abertos or {})
        self.tribunal: str = identidade["tribunal"]
        self._trava: TextIO | None = None
        # As partes de :meth:`parte` em que esta vista grava; vazio na pasta aberta.
        self.prefixo: tuple[str, ...] = ()
        if pasta.exists() and not pasta.is_dir():
            raise PastaRecusadaError(f"retomada={str(pasta)!r} é um arquivo, não uma pasta.")
        if pasta.is_dir() and not (pasta / MANIFESTO).exists():
            ocupada = sorted(p.name for p in pasta.iterdir() if p.name != TRAVA)
            if ocupada:
                raise PastaRecusadaError(
                    f"A pasta {pasta} tem arquivos ({', '.join(ocupada[:3])}) e não é de uma retomada: "
                    "use uma pasta vazia ou nova."
                )
        pasta.mkdir(parents=True, exist_ok=True)
        self._trava = (pasta / TRAVA).open("a", encoding="utf-8")
        try:
            _travar(self._trava)
        except OSError as exc:
            self.fechar()
            raise PastaRecusadaError(f"A pasta de retomada {pasta} já está em uso por outra execução.") from exc
        self._indice = _Indice(pasta)
        try:
            self.manifesto = self._abrir_manifesto()
        except BaseException:
            self.fechar()
            raise
        anterior = self.manifesto.get("juscraper")
        if self._indice.n_paginas and anterior != _versao():
            avisar(
                f"{self.tribunal}: as páginas em {pasta} foram lidas pelo juscraper {anterior}, e esta sessão usa a "
                f"versão {_versao()}. As colunas das tabelas de cada versão podem diferir; confira o resultado."
            )
            self.manifesto["juscraper"] = _versao()
            self._gravar_manifesto()

    @property
    def caminho(self) -> str:
        """A pasta, como texto: o retorno do ``*_download`` com ``retomada``."""
        return str(self.pasta)

    def fechar(self) -> None:
        """Libera a trava, sem apagar nada; numa :meth:`parte`, não faz nada."""
        if self._trava is not None and not self.prefixo:
            self._trava.close()
            self._trava = None

    def parte(self, nome: str) -> Retomada:
        """A mesma pasta, com as páginas, os totais e as janelas gravados na parte ``nome``, separados dos demais.

        Para a coleta feita de várias buscas, cada uma com o seu laço de
        páginas ou a sua divisão: as listas do índice (``listas_da_janela``)
        e os meios de tramitação do TJPE. A parte de uma parte soma os
        nomes. :meth:`tabela` e :meth:`coleta_parcial` continuam lendo a pasta
        inteira, as partes na ordem em que apareceram; :meth:`fechar` só
        vale na pasta aberta.
        """
        vista = copy.copy(self)
        vista.prefixo = (*self.prefixo, chave_da_parte(nome))
        return vista

    def _chave(self, janela: str | None = None) -> str | None:
        """A chave da ``janela`` nesta parte; ``None`` é a página do laço comum da pasta aberta."""
        return "/".join((*self.prefixo, janela) if janela else self.prefixo) or None

    # ------------------------------------------------------------------ manifesto e índice

    def _abrir_manifesto(self) -> dict[str, Any]:
        arquivo = self.pasta / MANIFESTO
        if not arquivo.exists():
            return self._novo_manifesto()
        try:
            manifesto: dict[str, Any] = json.loads(arquivo.read_text(encoding="utf-8"))
            formato, anterior = manifesto["formato"], manifesto["identidade"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise PastaRecusadaError(f"Manifesto de retomada corrompido em {arquivo}: {exc!r}") from exc
        if formato != FORMATO:
            raise PastaRecusadaError(
                f"A pasta {self.pasta} é de outro formato de retomada ({formato}); use outra pasta."
            )
        if anterior == self.identidade:
            return manifesto
        if not self._indice.n_paginas and not self._indice.janelas:
            return self._novo_manifesto()  # nada baixado: a chamada anterior parou antes, e esta recomeça
        raise PastaRecusadaError(
            f"A pasta de retomada {self.pasta} guarda outra busca ({_diferencas(anterior, self.identidade)}). "
            "Repita os mesmos parâmetros, inclusive paginas, ou use outra pasta."
        )

    def _novo_manifesto(self) -> dict[str, Any]:
        self.manifesto = {
            "formato": FORMATO,
            "identidade": self.identidade,
            "fins_abertos": self.fins_abertos,
            "juscraper": _versao(),
            "totais": {},
            "ordem": {},
            "divisao": None,
            "caminhos": {},
        }
        self._gravar_manifesto()
        return self.manifesto

    def _gravar_manifesto(self) -> None:
        conteudo = json.dumps(self.manifesto, ensure_ascii=False, indent=2).encode("utf-8")
        gravar_arquivo(conteudo, self.pasta / MANIFESTO)

    def _acrescentar(self, registro: dict[str, Any]) -> None:
        with (self.pasta / INDICE).open("a", encoding="utf-8") as indice:
            indice.write(json.dumps(registro, ensure_ascii=False) + "\n")
            indice.flush()
            os.fsync(indice.fileno())

    # ------------------------------------------------------------------ páginas

    def gravadas(self, janela: str | None = None) -> dict[int, PaginaGravada]:
        """As páginas concluídas desta parte, sem janela (laço comum) ou da ``janela`` dada."""
        return dict(self._indice.paginas.get(self._chave(janela), {}))

    def tem_itens(self) -> bool:
        """Se alguma página gravada nesta parte, ou nas partes dela, traz item."""
        prefixo = self._chave()
        dentro = f"{prefixo}/"
        return any(
            gravada.n_itens
            for chave, paginas in self._indice.paginas.items()
            if prefixo is None or chave == prefixo or (chave or "").startswith(dentro)
            for gravada in paginas.values()
        )

    def gravar(
        self, pagina: int, tabela: pd.DataFrame, lidos: ItensDaPagina | None, *, janela: str | None = None
    ) -> None:
        """Grava a tabela da página e, depois dela, a linha do índice com os itens e as chaves.

        Raises:
            ErroDeGravacaoError: O ``OSError`` da gravação da tabela.
        """
        chave = self._chave(janela)
        if chave is None:
            arquivo = f"paginas/{pagina // 1000:04d}/{pagina:07d}.parquet"
        else:
            arquivo = f"partes/{chave}/{pagina:05d}.parquet"
        gravar_arquivo(_em_parquet(tabela), self.pasta / arquivo)
        n_itens, chaves = (None, []) if lidos is None else lidos  # chaves já canônicas (chaves_canonicas)
        self._acrescentar(
            {"pagina": pagina, "janela": chave, "itens": n_itens, "chaves": list(chaves), "arquivo": arquivo}
        )
        self._indice.paginas.setdefault(chave, {})[pagina] = PaginaGravada(n_itens, tuple(chaves), arquivo)
        self._indice.partes.setdefault(chave, len(self._indice.partes))

    def total_da_janela(self, janela: str) -> int | None:
        """O total que a janela (ou a lista dela) informou na sessão que a visitou; ``None`` se não foi visitada."""
        return self._indice.janelas.get(self._chave(janela) or "")

    def registrar_janela(self, janela: str, total: int) -> None:
        """Registra o total da janela visitada, que decide se ela se parte, antes de gravar as páginas dela.

        Vale também para a lista de uma janela (``janela/lista``), com o total
        que a lista informou. A janela visitada não volta a ser contada (a
        divisão usa o total gravado); a lista incompleta, sim, porque a página
        1 dela é pedida de novo, e o total novo substitui o gravado: é ele que
        decide as páginas baixadas e, depois, se a lista está completa.
        """
        chave = self._chave(janela) or ""
        if self._indice.janelas.get(chave) != total:
            self._acrescentar({"janela": chave, "total": total})
            self._indice.janelas[chave] = total
            self._indice.partes.setdefault(chave, len(self._indice.partes))

    def listas(self, janela: str) -> list[str | None] | None:
        """As chaves das listas que o índice da janela ofereceu; ``None`` se ele não foi lido.

        ``[None]`` é a janela cuja página já era a lista, e ``[]``, o índice sem lista a pedir.
        """
        return self._indice.listas.get(self._chave(janela) or "")

    def registrar_listas(self, janela: str, listas: list[str | None]) -> None:
        """Registra as listas do índice da janela (:meth:`listas`), para a retomada pular a janela completa.

        O índice relido com outras listas (uma que o portal criou depois)
        substitui o gravado, para que a janela só passe por completa com todas
        as listas de agora.
        """
        chave = self._chave(janela) or ""
        if self._indice.listas.get(chave) != listas:
            self._acrescentar({"janela": chave, "listas": listas})
            self._indice.listas[chave] = listas

    @property
    def totais(self) -> tuple[int, int | None] | None:
        """``(n_pags, n_resultados)`` da última sessão do laço comum desta parte; ``None`` na primeira."""
        totais = self.manifesto["totais"].get(self._chave() or "")
        return None if totais is None else (totais["n_pags"], totais["n_resultados"])

    def observar(self, n_pags: int, n_resultados: int | None) -> None:
        """Registra os totais desta sessão e avisa quando mudaram com páginas já gravadas."""
        anterior = self.totais
        if anterior == (n_pags, n_resultados):
            return
        if anterior is not None and self._indice.paginas.get(self._chave()):
            antes = anterior[1] if anterior[1] is not None else f"{anterior[0]} páginas"
            agora = n_resultados if n_resultados is not None else f"{n_pags} páginas"
            avisar(
                f"{self.tribunal}: o total da busca mudou de {antes} para {agora} desde a sessão anterior. "
                f"As páginas já gravadas em {self.pasta} foram mantidas e podem repetir ou omitir itens em relação "
                "às novas; para a busca de agora inteira, use outra pasta."
            )
        self.manifesto["totais"][self._chave() or ""] = {"n_pags": n_pags, "n_resultados": n_resultados}
        self._gravar_manifesto()

    def ordenar(self, ordem: list[int]) -> None:
        """Registra a ordem das páginas pedidas, a da leitura da pasta; a crescente não precisa."""
        ordens, parte = self.manifesto["ordem"], self._chave() or ""
        valor = None if ordem == sorted(ordem) else ordem
        if ordens.get(parte) == valor:
            return
        if valor is None:
            del ordens[parte]
        else:
            ordens[parte] = valor
        self._gravar_manifesto()

    def fixar_fim(self, fim: str) -> str:
        """O fim das janelas da busca dividida: o da primeira sessão, gravado no manifesto, ou ``fim``.

        A retomada em outro dia refaz as mesmas janelas; o que entrar no
        portal depois desse fim fica de fora.
        """
        divisao = self.manifesto.get("divisao")
        if divisao is None:
            self.manifesto["divisao"] = {"fim": fim}
            self._gravar_manifesto()
            return fim
        return str(divisao["fim"])

    def manter_divisao(self, *, dividir: bool) -> bool:
        """Se a coleta desta parte é dividida por data: o caminho da sessão que começou a pasta, ou ``dividir``.

        A busca que cruza o teto entre as sessões não troca de caminho, porque
        o novo baixaria de novo, em outras partes da pasta, o que o anterior já
        gravou. A dividida segue dividida: a busca original tem o total
        gravado e se parte nas mesmas janelas. A baixada sem divisão que agora
        passa do teto levanta, se já tem item gravado.

        Raises:
            ValueError: A busca baixada sem divisão passou do teto e precisa
                ser dividida.
        """
        caminhos = self.manifesto["caminhos"]
        parte = self._chave() or ""
        anterior = caminhos.get(parte)
        if anterior == "divisao":
            return True
        if anterior == "laco" and dividir and self.tem_itens():
            raise PastaRecusadaError(
                f"{self.tribunal}: a busca passou do teto desde a sessão que começou a pasta {self.pasta}, que a "
                "baixava sem divisão; dividida por data, ela baixaria de novo o que já está na pasta. Para a "
                "busca de agora inteira, use outra pasta."
            )
        if anterior != (caminho := "divisao" if dividir else "laco"):
            caminhos[parte] = caminho
            self._gravar_manifesto()
        return dividir

    # ------------------------------------------------------------------ leitura

    def coleta_parcial(
        self, exc: Exception, vazia: Callable[[], pd.DataFrame], mensagem: str | None = None
    ) -> ColetaParcialError | None:
        """O ``ColetaParcialError`` da falha ``exc``, com todas as páginas da pasta; ``None`` sem página gravada.

        As tabelas são lidas no primeiro acesso a ``.resultado``, e não aqui:
        numa coleta de dezenas de milhares de páginas, ler a pasta inteira
        atrasaria o erro também para quem não usa o parcial. A lista dos
        arquivos é a de agora, e eles têm de continuar na pasta até o acesso;
        a falha da leitura sobe no acesso, com uma nota, e a da página
        continua no erro (``__cause__`` e ``falhas``).
        """
        if not self._indice.n_paginas or isinstance(exc, PastaRecusadaError):
            return None
        texto = (
            f"{self.tribunal}: a coleta parou ({exc!r}). As {self._indice.n_paginas} página(s) gravadas em "
            f"{self.pasta} vão para o atributo .resultado do erro, lidas da pasta no primeiro acesso; repita a "
            "mesma chamada, com a mesma retomada=, para baixar só as que faltam."
        )
        if mensagem:
            texto = f"{texto} {mensagem}"
        # Os nomes, já no índice: a lista guardada no erro custa só as referências.
        # Absoluta: o acesso pode vir depois de um ``os.chdir``.
        pasta, arquivos = self.pasta.absolute(), self._indice.arquivos(self.manifesto["ordem"])

        def ler() -> pd.DataFrame:
            try:
                return _juntar(pasta, arquivos, vazia)
            except Exception as erro_de_leitura:
                erro_de_leitura.add_note(
                    f"As páginas gravadas em {pasta} não puderam ser lidas; repita a mesma chamada, "
                    "com a mesma retomada=, para baixar só as que faltam."
                )
                raise

        return ColetaParcialError(texto, resultado=ler, falhas=[(None, None, exc)])

    def levantar_parcial(self, exc: Exception, vazia: Callable[[], pd.DataFrame], mensagem: str | None = None) -> None:
        """Levanta o :meth:`coleta_parcial` da falha ``exc``; volta sem levantar quando não há o que guardar.

        O ``ColetaParcialError`` (já é o da pasta) e a recusa da pasta
        (``PastaRecusadaError``) voltam também: quem chamou relança ``exc``.

        Raises:
            ColetaParcialError: Com as páginas da pasta.
        """
        if isinstance(exc, ColetaParcialError):
            return
        erro = self.coleta_parcial(exc, vazia, mensagem)
        if erro is not None:
            raise erro from exc


def _diferencas(anterior: dict[str, Any], atual: dict[str, Any]) -> str:
    """Os campos que mudaram entre a busca da pasta e a pedida agora, para a mensagem."""
    campos = [chave for chave in ("tribunal", "metodo") if anterior.get(chave) != atual.get(chave)]
    busca_anterior, busca_atual = anterior.get("busca", {}), atual.get("busca", {})
    campos += sorted(
        chave for chave in busca_anterior.keys() | busca_atual.keys()
        if busca_anterior.get(chave) != busca_atual.get(chave)
    )
    return "parâmetros que diferem: " + ", ".join(campos) if campos else "formato diferente"


def _em_parquet(tabela: pd.DataFrame) -> bytes:
    """A tabela em Parquet; a coluna que o Arrow recusa vai como JSON, valor a valor.

    O Arrow exige um tipo por coluna, e o portal às vezes mistura (o TJDFT
    devolve ``codigoClasseCnj`` ora número, ora texto); a coluna de listas
    ou dicionários (``destinatarios`` do ComunicaCNJ) voltaria do Arrow como
    ``ndarray`` e com as chaves de toda a coluna em cada dicionário. Essas
    colunas vão como texto JSON, com o nome em :data:`COLUNAS_JSON` nos
    metadados, e :func:`_para_pandas` devolve cada valor como era.
    """
    import pyarrow as pa  # noqa: PLC0415 - dependência opcional (extra ``retomada``)
    import pyarrow.parquet as pq  # noqa: PLC0415 - dependência opcional (extra ``retomada``)

    recusas = (pa.ArrowInvalid, pa.ArrowTypeError, pa.ArrowNotImplementedError)
    try:  # o caso comum: o Arrow aceita a tabela, e só as colunas aninhadas vão em JSON
        arrow = pa.Table.from_pandas(tabela, preserve_index=False)
        em_json = [campo.name for campo in arrow.schema if pa.types.is_nested(campo.type)]
    except recusas:  # alguma coluna de tipos misturados: confere uma a uma
        em_json = [
            coluna for coluna, tipo in tabela.dtypes.items() if tipo.kind == "O" and _recusada(tabela[coluna], recusas)
        ]
    if em_json:
        tabela = tabela.assign(**{
            str(coluna): tabela[coluna].map(
                lambda valor: None if valor is None else json.dumps(valor, ensure_ascii=False, default=str)
            )
            for coluna in em_json
        })
        arrow = pa.Table.from_pandas(tabela, preserve_index=False)
        arrow = arrow.replace_schema_metadata({**(arrow.schema.metadata or {}), COLUNAS_JSON: json.dumps(em_json)})
    dados = io.BytesIO()
    pq.write_table(arrow, dados)
    return dados.getvalue()


def _recusada(coluna: pd.Series, recusas: tuple[type[Exception], ...]) -> bool:
    """Se a coluna vai em JSON: o Arrow a recusa (tipos misturados) ou a leria aninhada."""
    import pyarrow as pa  # noqa: PLC0415 - dependência opcional (extra ``retomada``)

    try:
        return bool(pa.types.is_nested(pa.array(coluna, from_pandas=True).type))
    except recusas:
        return True


def _para_pandas(lida: pa.Table) -> pd.DataFrame:
    """A tabela gravada, como o parse a entrega.

    A coluna gravada em JSON (:func:`_em_parquet`) volta com o tipo de cada
    valor; a de ``date`` volta com ``None`` onde o parse tinha ``NaT``, que
    :func:`_juntar` repõe. O Parquet não tem
    a unidade de segundos, e a coluna ``datetime64[s]`` (a do ``to_datetime``
    do pandas 3) voltaria ``datetime64[ms]``: ela volta na unidade que os
    metadados do pandas guardam.
    """
    tabela: pd.DataFrame = lida.to_pandas()
    for coluna in json.loads((lida.schema.metadata or {}).get(COLUNAS_JSON, b"[]")):
        tabela[coluna] = tabela[coluna].map(lambda valor: None if valor is None else json.loads(valor))
    _repor_unidades(tabela, lida.schema.pandas_metadata or {})
    return tabela


def _repor_unidades(tabela: pd.DataFrame, metadados: dict[str, Any]) -> None:
    """Põe de volta, no lugar, a unidade de cada coluna ``datetime64`` que os metadados do pandas guardam."""
    for coluna in metadados.get("columns", []):
        tipo, nome = coluna.get("numpy_type") or "", coluna["name"]
        if coluna.get("pandas_type") == "datetimetz":
            continue  # com fuso, o Arrow já devolve a unidade e o fuso gravados
        if re.fullmatch(r"datetime64\[\w+\]", tipo) and nome in tabela and tabela[nome].dtype != tipo:
            tabela[nome] = tabela[nome].astype(tipo)


def _juntar(pasta: Path, arquivos: Iterable[str], vazia: Callable[[], pd.DataFrame]) -> pd.DataFrame:
    """As tabelas dos ``arquivos`` da ``pasta``, juntas na ordem; ``vazia()`` sem arquivo.

    As páginas seguidas de schema igual (o caso comum) se juntam em Arrow e
    passam ao pandas de uma vez: numa pasta de centenas de milhares de
    páginas, converter página a página custava o dobro do tempo. A coluna de
    data que falta numa página (no TJPE, ``data_publicacao`` nos eletrônicos)
    volta ``NaT`` nas linhas dela, como no parse das páginas juntas, e não
    o ``nan`` com que o pandas preenche a coluna ausente.
    """
    import pandas as pd  # noqa: PLC0415 - o pacote de paginação não carrega o pandas no import
    import pyarrow as pa  # noqa: PLC0415 - dependência opcional (extra ``retomada``)
    import pyarrow.parquet as pq  # noqa: PLC0415 - dependência opcional (extra ``retomada``)

    from ...core.parse_utils import juntar_tabelas  # noqa: PLC0415 - carrega o pandas, que o pacote adia

    grupos: list[list[pa.Table]] = []
    for arquivo in arquivos:
        lida = pq.read_table(pasta / arquivo)
        if grupos and grupos[-1][-1].schema.equals(lida.schema, check_metadata=True):
            grupos[-1].append(lida)
        else:
            grupos.append([lida])
    if not grupos:
        return vazia()
    tabelas = [_para_pandas(pa.concat_tables(grupo)) for grupo in grupos]
    juntas = juntar_tabelas(tabelas, tabelas[0])
    # O ``date32`` volta ``None`` onde o parse tinha ``NaT``, e a página sem a coluna, ``nan``: os dois viram ``NaT``.
    datas = {campo.name for grupo in grupos for campo in grupo[0].schema if pa.types.is_date(campo.type)}
    for coluna in datas & set(juntas.columns):
        juntas[coluna] = juntas[coluna].where(juntas[coluna].notna(), pd.NaT)
    return juntas


@contextmanager
def abrir_retomada(inp: BaseModel, *, tribunal: str, metodo: str) -> Iterator[Retomada | None]:
    """Abre a pasta ``inp.retomada`` para o ``*_download``; ``None`` sem ela.

    A identidade da busca sai de ``inp`` (:func:`identidade_da_busca`). A
    exceção que sai da coleta, inclusive a interrupção manual, ganha uma nota
    com a pasta (o ``ColetaParcialError`` já a traz na mensagem). A trava é
    liberada no fim.
    """
    pasta = getattr(inp, "retomada", None)
    if pasta is None:
        yield None
        return
    retomada = Retomada(
        Path(pasta), identidade_da_busca(inp, tribunal=tribunal, metodo=metodo), getattr(inp, "fins_abertos", None)
    )
    try:
        yield retomada
    except BaseException as erro:
        if not isinstance(erro, ColetaParcialError):
            erro.add_note(
                f"A coleta está em {retomada.pasta}: repita a mesma chamada, com a mesma retomada=, "
                "para baixar só as páginas que faltam."
            )
        raise
    finally:
        retomada.fechar()


def baixar_com_retomada(
    inp: BaseModel, *, tribunal: str, metodo: str, baixar: Callable[[Retomada | None], _Brutos]
) -> _Brutos | str:
    """O retorno do ``*_download``: ``baixar(None)`` sem ``inp.retomada``; com ela, ``baixar(retomada)`` e a pasta.

    Abre a pasta por :func:`abrir_retomada` (que confere a busca, trava a
    pasta e anota nela a exceção da coleta) e passa a :class:`Retomada` a
    ``baixar``, que a repassa ao laço (``retomada=``). O que muda entre
    raspadores fica em ``baixar``, que recebe ``None`` sem a pasta (por
    exemplo, um ``ler_parcial`` que depende dela), e ``metodo`` pode vir da
    chamada.
    """
    with abrir_retomada(inp, tribunal=tribunal, metodo=metodo) as retomada:
        brutos = baixar(retomada)
    return brutos if retomada is None else retomada.caminho


def tabela_da_retomada(
    brutos: list[Any] | PastaDeRetomada, ler: Callable[[list[Any]], pd.DataFrame]
) -> pd.DataFrame:
    """O que o ``*_parse`` devolve: ``ler(brutos)`` das páginas brutas, ou as tabelas da pasta de ``retomada``.

    Com a pasta (o retorno do ``*_download`` com ``retomada``), junta as
    tabelas gravadas, na ordem da coleta; sem página gravada (busca vazia),
    devolve ``ler([])``.
    """
    if not isinstance(brutos, (str, os.PathLike)):
        return ler(brutos)
    pasta = Path(brutos)
    if not (pasta / MANIFESTO).exists():
        raise ValueError(f"{pasta} não é uma pasta de retomada: falta o {MANIFESTO}.")
    manifesto = json.loads((pasta / MANIFESTO).read_text(encoding="utf-8"))
    if manifesto.get("formato") != FORMATO:
        raise PastaRecusadaError(f"A pasta {pasta} é de outro formato de retomada ({manifesto.get('formato')}).")
    ordem = manifesto["ordem"]
    return _juntar(pasta, _Indice(pasta).arquivos(ordem), lambda: ler([]))
