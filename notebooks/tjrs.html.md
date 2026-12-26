# TJRS: Tribunal de Justiça do Estado do Rio Grande do Sul

O raspador do TJRS coleta a jurisprudência do tribunal (`cjsg`, consulta de jurisprudência de segundo grau): número do processo, relator, órgão julgador, datas, classe, assunto, ementa (o resumo da decisão) e o link de cada decisão. Este notebook busca “golpe do pix” em duas páginas de resultados, mostra o começo do texto inteiro da primeira decisão (a coluna `inteiro_teor`, que o raspador decodifica do `documento_text`, em que o portal o manda em base64, um jeito de escrever arquivos como texto), lista as colunas e mostra o link da primeira decisão.

```ipython3
import juscraper as jus

# cria um objeto tjrs
tjrs = jus.scraper('tjrs')
```

```ipython3
# baixa dados da jurisprudência
dados_cjsg = tjrs.cjsg('golpe do pix', paginas=range(1,3))

print(dados_cjsg.shape)
dados_cjsg.head(3)
```

```myst-ansi
(20, 37)
```

```myst-ansi
Baixando páginas TJRS: 100%|██████████| 2/2 [00:02<00:00,  1.26s/it]
```

```ipython3
# o texto inteiro de cada decisão, já decodificado, vem em inteiro_teor
texto = dados_cjsg['inteiro_teor'].iloc[0]

print(len(texto), 'caracteres')
print('\n'.join(texto.splitlines()[:6]))
```

```myst-ansi
63013 caracteres
Poder Judiciário
Tribunal de Justiça do Estado do Rio Grande do Sul
9ª Câmara Cível
Avenida Borges de Medeiros, 1565 - Porto Alegre/RS - CEP 90110-906
Apelação Cível Nº 5003371-04.2025.8.21.0145/RS
TIPO DE AÇÃO: Fraude Bancária
```

```ipython3
dados_cjsg.columns
```

```ipython3
dados_cjsg['url'].iloc[0]
```
