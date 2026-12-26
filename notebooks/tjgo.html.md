# TJGO: Tribunal de Justiça de Goiás

Notebook de exemplo do raspador do TJGO.

A [busca de jurisprudência do TJGO](https://projudi.tjgo.jus.br/ConsultaJurisprudencia), no Projudi, exige um token de CAPTCHA (o Cloudflare Turnstile, um teste para barrar robôs) a cada termo buscado, gerado no navegador e conferido pelo servidor. Pedidos HTTP simples não geram esse token, mas um Chrome comum o gera sem pedir nada a quem usa. Por isso, o `cjsg` abre o Chrome da máquina (ou o Chromium, ou o Edge) numa janela, só para gerar os tokens, e a deixa aberta para as chamadas seguintes, até `tjgo.close()` ou o fim do programa; as páginas vêm por pedidos HTTP comuns.

Isso tem duas consequências para quem roda o `cjsg`:

- é preciso instalar o extra `navegador`: `pip install "juscraper[navegador]"`;
- é preciso um computador com tela: o `cjsg` do TJGO não roda no Google Colab nem em CI.

Detalhes em [Instalação e acesso](../setup.html.md#tjgo).

```ipython3
import juscraper as jus

tjgo = jus.scraper("tjgo")
```

## Busca de jurisprudência (`cjsg`)

`cjsg` recebe o termo de busca e as páginas desejadas (`paginas=1` é a primeira; sem `paginas`, vêm todas). A primeira página leva um token novo do CAPTCHA, e as seguintes do mesmo termo vêm sem ele, uma por segundo. Cada chamada abre o Chrome uma vez: abrir o Chrome muitas vezes em poucos minutos deixa o endereço IP sem resposta do portal por uns 15 minutos, então prefira poucas chamadas com várias páginas. Se o CAPTCHA mostrar a caixa “Confirme que é humano” na janela, a coleta para com `TokenDoCaptchaError`; espere alguns minutos e tente de novo.

As aspas duplas buscam a frase exata.

```ipython3
df = tjgo.cjsg('"dano moral"', paginas=range(1, 3))
print(df.shape)
df[["processo", "orgao_julgador", "relator", "data_julgamento"]].head()
```

```myst-ansi
(20, 7)
```

```myst-ansi
Baixando páginas TJGO: 100%|██████████| 2/2 [00:00<00:00,  2.16it/s]
```

As páginas do Projudi trazem, às vezes, menos decisões que o tamanho pedido (50 por padrão, `tamanho_pagina`): o total de páginas é o da divisão, mas uma página pode vir com 6 ou 8.

A coluna `texto` traz o conteúdo do documento, em geral a ementa; `id_arquivo` é o código do arquivo do inteiro teor no Projudi.

```ipython3
print(df["texto"].iloc[0][:500])
```

```myst-ansi
EMENTA: JUIZADO ESPECIAL CÍVEL. RECURSO INOMINADO. DIREITO DO CONSUMIDOR. CONTRATO DE ASSESSORIA PARA RENEGOCIAÇÃO DE FINANCIAMENTO DE VEÍCULO. GARANTIA DE QUITAÇÃO E ORIENTAÇÃO PARA OCULTAR O BEM ALIENADO FIDUCIARIAMENTE. FALHA NA PRESTAÇÃO DO SERVIÇO E PRÁTICA ABUSIVA. TERMO DE CIÊNCIA QUE NÃO AFASTA A RESPONSABILIDADE DO FORNECEDOR. CLÁUSULA DE RETENÇÃO INTEGRAL DOS VALORES PAGOS. ABUSIVIDADE. RESTITUIÇÃO SIMPLES DEVIDA. AJUIZAMENTO E EFETIVAÇÃO DA BUSCA E APREENSÃO DO VEÍCULO. PRIVAÇÃO DO US
```

### Filtros

Os filtros são argumentos nomeados e reproduzem os seletores do formulário:

- `segundo_grau` e `turmas_recursais`: os dois vêm por padrão, e `False` deixa um deles de fora; a coluna `instancia` diz de quem é cada decisão;
- `id_area`: `0` todas, `1` cível, `2` criminal;
- `id_serventia_subtipo`: o órgão (`14` Câmaras Cíveis, `20` Câmaras Criminais);
- `numero_processo`, `data_publicacao_inicio` e `data_publicacao_fim`.

A combinação que o formulário não monta (a área cível nas Turmas Recursais, por exemplo) levanta `ValidationError` antes de abrir o Chrome. A data da página é a do julgamento, mas o formulário filtra pela data de publicação.

```ipython3
df_criminal = tjgo.cjsg("dano moral", paginas=1, turmas_recursais=False, id_area=2)
df_criminal["orgao_julgador"].value_counts()
```

## Download e leitura separados

`cjsg_download` devolve o HTML de cada página, como o portal o mandou, e `cjsg_parse` o lê. É útil para guardar as respostas originais. Com `retomada="pasta"`, as páginas ficam gravadas numa pasta, e a mesma chamada, repetida depois de uma falha, pede só as que faltam.

```ipython3
brutos = tjgo.cjsg_download("usucapião extraordinária", paginas=1)
print(type(brutos), len(brutos), "página(s);", len(brutos[0]), "caracteres na primeira")
tjgo.cjsg_parse(brutos)[["processo", "orgao_julgador", "data_julgamento"]].head(3)
```

```myst-ansi
<class 'list'> 1 página(s); 142128 caracteres na primeira
```
