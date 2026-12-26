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
    PastaDeRetomada,
    anotacao_da_pasta,
    e_pasta_de_retomada,
    fins_abertos_da_pasta,
    metodo_da_pasta,
    tabela_da_retomada,
    tabelas_da_retomada,
)
from .retomada import (
    SEM_CHAMADA,
    Chamada,
    ExtrasDaUnidade,
    OpcoesDaPasta,
    Retomada,
    baixar_com_retomada,
    recusar_diretorio_com_retomada,
)
from .sequencia import baixar_em_sequencia

__all__ = [
    "SEM_CHAMADA",
    "AvisoVazio",
    "Chamada",
    "ColetaPorCursor",
    "ConferenciaDePaginas",
    "Contagem",
    "ExtrasDaUnidade",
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
