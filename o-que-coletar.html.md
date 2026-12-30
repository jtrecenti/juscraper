# O que dá para coletar

O juscraper reúne quatro tipos de consulta. Esta página explica cada um, com o site que ele imita e o que ele devolve. Os exemplos usam o TJSP, mas os nomes são os mesmos em todos os tribunais que oferecem a consulta.

## Primeiro, um pouco de vocabulário

Um processo judicial costuma passar por mais de uma **instância** (ou **grau**):

``
- **Sentença**: a decisão do juiz de primeiro grau.
- **Acórdão**: a decisão de um grupo de desembargadores (uma câmara ou turma) no tribunal. Quando é de um desembargador sozinho, chama-se **decisão monocrática**.
- **Jurisprudência**: o conjunto das decisões de um tribunal, que ele publica num site de busca.
- **Número CNJ**: o número único do processo, no formato `NNNNNNN-DD.AAAA.J.TR.OOOO` (por exemplo, `1000149-71.2024.8.26.0346`).

## Os quatro tipos de consulta

``

### 1. Buscar decisões por tema

É a consulta mais usada em pesquisa: você escreve palavras (como no Google) e filtros, e recebe a lista de decisões que batem com a busca.

- `cjsg` busca **acórdãos** (2º grau). O nome vem de “**C**onsulta de **J**urisprudência de **S**egundo **G**rau”.
- `cjpg` busca **sentenças** (1º grau): “**C**onsulta de **J**ulgados de **P**rimeiro **G**rau”. Poucos tribunais publicam sentenças; veja quais na [tabela dos tribunais](tribunais.html.md).
- Nos agregadores e no STF, a mesma ideia tem outros nomes, como `listar_decisoes` e `listar_processos`.

![Busca de jurisprudência do TJSP](_static/prints/tjsp-cjsg.jpg)
```rst
O formulário de busca de jurisprudência do TJSP. O `cjsg` preenche estes campos, percorre todas as páginas de resultado e devolve uma tabela.
```

**O que volta:** uma tabela com uma linha por decisão. As colunas variam um pouco de tribunal para tribunal, mas quase sempre trazem o número do processo, a classe, o relator, o órgão julgador, as datas e a ementa (o resumo da decisão). Várias buscas trazem também o texto inteiro (ver a [seção 3]()).

```python
acordaos = tjsp.cjsg("dano moral", data_julgamento_inicio="01/03/2024", data_julgamento_fim="31/03/2024")
```

Para a mesma busca em vários tribunais de uma vez, numa tabela só, use `jus.cjsg` (ver [Buscar em vários tribunais](varios-tribunais.html.md)):

```python
acordaos = jus.cjsg(["tjsp", "tjpr", "tjsc"], "dano moral", data_julgamento_inicio="01/03/2024")
sentencas = jus.cjpg(["tjsp", "tjes"], "dano moral", data_inicio="01/03/2024")
```

Com `"todos"` no lugar da lista, a busca vai a todos os tribunais com o método.

### 2. Abrir processos pelo número

Quando você já sabe o número do processo (por exemplo, da coluna `processo` de uma busca), a consulta processual traz os detalhes dele: as partes, os advogados, as movimentações (o andamento, dia a dia) e as decisões.

- `cpopg` abre processos de **1º grau**: “**C**onsulta de **P**rocessos de **P**rimeiro **G**rau”.
- `cposg` abre processos de **2º grau**: “**C**onsulta de **P**rocessos de **S**egundo **G**rau”.

![Consulta processual de primeiro grau do TJSP](_static/prints/tjsp-cpopg.jpg)
```rst
A consulta processual de 1º grau do TJSP. O `cpopg` faz a mesma consulta para cada número da lista.
```

**O que volta:** como um processo tem várias partes e várias movimentações, a resposta vem em mais de uma tabela. No TJSP, por exemplo, são `basicos` (uma linha por processo encontrado), `partes`, `movimentacoes`, `audiencias` e outras, que se ligam por duas colunas, `id_cnj` (o número pedido) e `cd_processo` (o código do processo no portal). A busca de um número pode encontrar mais de um processo, como o principal e um incidente: todos trazem o mesmo `id_cnj`, e é o código que os separa. O número que não foi achado aparece em `basicos` com o motivo na coluna `motivo_falha`, para nada sumir em silêncio.

```python
processos = tjsp.cpopg(["1000149-71.2024.8.26.0346"])
```

Para uma lista de números de tribunais diferentes, `jus.cpopg` e `jus.cposg` consultam cada número no tribunal dele e juntam as respostas nas mesmas tabelas (ver [Consultar processos de vários tribunais](processos-varios-tribunais.html.md)):

