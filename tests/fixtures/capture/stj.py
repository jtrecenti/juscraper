"""Captura os samples do STJ: o catálogo e os espelhos da Segunda Seção, e o inteiro teor de um acórdão.

Da raiz do repositório::

    python -m tests.fixtures.capture.stj <pasta do cache>

A pasta é o ``cache_path`` do raspador: a primeira captura baixa os 16 MB da
Segunda Seção para ela, e a seguinte só o que mudou. São mais dois pedidos do
catálogo e dois de inteiro teor.

Os samples são recortes: do catálogo ficam os arquivos usados e o dicionário de
dados; de cada arquivo, os espelhos escolhidos, com os textos encurtados. Do
``.zip`` do histórico sai ``historico.json``, com os espelhos de vários JSON
dele. ``sem_lancamentos.json`` vai como o tribunal o publicou, com a chave a mais.
"""
import json
import logging
import sys

from juscraper.courts.stj.catalogo import CATALOGO_URL
from juscraper.courts.stj.client import STJScraper
from juscraper.courts.stj.indice import _espelhos, _meses
from juscraper.courts.stj.inteiro_teor import INTEIRO_TEOR_URL

from ._util import dump, dump_juntos, samples_dir_for, truncar_campos

logger = logging.getLogger(__name__)

# O nome do arquivo no portal, o do sample e os espelhos que ficam.
_RECORTES = {
    "20220508.zip": ("historico.json", [
        "000370972",  # DJ e REPDJ, com o mesmo acórdão publicado duas vezes
        "000376825",  # classe com fim de linha
        "000068881",  # tema e tese de repetitivo, e publicação em revista
        "000813190",  # também no arquivo de maio de 2022, com menos campos preenchidos
    ]),
    "20220531.json": ("mes_repetido.json", ["000813190"]),
    "20221130.json": ("mes.json", ["000831352"]),
    "20261130.json": ("mes_com_campos_novos.json", ["1519665"]),  # numeroDocumento e classePadronizada
}
_SEM_LANCAMENTOS = "20240229.json"
_LIMITES = dict.fromkeys(
    ("ementa", "decisao", "jurisprudenciaCitada", "notas", "informacoesComplementares", "termosAuxiliares"), 400
)


def _recortar(espelhos: list[dict], ids: list[str]) -> bytes:
    escolhidos = {espelho["id"]: espelho for espelho in espelhos if espelho["id"] in ids}
    for espelho in escolhidos.values():
        truncar_campos(espelho, _LIMITES)
        for lista in ("referenciasLegislativas", "acordaosSimilares"):
            espelho[lista] = espelho[lista][:2]
    return json.dumps([escolhidos[id_] for id_ in ids], ensure_ascii=False, indent=1).encode("utf-8")


def _capturar_espelhos(stj: STJScraper) -> None:
    stj.atualizar_espelhos("Segunda Seção")
    catalogo = stj.session.get(
        CATALOGO_URL, params={"id": "espelhos-de-acordaos-segunda-secao"}, timeout=60
    ).json()
    usados = (*_RECORTES, _SEM_LANCAMENTOS)
    recursos = [
        recurso for recurso in catalogo["result"]["resources"]
        if recurso["url"].endswith((*usados, ".csv"))
    ]
    catalogo["result"]["resources"] = recursos
    samples = {"catalogo.json": json.dumps(catalogo, ensure_ascii=False, indent=1).encode("utf-8")}
    for recurso in recursos:
        nome, extensao = recurso["url"].rsplit("/", 1)[1].rsplit(".", 1)
        if extensao == "csv":
            continue
        caminho = stj.cache_path / "segunda-secao" / f"{nome}_{recurso['id'][:8]}.{extensao}"
        if f"{nome}.{extensao}" == _SEM_LANCAMENTOS:
            samples["sem_lancamentos.json"] = caminho.read_bytes()
            continue
        sample, ids = _RECORTES[f"{nome}.{extensao}"]
        samples[sample] = _recortar([e for _, mes in _meses(caminho) for e in _espelhos(mes) or []], ids)
    dump_juntos(samples_dir_for("stj", "listar_decisoes"), samples)


def _capturar_inteiro_teor(stj: STJScraper) -> None:
    pasta = samples_dir_for("stj", "inteiro_teor")
    for sample, data in (("acordao.pdf", "12/11/2020"), ("nao_encontrado.txt", "13/11/2020")):
        with stj.intervalo_entre_pedidos.pedido(stj.sleep_time):
            resposta = stj.session.get(
                INTEIRO_TEOR_URL, params={"num_registro": "201902820898", "dt_publicacao": data}, timeout=180
            )
        dump(pasta / sample, resposta.content)
        logger.info("[stj] wrote inteiro_teor/%s (HTTP %s)", sample, resposta.status_code)


def main() -> None:
    """Baixa os espelhos para a pasta dada e grava os recortes."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    stj = STJScraper(cache_path=sys.argv[1])
    _capturar_espelhos(stj)
    _capturar_inteiro_teor(stj)


if __name__ == "__main__":
    main()
