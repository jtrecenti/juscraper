# TJMG: Tribunal de Justiça de Minas Gerais

Raspador da busca de jurisprudência do TJMG, em `www5.tjmg.jus.br/jurisprudencia`. A página usa um captcha (um teste para barrar robôs) de imagem com 5 dígitos, que o raspador resolve sozinho com o [txtcaptcha](https://github.com/jtrecenti/txtcaptcha). Este notebook mostra a busca de acórdãos (`cjsg`), as colunas, as opções de busca, o inteiro teor (`baixar_acordaos`) e o download separado da leitura.

| Funcionalidade                                              | Disponível                             |
|-------------------------------------------------------------|----------------------------------------|
| `cposg` (consulta de processo de segundo grau)              | Sim                                    |
| `vinculos` (recursos e processo principal)                  | Sim                                    |
| `cjsg` (acórdãos)                                           | Sim                                    |
| `baixar_acordao` e `baixar_acordaos` (inteiro teor, em PDF) | Sim                                    |
| Filtros de data                                             | Sim (julgamento e publicação)          |
| Captcha                                                     | Resolvido automaticamente (txtcaptcha) |
```ipython3
import juscraper as jus

tjmg = jus.scraper('tjmg')
```

## Busca básica

Baixa duas páginas de resultados, para conferir que a paginação funciona. O TJMG exige um intervalo de datas em buscas amplas, para evitar o erro “muitos resultados”.

```ipython3
df = tjmg.cjsg(
    'dano moral presumido',
    paginas=range(1, 3),
    data_julgamento_inicio='2025-01-01',
    data_julgamento_fim='2025-03-31',
)
print(df.shape)
df.head(3)
```

```myst-ansi
(20, 10)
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
    paginas=1,
    data_publicacao_inicio='2025-01-01',
    data_publicacao_fim='2025-01-31',
)
df_pub[['processo', 'relator', 'data_publicacao']].head()
```

## Baixar e ler em etapas separadas

`cjsg_download` devolve as respostas HTML brutas, o que é útil para guardar o conteúdo original.

```ipython3
raw = tjmg.cjsg_download(
    'dano moral presumido',
    paginas=1,
    data_julgamento_inicio='2025-01-01',
    data_julgamento_fim='2025-03-31',
)
print(type(raw), len(raw), 'chars in page 1:', len(raw[0]))
df_raw = tjmg.cjsg_parse(raw)
df_raw.head(3)
```

```myst-ansi
<class 'list'> 1 chars in page 1: 59211
```
