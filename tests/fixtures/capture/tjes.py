"""Capture cjsg/cjpg samples for TJES.

Run from repo root::

    python -m tests.fixtures.capture.tjes              # todos os cenários
    python -m tests.fixtures.capture.tjes monocratica  # só o do core pje2g_mono
    python -m tests.fixtures.capture.tjes turma_recursal  # só o de números curtos do core turma_recursal_legado
    python -m tests.fixtures.capture.tjes nomes        # só os de nomes com espaço nas pontas
    python -m tests.fixtures.capture.tjes legados      # só a página 1 de cada core legado
    python -m tests.fixtures.capture.tjes legado_numeros  # só a de números juntos ao CNJ no core legado
    python -m tests.fixtures.capture.tjes opcoes       # só as listas de opções do formulário, uma por core
"""
import json
import logging
import sys

import requests

from juscraper.courts.tjes.download import BASE_URL, _build_params
from juscraper.courts.tjes.parse import CJPG_CORE
from juscraper.courts.tjes.schemas import CAMPOS_POR_CORE, InputCJPGTJES, InputCJSGTJES

from ._util import dump, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)


# Os samples gravados por aqui não leem os textos por inteiro: os textos longos
# vão cortados, e os que o parser não lê (o RTF e o dispositivo do ``legado``)
# ficam só com as reticências. Nos legados, o texto inteiro cita partes que o
# extrator não acha (o dispositivo traz o nome da parte com outra grafia).
_TRUNCAR = dict.fromkeys(
    (
        "cont_ementa",
        "ementa",
        "ementa_html",
        "acordao",
        "acordao_html",
        "conteudo_decisao_html",
        "conteudo_decisao_completa_html",
    ),
    300,
) | dict.fromkeys(
    ("conteudo_decisao_rtf", "conteudo_dispositivo_decisao_html", "conteudo_dispositivo_decisao_rtf"), 0
)


#: Resultados por página dos samples: menos que o padrão do raspador, para o arquivo ficar pequeno.
TAMANHO_DA_PAGINA = 20


def _baixar(session: requests.Session, inp: InputCJSGTJES | InputCJPGTJES, pagina: int) -> bytes:
    """O corpo da página ``pagina`` da busca ``inp``; sem ``tamanho_pagina``, com :data:`TAMANHO_DA_PAGINA`."""
    if "tamanho_pagina" not in inp.model_fields_set:
        inp = inp.model_copy(update={"tamanho_pagina": TAMANHO_DA_PAGINA})
    core = inp.core if isinstance(inp, InputCJSGTJES) else CJPG_CORE
    response = session.get(f"{BASE_URL}/search", params=_build_params(inp, pagina, core, nomes={}), timeout=30)
    response.raise_for_status()
    return response.content


def _capture(
    session: requests.Session, dest, inp: InputCJSGTJES | InputCJPGTJES, pagina: int, filename: str
) -> None:
    dump(dest / filename, _baixar(session, inp, pagina))
    logger.info("[tjes] wrote %s/%s", dest.name, filename)


def _capture_com_textos_cortados(session: requests.Session, inp: InputCJSGTJES, filename: str) -> None:
    """Grava a página 1 em ``cjsg/`` com os textos longos cortados (``_TRUNCAR``)."""
    dados = json.loads(_baixar(session, inp, 1))
    for documento in dados["docs"]:
        truncar_campos(documento, _TRUNCAR)
    dump(samples_dir_for("tjes", "cjsg") / filename, json.dumps(dados, ensure_ascii=False).encode("utf-8"))
    logger.info("[tjes] wrote cjsg/%s", filename)


def _capture_monocratica(session: requests.Session) -> None:
    inp = InputCJSGTJES(pesquisa="dano moral", core="pje2g_mono")
    _capture(session, samples_dir_for("tjes", "cjsg"), inp, 1, "results_pje2g_mono_page_01.json")


def _capture_nomes_com_espaco(session: requests.Session) -> None:
    """Nomes guardados com espaço nas pontas no índice (20/12/2026).

    No ``legado``, a "TERCEIRA CÂMARA CÍVEL " tem o espaço no fim em toda
    decisão. No ``pje2g``, a classe "INCIDENTE DE SUSPEIÇÃO CÍVEL" tem 28
    decisões, 12 com um espaço no começo: as 30 da página trazem as duas grafias.
    """
    legado = InputCJSGTJES(
        pesquisa="dano moral", core="legado", orgao_julgador="TERCEIRA CÂMARA CÍVEL", tamanho_pagina=5
    )
    _capture_com_textos_cortados(session, legado, "results_legado_orgao_com_espaco.json")
    pje2g = InputCJSGTJES(pesquisa="", classe="INCIDENTE DE SUSPEIÇÃO CÍVEL", tamanho_pagina=30)
    _capture_com_textos_cortados(session, pje2g, "results_pje2g_classe_com_espaco.json")


