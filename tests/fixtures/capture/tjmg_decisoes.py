"""Captura os samples das buscas do TJMG que não são a de acórdãos.

Rode da raiz do repositório, com o extra ``[captcha]`` instalado::

    python -m tests.fixtures.capture.tjmg_decisoes            # tudo
    python -m tests.fixtures.capture.tjmg_decisoes turmas     # só um dos grupos de ``CAPTURAS``

Em ``cjsg/``:

- ``monocraticas.html`` e ``vice_presidencia.html``: buscas de poucos resultados,
  porque a lista traz a decisão inteira, com o nome das partes no texto;
- ``decisoes_vazia.html``: a lista de monocráticas sem nenhum registro;
- ``turmas_recursais_page_NN.html`` e ``turmas_recursais_fim.html``: as duas
  primeiras páginas de uma busca das turmas recursais, com os mesmos documentos,
  e a vazia que a encerra (a sétima);
- ``turmas_recursais_2012.html``: resultados com o voto e a ata em arquivos separados;
- ``turmas_recursais_pje_page_NN.html``: as duas primeiras páginas de uma busca no PJe,
  em que a segunda repete parte da primeira;
- ``form_turmas_recursais.html``: o formulário, com as opções reduzidas às
  primeiras, a uma comarca e a um juiz com mais de um código.

Em ``cjpg/``: ``sentencas_page_NN.html``, as duas páginas de uma busca,
``sentencas_vazia.html``, a lista sem nenhum registro, e ``dwr_varas.txt``, os
órgãos de uma comarca.

Os arquivos das decisões não são gravados: citam as partes, e os testes usam corpos fictícios.
"""
from __future__ import annotations

import logging
import re
import sys
from collections.abc import Callable

import juscraper as jus
from juscraper.courts.tjmg.download import BASE

from ._pseudonimizar import lote_pseudonimizado
from ._util import dump, respostas_da_sessao, samples_dir_for

logger = logging.getLogger(__name__)

_OPCAO = re.compile(rb'<option value="[^"]*"[^>]*>([^<]*)</option>\s*', re.IGNORECASE)
_SELECT = re.compile(rb"<select\b.*?</select>", re.DOTALL | re.IGNORECASE)
_PRIMEIRAS = 3
_RECORRENTES = (
    "0973e8f9dafd505d55b9005ae37f2edbfa7401afd071407a7c3a785200beaf3a",
    "c3101b86cf9b369098cbb28f87202167231724805c69c80d63be0d633fb27c93",
)


def _reduzir_opcoes(corpo: bytes, manter: tuple[str, ...] = ()) -> bytes:
    """O HTML com as primeiras opções de cada lista e as de nome em ``manter``: as listas inteiras têm milhares."""
    nomes = {nome.encode("iso-8859-1") for nome in manter}

    def reduzir(select: re.Match[bytes]) -> bytes:
        opcoes = list(_OPCAO.finditer(select.group(0)))
        fora = [o for i, o in enumerate(opcoes) if i >= _PRIMEIRAS and o.group(1).strip() not in nomes]
        trecho = select.group(0)
        for opcao in reversed(fora):
            trecho = trecho[: opcao.start()] + trecho[opcao.end() :]
        return trecho

    return _SELECT.sub(reduzir, corpo)


def _gravar(endpoint: str, nome: str, corpo: bytes) -> None:
    dump(samples_dir_for("tjmg", endpoint) / nome, corpo)
    logger.info("[tjmg/%s] -> %s (%s bytes)", endpoint, nome, len(corpo))


def _buscar(metodo: str, pesquisa: str, **filtros: object) -> list[bytes]:
    """O corpo de cada página de resultados que a busca pediu, na ordem, sem o 401 do captcha que expira."""
    scraper = jus.scraper("tjmg")
    with respostas_da_sessao(scraper.session) as respostas:
        getattr(scraper, f"{metodo}_download")(pesquisa, **filtros)
    return [_reduzir_opcoes(r.content) for r in respostas if "palavrasConsulta=" in r.url and r.status_code == 200]


