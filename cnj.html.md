# CNJ: Justiça em Números

O Conselho Nacional de Justiça publica todo ano o relatório Justiça em Números e, com ele, a base de dados: uma linha por tribunal e ano, desde 2009, com mais de 1.300 indicadores (casos novos, pendentes, magistrados, servidores, despesa). É de onde sai o denominador de quase toda pesquisa com decisões: quantos processos o tribunal recebeu, quantos juízes ele tem.

```python
import juscraper as jus

cnj = jus.scraper("cnj")
df = cnj.listar_justica_em_numeros(ano=2025, ramo="Estadual", indicadores=["ch", "mag"])
```

|   ano | ramo     | tribunal   | nome_tribunal   | ch       |   mag | data_versao   | arquivo_versao          |
|-------|----------|------------|-----------------|----------|-------|---------------|-------------------------|
|  2025 | Estadual | TJAC       | TJ - Acre       | 8480,37  |    86 | 2026-06-23    | 2026-09-17-set-2026.zip |
|  2025 | Estadual | TJAL       | TJ - Alagoas    | 12960,59 |   170 | 2026-06-23    | 2026-09-17-set-2026.zip |
|  2025 | Estadual | TJAM       | TJ - Amazonas   | 14251,01 |   179 | 2026-06-23    | 2026-09-17-set-2026.zip |

Nesse exemplo, `ch` são os casos novos por 100 mil habitantes, e `mag`, os magistrados.

## Achar o indicador

Cada indicador tem uma sigla. `listar_indicadores` traz todas, com a descrição do CNJ:

```python
indicadores = cnj.listar_indicadores()
indicadores[indicadores["descricao"].str.contains("casos novos", case=False)]
```

Os filtros aceitam um valor ou uma lista, e o `ano`, também um `range`. O que não está na base levanta erro, com os nomes parecidos, em vez de voltar vazio. Sem `indicadores`, a tabela vem com todas as colunas.

## A cópia no computador

A primeira chamada baixa um arquivo de 4 MB para `~/.cache/juscraper/cnj` (outra pasta, com `jus.scraper("cnj", cache_path="dados/cnj")`). Em outra sessão, o juscraper só abre a página do CNJ para ver se o arquivo mudou e, se não mudou, usa a cópia. Com `atualizar=False`, ele lê a última cópia sem acessar o site. O arquivo é reconhecido pelo endereço: se o CNJ trocar o conteúdo sem mudar o endereço, apague a pasta para baixá-lo de novo.

## Antes de usar os números

- **A base é revista.** O CNJ corrige também os anos passados, e o mesmo indicador pode mudar de uma versão para outra. Cite a versão: `data_versao` é a data que o CNJ dá à base, e `arquivo_versao`, o arquivo de onde ela saiu. O CNJ também troca o arquivo sem mudar essa data: o de setembro de 2026 traz a base de 23/06/2026.
- **As somas ficam de fora.** O CNJ põe na mesma tabela uma linha com a soma de cada ramo (`TJ`, `TRF`, `TRT`, `TRE`, `TJM`, `JMU`), e somar a coluna contaria tudo duas vezes. Para trazê-las, use `totais=True` ou peça a sigla, como `tribunal="TJ"`.
- **Vazio não é zero.** O `nd` (não disponível) e o `n/a` do CNJ saem vazios. O infinito (`inf`) é uma divisão por zero feita pelo CNJ, como a carga de trabalho por magistrado onde não há magistrado.
- **O STM aparece em dois ramos.** Os números dele estão na linha do ramo `Superior`. A do ramo `Militar da União`, que existe desde 2020, só traz os dados de população e PIB.
- **Nem todo tribunal começa em 2009.** Em 2009 e 2010 só há os tribunais de justiça, os federais, os do trabalho, o STJ e o TST; os demais entram em 2011.

O arquivo do CNJ traz também uma tabela da Justiça Federal por seção judiciária, que o juscraper não lê. Todos os parâmetros estão na [referência](reference/cnj.html.md).
