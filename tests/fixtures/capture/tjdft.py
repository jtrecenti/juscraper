"""Capture cjsg samples for TJDFT.

Run from repo root::

    python -m tests.fixtures.capture.tjdft

Corta os textos longos de cada registro (:func:`_cortar`), menos nos
``inteiro_teor_completo_*``, que :func:`capturar_textos_inteiros` grava com uma
decisão cada. ``python -m tests.fixtures.capture.tjdft reunidas`` grava só
``turmas_recursais_reunidas.json``.
"""
import json
import logging
import sys
import time
from pathlib import Path

import requests

from juscraper.courts.tjdft.client import TJDFTScraper
from juscraper.courts.tjdft.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjdft.schemas import InputCJSGTJDFT

from ._util import dump, encurtar, samples_dir_for, truncar_campos

logger = logging.getLogger(__name__)

# Em 26/11/2026, "direito penal" publicado neste dia trazia 8 acórdãos e 2
# decisões monocráticas na página 1. Já no formato do backend (``%Y-%m-%d``).
DATA_PUBLICACAO_COM_MONOCRATICAS = "2026-11-20"

# Busca de duas páginas, para o ``paginas=None``: em 24/12/2026, 12 decisões (10
# acórdãos e 2 monocráticas, de 2023 a 2026). "enfiteuse", a de antes, passou de
# 13 a 42, e "usufruto vidual" (18) traz acórdãos antigos.
PESQUISA_DUAS_PAGINAS = "patinete elétrico"

# A pausa do raspador entre as páginas.
_PAUSA = TJDFTScraper().sleep_time

# Os textos longos vão cortados: em 24/12/2026, uma página de 40 de "dano moral"
# tinha de 3 mil a 46 mil caracteres de ``inteiroTeor`` por decisão, e uma de
# "contrato administrativo", um acórdão de 717 mil. Na monocrática (``base`` igual
# a ``"decisoes"``), a ``ementa`` é o próprio texto inteiro, e ``marcadores.ementa``,
# que o parser repassa sem ler, repete a ``ementa`` de toda decisão, com o termo
# buscado entre ``<mark>``. O texto inteiro fica nos ``inteiro_teor_completo_*``.
_LIMITE = 500

# A busca de cada amostra das datas que a API grava em UTC: a publicação de
# ``2026-11-14T00:56:36.000Z`` (0773607-82.2023.8.07.0016) é 21:56 de 13/11 em
# Brasília, e o julgamento de ``2016-10-19T02:00:00.000Z`` (20120111466064APC), a
# meia-noite de Brasília no horário de verão. A busca pelo número anterior ao CNJ
# não acha o acórdão; "enfiteuse administrativa" o traz com 3 monocráticas
# (conferidos em 24/12/2026).
DATAS_EM_UTC = {
    "data_publicada_de_noite_em_brasilia": '"0773607-82.2023.8.07.0016"',
    "data_no_horario_de_verao": "enfiteuse administrativa",
}

# Uma decisão de cada tipo, pelo número do processo (entre aspas, a busca traz só
# ele) e pelo ``uuid``. Escolhidas à mão em 24/12/2026, entre partes que são entes
# públicos e empresas: o texto só cita magistrados. Ao trocar uma, leia o sample
# inteiro antes de commitar.
_TEXTOS_INTEIROS = {
    "acordao": ("0756598-10.2023.8.07.0016", "8dde9feb-81e2-4d94-bb41-affd65a2ded2"),
    "monocratica": ("0752371-11.2022.8.07.0016", "caea223d-d9bb-43e9-a520-4cbc31e658a5"),
}


# A decisão das Turmas Recursais Reunidas que a API marca com ``turmaRecursal`` falso (26/12/2026).
PROCESSO_DAS_REUNIDAS = '"0702612-53.2026.8.07.9000"'


#: Resultados por página dos samples: menos que o padrão do raspador, para o arquivo ficar pequeno.
TAMANHO_DA_PAGINA = 10


def _buscar(session: requests.Session, inp: InputCJSGTJDFT, pagina: int) -> dict:
    """A página ``pagina`` (1-based, como em ``cjsg``; a API conta a partir de 0), depois de :data:`_PAUSA`."""
    time.sleep(_PAUSA)
    inp = inp.model_copy(update={"tamanho_pagina": TAMANHO_DA_PAGINA})
    response = session.post(BASE_URL, json=build_cjsg_payload(inp, pagina - 1), timeout=60)
    response.raise_for_status()
    dados: dict = response.json()
    return dados


