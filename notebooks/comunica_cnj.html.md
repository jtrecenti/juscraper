# ComunicaCNJ: comunicações processuais do CNJ

O [ComunicaCNJ](https://comunica.pje.jus.br/) é o serviço do CNJ que reúne as comunicações processuais que os tribunais publicam (intimações, editais e outros avisos), vindas do PJe e de outros sistemas. O método `listar_comunicacoes` consulta a API pública do serviço (o endereço que entrega os dados prontos para programas). A busca pode ser por termo livre (`pesquisa`), pelo número do processo (`numero_processo`) ou pelos dois, e pode ficar restrita a um intervalo de datas de disponibilização.

## Busca de um termo num dia

```ipython3
import juscraper as jus

comunica = jus.scraper("comunica_cnj")
```

```ipython3
df = comunica.listar_comunicacoes(
    "tutela",
    paginas=range(1, 3),
    data_disponibilizacao_inicio="2025-03-10",
    data_disponibilizacao_fim="2025-03-10",
    itens_por_pagina=5,
)
print(df.shape)
df[["processo", "siglaTribunal", "tipoComunicacao", "data_disponibilizacao"]]
```

```myst-ansi
(10, 24)
```

```myst-ansi
Baixando páginas ComunicaCNJ: 100%|██████████| 2/2 [00:00<00:00,  3.34it/s]
```

`itens_por_pagina` vai de 5 a 100 (padrão 100). As datas aceitam o formato ISO (`2025-03-10`) ou o brasileiro (`10/03/2025`), e cada limite do intervalo pode ser usado sozinho.

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

As colunas reproduzem os `items` da resposta da API, menos o número do processo, que sai em `processo`, no formato CNJ. `texto` traz o texto integral da comunicação, e `link`, o endereço do documento no sistema do tribunal. `meiocompleto` diz o canal em que a comunicação foi publicada: o Diário de Justiça Eletrônico Nacional (`meio` `"D"`) ou a Plataforma Nacional de Editais (`"E"`).

```ipython3
print(df.iloc[0]["texto"][:500])
```

```myst-ansi
PODER JUDICIÁRIO  JUSTIÇA DO TRABALHO  TRIBUNAL REGIONAL DO TRABALHO DA 11ª REGIÃO  1ª VARA DO TRABALHO DE LÁBREA   0000023-37.2025.5.11.0551  : MARIA DE FATIMA BATISTA DO NASCIMENTO  : PORTO SERVICOS PROFISSIONAIS,CONSTRUCOES E MANUTENCAO LTDA E OUTROS (1)  INTIMAÇÃO  Fica V. Sa. intimado para tomar ciência da Decisão ID f4bba3c proferida nos autos.  DECISÃO MARIA DE FATIMA BATISTA DO NASCIMENTO ajuizou RECLAMAÇÃO TRABALHISTA em face de PORTO SERVIÇOS PROFISSIONAIS,CONSTRUÇÕES E MANUTENÇÃO LTDA
```

## Todas as comunicações de um processo

O termo livre não encontra um processo pelo número: use `numero_processo`, com ou sem pontos e traços.

```ipython3
numero = df["processo"].iloc[0]
df_processo = comunica.listar_comunicacoes(numero_processo=numero, paginas=1)
print(numero, df_processo.shape)
df_processo[["data_disponibilizacao", "siglaTribunal", "tipoComunicacao", "orgao_julgador"]].head()
```

```myst-ansi
0000023-37.2025.5.11.0551 (22, 24)
```

## Teto de resultados e divisão por data

A API para de contar em 10.000 resultados. Com `paginas=None` (todas as páginas) e uma contagem nesse teto, `listar_comunicacoes` divide a busca ao meio pela data de disponibilização até que cada janela de datas fique abaixo do teto. Depois, baixa todas as janelas e tira as comunicações repetidas entre elas (`auto_chunk=True`, o padrão). A primeira divisão emite um `UserWarning` (um aviso do Python) com o número mínimo de requisições, porque um termo amplo pode demorar muito. Com `paginas` explícito, como nas células acima, só essas páginas são pedidas. Use uma janela de datas estreita, como aqui, para manter a coleta pequena.

Se uma requisição falha depois de outras páginas já lidas, `ColetaParcialError` traz o que foi baixado em `.resultado`, e a mensagem diz quais páginas ou intervalos de datas faltam. Para retomar uma coleta longa depois de uma interrupção, passe uma pasta em `retomada=`; veja [Coleta com retomada](../api-conventions.html.md#coleta-retomavel-retomada), nas convenções da API.
