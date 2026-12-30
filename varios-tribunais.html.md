# Buscar em vários tribunais

`jus.cjsg` faz a mesma busca de jurisprudência em vários tribunais e devolve uma tabela só, com a coluna `tribunal` dizendo de onde veio cada decisão. `jus.cjpg` faz o mesmo com as sentenças de primeiro grau (ver [Sentenças: `jus.cjpg`](), abaixo):

```python
import juscraper as jus

df = jus.cjsg(
    ["tjsp", "tjpr", "tjsc"],
    "dano moral",
    data_julgamento_inicio="01/01/2025",
    data_julgamento_fim="31/01/2025",
)
df.groupby("tribunal").size()
```

Por dentro, ele chama o `cjsg` de cada tribunal (`jus.scraper("tjsp").cjsg(...)`), um por vez, na ordem da lista, e junta as tabelas. Vale para os 27 tribunais com `cjsg` (ver [Tribunais e agregadores](tribunais.html.md)). O STF e o Falcão buscam jurisprudência por `listar_decisoes` e ficam de fora.

## Todos os tribunais

Com `"todos"` no lugar da lista, a busca vai a todos os raspadores que têm o método, na ordem de `jus.scraper`, com os que podem abrir o Chrome da máquina (TJGO, TSE e TJMS) no fim:

```python
df = jus.cjsg("todos", "dano moral", paginas=1)
df = jus.cjpg("todos", "dano moral", paginas=1)
```

Na lista explícita, o filtro que algum tribunal não tem, ou a chamada que o schema de algum tribunal recusa, levanta `ValueError` antes de qualquer pedido (ver abaixo). Com `"todos"`, esses tribunais saem da busca, e um `UserWarning` diz quais e por quê; o `ValueError` só sai quando nenhum tribunal aceita a chamada:

```python
df = jus.cjsg("todos", "dano moral", data_julgamento_inicio="01/01/2025", paginas=1)
# UserWarning: jus.cjsg('todos'): ficam de fora os tribunais sem o filtro:
# data_julgamento_inicio (TJBA, TJMT, TJPI, TJRJ, TJGO).
# UserWarning: jus.cjsg('todos'): ficam de fora os tribunais que recusam a chamada:
# - TJES: ... data_julgamento_* não vale no core 'pje2g', em que o portal só filtra data_juntada_*.
```

Com `"todos"`, o `cjsg` do TJGO e o do TSE abrem o Chrome da máquina, como na lista explícita, mas só no fim da busca (ver [Tribunais que abrem o Chrome]()). Sem o Chrome (ou o Chromium, ou o Edge) instalado ou sem tela, os dois falham, e a falha sai no `ColetaParcialError` do fim, com os outros coletados. Uma busca sem `paginas` em todos os tribunais baixa todas as páginas de cada um e pode levar horas: comece com `paginas=1` e use `retomada=`.

## O que vem na tabela

Abrem a tabela, nesta ordem, as colunas que existem com o mesmo nome e o mesmo tipo em quase todos os tribunais:

| Coluna            | O que é                                                                                                                                                                                        |
|-------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `tribunal`        | Sigla do tribunal, em maiúsculas (`"TJSP"`)                                                                                                                                                    |
| `processo`        | Número do processo no formato CNJ                                                                                                                                                              |
| `data_julgamento` | Data do julgamento (`datetime.date`). Vazia no TJGO e no TJPI, que só dão a da publicação                                                                                                      |
| `data_publicacao` | Data da publicação (`datetime.date`)                                                                                                                                                           |
| `classe`          | Classe processual, como o portal a escreve                                                                                                                                                     |
| `assunto`         | Assunto do processo, como o portal o escreve. No eSAJ, sai do texto “Classe/Assunto” quando ele se separa sem adivinhar (ver [Convenções da API](api-conventions.html.md)) |
| `orgao_julgador`  | Câmara, turma ou órgão que julgou                                                                                                                                                              |
| `instancia`       | De quem é a decisão: `"segundo_grau"` ou `"turma_recursal"`                                                                                                                                    |
| `tipo_decisao`    | O que ela é: `"acordao"`, `"monocratica"`, `"sentenca"` ou outro da [lista de tipos]()                                                                                                         |
| `relator`         | Relator da decisão                                                                                                                                                                             |
| `ementa`          | Ementa, ou o texto que o portal chama assim                                                                                                                                                    |