def capture_textos() -> None:
    """As buscas que trazem a decisão inteira na lista, e a lista vazia."""
    [pagina] = _buscar(
        "cjsg", "conflito de competência município prejudicado", base="monocraticas",
        data_publicacao_inicio="03/04/2023", data_publicacao_fim="05/04/2023",
    )
    with lote_pseudonimizado(ignorar=("HORIZONTE",)):  # de "Belo Horizonte", no nome de uma empresa municipal
        _gravar("cjsg", "monocraticas.html", pagina)
    [pagina] = _buscar(
        "cjsg", "desistência recurso homologo", base="vice_presidencia",
        data_publicacao_inicio="01/06/2023", data_publicacao_fim="30/06/2023",
    )
    # "PRIMEIRO", de "PRIMEIRO(A)(S)" depois do agravante; os hashes são de recorrentes na segunda e na terceira
    # linhas de uma lista sem numeração, que o extrator não acha.
    with lote_pseudonimizado(ignorar=("PRIMEIRO",), partes_hash=_RECORRENTES):
        _gravar("cjsg", "vice_presidencia.html", pagina)
    [pagina] = _buscar("cjsg", "juscraper_probe_zero_hits_xyzqwe", base="monocraticas")
    _gravar("cjsg", "decisoes_vazia.html", pagina)


def capture_turmas() -> None:
    """As turmas recursais: o começo e o fim da coleta na base antiga e o começo dela no PJe."""
    paginas = _buscar(
        "cjsg", "dano moral", base="turmas_recursais",
        data_publicacao_inicio="20/04/2023", data_publicacao_fim="30/04/2023",
    )
    _gravar("cjsg", "turmas_recursais_page_01.html", paginas[0])
    _gravar("cjsg", "turmas_recursais_page_02.html", paginas[1])
    _gravar("cjsg", "turmas_recursais_fim.html", paginas[-1])
    [pagina] = _buscar(
        "cjsg", "dano moral", base="turmas_recursais", paginas=1,
        data_publicacao_inicio="01/03/2012", data_publicacao_fim="31/05/2012",
    )
    _gravar("cjsg", "turmas_recursais_2012.html", pagina)
    paginas = _buscar(
        "cjsg", "dano moral", base="turmas_recursais_pje", paginas=2,
        data_publicacao_inicio="04/03/2024", data_publicacao_fim="04/03/2024",
    )
    for numero, pagina in enumerate(paginas, 1):
        _gravar("cjsg", f"turmas_recursais_pje_page_{numero:02d}.html", pagina)


def capture_sentencas() -> None:
    """As duas páginas de uma busca de sentenças, e a lista vazia."""
    paginas = _buscar("cjpg", "dano moral", data_publicacao_inicio="01/03/2023", data_publicacao_fim="30/06/2023")
    for numero, pagina in enumerate(paginas, 1):
        _gravar("cjpg", f"sentencas_page_{numero:02d}.html", pagina)
    [pagina] = _buscar("cjpg", "juscraper_probe_zero_hits_xyzqwe")
    _gravar("cjpg", "sentencas_vazia.html", pagina)


def capture_formulario() -> None:
    """O formulário das turmas recursais, reduzido, e os órgãos de Uberlândia nas sentenças."""
    scraper = jus.scraper("tjmg")
    formulario = scraper.session.get(f"{BASE}/decisaoTurmaRecursal.do", timeout=60)
    formulario.raise_for_status()
    relatores = re.search(rb'<select[^>]*name="codigoCompostoRelator".*?</select>', formulario.content, re.DOTALL)
    if relatores is None:
        raise RuntimeError("[tjmg/form_turmas_recursais] o formulário veio sem a lista de relatores")
    nomes = [nome.strip().decode("iso-8859-1") for nome in _OPCAO.findall(relatores.group(0))]
    repetido = next(nome for nome in nomes if nomes.count(nome) > 1)
    _gravar("cjsg", "form_turmas_recursais.html", _reduzir_opcoes(formulario.content, ("Uberlândia", repetido)))

    with respostas_da_sessao(scraper.session) as respostas:
        scraper.cjpg_download("dano moral", paginas=1, comarca="UBERLÂNDIA", orgao_julgador="1ª VARA CÍVEL")
    [varas] = [r.content for r in respostas if "obtemVaras" in r.url]
    _gravar("cjpg", "dwr_varas.txt", varas)


CAPTURAS: dict[str, Callable[[], None]] = {
    "textos": capture_textos,
    "turmas": capture_turmas,
    "sentencas": capture_sentencas,
    "formulario": capture_formulario,
}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for grupo in sys.argv[1:] or CAPTURAS:
        CAPTURAS[grupo]()
