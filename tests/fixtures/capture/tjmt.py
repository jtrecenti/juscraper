"""Capture cjsg samples for TJMT.

Run from repo root::

    python -m tests.fixtures.capture.tjmt

Grava também ``tests/tjmt/samples/configuracao/``, a página do portal e o
trecho do script com a configuração da API, lidos pela descoberta. Para gravar
só esses, sem regravar os de ``cjsg``::

    python -c "from tests.fixtures.capture._util import sessao_de_captura; \
        from tests.fixtures.capture.tjmt import _capture_config; _capture_config(sessao_de_captura())"
"""
import json
import logging
from pathlib import PurePosixPath
from typing import cast
from urllib.parse import urljoin, urlparse

import requests

from juscraper.courts.tjmt.download import (
    _CONFIG_PROPERTY_RE,
    _JANELA_DO_OBJETO,
    _SCRIPT_SRC_RE,
    PORTAL_URL,
    _apply_api_config,
    _build_params,
    _filtros_da_api,
    _get_api_config,
    _to_end_of_day,
)
from juscraper.courts.tjmt.schemas import InputCJSGTJMT, TipoConsulta, TipoProcesso

from ._util import dump, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

# O parser lê só ``conteudo`` (a ementa); ``documento`` traz o inteiro teor, ~56 KB por acórdão.
_TRUNCAR = {"documento": 500, "conteudo": 1500}


def _minify(raw: bytes) -> bytes:
    """Corta os textos longos de cada resultado, para o sample com muitos resultados."""
    data = json.loads(raw)
    for item in data["value"]["resultados"]:
        truncar_campos(item, _TRUNCAR)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _trecho_da_configuracao(script: str) -> str:
    """O trecho do script que a descoberta lê em volta de ``api_url:`` (``_config_around``).

    O script inteiro passa de 1,7 MB; a descoberta lê só ``_JANELA_DO_OBJETO``
    caracteres de cada lado de cada ``api_url:``.
    """
    posicoes = [m.start() for m in _CONFIG_PROPERTY_RE.finditer(script) if m.group("name") == "api_url"]
    assert len(posicoes) == 1, f"esperado um api_url no script, achados {len(posicoes)}"
    return script[max(0, posicoes[0] - _JANELA_DO_OBJETO):posicoes[0] + _JANELA_DO_OBJETO]


def _capture_config(session: requests.Session) -> dict:
    """Descobre a configuração e grava a página do portal e o trecho do script que a traz.

    Os demais scripts lidos na descoberta não são gravados: o teste os serve
    vazios. Por isso o script da configuração precisa estar na página do
    portal, e não num ``import`` de outro script.
    """
    lidos: list[requests.Response] = []

    def request_fn(method: str, url: str, **kwargs):
        kwargs.pop("expect_json", None)
        kwargs.pop("perfil", None)
        response = session.request(method, url, **kwargs)
        response.raise_for_status()
        lidos.append(response)
        return response

    cfg = cast("dict[str, str]", _get_api_config(request_fn))
    portal, script = lidos[0], lidos[-1]
    na_pagina = {urljoin(PORTAL_URL, src) for src in _SCRIPT_SRC_RE.findall(portal.text)}
    assert script.url in na_pagina, (
        f"{script.url} não está na página do portal; o teste da descoberta não chega a ele: "
        "grave também os scripts que o importam"
    )
    dest = samples_dir_for("tjmt", "configuracao")
    for antigo in dest.rglob("*.js"):
        antigo.unlink()
    dump(dest / "portal.html", portal.content)
    caminho = PurePosixPath(urlparse(script.url).path.lstrip("/"))
    (dest / caminho).parent.mkdir(parents=True, exist_ok=True)
    dump(dest / caminho, _trecho_da_configuracao(script.text).encode("utf-8"))
    logger.info("[tjmt] wrote configuracao/portal.html e configuracao/%s", caminho)
    return cfg


def _capture(
    session: requests.Session,
    dest,
    api_url: str,
    pesquisa: str,
    pagina: int,
    filename: str,
    *,
    tipo_consulta: TipoConsulta = "Acordao",
    quantidade: int = 10,
    data_publicacao_inicio: str | None = None,
    data_publicacao_fim: str | None = None,
    relator: str | None = None,
    orgao_julgador: str | None = None,
    tipo_processo: TipoProcesso | None = None,
    classe: str | list[str] | None = None,
    thesaurus: bool = False,
    truncar: bool = False,
) -> None:
    # As datas já em ISO, como ``apply_input_pipeline_search`` as entrega ao download.
    inp = InputCJSGTJMT(
        pesquisa=pesquisa,
        tipo_consulta=tipo_consulta,
        tamanho_pagina=quantidade,
        data_publicacao_inicio=data_publicacao_inicio,
        data_publicacao_fim=data_publicacao_fim,
        relator=relator,
        orgao_julgador=orgao_julgador,
        tipo_processo=tipo_processo,
        classe=classe,
        thesaurus=thesaurus,
    )
    params = _build_params(
        inp,
        _filtros_da_api(inp),
        pagina=pagina - 1,
        inicio=data_publicacao_inicio,
        fim=_to_end_of_day(data_publicacao_fim),
    )
    response = session.get(f"{api_url}/consulta", params=params, timeout=60)
    response.raise_for_status()
    dump(dest / filename, _minify(response.content) if truncar else response.content)
    logger.info("[tjmt] wrote %s", filename)


def main() -> None:
    """Capture cjsg JSON samples for TJMT."""
    dest = samples_dir_for("tjmt", "cjsg")
    session = sessao_de_captura()
    cfg = _capture_config(session)
    _apply_api_config(session, cfg)

    _capture(
        session,
        dest,
        cfg["api_url"],
        "dano moral",
        1,
        "results_normal_page_01.json",
        tipo_consulta="Acordao",
        quantidade=1,
    )
    _capture(
        session,
        dest,
        cfg["api_url"],
        "dano moral",
        1,
        "single_page.json",
        tipo_consulta="DecisaoMonocratica",
        quantidade=1,
    )
    _capture(
        session,
        dest,
        cfg["api_url"],
        "habeas corpus",
        1,
        "class_sigla_unavailable.json",
        tipo_consulta="DecisaoMonocratica",
        quantidade=3,
    )
    _capture(
        session,
        dest,
        cfg["api_url"],
        "dano moral",
        1,
        "filtro_classe.json",
        quantidade=2,
        data_publicacao_inicio="2025-03-10",
        data_publicacao_fim="2025-03-10",
        classe="Apelação Cível",
    )
    _capture(
        session,
        dest,
        cfg["api_url"],
        "suspeição",
        1,
        "filtro_classe_com_virgula.json",
        quantidade=2,
        classe=["Exceção de Incompetência, Suspeição e Impedimento"],
    )
    # Contrato do auto_chunk: 20 acórdãos de dias diferentes, filtrados por
    # data de publicação pelo portal de mentira.
    _capture(
        session,
        dest,
        cfg["api_url"],
        "dano moral",
        1,
        "janela_publicacao.json",
        quantidade=20,
        data_publicacao_inicio="2025-03-10",
        data_publicacao_fim="2025-03-21",
        truncar=True,
    )
    _capture(
        session,
        dest,
        cfg["api_url"],
        "juscraper_probe_zero_hits_xyzqwe",
        1,
        "no_results.json",
        quantidade=1,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