Essas colunas estão sempre na tabela, mesmo vazias. O tribunal que não traz uma delas fica com ela vazia (`None`, ou `NaT` nas datas). Depois delas vêm as colunas próprias de cada tribunal, vazias nas linhas dos outros: nada do que o `cjsg` do tribunal devolve se perde.

Mesmo nome não quer dizer mesmo valor. A classe sai “Apelação Cível” num tribunal, “APELAÇÃO CÍVEL” em outro e “AC - Apelação Cível” num terceiro, e a `ementa` de alguns portais traz a decisão inteira (o do TJBA, nas Turmas Recursais, por exemplo). Confira os valores antes de comparar tribunais.

Quase toda busca mistura as decisões do tribunal com as das turmas recursais dos juizados. A coluna `instancia` diz de quem é cada uma, com os mesmos valores em todo tribunal estadual, no TRF2, no TRF3 e no TRF4: `"segundo_grau"` ou `"turma_recursal"`. Para tirar as das turmas:

```python
df = df[df["instancia"] != "turma_recursal"]
```

A coluna sai vazia quando a decisão não é de nenhuma das duas ou o portal não diz de quem ela é, e o filtro acima mantém essas linhas; `df["instancia"] == "segundo_grau"` as perde. O caso maior é o TJPB, em que ela sai vazia em toda linha (ver [Convenções da API](api-conventions.html.md)). No STM e no TSE, que não têm turma recursal, ela também sai vazia.

<a id="tipos-de-decisao"></a>

### Os tipos de decisão

A coluna `tipo_decisao` diz o que é cada documento, com os mesmos valores em todo tribunal. Quase tudo é acórdão, decisão monocrática ou sentença; os outros valores separam o que alguns portais publicam na mesma busca:

| Valor                   | O que é                                                                                                                                                      | Onde aparece                       |
|-------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------|
| `acordao`               | Decisão colegiada                                                                                                                                            | Todos os que dizem o tipo          |
| `monocratica`           | Decisão de um só relator, no 2º grau, nas turmas recursais ou nos tribunais eleitorais                                                                       | Quase todos                        |
| `sentenca`              | Sentença do 1º grau                                                                                                                                          | TJRN, TJRO, TJSC, TJTO, TRF2 e TSE |
| `decisao_primeiro_grau` | Decisão do juiz de 1º grau que não é sentença. No TJSC, inclui os despachos, que o portal não separa                                                         | TJRN, TJRO e TJSC                  |
| `decisao_presidencia`   | Decisão da Presidência ou da Vice-Presidência do tribunal, que o portal põe à parte das monocráticas. No TJSC, no TRF2 e no TRF4, também inclui os despachos | TJDFT, TJMG, TJSC, TRF2 e TRF4     |
| `admissibilidade`       | Decisão que admite ou não um recurso                                                                                                                         | TJRS                               |
| `termo_audiencia`       | Termo de audiência do 1º grau                                                                                                                                | TJSC                               |
| `decisao_sem_resolucao` | “Decisão sem resolução”, o nome que o portal do TSE dá                                                                                                       | TSE                                |
| `resolucao`             | “Resolução”                                                                                                                                                  | TSE                                |
| `sumula`                | Enunciado de súmula do tribunal                                                                                                                              | TJPI                               |
| `tese`                  | Tese de turma de uniformização                                                                                                                               | TJPI                               |
| `ementa`                | Só a ementa de um julgamento, num documento à parte                                                                                                          | TJRO e turmas recursais do TJMG    |
| `relatorio`             | Só o relatório                                                                                                                                               | TJRO                               |
| `voto`                  | Só um voto, inclusive o vencedor                                                                                                                             | TJRO e turmas recursais do TJMG    |
| `ata`                   | Ata da sessão de julgamento                                                                                                                                  | Turmas recursais do TJMG           |

Os quatro últimos são partes de um julgamento, e o mesmo acórdão pode ocupar mais de uma linha. No TJRO, a busca padrão traz a ementa e o acórdão em linhas separadas. A súmula, a tese e o termo de audiência também não são decisão de um processo. Escolha os tipos que a pesquisa conta ou tire os que ela não conta:

