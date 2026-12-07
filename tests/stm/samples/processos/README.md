# Samples da busca de processos do STM

Respostas cruas da aba "Processos" do portal (`consulta.php?search_filter_option=feitos`),
gravadas em 06/12/2026 por `python -m tests.fixtures.capture.stm`, de um IP residencial no Brasil.
Cada página traz até 200 processos (`rows=200`; o portal corta em 200 mesmo pedindo mais).

| Arquivo | Busca |
| --- | --- |
| `results_normal_page_01.html` | `q=*`, `fq_orgao=1ª AUDITORIA(AER) DA 1ª CJM`, `fq_meio=FÍSICO`, `start=0` (214 processos em papel, com feitos relacionados e a qualificação das partes) |
| `results_normal_page_02.html` | a mesma busca, `start=200` (14 processos) |
| `single_page.html` | `q=*`, `fq_orgao=CARTÓRIO DO JUÍZO DAS GARANTIAS NA AUDITORIA DA 4ª CJM` (8 processos eletrônicos, com assuntos, representantes e o link do eproc) |
| `por_numero.html` | `0000002-80.2014.7.10.0010` (o mesmo número em três classes e dois órgãos) |
| `stm_relator.html` | `7000374-06.2020.7.00.0000` (processo do STM, com relator) |
| `no_results.html` | `9999999-99.9999.9.99.9999`: o portal mostra "Nenhum documento encontrado" |
| `mojibake.html` | `0000101-87.2014.7.02.0102` (partes gravadas na origem como windows-1252: `1Âº SGT`, `ROGÃ©RIO`, `FLÃ¡VIA`) |
| `mojibake_c1.html` | `0000054-45.2016.7.02.0102` (mojibake cujo segundo byte é um controle C1 cru: `GALVÃ\x83O`) |
| `controles_c1.html` | `0000053-73.2010.7.01.0401` (aspas do windows-1252 como controles C1 soltos, fora de um par de mojibake: `ALÍNEA \x93E\x94` na decisão; gravado em 07/12/2026) |