```python
res = jus.cpopg(["1000149-71.2024.8.26.0346", "0800123-45.2023.4.05.8300"])
```

#### Do processo aos recursos e cumprimentos de sentença

Um processo costuma dar origem a outros, com número próprio: o cumprimento de sentença, um incidente, um agravo. No TJSP, TJAC, TJAL, TJAM, TJCE e TJMS, `vinculos` lista os que a página de 1º grau aponta, e também volta do cumprimento ao processo principal. Ele consulta também o 2º grau, onde estão a apelação e o agravo de instrumento:

```python
df = tjsp.vinculos(["1000149-71.2024.8.26.0346", "0000564-95.2025.8.26.0068"])
df[["id_cnj", "fonte", "situacao", "sentido", "tipo", "processo_vinculado"]]
```

| id_cnj                    | fonte   | situacao      | sentido   | tipo        | processo_vinculado        |
|---------------------------|---------|---------------|-----------|-------------|---------------------------|
| 1000149-71.2024.8.26.0346 | cpopg   | vinculado     | derivado  | cumprimento | 0000586-95.2025.8.26.0346 |
| 1000149-71.2024.8.26.0346 | cpopg   | vinculado     | derivado  | cumprimento | 0000788-72.2025.8.26.0346 |
| 1000149-71.2024.8.26.0346 | cposg   | vinculado     | derivado  | recurso     | 1000149-71.2024.8.26.0346 |
| 0000564-95.2025.8.26.0068 | cpopg   | vinculado     | principal | outro       | 1013762-56.2023.8.26.0068 |
| 0000564-95.2025.8.26.0068 | cposg   | nao_informado |           |             |                           |

A coluna `fonte` diz de qual consulta veio a linha: `cpopg` é a de 1º grau, e `cposg`, a de 2º. A apelação tem o mesmo número do processo, como na terceira linha; o agravo de instrumento tem número próprio, e quem pede `vinculos` do agravo recebe o processo principal. Quando dois processos têm o mesmo número, o código do portal em `id_vinculado` os separa.

A coluna `sentido` diz o que o outro processo é para o número pedido. Ela traz `relacionado` quando a página cita o outro processo sem dizer qual dos dois é o principal, como nos apensos e em “Outros números”.

A coluna `situacao` separa três respostas:

- `vinculado`: a página aponta o outro processo.
- `sem_vinculo`: a página diz, por escrito, que não há nada ligado ao processo.
- `nao_informado`: não dá para saber. A consulta falhou (o motivo fica em `motivo_falha`), o processo não está nesse sistema, a página não trouxe essa parte, ou a busca só listou processos de outro número (que saem em linhas próprias).

#### WARNING
`sem_vinculo` vale só para a consulta da coluna `fonte`. A página de 1º grau pode dizer que não há recursos quando há, porque a apelação e o agravo de instrumento costumam ficar só na consulta de 2º grau. Veja a linha do `cposg`: `nao_encontrado` em `motivo_falha` quer dizer que a consulta pública de 2º grau não mostra o número, porque não há recurso ou porque ele corre em segredo de justiça. Não conte `sem_vinculo` como “processo sem recurso”.

Em quatro tribunais que usam o PJe, `vinculos` devolve a mesma tabela, mas cada sistema mostra uma parte:

| Tribunal    | Do processo ao que saiu dele                                                                                             | De volta ao principal                                     |
|-------------|--------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------|
| TRF1 e TRF3 | só o recurso que mantém o número do 1º grau, como a apelação                                                             | sim, quando o campo “Processo referência” está preenchido |
| TRF5 e TJPE | os processos de 1º grau que citam o número em “Processo referência”, como embargos à execução e cumprimentos de sentença | sim, pelo mesmo campo                                     |

No TRF1 e no TRF3, `vinculos` consulta os dois graus, e cada número sai com pelo menos uma linha de cada um; a coluna `fonte` diz qual (`cpopg` é o 1º grau, `cposg`, o 2º). Os embargos, os cumprimentos com número próprio e os agravos de instrumento não aparecem a partir do principal. No TRF5 e no TJPE, a consulta é só do 1º grau, e a apelação e o agravo não aparecem.

