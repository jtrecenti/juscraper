# TJDFT: Tribunal de Justiça do Distrito Federal e dos Territórios

O raspador do TJDFT coleta a jurisprudência do tribunal (`cjsg`, consulta de jurisprudência de segundo grau): acórdãos e decisões monocráticas, com a ementa (o resumo da decisão), o texto inteiro (`inteiro_teor`), o resultado do julgamento e as datas de julgamento e de publicação. Este notebook busca “direito penal” em duas páginas de resultados, mostra o começo de uma ementa, o fim do texto inteiro de um acórdão e o número do processo da primeira decisão.

```ipython3
import juscraper as jus

# cria um objeto tjdft
tjdft = jus.scraper('tjdft')
```

```ipython3
# baixa dados da jurisprudência
dados_cjsg = tjdft.cjsg('direito penal', paginas=range(1,3))

print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```myst-ansi
(80, 27)
```

```myst-ansi
Baixando páginas TJDFT: 100%|██████████| 2/2 [00:01<00:00,  1.06it/s]
```

```ipython3
print(dados_cjsg['ementa'].iloc[0][:300])
```

```myst-ansi
Poder Judiciário da União TRIBUNAL DE JUSTIÇA DO DISTRITO FEDERAL E DOS TERRITÓRIOS Gabinete do Desembargador Leonardo Roscoe Bessa Número do processo: 0710719-66.2026.8.07.0018 Classe judicial: APELAÇÃO CÍVEL (198) APELANTE: AGUIHUDSON EDUARDO DOS REIS CARNEIRO APELADO: CENTRO BRASILEIRO DE PESQUIS
```

```ipython3
# o fim do texto inteiro do primeiro acórdão, com os votos e o resultado do julgamento
acordaos = dados_cjsg[(dados_cjsg['base'] == 'acordaos') & dados_cjsg['inteiro_teor'].notna()]
print(acordaos['inteiro_teor'].iloc[0][-400:])
```

```myst-ansi
elator
RELATÓRIO
Relatório dispensado, na forma da Lei n. 9.099/95.
VOTOS
O Senhor Juiz EVANDRO NEIVA DE AMORIM - RelatorA ementa servirá de acórdão, conforme inteligência dos arts. 2º e 46 da Lei n. 9.099/95.
O Senhor Juiz EDMAR RAMIRO CORREIA - 1º Vogal Com o(a) relator(a)O Senhor Juiz FLÁVIO FERNANDO ALMEIDA DA FONSECA - 2º Vogal Com o(a) relator(a)
DECISÃO
CONHECIDO. PROVIDO EM PARTE. UNÂNIME.
```

```ipython3
dados_cjsg['processo'].iloc[0]
```
