"""Captura os samples dos dados abertos do STF (Corte Aberta): o catálogo e duas tabelas, em recorte.

Da raiz do repositório::

    python -m tests.fixtures.capture.stf_corteaberta <pasta do cache>

A pasta é o ``cache_path`` do raspador: a primeira captura baixa as duas
tabelas inteiras (85 MB, 8 pedidos) para ela, e a seguinte só a que mudou.

Do script do painel (``qliksense.js``) fica a configuração, com o endereço das
tabelas. De cada tabela ficam as linhas escolhidas, com os textos encurtados
(``<tabela>.csv``), e o que o Qlik diz dela (``<tabela>.json``), com o número
de linhas do recorte. Os nomes são os que o próprio STF publicou.
"""
import csv
import io
import json
import logging
import re
import sys
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import requests

from juscraper.courts.stf import corte_aberta
from juscraper.courts.stf._qlik import Descricao
from juscraper.courts.stf.client import STFScraper
from juscraper.utils.cache_de_arquivos import CacheDeArquivos

from ._util import dump, encurtar, samples_dir_for

logger = logging.getLogger(__name__)

# A coluna e o valor da primeira linha que os tem: a linha comum, a sem dado e a com a hora ou o texto de várias linhas.
_LINHAS = {
    "repercussao_geral_temas": [
        ("Número tema", r"1511"), ("Relator atual", r"-"), ("Data Revogação Suspensão Nacional", r"\d.*"),
    ],
    "decisoes_2026": [("Data baixa", r"\d.*"), ("Data baixa", r"\*NI\*"), ("Indicador colegiado", "MONOCRÁTICA")],
}


def _recortar(caminho: Path, escolhas: list[tuple[str, str]]) -> tuple[bytes, int]:
    with caminho.open(encoding="utf-8", newline="") as arquivo:
        titulos, *linhas = csv.reader(arquivo)
    posicoes = {
        next(n for n, linha in enumerate(linhas) if re.fullmatch(valor, linha[titulos.index(coluna)]))
        for coluna, valor in escolhas
    }
    destino = io.StringIO()
    escritor = csv.writer(destino, lineterminator="\r\n")
    escritor.writerow(titulos)
    escritor.writerows([encurtar(celula, 200) for celula in linhas[posicao]] for posicao in sorted(posicoes))
    return destino.getvalue().encode(), len(posicoes)


def main(pasta: str) -> None:
    """Captura o catálogo e as duas tabelas."""
    destino = samples_dir_for("stf", "listar_dados_abertos")
    stf = STFScraper(cache_path=pasta)
    ler = corte_aberta.ler_catalogo

    def guardar(resposta: requests.Response) -> list:
        inicio = resposta.text.index("\tconst CONFIGURACAO_MASHUP")
        dump(destino / "qliksense.js", resposta.text[inicio : resposta.text.index("\n\t};", inicio) + 4].encode())
        return ler(resposta)

    with patch.object(corte_aberta, "ler_catalogo", guardar):
        for tabela, escolhas in _LINHAS.items():
            stf.listar_dados_abertos(tabela)
            cache = CacheDeArquivos(Path(pasta) / "dados_abertos" / tabela)
            if (descricao := corte_aberta.ler_descricao(cache)) is None:
                raise FileNotFoundError(cache.pasta)
            corpo, linhas = _recortar(cache.pasta / "tabela.csv", escolhas)
            logger.info("[stf] %s: %d de %d linhas", tabela, linhas, descricao.linhas)
            dump(destino / f"{tabela}.csv", corpo)
            recorte = Descricao(descricao.versao, linhas, descricao.tipos)
            dump(destino / f"{tabela}.json", json.dumps(asdict(recorte), ensure_ascii=False, indent=1).encode())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main(sys.argv[1])
