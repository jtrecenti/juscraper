"""Paginação dos raspadores: contagem, seleção ``paginas``, conferência, teto e o laço comum.

O pacote se divide por assunto, e os raspadores importam daqui:

- :mod:`.contagem`: contagem de resultados e de páginas na resposta (HTML e JSON);
- :mod:`~juscraper.common.selecao`: a seleção opaca :class:`Paginas` e os helpers que a leem;
- :mod:`.chamada`: :class:`Chamada`, o método público e o tribunal que viajam juntos;
- :mod:`.conferencia`: conferência de cada resposta antes da leitura;
- :mod:`.teto`: portais que só entregam os primeiros resultados de uma busca;
- :mod:`.laco`: :func:`baixar_paginas_pedidas`, o laço de páginas comum;
- :mod:`.retomada`: a pasta de ``retomada=``, que grava cada página lida e retoma a coleta;
- :mod:`.cursor`: :class:`ColetaPorCursor`, as unidades das buscas por cursor, com e sem pasta.
"""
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
from .chamada import SEM_CHAMADA, Chamada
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
    ler_as_baixadas,
    levantar_coleta_parcial,
    mensagem_de_coleta_parcial,
    nota_das_paginas_nao_lidas,
    paginas_restantes,
)
from .retomada import (
    PastaDeRetomada,
    Retomada,
    baixar_com_retomada,
    e_pasta_de_retomada,
    recusar_diretorio_com_retomada,
    tabela_da_retomada,
    tabelas_da_retomada,
)
from .teto import recusar_alem_do_teto

__all__ = [
    "SEM_CHAMADA",
    "AvisoVazio",
    "Chamada",
    "ColetaPorCursor",
    "ConferenciaDePaginas",
    "Contagem",
    "ImpressaoNaIdentidade",
    "PaginaEsperada",
    "Paginas",
    "PastaDeRetomada",
    "RespostaJson",
    "Retomada",
    "SelecaoBruta",
    "baixar_com_retomada",
    "baixar_paginas_pedidas",
    "coleta_completa",
    "contagem_json",
    "contagem_pelos_resultados",
    "descrever_paginas",
    "e_pasta_de_retomada",
    "exigir_avanco_do_cursor",
    "exigir_pagina",
    "exigir_pagina_cheia",
    "extract_count_with_cascade",
    "identidade_da_busca",
    "identificar_selecao",
    "impressao_dos_itens",
    "itens_json",
    "ler_as_baixadas",
    "levantar_coleta_parcial",
    "maior_pagina",
    "menor_pagina",
    "mensagem_de_coleta_parcial",
    "nota_das_paginas_nao_lidas",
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
