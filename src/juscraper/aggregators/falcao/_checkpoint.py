"""Pasta antiga da retomada do Falcao (``version`` 1), lida e retomada até a 0.8.0.

Legado: a coleta nova com ``retomada`` grava no formato comum (Parquet,
``manifest.json`` e ``indice.jsonl`` do motor de
:mod:`juscraper.utils.pagination.retomada`). Este módulo só continua a pasta
gravada antes dele, com ``DeprecationWarning`` (:func:`pasta_antiga`), e sai na
0.8.0. A trava e o nome do manifesto são os do motor, e a pasta recusada levanta
``PastaRecusadaError``.

A pasta antiga guarda cada página recebida em ``{colecao}_{pagina:04d}.json``
e, em :data:`MANIFESTO`, a busca a que as páginas pertencem e o último
``quantidadeTotal`` observado. A página concluída é o arquivo presente com a
lista ``documentos``: a retomada requisita só as que faltam.

A busca dividida por data de juntada (``auto_chunk``) guarda as páginas de
cada janela em :data:`JANELAS` (``janelas/{inicio}_{fim}/{colecao}_{pagina:04d}.json``),
e o manifesto registra, em ``divisao``, o fim fixado na primeira sessão e a
regra de corte das janelas: a retomada refaz a mesma divisão lendo do disco as
páginas já recebidas, e só requisita as que faltam. A pasta dividida antes do
corte proporcional não grava a regra e segue partindo as janelas ao meio. Ao
fim, as páginas, sem os documentos repetidos entre janelas, vão para a raiz da
pasta, e :data:`JANELAS` é removido.
"""
from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, cast

from ...core.avisos import avisar
from ...core.exceptions import ColetaParcialError, PaginaInesperadaError, PastaRecusadaError
from ...core.failures import causa_do_parcial, descrever_erro, repetir_resolve

# Pelo módulo, e não pelo nome: os testes trocam ``divisao_por_data.hoje``, a data de hoje da divisão.
from ...utils import divisao_por_data
from ...utils.divisao_por_data import RespostaInesperadaDaDivisaoError
from ...utils.pagination.retomada import CORTE_PROPORCIONAL, MANIFESTO, corte_proporcional_gravado, travar_pasta
from ...utils.params import ler_data_usuario
from ._avisos import avisar_ordem_instavel
from .download import DATA_INICIO_PISO, DATA_INICIO_PISO_DATE, apagar_paginas, gravar_json, janela_da_busca
from .parse import RESPOSTA

if TYPE_CHECKING:
    from .schemas import InputListarDecisoesFalcao

JANELAS = "janelas"

_VERSAO = 1

AVISO_PASTA_ANTIGA = (
    "Falcao: a pasta de retomada {pasta} está no formato antigo do Falcao (uma página JSON por arquivo), que esta "
    "versão ainda lê e retoma, até a 0.8.0, quando o suporte a ele sai. Conclua nela esta coleta; a próxima, em "
    "pasta nova ou vazia, usa o formato comum da retomada (Parquet)."
)


