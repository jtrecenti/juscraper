"""Paginação dos raspadores: contagem, seleção ``paginas``, conferência, teto e o laço comum.

O pacote se divide por assunto, e os raspadores importam daqui:

- :mod:`.contagem`: contagem de resultados e de páginas na resposta (HTML e JSON);
- :mod:`.selecao`: a seleção opaca :class:`Paginas` e os helpers que a leem;
- :mod:`.conferencia`: conferência de cada resposta antes da leitura;
- :mod:`.teto`: portais que só entregam os primeiros resultados de uma busca;
- :mod:`.laco`: :func:`baixar_paginas_pedidas`, o laço de páginas comum.
"""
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
from .laco import baixar_paginas_pedidas, levantar_coleta_parcial, mensagem_de_coleta_parcial
from .selecao import (
    Paginas,
    SelecaoBruta,
    descrever_paginas,
    maior_pagina,
    menor_pagina,
    pagina_pedida,
    paginas_no_intervalo,
    paginas_unicas,
    selecao_de_paginas,
)
from .teto import ContagemComTeto, avisar_contagem_no_teto, recusar_alem_do_teto

__all__ = [
    "AvisoVazio",
    "ConferenciaDePaginas",
    "Contagem",
    "ContagemComTeto",
    "PaginaEsperada",
    "Paginas",
    "RespostaJson",
    "SelecaoBruta",
    "avisar_contagem_no_teto",
    "baixar_paginas_pedidas",
    "contagem_json",
    "contagem_pelos_resultados",
    "descrever_paginas",
    "exigir_avanco_do_cursor",
    "exigir_pagina",
    "exigir_pagina_cheia",
    "extract_count_with_cascade",
    "itens_json",
    "levantar_coleta_parcial",
    "maior_pagina",
    "menor_pagina",
    "mensagem_de_coleta_parcial",
    "pagina_pedida",
    "paginas_declaradas_json",
    "paginas_no_intervalo",
    "paginas_unicas",
    "parse_page_number",
    "recusar_alem_do_teto",
    "resolve_total_pages",
    "selecao_de_paginas",
]
