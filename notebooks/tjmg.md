# TJMG: Tribunal de Justiça de Minas Gerais

Raspador da busca de jurisprudência do TJMG, em `www5.tjmg.jus.br/jurisprudencia`. A página usa um captcha (um teste para barrar robôs) de imagem com 5 dígitos, que o raspador resolve sozinho com o [txtcaptcha](https://github.com/jtrecenti/txtcaptcha). Este notebook mostra a busca de acórdãos (`cjsg`), as colunas, as opções de busca, o inteiro teor (`baixar_acordaos`), as outras bases do portal, as sentenças (`cjpg`) e o download separado da leitura.

| Funcionalidade                                                               | Disponível                                                      |
|------------------------------------------------------------------------------|-----------------------------------------------------------------|
| `cposg` (consulta de processo de segundo grau)                               | Sim                                                             |
| `vinculos` (recursos e processo principal)                                   | Sim                                                             |
| `cjsg` (acórdãos, monocráticas, Vice-Presidência e turmas recursais)         | Sim                                                             |
| `cjpg` (sentenças)                                                           | Sim, sem o texto na busca                                       |
| `baixar_acordao` e `baixar_acordaos` (inteiro teor, em PDF)                  | Sim                                                             |
| `baixar_sentenca` e `baixar_sentencas` (arquivo da sentença, em PDF ou HTML) | Sim                                                             |
| Filtros de data                                                              | Sim (julgamento e publicação; fora dos acórdãos, só publicação) |
| Captcha                                                                      | Resolvido automaticamente (txtcaptcha)                          |
```ipython3
import juscraper as jus

tjmg = jus.scraper('tjmg')
```

## Busca básica

Baixa duas páginas de resultados, para conferir que a paginação funciona. O TJMG exige um intervalo de datas em buscas amplas, para evitar o erro “muitos resultados”.

```ipython3
df = tjmg.cjsg(
    'dano moral presumido',
    base='acordaos',
    paginas=range(1, 3),
    data_julgamento_inicio='2025-01-01',
    data_julgamento_fim='2025-03-31',
)
print(df.shape)
df.head(3)
```

```myst-ansi
(100, 10)
```

```myst-ansi
Baixando páginas TJMG: 100%|██████████| 2/2 [00:17<00:00,  8.52s/it]
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:300])
```

```myst-ansi
APELAÇÃO CÍVEL - AÇÃO DECLARATÓRIA E INDENIZATÓRIA - COBRANÇA DE CONTRIBUIÇÃO PARA ASSOCIAÇÃO CIVIL - AUSÊNCIA DE VÍNCULO JURÍDICO - DANOS MORAIS - VALORES DIMINUTOS - DEVER DE INDENIZAR - NÃO CONFIGURAÇÃO
- Impugnada a legitimidade de descontos em folha de pagamento de parcelas de contribuição à as
```

## Baixar o inteiro teor

A busca só traz a ementa. O `baixar_acordaos` recebe a tabela da busca e baixa o PDF de cada acórdão, com o relatório e os votos, pela coluna `id_acordao`. A tabela volta com o caminho do arquivo em `caminho_acordao` e, na linha que falhou, o motivo em `motivo_falha`. O captcha não é pedido aqui. Sem `diretorio`, os PDFs vão para uma pasta temporária.

```ipython3
from pathlib import Path

baixados = tjmg.baixar_acordaos(df.head(2))
print([Path(caminho).name for caminho in baixados['caminho_acordao']])
baixados[['processo', 'id_acordao', 'motivo_falha']]
```

```myst-ansi
['24-1-0-466814-1-0.pdf', '25-1-0-35103-1-0.pdf']
```

## Opções de busca

O raspador aceita outros parâmetros:

* `pesquisar_por`: `"ementa"` (padrão) ou `"acordao"` (texto completo)
* `order_by`: `2` data de julgamento, `1` data de publicação, `0` prec.
* `data_publicacao_inicio` / `data_publicacao_fim`
* `orgao_julgador`, `relator`, `classe` e `assunto`: um nome ou uma lista de nomes, como no formulário do portal (`"1ª CÂMARA CÍVEL"`, `"Newton Teixeira Carvalho"`, `"Apelação Cível"`, `"CIVIL > Responsabilidade Civil > Indenização por Dano Moral"`)

```ipython3
df_pub = tjmg.cjsg(
    'dano moral presumido',
    base='acordaos',
    paginas=1,
    data_publicacao_inicio='2025-01-01',
    data_publicacao_fim='2025-01-31',
)
df_pub[['processo', 'relator', 'data_publicacao']].head()
```

## Monocráticas, Vice-Presidência e turmas recursais

Sem `base`, o `cjsg` busca os acórdãos do tribunal, como com `base="acordaos"`, e avisa que as turmas recursais ficam de fora. As outras buscas do portal são `"monocraticas"`, `"vice_presidencia"`, `"turmas_recursais"` (o sistema antigo) e `"turmas_recursais_pje"`. Nelas, a data que o portal filtra é a da publicação. As monocráticas e a Vice-Presidência já trazem a decisão inteira na coluna `inteiro_teor`.

```ipython3
mono = tjmg.cjsg(
    'dano moral',
    paginas=1,
    base='monocraticas',
    data_publicacao_inicio='2024-06-01',
    data_publicacao_fim='2024-06-30',
)
mono[['processo', 'relator', 'data_julgamento', 'data_publicacao']].head(3)
```

Nas turmas recursais, o portal só dá o arquivo da decisão, em PDF ou em HTML, que o `baixar_acordaos` baixa. Ele também repete documentos entre as páginas: o raspador tira os repetidos e, com `paginas=None`, avisa que pode faltar decisão.

```ipython3
turmas = tjmg.cjsg(
    'dano moral',
    paginas=1,
    base='turmas_recursais_pje',
    data_publicacao_inicio='2024-03-04',
    data_publicacao_fim='2024-03-04',
)
turmas = tjmg.baixar_acordaos(turmas.head(2))
turmas[['processo', 'tipo_documento', 'motivo_falha']]
```

## Sentenças

O `cjpg` busca as sentenças de 1º grau. A base tem quase só sentenças antigas, e a lista não traz o texto: `inteiro_teor` sai vazio, e o `baixar_sentencas` baixa o arquivo de cada linha.

```ipython3
sentencas = tjmg.cjpg(
    'dano moral',
    paginas=1,
    comarca='Uberlândia',
    data_publicacao_inicio='2016-03-01',
    data_publicacao_fim='2016-03-31',
)
sentencas = tjmg.baixar_sentencas(sentencas.head(2))
sentencas[['processo', 'relator', 'data_publicacao', 'tipo_documento', 'motivo_falha']]
```

## Baixar e ler em etapas separadas

`cjsg_download` devolve as respostas HTML brutas, o que é útil para guardar o conteúdo original.

```ipython3
raw = tjmg.cjsg_download(
    'dano moral presumido',
    base='acordaos',
    paginas=1,
    data_julgamento_inicio='2025-01-01',
    data_julgamento_fim='2025-03-31',
)
print(type(raw), len(raw), 'chars in page 1:', len(raw[0]))
df_raw = tjmg.cjsg_parse(raw)
df_raw.head(3)
```

```myst-ansi
<class 'list'> 1 chars in page 1: 286539
```
