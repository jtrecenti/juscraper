"""Os filtros do eproc do TJSP pelo nome: do que quem usa escreve ao valor da faceta do portal.

O portal não tem a lista dos assuntos no formulário, só nas facetas de cada
resposta: o valor e quantas decisões da busca o têm. Por isso o nome é
procurado nas facetas da própria busca, sem os filtros, num pedido a mais, e o
que não está nelas levanta ``ValueError`` antes da coleta, em vez de virar uma
busca vazia que parece resposta.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from importlib import import_module
from typing import TYPE_CHECKING

from ....common.avisos import listar_com_resto
from ....common.opcoes import Opcao, Opcoes
from ....core.tabelas import tabela
from ....utils.facetas import PortalDaBusca, conferir_pedaco
from .busca import URL, FiltroDeFacetas
from .parse import TRIBUNAL, Endpoint, PaginaDoEproc, PaginaDoEprocInesperadaError

if TYPE_CHECKING:
    import pandas as pd
    from pydantic import BaseModel

ROTULO_DO_CAMPO = {
    "des_orgao": "órgão julgador",
    "classe_processo_facet": "classe",
    "assunto_principal": "assunto",
    "relator": "relator",
}


def rotulo_dos_filtros(filtros: Iterable[tuple[str, Sequence[str]]]) -> str:
    """Os filtros de faceta como as mensagens os chamam: ``"assunto 'Seguro' e mais 2, classe 'Usucapião'"``."""
    return ", ".join(
        f"{ROTULO_DO_CAMPO.get(campo, campo)} {listar_com_resto([repr(valores[0])], len(valores))}"
        for campo, valores in filtros
    )


def nomes_pedidos(endpoint: Endpoint, entrada: BaseModel) -> dict[str, list[str]]:
    """Os filtros do eproc que ``entrada`` traz: filtro público -> nomes, como quem usa os escreveu."""
    campos: Mapping[Endpoint, Mapping[str, str]] = import_module(
        "juscraper.courts.tjsp.eproc.schemas"
    ).CAMPOS_DOS_FILTROS
    pedidos = {filtro: getattr(entrada, filtro) for filtro in campos[endpoint]}
    return {filtro: nomes for filtro, nomes in pedidos.items() if nomes}


def resolver_filtro(endpoint: Endpoint, pedidos: Mapping[str, list[str]], pagina: PaginaDoEproc) -> FiltroDeFacetas:
    """Leva os nomes de ``pedidos`` aos valores das facetas de ``pagina``, a busca sem os filtros.

    A busca sem nenhuma decisão não tem facetas, e com o filtro continua
    vazia: os nomes vão como vieram.

    Raises:
        ValueError: Nome fora da faceta, com os mais parecidos.
        PaginaDoEprocInesperadaError: A página traz decisões, mas não a faceta.
    """
    campos: Mapping[str, str] = import_module("juscraper.courts.tjsp.eproc.schemas").CAMPOS_DOS_FILTROS[endpoint]
    if pagina.total == 0:
        return FiltroDeFacetas({campos[filtro]: tuple(nomes) for filtro, nomes in pedidos.items()})
    valores: dict[str, tuple[str, ...]] = {}
    somas: list[int] = []
    for filtro, nomes in pedidos.items():
        contagens = pagina.facetas.get(campos[filtro])
        if not contagens:
            raise PaginaDoEprocInesperadaError(
                f"{TRIBUNAL} eproc: a busca tem {pagina.total} decisões, e a página veio sem a lista de "
                f"{ROTULO_DO_CAMPO[campos[filtro]]}, em que {filtro} é conferido.",
                tribunal=TRIBUNAL, etapa="facetas", pagina=1, url=URL,
            )
        opcoes = Opcoes(
            [Opcao(valor, valor) for valor in contagens],
            rotulo=f"{TRIBUNAL} eproc",
            filtro=filtro,
            onde="nas facetas desta busca",
            dica="A lista traz só o que tem alguma decisão com o mesmo termo, período e tipo; veja-a, com as "
            f'contagens, em listar_facetas_eproc(grau="{1 if endpoint == "cjpg" else 2}").',
        )
        escolhidos = opcoes.valores(nomes)
        valores[campos[filtro]] = tuple(escolhidos)
        somas.append(sum(contagens[valor] for valor in escolhidos))
    return FiltroDeFacetas(valores, min(somas))


_ENTRARAM_ENTRE_OS_PEDIDOS = 2
"""Decisões a mais que o contado que ainda se atribuem ao índice, que recebe outras entre os dois pedidos."""


def conferir_filtro(filtro: FiltroDeFacetas, total: int) -> None:
    """Levanta se a busca filtrada trouxe mais do que as facetas contaram, ou nada: o portal não aplicou o filtro.

    O zero só conta com um campo filtrado: com dois, pode não haver decisão
    que tenha os dois, e por isso o esperado é um máximo.
    """
    if filtro.esperado is None or (total == 0 and len(filtro.valores) > 1):
        return
    conferir_pedaco(
        rotulo_dos_filtros(filtro.valores.items()), filtro.esperado, total,
        PortalDaBusca(f"{TRIBUNAL} eproc", "decisões", URL), teto=filtro.esperado + _ENTRARAM_ENTRE_OS_PEDIDOS + 1,
    )


def tabela_das_facetas(endpoint: Endpoint, pagina: PaginaDoEproc) -> pd.DataFrame:
    """Uma linha por valor de faceta de ``pagina``: o filtro público que o recebe, o valor e quantas decisões."""
    campos: Mapping[str, str] = import_module("juscraper.courts.tjsp.eproc.schemas").CAMPOS_DOS_FILTROS[endpoint]
    linhas = [
        {"filtro": filtro, "valor": valor, "n": n}
        for filtro, campo in campos.items()
        for valor, n in pagina.facetas.get(campo, {}).items()
    ]
    return tabela(linhas, ["filtro", "valor", "n"])
