# TJMT: Tribunal de Justiça do Estado de Mato Grosso

Raspador da busca de jurisprudência do TJMT (`cjsg`), com acórdãos e decisões monocráticas. Este notebook mostra a busca, as colunas, uma ementa (o resumo da decisão), o texto inteiro, os filtros, os tipos de decisão e o download separado da leitura.

| Funcionalidade             | Situação         |
|----------------------------|------------------|
| cjsg (acórdão)             | Disponível       |
| cjsg (decisão monocrática) | Disponível       |
| cpopg                      | Não implementado |
| cposg                      | Não implementado |

## Busca básica

```ipython3
import juscraper as jus

tjmt = jus.scraper('tjmt')

dados_cjsg = tjmt.cjsg('dano moral', paginas=1)
print(dados_cjsg.shape)
# Sem o texto inteiro, que é longo e começa pelos nomes das partes; ele aparece mais abaixo.
dados_cjsg.drop(columns='inteiro_teor').head(3)
```

```myst-ansi
(10, 22)
```

## Colunas disponíveis

```ipython3
dados_cjsg.columns.tolist()
```

## Ver uma ementa

```ipython3
print(dados_cjsg['ementa'].iloc[0][:300])
```

```myst-ansi
APELAÇÕES - AÇÃO DE INDENIZAÇÃO POR DANO MORAL E MATERIAL - INSCRIÇÃO INDEVIDA NA SERASA - DANO MORAL IN RE IPSA - REDUÇÃO - DEVIDA - DANO MATERIAL - AUSÊNCIA DE PROVA EFETIVA - SENTENÇA REFORMADA PARA REDUZIR O DANO MORAL - RECURSO DOS AUTORES DESPROVIDO - RECURSO DO BANCO - PARCIALMENTE PROVIDO
O
```

## O texto inteiro

A coluna `inteiro_teor` traz o texto inteiro, sem HTML e com um parágrafo por linha. Nos acórdãos, é o acórdão com o relatório e o voto, bem mais longo que a ementa. Nas decisões monocráticas, é a decisão, o mesmo texto de `ementa`. Parte das monocráticas do PJe vem do portal sem texto nenhum, e nelas `inteiro_teor` fica vazio.

```ipython3
print(dados_cjsg[['ementa', 'inteiro_teor']].apply(lambda coluna: coluna.str.len()).head(3))
print()
print(dados_cjsg['inteiro_teor'].iloc[0][-300:])
```

```myst-ansi
   ementa  inteiro_teor
0     801         12627
1     339          4164
2     659         13098

proferiu a seguinte decisão: RECURSO DOS AUTORES DESPROVIDO, RECURSO DO BANCO DO BRASIL S. A. PARCIALMENTE PROVIDO, POR UNANIMIDADE.
Cuiabá, 19 de julho de 2017.
-------------------------------------------------------------------------------------------
DESEMBARGADOR GUIOMAR TEODORO BORGES - RELATOR
```

## Filtros

É possível filtrar por intervalo de datas de publicação (`data_publicacao_inicio`/`data_publicacao_fim`, com a data final incluída), relator (`relator`), órgão julgador (`orgao_julgador`), tipo de processo (`tipo_processo`) e classe (`classe`). A API não filtra por data de julgamento: passar `data_julgamento_*` levanta `TypeError`. `relator`, `orgao_julgador` e `classe` recebem o nome exato, não um código numérico: `classe="Apelação Cível"` e `classe="Apelação"` são classes diferentes.

```ipython3
dados_filtrados = tjmt.cjsg(
    'direito',
    paginas=1,
    data_publicacao_inicio='2025-01-01',
    data_publicacao_fim='2025-06-30',
    tipo_processo='Criminal',
)
print(dados_filtrados.shape)
dados_filtrados.head(3)
```

```myst-ansi
(10, 22)
```

## Outros tipos de decisão

Além de `Acordao` (padrão), dá para consultar `DecisaoMonocratica` (decisões de um só juiz), pelo parâmetro `tipo_consulta`.

A coluna `id` é o `idDocumento` da API, que vem como `0` nas decisões monocráticas mais antigas (`origem == 'Proteus'`). Para tirar duplicatas, use `uuid`, que é diferente para cada documento.

```ipython3
dados_decisao = tjmt.cjsg('direito', paginas=1, tipo_consulta='DecisaoMonocratica')
print(dados_decisao.shape)
dados_decisao.head(3)
```

```myst-ansi
(10, 22)
```

## Baixar e ler em etapas separadas

Também é possível baixar os dados brutos primeiro e lê-los depois.

```ipython3
brutos = tjmt.cjsg_download('direito', paginas=1)
print(f"Pages downloaded: {len(brutos)}")
print(f"Keys in response: {list(brutos[0].keys())}")

df = tjmt.cjsg_parse(brutos)
print(f"\nParsed shape: {df.shape}")
df.drop(columns='inteiro_teor').head(3)
```

```myst-ansi
Pages downloaded: 1
Keys in response: ['value', 'errorMessage', 'success']

Parsed shape: (10, 22)
```
