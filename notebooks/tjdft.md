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
(80, 26)
```

```myst-ansi
Baixando páginas TJDFT: 100%|██████████| 2/2 [00:01<00:00,  1.19it/s]
```

```ipython3
print(dados_cjsg['ementa'].iloc[0][:300])
```

```myst-ansi
Poder Judiciário da União TRIBUNAL DE JUSTIÇA DO DISTRITO FEDERAL E DOS TERRITÓRIOS Plantão Judicial do Conselho da Magistratura Número do processo: 0761681-50.2026.8.07.0000 Classe judicial: HABEAS CORPUS CRIMINAL (307) PACIENTE: WEVERTON LUCAS PEREIRA DE OLIVEIRA AUTORIDADE: JUIZ DE DIREITO DO NÚC
```

```ipython3
# o fim do texto inteiro do primeiro acórdão, com os votos e o resultado do julgamento
acordaos = dados_cjsg[(dados_cjsg['base'] == 'acordaos') & dados_cjsg['inteiro_teor'].notna()]
print(acordaos['inteiro_teor'].iloc[0][-400:])
```

```myst-ansi
1ª Edição, vol. IV, p. 341 a 345. Campinas/SP: Ed. BookSeller, 1997.
[6] ROSA, Inocêncio Borges da, in Processo Penal Brasileiro, vol. IV, p. 180-182, Porto Alegre/RS: Ed. Livraria do Globo, 1942.
O Senhor Desembargador FRANCISCO ANTONIO ALVES DE OLIVEIRA - 1º Vogal Com o(a) relator(a)O Senhor Desembargador JESUINO RISSATO - 2º Vogal Com o(a) relator(a)
DECISÃO
CONHECER E DENEGAR A ORDEM. UNÂNIME.
```

```ipython3
dados_cjsg['processo'].iloc[0]
```
