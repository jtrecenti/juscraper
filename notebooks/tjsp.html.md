# TJSP: Tribunal de Justiça de São Paulo

Este notebook mostra como usar o `juscraper` para extrair dados do Tribunal de Justiça de São Paulo (TJSP). O pacote dá acesso, por programa, a várias consultas do sistema eSAJ do TJSP, e também às decisões do eproc, o sistema que está substituindo o eSAJ.

## Funcionalidades disponíveis

O `juscraper` para o TJSP oferece acesso a:

- **CJPG**: Consulta de Julgados de Primeiro Grau
- **CJSG**: Consulta de Julgados de Segundo Grau
- **CPOPG**: Consulta Processual de Primeiro Grau
- **CPOSG**: Consulta Processual de Segundo Grau
- **baixar_acordao / baixar_acordaos**: PDF do inteiro teor dos acórdãos do CJSG, pelo `cd_acordao`
- **baixar_acordao_eproc / baixar_acordaos**: o inteiro teor dos acórdãos do eproc, em HTML, pelo `id_jurisprudencia`
- **baixar_acordao_por_processo / baixar_acordaos_por_processo**: o mesmo PDF pela movimentação do processo, com o número e a data de julgamento
- **baixar_sentenca / baixar_sentencas**: PDF das sentenças do CJPG

## Importação

Primeiro, vamos importar o pacote e criar o raspador do TJSP:

```ipython3
import juscraper as jus

# cria um objeto tjsp
tjsp = jus.scraper('tjsp')
```

## O raspador

A célula acima cria o raspador do TJSP: `jus.scraper('tjsp')` devolve o objeto usado em todas as consultas a seguir.

## Decisões que o eSAJ não traz: o eproc