def _cortar(registro: dict) -> None:
    campos = ("inteiroTeor", "ementa") if registro.get("base") == "decisoes" else ("inteiroTeor",)
    truncar_campos(registro, dict.fromkeys(campos, _LIMITE))
    marcadores = registro.get("marcadores") or {}
    if "ementa" in marcadores:
        marcadores["ementa"] = [encurtar(trecho, _LIMITE) for trecho in marcadores["ementa"]]


def _capture(
    session: requests.Session,
    destino: Path,
    pesquisa: str,
    pagina: int,
    data_publicacao: str | None = None,
) -> dict:
    # As datas vão como o client as entrega, já no formato do backend.
    inp = InputCJSGTJDFT(
        pesquisa=pesquisa, data_publicacao_inicio=data_publicacao, data_publicacao_fim=data_publicacao
    )
    dados = _buscar(session, inp, pagina)
    for registro in dados.get("registros", []):
        _cortar(registro)
    _gravar(destino, dados)
    return dados


def _gravar(destino: Path, dados: dict) -> None:
    dump(destino, json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    logger.info("[tjdft] wrote %s", destino.name)


def capturar_textos_inteiros(session: requests.Session, dest: Path) -> None:
    """Grava ``inteiro_teor_completo_<tipo>.json``: uma decisão por arquivo, sem cortes.

    ``hits.value`` fica como veio, com todas as decisões que a busca pelo número traz: pode ser maior que 1.
    """
    for nome, (processo, uuid) in _TEXTOS_INTEIROS.items():
        dados = _buscar(session, InputCJSGTJDFT(pesquisa=f'"{processo}"'), 1)
        registros = [registro for registro in dados["registros"] if registro["uuid"] == uuid]
        if len(registros) != 1:
            raise RuntimeError(f"[tjdft] {nome}: {len(registros)} registros com uuid={uuid}; esperava 1")
        dados["registros"] = registros
        _gravar(dest / f"inteiro_teor_completo_{nome}.json", dados)


def capturar_reunidas(session: requests.Session, dest: Path) -> None:
    """Grava ``turmas_recursais_reunidas.json``, a busca por :data:`PROCESSO_DAS_REUNIDAS`."""
    _capture(session, dest / "turmas_recursais_reunidas.json", PROCESSO_DAS_REUNIDAS, 1)


def main() -> None:
    """Capture cjsg JSON samples for TJDFT."""
    dest = samples_dir_for("tjdft", "cjsg")
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})

    _capture(session, dest / "results_normal_page_01.json", "dano moral", 1)
    _capture(session, dest / "results_normal_page_02.json", "dano moral", 2)
    _capture(session, dest / "single_page.json", "mandado de seguranca", 1)
    _capture(session, dest / "no_results.json", "juscraper_probe_zero_hits_xyzqwe", 1)
    _capture(session, dest / "todas_paginas_page_01.json", PESQUISA_DUAS_PAGINAS, 1)
    total = _capture(session, dest / "todas_paginas_page_02.json", PESQUISA_DUAS_PAGINAS, 2)["hits"]["value"]
    if total > 2 * TAMANHO_DA_PAGINA:
        raise RuntimeError(f"[tjdft] {PESQUISA_DUAS_PAGINAS!r} tem {total} decisões, mais de 2 páginas: troque a busca")
    # Página com acórdãos e decisões monocráticas: as monocráticas
    # (``base="decisoes"``) não trazem ``dataJulgamento``.
    _capture(
        session,
        dest / "com_decisoes_monocraticas.json",
        "direito penal",
        1,
        data_publicacao=DATA_PUBLICACAO_COM_MONOCRATICAS,
    )
    for nome, pesquisa in DATAS_EM_UTC.items():
        _capture(session, dest / f"{nome}.json", pesquisa, 1)
    capturar_textos_inteiros(session, dest)
    capturar_reunidas(session, dest)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] == ["reunidas"]:
        capturar_reunidas(requests.Session(), samples_dir_for("tjdft", "cjsg"))
    else:
        main()
