"""Coleta STF na pasta antiga (``version`` 1), retomada até a 0.8.0.

Legado: a coleta nova é a de :mod:`._coleta`, gravada pelo motor comum da
retomada. Esta só continua a pasta gravada antes dele (:func:`._checkpoint.pasta_legada`)
e sai na 0.8.0 junto de :mod:`._checkpoint`.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import pandas as pd

from ...core.intervalo import IntervaloEntrePedidos
from ...core.parse_utils import tabela
from ...utils.janelas_de_data import partir_ao_meio
from ...utils.pagination import maior_pagina, paginas_no_intervalo, paginas_unicas
from ._checkpoint import Attempt, Checkpoint, Window, utc_now
from ._coleta import _bound, bounds_payload, document_ids, exact_total
from ._input import LimitesDatas
from .download import MAX_REGISTROS, build_payload
from .parse import COLUNAS_BUSCA_VAZIA, parse_decisoes
from .schemas import InputListarDecisoesSTF


class Collection:
    """Exige integridade por janela antes de devolver a coleta completa."""

    def __init__(
        self,
        buscar: Callable[[dict, int | None], dict],
        intervalo: float,
        entrada: InputListarDecisoesSTF,
        limites: LimitesDatas,
    ) -> None:
        self.buscar = buscar
        self.intervalo = intervalo
        # A ordem das classes não muda a busca: ordenadas, a identidade do checkpoint também não muda.
        classes = entrada.classe
        if classes:
            entrada = entrada.model_copy(
                update={"classe": sorted(set([classes] if isinstance(classes, str) else classes))}
            )
        self.inp = entrada
        # Eixo e limites da divisão saem só dos limites do usuário, já lidos como ``date`` por ``search_input``.
        self.axis = "publicacao" if any(limites["publicacao"]) else "julgamento"
        self.inicio, self.fim = limites[self.axis]
        self.selecao = entrada.paginas_normalizadas
        if self.selecao is not None:  # A maior página valida as demais, sem percorrer o ``range``.
            build_payload(entrada, pagina=maior_pagina(self.selecao), tamanho_pagina=entrada.tamanho_pagina)
        # A página repetida é baixada uma vez só, como nos demais raspadores; a lista sem
        # repetição é a da identidade do checkpoint.
        self.pages = None if self.selecao is None else list(paginas_unicas(self.selecao))
        identidade = {
            "base": entrada.base,
            "pages": self.pages,
            "page_size": entrada.tamanho_pagina,
            "payload": build_payload(entrada, tamanho_pagina=0),
            "contract": "exact-counts-disjoint-days-id-order-v2",
        }
        self.store = Checkpoint(entrada.retomada, identity=identidade)
        self._entre_buscas = IntervaloEntrePedidos()

    def payload(self, window: Window, page: int = 1, size: int = 0) -> dict:
        """Mantém os filtros de origem ao ajustar a janela e a referência temporal."""
        datas = {
            f"data_{self.axis}_{end}": value.strftime(self.inp.BACKEND_DATE_FORMAT)
            for end, value in (("inicio", window.lower), ("fim", window.upper))
            if value is not None
        }
        payload = build_payload(
            self.inp.model_copy(update=datas),
            pagina=page,
            tamanho_pagina=size,
            reference_time=self.store.manifest.reference_time if self.pages is None else None,
        )
        payload["track_total_hits"] = True
        payload["aggs"] = {}
        if self.pages is None:
            # O score de texto (BM25) varia entre réplicas do índice: a mesma página,
            # pedida duas vezes, volta com scores e ordem diferentes, e a paginação
            # repete ou pula documentos. O desempate por id não resolve, porque o que
            # muda é o próprio score. A coleta integral não precisa da relevância e
            # ordena só por id; páginas explícitas mantêm a ordem do portal.
            payload["sort"] = [{"id": "asc"}]
        if window.missing:
            payload["query"]["function_score"]["query"]["bool"]["must_not"] = [
                {"exists": {"field": f"{self.axis}_data"}},
            ]
        return payload

    def request(self, payload: dict, page: int | None = None) -> dict:
        """Espaça buscas e exige contagem exata em cada resposta; ``page`` vai para o erro."""
        with self._entre_buscas.pedido(self.intervalo):
            resposta = self.buscar(payload, page)
        exact_total(resposta)
        return resposta

    def count(self, window: Window) -> int:
        """Consulta a contagem da janela sem requisitar documentos."""
        return exact_total(self.request(self.payload(window)))

    def run(self) -> pd.DataFrame:
        """Devolve o DataFrame só depois de conferir todas as identidades."""
        try:
            self.collect(self.store.manifest.root)
            rows = list(self.store.rows(self.store.manifest.root))
            document_ids(rows, self.inp.base)
            return tabela(rows, COLUNAS_BUSCA_VAZIA)
        finally:
            self.store.close()

    def collect(self, window: Window) -> None:
        """Reutiliza janelas concluídas ou inicia tentativa da janela aberta."""
        if window.completed_at:
            return
        if window.children:
            self.collect_children(window)
            return
        before = self.count(window)
        window.total_before = before
        window.observed_at = utc_now()
        if self.pages is None and before > MAX_REGISTROS:
            window.children = self.split(window, before)
            self.store.save()
            self.collect_children(window)
        else:
            self.collect_pages(window, before)

    def collect_children(self, window: Window) -> None:
        """Confere partições e duplicatas antes de concluir o conjunto."""
        for child in window.children:
            self.collect(child)
        self.store.validate_completed_ids(window)
        after = self.count(window)
        if after != window.total_before or sum(child.total_after or 0 for child in window.children) != after:
            raise ValueError("Contagem STF mudou durante a coleta das janelas; resultado não é integral.")
        window.total_after = after
        window.completed_at = utc_now()
        self.store.save()

    def split(self, window: Window, total: int) -> list[Window]:
        """Separa dias sem sobreposição e recusa o residual acima do teto."""
        if window.missing:
            raise ValueError("Residual STF sem data excede o limite de registros; não pode ser fatiado.")
        start = window.lower or self.inicio
        end = window.upper or self.fim
        if start is None or end is None:
            return self.discover(window, total)
        if start >= end:
            raise ValueError(f"Dia STF saturado ({start}): mais de {MAX_REGISTROS} documentos.")
        return [Window(lower=lower, upper=upper) for lower, upper in partir_ao_meio(start, end)]

    def discover(self, window: Window, total: int) -> list[Window]:
        """Descobre limites na fonte sem omitir o residual sem data."""
        response = self.request(bounds_payload(self.payload(window), f"{self.axis}_data"))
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
            children = []
            if total > missing:
                lower, upper = _bound(bounds["lower"]), _bound(bounds["upper"])
                if lower > upper:
                    raise ValueError("Limites STF invertidos.")
                children.append(Window(lower=lower, upper=upper))
            # Também observa o residual vazio: mudanças posteriores não ficam ocultas.
            children.append(Window(missing=True))
        except (KeyError, TypeError) as exc:
            raise ValueError("Resposta STF sem agregação de limites/missing válida.") from exc
        return children

    def collect_pages(self, window: Window, total: int) -> None:
        """Persiste páginas e confirma a janela após reconciliar contagens."""
        attempt = Attempt(started_at=utc_now(), total_before=total)
        window.attempts.append(attempt)
        self.store.save()
        # A contagem vem antes das páginas: a pedida além do total vai para o log, sem requisição.
        pages = paginas_no_intervalo(self.selecao, math.ceil(total / self.inp.tamanho_pagina), tribunal="STF")
        seen: set[tuple[str, str]] = set()
        for page in pages:
            payload = self.payload(window, page, self.inp.tamanho_pagina)
            # Na coleta integral, a página é da janela de datas, não a que o usuário vê.
            response = self.request(payload, page if self.pages is not None else None)
            if exact_total(response) != total:
                raise ValueError("Contagem STF mudou durante a janela.")
            rows = parse_decisoes([response])
            ids = document_ids(rows, self.inp.base)
            expected = max(0, min(payload["size"], total - payload["from"]))
            if len(rows) != expected or seen.intersection(ids):
                raise ValueError("Página STF incompleta ou com IDs duplicados entre páginas.")
            seen.update(ids)
            # Se o processo cair antes de save(), o arquivo órfão fica preservado.
            attempt.pages.append(self.store.page(rows, page))
            self.store.save()
        after = self.count(window)
        if total != after or (self.pages is None and len(seen) != total):
            raise ValueError("Contagem STF mudou ao concluir a janela.")
        attempt.total_after = after
        attempt.completed_at = utc_now()
        window.total_after = after
        window.completed_at = attempt.completed_at
        self.store.save()