```python
df[df["tipo_decisao"] == "acordao"]  # só os acórdãos

fora = ["ementa", "relatorio", "voto", "ata", "sumula", "tese", "termo_audiencia"]
df[~df["tipo_decisao"].isin(fora)]  # só decisões, e as linhas sem tipo
```

Em dois tribunais, os dois filtros tiram mais do que linhas repetidas:

- nas turmas recursais do TJMG, a parte pode ser o único documento do julgamento. Até 2018, há processos só com o voto e a ata: para não perdê-los, conte processos, e não linhas;
- no TJRO, o texto da ementa só vem na linha `ementa`, e a do acórdão tem a coluna `ementa` vazia. Para ter os dois, junte as linhas antes de filtrar, como explica o `cjsg` do [TJRO](tribunais/tjro.html.md).

O juscraper não deduz o tipo pela classe nem pelo texto. A coluna sai vazia quando o portal não o diz ou quando o rótulo dele não basta, e o segundo filtro acima mantém essas linhas, que o primeiro perde:

- em toda linha do TJGO e do STM, cuja busca não diz o tipo;
- nas bases antigas do TJES (os `core` `legado` e `turma_recursal_legado`), que também não dizem;
- nas decisões do TJBA que vieram do SAJ e que o portal chama de monocráticas: todas as conferidas eram acórdãos (ver [Condutas dos sistemas](condutas-dos-sistemas.html.md));
- no documento com um nome que o juscraper não conhece.

O nome que o portal dá ao documento continua na tabela, na coluna própria de cada tribunal: `tipo_decisao_portal` (TJBA, TJPR, TJRN e TSE), `tipo` (TJMT, TJPA, TJPI e TJRO) ou `tipo_documento` (TJMG, TJRJ, TJRS, TJSC, TRF2, TRF4 e o eproc do TJSP).

No TJRS, a sigla cobre três origens, que a coluna `nome_tribunal`, a mesma do `cjsg` do TJRS, separa: “Tribunal de Justiça do RS” (`instancia` `"segundo_grau"`), “Turmas Recursais” (`"turma_recursal"`) e “Tribunal de Alçada do RS”, o tribunal extinto em 1998, com `instancia` vazia. Numa busca por “dano” sem filtro, em 24/12/2026, eram 1.135.962, 400.144 e 7.502 decisões. Para ficar só com o 2º grau do TJ, filtre `instancia == "segundo_grau"`.

## Os parâmetros

`jus.cjsg` aceita só os parâmetros que querem dizer o mesmo em todo tribunal:

- `pesquisa`: o termo de busca, enviado a cada portal do jeito que ele o recebe (ver a tabela abaixo);
- `paginas`: as páginas de cada tribunal; `None` (o padrão) baixa todas;
- `data_julgamento_inicio` e `data_julgamento_fim`;
- `data_publicacao_inicio` e `data_publicacao_fim`;
- `retomada`: a pasta da coleta retomável (ver abaixo);
- `count_only`: `True` conta as decisões sem baixá-las (ver [Contar antes de baixar]()).

`classe`, `relator` e `orgao_julgador` ficam de fora de propósito. O nome é o mesmo, mas o valor não: o eSAJ recebe o código da lista do portal (`listar_classes()`), o TJPE recebe o código CNJ da classe, outros portais recebem o nome, e o TJMG recebe uma lista de nomes. Para usar esses filtros, chame o `cjsg` de cada tribunal com o valor que ele entende e junte as tabelas:

```python
import pandas as pd

tjsp = jus.scraper("tjsp").cjsg("dano moral", classe="1234", paginas=1)  # id de listar_classes()
tjpe = jus.scraper("tjpe").cjsg("dano moral", classe="198", paginas=1)  # código CNJ da apelação cível
df = pd.concat([tjsp.assign(tribunal="TJSP"), tjpe.assign(tribunal="TJPE")], ignore_index=True)
```

<a id="contar-antes-de-baixar"></a>

## Contar antes de baixar

Com `count_only=True`, `jus.cjsg` e `jus.cjpg` só perguntam a cada portal quantas decisões a busca tem, e devolvem uma linha por tribunal:

```python
jus.cjsg(["tjdft", "tjba", "tjpe"], "dano moral", count_only=True)
```

