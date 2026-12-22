# STM: Superior Tribunal Militar

O que o juscraper coleta do STM: jurisprudência (acórdãos), inteiro teor de uma decisão, inteiros teores, documentos das sessões, processos, sessões de julgamento, movimentações e pautas de julgamento. Tudo direto no Python, sem abrir o site e copiar resultado por resultado. Comece criando o raspador:

```python
import juscraper as jus

stm = jus.scraper("stm")
```

## O que dá para coletar

Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver todos os parâmetros dele na referência.

``

| Método                                                                                                                                | O que faz                                                                                          |
|---------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| [`cjsg`](../reference/stm.html.md#juscraper.courts.stm.client.STMScraper.cjsg)                                     | Busca jurisprudência do STM.                                                                       |
| [`baixar_inteiro_teor`](../reference/stm.html.md#juscraper.courts.stm.client.STMScraper.baixar_inteiro_teor)       | Baixa o PDF do inteiro teor de um acórdão do STM, como o tribunal o publica.                       |
| [`baixar_inteiros_teores`](../reference/stm.html.md#juscraper.courts.stm.client.STMScraper.baixar_inteiros_teores) | Baixa o PDF do inteiro teor de cada linha do cjsg; ver `baixar_inteiro_teor`.                      |
| [`baixar_modais`](../reference/stm.html.md#juscraper.courts.stm.client.STMScraper.baixar_modais)                   | Baixa os modais de cada acórdão: referência legislativa, notas e indexação (tesauro).              |
| [`listar_processos`](../reference/stm.html.md#juscraper.courts.stm.client.STMScraper.listar_processos)             | Lista processos do STM e das Auditorias da Justiça Militar da União, na aba “Processos” do portal. |
| [`listar_sessoes`](../reference/stm.html.md#juscraper.courts.stm.client.STMScraper.listar_sessoes)                 | Sessões de julgamento do STM no eproc de 2º grau, da mais antiga para a mais recente.              |
| [`movimentacoes`](../reference/stm.html.md#juscraper.courts.stm.client.STMScraper.movimentacoes)                   | Movimentações dos processos em papel do STM e das Auditorias, uma consulta por processo.           |
| [`pautas`](../reference/stm.html.md#juscraper.courts.stm.client.STMScraper.pautas)                                 | Processos pautados nas sessões de julgamento do STM, no eproc de 2º grau.                          |

## O site que o juscraper consulta

Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. A diferença é que o resultado já chega organizado numa tabela, pronto para analisar.

### `cjsg`: Jurisprudência (acórdãos)

![Aba de jurisprudência do portal do STM, com a busca e a lista de acórdãos que o método cjsg percorre e organiza numa tabela](_static/prints/stm-cjsg.jpg)
```rst
Aba de jurisprudência do portal do STM, com a busca e a lista de acórdãos que o método cjsg percorre e organiza numa tabela. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stm.jus.br/consulta.php?search_filter_option=jurisprudencia)
```

### `baixar_inteiro_teor`: Inteiro teor de uma decisão

![Busca de jurisprudência do STM: cada acórdão encontrado tem um inteiro teor, que o método baixar_inteiro_teor baixa em PDF](_static/prints/stm-cjsg.jpg)
```rst
Busca de jurisprudência do STM: cada acórdão encontrado tem um inteiro teor, que o método baixar_inteiro_teor baixa em PDF. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stm.jus.br/consulta.php?search_filter_option=jurisprudencia)
```

### `baixar_inteiros_teores`: Inteiros teores

![Busca de jurisprudência do STM: o método baixar_inteiros_teores baixa o inteiro teor de vários acórdãos de uma vez](_static/prints/stm-cjsg.jpg)
```rst
Busca de jurisprudência do STM: o método baixar_inteiros_teores baixa o inteiro teor de vários acórdãos de uma vez. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stm.jus.br/consulta.php?search_filter_option=jurisprudencia)
```

### `baixar_modais`: Documentos das sessões

![Busca de jurisprudência do STM: as janelas de cada acórdão (referência legislativa, notas e indexação) são lidas pelo método baixar_modais](_static/prints/stm-cjsg.jpg)
```rst
Busca de jurisprudência do STM: as janelas de cada acórdão (referência legislativa, notas e indexação) são lidas pelo método baixar_modais. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stm.jus.br/consulta.php?search_filter_option=jurisprudencia)
```

### `listar_processos`: Processos

![Aba de processos do portal do STM, que o método listar_processos consulta por você](_static/prints/stm-listar_processos.jpg)
```rst
Aba de processos do portal do STM, que o método listar_processos consulta por você. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stm.jus.br/)
```

### `listar_sessoes`: Sessões de julgamento

![Consulta pública de sessões de julgamento do STM (eproc), que o método listar_sessoes percorre por você](_static/prints/stm-listar_sessoes.jpg)
```rst
Consulta pública de sessões de julgamento do STM (eproc), que o método listar_sessoes percorre por você. Captura de 2026-12-22. [Abrir o site](https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php?acao=consulta_publica/sessao_julgamento/index)
```

### `movimentacoes`: Movimentações

![Aba de processos do portal do STM: o método movimentacoes abre as movimentações de cada processo listado](_static/prints/stm-listar_processos.jpg)
```rst
Aba de processos do portal do STM: o método movimentacoes abre as movimentações de cada processo listado. Captura de 2026-12-22. [Abrir o site](https://jurisprudencia.stm.jus.br/)
```

### `pautas`: Pautas de julgamento

![Consulta pública de sessões de julgamento do STM (eproc): o método pautas traz os processos pautados em cada sessão](_static/prints/stm-listar_sessoes.jpg)
```rst
Consulta pública de sessões de julgamento do STM (eproc): o método pautas traz os processos pautados em cada sessão. Captura de 2026-12-22. [Abrir o site](https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php?acao=consulta_publica/sessao_julgamento/index)
```

## Para continuar

- [Exemplo completo](../notebooks/stm.html.md): código e resultados de verdade, passo a passo.
- [Referência do STM](../reference/stm.html.md): todos os métodos e parâmetros.
- [Filtros](../filtros.html.md): os filtros que cada busca aceita.
- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md): cuidados antes de analisar os dados.
