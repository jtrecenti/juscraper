# TJPI: Tribunal de Justiça do Piauí

Raspador de jurisprudência do TJPI, que lê o HTML da plataforma JusPI. Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão), os filtros e o inteiro teor.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
| baixar_acordaos  | Sim          |
```ipython3
import juscraper as jus

tjpi = jus.scraper('tjpi')
```

## Busca básica

```ipython3
df = tjpi.cjsg('dano moral', paginas=range(1, 3))

print(df.shape)
df.head(3)
```

```myst-ansi
(50, 11)
```

```myst-ansi
Baixando páginas TJPI: 100%|██████████| 2/2 [00:02<00:00,  1.36s/it]
```

## Colunas disponíveis

```ipython3
brutos = tjpi.cjsg_download('dano moral', paginas=1)
df_parsed = tjpi.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(25, 11)
```

## Ver uma ementa

Parte das decisões terminativas não tem ementa, e nelas a coluna vem vazia.

```ipython3
print(df['ementa'].dropna().iloc[0][:300])
```

```myst-ansi
DIREITO DO CONSUMIDOR E CIVIL. APELAÇÃO CÍVEL. AÇÃO DECLARATÓRIA DE NULIDADE DE CLÁUSULA CONTRATUAL C/C REPETIÇÃO DE INDÉBITO E INDENIZAÇÃO POR DANOS MORAIS. ENCARGOS DE LIMITE DE CRÉDITO. AUSÊNCIA DE COMPROVAÇÃO DA CONTRATAÇÃO. DESCONTOS INDEVIDOS. RESTITUIÇÃO EM DOBRO. DANOS MORAIS CONFIGURADOS. Q
```

## Filtros

Filtros disponíveis: `tipo` (`Acórdão`, `Decisão Terminativa`, `Súmula`, `Tese de Turma de Uniformização`), `relator`, `classe`, `orgao`.

```ipython3
df_filtered = tjpi.cjsg('direito', tipo='Acórdão', paginas=1)

print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(25, 11)
```

## Inteiro teor

Nas decisões terminativas, isto é, de um só juiz, a coluna `inteiro_teor` traz o texto inteiro. Nos acórdãos, ela vem vazia, porque a busca só traz a ementa. O relatório e o voto vêm por `baixar_acordaos`, que grava a página de cada decisão em HTML.

```ipython3
import tempfile

baixados = tjpi.baixar_acordaos(df_filtered.head(2), diretorio=tempfile.mkdtemp())
baixados[['processo', 'motivo_falha']].assign(arquivo=baixados['caminho_acordao'].str.split('/').str[-1])
```