| tribunal   |   total | limite   | ressalva                                                 |
|------------|---------|----------|----------------------------------------------------------|
| TJDFT      |  178883 | exato    |                                                          |
| TJBA       | 1091994 | maximo   | O TJBA conta em dobro muitas decisões de 2015 a 2023 (…) |
| TJPE       |   10000 | minimo   | (o portal para de contar em 10.000)                      |

`limite` diz o quanto o número vale como previsão da coleta: `"exato"`, `"minimo"` (a coleta traz ao menos isso), `"maximo"` (isso ou menos) ou `"aproximado"`. `ressalva` diz por quê. Os casos de cada tribunal e o número de pedidos estão em [Convenções da API](api-conventions.html.md#contagem-antes-da-coleta-count-only).

**Os totais lado a lado não comparam os tribunais.** Eles servem para planejar a coleta, e não para dizer que um tribunal decide mais que outro sobre o tema: uns portais incluem as monocráticas e as turmas recursais, outros não, e cada um lê o termo de um jeito. `jus.cjsg` emite aqui o mesmo `EscoposDiferentesWarning` da busca (ver [Um portal não é igual ao outro]()).

`paginas` e `retomada` são ignorados, com aviso. O tribunal que falha sai no `ColetaParcialError` do fim, com as contagens dos outros em `.resultado`.

## O que é conferido antes do primeiro pedido

Antes de ir a qualquer portal, `jus.cjsg` confere a chamada em todos os tribunais da lista e, se algum a recusa, levanta `ValueError` sem ter feito pedido nenhum:

- o filtro que algum tribunal não tem. Não têm data de julgamento o TJBA, o TJGO, o TJMT, o TJPI e o TJRJ; não têm data de publicação o TJES, o TJPB, o TJPE, o TJRJ, o TJRN, o TJRO, o TJSP e o TJTO. A mensagem diz quais tribunais da lista não têm o filtro, e nenhum filtro é ignorado em silêncio;
- a data de julgamento no TJES, que nas bases do PJe só filtra a da juntada: use `data_juntada_*` no `cjsg` dele;
- o termo de busca que o portal exige (o TJPI e o TJRJ, por exemplo, recusam a busca sem termo; o TSE a aceita com uma data);
- o formato e a ordem das datas;
- as demais regras do schema de cada tribunal.

Algumas regras o raspador só confere na hora de baixar, e elas saem na vez do tribunal, antes do pedido dele, como falha daquele tribunal, com os outros coletados (ver abaixo):

- no eSAJ (TJAC, TJAL, TJAM, TJCE e TJMS), o período de publicação de no máximo 1 ano;
- no eSAJ e no TJSP, `paginas` com período de julgamento de mais de 1 ano (o eSAJ divide esse período em anos, e `paginas` ficaria ambíguo), também quando só o início é informado e está a mais de 1 ano de hoje;
- a página além do teto do portal (como as 10.000 primeiras decisões do TJBA).

## Quando um tribunal falha

A falha de um tribunal não descarta os outros. `jus.cjsg` segue para o próximo e, no fim, levanta `ColetaParcialError`, que traz a tabela do que deu certo em `.resultado`, inclusive o que o tribunal que falhou baixou antes de falhar:

```python
from juscraper.core.exceptions import ColetaParcialError

try:
    df = jus.cjsg(["tjsp", "tjrj", "tjpr"], "dano moral", paginas=range(1, 4))
except ColetaParcialError as erro:
    print(erro)          # quais tribunais falharam e por quê
    df = erro.resultado  # o que foi coletado
```

## Coleta retomável

Com `retomada=`, cada tribunal grava as páginas na subpasta com a sigla dele (`coleta/tjsp`, `coleta/tjpr`). Se a coleta cair no meio, repita a mesma chamada com a mesma pasta: cada tribunal baixa só o que falta, e o que já terminou não é pedido de novo.

```python
df = jus.cjsg(["tjsp", "tjpr"], "dano moral", retomada="coleta")
```

## Um portal não é igual ao outro

A mesma chamada não compara universos iguais. Cada tribunal mantém o escopo padrão do próprio portal, e `paginas=1` não traz o mesmo número de decisões em todos. As contagens por tribunal, como as de `df.groupby("tribunal").size()`, não são comparáveis: com dois ou mais tribunais de escopo diferente, `jus.cjsg` emite um `EscoposDiferentesWarning` (subclasse de `UserWarning`, em `juscraper.common.exceptions`), que agrupa os tribunais pelo que incluem (monocráticas, turmas recursais) e por como leem o termo.

Com mais de uma palavra em `pesquisa`, uns portais trazem as decisões com todas elas, e outros, com qualquer uma. O aviso diz quais. Para buscar uma expressão com o mesmo sentido em quase todos, ponha-a entre aspas (`'"dano moral"'`); no TJPB, as aspas não mudam a busca. As medições estão em [Duas palavras: as duas, ou qualquer uma](condutas-dos-sistemas.html.md#duas-palavras-as-duas-ou-qualquer-uma).

A tabela resume o escopo que cada raspador declara:

| Tribunal         | O que a busca traz por padrão                                                                                                                                                                                                                                                                      | Decisões por página   | Como `pesquisa` é lida                                                                                                         |
|------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------|--------------------------------------------------------------------------------------------------------------------------------|
| TSE              | Só o TSE, sem os TREs (`tribunal`): acórdãos e resoluções (`tipo_decisao`)                                                                                                                                                                                                                         | 250                   | Na ementa; todas as palavras; `AND`, `OR`, `NOT` e aspas                                                                       |
| STM              | Sem filtro de tipo                                                                                                                                                                                                                                                                                 | 200                   | Na ementa; todas as palavras; `E`, `OU`, `NÃO`, aspas, `*` e `?`; com data, a expressão exata                                  |
| TJAC, TJAL, TJCE | Só acórdãos, do 2º grau e das turmas recursais (`tipo_decisao`, `segundo_grau`, `turmas_recursais`)                                                                                                                                                                                                | 20                    | No texto da decisão, com sinônimos; todas as palavras; aspas buscam a frase exata                                              |
| TJAM             | Só acórdãos, do 2º grau e das turmas recursais (`tipo_decisao`, `segundo_grau`, `turmas_recursais`)                                                                                                                                                                                                | 10                    | No texto da decisão, com sinônimos; todas as palavras; aspas buscam a frase exata                                              |
| TJBA             | Acórdãos do 2º grau e das turmas recursais (`segundo_grau`, `turmas_recursais`), inclusive os do SAJ, que o portal rotula de monocráticas; sem termo de busca, também as monocráticas do PJe. Só o que tem esse rótulo, com `tipo_acordaos=False`; sem ele, com `tipo_decisoes_monocraticas=False` | 250                   | Qualquer uma das palavras; `AND` exige todas, e aspas buscam a frase exata. `E` não liga as palavras                           |
| TJDFT            | Acórdãos e monocráticas, também das turmas recursais; com `data_julgamento_*`, só acórdãos                                                                                                                                                                                                         | 40                    | Na ementa, com sinônimos; todas as palavras; aspas buscam a frase exata                                                        |
| TJES             | Só acórdãos do PJe, do 2º grau e das turmas recursais (`core`, `segundo_grau`, `turmas_recursais`)                                                                                                                                                                                                 | 250                   | Qualquer uma das palavras; `AND` exige todas, e aspas (ou `busca_exata`) buscam a frase exata. `E` não liga as palavras        |
| TJGO             | Todas as instâncias do seletor, com as turmas recursais (`segundo_grau`, `turmas_recursais`), sem dizer o tipo da decisão                                                                                                                                                                          | 50                    | Todas as palavras; aspas buscam a frase exata                                                                                  |
| TJMG             | Só acórdãos de 2º grau, com um aviso de que as turmas recursais ficam de fora; elas, as monocráticas e a Vice-Presidência, com `base` no `cjsg` do TJMG                                                                                                                                            | 50                    | Na ementa; todas as palavras; aspas buscam a frase exata                                                                       |
| TJMS             | Só acórdãos, do 2º grau e das turmas recursais (`tipo_decisao`, `segundo_grau`, `turmas_recursais`)                                                                                                                                                                                                | 100                   | No texto da decisão, com sinônimos; todas as palavras; aspas buscam a frase exata                                              |
| TJMT             | Só acórdãos, do 2º grau e das turmas recursais (`tipo_consulta`), com um aviso de quantas monocráticas ficam de fora                                                                                                                                                                               | 10                    | No documento, sem sinônimos; não medido se exige todas as palavras                                                             |
| TJPA             | Acórdãos e monocráticas, do 2º grau e das turmas recursais (`segundo_grau`, `turmas_recursais`)                                                                                                                                                                                                    | 100                   | Na ementa e no inteiro teor; qualquer uma das palavras; `E` exige todas                                                        |
| TJPB             | Só acórdãos (`decisoes`), das turmas recursais, do Pleno e das câmaras, sem dizer de quem é cada um; `ementa` cortada em 500 caracteres                                                                                                                                                            | 10                    | Na ementa; todas as palavras, em qualquer ordem, também entre aspas                                                            |
| TJPE             | Só acórdãos, do 2º grau e das turmas recursais (`tipo_decisao`)                                                                                                                                                                                                                                    | 100                   | Todas as palavras; `E`, `OU`, `NAO`, `PROX`, aspas e `*`, até 100 caracteres                                                   |
| TJPI             | Acórdãos, decisões terminativas (monocráticas), súmulas e teses, também das turmas recursais                                                                                                                                                                                                       | 25                    | Todas as palavras; aspas buscam a frase exata                                                                                  |
| TJPR             | Acórdãos e monocráticas, também das turmas recursais, sem os precedentes da Corte IDH; com termo de busca, ficam de fora as monocráticas sem ementa (`buscar_em="inteiro_teor"`, no `cjsg` do TJPR, as traz)                                                                                       | até 50                | Na ementa; todas as palavras; aspas buscam a frase exata                                                                       |
| TJRJ             | Acórdãos e monocráticas, da 2ª instância e das turmas recursais (`segundo_grau`, `turmas_recursais`), de todas as competências (`competencia`) e de todos os anos (`ano_inicio`, `ano_fim`); `paginas` vale para cada instância e competência                                                      | 10                    | Todas as palavras; aspas buscam a frase exata                                                                                  |
| TJRN             | Tudo: acórdãos, monocráticas e sentenças, de 1º e 2º grau; na ementa, na prática, acórdãos (`buscar_em`)                                                                                                                                                                                           | 10                    | Na ementa; todas as palavras, menos “e” e “ou” minúsculos, que o portal ignora; aspas buscam a frase exata                     |
| TJRO             | Ementas e acórdãos de 2º grau e das turmas recursais (`tipo`), cada um numa linha: o acórdão inteiro sai em `inteiro_teor`, com `ementa` vazia                                                                                                                                                     | 100                   | Qualquer uma das palavras; `AND` exige todas, e aspas (ou `termo_exato`) buscam a frase exata. `E` não liga as palavras        |
| TJRR             | Acórdãos e monocráticas, também da Turma Recursal                                                                                                                                                                                                                                                  | até 20                | Na ementa; todas as palavras; aspas buscam a frase exata                                                                       |
| TJRS             | Sem filtro de tipo nem de instância: inclui as Turmas Recursais (cerca de um quarto) e o antigo Tribunal de Alçada, separados em `instancia` e em `nome_tribunal`                                                                                                                                  | 10                    | Na ementa; todas as palavras; aspas buscam a frase exata, e aspas sem fechar dão erro do portal                                |
| TJSC             | Todos os tipos, inclusive das turmas recursais (`segundo_grau`, `turmas_recursais`); na ementa, na prática, acórdãos (`buscar_em`)                                                                                                                                                                 | 100                   | Na ementa; todas as palavras; aspas buscam a frase exata                                                                       |
| TJSP             | Só acórdãos, do 2º grau e do Colégio Recursal, só do eSAJ (`tipo_decisao`, `segundo_grau`, `turmas_recursais`, `fonte`)                                                                                                                                                                            | 20                    | No acórdão e na ementa, até 120 caracteres; todas as palavras; aspas buscam a frase exata                                      |
| TJTO             | Só acórdãos, do 2º grau e das turmas recursais (`tipo_documento`, `segundo_grau`, `turmas_recursais`)                                                                                                                                                                                              | 100                   | No documento, e só na ementa com `soementa`; qualquer uma das palavras; `E` ou `AND` exige todas, e aspas buscam a frase exata |
| TRF2             | Todos os tipos, do 2º grau e das turmas recursais (`segundo_grau`, `turmas_recursais`), desde maio de 2018                                                                                                                                                                                         | 500                   | No inteiro teor, e só na ementa ou no caput com `buscar_em`; todas as palavras; aspas buscam a frase exata                     |
| TRF3             | Só acórdãos (`base`), do TRF3 e das turmas recursais (`segundo_grau`, `turmas_recursais`), uma busca para cada                                                                                                                                                                                     | 50                    | No documento; todas as palavras; aspas buscam a frase exata, e valem os operadores do portal                                   |
| TRF4             | Todos os tipos, do 2º grau e das turmas recursais (`segundo_grau`, `turmas_recursais`), desde 1989                                                                                                                                                                                                 | 500                   | No inteiro teor, e só na ementa ou no caput com `buscar_em`; todas as palavras; aspas buscam a frase exata                     |

Para mudar o escopo de um tribunal (incluir as monocráticas, deixar as turmas recursais de fora, só alguns anos no TJRJ), use o `cjsg` dele com o filtro próprio, descrito na página do tribunal e em [Filtros](filtros.html.md), e junte a tabela com `pd.concat`.

### Tribunais que abrem o Chrome

O `cjsg` do TJGO e o do TSE abrem o Chrome da máquina numa janela, para gerar o token do captcha do portal. Precisam do Chrome (ou do Chromium, ou do Edge) instalado e de tela (ver [Instalação](setup.html.md)). `jus.cjsg` fecha o Chrome quando termina a vez de cada um. Numa coleta longa em vários tribunais, ponha esses dois no fim da lista, se for deixar a coleta rodando sem acompanhar.

## Sentenças: `jus.cjpg`

`jus.cjpg` faz com o `cjpg` o que `jus.cjsg` faz com o `cjsg`: a mesma chamada em cada tribunal, um por vez, a coluna `tribunal`, a conferência antes do primeiro pedido, o `ColetaParcialError` quando um tribunal falha, a `retomada` com uma subpasta por tribunal e `"todos"`. Têm `cjpg` o TJSP, o TJMS, o TJES, o TJMG, o TJTO e o TRF4.

```python
df = jus.cjpg(
    ["tjsp", "tjes", "tjto"],
    "dano moral",
    data_inicio="01/01/2025",
    data_fim="31/01/2025",
)
```

Aceita `pesquisa`, `paginas`, `data_inicio`, `data_fim`, `retomada` e `count_only`. O período tem nome neutro porque cada portal filtra uma data diferente (ver a tabela abaixo). Os filtros próprios de cada portal (`classe`, `vara` e `assunto` com os ids do eSAJ, `comarca` no TJES e no TJMG, `tipo_documento` no TJTO, `fonte="eproc"` no TJSP) ficam no `cjpg` de cada tribunal, cuja tabela se junta às outras com `pd.concat`.

Abrem a tabela, nesta ordem:

| Coluna            | O que é                                                      |
|-------------------|--------------------------------------------------------------|
| `tribunal`        | Sigla do tribunal, em maiúsculas (`"TJSP"`)                  |
| `processo`        | Número do processo no formato CNJ                            |
| `data_julgamento` | Data da sentença (`datetime.date`), onde o portal a dá       |
| `classe`          | Classe processual, como o portal a escreve                   |
| `assunto`         | Assunto do processo, como o portal o escreve                 |
| `orgao_julgador`  | A vara                                                       |
| `relator`         | O magistrado que assinou                                     |
| `comarca`         | A comarca, no eSAJ e no TJES                                 |
| `inteiro_teor`    | A sentença inteira, do cabeçalho à assinatura; vazia no TJMG |

Nem todo portal dá a data da sentença. O eSAJ (TJSP e TJMS) só dá a da disponibilização, em `data_disponibilizacao`, que pode vir dias depois: numa sentença de 17/04/2026 do TJSP, a disponibilização é de 21/04/2026. O TJES só dá a da juntada do documento ao processo, em `dt_juntada`. Nos dois, `data_julgamento` fica vazia, e a data que o portal dá vem na coluna com o próprio nome, depois das comuns. O TJMG só dá a da publicação, em `data_publicacao`. Pelo mesmo motivo, `data_inicio` e `data_fim` valem para datas diferentes em cada portal:

| Tribunal   | O que a busca traz por padrão                                                                                            |   Decisões por página | A que data `data_inicio` e `data_fim` se aplicam               |
|------------|--------------------------------------------------------------------------------------------------------------------------|-----------------------|----------------------------------------------------------------|
| TJSP       | Sentenças do eSAJ; as do eproc só com `fonte="eproc"` ou `"ambos"` no `cjpg` do TJSP                                     |                    10 | À disponibilização, o `data_disponibilizacao_*` do `cjpg` dele |
| TJMS       | Sentenças do eSAJ                                                                                                        |                    10 | À disponibilização, o `data_disponibilizacao_*` do `cjpg` dele |
| TJES       | Decisões do PJe de 1º grau (core `pje1g`)                                                                                |                   250 | À juntada, o `data_juntada_*` do `cjpg` dele                   |
| TJMG       | Sentenças, quase só antigas (71.112 de “dano moral” publicadas em 2016 e 3 em 2025), sem o texto                         |                    50 | À publicação, o `data_publicacao_*` do `cjpg` dele             |
| TJTO       | Sentenças; as decisões do juiz fora da sentença, como as liminares, só com `tipo_documento="decisoes"` no `cjpg` do TJTO |                   100 | À data do julgamento                                           |
| TRF4       | As poucas sentenças das varas federais que o portal publica (279 em 26/12/2026, 266 delas de 2026)                       |                   500 | À data do julgamento                                           |

O portal do TJTO guarda as turmas recursais junto do 1º grau. O `cjpg` tira da tabela as poucas decisões delas que vêm com as sentenças, e por isso uma página pode ter menos de 100 linhas; elas saem no `cjsg` do TJTO, com `segundo_grau=False`.

O TJMG não mostra o texto da sentença na busca: baixe o arquivo de cada linha com `jus.scraper("tjmg").baixar_sentencas(tabela)`. O portal dele pede captcha (extra `captcha`, ver [Instalação](setup.html.md)) e exige `pesquisa`.

O eSAJ recusa a busca de sentenças sem nenhum critério (“Preencha ao menos um campo de pesquisa.”): `jus.cjpg` com `pesquisa` vazia e sem data levanta `ValueError` antes de qualquer pedido, e, com `"todos"`, deixa o TJSP e o TJMS de fora, com aviso.

## Juntar com outras fontes: o caso TJSP e Comunica CNJ

O pedido que deu origem a `jus.cjsg` (#12) juntava acórdãos do TJSP com as comunicações do Comunica CNJ. Em abril de 2025, isso pedia trocar nomes de coluna à mão:

```python
df['id'] = df['id'].fillna(df['cd_processo'])
df['numero_processo'] = df['numero_processo'].fillna(df['id_processo'])
df['texto'] = df['texto'].fillna(df['decisao'])
df['nomeClasse'] = (df['classe'].fillna('') + ' ' + df['assunto'].fillna('')).str.strip()
df['nomeOrgao'] = (df['foro'].fillna('') + ' ' + df['vara'].fillna('')).str.strip()
df = df.drop(columns=['cd_processo', 'id_processo', 'decisao', 'classe', 'assunto', 'foro', 'vara'])
```

Hoje o número do processo sai em `processo`, no formato CNJ, nas duas fontes, a classe em `classe` e o órgão julgador em `orgao_julgador`, e as datas saem em `datetime.date`. O Comunica CNJ não é busca de jurisprudência e não entra em `jus.cjsg`, mas a tabela dele se junta à de `jus.cjsg` com `pd.concat`:

```python
import pandas as pd

acordaos = jus.cjsg(["tjsp"], "golpe do pix", paginas=1)
comunicacoes = jus.scraper("comunica_cnj").listar_comunicacoes(
    "golpe do pix", sigla_tribunal="TJSP", paginas=1
)
df = pd.concat(
    [acordaos.assign(base="cjsg"), comunicacoes.assign(base="Comunica CNJ")],
    ignore_index=True,
)
df.groupby("processo")["base"].nunique()  # processos que aparecem nas duas bases
```

O texto não se junta sozinho, de propósito: a `ementa` do acórdão e o `texto` da comunicação são documentos diferentes, e a coluna `decisao` não quer dizer o mesmo em todos os tribunais (o dispositivo num, a certidão em outro). Escolha a coluna de texto de cada fonte na análise.