O TJSP está trocando o eSAJ pelo eproc, uma área de cada vez, e as decisões dadas no eproc não aparecem na busca do eSAJ. Por padrão (`fonte="esaj"`), o `cjpg` e o `cjsg` buscam só no eSAJ, como antes; com `fonte="eproc"`, buscam só no eproc, e com `fonte="ambos"`, nos dois ([issue #164](https://github.com/jtrecenti/juscraper/issues/164)).

| Área                                                                                          | No eproc desde      |
|-----------------------------------------------------------------------------------------------|---------------------|
| Juizado Especial Cível (1º grau) e turmas cíveis do Colégio Recursal                          | 31/03/2025          |
| Cível de 1º grau e direito privado de 2º grau                                                 | 21/07/2025          |
| Fazenda Pública (1º grau, direito público de 2º grau e turmas da Fazenda do Colégio Recursal) | 24/08 a 16/11/2026  |
| Família, execução fiscal, criminal e infância                                                 | previstos para 2027 |

O processo novo dessas áreas nasce no eproc, e o antigo está sendo levado para lá (o do Juizado desde outubro de 2025, o cível desde fevereiro de 2026); no eSAJ, ele fica só com as decisões de antes da migração. Em novembro de 2026, o eSAJ trazia cerca de 5% das sentenças do Juizado Especial Cível, um terço das do procedimento comum cível e 61% dos acórdãos de segundo grau. A medição está em [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html.md).

Por isso, toda busca só no eSAJ do `cjpg` ou do `cjsg` cujo intervalo de datas chega a 31/03/2025 (no `cjsg` com `turmas_recursais=False`, a 21/07/2025), ou que não tem data final, emite um `DecisoesNoEprocWarning` (subclasse de `UserWarning`), uma vez por chamada. Para silenciá-lo depois de lido:

```python
import warnings
from juscraper.courts.tjsp.exceptions import DecisoesNoEprocWarning

warnings.filterwarnings("ignore", category=DecisoesNoEprocWarning)
```

### Buscar no eproc com `fonte`

A tabela ganha a coluna `fonte` (`"esaj"` ou `"eproc"`). As colunas do eproc são as do eSAJ quando há equivalente (`processo` e `orgao_julgador`, a vara, no `cjpg`; `processo`, `orgao_julgador` e `relator` no `cjsg`), mais `id_jurisprudencia`, o identificador do documento no eproc, e `tipo_documento`. Com `"ambos"`, as duas tabelas vêm uma embaixo da outra, e a coluna que só uma fonte tem fica vazia na outra.

O eproc entrega 100 decisões por página, e só a primeira página é estável. Para trazer a busca inteira, o juscraper a parte por dia e, no dia com mais de 100 decisões, pelo órgão julgador, pela classe, pelo assunto e pelo relator, e confere cada pedaço contra a contagem que o gerou. Uma semana de “golpe do pix” no 2º grau tem cerca de 125 acórdãos e sai em poucos pedidos. Os filtros que só o eSAJ entende (as árvores de classe, assunto, vara, comarca e órgão julgador) levantam `ValueError` com `fonte="eproc"` ou `"ambos"`.

```ipython3
# acórdãos do 2º grau e do Colégio Recursal nas duas fontes, numa semana
acordaos = tjsp.cjsg(
    "golpe do pix",
    fonte="ambos",
    data_julgamento_inicio="01/11/2026",
    data_julgamento_fim="07/11/2026",
)
acordaos[["fonte", "instancia"]].value_counts()
```

```myst-ansi
Baixando CJSG TJSP: 100%|██████████| 5/5 [00:03<00:00,  1.03it/s]
Processando documentos: 100%|██████████| 5/5 [00:00<00:00, 40.81it/s]
```

```ipython3
# sentenças de 1º grau só no eproc, num dia; count_only=True conta sem baixar
print(tjsp.cjpg("golpe do pix", fonte="eproc", count_only=True,
                data_julgamento_inicio="03/11/2026", data_julgamento_fim="03/11/2026"))

sentencas = tjsp.cjpg("golpe do pix", fonte="eproc",
                      data_julgamento_inicio="03/11/2026", data_julgamento_fim="03/11/2026")
sentencas[["processo", "classe", "orgao_julgador", "relator", "data_julgamento", "fonte"]].head()
```

```myst-ansi
111
```

### O inteiro teor dos acórdãos do eproc

Na busca do eproc, a coluna `decisao` traz só o resultado do julgamento. O texto inteiro (relatório, votos e acórdão) vem por `baixar_acordaos`, que recebe a tabela do `cjsg` e grava um HTML por acórdão, do 2º grau e do Colégio Recursal. A coluna `caminho_acordao` diz onde o arquivo ficou, e `motivo_falha`, por que uma linha não baixou.

```ipython3
from pathlib import Path

from juscraper.common.texto import html_para_texto

acordaos = tjsp.cjsg("golpe do pix", fonte="eproc", paginas=1,
                     data_julgamento_inicio="01/11/2026", data_julgamento_fim="07/11/2026")
baixados = tjsp.baixar_acordaos(acordaos.head(3), diretorio="acordaos_tjsp")
baixados = baixados[baixados["motivo_falha"].isna()]
baixados["texto"] = [html_para_texto(Path(caminho).read_text(encoding="latin-1"))
                     for caminho in baixados["caminho_acordao"]]

# tamanho do resultado que a busca traz e do texto inteiro, em caracteres
baixados[["processo", "decisao", "texto"]].assign(decisao=lambda t: t["decisao"].str.len(),
                                                  texto=lambda t: t["texto"].str.len())
```

## CJPG: Consulta de Julgados de Primeiro Grau

A função `cjpg()` busca decisões e sentenças de primeiro grau. Serve para encontrar precedentes, entender padrões de julgamento ou coletar dados para análise jurídica.

### Parâmetros principais

- `pesquisa` (str): termo procurado no conteúdo das decisões. Aceita texto vazio (o padrão); nesse caso, a busca usa só os demais parâmetros. Limite de 120 caracteres.
- `paginas` (int | list | range, opcional): páginas, contadas a partir de 1; `None` (o padrão) baixa todas. Use `range(1, n)` para baixar as primeiras `n-1` páginas (ex.: `range(1, 4)` baixa as páginas 1, 2 e 3).
- `classe` (int | str | list, opcional): código(s) interno(s) de classes processuais.
- `assunto` (int | str | list, opcional): código(s) interno(s) de assuntos.
- `vara` (int | str | list, opcional): código(s) interno(s) de varas (no formato em árvore do TJSP, ex.: `["1-1-1"]`).
- `id_processo` (str, opcional): número CNJ formatado, para filtrar um processo específico (ex.: `"1000149-71.2024.8.26.0346"`).
- `data_disponibilizacao_inicio` / `data_disponibilizacao_fim` (str, opcional): intervalo de datas no formato `DD/MM/AAAA`. É a data em que o eSAJ disponibilizou a sentença, que pode vir dias depois da data em que ela foi dada. No eproc (`fonte="eproc"`), o filtro é `data_julgamento_inicio` / `data_julgamento_fim`; com `fonte="ambos"`, passe as duas datas.

Filtros desconhecidos levantam `TypeError`, inclusive os nomes antigos removidos na versão 0.7.0 (`query`/`termo`, `data_inicio`/`data_fim`, `classes`/`assuntos`/`varas`): use `pesquisa`, `data_disponibilizacao_inicio`/`_fim` e `classe`/`assunto`/`vara`.

### Retorno

A função devolve um `pandas.DataFrame` (uma tabela) com estas colunas principais:

- `cd_processo`: código interno do processo
- `processo`: número do processo (formato CNJ)
- `classe`: classe processual
- `assunto`: assunto do processo
- `relator`: nome do juiz que proferiu a decisão
- `comarca`: comarca onde o processo tramitou
- `foro`: foro onde o processo tramitou
- `orgao_julgador`: a vara onde o processo tramitou
- `data_disponibilizacao`: data em que a decisão foi disponibilizada
- `inteiro_teor`: texto completo da sentença

### Exemplo de uso

```ipython3
# baixa dados da [c]onsulta de [j]ulgados de [p]rimeiro [g]rau - cjpg
dados_cjpg = tjsp.cjpg('golpe do pix', paginas=range(1,3))

print(dados_cjpg.shape)
dados_cjpg.head(3)
```

```myst-ansi
(20, 14)
```

```myst-ansi
/var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/ipykernel_34022/1770479200.py:2: DecisoesNoEprocWarning: TJSP: desde 31/03/2025, parte das decisões é dada no eproc, e o cjpg do eSAJ não as traz. Decidem no eproc, no primeiro grau, o Juizado Especial Cível desde 31/03/2025, o cível desde 21/07/2025 e a Fazenda Pública de 24/08 a 16/11/2026; os processos antigos dessas áreas estão sendo levados para lá. Para buscar também no eproc, use cjpg(..., fonte="ambos"); só nele, fonte="eproc". A medição está em https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html.
  dados_cjpg = tjsp.cjpg('golpe do pix', paginas=range(1,3))
Baixando documentos: 100%|██████████| 2/2 [00:30<00:00, 30.53s/it]
Processando documentos: 100%|██████████| 2/2 [00:00<00:00, 39.68it/s]
```

## CJSG: Consulta de Julgados de Segundo Grau

A função `cjsg()` busca acórdãos e decisões monocráticas (de um só juiz) do segundo grau e do Colégio Recursal. É uma das consultas mais usadas na pesquisa de jurisprudência.

### Parâmetros principais

- `pesquisa` (str): termo procurado no conteúdo das decisões e das ementas. Limite de 120 caracteres.
- `paginas` (int | list | range, opcional): páginas, contadas a partir de 1; `None` (o padrão) baixa todas. Use `range(1, n)` para baixar as primeiras `n-1` páginas.
- `ementa` (str, opcional): termo adicional, procurado só nas ementas (o resumo da decisão).
- `numero_recurso` (str, opcional): número do recurso em segundo grau (o mesmo da coluna `processo`), com ou sem pontos e traços.
- `classe` (int | str | list, opcional): código(s) interno(s) de classes processuais.
- `assunto` (int | str | list, opcional): código(s) interno(s) de assuntos.
- `comarca` (int | str, opcional): código interno de uma comarca (uma só).
- `orgao_julgador` (int | str | list, opcional): código(s) interno(s) de órgãos julgadores.
- `data_julgamento_inicio` / `data_julgamento_fim` (str, opcional): intervalo de julgamento no formato `DD/MM/AAAA`.
- `segundo_grau` / `turmas_recursais` (bool, opcionais): as decisões do tribunal e as do colégio recursal. O padrão traz as duas, e a coluna `instancia` diz de quem é cada uma; `turmas_recursais=False` deixa só o segundo grau.
- `tipo_decisao` (str, opcional): tipo de decisão, `'acordao'` (o padrão) ou `'monocratica'`.

Filtros desconhecidos levantam `TypeError`, inclusive os nomes antigos removidos na versão 0.7.0 (`query`/`termo`, `data_inicio`/`data_fim`): use `pesquisa` e `data_julgamento_inicio`/`_fim`.

### Retorno

A função devolve um `pandas.DataFrame` com estas colunas principais:

- `processo`: número do processo (formato CNJ)
- `cd_acordao`: código interno do acórdão
- `cd_foro`: código do foro
- `classe_assunto`: o texto “Classe/Assunto” do portal, como `Apelação Cível / Condomínio`
- `classe` e `assunto`: o `classe_assunto` separado pela lista de classes do portal, porque a classe e o assunto também podem ter barra; vazios, com aviso, onde a lista não diz onde a classe termina
- `relator`: nome do relator
- `comarca`: comarca de origem
- `orgao_julgador`: órgão julgador (ex.: “13ª Câmara de Direito Privado”)
- `instancia`: `"segundo_grau"` ou `"turma_recursal"`, de quem é a decisão
- `data_julgamento`: data do julgamento
- `data_publicacao`: data de publicação
- `ementa`: texto da ementa do acórdão

### Exemplo de uso

```ipython3
# baixa dados da [c]onsulta de [j]ulgados de [s]egundo [g]rau - cjsg
dados_cjsg = tjsp.cjsg('golpe do pix', paginas=range(1,3))

print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```myst-ansi
(40, 15)
```

```myst-ansi
/var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/ipykernel_34022/210757183.py:2: DecisoesNoEprocWarning: TJSP: desde 31/03/2025, parte das decisões é dada no eproc, e o cjsg do eSAJ não as traz. Decidem no eproc, no Colégio Recursal, as turmas cíveis desde 31/03/2025 e as da Fazenda Pública desde 24/08/2026; no segundo grau, o direito privado desde 21/07/2025 e o direito público desde 24/08/2026; os processos antigos dessas áreas estão sendo levados para lá. Para buscar também no eproc, use cjsg(..., fonte="ambos"); só nele, fonte="eproc". A medição está em https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html.
  dados_cjsg = tjsp.cjsg('golpe do pix', paginas=range(1,3))
Baixando CJSG TJSP: 100%|██████████| 2/2 [00:01<00:00,  1.83s/it]
Processando documentos: 100%|██████████| 2/2 [00:00<00:00, 61.20it/s]
```

### Buscas grandes: divida em intervalos de datas

A paginação do TJSP fica mais lenta à medida que a coleta avança nas páginas de uma mesma busca. Até cerca de 100 páginas (2.000 resultados, com 20 por página) a coleta costuma ser rápida; daí em diante cada página demora mais. Para baixar um volume grande, não peça um `range` longo de páginas: divida a busca em intervalos de data de julgamento menores e junte os resultados no final. A mesma estratégia vale para o `cjpg()`.

Em vez de:

```python
cjsg = tjsp.cjsg('termo de busca', paginas=range(1, 501))
```

faça uma busca por mês:

```python
import pandas as pd

partes = []
for inicio in pd.date_range('2026-01-01', '2026-06-30', freq='MS'):
    fim = inicio + pd.offsets.MonthEnd(0)
    partes.append(tjsp.cjsg(
        'termo de busca',
        data_julgamento_inicio=inicio.strftime('%d/%m/%Y'),
        data_julgamento_fim=fim.strftime('%d/%m/%Y'),
    ))

cjsg = pd.concat(partes, ignore_index=True)
```

Para escolher o tamanho do intervalo, use `count_only=True`, que faz só a primeira requisição e devolve o total de resultados da busca. Se um mês passar de uns 2.000 resultados, divida em quinzenas ou semanas:

```python
tjsp.cjsg('termo de busca', count_only=True,
          data_julgamento_inicio='01/01/2026', data_julgamento_fim='31/01/2026')
```

O `auto_chunk` (ativo por padrão) não resolve esse problema: ele só divide intervalos maiores que 1 ano, que é o limite de datas do formulário do eSAJ.

### Busca pelo número do processo

O termo de `pesquisa` procura no texto dos acórdãos. Para buscar os acórdãos de um recurso específico, use o filtro `numero_recurso`, com o número que aparece na coluna `processo` (com ou sem máscara). Ele dispensa o termo de busca:

```python
tjsp.cjsg(numero_recurso='1507541-25.2025.8.26.0425')
```

Para os dados processuais do recurso (partes, movimentações, composição do colegiado), use `cposg()` com o número CNJ (seção abaixo).

## CPOPG: Consulta Processual de Primeiro Grau

A função `cpopg()` consulta informações detalhadas de processos de primeiro grau. Diferente das consultas de julgados, ela devolve os dados completos do processo, com partes, movimentações, petições e documentos.

### Parâmetros principais

- `id_cnj` (str): número do processo no formato CNJ (ex.: “1000149-71.2024.8.26.0346”)

### Retorno

A função devolve um dicionário Python com estas chaves:

- `basicos`: DataFrame com as informações básicas do processo (classe, assunto, foro, `orgao_julgador` (a vara), juiz, data de distribuição, valor da ação)
- `partes`: DataFrame com as partes (requerente, requerido, advogados)
- `movimentacoes`: DataFrame com o histórico de movimentações do processo (data, movimento, observação)
- `peticoes_diversas`: DataFrame com as petições e os documentos protocolados

### Exemplo de uso

```ipython3
res = tjsp.cpopg('1000149-71.2024.8.26.0346')
res
```

```myst-ansi
Baixando processos: 100%|██████████| 1/1 [00:02<00:00,  2.71s/it]
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 23.90it/s]
```

## CPOSG: Consulta Processual de Segundo Grau

A função `cposg()` consulta informações detalhadas de processos de segundo grau (recursos). Ela devolve os dados completos do processo em segundo grau, com composição do colegiado, decisões, movimentações e histórico.

### Parâmetros principais

- `id_cnj` (str ou list): número(s) do processo no formato CNJ. Pode ser um texto só ou uma lista de textos, para consultar vários processos de uma vez.

### Retorno

A função devolve um `pandas.DataFrame` em que cada linha é um processo consultado. As colunas principais são:

- `id_original`: identificador original do processo
- `status`: situação atual do processo (ex.: “Encerrado”, “Em andamento”)
- `outro_sistema`: `eproc` quando o processo foi levado para lá e o que veio é a cópia parada no eSAJ, cujo `status` não diz como o processo terminou; vazia nos demais
- `classe`: classe processual
- `assunto`: assunto do processo
- `secao`: seção do tribunal
- `orgao_julgador`: órgão julgador responsável
- `area`: área do direito (Cível, Criminal etc.)
- `relator`: nome do relator
- `origem`: informações sobre a origem (comarca, foro, vara de primeiro grau)
- `movimentacoes`: lista de dicionários com as movimentações do processo
- `partes`: lista de dicionários com as partes
- `historico`: histórico do processo
- `decisoes`: lista das decisões proferidas
- `composicao`: composição do colegiado
- `primeira_inst`: informações sobre o processo de primeira instância
- `processo`: número do processo
- `valor_da_acao`: valor da ação (se houver)
- `volume_apenso`: informações sobre volumes apensos

### Exemplo de uso

Você pode consultar um processo só ou vários de uma vez:

```ipython3
res = tjsp.cposg(['00221752420038260344', '10001497120248260346', '00039417120248260048'])
res
```

```myst-ansi
Baixando processos: 100%|██████████| 3/3 [00:05<00:00,  1.93s/it]
Processando arquivos: 100%|██████████| 3/3 [00:00<00:00, 58.77it/s]
/var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/ipykernel_34022/1905175911.py:1: UserWarning: TJSPScraper.cposg: 1 consulta(s) de processo falharam. Falhas: 0003941-71.2024.8.26.0048: nao_encontrado. nao_encontrado: a consulta pública não mostra o número, que pode não existir ou estar em segredo de justiça. Eles saem no DataFrame, com o motivo em motivo_falha.
  res = tjsp.cposg(['00221752420038260344', '10001497120248260346', '00039417120248260048'])
```

```ipython3
import pandas as pd
pd.DataFrame(res['movimentacoes'].iloc[2]).head()
```

### Trabalhando com os dados aninhados

Algumas colunas devolvidas por `cposg()` trazem informações aninhadas (listas de dicionários). Dá para transformar essas informações em DataFrames separados, para uma análise mais detalhada. A célula acima, por exemplo, transforma em tabela as movimentações de um dos processos.

## Dicas e observações

### Desempenho e limites

- **Limite de requisições**: o sistema eSAJ pode limitar o número de pedidos. Se for preciso, use `sleep_time` ao criar o raspador, para esperar alguns segundos entre os pedidos.
- **Páginas**: use o parâmetro `paginas` com cuidado. A paginação fica mais lenta depois de cerca de 100 páginas de uma mesma busca; para volumes grandes, divida a busca em intervalos de datas (veja “Buscas grandes: divida em intervalos de datas”, na seção do CJSG).
- **Arquivos temporários**: por padrão, os arquivos HTML baixados são salvos numa pasta temporária e apagados depois da leitura. Para manter os arquivos, use `cjsg_download()` ou `cjpg_download()` separadamente.

### Formato das datas

Todas as datas devolvidas estão no formato brasileiro: **DD/MM/AAAA**.

### Formato dos números de processo

Os números de processo devem estar no formato CNJ completo: **NNNNNNN-DD.AAAA.J.TR.OOOO** (ex.: “1000149-71.2024.8.26.0346”).

### Erros

- Se uma busca não encontrar resultados, a função devolve um DataFrame vazio.
- Se houver problema de conexão ou o servidor estiver fora do ar, a função levanta uma exceção (um erro do Python).
- Nas consultas processuais (`cpopg` e `cposg`), processos não encontrados podem voltar com dados parciais ou vazios.
