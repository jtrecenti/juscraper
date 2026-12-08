# Samples das movimentações do STM

Respostas cruas do modal `modal_feitos.php?search_filter_option=feitos&doc_type=movimentacoes&uuid=<id_processo>`,
gravadas por `python -m tests.fixtures.capture.stm` em 06/12/2026.

| Arquivo | id_processo | O que cobre |
| --- | --- | --- |
| `com_documento.html` | `a7fc40acdc77117f9b4b94aad657d928` | 47 movimentações; duas com o link do documento e sem complemento |
| `complemento_e_documento.html` | `6311bbae5cc48a9c47d54d1cd860e405` | 48 movimentações; complemento com `<br/>` seguido do link do documento |
| `sinais_soltos.html` | `d8927820fa9da84109420f51ae00df41` | 62 movimentações; complemento com `<<MPM>>`, que um parser de HTML tomaria por tag |
| `da_busca_de_processos.html` | `f4e3311f31de48c957f56553e2899029` | 50 movimentações do processo `5/93` de `processos/results_normal_page_02.html` |
| `vazio.html` | `711353f21c4f5720aa2e6e192358e9e8` | resposta vazia (HTTP 200 sem corpo), que veio vazia nas duas rodadas da coleta de 05/12/2026 |
| `mojibake.html` | `4f10fc44959c2538eb047cd5e78f085a` | 20 movimentações com mojibake em uma camada (`OfÃ\xadcio`) e em duas (`DecisÃ\x83Â£o`), escritos aqui com o `\x..` no lugar do caractere invisível |
| `controles_c1.html` | `97c7a02d8f659688f60d4955e9b12f8d` | 27 movimentações do processo de `processos/controles_c1.html`, com aspas do windows-1252 como controles C1 soltos (`alínea \x93e\x94`); gravado em 07/12/2026 |
