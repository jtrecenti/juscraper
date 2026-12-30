"""O que os portais de jurisprudência do eproc têm em comum.

- :mod:`.enderecos`: os endereços das páginas, das listas e do inteiro teor (todos);
- :mod:`.busca`: as páginas da busca, repassadas e divididas por data (TJSC, TRF2 e TRF4);
- :mod:`.parse`: a leitura de um resultado, pelos rótulos (TJSC, TRF2 e TRF4);
- :mod:`.inteiro_teor`: o inteiro teor (TJSC, TJSP, TRF2 e TRF4);
- :mod:`.trf` e os módulos ``trf_*``: o formulário da Justiça Federal, o mesmo no TRF2 e no TRF4.

O eproc do TJSP lê só a primeira página de cada busca, recortada pelas facetas, e usa daqui só o inteiro teor
e o endereço dele.
"""