Nesses quatro, `situacao` nunca sai `sem_vinculo`. O campo “Processo referência” fica vazio em parte dos processos que têm um principal, e o sistema não diz que não há. O número sem nada a mostrar sai `nao_informado`: com `motivo_falha` vazio, a consulta tem o processo e não mostra vínculo; com `nao_encontrado`, ela não tem o número, que pode não existir ou estar em segredo de justiça. No TRF5, o processo que ficou no PJe antigo sai com `motivo_falha` vazio, porque os vínculos de lá não são coletados; sem o extra `captcha`, que a consulta ao PJe antigo exige, ele sai `nao_encontrado`. No TRF1 e no TRF3, `nao_encontrado` numa só das duas linhas é comum e não gera aviso: o processo sem recurso não está no 2º grau, nem o agravo de instrumento, no 1º.

A busca do PJe não tem segunda página: mostra no máximo 30 processos no TJPE e um no TRF5. Quando há mais, `vinculos` a repete por períodos da data de autuação, com até 30 buscas a mais por número, e junta os resultados. Se ainda assim faltar algum (a data não separa os autuados no mesmo dia, o que é comum no TRF5), o número sai com os vínculos encontrados e mais uma linha `nao_informado`, e um aviso diz quais números ficaram incompletos.

Para números de tribunais diferentes, `jus.vinculos` manda cada um ao `vinculos` do tribunal dele e junta tudo numa tabela só; a página [Achar os recursos e cumprimentos de sentença de um processo](vinculos.html.md) compara o que cada tribunal mostra.

O cumprimento de sentença que corre nos mesmos autos não aparece, porque o número não muda. A busca segue um nível só: para ver o que saiu de um cumprimento, ou os embargos de declaração de um agravo, chame `vinculos` de novo com o número dele.

No TJMG, `vinculos` lê só a consulta de 2º grau (`fonte` é `cposg`). Ele traz os recursos e, quando o número pedido é o de um agravo de instrumento, o processo de onde o agravo saiu:

```python
df = tjmg.vinculos(["5000090-53.2021.8.13.0064", "0772240-74.2021.8.13.0000"])
df[["id_cnj", "sentido", "classe", "processo_vinculado", "id_vinculado"]]
```

| id_cnj                    | sentido   | classe                    | processo_vinculado        | id_vinculado           |
|---------------------------|-----------|---------------------------|---------------------------|------------------------|
| 5000090-53.2021.8.13.0064 | derivado  | Apelação Cível            | 5000090-53.2021.8.13.0064 | 1.0000.21.077223-2/003 |
| 5000090-53.2021.8.13.0064 | derivado  | Embargos de Declaração-Cv | 5000090-53.2021.8.13.0064 | 1.0000.21.077223-2/004 |
| 5000090-53.2021.8.13.0064 | derivado  | Agravo de Instrumento-Cv  | 0772240-74.2021.8.13.0000 | 1.0000.21.077223-2/001 |
| 5000090-53.2021.8.13.0064 | derivado  | Agravo de Instrumento-Cv  | 1076781-77.2021.8.13.0000 | 1.0000.21.077223-2/002 |
| 0772240-74.2021.8.13.0000 | principal |                           | 5000090-53.2021.8.13.0064 |                        |

A apelação e os embargos correm com o número do processo, e o que os distingue é o número do TJMG, em `id_vinculado`. O cumprimento de sentença, que corre no 1º grau, não aparece.

#### WARNING
No TJMG, `nao_encontrado` não quer dizer que o processo não teve recurso. Se ele só teve agravo de instrumento, que tem número próprio, a consulta pelo número do processo pode não achar nada, embora a consulta pelo número do agravo aponte o processo. A saída nunca traz `sem_vinculo`, porque o portal não declara isso.

O TRF6 também tem `vinculos`, com a mesma tabela, lida dos “Processos relacionados” da página de 1º grau:

```python
df = jus.scraper("trf6").vinculos(["1005229-55.2023.4.06.3801", "1002345-87.2022.4.06.3801"])
df[["id_cnj", "situacao", "sentido", "processo_vinculado", "relacao"]]
```

| id_cnj                    | situacao      | sentido     | processo_vinculado        | relacao                 |
|---------------------------|---------------|-------------|---------------------------|-------------------------|
| 1005229-55.2023.4.06.3801 | vinculado     | relacionado | 1004217-60.2023.4.06.0000 | Relacionado no 2o. grau |
| 1005229-55.2023.4.06.3801 | vinculado     | relacionado | 1005229-55.2023.4.06.3801 | Relacionado no 2o. grau |
| 1005229-55.2023.4.06.3801 | vinculado     | relacionado | 1002345-87.2022.4.06.3801 | Dependente              |
| 1002345-87.2022.4.06.3801 | nao_informado |             |                           |                         |

No TRF6:

- `sentido` é sempre `relacionado` e `tipo`, sempre `outro`: a página não diz qual dos dois é o principal nem a classe do outro. O texto dela fica em `relacao`.
- Como na apelação do TJSP, o próprio número pedido pode aparecer em `processo_vinculado`, com “Relacionado no 2o. grau”. É o registro do mesmo processo no 2º grau, que mantém o número.
- `sem_vinculo` nunca aparece. Quando não há relacionados, a página omite essa parte, sem dizer que não há, e o número sai `nao_informado`.

### 3. Obter o texto das decisões

O texto completo da decisão (o **inteiro teor**) chega de dois jeitos, conforme o tribunal e o tipo de decisão:

- **Na própria busca.** Vários tribunais já o mandam com o resultado, e ele sai numa coluna da tabela, quase sempre `inteiro_teor`. Não é preciso baixar mais nada.
- **Num arquivo à parte.** Em outros, a busca traz só a ementa ou o resultado do julgamento, e o texto está num arquivo, quase sempre PDF, às vezes HTML. Os métodos `baixar_*` baixam esses arquivos para uma pasta do seu computador.

A tabela [Onde está o texto inteiro das decisões](tribunais.html.md#onde-esta-o-texto-inteiro-das-decisoes) diz qual é o caso de cada tribunal, para acórdãos, monocráticas e sentenças, e onde ainda não há como obtê-lo.

Os métodos que baixam arquivos:

- `baixar_acordaos` baixa acórdãos e, onde o `cjsg` as traz, decisões monocráticas.
- `baixar_sentencas` baixa sentenças.
- `baixar_acordaos_por_processo` acha o acórdão ou a monocrática pelo número do processo e pelas datas da decisão.
- `baixar_inteiros_teores` baixa as decisões do TSE e do STM.

Todos recebem a tabela da busca. Para um documento só, passe uma linha (`df.head(1)`) ou uma tabela com o código dele ([exemplos](api-conventions.html.md#baixar-um-documento-so)).

**O que volta:** os arquivos numa pasta e uma tabela que diz, para cada decisão, onde o arquivo foi salvo (por exemplo, na coluna `caminho_acordao`) ou, na coluna `motivo_falha`, por que não deu para baixar.

### 4. Bases nacionais (agregadores)

Algumas bases do Conselho Nacional de Justiça (CNJ) juntam dados de todos os tribunais do país:

- **DataJud**: os dados básicos (classe, assunto, datas, movimentações) dos processos de todos os tribunais. O acesso usa a chave pública que o CNJ divulga, e o juscraper já vem com ela. Com `mostrar_movs=True`, os movimentos vêm numa lista dentro de cada processo, e `tabela_movimentos` os abre numa tabela com uma linha por movimento, que diz se o ato é de magistrado ou de serventuário. `tabela_resultados` diz o resultado do julgamento de cada processo (procedente, improcedente, acordo) e a data dele.
- **PDPJ** e **Jus.br**: a consulta processual nacional, com documentos. Pedem login no gov.br ([como fazer](setup.html.md#login-no-jusbr-e-no-pdpj)).
- **Comunica**: as intimações e outras comunicações publicadas pelos tribunais.
- **Falcão**: a jurisprudência da Justiça do Trabalho.

Cada um tem a sua página em [Tribunais e agregadores](tribunais.html.md).

## Coleta em duas etapas: baixar e depois ler

Por baixo, cada busca faz duas coisas: **baixa** as páginas do site e depois **lê** essas páginas para montar a tabela. Normalmente você nem percebe, porque `cjsg` faz as duas. Mas, para coletas grandes, vale separar:

``

Com as páginas originais guardadas, você pode ler de novo sem acessar o site outra vez (por exemplo, se uma versão nova do juscraper passar a extrair uma coluna a mais). E fica com a prova do que o site mostrava no dia da coleta. Os detalhes estão nas [convenções da API](api-conventions.html.md).

## Próximos passos

- [Primeiros passos](primeiros-passos.html.md): instale e faça a sua primeira coleta.
- [Tribunais e agregadores](tribunais.html.md): o que cada um oferece.
- [Filtros](filtros.html.md): os filtros de cada busca.
- [Buscar em vários tribunais](varios-tribunais.html.md): a mesma busca em vários tribunais, numa tabela só.
- [Consultar processos de vários tribunais](processos-varios-tribunais.html.md): uma lista de números, cada um no tribunal dele.
- [Achar os recursos e cumprimentos de sentença de um processo](vinculos.html.md): os processos ligados a cada número, em vários tribunais.
