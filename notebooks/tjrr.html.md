# TJRR: Tribunal de Justiça de Roraima

Raspador de jurisprudência do TJRR. O portal usa JSF/PrimeFaces, uma tecnologia que guarda o estado da página num campo chamado ViewState, e o raspador cuida desse estado entre os pedidos. Este notebook mostra a busca (`cjsg`), as colunas, uma ementa (o resumo da decisão) e os filtros.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cjsg             | Sim          |
```ipython3
import juscraper as jus

tjrr = jus.scraper('tjrr')
```

## Busca básica

```ipython3
df = tjrr.cjsg('dano moral', paginas=range(1,3))

print(df.shape)
df.head(3)
```

```myst-ansi
(40, 10)
```

```myst-ansi
Baixando páginas TJRR: 100%|██████████| 2/2 [00:03<00:00,  1.88s/it]
```

## Colunas disponíveis

```ipython3
brutos = tjrr.cjsg_download('dano moral', paginas=1)
df_parsed = tjrr.cjsg_parse(brutos)

print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(20, 10)
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:300])
```

```myst-ansi
DIREITO CONSTITUCIONAL, ADMINISTRATIVO E PROCESSUAL CIVIL. APELAÇÃO CÍVEL E RECURSO ADESIVO. FORNECIMENTO DE TRATAMENTO MULTIDISCIPLINAR A CRIANÇA COM TRANSTORNO DO ESPECTRO AUTISTA (TEA). RECURSO ADESIVO INTERPOSTO EM PEÇA ÚNICA COM AS CONTRARRAZÕES. INADMISSIBILIDADE. PRELIMINAR DE CERCEAMENTO DE
```

## Ver o inteiro teor

O texto inteiro do acórdão, até a assinatura do relator, vem na coluna `inteiro_teor`, sem pedido a mais. As quebras de linha que o portal marca, nos acórdãos de 2015 a 2025, saem como quebras de linha. As decisões monocráticas vêm sem texto, porque o portal só as serve em PDF, e os processos em segredo de justiça vêm sem o texto.

```ipython3
acordaos = df[df['tipo_decisao'] == 'acordao']
textos = acordaos['inteiro_teor'].dropna()
print(len(textos), 'de', len(acordaos), 'acórdãos com o texto')
print('caracteres:', textos.str.len().min(), 'a', textos.str.len().max())
# O fim do primeiro texto, com a assinatura do relator
print(textos.iloc[0][-160:])
```

```myst-ansi
16 de 20 acórdãos com o texto
caracteres: 6694 a 50766
te), Almiro Padilha (Julgador) e Tânia Vasconcelos (Relatora). Boa Vista/RR, 17 de dezembro de 2026. Desa. Tânia Vasconcelos Relatora (Assinado Eletronicamente)
```

## Filtros

Filtros disponíveis: `relator`, `orgao_julgador` (nome, como `Câmara Cível`, ou código). Acórdãos e decisões monocráticas vêm em tabelas separadas; a coluna `tipo_decisao` diz de qual cada linha veio.

```ipython3
df_filtered = tjrr.cjsg(
    'direito',
    data_julgamento_inicio='2024-01-01',
    data_julgamento_fim='2024-06-30',
    paginas=1,
)

print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(20, 10)
```