def _capture_turma_recursal(session: requests.Session) -> None:
    # O portal manda ``num_processo`` sem os zeros à esquerda, e na ordem decrescente
    # os números curtos vêm primeiro. Em 18/12/2026, a página 5 trazia números de 16 e
    # 17 dígitos, um deles com o dígito verificador errado na fonte.
    inp = InputCJSGTJES(pesquisa="recurso", core="turma_recursal_legado", ordenacao="num_processo desc")
    _capture(session, samples_dir_for("tjes", "cjsg"), inp, 5, "results_turma_recursal_numeros_curtos.json")


def _capture_legados(session: requests.Session) -> None:
    """A página 1 de "dano moral" nos dois cores legados, com os textos longos cortados.

    Os samples gravados em 15/11/2026 trazem os textos inteiros; em 21/12/2026, o
    texto inteiro da página do ``legado`` citava partes que o extrator não acha
    (o nome com outra grafia no dispositivo), e a gravação era recusada.
    """
    for core in ("turma_recursal_legado", "legado"):
        inp = InputCJSGTJES(pesquisa="dano moral", core=core)
        _capture_com_textos_cortados(session, inp, f"results_{core}_page_01.json")


# ``numero_processo_legado`` junta ao CNJ, com " | ", o número anterior a ele e,
# em parte das decisões, outros números. Em 21/12/2026, das 326.849 decisões do
# core, 175.684 traziam só o CNJ e 147.875 o número antigo e o CNJ; esta busca
# pega as formas raras: dois CNJ, o CNJ seguido de outro número e o antigo, o
# CNJ e o número do inquérito. Vai como termo, que a ``q`` leva como veio.
_NUMEROS_JUNTOS_AO_CNJ = (
    r"numero_processo_legado:("
    r"???.??.??????\-?\ |\ ???????\-??.????.?.??.????\ |\ ???????\-??.????.?.??.????"
    r" OR ???????\-??.????.?.??.????\ |\ *"
    r" OR ???.??.??????\-?\ |\ ???????\-??.????.?.??.????\ |\ ????/??)"
)


def _capture_legado_numeros(session: requests.Session) -> None:
    inp = InputCJSGTJES(pesquisa=_NUMEROS_JUNTOS_AO_CNJ, core="legado", tamanho_pagina=10)
    _capture_com_textos_cortados(session, inp, "results_legado_numeros_juntos.json")


def _capture_opcoes(session: requests.Session) -> None:
    """As listas de opções de cada core (``/facets``), a do ``pje1g`` na pasta do ``cjpg``."""
    for core in CAMPOS_POR_CORE:
        response = session.get(f"{BASE_URL}/facets", params={"core": core}, timeout=30)
        response.raise_for_status()
        dest = samples_dir_for("tjes", "cjpg" if core == CJPG_CORE else "cjsg")
        dump(dest / f"opcoes_{core}.json", response.content)
        logger.info("[tjes] wrote opcoes_%s.json", core)


def main() -> None:
    """Capture cjsg and cjpg JSON samples for TJES."""
    argumentos = sys.argv[1:]
    cenarios = {
        "monocratica": _capture_monocratica,
        "nomes": _capture_nomes_com_espaco,
        "turma_recursal": _capture_turma_recursal,
        "legados": _capture_legados,
        "legado_numeros": _capture_legado_numeros,
        "opcoes": _capture_opcoes,
    }
    if len(argumentos) > 1 or (argumentos and argumentos[0] not in cenarios):
        sys.exit(f"uso: python -m tests.fixtures.capture.tjes [{'|'.join(cenarios)}], não {' '.join(argumentos)!r}")
    session = sessao_de_captura()
    if argumentos:
        cenarios[argumentos[0]](session)
        return

    cjsg_dest = samples_dir_for("tjes", "cjsg")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="dano moral"), 1, "results_normal_page_01.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="dano moral"), 2, "results_normal_page_02.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="mandado de seguranca"), 1, "single_page.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="juscraper_probe_zero_hits_xyzqwe"), 1, "no_results.json")
    _capture_monocratica(session)
    _capture_nomes_com_espaco(session)
    _capture_turma_recursal(session)
    _capture_legados(session)
    _capture_legado_numeros(session)
    _capture_opcoes(session)

    cjpg_dest = samples_dir_for("tjes", "cjpg")
    _capture(session, cjpg_dest, InputCJPGTJES(pesquisa="obrigacao de fazer"), 1, "results_normal_page_01.json")
    _capture(session, cjpg_dest, InputCJPGTJES(pesquisa="juscraper_probe_zero_hits_xyzqwe"), 1, "no_results.json")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
