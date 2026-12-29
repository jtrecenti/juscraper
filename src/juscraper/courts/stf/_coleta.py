"""Coleta do STF em janelas de datas disjuntas, conferida janela a janela e gravada pelo motor comum da retomada.

Sem ``retomada``, as linhas ficam em memória. Com ela, a pasta é a do motor
comum (:mod:`juscraper.utils.pagination.retomada`), e cada janela de datas é
uma parte dela (:meth:`~juscraper.utils.pagination.Retomada.parte`): a busca
inteira é a raiz, a janela partida ao meio é ``AAAA-MM-DD_AAAA-MM-DD`` e o
residual sem data é ``sem_data``. De cada janela a pasta guarda:

- o total lido ao abri-la (``atualizar_total``), que decide se ela se parte. Ele
  vem na resposta da primeira página que falta, sem um pedido só de contagem;
- as janelas filhas, quando ela se parte (``registrar_filhas``, com as chaves
  delas): a retomada refaz a mesma árvore sem contar de novo, também a que a
  agregação de limites descobriu, que muda com o tempo;
- as páginas (a tabela de :func:`~.parse.parse_decisoes`, com os IDs como
  chaves) e a conclusão (``concluir``), gravada só depois da conferência.

A janela concluída não é pedida de novo. A incompleta tem o total lido de novo: com o
mesmo, continua de onde parou; com outro, as páginas da tentativa
anterior saem da pasta (``descartar``) e ela recomeça na página 1, com
``UserWarning``. Dentro de uma sessão, a contagem que muda no meio da janela
levanta ``ValueError``, como sempre.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import partial
from typing import TYPE_CHECKING

from ...common.avisos import avisar
from ...common.datas import IntervaloDeDatas, partir_ao_meio
from ...core.exceptions import PastaRecusadaError
from ...core.intervalo import IntervaloEntrePedidos
from ...utils.pagination import baixar_com_retomada, maior_pagina, paginas_no_intervalo, tabela_da_retomada
from ...utils.pagination.chaves import chave_canonica, chave_da_janela
from .download import MAX_REGISTROS, build_payload, traduzir_operadores
from .parse import avisar_linhas_com_varias_decisoes, com_decisoes_da_linha, parse_decisoes, tabela_de_decisoes

if TYPE_CHECKING:
    import pandas as pd

    from ...utils.pagination import Retomada
    from .schemas import InputListarDecisoesSTF

SEM_DATA = "sem_data"
"""A chave do residual sem data na pasta."""

# Limites ``(inicio, fim)`` de cada eixo de data (``"julgamento"``, ``"publicacao"``), como ``date``.
LimitesDatas = dict[str, IntervaloDeDatas]


class _JanelaQueNaoFecha(ValueError):
    """A conferência das páginas de uma janela não fecha: contagem que mudou, página incompleta ou ID repetido."""


def exact_total(response: dict) -> int:
    """Recusa totais aproximados ou que não representem contagens inteiras."""
    try:
        result = response["result"]
        total = result["hits"]["total"]
        valor = total["value"]
        relacao = total["relation"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Resposta STF sem contagem exata válida.") from exc
    if relacao != "eq" or not isinstance(valor, int) or isinstance(valor, bool) or valor < 0:
        raise ValueError("A coleta STF exige total exato, com relation='eq'.")
    return valor


def bounds_payload(payload: dict, field: str) -> dict:
    """Preserva base e classe, pois agregações ignoram post_filter."""
    payload["aggs"] = {
        "collection_bounds": {
            "filter": payload["post_filter"],
            "aggs": {
                "lower": {"min": {"field": field, "format": "yyyy-MM-dd"}},
                "upper": {"max": {"field": field, "format": "yyyy-MM-dd"}},
                "missing": {"missing": {"field": field}},
            },
        },
    }
    return payload


def _bound(value: dict) -> date:
    try:
        if "value_as_string" in value:
            return date.fromisoformat(value["value_as_string"])
        return datetime.fromtimestamp(value["value"] / 1000, tz=UTC).date()
    except (KeyError, TypeError, ValueError, OverflowError, OSError) as exc:
        raise ValueError("Limite de data inválido na agregação STF.") from exc


def document_ids(rows: list[dict], base: str) -> list[tuple[str, str]]:
    """Exige identidade por decisão, sem substituir ID pelo processo."""
    ids = []
    for row in rows:
        if row.get("base") != base or not isinstance(row.get("id"), str) or not row["id"].strip():
            raise ValueError("Documento STF sem identidade válida (base, id).")
        ids.append((row["base"], row["id"]))
    if len(set(ids)) != len(ids):
        raise ValueError("IDs de documentos STF duplicados na página.")
    return ids


@dataclass(frozen=True)
class Janela:
    """Um intervalo de datas inclusivo, a busca inteira (sem limites) ou o residual sem data."""

    inicio: date | None = None
    fim: date | None = None
    sem_data: bool = False

    @property
    def chave(self) -> str:
        """A parte da pasta: ``""`` na busca inteira, ``AAAA-MM-DD_AAAA-MM-DD`` ou :data:`SEM_DATA`."""
        if self.sem_data:
            return SEM_DATA
        if self.inicio is None and self.fim is None:
            return ""
        return chave_da_janela(*(None if limite is None else limite.isoformat() for limite in (self.inicio, self.fim)))

    @classmethod
    def da_chave(cls, chave: str) -> Janela:
        """A janela filha gravada na pasta, pela :attr:`chave`; só a busca inteira tem limite aberto."""
        if chave == SEM_DATA:
            return cls(sem_data=True)
        inicio, fim = chave.split("_")
        return cls(date.fromisoformat(inicio), date.fromisoformat(fim))

    @property
    def rotulo(self) -> str:
        """Como as mensagens a chamam."""
        if self.sem_data:
            return "do residual sem data"
        return f"da janela {self.chave}" if self.chave else "da busca"


@dataclass(frozen=True)
class _PaginaAberta:
    """A página pedida ao abrir a janela: a resposta dela já traz o total, e a coleta a usa sem pedi-la de novo."""

    pagina: int
    resposta: dict


class Coleta:
    """Coleta a busca, dividida por data acima do teto, e só devolve o resultado com cada janela conferida."""

    def __init__(
        self,
        buscar: Callable[[dict, int | None], dict],
        intervalo: float,
        entrada: InputListarDecisoesSTF,
        limites: LimitesDatas,
    ) -> None:
        """Normaliza a busca e valida a seleção de páginas, antes de abrir a pasta e de requisitar."""
        self.buscar = buscar
        self.intervalo = intervalo
        # A ordem das classes e os operadores do portal ("ou", "$") não mudam a busca: na forma
        # normalizada, a mesma busca escrita de outro jeito retoma a mesma pasta.
        self.inp = entrada.model_copy(update={
            "pesquisa": traduzir_operadores(entrada.pesquisa),
            "classe": sorted(entrada.classe) if entrada.classe else None,
        })
        # Eixo e limites da divisão saem só dos limites do usuário, já lidos como ``date`` por ``search_input``.
        self.eixo = "publicacao" if any(limites["publicacao"]) else "julgamento"
        self.inicio, self.fim = limites[self.eixo]
        self._tabela = partial(tabela_de_decisoes, com_inteiro_teor=entrada.incluir_inteiro_teor)
        self.selecao = entrada.paginas_normalizadas
        if self.selecao is not None:  # A maior página valida as demais, sem percorrer o ``range``.
            build_payload(entrada, pagina=maior_pagina(self.selecao), tamanho_pagina=entrada.tamanho_pagina)
        # O decaimento do score por data parte de um instante fixo na sessão. A coleta integral ordena só por id,
        # e o instante não muda o que ela recebe.
        self.referencia = datetime.now(UTC).isoformat(timespec="milliseconds")
        self.retomada: Retomada | None = None
        self.linhas: list[dict] = []
        self._entre_buscas = IntervaloEntrePedidos()

    def run(self) -> pd.DataFrame:
        """As linhas de todas as janelas, conferidas; com ``retomada``, lidas da pasta."""
        brutos = baixar_com_retomada(self.inp, tribunal="STF", metodo="listar_decisoes", baixar=self._baixar)
        tabela = tabela_da_retomada(
            brutos, self._tabela, tribunal="STF", metodo="listar_decisoes",
        )
        # De novo na tabela inteira: as páginas gravadas por uma versão anterior não têm as duas colunas.
        tabela = com_decisoes_da_linha(tabela)
        avisar_linhas_com_varias_decisoes(tabela)
        return tabela

    def _baixar(self, retomada: Retomada | None) -> list[dict]:
        self.retomada = retomada
        if retomada is not None:
            ids = self._ids_concluidos(Janela())
            if len(set(ids)) != len(ids):
                raise PastaRecusadaError(
                    f"STF: a pasta de retomada {retomada.pasta} guarda IDs de documentos duplicados entre janelas "
                    "concluídas: o índice mudou entre as sessões. Para a busca de agora inteira, use outra pasta."
                )
        self.coletar(Janela())
        return self.linhas

    # ------------------------------------------------------------------ pasta

    def _parte(self, janela: Janela) -> Retomada | None:
        if self.retomada is None or not janela.chave:
            return self.retomada
        return self.retomada.parte(janela.chave)

    def _total_gravado(self, janela: Janela, parte: Retomada) -> int:
        total = parte.total()
        if total is None:
            raise PastaRecusadaError(
                f"STF: a pasta de retomada {parte.pasta} está corrompida: a janela {janela.chave or 'raiz'} "
                "foi partida ou concluída sem contagem. Use outra pasta."
            )
        return total

    def _ids_concluidos(self, janela: Janela) -> list[Hashable]:
        """Os IDs das janelas concluídas sob ``janela``, lidos do banco da pasta, na ordem da coleta."""
        parte = self._parte(janela)
        if parte is None:
            return []
        filhas = parte.filhas()
        if filhas is not None:
            return [doc for chave in filhas if chave for doc in self._ids_concluidos(Janela.da_chave(chave))]
        if not parte.concluida:
            return []
        return [doc for _, gravada in sorted(parte.gravadas().items()) for doc in gravada.chaves]

    # ------------------------------------------------------------------ requisições

    def payload(self, janela: Janela, page: int = 1, size: int = 0) -> dict:
        """Mantém os filtros de origem ao ajustar a janela e a referência temporal."""
        datas = {
            f"data_{self.eixo}_{end}": value.strftime(self.inp.BACKEND_DATE_FORMAT)
            for end, value in (("inicio", janela.inicio), ("fim", janela.fim))
            if value is not None
        }
        payload = build_payload(
            self.inp.model_copy(update=datas),
            pagina=page,
            tamanho_pagina=size,
            reference_time=self.referencia if self.selecao is None else None,
            incluir_inteiro_teor=self.inp.incluir_inteiro_teor,
        )
        payload["track_total_hits"] = True
        payload["aggs"] = {}
        if self.selecao is None:
            # O score de texto (BM25) varia entre réplicas do índice: a mesma página,
            # pedida duas vezes, volta com scores e ordem diferentes, e a paginação
            # repete ou pula documentos. O desempate por id não resolve, porque o que
            # muda é o próprio score. A coleta integral não precisa da relevância e
            # ordena só por id; páginas explícitas mantêm a ordem do portal.
            payload["sort"] = [{"id": "asc"}]
        if janela.sem_data:
            payload["query"]["function_score"]["query"]["bool"]["must_not"] = [
                {"exists": {"field": f"{self.eixo}_data"}},
            ]
        return payload

    def request(self, payload: dict, page: int | None = None) -> dict:
        """Espaça as buscas; ``page`` vai para o erro. Quem chama lê a contagem exata (:func:`exact_total`)."""
        with self._entre_buscas.pedido(self.intervalo):
            return self.buscar(payload, page)

    def count(self, janela: Janela) -> int:
        """Consulta a contagem da janela sem requisitar documentos."""
        return exact_total(self.request(self.payload(janela)))

    # ------------------------------------------------------------------ janelas

    def coletar(self, janela: Janela) -> tuple[int, list[Hashable]]:
        """Coleta a janela, ou a lê da pasta se concluída; devolve o total conferido e os IDs, na ordem."""
        parte = self._parte(janela)
        if parte is not None and parte.concluida:
            return self._total_gravado(janela, parte), self._ids_concluidos(janela)
        filhas = None if parte is None else parte.filhas()
        if parte is not None and filhas is not None:
            antes = self._total_gravado(janela, parte)
            filhas_gravadas = [Janela.da_chave(chave) for chave in filhas if chave]
            return self._coletar_filhas(janela, parte, antes, filhas_gravadas, contada_agora=False)
        total, aberta = self._abrir(janela, parte)
        if self.selecao is None and total > MAX_REGISTROS:
            novas = self.split(janela, total)
            if parte is not None:
                parte.registrar_filhas([filha.chave for filha in novas])
            return self._coletar_filhas(janela, parte, total, novas, contada_agora=True)
        return self._coletar_paginas(janela, parte, total, aberta)

    def _abrir(self, janela: Janela, parte: Retomada | None) -> tuple[int, _PaginaAberta | None]:
        """O total da janela, lido da primeira página que falta nela, e essa página, que não é pedida de novo.

        Com todas as páginas pedidas já na pasta, o total vem de uma contagem. Se ele mudou desde a sessão
        anterior, a tentativa gravada sai, com aviso.
        """
        gravadas = {} if parte is None else parte.gravadas()
        no_teto = paginas_no_intervalo(
            self.selecao, math.ceil(MAX_REGISTROS / self.inp.tamanho_pagina), tribunal="STF", avisar=False,
        )
        pagina = next((pagina for pagina in no_teto if pagina not in gravadas), None)
        aberta = None if pagina is None else _PaginaAberta(pagina, self._pedir_pagina(janela, pagina))
        total = self.count(janela) if aberta is None else exact_total(aberta.resposta)
        if parte is None:
            return total, aberta
        anterior, n_paginas = parte.atualizar_total(total)
        if n_paginas:
            avisar(
                f"STF: o total {janela.rotulo} mudou de {anterior} para {total} desde a sessão anterior. As "
                f"{n_paginas} páginas dela gravadas em {parte.pasta} saem do resultado, e ela é baixada de novo "
                "desde a página 1; as janelas já concluídas foram mantidas. Para a busca de agora inteira, use "
                "outra pasta."
            )
        return total, aberta

    def _coletar_filhas(
        self, janela: Janela, parte: Retomada | None, antes: int, filhas: list[Janela], *, contada_agora: bool
    ) -> tuple[int, list[Hashable]]:
        """Confere partições e duplicatas antes de concluir o conjunto.

        ``contada_agora`` diz se ``antes`` foi contado nesta sessão: aí a
        contagem que muda levanta; o total gravado numa sessão anterior só avisa.
        """
        totais: list[int] = []
        ids: list[Hashable] = []
        for filha in filhas:
            total, ids_da_filha = self.coletar(filha)
            totais.append(total)
            ids += ids_da_filha
        if len(set(ids)) != len(ids):
            raise ValueError("IDs de documentos STF duplicados entre janelas concluídas.")
        depois = self.count(janela)
        if depois != antes or sum(totais) != depois:
            if contada_agora:
                raise ValueError("Contagem STF mudou durante a coleta das janelas; resultado não é integral.")
            pasta = "" if parte is None else f" em {parte.pasta}"
            avisar(
                f"STF: o total {janela.rotulo} mudou de {antes} para {depois} desde a sessão que a partiu (as "
                f"janelas dela somam {sum(totais)}). O que já está gravado{pasta} foi mantido e pode repetir ou "
                "omitir itens em relação ao que vem agora; para a busca de agora inteira, use outra pasta."
            )
        if parte is not None:
            parte.registrar_totais(None, depois)
            parte.concluir()
        return depois, ids

    def split(self, janela: Janela, total: int) -> list[Janela]:
        """Separa dias sem sobreposição e recusa o residual acima do teto."""
        if janela.sem_data:
            raise ValueError("Residual STF sem data excede o limite de registros; não pode ser fatiado.")
        start = janela.inicio or self.inicio
        end = janela.fim or self.fim
        if start is None or end is None:
            return self.discover(janela, total)
        if start >= end:
            raise ValueError(f"Dia STF saturado ({start}): mais de {MAX_REGISTROS} documentos.")
        return [Janela(inicio, fim) for inicio, fim in partir_ao_meio(start, end)]

    def discover(self, janela: Janela, total: int) -> list[Janela]:
        """Descobre limites na fonte sem omitir o residual sem data."""
        response = self.request(bounds_payload(self.payload(janela), f"{self.eixo}_data"))
        if exact_total(response) != total:
            raise ValueError("Contagem STF mudou durante a descoberta dos limites.")
        try:
            bounds = response["result"]["aggregations"]["collection_bounds"]
            missing = bounds["missing"]["doc_count"]
            if (
                not isinstance(missing, int) or isinstance(missing, bool)
                or not 0 <= missing <= total or bounds["doc_count"] != total
            ):
                raise ValueError("Contagem da agregação STF incompatível com os resultados.")
            if missing > MAX_REGISTROS:
                raise ValueError("Residual STF sem data excede o limite de registros.")
            filhas = []
            if total > missing:
                lower, upper = _bound(bounds["lower"]), _bound(bounds["upper"])
                if lower > upper:
                    raise ValueError("Limites STF invertidos.")
                filhas.append(Janela(lower, upper))
            # Também observa o residual vazio: mudanças posteriores não ficam ocultas.
            filhas.append(Janela(sem_data=True))
        except (KeyError, TypeError) as exc:
            raise ValueError("Resposta STF sem agregação de limites/missing válida.") from exc
        return filhas

    # ------------------------------------------------------------------ páginas

    def _coletar_paginas(
        self, janela: Janela, parte: Retomada | None, total: int, aberta: _PaginaAberta | None
    ) -> tuple[int, list[Hashable]]:
        """Baixa as páginas que faltam, menos a ``aberta``, e conclui a janela depois de reconciliar as contagens.

        As páginas de uma sessão anterior que não fecham com as de agora (o
        índice mudou sem mudar o total da janela, e um documento passou de
        uma página a outra) saem da pasta, e a janela é baixada de novo desde
        a página 1, uma vez, com aviso: sem isso, toda retomada pararia ali.
        """
        # O total já veio na abertura: a página pedida além dele vai para o log, sem requisição.
        paginas = paginas_no_intervalo(self.selecao, math.ceil(total / self.inp.tamanho_pagina), tribunal="STF")
        if parte is None:
            return self._baixar_tentativa(janela, parte, total, paginas, aberta)
        parte.ordenar(paginas)
        havia_gravadas = bool(parte.gravadas())
        try:
            return self._baixar_tentativa(janela, parte, total, paginas, aberta)
        except _JanelaQueNaoFecha as exc:
            if not havia_gravadas:
                raise
            n_paginas = parte.descartar()
            avisar(
                f"STF: as páginas {janela.rotulo} gravadas na sessão anterior em {parte.pasta} não fecham com as "
                f"de agora ({exc}). As {n_paginas} páginas dela saem do resultado, e ela é baixada de novo desde "
                "a página 1."
            )
            return self._baixar_tentativa(janela, parte, total, paginas)

    def _baixar_tentativa(
        self,
        janela: Janela,
        parte: Retomada | None,
        total: int,
        paginas: list[int],
        aberta: _PaginaAberta | None = None,
    ) -> tuple[int, list[Hashable]]:
        """As páginas da janela, cada uma com o mesmo total: o da última baixada já é a contagem do fim."""
        gravadas = {} if parte is None else parte.gravadas()
        vistos: set[Hashable] = set()
        ids: list[Hashable] = []
        for pagina in paginas:
            if gravada := gravadas.get(pagina):
                novos = list(gravada.chaves)
            else:
                resposta = (
                    aberta.resposta if aberta is not None and aberta.pagina == pagina
                    else self._pedir_pagina(janela, pagina)
                )
                novos = self._conferir_pagina(resposta, parte, pagina, total, vistos)
            vistos.update(novos)
            ids += novos
        if self.selecao is None and len(vistos) != total:
            raise _JanelaQueNaoFecha("Os documentos STF da janela não somam o total dela.")
        if parte is not None:
            parte.concluir()
        return total, ids

    def _pedir_pagina(self, janela: Janela, pagina: int) -> dict:
        # Na coleta integral, a página é da janela de datas, não a que o usuário vê.
        payload = self.payload(janela, pagina, self.inp.tamanho_pagina)
        return self.request(payload, pagina if self.selecao is not None else None)

    def _conferir_pagina(
        self, response: dict, parte: Retomada | None, pagina: int, total: int, vistos: set[Hashable]
    ) -> list[Hashable]:
        """Confere a página com o total e as já lidas, e guarda as linhas dela; devolve os IDs."""
        if exact_total(response) != total:
            raise _JanelaQueNaoFecha("Contagem STF mudou durante a janela.")
        rows = parse_decisoes([response])
        # O id como volta da pasta (chave_canonica): o longo vira o resumo, também nas páginas desta sessão.
        ids: list[Hashable] = [chave_canonica(doc) for _, doc in document_ids(rows, self.inp.base)]
        # A página que passa do teto vem encurtada (``build_payload``).
        tamanho = self.inp.tamanho_pagina
        expected = max(0, min(tamanho, min(total, MAX_REGISTROS) - (pagina - 1) * tamanho))
        if len(rows) != expected or vistos.intersection(ids):
            raise _JanelaQueNaoFecha("Página STF incompleta ou com IDs duplicados entre páginas.")
        if parte is None:
            self.linhas += rows
        else:
            # As datas já em ``date`` na página gravada, e assim no resultado parcial, como no inteiro.
            tabela_da_pagina = self._tabela(rows)
            parte.gravar(pagina, tabela_da_pagina, (len(rows), ids))
        return ids
