"""Paginação dos raspadores: contagem, seleção ``paginas``, conferência, teto, o laço comum e a retomada.

O pacote se divide por assunto, e os raspadores importam daqui:

- :mod:`.contagem`: contagem de resultados e de páginas na resposta (HTML e JSON);
- :mod:`~juscraper.common.selecao`: a seleção opaca :class:`Paginas` e os helpers que a leem;
- :mod:`.conferencia`: conferência de cada resposta antes da leitura;
- :mod:`.laco`: :func:`baixar_paginas_pedidas`, o laço de páginas comum, e o teto de páginas do portal;
- :mod:`.parcial`: o ``ColetaParcialError`` da coleta em memória, com as páginas baixadas antes da falha;
- :mod:`.repasse`: as passadas extras pelas páginas do portal sem ordem estável;
- :mod:`.retomada`: :class:`Retomada`, que grava cada unidade lida na pasta de ``retomada=`` e retoma a coleta,
  e :class:`Chamada`, o método público e o tribunal que viajam juntos;
- :mod:`.pasta`: a pasta em disco (trava, banco SQLite) e a leitura do que ela guarda;
- :mod:`.cursor`: :class:`ColetaPorCursor`, as unidades das buscas por cursor, com e sem pasta.
"""
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...common.identidade import ImpressaoNaIdentidade, identidade_da_busca, impressao_dos_itens
    from ...common.selecao import (
        Paginas,
        SelecaoBruta,
        descrever_paginas,
        identificar_selecao,
        maior_pagina,
        menor_pagina,
        pagina_pedida,
        paginas_no_intervalo,
        paginas_unicas,
        selecao_de_paginas,
    )
    from ._chamada import SEM_CHAMADA, Chamada, PastaDeRetomada
    from .conferencia import ConferenciaDePaginas, PaginaEsperada, exigir_avanco_do_cursor, exigir_pagina
    from .contagem import (
        AvisoVazio,
        Contagem,
        RespostaJson,
        contagem_json,
        contagem_pelos_resultados,
        exigir_pagina_cheia,
        extract_count_with_cascade,
        itens_json,
        paginas_declaradas_json,
        parse_page_number,
        resolve_total_pages,
    )
    from .cursor import ColetaPorCursor
    from .laco import (
        baixar_paginas_pedidas,
        coleta_completa,
        coleta_completa_ate_o_fim,
        paginas_restantes,
        recusar_alem_do_teto,
    )
    from .parcial import levantar_coleta_parcial, mensagem_de_coleta_parcial
    from .pasta import (
        anotacao_da_pasta,
        e_pasta_de_retomada,
        fins_abertos_da_pasta,
        metodo_da_pasta,
        tabela_da_retomada,
        tabelas_da_retomada,
    )
    from .retomada import (
        OpcoesDaPasta,
        Retomada,
        baixar_com_retomada,
        recusar_diretorio_com_retomada,
    )
    from .sequencia import baixar_em_sequencia