def _manifesto(pasta: str | os.PathLike[str]) -> dict | None:
    """O manifesto da ``pasta``; ``None`` se ele não existe, não se lê ou não é um objeto JSON."""
    try:
        manifesto = json.loads((Path(pasta) / MANIFESTO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return manifesto if isinstance(manifesto, dict) else None


def pasta_antiga(pasta: str | os.PathLike[str]) -> bool:
    """Se ``pasta`` guarda o checkpoint antigo do Falcao.

    É o manifesto sem ``formato`` (o do motor comum), com ``version``,
    ``identity`` e ``total``, e a identidade com a ``colecao`` do Falcao. O
    manifesto ilegível não é do formato antigo: a pasta vai ao motor comum,
    que a recusa como corrompida.
    """
    manifesto = _manifesto(pasta)
    return (
        manifesto is not None
        and "formato" not in manifesto
        and {"version", "identity", "total"} <= manifesto.keys()
        and isinstance(manifesto["identity"], dict)
        and "colecao" in manifesto["identity"]
    )


def pasta_comum(pasta: str | os.PathLike[str]) -> bool:
    """Se ``pasta`` tem o manifesto do formato comum da retomada (com ``formato``)."""
    manifesto = _manifesto(pasta)
    return manifesto is not None and "formato" in manifesto


def _gravar_manifesto(diretorio: Path, identidade: dict, total: int | None, divisao: dict | None = None) -> None:
    """Registra a busca do checkpoint, o último total observado e, se dividida, o estado da divisão."""
    manifesto = {"version": _VERSAO, "identity": identidade, "total": total}
    if divisao is not None:
        manifesto["divisao"] = divisao
    gravar_json(diretorio / MANIFESTO, manifesto)


def _divisao_valida(divisao: object) -> bool:
    """``divisao`` ausente, ou com o fim fixado (``AAAA-MM-DD``) e se a divisão terminou."""
    if divisao is None:
        return True
    return (
        isinstance(divisao, dict)
        and isinstance(divisao.get("fim"), str)
        and isinstance(divisao.get("concluida"), bool)
    )


def _abrir(diretorio: Path, identidade: dict) -> tuple[int | None, dict | None]:
    """Cria o checkpoint na pasta vazia ou ausente, ou valida o existente; devolve o total e a divisão anterior."""
    if not (diretorio / MANIFESTO).exists():
        if diretorio.exists() and (not diretorio.is_dir() or any(diretorio.iterdir())):
            raise PastaRecusadaError(
                f"A pasta de retomada {diretorio} tem arquivos que não são de uma coleta do Falcao; "
                "use uma pasta vazia ou nova."
            )
        _gravar_manifesto(diretorio, identidade, None)
        return None, None
    corrompido = f"O manifesto da pasta de retomada {diretorio} está corrompido"
    try:
        manifesto = json.loads((diretorio / MANIFESTO).read_text(encoding="utf-8"))
        versao, anterior, total = manifesto["version"], manifesto["identity"], manifesto["total"]
        divisao = manifesto.get("divisao")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise PastaRecusadaError(f"{corrompido}: {exc}") from exc
    if (
        versao != _VERSAO
        or not isinstance(anterior, dict)
        or not isinstance(total, (int, type(None)))
        or not _divisao_valida(divisao)
    ):
        raise PastaRecusadaError(f"{corrompido}: manifesto fora do formato esperado.")
    if anterior != identidade:
        diferentes = sorted(k for k in anterior.keys() | identidade.keys() if anterior.get(k) != identidade.get(k))
        raise PastaRecusadaError(
            f"A pasta de retomada {diretorio} guarda outra busca "
            f"(parâmetros do backend que diferem: {', '.join(diferentes)}). "
            "Repita os mesmos filtros ou use outra pasta."
        )
    corte_proporcional_gravado(divisao, diretorio)  # levanta na regra de corte desconhecida
    return total, divisao


def _pagina_concluida(arquivo: Path) -> dict | None:
    """A página gravada, se traz a lista ``documentos`` e a contagem ``quantidadeTotal``; senão ``None``.

    Sem a contagem, a resposta foi gravada para diagnóstico e reprovada
    (``PaginaInesperadaError``): não é página concluída. Arquivo ausente ou
    que não é JSON também não.
    """
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return cast(dict, dados) if RESPOSTA.tem_lista(dados) and RESPOSTA.n_resultados(dados) is not None else None


def _paginas_gravadas(diretorio: Path, colecao: str) -> set[int]:
    """Números (1-based) das páginas concluídas do checkpoint.

    Resposta gravada sem a lista ``documentos`` (envelope de erro) ou sem a
    contagem não conta: a retomada a requisita de novo, em vez de deixar um
    buraco no resultado.
    """
    gravadas = set()
    for arquivo in diretorio.glob(f"{colecao}_*.json"):
        numero = arquivo.stem.rsplit("_", 1)[1]
        if numero.isdigit() and _pagina_concluida(arquivo) is not None:
            gravadas.add(int(numero))
    return gravadas


class Checkpoint:
    """Estado de uma coleta retomável, validado antes de qualquer requisição.

    Args:
        diretorio: Pasta do checkpoint.
        identidade: Parâmetros da busca enviados ao backend, sem página nem
            sessão. ``colecao`` entra no nome dos arquivos de página.

    A pasta com :data:`MANIFESTO` é retomada e precisa guardar a mesma
    ``identidade``; a vazia ou ausente começa uma coleta nova.

    A pasta fica travada (a trava do motor comum) até :meth:`fechar`.

    Raises:
        PastaRecusadaError: Pasta com outros arquivos e sem manifesto; manifesto
            corrompido ou de outra busca; pasta em uso por outra execução.
            Subclasse de ``ValueError``.
    """

    def __init__(self, diretorio: Path, identidade: dict) -> None:
        self.diretorio = diretorio
        self.identidade = identidade
        self.colecao: str = identidade["colecao"]
        self.total, self.divisao = _abrir(diretorio, identidade)
        self._trava = travar_pasta(diretorio)
        try:
            # As páginas da raiz de uma busca dividida não seguem a numeração da busca: não há o que pular.
            self.gravadas = set() if self.divisao is not None else _paginas_gravadas(diretorio, self.colecao)
        except BaseException:
            self._trava.close()
            raise

    def fechar(self) -> None:
        """Libera a trava da pasta, sem apagar nada."""
        self._trava.close()

    @property
    def fim_da_divisao(self) -> str | None:
        """O fim (``AAAA-MM-DD``) fixado quando a busca foi dividida; ``None`` se ela não foi."""
        return None if self.divisao is None else self.divisao["fim"]

    @property
    def corte_proporcional(self) -> bool:
        """Se as janelas da divisão se cortam na proporção do total (:func:`corte_proporcional_gravado`)."""
        return corte_proporcional_gravado(self.divisao, self.diretorio)

    @property
    def divisao_concluida(self) -> bool:
        """Se a busca foi dividida e todas as janelas já foram baixadas."""
        return self.divisao is not None and self.divisao["concluida"]

    def _gravar(self) -> None:
        _gravar_manifesto(self.diretorio, self.identidade, self.total, self.divisao)

    def dividir(self, fim: str, inicio_da_busca: str | None) -> None:
        """Registra que a busca será dividida por data até ``fim`` e tira as páginas da raiz.

        O fim fica no manifesto, e não na identidade da busca: a retomada em
        outro dia refaz as mesmas janelas. Com ``inicio_da_busca``, a página 1
        gravada na raiz vai para a pasta da primeira janela da divisão
        (``inicio_da_busca`` a ``fim``), sem nova requisição, mesmo quando a
        busca não tinha esse fim: a divisão só lê nela a contagem, que, no
        teto, parte a janela antes de baixá-la. Sem ele (janela de um dia só,
        que não é partida), a página é pedida de novo com o fim.
        """
        self.divisao = {"fim": fim, "concluida": False, "corte": CORTE_PROPORCIONAL}
        self._gravar()
        primeira = self.diretorio / f"{self.colecao}_0001.json"
        if inicio_da_busca is not None and primeira.exists():
            arquivo = self._arquivo_da_janela(inicio_da_busca, fim, 1)
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            primeira.replace(arquivo)
        apagar_paginas(self.diretorio, self.colecao)
        self.gravadas = set()

    def concluir_divisao(self) -> None:
        """Marca a divisão como concluída e remove as páginas das janelas, já gravadas na raiz."""
        if self.divisao is not None and not self.divisao_concluida:
            self.divisao = {**self.divisao, "concluida": True}
            self._gravar()
        # Depois do manifesto: a queda entre os dois passos deixa a pasta, e a retomada completa a remoção.
        shutil.rmtree(self.diretorio / JANELAS, ignore_errors=True)

    def pasta_da_janela(self, inicio: str, fim: str) -> Path:
        """A pasta das páginas da janela de ``inicio`` a ``fim`` (``AAAA-MM-DD``)."""
        return self.diretorio / JANELAS / f"{inicio}_{fim}"

    def _arquivo_da_janela(self, inicio: str, fim: str, pagina: int) -> Path:
        return self.pasta_da_janela(inicio, fim) / f"{self.colecao}_{pagina:04d}.json"

    def pagina_da_janela(self, inicio: str, fim: str, pagina: int) -> dict | None:
        """A página da janela recebida numa sessão anterior, ou ``None`` se falta ou não foi concluída."""
        return _pagina_concluida(self._arquivo_da_janela(inicio, fim, pagina))

    def gravar_na_janela(self, inicio: str, fim: str, pagina: int, dados: dict) -> Path:
        """Grava a página recebida da janela e devolve o arquivo."""
        arquivo = self._arquivo_da_janela(inicio, fim, pagina)
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        gravar_json(arquivo, dados)
        return arquivo

    def observar(self, total: int) -> None:
        """Registra o total da sessão e avisa se ele mudou com páginas já gravadas."""
        anterior, self.total = self.total, total
        self._gravar()
        if self.gravadas and anterior is not None and total != anterior:
            avisar(
                f"O total da busca no Falcao mudou de {anterior} para {total} desde a sessão anterior. "
                f"As páginas já gravadas em {self.diretorio} foram mantidas e podem repetir ou omitir "
                "documentos em relação às novas; confira duplicatas antes de usar o resultado.",
                UserWarning,
            )


def coletar_na_pasta_antiga(
    inp: InputListarDecisoesFalcao,
    identidade: dict,
    *,
    dividir: bool,
    coletar: Callable[..., bool],
    coletar_dividindo: Callable[..., None],
) -> str:
    """Continua a coleta na pasta antiga ``inp.retomada``; devolve a pasta.

    ``coletar`` e ``coletar_dividindo`` são os laços do client
    (``FalcaoScraper._coletar`` e ``_coletar_dividindo``), que recebem o
    :class:`Checkpoint`. A primeira sessão decide a divisão pela contagem e
    fixa no manifesto o fim das janelas (``data_juntada_fim`` ou a data de
    hoje), fora da identidade da busca; a retomada de uma busca dividida segue
    a divisão, sem requisitar de novo a busca inteira. A pasta que já tem
    páginas de uma coleta sem divisão (``auto_chunk=False``, ou de antes do
    limite de 200 documentos) não é dividida: segue até o alcance e avisa. O
    aviso do custo da divisão sai só na sessão que a decide.

    Raises:
        PastaRecusadaError: A pasta não serve (:class:`Checkpoint`), ou guarda
            uma busca dividida e a chamada não divide.
        BaseException: A falha da coleta ou a interrupção manual, como veio,
            com a nota de como retomar.
    """
    destino = Path(cast(str, inp.retomada))
    checkpoint = Checkpoint(destino, identidade)
    try:
        if checkpoint.divisao is not None and not dividir:
            # As páginas da raiz são as da busca dividida, sem os repetidos: não seguem a numeração da busca.
            raise PastaRecusadaError(
                f"A pasta de retomada {destino} guarda uma busca dividida por data de juntada; "
                "retome com paginas=None e auto_chunk=True."
            )
        avisar_ordem_instavel(inp)
        try:
            _coletar_no_checkpoint(
                inp, checkpoint, dividir=dividir, coletar=coletar, coletar_dividindo=coletar_dividindo
            )
        except ColetaParcialError as erro:
            raise _parcial_na_pasta(erro, destino) from causa_do_parcial(erro)
        except BaseException as erro:
            # Inclui interrupção manual: a cota já foi gasta nas páginas recebidas. A falha que
            # repetir não resolve (ImportError, pasta recusada) não ganha a nota que manda repetir.
            if repetir_resolve(erro):
                erro.add_note(_NOTA_DA_PASTA.format(pasta=destino))
            raise
    finally:
        checkpoint.fechar()
    return str(destino)


_NOTA_DA_PASTA = (
    "Páginas da coleta gravadas em {pasta}. Repita a chamada com a mesma retomada= para requisitar só as páginas "
    "que faltam."
)


def _parcial_na_pasta(erro: ColetaParcialError, destino: Path) -> ColetaParcialError:
    """O ``ColetaParcialError`` da divisão, com a saída pela pasta.

    A mensagem da divisão sem ``retomada=`` manda pedir de novo por
    ``paginas=`` (o dia único acima de 200, que não se divide) ou pelas
    datas que faltam, e a pasta dividida recusa outra busca: a saída é
    repetir a chamada com a mesma pasta, que a nota diz.
    """
    janela = next(((inicio, fim) for inicio, fim, _ in erro.falhas if inicio is not None), None)
    onde = "a coleta parou" if janela is None else (
        f"a coleta dividida por data_juntada parou na janela de {janela[0]} a {janela[1]}"
    )
    parcial = ColetaParcialError(
        f"Falcao: {onde} ({descrever_erro(causa_do_parcial(erro))}). As páginas já lidas estão no atributo "
        ".resultado do erro.",
        resultado=erro.resultado,
        falhas=erro.falhas,
    )
    parcial.add_note(_NOTA_DA_PASTA.format(pasta=destino))
    return parcial


def _coletar_no_checkpoint(
    inp: InputListarDecisoesFalcao,
    checkpoint: Checkpoint,
    *,
    dividir: bool,
    coletar: Callable[..., bool],
    coletar_dividindo: Callable[..., None],
) -> None:
    """Coleta no checkpoint as páginas que faltam, dividindo por data a busca que passa do alcance."""
    retomada = checkpoint.divisao is not None
    if not retomada:
        # O checkpoint com páginas de uma coleta sem divisão segue sem ela: dividir apagaria essas páginas.
        if not coletar(inp, checkpoint.diretorio, checkpoint, dividir=dividir and not checkpoint.gravadas):
            return
        pedida = (ler_data_usuario(inp.data_juntada_inicio), ler_data_usuario(inp.data_juntada_fim))
        inicio, fim = divisao_por_data.fechar_janela(pedida, DATA_INICIO_PISO_DATE)
        # Sem o fim pedido, a página 1 é de outra busca e só serve à janela que a divisão parte, pela
        # contagem; a de um dia é baixada como está, e a página é pedida de novo com o fim.
        reaproveitar = inp.data_juntada_fim is not None or inicio < fim
        checkpoint.dividir(fim.isoformat(), inicio_da_busca=inicio.isoformat() if reaproveitar else None)
    if not checkpoint.divisao_concluida:
        coletar_dividindo(inp, checkpoint.diretorio, checkpoint, anunciar=not retomada)
    checkpoint.concluir_divisao()


class BuscaNoCheckpoint:
    """``buscar`` da divisão com checkpoint: a página recebida antes sai do disco; a que falta é requisitada.

    As páginas ficam na pasta da janela (``janelas/{inicio}_{fim}/``). A
    divisão segue as contagens das primeiras páginas das janelas: lidas do
    disco, elas refazem as mesmas janelas, e a retomada só requisita o que
    falta.
    """

    def __init__(
        self,
        requisitar: Callable[[InputListarDecisoesFalcao, int], dict],
        inp: InputListarDecisoesFalcao,
        checkpoint: Checkpoint,
    ) -> None:
        self._requisitar = requisitar
        self._inp = inp
        self._checkpoint = checkpoint
        # A pasta da janela da página que a última chamada devolveu; ``None`` se a chamada falhou.
        self._janela_devolvida: Path | None = None

    def __call__(self, inicio: str | None, fim: str | None, pagina: int) -> dict:
        # ``inicio`` só é ``None`` na busca sem data inicial, que envia o piso; o fim é o do manifesto.
        chave = (inicio or DATA_INICIO_PISO, cast(str, fim), pagina)
        self._janela_devolvida = None
        dados = self._checkpoint.pagina_da_janela(*chave)
        if dados is None:
            dados = self._requisitar(janela_da_busca(self._inp, inicio, fim), pagina)
            self._checkpoint.gravar_na_janela(*chave, dados)
        self._janela_devolvida = self._checkpoint.pasta_da_janela(*chave[:2])
        return dados

    def descartar_reprovada(self, erro: Exception) -> None:
        """Apaga a janela cuja página a conferência da divisão reprovou: a retomada a baixa de novo.

        A conferência segue a contagem da página 1 da janela, que pode ter
        vindo do disco, de outra sessão: se o índice mudou, só apagar a página
        reprovada faria toda retomada falhar nela de novo.
        """
        causa = erro.__cause__ if isinstance(erro, ColetaParcialError) else erro
        reprovada = isinstance(causa, (PaginaInesperadaError, RespostaInesperadaDaDivisaoError))
        if reprovada and self._janela_devolvida is not None:
            shutil.rmtree(self._janela_devolvida, ignore_errors=True)
