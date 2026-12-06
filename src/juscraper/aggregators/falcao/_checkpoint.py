"""Checkpoint da busca do Falcao: páginas e manifesto num diretório retomável.

O backend bloqueia o IP por cota diária, e uma coleta grande atravessa mais de
um dia. O checkpoint guarda cada página recebida em
``{colecao}_{pagina:04d}.json`` e, em :data:`MANIFESTO`, a busca a que as
páginas pertencem e o último ``quantidadeTotal`` observado. A página concluída
é o arquivo presente com a lista ``documentos``: a retomada requisita só as
que faltam.

A busca dividida por data de juntada (``auto_chunk``) guarda as páginas de
cada janela em :data:`JANELAS` (``janelas/{inicio}_{fim}/{colecao}_{pagina:04d}.json``),
e o manifesto registra, em ``divisao``, o fim fixado na primeira sessão e a
regra de corte das janelas: a retomada refaz a mesma divisão lendo do disco as
páginas já recebidas, e só requisita as que faltam. A pasta dividida antes do
corte proporcional não grava a regra e segue partindo as janelas ao meio. Ao
fim, as páginas, sem os documentos repetidos entre janelas, vão para a raiz do
checkpoint, e :data:`JANELAS` é removido.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import cast

from ...core.avisos import avisar
from ...core.download import gravar_arquivo
from .parse import RESPOSTA

MANIFESTO = "manifest.json"

JANELAS = "janelas"

_VERSAO = 1

# A regra de corte da divisão gravada em ``divisao`` (``BuscaComTeto.corte_proporcional``); sem ela, ao meio.
_CORTE_PROPORCIONAL = "proporcional"


def gravar_json(arquivo: Path, conteudo: dict) -> None:
    """Grava por troca atômica: arquivo truncado não passa por página concluída."""
    gravar_arquivo(json.dumps(conteudo, ensure_ascii=False).encode("utf-8"), arquivo)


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
            raise ValueError(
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
        raise ValueError(f"{corrompido}: {exc}") from exc
    if (
        versao != _VERSAO
        or not isinstance(anterior, dict)
        or not isinstance(total, (int, type(None)))
        or not _divisao_valida(divisao)
    ):
        raise ValueError(f"{corrompido}: manifesto fora do formato esperado.")
    if anterior != identidade:
        diferentes = sorted(k for k in anterior.keys() | identidade.keys() if anterior.get(k) != identidade.get(k))
        raise ValueError(
            f"A pasta de retomada {diretorio} guarda outra busca "
            f"(parâmetros do backend que diferem: {', '.join(diferentes)}). "
            "Repita os mesmos filtros ou use outra pasta."
        )
    if divisao is not None and divisao.get("corte", _CORTE_PROPORCIONAL) != _CORTE_PROPORCIONAL:
        raise ValueError(
            f"A pasta de retomada {diretorio} divide a busca pela regra de corte {divisao['corte']!r}, que esta "
            "versão do juscraper não conhece; retome com a versão que a criou, ou use outra pasta."
        )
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


def apagar_paginas(diretorio: Path, colecao: str) -> None:
    """Apaga as páginas da coleção gravadas na raiz de ``diretorio``."""
    for arquivo in diretorio.glob(f"{colecao}_*.json"):
        arquivo.unlink()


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

    Raises:
        ValueError: Pasta com outros arquivos e sem manifesto; manifesto
            corrompido ou de outra busca.
    """

    def __init__(self, diretorio: Path, identidade: dict) -> None:
        self.diretorio = diretorio
        self.identidade = identidade
        self.colecao: str = identidade["colecao"]
        self.total, self.divisao = _abrir(diretorio, identidade)
        # As páginas da raiz de uma busca dividida não seguem a numeração da busca: não há o que pular.
        self.gravadas = set() if self.divisao is not None else _paginas_gravadas(diretorio, self.colecao)

    @property
    def fim_da_divisao(self) -> str | None:
        """O fim (``AAAA-MM-DD``) fixado quando a busca foi dividida; ``None`` se ela não foi."""
        return None if self.divisao is None else self.divisao["fim"]

    @property
    def corte_proporcional(self) -> bool:
        """Se as janelas da divisão se cortam na proporção do total; ``False`` na pasta dividida antes dessa regra.

        A pasta dividida antes do corte proporcional não grava a regra e parte
        as janelas ao meio, como na sessão que a começou: refaz as mesmas
        janelas e lê do disco as páginas já recebidas.
        """
        return self.divisao is None or self.divisao.get("corte") == _CORTE_PROPORCIONAL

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
        self.divisao = {"fim": fim, "concluida": False, "corte": _CORTE_PROPORCIONAL}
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