else:
    _EXPORTS: dict[str, str] = {
        "ImpressaoNaIdentidade": "juscraper.common.identidade",
        "identidade_da_busca": "juscraper.common.identidade",
        "impressao_dos_itens": "juscraper.common.identidade",
        "Paginas": "juscraper.common.selecao",
        "SelecaoBruta": "juscraper.common.selecao",
        "descrever_paginas": "juscraper.common.selecao",
        "identificar_selecao": "juscraper.common.selecao",
        "maior_pagina": "juscraper.common.selecao",
        "menor_pagina": "juscraper.common.selecao",
        "pagina_pedida": "juscraper.common.selecao",
        "paginas_no_intervalo": "juscraper.common.selecao",
        "paginas_unicas": "juscraper.common.selecao",
        "selecao_de_paginas": "juscraper.common.selecao",
        "ConferenciaDePaginas": "juscraper.utils.pagination.conferencia",
        "PaginaEsperada": "juscraper.utils.pagination.conferencia",
        "exigir_avanco_do_cursor": "juscraper.utils.pagination.conferencia",
        "exigir_pagina": "juscraper.utils.pagination.conferencia",
        "AvisoVazio": "juscraper.utils.pagination.contagem",
        "Contagem": "juscraper.utils.pagination.contagem",
        "RespostaJson": "juscraper.utils.pagination.contagem",
        "contagem_json": "juscraper.utils.pagination.contagem",
        "contagem_pelos_resultados": "juscraper.utils.pagination.contagem",
        "exigir_pagina_cheia": "juscraper.utils.pagination.contagem",
        "extract_count_with_cascade": "juscraper.utils.pagination.contagem",
        "itens_json": "juscraper.utils.pagination.contagem",
        "paginas_declaradas_json": "juscraper.utils.pagination.contagem",
        "parse_page_number": "juscraper.utils.pagination.contagem",
        "resolve_total_pages": "juscraper.utils.pagination.contagem",
        "ColetaPorCursor": "juscraper.utils.pagination.cursor",
        "baixar_paginas_pedidas": "juscraper.utils.pagination.laco",
        "coleta_completa": "juscraper.utils.pagination.laco",
        "coleta_completa_ate_o_fim": "juscraper.utils.pagination.laco",
        "paginas_restantes": "juscraper.utils.pagination.laco",
        "recusar_alem_do_teto": "juscraper.utils.pagination.laco",
        "levantar_coleta_parcial": "juscraper.utils.pagination.parcial",
        "mensagem_de_coleta_parcial": "juscraper.utils.pagination.parcial",
        "PastaDeRetomada": "juscraper.utils.pagination._chamada",
        "anotacao_da_pasta": "juscraper.utils.pagination.pasta",
        "e_pasta_de_retomada": "juscraper.utils.pagination.pasta",
        "fins_abertos_da_pasta": "juscraper.utils.pagination.pasta",
        "metodo_da_pasta": "juscraper.utils.pagination.pasta",
        "tabela_da_retomada": "juscraper.utils.pagination.pasta",
        "tabelas_da_retomada": "juscraper.utils.pagination.pasta",
        "SEM_CHAMADA": "juscraper.utils.pagination._chamada",
        "Chamada": "juscraper.utils.pagination._chamada",
        "OpcoesDaPasta": "juscraper.utils.pagination.retomada",
        "Retomada": "juscraper.utils.pagination.retomada",
        "baixar_com_retomada": "juscraper.utils.pagination.retomada",
        "recusar_diretorio_com_retomada": "juscraper.utils.pagination.retomada",
        "baixar_em_sequencia": "juscraper.utils.pagination.sequencia",
    }

    def __getattr__(nome: str) -> object:
        """Carrega cada submódulo de paginação só quando um símbolo dele é lido."""
        modulo = _EXPORTS.get(nome)
        if modulo is None:
            raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")
        valor = getattr(import_module(modulo), nome)
        globals()[nome] = valor
        return valor


def __dir__() -> list[str]:
    """Lista os símbolos públicos do pacote antes do primeiro acesso."""
    return sorted({*globals(), *__all__})


__all__ = [
    "SEM_CHAMADA",
    "AvisoVazio",
    "Chamada",
    "ColetaPorCursor",
    "ConferenciaDePaginas",
    "Contagem",
    "ImpressaoNaIdentidade",
    "OpcoesDaPasta",
    "PaginaEsperada",
    "Paginas",
    "PastaDeRetomada",
    "RespostaJson",
    "Retomada",
    "SelecaoBruta",
    "anotacao_da_pasta",
    "baixar_com_retomada",
    "baixar_em_sequencia",
    "baixar_paginas_pedidas",
    "coleta_completa",
    "coleta_completa_ate_o_fim",
    "contagem_json",
    "contagem_pelos_resultados",
    "descrever_paginas",
    "e_pasta_de_retomada",
    "exigir_avanco_do_cursor",
    "exigir_pagina",
    "exigir_pagina_cheia",
    "extract_count_with_cascade",
    "fins_abertos_da_pasta",
    "identidade_da_busca",
    "identificar_selecao",
    "impressao_dos_itens",
    "itens_json",
    "levantar_coleta_parcial",
    "maior_pagina",
    "menor_pagina",
    "mensagem_de_coleta_parcial",
    "metodo_da_pasta",
    "pagina_pedida",
    "paginas_declaradas_json",
    "paginas_no_intervalo",
    "paginas_restantes",
    "paginas_unicas",
    "parse_page_number",
    "recusar_alem_do_teto",
    "recusar_diretorio_com_retomada",
    "resolve_total_pages",
    "selecao_de_paginas",
    "tabela_da_retomada",
    "tabelas_da_retomada",
]
