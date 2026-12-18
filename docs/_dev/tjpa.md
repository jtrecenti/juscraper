# TJPA

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

O `cjsg` do TJPA lê o BFF do portal (`/bff/api/decisoes/buscar`, `courts/tjpa/download.py`). O catálogo dos filtros, com os valores e as contagens, está em `GET /bff/api/decisoes/filtros`: origens, tipos, órgãos colegiados, classes, assuntos e relatores por origem.

## Condutas do índice que o raspador trata

Medidas ao vivo em 18/12/2026, com o caso para o leitor em `docs/condutas-dos-sistemas.qmd`. Os testes `test_conduta_*` de `tests/tjpa/test_tjpa_cjsg.py` (integração) são sentinelas: chamam o BFF com o corpo cru e falham no dia em que o portal mudar, para que o aviso ou o erro saia junto.

- **Data ausente vira 01/01/1970.** O índice grava a data que falta como a época Unix; a resposta traz `"1970-01-01"` ou `null`, mas o filtro conta a decisão em 01/01/1970.
  - **Julgamento das monocráticas.** As decisões monocráticas têm `datajulgamento` real até 2021; desde 2022, quase todas estão em 01/01/1970. Sem termo, no tribunal: 9.071 em 2018, 2.681 em 2020, 403 em 2021, 36 em 2022 e nenhuma de 2023 em diante. Nas turmas recursais, 2.776 das 2.861 monocráticas com "dano moral" estão em 01/01/1970. O validador `_avisa_dos_filtros_de_data` de `InputCJSGTJPA` levanta `ValidationError` antes do pedido quando o `tipo` pede só monocráticas e `data_julgamento_inicio` é de 2023 em diante (`MONOCRATICAS_SEM_DATA_DE_JULGAMENTO`), e emite `FiltroDeDataIncompletoWarning` nas outras buscas com `data_julgamento_*` e monocráticas no `tipo`. Os acórdãos têm a data.
  - **Publicação.** `datapublicacao` falta na maior parte das decisões. Nos acórdãos do tribunal com "dano moral", aparece de fevereiro a agosto de 2026 (de 41 a 1.203 por mês, contra 1.259 a 2.602 julgados) e quase nunca fora disso (0 em outubro de 2025, com 1.310 julgados); nas monocráticas, de meados de 2025 a outubro de 2026; nas turmas recursais, quase nunca. Toda busca com `data_publicacao_*` emite `FiltroDeDataIncompletoWarning`.
  - **A data que existe.** `datadocumento` vem preenchida em todas as decisões vistas, também nas que estão em 01/01/1970, e o parser a entrega em `data_documento`. O BFF não a filtra: `dataDocumentoInicio`/`dataDocumentoFim` no corpo são ignorados (o total não muda), e o front só usa esses nomes no cadastro de escopos, fora da busca. Por isso o aviso manda buscar sem data e filtrar essa coluna; o juscraper não filtra por ela no cliente.
  - **Divisão por data.** O `auto_chunk` começa no ano 1 (`PISO_DATA_JULGAMENTO`) e por isso alcança o dia 01/01/1970, que sozinho passa do teto de 10.000 e vem com o aviso de dia cortado.
- **Valores de `tipo` e `origem`.** O BFF ignora maiúsculas, mas não acentos: `"decisao monocratica"` e `"acordao"` dão 0 resultados, `"Decisão Monocrática"` traz o mesmo que `"decisão monocrática"`, e `"turmas recursais"` (o nome cortado) dá 0. O schema (`TIPOS`, `ORIGENS`) escreve o valor como o catálogo e levanta `ValidationError` com valor fora dele, também com o sem acento (o default que a docstring indicava), cuja mensagem dá o valor com acento. Sem ciclo de deprecação, como no TJPI (#1137): a 0.7.0 ainda não saiu.
