# Convenções da API

Esta página é para quem usa o juscraper para coletar decisões e processos e
quer saber o que vale em todos os tribunais: os nomes dos parâmetros, o
formato das datas, a escolha das páginas, o que acontece quando um pedido
falha e como continuar uma coleta interrompida. Não é preciso ler tudo de uma
vez. Use os títulos para achar o assunto.

A página está organizada assim:

- os métodos principais e os nomes padronizados dos parâmetros (busca,
  filtros, datas, páginas);
- o guia de migração, para quem vem de uma versão anterior;
- os recursos para coletas grandes: a divisão automática por data, a coleta
  retomável e a contagem antes da coleta;
- o download do inteiro teor dos acórdãos e dos documentos do processo;
- as falhas por linha, os comportamentos dos portais que parecem erros e,
  por fim, o limite de pedidos e as novas tentativas.

Um nome *deprecado* é um nome antigo que ainda funciona, mas que vai sair numa
versão futura. As etapas que ele percorre até sair (aviso, prazo e remoção)
estão na
[política de deprecação](https://github.com/jtrecenti/juscraper/blob/main/CONTRIBUTING.md#pol%C3%ADtica-de-depreca%C3%A7%C3%A3o)
do projeto.

## Métodos principais

A [tabela de cobertura](tribunais.html.md#o-que-cada-um-oferece) da página dos tribunais lista os
métodos principais e quais deles cada tribunal e cada agregador tem.

- `.cpopg()` (consulta de processos do primeiro grau) e `.cposg()`
  (consulta de processos do segundo grau) recebem um número de processo no
  formato do CNJ (NNNNNNN-DD.AAAA.J.TT.OOOO), com ou sem os pontos e
  hífens. Eles devolvem um `dict` (dicionário do Python) de tabelas com os
  elementos do processo: dados básicos, partes, movimentações e outras
  tabelas próprias de cada tribunal.
- `.cjsg()` (consulta de jurisprudência do segundo grau) e `.cjpg()`
  (consulta de julgados do primeiro grau) recebem os parâmetros da busca e
  devolvem uma tabela com os resultados. Os parâmetros variam por tribunal;
  os nomes comuns estão em [Nomes padronizados dos parâmetros](),
  abaixo.
- `jus.cjsg(tribunais, pesquisa)` faz a mesma busca no `.cjsg()` de vários
  tribunais, ou de todos com `"todos"`, e junta as tabelas, com a coluna
  `tribunal` e as colunas comuns na frente. Aceita só `pesquisa`, `paginas`,
  as datas, `retomada` e `count_only`, e recusa, antes de qualquer pedido, o filtro que
  algum tribunal da lista não tem (ver [Buscar em vários tribunais](varios-tribunais.html.md)).
  `jus.cjpg(tribunais, pesquisa)` faz o mesmo com o `.cjpg()`.

Com o padrão `paginas=None`, `.cjsg()` e `.cjpg()` baixam todas as páginas
da busca. Por isso, uma busca ampla pode demorar. Antes de coletar, veja o
tamanho da busca com `count_only=True` (ver
[Contagem antes da coleta]()), ou
escolha as páginas com `paginas`. Alguns portais só entregam os primeiros
resultados de uma busca. Neles, o raspador levanta `ValueError` ou emite um
aviso, em vez de passar desse teto (ver [Paginação]() e
[Teto de resultados]()).

## Baixar e ler em duas etapas

Cada método principal junta duas etapas públicas. Você pode chamá-las
separadamente para guardar as respostas brutas, isto é, as páginas como o
portal as entregou:

- `.cpopg_download()`, `.cjsg_download()` e os demais `*_download` buscam
  as respostas brutas (em HTML, o formato das páginas da web, ou em JSON, o
  formato de dados das APIs) e as devolvem. Ou devolvem os caminhos em que
  as gravaram: em `download_path`, que é uma pasta temporária, a menos que o
  raspador receba outra.
- `.cpopg_parse()`, `.cjsg_parse()` e os demais `*_parse` leem o que o
  download devolveu (um arquivo, ou uma pasta com vários arquivos) e
  devolvem as mesmas tabelas da chamada em uma etapa só.

Na chamada em uma etapa, a família eSAJ e as consultas de processo do TJSP
apagam os arquivos brutos depois de lê-los. Quando o download ou a leitura
falha, a pasta fica, e o erro diz o caminho dela. No TJSP, a consulta de um
processo pode gerar vários arquivos brutos; por isso, cada processo ganha uma
pasta com o seu número, com os arquivos dentro.

Para guardar as tabelas já lidas de uma coleta longa, e continuar depois de
uma interrupção, use `retomada` (ver
[Coleta retomável](), abaixo).

## Nomes padronizados dos parâmetros

Todos os raspadores do juscraper seguem a mesma convenção para os nomes dos
parâmetros.

### Busca

| Parâmetro   | Descrição                                                |
|-------------|----------------------------------------------------------|
| `pesquisa`  | O texto da busca (nome canônico, isto é, o nome oficial) |
| `buscar_em` | Onde procurar `pesquisa`, quando o portal deixa escolher |

Os nomes antigos `query` e `termo` saíram na 0.7.0 e levantam `TypeError`.

`buscar_em` recebe `"ementa"` (só a ementa) ou `"inteiro_teor"` (o texto
completo da decisão, que inclui a ementa). Um valor que só um portal
oferece fica só naquele tribunal. Cada raspador aceita apenas os valores que
o seu portal tem. O padrão é o campo em que o portal procura por padrão;
assim, `pesquisa` sozinho continua funcionando como antes. Use `buscar_em`
para procurar termos em decisões sem ementa, como as decisões monocráticas
e as sentenças:

```python
tjrn.cjsg("dano moral", buscar_em="inteiro_teor", decisoes="Sentença")
```

Todo raspador que deixa escolher o campo usa `buscar_em`: o `cjsg` do STM,
do TJSC, do TJPR, do TJRN, do TJRS, do TJDFT, do TSE, do TRF2 e do TRF4, e o
`listar_decisoes`/`contar_decisoes`/`listar_facetas` do STF.

- O STM aceita também `"numero"` (o número do processo), que só o portal
  dele oferece.
- O TRF2 e o TRF4 aceitam também `"caput"`, só o começo da ementa, com as
  palavras-chave, e procuram no inteiro teor por padrão.
- No STF, no TJDFT e no TSE, `"inteiro_teor"` acrescenta o texto completo aos campos
  da busca padrão, como faz a opção do portal. Essa busca padrão já vai além
  da ementa: no STF, ela inclui o texto da decisão, a indexação e as partes;
  no TJDFT, o *espelho* do acórdão. O STF só tem o texto completo, em regra,
  dos acórdãos julgados de 2012 em diante (ver
  [Condutas dos sistemas](condutas-dos-sistemas.html.md)).
- No TJRS, `"inteiro_teor"` não acha as decisões do eproc, o sistema em que o
  tribunal passou a julgar a partir de 2019, e a busca que chega a esse
  período emite um `SemInteiroTeorDoEprocWarning` (ver
  [Condutas dos sistemas](condutas-dos-sistemas.html.md)).
- O TJPA mandava a escolha à sua API, que a ignorou em 26/11/2026, assim
  como o site do próprio portal: os dois valores procuravam na ementa e no
  inteiro teor.
- Os nomes antigos (`campo` no STM e no TJSC, `query_scope` no TJPA,
  `inteiro_teor` no STF e no TJDFT) saíram na 0.7.0; ver o
  [Guia de migração]().
- Na família eSAJ, no TJSP e no TRF3, `pesquisa` já procura no documento
  inteiro, e `ementa` é um filtro de texto à parte, que se combina com ela.

#### Buscas que o portal recusa

Alguns portais recusam uma busca sem termo ou sem nenhum campo preenchido. O
juscraper confere essas exigências antes de qualquer pedido e levanta
`ValidationError` (uma subclasse de `ValueError`, isto é, um tipo mais
específico desse erro), com os parâmetros que satisfazem o portal. Uma
`pesquisa` só com espaços conta como ausente.

| Tribunal e método                    | O que o portal exige                                                                                                                                                                       |
|--------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `cjpg` do TJSP e do TJMS             | um de `pesquisa`, `classe`, `assunto`, `vara`, `relator`, `id_processo` ou uma data de disponibilização                                                                                    |
| `cjsg` do TJMG                       | `pesquisa`, `orgao_julgador` ou `relator` (datas, `classe` e `assunto` não bastam); com `base` diferente de `"acordaos"`, `pesquisa`                                                       |
| `cjpg` do TJMG                       | `pesquisa`                                                                                                                                                                                 |
| `cjsg` do TJPE                       | `pesquisa`, `relator`, `classe`, `assunto`, `numero_processo` ou uma data de julgamento (`meio_tramitacao` e `tipo_decisao` não bastam: sem um critério, a busca devolve o acervo inteiro) |
| `cjsg` do TJPI                       | `pesquisa` (os filtros não bastam)                                                                                                                                                         |
| `cjsg` do TJRJ                       | `pesquisa`                                                                                                                                                                                 |
| `cjsg` do TRF3                       | `pesquisa` ou um filtro                                                                                                                                                                    |
| `cjsg` do TSE                        | `pesquisa`, `classe` ou uma data (`tribunal` e `tipo_decisao` não bastam: a busca seria o acervo inteiro, e a API só entrega os primeiros 10.000 resultados)                               |
| `listar_comunicacoes` do ComunicaCNJ | `pesquisa` ou `numero_processo`                                                                                                                                                            |

Quando um portal recusa a busca mesmo assim, o erro traz a mensagem do
próprio portal: `juscraper.core.exceptions.BuscaRecusadaError`, uma
subclasse de `PaginaInesperadaError`, com o texto em `mensagem_do_portal`
(no `cjpg` do eSAJ e no TJMG). Outras mensagens que o eSAJ mostra no lugar
dos resultados, como “Tente novamente mais tarde”, vêm no texto do
`PaginaInesperadaError`.

Uma página de bloqueio servida com HTTP 200 (o código de status de “tudo
certo” do protocolo da web) levanta `BotChallengeBlockedError` já na
primeira resposta, sem tentar de novo. No TJRO, a mensagem cita a página do
portal, que pede um chamado de suporte por e-mail e mostra um ID de suporte.

### Filtros de pessoa

O filtro pelo julgador se chama `relator` em todo raspador, também onde o
portal o chama de magistrado. É o nome da coluna em que a pessoa sai no
resultado (ver
[eSAJ `cjsg`, eSAJ `cjpg` e TRF6 `cpopg`]()
no Guia de migração). No `cjsg` do eSAJ (TJSP, TJAC, TJAL, TJAM, TJCE e
TJMS), `juiz_prolator` filtra pelo juiz de primeiro grau que deu a decisão
recorrida, que não sai em coluna.

No eSAJ, os filtros de pessoa recebem o id interno, e não o nome. A lista de
ids vem de `listar_relatores()` (no `cjpg` do TJSP e do TJMS,
`listar_relatores(grau="1")`) e de `listar_juizes_prolatores()`, com as
colunas `id` e `nome`, como `listar_classes()` faz para `classe`. Os
filtros aceitam um id ou uma lista, e a lista traz as decisões de qualquer
uma das pessoas:

```python
tjsp = jus.scraper("tjsp")
relatores = tjsp.listar_relatores()
ids = relatores.loc[relatores["nome"].str.contains("Lazzarini"), "id"].tolist()
tjsp.cjsg("dano moral", relator=ids)
```

O mesmo nome pode aparecer em mais de uma linha da lista. No TJSP, o juiz
que atuou no Colégio Recursal tem uma linha própria, com o sufixo
“- Colégio Recursal” no nome. O `cjsg` busca nas duas
instâncias, e o id de cada linha filtra em qualquer uma delas.

A `comarca` do `cjsg` do eSAJ também recebe o id interno, que vem de
`listar_comarcas()`, com as mesmas colunas `id` e `nome`, e aceita um id ou
uma lista:

```python
comarcas = tjsp.listar_comarcas()
ids = comarcas.loc[comarcas["nome"].isin(["Campinas", "Jundiaí"]), "id"].tolist()
tjsp.cjsg("dano moral", comarca=ids)
```

### Filtros que aceitam lista

A regra vale para todo filtro que aceita um valor ou uma lista, como os ids
do eSAJ, os nomes do TJMG e do TJMT ou as siglas do Falcão:

- `None`, a lista vazia (`[]`) e o texto em branco (`""`, `" "`) buscam
  sem o filtro, como se o argumento não fosse passado.
- Um item vazio na lista levanta `ValidationError` antes de qualquer
  pedido: texto em branco (`["", "94"]`, `["Apelação Cível", " "]`) ou o
  valor que falta numa coluna (`None`, `NaN`, `pd.NA`, comum em
  `df["coluna"].tolist()`). Antes, alguns raspadores descartavam o item e
  buscavam com menos filtros do que o pedido, ou sem filtro nenhum
  (`relator=["", ""]`).
- Onde o filtro aceita também texto separado por vírgula (os ids do eSAJ,
  `id_orgao_julgador` do PDPJ e os filtros do Falcão), o valor vazio entre
  vírgulas (`"94,,1"`, `",TRT1"`) também levanta `ValidationError`.

Ficam fora da regra duas coisas. A primeira são as colunas de ids dos
downloads em lote: nelas, o item inválido vira uma linha com
`motivo_falha="entrada_invalida"`, sem recusar o lote. A segunda são os
números de processo a consultar, que têm regra própria:

- No `id_cnj` dos `cpopg`/`cposg` (e dos `*_download`), um número de
  processo solto e inválido levanta `ValidationError` antes de qualquer
  pedido: `trf5.cpopg("123")`, `pdpj.existe("")`. Vale o texto só com
  dígitos e a máscara (`.`, `-`, `/`, espaço), com 20 dígitos (no TJMG, 17
  ou 20). A letra junto do número também é recusada.
- Numa coleção (lista, tupla, `df["processo"]`), o número inválido, ou a
  célula vazia (`None`, `NaN`), vira a linha
  `motivo_falha="entrada_invalida"`, sem pedido, e entra no aviso de
  falhas. Os demais números seguem.
- No `numero_processo` do DataJud, que não devolve uma linha por número, o
  número inválido levanta `ValidationError`, solto ou na lista. Sem
  `tribunal`, também levanta o número cujo tribunal não tem índice no
  DataJud.

<a id="filtros-pelo-nome-da-opcao"></a>

### Filtros pelo nome da opção

Alguns filtros recebem o nome de uma opção do formulário do portal ou de um
catálogo: o relator do TJMG e do TJRR, o órgão julgador do TJRR, os `relatores`, os `orgaos` e a
`classe` do TJBA, a classe, o órgão, o relator e o `tipo_processo` do TJRS, a classe do TJPE, o `tipo`, o `relator`, o órgão e a classe do TJPA, a sigla
da `classe` do STF, as categorias de `tipos_movimentacao` do DataJud, o relator, a classe e o órgão do
TJES, do TJPI, do TJRN e do TJRO, o órgão e o relator do TJPB, o magistrado e o órgão do TJRJ, os filtros da coluna “Filtrar por” do STM, a classe do TSE, a classe, o relator, o órgão e o `tipo_documento` do TRF2 e do TRF4. Todos seguem uma regra só:

- O nome casa sem diferença de acento, de maiúsculas e minúsculas e de
  espaços: `"cristovao suter"` acha `"CRISTÓVÃO SUTER"`.
- O filtro que aceita vários nomes aceita também um nome solto:
  `relator="Fulano"` vale `relator=["Fulano"]`.
- No filtro que aceita vários nomes, as opções que só diferem por acento,
  maiúsculas ou espaços vão juntas. No TJES, no TJRN, no TJRO, no TRF2 e no TRF4, o
  nome escrito exatamente como uma delas leva só ela. No que aceita um só (a `classe` do
  TJRR, o `relator` do TJPE, a `classe` do TJPA), elas levantam
  `ValueError`, salvo quando o nome vem escrito exatamente como uma delas
  (`"apelação cível"` ou `"apelacao civel"`). No relator do TJMG, o nome sem
  o sufixo do juiz de direito leva também a opção com ele (`"X"` traz `"X"`
  e `"X (JD Convocado)"`).
- No TJPB, o relator vale com ou sem o gabinete e o título que a lista do portal põe antes do nome
  (`"Gabinete 06 - Des. Fulano"`, `"Des. Fulano"` ou `"Fulano"`). O portal aceita um id só, e alguns relatores têm
  mais de um: o nome deles levanta `ValueError` com as opções, e o id ou o nome inteiro escolhe uma.
- No TJRJ, vários nomes e códigos vão num texto só, separados por `;`, e o título (`Des(a).`, `JDS. DES.`) não conta. O
  órgão é procurado nas competências e nas instâncias da busca. O nome das câmaras criminais e das turmas recursais
  criminais e fazendárias, que o formulário só mostra com a competência escolhida, custa de um a três pedidos a mais, uma
  vez por raspador, assim como o nome que não existe; o código não custa nenhum.
- Na `classe` do TSE, valem o nome e a sigla, e os dois levam a todas as siglas
  da classe: `"Consulta"`, `"CTA"` e `"CtaEl"` trazem as mesmas decisões, das
  siglas `CTA`, `CTA_` e `CtaEl`. Para ficar com uma só, filtre a coluna `siglaClasse`.
- No `cjpg` do TJMG e no `cjsg` dele com `base` diferente de `"acordaos"`, o
  portal aceita um código só por filtro, e um mesmo juiz pode ter mais de um.
  Esse nome levanta `ValueError` com as opções, e o código entre parênteses
  escolhe uma: `"FULANO (123)"`.
- O nome que não está entre as opções levanta `ValueError` (ou
  `ValidationError`, quando o catálogo é fixo) antes da busca, com os nomes
  mais parecidos. O nome que casa com mais de uma opção diferente levanta o
  erro com essas opções.
- Algumas listas de opções não têm todos os nomes que o portal conhece: as do
  TJRN não trazem a maior parte dos nomes do SAJ, o sistema antigo; no TJES,
  a lista de cada filtro para nos 100 nomes com mais decisões, e o core
  `turma_recursal_legado` não tem a das classes; no TJRO, a de classes para nas 300
  com mais documentos. Nelas, o nome desconhecido não levanta erro: vai ao portal como foi
  escrito, e um `UserWarning` com os nomes mais parecidos sai se a busca não
  trouxer nada. O nome que está na lista com outra grafia vai nas duas: no TJRN,
  `classe="Apelação Cível"` traz as decisões do SAJ, que grava a classe
  assim, e as do PJe, que grava `APELAÇÃO CÍVEL`. `"apelacao civel"` também traz as
  duas. Escrito como na lista (`"APELAÇÃO CÍVEL"`), vai só ele.
- No Falcão, a lista dos relatores só tem os que assinam mais documentos, a de
  prioridades para em 30 nomes e, em `sentencas` e `decisoesmonocraticas`, outras também
  estão cortadas: vale a mesma regra, com o nome fora da lista enviado como veio e o aviso se a
  busca não trouxer nada. As listas são as da `colecao`, lidas num pedido só. `classe` vai pela sigla (`ROT`).
  `orgao_julgador="5ª Turma"` leva também `05ª Turma`, como o TRT3 a escreve; `"05ª Turma"` vai só ela.
- Onde os valores são um conjunto fechado, a conferência não faz pedido, e o valor errado levanta
  `ValidationError`: `tribunais` e `fase_processual` do Falcão (`"CO"` ou `"Conhecimento"`) e, no PDPJ,
  `polo_parte`, `instancia`, `segmento_justica`, `fase`, `situacao_atual`, `tipo_operacao` e `campo_ordenacao`.
- O Falcão ignora o filtro que a coleção não tem e devolve a busca inteira, sem erro. O juscraper o recusa com
  `ValidationError`: `fase_processual` só vale em `sentencas`; `tem_ementa=True` e `somente_ementa=True`, só em
  `acordaos`; `classe` e `prioridade`, em todas menos `precedentes`.
- No STM, o portal aceita um nome por busca e guarda alguns relatores do acórdão também
  com espaço sobrando. Vai o nome sem ele, e um `UserWarning` diz quais ficaram de fora:
  para trazê-los, repita a busca com cada um, com o espaço.
- A lista de opções que o portal publica à parte (as listas do TJBA e do TJRS, as
  listas do formulário do TJPE, do TJES, do TJPI, do TJRN e do TJRO, o catálogo de filtros do
  TJPA, as listas do TJPB, o menu “Filtrar por” do STM, as classes do TSE, as listas do Falcão e as siglas do ComunicaCNJ) é lida na
  primeira busca que a usa e fica guardada no raspador, sem prazo de
  validade: as buscas seguintes da mesma instância não a pedem de novo. Para ter a lista nova, crie outro raspador
  (`jus.scraper("tjba")`). Com `retomada`, a pasta já completa volta sem
  ler lista nenhuma.

O código ou id da opção vale no lugar do nome em `orgaos` e `classe` do TJBA e em `classe`, `orgao_julgador` e
`relator` do TJRS, em `id_orgao_julgador` e `id_relator` do TJPB e em `magistrado_codigo` e `orgao_codigo` do TJRJ. No TJPB e
no TJRJ, o id que não está na lista do portal dá aviso: no TJPB, antes da busca, que segue; no TJRJ, quando a busca inteira
vem vazia. Outros filtros recebem só o id, e o nome neles levanta `ValidationError` antes da busca:

| Filtro                                                                                      | Onde achar o id                                                                                                           | Id que não existe               |
|---------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------|---------------------------------|
| eSAJ: `classe`, `assunto`, `relator`, `orgao_julgador`, `comarca`, `juiz_prolator` e `vara` | coluna `id` de `listar_classes()`, `listar_assuntos()` e das outras listas                                                | zero decisões, sem erro         |
| TJPB: `id_classe`                                                                           | lista do portal, com o endereço na mensagem de erro e na [página de filtros](filtros.html.md) | aviso antes da busca, que segue |
| TJRS: `assunto`                                                                             | coluna `cod_assunto_cnj` do `cjsg`                                                                                        | zero decisões, sem erro         |

No TJPB, no TJRJ e no TJRS, o id fora da lista não é recusado, porque as listas dos portais deixam de fora opções que
têm decisões.

No `cjpg` e no `cjsg` do TJSP com `fonte="eproc"`, os filtros pelo nome levam
o sufixo `_eproc`: `assunto_eproc`, `classe_eproc`, `relator_eproc` e, no
`cjpg`, `vara_eproc`, no `cjsg`, `orgao_julgador_eproc`. O sufixo os separa de
`assunto`, `classe` e dos demais, que recebem o id do eSAJ e continuam só dele;
com `fonte="esaj"` ou `"ambos"`, os `_eproc` levantam `ValidationError` (para
filtrar nas duas fontes, faça uma chamada para cada uma). Também só com
`fonte="eproc"`, `tipo_decisao="sentenca"` deixa no `cjpg` só as sentenças.

O portal do eproc não publica a lista dos nomes à parte: ela vem com cada
busca, e só com os nomes que têm alguma decisão nela. O raspador faz um pedido
a mais para lê-la, sem guardá-la entre as buscas, e o nome que não tem decisão
no período pedido também levanta `ValueError`. Ao coletar mês a mês, prefira uma
chamada só com o período inteiro, que o raspador já divide.
`listar_facetas_eproc()` mostra os nomes de uma busca com as contagens:

```python
tjsp = jus.scraper("tjsp")
periodo = {"data_julgamento_inicio": "01/11/2026", "data_julgamento_fim": "30/11/2026"}
facetas = tjsp.listar_facetas_eproc("dano moral", grau="1", tipo_decisao="sentenca", **periodo)
assuntos = facetas[facetas["filtro"] == "assunto_eproc"]
nomes = assuntos.loc[assuntos["valor"].str.contains("Inadimplentes"), "valor"].tolist()
df = tjsp.cjpg("dano moral", fonte="eproc", assunto_eproc=nomes, tipo_decisao="sentenca", **periodo)
```

Vários nomes no mesmo filtro trazem as decisões de qualquer um; filtros
diferentes se combinam. Confira que `nomes` não está vazia: como nos demais
filtros, a lista vazia é o mesmo que não filtrar, e a busca vem inteira.

O firewall do portal bloqueia por horas o IP que pede demais. Os pedidos ao
eproc têm ao menos 3 s entre eles, mesmo com `sleep_time` menor. O pedido
recusado (HTTP 403) se repete uma vez, 5 minutos depois, e a segunda recusa
seguida para a coleta, com `BotChallengeBlockedError` ou, se algo já foi
baixado, `ColetaParcialError`. Numa coleta grande, use um
`sleep_time` maior e `retomada=` (ver
[Coletas grandes no eproc do TJSP](pedidos-aos-portais.html.md#coletas-grandes-no-eproc-do-tjsp)).

Onde o portal filtra um só intervalo de datas e um seletor diz a que data
ele se aplica (TJRR, TRF3), passar `data_julgamento_*` e `data_publicacao_*`
juntos levanta `ValidationError`.

<a id="filtros-sem-conferencia-do-nome"></a>

### Filtros sem conferência do nome

Nos filtros abaixo, o juscraper não tem lista em que conferir o nome, e ele vai
ao portal como foi escrito. O nome que não existe volta como zero resultados,
sem erro. Antes de tomar o zero por resposta, faça a busca sem o
filtro e copie o nome da coluna correspondente.

| Fonte   | Filtros                               | Por que não há conferência                                                                                              |
|---------|---------------------------------------|-------------------------------------------------------------------------------------------------------------------------|
| TJMT    | `relator`, `orgao_julgador`, `classe` | não medido: o portal e a API estavam em manutenção em 26/12/2026 (HTTP 503)                                             |
| TJPA    | `assunto`                             | o catálogo do portal só traz os 250 primeiros em ordem alfabética                                                       |
| TRF3    | `relator`, `classe`                   | o portal procura as palavras do nome, e um nome parcial também vale                                                     |
| DataJud | `orgao_julgador`                      | a API procura a expressão no nome do órgão                                                                              |
| PDPJ    | `situacao_parte`, `tribunal`          | a especificação pública da API só traz exemplos, e a API exige login: o que ela responde ao valor errado não foi medido |

### Filtros de data

| Parâmetro                      | Descrição                                                                                                             |
|--------------------------------|-----------------------------------------------------------------------------------------------------------------------|
| `data_julgamento_inicio`       | Data inicial do filtro de julgamento                                                                                  |
| `data_julgamento_fim`          | Data final do filtro de julgamento                                                                                    |
| `data_publicacao_inicio`       | Data inicial do filtro de publicação                                                                                  |
| `data_publicacao_fim`          | Data final do filtro de publicação                                                                                    |
| `data_disponibilizacao_inicio` | Data inicial do filtro de disponibilização (`cjpg` do eSAJ, no TJSP e no TJMS, ComunicaCNJ e `listar_diario` do TJSC) |
| `data_disponibilizacao_fim`    | Data final do filtro de disponibilização                                                                              |
| `data_juntada_inicio`          | Data inicial do filtro de juntada (TJES, menos nos cores legados, e Falcão)                                           |
| `data_juntada_fim`             | Data final do filtro de juntada                                                                                       |

O `listar_processos` do DataJud filtra pela data de ajuizamento: use
`data_ajuizamento_inicio` / `data_ajuizamento_fim`.

Os filtros de data acima (e os outros filtros `data_*_inicio`/`data_*_fim`)
incluem as duas pontas e cobrem dias inteiros:
`data_julgamento_fim="2024-03-15"` inclui tudo o que tem data de 15 de março.

- Onde o raspador monta ele mesmo a hora de uma ponta (TJMT, STM, TJBA,
  STF, DataJud), a precisão e o fuso horário do servidor do tribunal foram
  medidos ao vivo e registrados junto do código.
- O STM divide os dias pelo horário UTC, como o próprio formulário de busca
  dele faz.
- No TJDFT, no TJES e no TJRN, a API compara o dia em UTC do instante que
  guarda, e a tabela traz o dia de Brasília: o registro das 21:00 às 23:59 de
  Brasília entra na janela do dia seguinte e sai com o próprio dia.
- No TJDFT, `data_julgamento_*` traz só acórdãos, com um aviso: a API não
  preenche essa data nas monocráticas. Para tê-las, use `data_publicacao_*`.
- No `cjpg` do eSAJ (TJSP e TJMS), o filtro é `data_disponibilizacao_*`: a data
  em que a sentença foi disponibilizada, que pode vir dias depois da data em
  que ela foi dada. No eproc do TJSP, é `data_julgamento_*`.
- No TJES, o filtro é `data_juntada_*`: a data em que o documento foi juntado
  ao processo. Nos cores legados do `cjsg`, é `data_julgamento_*`.
- No PDPJ, `data_atualizacao_*` e `data_primeiro_ajuizamento_*` são data e
  hora (`yyyy-MM-dd'T'HH:mm:ss.SSS`) enviadas como foram escritas. Para
  cobrir um dia inteiro, escreva a hora final por extenso.

Os nomes antigos `data_inicio` / `data_fim`, `data_julgamento_de` /
`data_julgamento_ate` e `data_publicacao_de` / `data_publicacao_ate` saíram
na 0.7.0 e levantam `TypeError`.

#### Formatos aceitos

Os endpoints (os pontos de acesso do raspador) que usam a conversão de datas
compartilhada aceitam estes formatos nos filtros de data:

- `"DD/MM/AAAA"`: forma brasileira curta (por exemplo, `"01/03/2024"`)
- `"DD-MM-AAAA"`: forma brasileira com hífens (por exemplo, `"01-03-2024"`)
- `"AAAA-MM-DD"`: forma curta da norma ISO-8601 (por exemplo, `"2024-03-01"`)
- `"AAAA/MM/DD"`: ISO-8601 com barras (por exemplo, `"2024/03/01"`)
- `datetime.date`
- `datetime.datetime` (a hora é descartada)

A conversão transforma toda entrada reconhecida no formato que o servidor do
tribunal espera: o eSAJ usa `DD/MM/AAAA`, e servidores REST/JSON como o do
TJDFT usam `AAAA-MM-DD`. Cada schema (o modelo que valida os parâmetros)
declara o formato exato do servidor no atributo
`BACKEND_DATE_FORMAT: ClassVar[str]`, e por isso quem chama o método não
precisa conhecê-lo. O texto vazio e `None` passam sem mudança (busca sem
limite de data). Um formato não reconhecido vira um único
`ValueError("...Formato esperado: ...")`, levantado por
`validate_intervalo_datas`.

### Paginação

| Parâmetro   | Tipo                        | Descrição                           |
|-------------|-----------------------------|-------------------------------------|
| `paginas`   | `int | list | range | None` | Páginas a baixar (a primeira é a 1) |
- `None` (padrão): baixa **todas** as páginas disponíveis.
- `int`: forma abreviada. `paginas=3` equivale a `range(1, 4)`.
- `range`: por exemplo, `range(1, 4)` baixa as páginas 1, 2 e 3.
- `list`: por exemplo, `[1, 3, 5]` baixa só essas páginas.

Uma página pedida duas vezes é baixada uma vez, na posição em que aparece
primeiro. Quando o portal informa o total, as páginas além dele não são
pedidas. Elas aparecem num único aviso no logger do raspador (o registro de
mensagens do Python), `juscraper.<sigla>`, como `juscraper.tjsp` ou
`juscraper.falcao`.

As exceções são o PDPJ e o DataJud. Eles percorrem um cursor (um marcador de
posição que só anda para a frente) até a maior página pedida, devolvem só as
páginas pedidas e param em silêncio no fim dos resultados.

**Portais com teto.** Alguns portais só entregam os primeiros resultados de
uma busca: 10.000 no TJBA, no TJMT, no TJPA, no TJPB, no TJPE e no TJRO; 200
no Falcão, para quem não fez login. Neles, uma página pedida além desse teto
levanta `ValueError` antes de qualquer pedido.

- O TJRJ entrega as 20.000 primeiras decisões, em 1.999 páginas. O total
  dele conta processos, e não decisões, e por isso não diz quantas páginas a
  busca tem: com `paginas=None`, a coleta segue até ter todos os processos ou
  até a página que se mostra a última, e um `range` maior que a busca para
  nela. Além da última, o portal responde com HTTP 500: a página avulsa, como
  `paginas=[50]` numa busca de 7, custa as três tentativas desse pedido e mais
  um, que confirma que o portal está no ar, e a coleta para com um
  `UserWarning`. A página além do teto só levanta `ValueError` quando o total
  mostra que ela existe, depois do pedido da página 1. O processo que o
  portal repete em mais de uma página sai uma vez na tabela.
  Sem `paginas`, a busca que passa das 1.999 páginas e cobre mais de um ano é
  dividida por ano, com um `UserWarning` que diz cerca de quantas páginas serão
  pedidas; o ano que sozinho passa delas vem até a 1.999, com
  outro. Com `retomada`, a coleta dividida continua nos mesmos anos: retomada
  depois da virada, não traz o ano novo. Sem `competencia`, `paginas` vale
  para cada uma.
- Com `paginas=None`, o download para no teto com um `UserWarning` (um
  aviso do Python). A exceção é onde `auto_chunk` divide a busca por data
  (TJBA, TJMT, TJPA, TJPB, TJPE, TJRO, ComunicaCNJ e Falcão; ver
  [Teto de resultados](),
  abaixo).
- O TJMG não lista nenhuma página de uma busca acima do seu teto (cerca de
  5.000). Com `paginas=None`, a busca também é dividida por data; com
  `paginas` explícito, levanta `ValueError`.
- O TJPA, o TJPE, o ComunicaCNJ e o Falcão também param a contagem em
  10.000. Por isso, uma contagem de 10.000 não diz o total real.
- Quando a contagem chega a esse número e a busca não é dividida, o TJPA, o
  TJPE e o ComunicaCNJ emitem o mesmo `UserWarning`, sugerindo dividir por
  data. Isso vale com `paginas=None` e, no ComunicaCNJ, com uma página
  pedida além da última página desses 10.000 resultados.
- O Falcão só entrega 200 desses resultados, e o seu `UserWarning` dá a
  contagem e o jeito de chegar ao resto.
- `listar_comunicacoes` baixa só as páginas dentro desses resultados. Quando
  nenhuma página pedida está dentro deles, ele pede a página 1 só para ler a
  contagem, porque a API responde HTTP 500 a um salto direto para além do
  teto.

**Quando uma página falha.** Se uma página falha (depois das novas
tentativas) e outra página pedida já foi baixada, a busca para e levanta
`juscraper.core.exceptions.ColetaParcialError`:

- `.resultado` guarda as páginas baixadas até ali, já lidas, no formato do
  retorno completo: um DataFrame (a tabela do pandas), também nos
  `*_download`;
- `__cause__` é a exceção da página;
- a mensagem lista as páginas que faltam como um valor para `paginas=`. O
  `pesquisa` do PDPJ, que segue um cursor e não sabe o total, dá a primeira
  página que falta.

Uma falha na primeira página pedida sobe como veio. Isso vale para todo
`cjsg` e `cjpg` paginado, para o `listar_comunicacoes` do ComunicaCNJ, para o
`listar_diario` do TJSC e para o `pesquisa` do PDPJ. O eSAJ, o Falcão (sem `retomada`), o STF e o DataJud
mantêm laços de páginas próprios (ver [Falhas por linha]()).

### Tamanho da página

| Parâmetro        | Tipo   | Descrição                                                                                                                                             |
|------------------|--------|-------------------------------------------------------------------------------------------------------------------------------------------------------|
| `tamanho_pagina` | `int`  | Resultados por página. O padrão é o maior que o portal serve com folga (ver [Menos pedidos aos portais](pedidos-aos-portais.html.md)) |

No ComunicaCNJ e no PDPJ, o parâmetro se chama `itens_por_pagina`.

`tamanho_pagina` é o nome canônico em todos os tribunais que deixam escolher
o tamanho da página. O nome histórico que cada tribunal aceitava até a 0.5.0
saiu na 0.7.0 e levanta `TypeError`:

| Tribunal               | Nome removido           |
|------------------------|-------------------------|
| TJBA                   | `items_per_page`        |
| TJDFT                  | `quantidade_por_pagina` |
| TJES (`cjsg` e `cjpg`) | `per_page`              |
| TJMG                   | `linhas_por_pagina`     |
| TJMT                   | `quantidade_por_pagina` |

## Parâmetros aceitos por tribunal

| Parâmetro                          | TJSP (cjsg/cjpg)             | TJDFT   | TJPR   | TJRS   |
|------------------------------------|------------------------------|---------|--------|--------|
| `pesquisa`                         | Sim                          | Sim     | Sim    | Sim    |
| `data_julgamento_inicio/fim`       | Sim (no `cjpg`, só no eproc) | Sim     | Sim    | Sim    |
| `data_disponibilizacao_inicio/fim` | Só no `cjpg`, no eSAJ        | Não     | Não    | Não    |
| `data_publicacao_inicio/fim`       | Não                          | Sim     | Sim    | Sim    |
| `paginas` (todos os tipos)         | Sim                          | Sim     | Sim    | Sim    |
| `paginas=None` (todas as páginas)  | Sim                          | Sim     | Sim    | Sim    |

## Guia de migração

Esta seção mostra o que mudou entre as versões e como adaptar o código que
usava os nomes ou os comportamentos antigos.

### `cjsg`: a coluna `tipo_decisao` com os mesmos valores em todos os tribunais (depois da 0.7.0)

`tipo_decisao` diz o que é cada decisão com os mesmos valores em todo `cjsg`:
`"acordao"`, `"monocratica"`, `"sentenca"` e, para os outros documentos que
alguns portais publicam, os da [lista de tipos](varios-tribunais.html.md#tipos-de-decisao).
Sai vazia quando o portal não diz o tipo ou o rótulo dele não basta. Em dois tribunais,
a coluna já existia com o rótulo do portal, que passa para
`tipo_decisao_portal`, sem mudança:

| Tribunal   | Antes, em `tipo_decisao`   | Agora, em `tipo_decisao`                                                                |
|------------|----------------------------|-----------------------------------------------------------------------------------------|
| TJBA       | `"ACORDAO"`                | `"acordao"`                                                                             |
| TJBA       | `"DECISAO_MONOCRATICA"`    | `"monocratica"`, ou vazia nas que vieram do SAJ, que na conferência eram todas acórdãos |
| TJRN       | `"Acórdão"`                | `"acordao"`                                                                             |
| TJRN       | `"Decisão"`                | `"monocratica"`, ou `"decisao_primeiro_grau"` nas do 1º grau                            |
| TJRN       | `"Sentença"`               | `"sentenca"`                                                                            |
```python
# Antes
df[df["tipo_decisao"] == "ACORDAO"]

# Depois
df[df["tipo_decisao"] == "acordao"]

# O mesmo filtro de antes, pelo rótulo do portal
df[df["tipo_decisao_portal"] == "ACORDAO"]
```

No TJPE, o tipo que não é acórdão nem monocrática sai vazio, e não com o
código da API. Os filtros da busca não mudam: `decisoes`, no TJRN, continua a
receber o nome do portal.

No TJBA e no TJRN, as páginas que uma pasta de `retomada` guardou com o rótulo
saem com os valores novos. A `"DECISAO_MONOCRATICA"` e a `"Decisão"` delas saem
com o tipo vazio, porque a página guardada não diz se a decisão veio do SAJ nem
de que grau é. Nos tribunais em que a coluna é nova, as páginas guardadas antes
saem sem ela: para tê-la, colete numa pasta nova.

### eSAJ `cjsg` e `cjpg`: datas em `date` (depois da 0.7.0)

No `cjsg` do eSAJ (TJSP, TJAC, TJAL, TJAM, TJCE e TJMS), `data_julgamento` e
`data_publicacao` saíam em texto (`"28/11/2026"`), e no `cjpg` (TJSP e TJMS)
também `data_disponibilizacao`; no TJSP, as linhas do eproc (`fonte="eproc"`
ou `"ambos"`) também. Em texto, a data ordena pelo dia (`"30/09/2026"` vem
depois de `"28/11/2026"`), e o recorte por período e a junção com outros
tribunais dão resultado errado sem erro. Agora as três colunas saem em
`datetime.date`, como nos demais tribunais, e a data que falta (inclusive a
que o eSAJ grava como 30/12/1899) sai `NaT`. Não há ciclo de deprecação: a
coluna não consegue ter os dois tipos ao mesmo tempo.

Quem comparava com texto passa a não achar a linha com `==` e a receber
`TypeError` com `>`, `<` ou `between`: compare com `date`. Para `.dt.year` ou
`resample`, converta antes com `pd.to_datetime`, como nos demais tribunais.

```python
from datetime import date

import pandas as pd

# Antes
df[df["data_julgamento"] == "28/11/2026"]

# Depois
df[df["data_julgamento"] == date(2026, 11, 28)]
df[df["data_julgamento"].between(date(2026, 10, 1), date(2026, 10, 31))]
pd.to_datetime(df["data_julgamento"]).dt.year

# Para voltar ao texto DD/MM/AAAA
df["data_julgamento"] = df["data_julgamento"].map(
    lambda d: d.strftime("%d/%m/%Y") if pd.notna(d) else None
)
```

Com `retomada=`, as páginas do eSAJ gravadas por uma versão anterior
continuam em texto, e a tabela junta as duas formas na mesma coluna (as do
eproc saem em `date`). Para ter a coluna num tipo só, colete numa pasta nova.

### Processos, agregadores e STM: datas em `date`, com a hora em `data_hora*` (depois da 0.7.0)

A mudança acima vale também para as demais colunas de data, que saíam em
texto (`"28/11/2026"`, `"2026-11-28"`, `"14/03/2026 13:56:28"`). Cada nome tem
um tipo só em toda a biblioteca: `data` e `data_*` saem em `date`, e, onde a
fonte dá a hora, ela vem numa coluna nova, `data_hora` ou `data_hora_*`, em
`datetime` (sem fuso, como a fonte a mostra; a hora com fuso, no horário de
Brasília, como abaixo). `date` e `datetime` não se comparam, e a junção de
tabelas de tribunais diferentes pela mesma coluna dependia disso.

| Tribunal                            | Método                                                  | Coluna em `date`                                                                                 | Coluna nova em `datetime`                                   |
|-------------------------------------|---------------------------------------------------------|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------|
| TJSP, TJAC, TJAL, TJAM, TJCE e TJMS | `cpopg`, `cpopg_parse`                                  | `data` de `movimentacoes`, `peticoes_diversas`, `audiencias`, `historico_classes` e `incidentes` |                                                             |
| TJSP, TJAC, TJAL, TJAM, TJCE e TJMS | `cpopg`, `cpopg_parse`                                  | `data_distribuicao` de `basicos` (era `"21/02/2011 às 15:12 - Livre"`)                           | `data_hora_distribuicao`                                    |
| TJSP                                | `cposg`, `cposg_parse`                                  | `data` das listas `movimentacoes` e `decisoes`                                                   |                                                             |
| TRF1 e TRF3                         | `cpopg`, `cpopg_parse`, `cposg`, `cposg_parse`          | `data_distribuicao`; `data` das listas `movimentacoes` e `documentos`                            | `data_hora_distribuicao`; `data_hora` nas duas listas       |
| TRF5 e TJPE                         | `cpopg`, `cpopg_parse`                                  | `data_distribuicao`; `data` das listas `movimentacoes` e `documentos`                            | `data_hora` nas duas listas                                 |
| TRF6                                | `cpopg`, `cpopg_parse`                                  | `data_autuacao`; `data` da lista `movimentacoes`                                                 | `data_hora_autuacao`; `data_hora` da lista, que era o texto |
| TJPE                                | `cjsg`, `cjsg_parse`                                    | (já em `date`)                                                                                   | `data_hora_julgamento`, `data_hora_publicacao`              |
| TJMT                                | `cjsg`, `cjsg_parse`                                    | (já em `date`)                                                                                   | `data_hora_julgamento`, `data_hora_publicacao`              |
| TJRN                                | `cjsg`, `cjsg_parse`                                    | (já em `date`)                                                                                   | `data_hora_julgamento`, `data_hora_publicacao`              |
| TJES                                | `cjsg`, `cjsg_parse`, `cjpg`, `cjpg_parse`              | (já em `date`)                                                                                   | `data_hora_juntada`                                         |
| TJDFT                               | `cjsg`, `cjsg_parse`                                    | (já em `date`)                                                                                   | `data_hora_publicacao`                                      |
| TJGO                                | `cjsg`, `cjsg_parse`                                    | (já em `date`)                                                                                   | `data_hora_publicacao`                                      |
| TJES                                | `cjsg`, `cjsg_parse` com `core="turma_recursal_legado"` | (já em `date`)                                                                                   | `data_hora_julgamento`                                      |
| TJRS                                | `cjsg`, `cjsg_parse`                                    | (já em `date`)                                                                                   | `data_hora_julgamento`, vazia onde o portal só grava o dia  |
| STM                                 | `listar_processos`                                      | `data_autuacao` (era `datetime`)                                                                 | `data_hora_autuacao`                                        |
| STM                                 | `movimentacoes`                                         | `data` (era `datetime`)                                                                          | `data_hora`                                                 |
| PDPJ                                | `cpopg`, `pesquisa`                                     | `data_atualizacao`; em `pesquisa`, também `data_ultimo_movimento` e `data_primeiro_ajuizamento`  | `data_hora_*` de cada uma                                   |
| PDPJ                                | `documentos`                                            | `data_juntada`                                                                                   | `data_hora_juntada`                                         |
| PDPJ                                | `movimentos`                                            | `data` (nova)                                                                                    | `data_hora`, que era o texto                                |
| Falcão                              | `listar_decisoes`, `listar_decisoes_parse`              | `data_julgamento`, `data_juntada`                                                                |                                                             |
| ComunicaCNJ                         | `listar_comunicacoes`                                   | `data_disponibilizacao`                                                                          |                                                             |

A data que falta sai `NaT` na coluna e `None` dentro das listas, como
`movimentacoes`. Compare com `date` ou `datetime`, como acima. Nos documentos
do TRF5 e do TJPE, a data e a hora saíam no começo de `descricao`
(`"19/02/2026 14:26:35 - Sentença (Sentença)"`), com `data` vazia: passam para
`data` e `data_hora`, e `descricao` fica só com o nome do documento.

```python
from datetime import date, datetime

import pandas as pd

tabelas = tjsp.cpopg("0000000-00.0000.8.26.0000")
movs = tabelas["movimentacoes"]

# Antes
movs[movs["data"] == "02/12/2025"]

# Depois
movs[movs["data"] == date(2025, 12, 2)]

# Para voltar ao texto DD/MM/AAAA na coluna
movs["data"] = movs["data"].map(lambda d: d.strftime("%d/%m/%Y") if pd.notna(d) else None)

# E dentro das listas do cposg
df = tjsp.cposg("0000000-00.0000.8.26.0000")
df["movimentacoes"] = df["movimentacoes"].map(
    lambda movs: [{**m, "data": m["data"] and m["data"].strftime("%d/%m/%Y")} for m in movs or []]
)

# A distribuição do eSAJ como era: data, hora e tipo no mesmo texto
basicos = tabelas["basicos"]
texto = pd.to_datetime(basicos["data_hora_distribuicao"]).dt.strftime("%d/%m/%Y às %H:%M")
tipo = basicos["tipo_distribuicao"]
# Sem tipo, o eSAJ escrevia só a data e a hora, sem " - " no fim
basicos["distribuicao"] = texto.where(tipo.isna(), texto + " - " + tipo)
```

No STM, o `datetime` que saía em `data_autuacao` e em `data` das
movimentações está em `data_hora_autuacao` e `data_hora`.

### Hora com fuso: o dia e a hora de Brasília (depois da 0.7.0)

Onde a API grava a hora com fuso (`2026-11-20T01:30:40.805Z`, em UTC, ou
`2017-07-19T00:00:00-04:00`), a data e a hora saem no horário de Brasília
(`America/Sao_Paulo`, com o horário de verão de cada ano, até 2019), sem fuso.
Na 0.7.0, a data era o dia em UTC: das 21:00 às 23:59 de Brasília, o dia
seguinte. O exemplo acima é 22:30 de 19/11 em Brasília, e saía 20/11.

| Tribunal   | Coluna em `date` cujo dia muda                                     | Coluna em `datetime`                           |
|------------|--------------------------------------------------------------------|------------------------------------------------|
| TJRN       | `data_publicacao`; `data_julgamento` no 2º grau                    | `data_hora_publicacao`, `data_hora_julgamento` |
| TJES       | `dt_juntada`; `data_julgamento` com `core="turma_recursal_legado"` | `data_hora_juntada`, `data_hora_julgamento`    |
| TJRS       | `data_julgamento`, nas poucas gravadas com a hora                  | `data_hora_julgamento`                         |
| TJDFT      | `data_publicacao`                                                  | `data_hora_publicacao`                         |
| TJMT       | `data_julgamento`, `data_publicacao`, quando gravadas com fuso     | `data_hora_julgamento`, `data_hora_publicacao` |

A meia-noite de Brasília escrita em UTC (`T03:00:00Z`, ou `T02:00:00Z` no
horário de verão), como gravam o TJBA, o core `legado` do TJES, quase sempre o
TJRS e, no julgamento, o TJDFT, continua no mesmo dia. O filtro de data dessas APIs continua no dia em
UTC (ver “Filtros de data”). No TJRN, a assinatura sem hora (1º grau) é o dia
em UTC, e `data_julgamento` pode vir um dia depois de `data_publicacao` na
mesma linha. Para ter o dia em UTC da 0.7.0 no TJRN, no TJES e no TJDFT,
refaça a conta a partir da hora, onde ela há (no TJMT, a hora sem fuso é a
que a API grava, e não a de Brasília):

```python
# A hora repetida no fim do horário de verão (23:00 às 23:59) sai NaT, e fica o dia da coluna.
hora = df["data_hora_publicacao"].dt.tz_localize("America/Sao_Paulo", ambiguous="NaT")
dia_em_utc = hora.dt.tz_convert("UTC").dt.date
df["dia_em_utc"] = dia_em_utc.where(hora.notna(), df["data_publicacao"])
```

Com `retomada=`, as tabelas gravadas por uma versão anterior continuam no
tipo antigo e sem as colunas `data_hora*`. Para ter a coluna num tipo só,
colete numa pasta nova.

### eSAJ `cjsg`: as turmas recursais vêm no padrão (depois da 0.7.0)

O `cjsg` do TJSP, TJAC, TJAL, TJAM, TJCE e TJMS trazia só as decisões do
tribunal, e as das turmas recursais (o Colégio Recursal, no TJSP) ficavam de
fora sem aviso. Agora a mesma busca traz as duas, também com `fonte="eproc"`
ou `"ambos"` no TJSP, e a coluna `instancia` diz de quem é cada decisão:
`"segundo_grau"` ou `"turma_recursal"`. O total, o `count_only` e o número de
páginas crescem: no TJSP, “dano moral” julgado em 12/03/2025 passa de 1.059
para 1.299 acórdãos.

Para escolher uma instância só, use `segundo_grau` e `turmas_recursais`, ambos
`True` por padrão. Os dois em `False` levantam `ValidationError`.

| Quero                          | TJSP, antes               | TJAC, TJAL, TJAM, TJCE e TJMS, antes   | Agora                    |
|--------------------------------|---------------------------|----------------------------------------|--------------------------|
| Só o 2º grau (o padrão antigo) | `baixar_sg=True`          | `origem="T"`                           | `turmas_recursais=False` |
| Só as turmas recursais         | `baixar_sg=False`         | `origem="R"`                           | `segundo_grau=False`     |
| As duas                        | duas buscas e `pd.concat` | duas buscas e `pd.concat`              | o padrão                 |
```python
# Antes: só o 2º grau
tjsp.cjsg("dano moral")

# Depois: a mesma busca
tjsp.cjsg("dano moral", turmas_recursais=False)
```

`jus.cjsg` não recebe os dois parâmetros: nele, filtre a tabela pela coluna
`instancia`, ou chame o `cjsg` de cada tribunal. Todos os tribunais estaduais
com `cjsg`, o TRF2, o TRF3 e o TRF4 têm a coluna; o STM e o TSE, que não têm turma recursal,
não. Tire as decisões das turmas, em vez de escolher as do 2º grau:

```python
df = jus.cjsg(["tjsp", "tjpb"], "dano moral", paginas=1)
df[df["instancia"] != "turma_recursal"]
```

Assim ficam as linhas em que a coluna sai vazia, porque a decisão não é de
nenhuma das duas instâncias ou porque o portal não diz de quem ela é. São todas
as do TJPB; as dos Tribunais de Alçada, já extintos, no TJPR, no TJRJ e no TJRS;
as de 1º grau que a busca do TJGO, do TJRN, do TJRO e do TJSC pode trazer; as sentenças do TRF2; as do
TJPI sem o órgão, como as súmulas; e as páginas que uma pasta de `retomada`
guardou antes de a coluna existir. A pasta que já estava completa sai sem a
coluna: para tê-la, colete numa pasta nova.

`baixar_sg` e `origem` continuam a fazer a mesma busca de antes, com
`DeprecationWarning`, e saem na 0.9.0.

A pasta de `retomada` começada na 0.7.0 guarda a busca numa instância só.
Repetir a chamada sem dizer a instância levanta `PastaRecusadaError`, para não
juntar duas buscas diferentes na mesma pasta: passe `turmas_recursais=False`
para continuar a coleta ou use outra pasta para a busca nova.

### TJSP e TJMS `cjpg`: de `data_julgamento_*` para `data_disponibilizacao_*` (depois da 0.7.0)

O eSAJ só filtra as sentenças pela data em que foram disponibilizadas, e o
juscraper oferecia esse filtro com o nome de data de julgamento. A busca é a
mesma; só o nome mudou:

| Antes                    | Agora                          |
|--------------------------|--------------------------------|
| `data_julgamento_inicio` | `data_disponibilizacao_inicio` |
| `data_julgamento_fim`    | `data_disponibilizacao_fim`    |
```python
# Antes
tjsp.cjpg("dano moral", data_julgamento_inicio="01/03/2024", data_julgamento_fim="31/03/2024")

# Depois: a mesma busca
tjsp.cjpg("dano moral", data_disponibilizacao_inicio="01/03/2024", data_disponibilizacao_fim="31/03/2024")
```

O nome antigo continua valendo no eSAJ, com `DeprecationWarning`, e sai na
0.9.0. Se você o usou para escolher sentenças pela data em que foram dadas, o
recorte foi feito pela disponibilização.

No eproc do TJSP, o filtro é mesmo o da data do julgamento: com
`fonte="eproc"`, use `data_julgamento_*`, sem aviso. Com `fonte="ambos"`, passe
as duas datas, uma para cada fonte; `data_julgamento_*` sozinho ainda vale para
as duas, com o aviso.

Em `jus.cjpg`, o período é `data_inicio` e `data_fim`, que cada portal aplica
à data que filtra (ver
[Buscar em vários tribunais](varios-tribunais.html.md)).

A pasta de `retomada` começada com o nome antigo continua com o novo.

### TJPA, TJRJ e TJTO: turmas recursais no `cjsg`, sentenças no `cjpg` (depois da 0.7.0)

O `cjsg` dos três também passa a trazer as decisões das turmas recursais, com
os mesmos `segundo_grau` e `turmas_recursais` e a mesma coluna `instancia` do
eSAJ (ver acima).

| Quero                          | TJPA, antes                    | TJRJ, antes               | TJTO, antes                       | Agora                    |
|--------------------------------|--------------------------------|---------------------------|-----------------------------------|--------------------------|
| Só o 2º grau (o padrão antigo) | sem `origem`                   | `origem="1"`              | `cjsg`                            | `turmas_recursais=False` |
| Só as turmas recursais         | `origem` com o nome das turmas | `origem="4"`              | `cjpg(tipo_documento="acordaos")` | `segundo_grau=False`     |
| As duas                        | `origem` com os dois nomes     | duas buscas e `pd.concat` | duas buscas e `pd.concat`         | o padrão                 |
- **TJPA.** `origem` continua a fazer a mesma busca, com `DeprecationWarning`,
  e sai na 0.9.0.
- **TJRJ.** Cada instância é uma busca do portal: `paginas=1` traz a primeira
  página de cada uma. `origem` continua, para os Tribunais de Alçada (`"2"` e
  `"3"`) e o Conselho da Magistratura (`"5"`), e não combina com os dois
  parâmetros.
- **TJTO.** Os acórdãos das duas instâncias vêm numa busca só; as
  monocráticas, em uma busca para cada. As sentenças são só das turmas.

O `cjpg` do TJTO trazia, sem `tipo_documento`, acórdãos de turma recursal, que
o portal guarda junto do 1º grau. O padrão agora são as sentenças:

```python
# Antes: acórdãos de turma recursal
tjto.cjpg("dano moral")
# Depois: os mesmos acórdãos
tjto.cjsg("dano moral", segundo_grau=False)

# Antes: as sentenças
tjto.cjpg("dano moral", tipo_documento="sentencas")
# Depois: as sentenças, sem as poucas de turma recursal
tjto.cjpg("dano moral")
```

A pasta de `retomada` do TJRJ começada na 0.7.0 continua com
`turmas_recursais=False`. As do TJPA e do TJTO não continuam, porque o tamanho
da página também mudou.

### TRF3, TJGO, TJES, TJMG e TJMT: as turmas recursais nos demais tribunais (depois da 0.7.0)

O `cjsg` do TRF3 também passa a trazer as decisões das turmas recursais, com
os mesmos `segundo_grau` e `turmas_recursais` e a mesma coluna `instancia` do
eSAJ (ver acima). O TJGO, o TJES e o TJSC já as traziam: neles, a busca sem
parâmetros não muda, e os dois nomes novos escolhem uma instância só.

| Quero                  | TRF3, antes               | TJGO, antes        | TJES, antes                        | Agora                    |
|------------------------|---------------------------|--------------------|------------------------------------|--------------------------|
| Só o 2º grau           | `cjsg`, o padrão          | `id_instancia=15`  | `jurisdicao="Tribunal de Justiça"` | `turmas_recursais=False` |
| Só as turmas recursais | `base="turmas_recursais"` | `id_instancia=151` | `jurisdicao="Turma Recursal"`      | `segundo_grau=False`     |
| As duas                | duas buscas e `pd.concat` | `cjsg`, o padrão   | `cjsg`, o padrão                   | o padrão                 |
```python
# Antes: só o TRF3
trf3.cjsg("medicamento")
# Depois: a mesma busca
trf3.cjsg("medicamento", turmas_recursais=False)

# Antes: as monocráticas das Turmas Recursais
trf3.cjsg("medicamento", base="monocraticas_turmas_recursais")
# Depois
trf3.cjsg("medicamento", base="monocraticas", segundo_grau=False)
```

- **TRF3.** Cada instância é uma busca do portal: `paginas=1` traz a primeira
  página de cada uma, e as duas custam o dobro dos pedidos. A pasta de
  `retomada` começada na 0.7.0 continua com `turmas_recursais=False` e
  `tamanho_pagina=10`, o tamanho de página de antes.
- **Nomes antigos.** `id_instancia`, `jurisdicao` e as duas `base` das turmas
  continuam a fazer a mesma busca, com `DeprecationWarning`, e saem na 0.9.0.
- **TJMG.** As turmas ficam em buscas do portal com outros filtros, e a busca
  sem `base` avisa que elas ficam de fora. Passe `base="acordaos"` para buscar
  só no tribunal sem o aviso, ou `base="turmas_recursais"` e
  `base="turmas_recursais_pje"` para buscá-las.
- **TJMT.** A coluna `instancia` traz `"segundo_grau"` e `"turma_recursal"` no
  lugar de `"Segunda"` e `"Recursal"`.
- **TJDFT, TJPE, TJPI, TJPR, TJRO, TJRR e TJRS.** A busca já trazia as turmas e
  não muda; a tabela ganha a coluna `instancia`. Não há parâmetro para escolher
  a instância: filtre pela coluna.
- **TJPB.** A busca também já trazia as turmas, mas o portal não diz de quem é
  cada decisão, e a coluna sai vazia. Para uma turma ou câmara só, use
  `id_orgao_julgador`.

### TJES `cjsg` e `cjpg`: de `data_julgamento_*` para `data_juntada_*` (depois da 0.7.0)

Nas bases do PJe (o `cjpg` e os cores `pje2g` e `pje2g_mono` do `cjsg`), o
portal do TJES só filtra as decisões pela data em que foram juntadas ao
processo, a da coluna `dt_juntada`, e o juscraper oferecia esse filtro com o
nome de data de julgamento. A busca é a mesma; só o nome mudou:

| Antes                    | Agora                 |
|--------------------------|-----------------------|
| `data_julgamento_inicio` | `data_juntada_inicio` |
| `data_julgamento_fim`    | `data_juntada_fim`    |
```python
# Antes
tjes.cjpg("dano moral", data_julgamento_inicio="01/03/2024", data_julgamento_fim="31/03/2024")

# Depois: a mesma busca
tjes.cjpg("dano moral", data_juntada_inicio="01/03/2024", data_juntada_fim="31/03/2024")
```

O nome antigo continua valendo, com `DeprecationWarning`, e sai na 0.9.0. A
pasta de `retomada` começada com ele continua com o novo.

Nos cores `legado` e `turma_recursal_legado` do `cjsg`, o portal filtra mesmo a
data do julgamento: o filtro continua `data_julgamento_*`, sem aviso, e
`data_juntada_*` é recusado.

`jus.cjsg` com `data_julgamento_*` recusa a chamada com o TJES na lista ou, com
`"todos"`, deixa-o de fora com um aviso. Para o período da juntada, chame o
`cjsg` do TJES.

### TJPI `cjsg`: de `data_julgamento_*` para `data_publicacao_*` (depois da 0.7.0)

O portal do TJPI só filtra pela data de publicação, e o juscraper oferecia esse
filtro com o nome de data de julgamento. A busca é a mesma; só o nome mudou:

| Antes                    | Agora                    |
|--------------------------|--------------------------|
| `data_julgamento_inicio` | `data_publicacao_inicio` |
| `data_julgamento_fim`    | `data_publicacao_fim`    |
```python
# Antes
tjpi.cjsg("dano moral", data_julgamento_inicio="01/03/2025", data_julgamento_fim="31/03/2025")

# Depois: a mesma busca
tjpi.cjsg("dano moral", data_publicacao_inicio="01/03/2025", data_publicacao_fim="31/03/2025")
```

O nome antigo continua valendo, com `DeprecationWarning`, e sai na 0.9.0. Se
você usou o filtro para escolher decisões pela data do julgamento, o recorte
foi feito pela publicação. `jus.cjsg` com `data_julgamento_*` trata o TJPI como
tribunal sem o filtro: recusa a chamada ou, com `"todos"`, deixa-o de fora com um
aviso.

A pasta de `retomada` começada com o nome antigo continua com o novo.

### TJRJ `cjsg`: todos os anos e todas as competências no padrão (depois da 0.7.0)

Sem `ano_inicio` nem `ano_fim`, o `cjsg` do TJRJ buscava só o ano corrente, e
sem `competencia`, só a cível, sem aviso. Agora busca todos os anos que o
formulário oferece, desde 1975, e cada competência das duas instâncias; a nova coluna
`competencia` diz de qual busca veio cada processo. Só com `ano_inicio`, a
busca continua indo até o ano corrente.

```python
# Antes: só a cível de 2026
tjrj.cjsg("tráfico de drogas")

# Depois: a mesma busca
tjrj.cjsg("tráfico de drogas", competencia=1, ano_inicio=2026, turmas_recursais=False)
```

- O número de pedidos cresce. `paginas=1` traz a página 1 de cada
  competência de cada instância. Sem `paginas`, um termo amplo é dividido por ano e pode levar
  dias: “tráfico de drogas” tinha 183.644 processos criminais em 26/12/2026,
  mais de 18 mil páginas, a cerca de 2,5 segundos cada, com a pausa. Restrinja
  os anos ou use `retomada`.
- O `cjsg_download` acrescenta a cada página a chave `Competencia`, de que o
  `cjsg_parse` tira a coluna. Nas páginas gravadas por uma versão anterior, a
  coluna sai vazia.
- A pasta de `retomada` começada na 0.7.0 sem `ano_inicio` ou sem
  `competencia` é recusada com `PastaRecusadaError`: use outra pasta para a
  busca nova. A antiga ainda se lê com `cjsg_parse(pasta)`. A começada com os
  dois continua com `turmas_recursais=False`, salvo a de vários anos que passa das 1.999 páginas, que
  recomeça dividida por ano, com um `UserWarning`.

### TJMT `cjsg_parse`: `tipo_consulta` deprecado (depois da 0.7.0)

`TJMTScraper.cjsg_parse(brutos, tipo_consulta=...)` nunca mudou a tabela: a
API traz o tipo de cada documento, acórdão ou decisão monocrática. O
argumento passa a emitir `DeprecationWarning` e sai na 0.9.0. Basta tirá-lo
da chamada: `tjmt.cjsg_parse(brutos)`. O filtro `tipo_consulta` do `cjsg` e
do `cjsg_download`, que escolhe o que a API busca, continua valendo.

### O número do processo em `processo`, no formato CNJ, em todo lugar (depois da 0.7.0)

O número do processo sai na coluna `processo`, com a máscara do CNJ
(`1000149-71.2024.8.26.0346`), como no `cjsg` dos tribunais e no ComunicaCNJ.
Assim, as tabelas dos tribunais e dos agregadores se juntam pelo número sem
renomear colunas (#12).

| Onde                                                                              | Antes                                | Depois                    |
|-----------------------------------------------------------------------------------|--------------------------------------|---------------------------|
| `cjpg`, `cjpg_parse` e `baixar_sentencas` do TJSP e do TJMS                       | `id_processo`                        | `processo`                |
| `cpopg` e `cpopg_parse` do TJSP, TJAC, TJAL, TJAM, TJCE e TJMS (tabela `basicos`) | `id_processo`                        | `processo`                |
| DataJud `listar_processos`                                                        | `numeroProcesso`, só com os dígitos  | `processo`, com a máscara |
| JusBR `download_documents`                                                        | `numero_processo`, só com os dígitos | `processo`, com a máscara |
| JusBR `cpopg`; PDPJ `cpopg`, `existe`, `documentos`, `movimentos` e `partes`      | `processo`, só com os dígitos        | `processo`, com a máscara |
| PDPJ `pesquisa`                                                                   | `numero_processo`                    | `processo`                |

Os filtros não mudam: `id_processo` no `cjpg`, `numero_processo` no DataJud e
no PDPJ. No JusBR, `processo_pesquisado` continua com o número como foi
consultado, e, no PDPJ, `numero_processo` continua com o número que a API
devolve. O número sem 20 dígitos, e o número pedido que não é um CNJ válido,
saem como vieram. O `id_processo` do STM é o código interno do processo no
portal, e não o número CNJ: ele não muda.

```python
# Antes
cjpg["id_processo"]
processos["numeroProcesso"]  # DataJud: "10004132220178260415"

# Depois
cjpg["processo"]
processos["processo"]  # "1000413-22.2017.8.26.0415"

# Para voltar a ter só os dígitos
processos["processo"].str.replace(r"\D", "", regex=True)

# Tabelas salvas antes da mudança (de CSV, leia com dtype=str, para não perder
# os zeros à esquerda). Troque "id_processo" pelo nome antigo da tabela.
if "processo" in df:  # retomada com tabelas de antes e de depois da mudança
    df["processo"] = df["processo"].fillna(df.pop("id_processo"))
else:
    df = df.rename(columns={"id_processo": "processo"})
df["processo"] = df["processo"].str.replace(
    r"^(\d{7})(\d{2})(\d{4})(\d)(\d{2})(\d{4})$", r"\1-\2.\3.\4.\5.\6", regex=True
)
```

Os downloads em lote aceitam as tabelas salvas antes: o `baixar_sentencas` lê
os códigos `cd_*`, e não o número, e o `download_documents` do JusBR e do PDPJ
aceita o número com ou sem a máscara. A pasta de `retomada` guarda as tabelas
já lidas: numa pasta começada antes da mudança, elas continuam com o nome e o
formato antigos, e só as novas saem como acima. Colete numa pasta nova ou junte
as colunas como acima. No `download_documents` do JusBR e do PDPJ, a pasta
começada com a tabela de um `cpopg` ou de um `documentos` anterior é recusada
(`PastaRecusadaError`) com a tabela coletada de novo, porque o número mudou:
no PDPJ, retome com a
tabela salva antes ou comece numa pasta nova; no JusBR, a pasta da 0.7.0 é
sempre recusada, e a coleta começa numa pasta nova.

### Classe, assunto e órgão julgador em `classe`, `assunto` e `orgao_julgador` (depois da 0.7.0)

Classe, assunto e órgão julgador saem com os nomes do `cjsg` dos tribunais,
onde a fonte permite separar sem adivinhar (#12). Só os nomes e os tipos
mudam: o valor sai como a fonte o escreve (“Apelação Cível” num tribunal,
“APELAÇÃO CÍVEL” em outro).

| Onde                                                                                                            | Antes                                   | Depois                                                                                                                      |
|-----------------------------------------------------------------------------------------------------------------|-----------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| `cjsg`, `cjsg_parse`, `baixar_acordaos` e `baixar_acordaos_por_processo` do TJSP, TJAC, TJAL, TJAM, TJCE e TJMS | só `classe_assunto`                     | `classe_assunto`, e também `classe` e `assunto`, separados pela lista de classes do portal                                  |
| `cjpg`, `cjpg_parse` e `baixar_sentencas` do TJSP e do TJMS                                                     | `vara`                                  | `orgao_julgador`                                                                                                            |
| `cpopg` e `cpopg_parse` do TJSP, TJAC, TJAL, TJAM, TJCE e TJMS (tabela `basicos`)                               | `vara`                                  | `orgao_julgador`                                                                                                            |
| TJGO `cjsg`                                                                                                     | `serventia`                             | `orgao_julgador`                                                                                                            |
| ComunicaCNJ `listar_comunicacoes`                                                                               | `nomeClasse`, `nomeOrgao`               | `classe`, `orgao_julgador`                                                                                                  |
| DataJud `listar_processos`                                                                                      | `classe` e `orgaoJulgador`, dicionários | `classe` e `orgao_julgador` em texto, com `classe_codigo`, `orgao_julgador_codigo` e `orgao_julgador_codigo_municipio_ibge` |
| Falcão `listar_decisoes`                                                                                        | a chave de cada coleção                 | `orgao_julgador`, além das chaves brutas                                                                                    |

O eSAJ escreve a classe e o assunto num texto só, `Apelação Cível / Condomínio`.
Separar na primeira barra erraria: a classe pode ter barra (“Apelação / Remessa
Necessária”), e o assunto também (“Esbulho / Turbação / Ameaça”). Por isso a
classe termina onde termina um nome da lista de classes do formulário de busca,
que vem com o juscraper e não custa pedido (#1466). Se a lista não resolve (a
classe não está nela e há duas barras ou mais, ou há duas leituras possíveis),
`classe` e `assunto` ficam vazios, um `UserWarning` diz em quantas linhas, e o
texto segue em `classe_assunto`. O `assuntos` do DataJud continua a lista da API, que não diz
qual é o principal. Os filtros não mudam (`vara` no `cjpg`, `orgao_julgador` no
DataJud).

```python
# Antes
cjpg["vara"]
processos["classe"].str["nome"]  # DataJud
comunicacoes["nomeOrgao"]

# Depois
cjpg["orgao_julgador"]
processos["classe"]  # e o código em processos["classe_codigo"]
comunicacoes["orgao_julgador"]

# Tabelas salvas antes da mudança: troque os nomes de acordo com a tabela acima
df = df.rename(columns={"vara": "orgao_julgador", "serventia": "orgao_julgador"})
```

Com `retomada=`, as tabelas já gravadas na pasta continuam com os nomes
antigos, e só as novas saem como acima: colete numa pasta nova ou junte as
colunas como acima.

### ComunicaCNJ `listar_comunicacoes`: de `numero_processo` para `processo` (depois da 0.7.0)

O número do processo sai na coluna `processo`, o nome usado pelas buscas dos
tribunais, e no formato CNJ (`7011534-06.2023.8.22.0007`). Antes, saía em
`numero_processo`, só com os 20 dígitos que a API manda. Agora as comunicações
e as decisões do `cjsg` se juntam pelo número do processo sem renomear a
coluna; as demais (`texto`, `codigoClasse`…) mantêm os nomes da API.
`nomeClasse` e `nomeOrgao` passaram depois a `classe` e `orgao_julgador` (seção
seguinte). O filtro `numero_processo` da busca e a coluna `numeroprocessocommascara`,
em que a API repete o número formatado, não mudam.

```python
# Antes
df["numero_processo"]  # "70115340620238220007"

# Depois
df["processo"]  # "7011534-06.2023.8.22.0007"

# Para voltar a ter só os dígitos
df["processo"].str.replace(r"\D", "", regex=True)

# DataFrames gravados antes da mudança (de CSV, leia com dtype=str, para não
# perder os zeros à esquerda)
if "processo" in df:  # retomada com páginas de antes e de depois da mudança
    df["processo"] = df["processo"].fillna(df.pop("numero_processo"))
else:
    df = df.rename(columns={"numero_processo": "processo"})
df["processo"] = df["processo"].str.replace(
    r"^(\d{7})(\d{2})(\d{4})(\d)(\d{2})(\d{4})$", r"\1-\2.\3.\4.\5.\6", regex=True
)
```

A pasta de `retomada` guarda as páginas já lidas. Numa pasta começada antes da
mudança, elas continuam com `numero_processo`, e só as páginas novas trazem
`processo`: colete numa pasta nova ou junte as duas colunas como acima.

### TJRS `cjsg`: de `tribunal` para `nome_tribunal` (depois da 0.7.0)

O nome do tribunal de onde vem a decisão (“Tribunal de Justiça do RS”,
“Turmas Recursais” ou “Tribunal de Alçada do RS”), que o portal chama
`nome_tribunal`, sai na coluna `nome_tribunal`, e não mais em `tribunal`.
A coluna `tribunal` fica para a sigla que `jus.cjsg` acrescenta (`"TJRS"`), e
nenhum `cjsg` a traz.

```python
# Antes
df["tribunal"]  # "Tribunal de Justiça do RS"

# Depois
df["nome_tribunal"]  # "Tribunal de Justiça do RS"

# DataFrames do cjsg do TJRS gravados antes da mudança (não a tabela de jus.cjsg,
# em que tribunal é a sigla e já vem certa)
if "nome_tribunal" in df:  # retomada com páginas de antes e de depois da mudança
    df["nome_tribunal"] = df["nome_tribunal"].fillna(df.pop("tribunal"))
else:
    df = df.rename(columns={"tribunal": "nome_tribunal"})
```

A pasta de `retomada` guarda as páginas já lidas. Numa pasta começada antes da
mudança, elas continuam com `tribunal`, e só as páginas novas trazem
`nome_tribunal`: colete numa pasta nova ou junte as duas colunas como acima.

### TJSP e TJMS `cjpg`: de `decisao` para `inteiro_teor` (depois da 0.7.0)

O texto da sentença sai na coluna `inteiro_teor`, como no `cjpg` do TJES e do
TJTO e no `cjsg` dos tribunais que trazem o texto inteiro, e não mais em
`decisao`. Vale para as linhas do eSAJ (TJSP e TJMS) e para as do eproc do
TJSP (`fonte="eproc"` ou `"ambos"`). Nas duas fontes, a coluna já trazia a
sentença inteira, do cabeçalho à assinatura; só o nome muda. Assim as tabelas
do `cjpg` se juntam com `pd.concat` e em `jus.cjpg` com o texto numa coluna
só (#1373). O `cjsg` não muda: lá, `decisao` continua o nome do dispositivo
ou do campo “DECISÃO” do portal.

```python
# Antes
df["decisao"]

# Depois
df["inteiro_teor"]

# DataFrames do cjpg do TJSP ou do TJMS gravados antes da mudança
if "decisao" in df:
    texto = df.pop("decisao")
    # Na retomada com páginas de antes e de depois da mudança, vêm as duas colunas.
    df["inteiro_teor"] = df["inteiro_teor"].fillna(texto) if "inteiro_teor" in df else texto
```

A pasta de `retomada` do eSAJ guarda as páginas já lidas. Numa pasta começada
antes da mudança, elas continuam com `decisao`, e só as páginas novas trazem
`inteiro_teor`: colete numa pasta nova ou junte as duas colunas como acima. A
subpasta `eproc` é relida a cada vez e sai já com `inteiro_teor`.

### TRF3 `cjsg`: o resultado dos acórdãos antigos em `decisao` (depois da 0.7.0)

Em quase todos os acórdãos julgados até 2016, e em parte dos de 2017 a 2023, o
portal do TRF3 só manda na busca o parágrafo do resultado (“decide a Egrégia
Terceira Turma…, por unanimidade, negar provimento”), no campo em que os
outros trazem o acórdão inteiro. Esse parágrafo sai agora na coluna nova
`decisao`, e `inteiro_teor` fica vazio (`None`) nessas linhas. O documento
completo vem por `baixar_acordaos` (#1344).

```python
trf3 = jus.scraper("trf3")
df = trf3.cjsg("medicamento", data_julgamento_inicio="2012-01-01", data_julgamento_fim="2012-12-31")

# Antes
df["inteiro_teor"]  # "Vistos e relatados estes autos..., decide a Egrégia Terceira Turma..."

# Depois
df["decisao"]
baixados = trf3.baixar_acordaos(df[df["inteiro_teor"].isna()])

# DataFrames do cjsg do TRF3 gravados antes da mudança: o acórdão inteiro cita o próprio número
so_resultado = [
    base == "acordaos" and isinstance(texto, str) and isinstance(processo, str) and processo not in texto
    for base, processo, texto in zip(df["base"], df["processo"], df["inteiro_teor"])
]
# decisao já existe na retomada com páginas de antes e de depois da mudança
df["decisao"] = df["decisao"].astype(object) if "decisao" in df else None
df.loc[so_resultado, "decisao"] = df.loc[so_resultado, "inteiro_teor"]
df.loc[so_resultado, "inteiro_teor"] = None
```

A pasta de `retomada` guarda as páginas já lidas. Numa pasta começada antes da
mudança, elas continuam com o parágrafo em `inteiro_teor`: colete numa pasta
nova ou use a receita acima, que serve também à tabela com páginas dos dois
tipos.

### TJRO `cjsg`: o documento inteiro em `inteiro_teor` (depois da 0.7.0)

O filtro `tipo` do TJRO escolhe os documentos: `EMENTA`, `ACÓRDÃO`,
`DECISÃO`, `SENTENÇA` e `VOTO`. O portal manda o texto de todos no
mesmo campo, e o parser o punha sempre na coluna `ementa`. Com
`tipo=["ACÓRDÃO"]`, `ementa` trazia o acórdão inteiro: o cabeçalho com as
partes, o relatório, o voto, a ementa e a assinatura do relator.

Agora a ementa sai em `ementa` só nas linhas do tipo `EMENTA`. Nas dos outros
tipos, o documento inteiro sai na coluna nova `inteiro_teor`, e `ementa` fica
vazia (`None`). Não há ciclo de deprecação: a coluna não tem como avisar quem
a lê, e manter o texto nas duas colunas duplicaria o dado.

O padrão de `tipo` também muda, de `["EMENTA"]` para `["EMENTA", "ACÓRDÃO"]`.
A busca sem `tipo` traz a ementa e o acórdão inteiro de cada julgamento, cada
um numa linha, e o total é a soma dos dois. Quem quer só as ementas, como
antes, passa `tipo=["EMENTA"]`; para contar julgamentos, conte as linhas de
um tipo só.

Três colunas novas, inteiras, ligam os documentos de um processo:
`id_processo`, o mesmo em todos eles, e `id_processo_documento` e
`id_documento_principal`. O `id_documento_principal` da ementa e do voto é o
`id_processo_documento` do acórdão. Cada sistema do tribunal
(`sistema_origem`: o PJe, `PJESG`, e o antigo, `SDSG_ACORDAO`…) numera os
seus documentos e processos, e o mesmo número pode aparecer nos dois: junte
pelo sistema e pelo id.

```python
tjro = jus.scraper("tjro")

# Antes: só as ementas; o acórdão, com tipo=["ACÓRDÃO"], vinha em ementa
df = tjro.cjsg("dano moral", paginas=1)

# Depois: só as ementas
df = tjro.cjsg("dano moral", paginas=1, tipo=["EMENTA"])

# Depois: as ementas e os acórdãos (o padrão), com o acórdão em inteiro_teor
df = tjro.cjsg("dano moral", paginas=1)
df.loc[df["tipo"] == "ACÓRDÃO", "inteiro_teor"]

# Para voltar a ter o texto de todos os tipos numa coluna só
df["texto"] = df["ementa"].fillna(df["inteiro_teor"])

# Cada ementa ao lado do seu acórdão
ementas = df[df["tipo"] == "EMENTA"]
acordaos = df[df["tipo"] == "ACÓRDÃO"]
pares = ementas.merge(
    acordaos[["sistema_origem", "id_processo_documento", "inteiro_teor"]],
    left_on=["sistema_origem", "id_documento_principal"],
    right_on=["sistema_origem", "id_processo_documento"],
    suffixes=("", "_acordao"),
)
```

A ementa e o acórdão de um mesmo processo podem cair em páginas diferentes da
busca, ou só um deles casar com o termo. Para ter os dois, busque pelo número
do processo (`numero_processo=`) com os dois tipos.

A pasta de `retomada` guarda as páginas já lidas, como tabelas. Numa pasta
começada antes da mudança, elas continuam com o texto em `ementa`, sem
`inteiro_teor` e sem as três colunas de id, e as colunas que só as páginas
novas trazem vão para o fim da tabela. Colete numa pasta nova ou mova o texto
dessas linhas:

```python
df = tjro.cjsg_parse("pasta")
# As colunas de agora, na ordem de agora; as que faltam entram vazias.
df = df.reindex(columns=tjro.cjsg_parse([]).columns)
antigas = df["tipo"].ne("EMENTA") & df["inteiro_teor"].isna()
df["inteiro_teor"] = df["inteiro_teor"].astype(object).mask(antigas, df["ementa"])
df["ementa"] = df["ementa"].mask(antigas)
```

As três colunas de id só vêm nas páginas novas: para ligar as ementas aos
acórdãos das páginas antigas, colete de novo.

A pasta começada sem `tipo`, com o padrão antigo, recusa a coleta com o novo,
com `PastaRecusadaError` (“parâmetros que diferem: tipo”), em vez de juntar
páginas só de ementas a páginas de ementas e acórdãos. Para continuá-la,
repita a chamada com `tipo=["EMENTA"]`.

### Downloads de documento: só o método em lote (depois da 0.7.0)

Cada download tinha dois métodos, um para um documento e outro para vários.
Fica só o de vários, que também serve para um. Os métodos abaixo, publicados
na 0.7.0, saíram, e chamá-los levanta `AttributeError`:

| Onde                   | Antes                                                           | Depois                         |
|------------------------|-----------------------------------------------------------------|--------------------------------|
| TJCE, TJMS, TJSP       | `baixar_acordao(cd_acordao, cd_foro)`                           | `baixar_acordaos`              |
| TJAC, TJAL, TJAM, TJSP | `baixar_acordao_por_processo(processo, data_julgamento)`        | `baixar_acordaos_por_processo` |
| TJMS, TJSP             | `baixar_sentenca(cd_processo, cd_foro, cd_documento, nm_alias)` | `baixar_sentencas`             |
| STM                    | `baixar_inteiro_teor(url_inteiro_teor)`                         | `baixar_inteiros_teores`       |
| TSE                    | `baixar_inteiro_teor(codigo_decisao)`                           | `baixar_inteiros_teores`       |
```python
# Antes
caminho = tjsp.baixar_acordao("2435067", "9061")

# Depois
um = pd.DataFrame([{"cd_acordao": "2435067", "cd_foro": "9061"}])
caminho = tjsp.baixar_acordaos(um)["caminho_acordao"].iloc[0]
```

- **Falha.** O método antigo levantava uma exceção. O lote devolve a linha com
  o caminho vazio e o `motivo_falha`: troque o `try`/`except` pela conferência
  dessa coluna. As exceções que ainda sobem estão em
  [Baixar um documento só]().
- **Colunas.** As que cada método pede estão em
  [Baixar um documento só]().
- **Arquivos.** O nome e a pasta não mudam: o que já foi baixado é
  reaproveitado sem pedido.

Saíram sem período de deprecação, por decisão do mantenedor antes da 1.0, para
simplificar a API.

### Módulos de reexportação, `run_chunked_search` e outros nomes removidos (depois da 0.7.0)

Saíram, sem deprecação (decisão do mantenedor, antes da 1.0), módulos que só
reexportavam nomes de outro lugar e nomes sem uso no pacote. O uso público
continua pelos métodos do raspador (`jus.scraper("tjsp").cjsg_parse(...)` e os
demais). Quem importava os nomes direto encontra o código nos módulos abaixo;
os de `juscraper.courts._esaj` são de pacote interno, que pode mudar sem aviso.

| Caminho removido                                                   | Onde está o código                                                                                                                          |
|--------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------|
| `juscraper.courts.tjsp.cjsg_parse`                                 | `juscraper.courts._esaj.parse` (`cjsg_parse_single_page`, sem o `_` do nome antigo; `cjsg_n_pags(html)` virou `cjsg_contagem(html).n_pags`) |
| `juscraper.courts.tjsp.cjpg_download`                              | `juscraper.courts._esaj.cjpg_download`; `QueryTooLongError` em `juscraper.courts.tjsp.exceptions`                                           |
| `juscraper.courts.tjsp.cjpg_parse`                                 | `juscraper.courts._esaj.cjpg_parse`                                                                                                         |
| `juscraper.courts.tjsp.cpopg_download`                             | `juscraper.courts._esaj.cpopg_download`                                                                                                     |
| `juscraper.courts.tjsp.cpopg_parse`                                | `juscraper.courts._esaj.cpopg_parse`, cujo `cpopg_parse_manager` exige o `metodo` (o do TJSP era `"TJSPScraper.cpopg_parse"`)               |
| `juscraper.courts.tjce.cjsg_download`                              | `juscraper.courts.tjce.client`                                                                                                              |
| `juscraper.courts.tjsp.schemas.OutputCPOPGTJSP`                    | `juscraper.courts._esaj.schemas.OutputCPOPGEsaj`                                                                                            |
| `juscraper.courts.tjsp.cposg_download`                             | `juscraper.courts._esaj.cposg_download`, cujo `baixar_cposg` recebe o raspador (e substitui o antigo `cposg_download_html`)                 |
| `juscraper.courts.tjsp.cposg_parse`                                | `juscraper.courts._esaj.cposg_parse`                                                                                                        |
| `juscraper.courts.tjsp.schemas.InputCPOSGTJSP` e `OutputCPOSGTJSP` | `juscraper.courts._esaj.schemas.InputCPOSGEsaj` e `OutputCPOSGEsaj`                                                                         |
| `TJSPScraper.u_base`                                               | `TJSPScraper.BASE_URL`                                                                                                                      |

`juscraper.utils.params.run_chunked_search` e `OpcoesDaDivisao` saíram sem
substituto direto: `iter_date_windows` divide o intervalo, e `juntar_janelas`
baixa as janelas e tira as linhas repetidas.

`iter_date_windows` perdeu o modo de janelas de N dias (`max_dias`), e
`max_anos` passou a ser obrigatório. Troque `max_dias=366`, o padrão antigo,
por `max_anos=1`: as janelas passam a terminar na véspera do aniversário do
início, o ano do calendário que o eSAJ aceita. O mesmo vale para o teto em
dias de `apply_input_pipeline_search(max_dias=...)` e de
`validate_intervalo_datas`, que agora fica em `juscraper.common.datas`: sem
`max_anos`, só o formato e a ordem das datas são conferidos.

Também saíram, sem uso no pacote: `juscraper.utils.params.OPEN_ENDED_DATE_FLOOR`
(use `OPEN_ENDED_DATE_FLOOR_DATE.strftime("%d/%m/%Y")`), os aliases de tipo
`CompetenciaAceita` e `OrigemAceita` de `juscraper.courts.tjrj.client` (os tipos
dos filtros estão em `juscraper.courts.tjrj.schemas`) e `PESQUISA_URL` de
`juscraper.courts.tse.download` (a URL de cada catálogo sai de `catalogo_url`).

### Construtores: `verbose` e `download_path` sem efeito removidos

Os argumentos de construtor que eram aceitos sem mudar nada saíram sem ciclo
de deprecação. Passá-los levanta `TypeError`.

- `download_path` e `set_download_path()` ficam só nos raspadores que gravam
  nessa pasta: TJSP, TJAC, TJAL, TJAM, TJCE, TJMS, TJPE, TRF1, TRF3, TRF5,
  TSE, STM e Falcão. Nos demais, tire o argumento; para guardar uma coleta
  numa pasta, use `retomada=`.
- `verbose` e `set_verbose()` saíram de todos os raspadores, menos o Falcão.
  As mensagens informativas saem sempre pelo `logging`, no logger
  `juscraper`, e o Python só as mostra se o `logging` estiver configurado
  para isso. No Falcão, `verbose=0` (ou `set_verbose(0)`) continua escondendo a barra
  de progresso.
- Os construtores que aceitavam `verbose` ou `download_path` por posição
  passam a aceitar só argumentos nomeados; no DataJud, `api_key` continua
  podendo ir por posição. A lista está no CHANGELOG.

```python
# Antes
tjpi = jus.scraper("tjpi", verbose=1, download_path="dados")
datajud = jus.scraper("datajud", verbose=2)

# Depois
import logging

logging.basicConfig()
logging.getLogger("juscraper").setLevel(logging.INFO)  # DEBUG mostra cada pedido ao DataJud
tjpi = jus.scraper("tjpi")
datajud = jus.scraper("datajud")
```

### `BotChallengeBlockedError` pede `bot_manager` (depois da 0.7.0)

Quem constrói `BotChallengeBlockedError` passa a dizer qual bot manager (o
sistema que filtra robôs) bloqueou: `bot_manager` é obrigatório e só por nome.
Antes, sem ele, o erro presumia a Akamai e a mensagem falava em “HTTP 403”,
fosse qual fosse o bloqueador e o status. A mensagem padrão deixa de citar o
status. Sem `bot_manager`, o construtor levanta `TypeError`:

```python
# antes
BotChallengeBlockedError("TRF3", url)
# depois
BotChallengeBlockedError("TRF3", url, bot_manager="Akamai")
```

Só muda quem cria o erro (em testes, por exemplo). O `except BotChallengeBlockedError` e os atributos continuam valendo sem mudança.

### `DesafioF5Error` em `juscraper.core.exceptions` (0.7.0)

O desafio em JavaScript do bot manager F5 (o sistema que filtra robôs)
aparece no TRF6 e no TJRO, e a exceção passou do TRF6 para o core. Importe-a
de `juscraper.core.exceptions`. O import por
`juscraper.courts.trf6.download` emitia `DeprecationWarning` na 0.7.0 e saiu
na versão seguinte.
O construtor passou de `DesafioF5Error(url)` a
`DesafioF5Error(tribunal, url, dica)`. O `except DesafioF5Error` e o
`except BotChallengeBlockedError` continuam valendo sem mudança.

### Remoção de `juscraper.utils.sanitize_filename` na 0.7.0

A função saiu sem substituto. Se precisar manter a mesma transformação dos
nomes de arquivo, copie a função da versão anterior para o seu projeto.

### Extras opcionais renomeados na 0.7.0

Um extra é um conjunto opcional de pacotes que você instala junto com o
juscraper. A 0.7.0 tem um extra por recurso, sem nomes alternativos. Os dois
extras que instalavam o Playwright viraram um só, `navegador`, e saíram os
extras com nome de tribunal:

| Extra antigo          | Instale                                                              |
|-----------------------|----------------------------------------------------------------------|
| `waf`, `stf`, `govbr` | `navegador`                                                          |
| `tjmg`                | `captcha`                                                            |
| `firefox`             | removido com o `auth_firefox()`; use `auth_govbr()`, com `navegador` |

O pip não falha com um extra que não existe mais: `pip install 'juscraper[stf]'` instala o juscraper sem o Playwright, só com um aviso
(`WARNING: juscraper 0.7.0 does not provide the extra 'stf'`). A primeira
chamada que precisa do pacote levanta então `ExtraAusenteError`, com o extra
a instalar (`pip install 'juscraper[navegador]'`). Depois da 0.7.0, o
`navegador` só serve ao STF e ao TJPE: o `auth_govbr()`, o `cjsg` do TSE e do
TJGO e o `cpopg` do TJMS usam o Chrome já instalado no computador, sem extra.

### `JusbrScraper.auth_firefox()`: removido, use `auth_govbr()`

O `JusbrScraper.auth_firefox()` e o extra `firefox` saíram na 0.7.0; chamar
o método levanta `AttributeError`. Ele lia a sessão do SSO (o login único)
da PDPJ no perfil do Firefox e não aproveitava o refresh token (o código que
renova o acesso), então a coleta parava quando o token vencia. Use `auth_govbr()`: ele faz o login no gov.br no Chrome,
no Chromium ou no Edge já instalado no computador (sem precisar de extra
opcional), guarda o token em cache e o renova sozinho (ver
[Instalação e acesso](setup.html.md#login-no-jusbr-e-no-pdpj)). Sem
navegador com janela, passe a `auth(token)` um token já obtido.

### Nomes e valores deprecados removidos na 0.7.0

A versão 0.7.0 removeu de uma vez todos os nomes alternativos (aliases),
valores e atalhos por posição deprecados, inclusive os que estavam marcados
para sair só na 1.0.

- Nomes antigos levantam `TypeError`, e a mensagem lista o nome
  desconhecido.
- Valores antigos levantam `ValidationError`.
- Um parâmetro que passou a ser aceito só pelo nome (*keyword-only*) levanta
  `TypeError` quando é passado por posição.

Nada é ignorado em silêncio. As seções abaixo mostram o substituto de cada
um; a lista completa está no changelog (o registro de mudanças do projeto).

### De `query` / `termo` para `pesquisa`

```python
# Antes
scraper.cjsg(query="direito civil")
scraper.cjsg_download(termo="direito civil")

# Depois
scraper.cjsg(pesquisa="direito civil")
scraper.cjsg_download(pesquisa="direito civil")
```

### De `_de/_ate` e `data_inicio/fim` para `_inicio/_fim`

```python
# Antes
scraper.cjsg("teste", data_julgamento_de="01/01/2023", data_julgamento_ate="31/12/2023")
scraper.cjsg("teste", data_inicio="01/01/2023", data_fim="31/12/2023")

# Depois
scraper.cjsg("teste", data_julgamento_inicio="01/01/2023", data_julgamento_fim="31/12/2023")
```

### Tamanho da página e nomes de filtro no plural

Use `tamanho_pagina` no lugar dos nomes próprios de cada tribunal listados
em [Tamanho da página](). Use também o singular `classe` /
`assunto` / `vara` no lugar de `classes` / `assuntos` / `varas` (`cjpg` do
eSAJ no TJSP e no TJMS, `cjsg` do TJBA, `listar_processos` /
`contar_processos` do DataJud).

### Mudança no padrão de paginação

```python
# Antes: o padrão era paginas=1 (só a primeira página)
scraper.cjsg(pesquisa="teste")           # baixava 1 página
scraper.cjsg(pesquisa="teste", paginas=3) # baixava as páginas 1 a 3

# Depois: o padrão é paginas=None (todas as páginas)
scraper.cjsg(pesquisa="teste")            # baixa TODAS as páginas
scraper.cjsg(pesquisa="teste", paginas=1) # baixa só a página 1
scraper.cjsg(pesquisa="teste", paginas=3) # baixa as páginas 1 a 3
```

### TRF1 e TRF3 passam de `htmls` para `brutos` em `cpopg_parse`

Nos dois tribunais, `cpopg_download` devolve um dicionário de respostas JSON
por CNJ. Passe esses dicionários em `brutos`. O argumento `htmls=` levanta
`TypeError`. Quem guardou HTML do portal antigo precisa baixar os processos
de novo.

```python
# Antes (vale também para o TRF1)
htmls = trf3.cpopg_download(cnjs)
df = trf3.cpopg_parse(htmls=htmls, id_cnj_list=cnjs)

# Agora
brutos = trf3.cpopg_download(cnjs)
df = trf3.cpopg_parse(brutos=brutos, id_cnj_list=cnjs)
```

### De `campo`, `query_scope` e `inteiro_teor` para `buscar_em`

STM, TJSC, STF e TJDFT aceitam `buscar_em="ementa"` ou
`buscar_em="inteiro_teor"`. O nome antigo do filtro levanta `TypeError`. No
TJPA, `buscar_em` também saiu, porque o portal ignora a escolha (ver
[TJBA, TJPA, TJRR, TJES e TJRN: filtros ignorados e nomes `id_*` removidos](),
abaixo). Um valor antigo passado a `buscar_em` (`"I"`, `"inteiroTeor"`,
`True`) levanta `ValidationError`.

| Tribunal   | Antes                                                      | Depois                                                |
|------------|------------------------------------------------------------|-------------------------------------------------------|
| STM        | `campo="ementa"` / `"inteiro_teor"` / `"numero"`           | `buscar_em=` com o mesmo valor                        |
| TJSC       | `campo="E"` / `campo="I"`                                  | `buscar_em="ementa"` / `buscar_em="inteiro_teor"`     |
| TJPA       | `query_scope="ementa"` / `"inteiroTeor"` / `"inteiroteor"` | retirar: o portal procura na ementa e no inteiro teor |
| STF, TJDFT | `inteiro_teor=False` / `inteiro_teor=True`                 | `buscar_em="ementa"` / `buscar_em="inteiro_teor"`     |
```python
# Antes
tjsc.cjsg("dano moral", campo="I")
stf.listar_decisoes("pejotização", inteiro_teor=True, paginas=1)

# Depois
tjsc.cjsg("dano moral", buscar_em="inteiro_teor")
stf.listar_decisoes("pejotização", buscar_em="inteiro_teor", paginas=1)
```

### STF: acórdãos por padrão, e a contagem separada por tipo (depois da 0.7.0)

`listar_decisoes` sem `base` traz os acórdãos, e não mais as monocráticas.
`contar_decisoes` devolve um dicionário com a contagem de cada tipo e não
recebe mais `base`. A tabela com o total e as facetas, que era o retorno dele,
vem de `listar_facetas`.

```python
# Antes
stf.listar_decisoes("pejotização", paginas=1)       # monocráticas
facetas = stf.contar_decisoes("pejotização")        # tabela, só das monocráticas

# Depois
stf.listar_decisoes("pejotização", base="decisoes", paginas=1)
facetas = stf.listar_facetas("pejotização", base="decisoes")
stf.contar_decisoes("pejotização")
# {'acordaos': 441, 'decisoes': 3491, 'sumulas': 0, 'informativos': 0}
```

A pasta de `retomada` começada sem `base` até a 0.7.0 guarda monocráticas. A
mesma chamada agora pede acórdãos e é recusada com `PastaRecusadaError`, em vez
de juntar as duas bases. Para continuá-la, passe `base="decisoes"`.

### Filtros por nome em `cjsg` e `cjsg_download`

No TJBA, TJDFT, TJES, TJMG, TJMT, TJPA, TJPB, TJPE, TJPI, TJPR, TJRJ,
TJRN, TJRO, TJRR, TJRS, TJSC e TJTO, apenas `pesquisa` e `paginas` podem ser
passados por posição. A documentação de `cjsg` lista os filtros aceitos
por nome nos dois métodos. Por exemplo, no TJSC, a terceira posição em
`tjsc.cjsg("dano moral", 1, "inteiro_teor")` levanta `TypeError`. Use
`tjsc.cjsg("dano moral", 1, buscar_em="inteiro_teor")`.

### Filtros booleanos só por nome

Os parâmetros booleanos (os que recebem `True` ou `False`) passaram a ser
aceitos só pelo nome, junto com os parâmetros que vêm depois deles na
assinatura. Isso vale para:

- `cjsg`/`cjsg_download` no TJBA, TJDFT, TJES, TJMT, TJPB, TJRJ, TJRO e
  TJTO (e também `cjpg`/`cjpg_download` no TJTO);
- `cpopg` no TJPE, no TRF1 e no TRF5.

Passá-los por posição levanta `TypeError`.

```python
# Antes
trf1.cpopg("0000000-00.0000.4.01.0000", True)

# Depois
trf1.cpopg("0000000-00.0000.4.01.0000", download_pecas=True)
```

### eSAJ `cjsg`, eSAJ `cjpg` e TRF6 `cpopg`: de `relatora`/`magistrado` para `relator`

Os parsers (as partes do código que leem as páginas) transformavam o rótulo
do portal no nome da coluna:

- os portais do eSAJ (TJAC, TJAL, TJAM, TJCE, TJMS e TJSP) rotulam o relator
  como “Relator(a):”, o que virava a coluna `relatora` no `cjsg`;
- a busca de primeiro grau do eSAJ (`cjpg`, no TJSP e no TJMS) rotula o juiz
  como “Magistrado:”, o que virava `magistrado`;
- o `cpopg` do TRF6 (eproc) fazia o mesmo com o juiz na capa do processo.

Agora todos entregam `relator`, o nome usado pelos outros tribunais, também
nas decisões de primeiro grau. No TJSP, as linhas do `cjsg` com o rótulo
“Relator:” já saíam como `relator`; assim, uma busca com os dois rótulos
dividia o relator em duas colunas. Agora é uma coluna só. Não há ciclo de
deprecação: um DataFrame não consegue manter os dois nomes sem duplicar os
dados.

```python
# Antes
df["relatora"]    # cjsg do eSAJ
df["magistrado"]  # cjpg do eSAJ, cpopg do TRF6

# Depois
df["relator"]

# DataFrames gravados antes da mudança
df = df.rename(columns={"relatora": "relator", "magistrado": "relator"})
```

### TJDFT `cjsg`: dos nomes de coluna da API para os nomes canônicos

O parser do TJDFT passava os registros da API sem mexer neles. Por isso, o
DataFrame trazia as chaves da API em camelCase (palavras emendadas com
maiúscula, como `nomeRelator`) e não tinha as colunas que todos os outros
tribunais devolvem. Quatro delas passam a ter os nomes canônicos:

- `nomeRelator` vira `relator`;
- `descricaoOrgaoJulgador` vira `orgao_julgador`;
- `dataJulgamento` vira `data_julgamento`;
- `dataPublicacao` vira `data_publicacao`.

As outras chaves da API (`decisao`, `codigoClasseCnj`, `turmaRecursal`…)
mantêm os nomes, porque não têm um equivalente canônico. Não há ciclo de
deprecação: um DataFrame não consegue manter os dois nomes sem duplicar os
dados.

```python
# Antes
df[["nomeRelator", "descricaoOrgaoJulgador", "dataJulgamento", "dataPublicacao"]]

# Depois
df[["relator", "orgao_julgador", "data_julgamento", "data_publicacao"]]

# DataFrames gravados antes da mudança
df = df.rename(columns={
    "nomeRelator": "relator",
    "descricaoOrgaoJulgador": "orgao_julgador",
    "dataJulgamento": "data_julgamento",
    "dataPublicacao": "data_publicacao",
})
```

### TJDFT `cjsg`: o texto inteiro em `inteiro_teor` (depois da 0.7.0)

O texto inteiro das decisões sai na coluna `inteiro_teor`: o dos acórdãos, um
parágrafo por linha, e o das monocráticas, numa linha só, como a API o manda.
Nos acórdãos, ele é novo: a busca passa a pedir o texto à API, que antes
mandava só a ementa e, em `decisao`, a linha do resultado. Nas monocráticas, o
texto já vinha numa coluna `inteiroTeor`, com o nome da API, que sai da tabela.
`ementa` e `decisao` não mudam. Não há ciclo de deprecação: a coluna não tem
como avisar quem a lê, e mantê-la duplicaria um texto longo em cada linha.

```python
# Antes (só nas monocráticas; nos acórdãos, o texto não vinha)
df["inteiroTeor"]

# Depois (acórdãos e monocráticas)
df["inteiro_teor"]

# DataFrames gravados antes da mudança
df = df.rename(columns={"inteiroTeor": "inteiro_teor"})
```

Nas tabelas gravadas antes, `inteiro_teor` fica com as quebras de linha e os
espaços da API, e vazio nos acórdãos: o texto deles só vem numa coleta nova.

A pasta de `retomada` guarda as páginas já lidas. Numa pasta começada antes da
mudança, elas continuam com `inteiroTeor` e com os acórdãos sem o texto, e só
as páginas novas trazem `inteiro_teor`. Para ter o texto de todos os acórdãos,
colete numa pasta nova. Para só juntar as duas colunas:

```python
if "inteiroTeor" in df and "inteiro_teor" in df:  # páginas de antes e de depois
    df["inteiro_teor"] = df["inteiro_teor"].fillna(df.pop("inteiroTeor"))
```

### TJPI `cjsg`: `inteiro_teor` vazio nos acórdãos (depois da 0.7.0)

Nos acórdãos, a busca do TJPI só dá a ementa, com uma citação no fim (classe,
número, relator, órgão e data). O texto saía em `inteiro_teor`, como se fosse
a decisão, e `ementa` trazia só o começo dele. Agora, nas linhas de acórdão:

- `ementa` traz a ementa inteira;
- `inteiro_teor` fica vazio (`None`);
- a classe, o relator e o órgão da citação saem em `classe` e nas colunas
  novas `relator` e `orgao_julgador`, também nas decisões terminativas.

O acórdão com o relatório e o voto vem por `baixar_acordaos`. Nas decisões
terminativas, nas súmulas e nas teses, `inteiro_teor` não muda; `ementa` muda,
como diz a seção seguinte.
Não há ciclo de deprecação: a coluna não tem como avisar quem a lê, e manter a
ementa nas duas duplicaria o dado.

```python
tjpi = jus.scraper("tjpi")
df = tjpi.cjsg("dano moral", paginas=1, tipo="Acórdão")

# Antes: a ementa inteira, com a citação
df["inteiro_teor"]

# Depois: a ementa inteira
df["ementa"]

# O acórdão com o relatório e o voto, em HTML
df = tjpi.baixar_acordaos(df, diretorio="tjpi")

# Para voltar a ter o texto de todos os tipos numa coluna só
df["texto"] = df["inteiro_teor"].fillna(df["ementa"])
```

A pasta de `retomada` guarda as páginas já lidas. Numa pasta começada antes da
mudança, elas continuam com a `ementa` cortada, com o texto em `inteiro_teor` e
sem as colunas novas: colete numa pasta nova.

### TJPI `cjsg`: `ementa` vazia nas decisões sem ementa (depois da 0.7.0)

Nas decisões terminativas, nas súmulas e nas teses, `ementa` trazia o `resumo`
(o trecho que a página mostra) quando o texto não tinha o rótulo “Ementa:”, e a
ementa de um precedente quando o rótulo era o de um julgado citado. Agora traz
só a ementa da própria decisão, inteira, e sai `None` quando não há uma, ou
quando o texto foge das formas que o parser reconhece (2 de 164 decisões de uma
conferência de 25/12/2026). O acórdão sem ementa no texto também sai `None`.
`resumo` e `inteiro_teor` não mudam. Não há ciclo de deprecação: a coluna não
tem como avisar quem a lê.

```python
df = jus.scraper("tjpi").cjsg("dano moral", paginas=1)

# Só as decisões com ementa
df[df["ementa"].notna()]

# Para voltar a ter o trecho da página onde não há ementa
df["ementa"] = df["ementa"].fillna(df["resumo"])
```

A pasta de `retomada` começada antes da mudança guarda as páginas já lidas, com
a `ementa` antiga: colete numa pasta nova.

### TJPE `cjsg`: o novo sistema de busca (+Jurisprudência)

Em dezembro de 2026, o TJPE passou a sua busca de jurisprudência para o
+Jurisprudência (`consultajurisprudencia.app.tjpe.jus.br`), uma API JSON. A
busca antiga, em JSF, responde “Nenhum documento encontrado” a todo termo.
Por isso, o `cjsg` mudou sem período de transição. Os filtros mantêm os
nomes e os valores (`relator` pelo nome, como na lista do formulário;
`classe` e `assunto` pelo código do CNJ). O que mudou:

- Cada página tem 100 decisões, e não 5. O teto é de 10.000 decisões por
  busca (páginas 1 a 100), e não de 1.000.
- Sem `meio_tramitacao`, e com `tipo_decisao="todos"`, há uma busca só, e
  não uma por meio de tramitação ou por tipo de decisão: a API soma os
  resultados corretamente. `meio_tramitacao` aceita só `"FISICO"` ou
  `"ELETRONICO"`.
- `relator`, `classe` ou `assunto` fora das listas do formulário levantam
  `ValueError` antes da busca (o portal antigo levantava
  `BuscaRecusadaError`). `pesquisa` com mais de 100 caracteres levanta
  `ValidationError`.
- Colunas: `url_inteiro_teor` saiu (a API não tem link; o texto completo
  está na linha). São novas `numero_antigo`, `tipo_decisao` (`"acordao"` ou
  `"monocratica"`) e `id_documento`. `processo` é só o número do CNJ (o
  portal antigo punha a classe na frente dele). O texto completo está em
  `acordao` (em `decisao`, nas decisões monocráticas).
- `ementa` é `None` quando a API não tem a ementa da decisão: em todas as
  decisões monocráticas e em parte dos acórdãos eletrônicos. Em 18/12/2026,
  dos 100 primeiros acórdãos eletrônicos de “dano moral” julgados em março
  de cada ano de 2015 a 2026, entre 2 e 100 tinham a ementa, conforme o
  ano.
- `cjsg_download` devolve um dicionário por página
  (`{"total": ..., "jurisprudencias": [...]}`), e não HTML.
  `cjsg_parse` não aceita mais `tipo_decisao`, que na 0.7.0 não tinha
  efeito e emitia `DeprecationWarning`: o tipo de cada decisão vem na coluna
  `tipo_decisao`, e passar o parâmetro levanta `TypeError`.

### TJES, TJPB, TJPE, TJRN e TJRO: filtros renomeados removidos

Os nomes de filtro renomeados na 0.3.0 ficaram deprecados por um ciclo de
versões e saíram na 0.7.0. Passar um nome antigo levanta `TypeError`, com o
nome na mensagem. O nome canônico manda o mesmo valor ao portal.

| Tribunal         | Nome antigo          | Nome canônico                   |
|------------------|----------------------|---------------------------------|
| TJPB, TJRN, TJRO | `nr_processo`        | `numero_processo`               |
| TJES, TJRO       | `magistrado`         | `relator`                       |
| TJES, TJRO       | `classe_judicial`    | `classe`                        |
| TJPE             | `classe_cnj`         | `classe`                        |
| TJPE             | `assunto_cnj`        | `assunto`                       |
| TJPB             | `id_classe_judicial` | `id_classe`                     |
| TJRN             | `id_classe_judicial` | `classe` (ver a seção seguinte) |
```python
# Antes
tjro.cjsg("dano moral", nr_processo="0000000-00.0000.8.22.0000", magistrado="FULANO")

# Depois
tjro.cjsg("dano moral", numero_processo="0000000-00.0000.8.22.0000", relator="FULANO")
```

### TJBA, TJPA, TJRR, TJES e TJRN: filtros ignorados e nomes `id_*` removidos

Na 0.7.0, saíram sem ciclo de deprecação os filtros que nunca filtraram: o
servidor devolvia o mesmo resultado com qualquer valor (auditoria de
17/12/2026, #1127). Passá-los levanta `TypeError`.

O `tipo_decisoes_monocraticas` do TJBA, que também saiu, voltou na versão
seguinte, porque filtra (ver [TJBA `cjsg`]()).

| Tribunal    | Filtro removido   | O que fazer                                                                                                |
|-------------|-------------------|------------------------------------------------------------------------------------------------------------|
| TJPA `cjsg` | `buscar_em`       | retirar: o portal procura na ementa e no inteiro teor                                                      |
| TJPA `cjsg` | `query_type`      | ligar as palavras com `E` no termo para exigir todas (`"furto E roubo"`); soltas, basta uma                |
| TJRR `cjsg` | `especie`         | filtrar pela coluna `tipo_decisao`                                                                         |
| TJES `cjpg` | `jurisdicao`      | retirar: o core `pje1g` não tem o campo; no `cjsg`, é o nome antigo de `segundo_grau` e `turmas_recursais` |

No `cjsg` do TJES, os cores `legado` e `turma_recursal_legado` recusam com
`ValidationError` os filtros que não têm, e que viravam busca no texto:
`assunto` e `jurisdicao` nos dois, e `classe` no `legado`. Retire-os da
busca nesses cores.

No TJRN, os filtros com prefixo `id_` recebem o nome, e não o id, e passam
aos nomes canônicos. O valor e o pedido ao portal não mudam; o nome antigo
levanta `TypeError`.

| Nome antigo         | Nome novo        |
|---------------------|------------------|
| `id_classe`         | `classe`         |
| `id_orgao_julgador` | `orgao_julgador` |
| `id_relator`        | `relator`        |
| `id_colegiado`      | `colegiado`      |
```python
# Antes
tjpa.cjsg("furto roubo", query_type="anywords", buscar_em="inteiro_teor")
tjrn.cjsg("dano moral", id_relator="NOME DO RELATOR")

# Depois
tjpa.cjsg("furto E roubo")
tjrn.cjsg("dano moral", relator="NOME DO RELATOR")
```

### Flexibilidade no formato das datas

Os endpoints ligados à conversão de datas aceitam vários formatos e os
convertem para o formato que o servidor espera. Em cada tribunal, os
exemplos abaixo produzem o mesmo pedido:

```python
import datetime as dt
import juscraper as jus

tjsp = jus.scraper("tjsp")     # servidor eSAJ (DD/MM/AAAA)
tjdft = jus.scraper("tjdft")   # servidor REST JSON (AAAA-MM-DD)

# Texto, em qualquer um dos quatro formatos aceitos, convertido por dentro:
tjsp.cjsg("dano moral", paginas=1, data_julgamento_inicio="01/03/2024")
tjsp.cjsg("dano moral", paginas=1, data_julgamento_inicio="2024-03-01")
tjdft.cjsg("habeas",    paginas=1, data_publicacao_inicio="01/03/2024")
tjdft.cjsg("habeas",    paginas=1, data_publicacao_inicio="2024-03-01")

# Ou passe um date / datetime direto:
tjsp.cjsg("dano moral", paginas=1, data_julgamento_inicio=dt.date(2024, 3, 1))
```

## Divisão automática por data (família eSAJ)

Vários endpoints do eSAJ (`cjpg`/`cjsg` no TJSP e no TJMS, e `cjsg` no TJAC,
no TJAL, no TJAM e no TJCE) aceitam, em cada pedido, uma janela de no máximo
um ano em `data_julgamento_*` (no `cjpg`, em `data_disponibilizacao_*`). Quando você pede um intervalo maior, o
raspador divide o pedido **automaticamente** em janelas de um ano do
calendário, busca cada uma e junta os resultados.

Na junção, as decisões repetidas saem: o raspador compara `cd_acordao` (no
`cjsg`) ou `cd_documento` (no `cjpg`). Até a #1089, o `cjpg` comparava
`id_processo`, o que guardava só a primeira decisão de um processo com
decisões em janelas diferentes. Uma linha sem a chave é mantida.

Cada janela termina no dia anterior à mesma data um ano depois
(`01/01/2013` a `31/12/2013`, depois `01/01/2014` a `31/12/2014`). O
servidor do eSAJ só aceita a data final estritamente antes da
inicial mais um ano do calendário, e responde HTTP 404 nos
outros casos. Por isso, uma contagem fixa de dias ou sairia do compasso ou
produziria janelas que o servidor recusa.

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")

# Intervalo de vários anos: o raspador faz um pedido por ano, por dentro,
# e devolve um único DataFrame, sem repetições.
df = tjsp.cjsg(
    pesquisa="dano moral",
    data_julgamento_inicio="01/01/2018",
    data_julgamento_fim="31/12/2024",
)
```

O comportamento é controlado por `auto_chunk: bool = True` (ligado por
padrão). Com `auto_chunk=False`, um intervalo de `data_julgamento_*` que o
servidor recusaria (com o fim na mesma data um ano depois, ou mais tarde)
levanta `ValueError` antes de qualquer pedido. Isso ajuda quem quer validar
a entrada e falhar antes de enviar uma coleta longa. `data_publicacao_*`
nunca é dividido; por isso, a mesma conferência vale para ele nos dois
modos:

```python
tjsp.cjsg(
    pesquisa="dano moral",
    data_julgamento_inicio="01/01/2018",
    data_julgamento_fim="31/12/2024",
    auto_chunk=False,  # levanta ValueError ("aceita no máximo 1 ano(s)")
)
```

**Quando uma janela falha.** Se uma janela ainda falha depois das novas
tentativas de HTTP (erros de rede, status 4xx, 5xx), o raspador tenta as
janelas restantes e depois levanta
`juscraper.core.exceptions.ColetaParcialError`. Um resultado parcial nunca
volta como se fosse completo. O erro carrega o trabalho já feito:
`.resultado` guarda o DataFrame, sem repetições, das janelas que deram
certo, e `.falhas` lista `(inicio, fim, exception)` das que é preciso
tentar de novo:

```python
from juscraper.core.exceptions import ColetaParcialError

try:
    df = tjsp.cjsg("dano moral", data_julgamento_inicio="01/01/2018", data_julgamento_fim="31/12/2024")
except ColetaParcialError as erro:
    df = erro.resultado
    print(erro.falhas)
```

O `cjsg` e o `cjsg_download` paginados dos outros tribunais (e o `cjpg` do
TJES e do TJTO), o `listar_comunicacoes` do ComunicaCNJ e o `pesquisa` do
PDPJ também o levantam quando uma página de resultados falha com outra
página já baixada (ver [Paginação]()). A busca para nessa página:

- `.resultado` guarda as páginas lidas antes dela (como DataFrame, também no
  `cjsg_download`);
- `.falhas` guarda só essa falha;
- a mensagem lista as páginas que faltam, para pedir de novo com
  `paginas=`.

No TJRS, isso inclui uma página respondida com um erro do Solr (o motor de
busca do portal) no lugar dos resultados (`TJRSBuscaError`); no TJTO, uma
busca bloqueada pelo AWS WAF (o filtro de tráfego da Amazon). Uma falha na
primeira página pedida levanta a exceção original.

**DataJud.** O `listar_processos` do DataJud segue a mesma regra. Quando uma
página falha (erro HTTP, uma resposta 200 que não é JSON, resposta
malformada, resposta com `_shards.failed > 0`, ou uma página que acaba
antes do `hits.total` exato), os aliases restantes (os índices de cada
tribunal no DataJud) ainda são consultados, e `ColetaParcialError` é
levantado no fim. `.resultado` guarda todos os registros recebidos, de todos
os aliases, e cada item de `.falhas` é `(None, None, exception)`; a mensagem
do erro diz o alias e a página que falharam.

O HTTP 401 (o CNJ recusou a chave da API) é a exceção:

- ele interrompe a coleta naquele alias e sobe como o próprio
  `requests.HTTPError`, e não como `ColetaParcialError` (os aliases já
  baixados ficam na pasta de `retomada=`);
- as notas do erro listam as falhas dos aliases anteriores e os aliases não
  consultados, dizem que a chave foi recusada, com o motivo do CNJ, e
  apontam para a wiki do CNJ
  ([https://datajud-wiki.cnj.jus.br/api-publica/acesso](https://datajud-wiki.cnj.jus.br/api-publica/acesso)), que publica a
  chave pública atual, e para `jus.scraper("datajud", api_key=...)`;
- quando a chave recusada é a padrão, as notas também sugerem atualizar o
  juscraper, cuja versão mais recente pode já trazer a chave atual. O CNJ
  troca a chave pública de tempos em tempos.

`contar_processos` o levanta do mesmo jeito. Uma resposta 200 que não é JSON
(uma página de gateway ou de manutenção) chega como
`InvalidJSONResponseError`, com o endereço, o status e o começo da resposta;
ela não é repetida.

**`auto_chunk` com `paginas`.** Combinar `auto_chunk=True` com `paginas` é
recusado quando o intervalo é longo o bastante para de fato dividir a
busca. O sentido de `paginas` com várias janelas seria ambíguo (as páginas
de cada janela? um total somado?), e o projeto prefere falhar de forma
explícita. Em intervalos curtos, em que a divisão não acontece, `paginas`
funciona como de costume.

### Teto de resultados (TJBA, TJMG, TJMT, TJPA, TJPB, TJPE, TJRO, ComunicaCNJ, Falcão)

O `cjsg` do TJBA, do TJMT, do TJPB e do TJRO tem outro limite: o portal
informa o total completo de uma busca, mas só entrega os primeiros 10.000
resultados. O `cjsg` do TJPA e o `listar_comunicacoes` do ComunicaCNJ param
a contagem em 10.000; por isso, uma janela cuja contagem chega a 10.000 pode
ter mais, e também é dividida. O TJPA também marca isso na resposta, com
`excedeuLimiteTecnico` e `limiteMaximo`; um `limiteMaximo` diferente levanta
`PaginaInesperadaError`.

**Como a divisão funciona.** Com `paginas=None` e `auto_chunk=True`
(padrão), uma busca acima do teto é dividida por data, e cada janela é
baixada. A data usada muda por portal:

- data de publicação no TJBA e no TJMT;
- data de julgamento no TJPA e no TJRO;
- data de disponibilização no ComunicaCNJ;
- data de juntada (`data_juntada`) no Falcão;
- no TJPB, a data que o servidor filtra em `data_julgamento_*`: a da coluna
  `data_julgamento` na busca com termo e a do documento, que a busca não traz,
  na busca sem termo, que é dividida em dias mesmo abaixo do teto, para trazer
  essa data em `data_documento` (veja
  [O que os sistemas dos tribunais fazem sem avisar](condutas-dos-sistemas.html.md)).

A divisão segue a contagem que o portal informa, e por isso não é preciso
adivinhar o tamanho das janelas.

- Quando a contagem é o total real (TJBA, TJMG, TJMT, TJPB, TJRO, e Falcão
  abaixo de 10.000), uma janela acima do teto é cortada de uma vez em
  `ceil(total / (0.8 × teto))` janelas com o mesmo número de dias, no
  máximo oito, cada uma mirando cerca de 80% do teto. Uma parte que ainda
  passa do teto é cortada de novo pela própria contagem. O limite de oito
  evita que uma busca sem data inicial, cuja primeira janela começa na data
  mínima do raspador, gaste pedidos em décadas sem resultados.
- Quando a contagem parou (TJPA, TJPE e ComunicaCNJ no teto, Falcão em
  10.000), o total real é desconhecido, e a janela é partida ao meio.

A primeira página de cada janela faz a contagem e, quando a janela cabe no
teto, é também a primeira página de resultados. Assim, uma janela dividida
custa um pedido que só conta. Uma busca que cabe no teto é enviada
exatamente como antes, salvo a do TJPB com data e sem termo, feita um dia por
vez ou com um pedido a mais por decisão, o que custar menos. Uma pasta de
`retomada` registra a regra de corte com que começou: uma pasta dividida antes do corte proporcional (dezembro
de 2026) continua partindo ao meio, e por isso retoma com as mesmas janelas
e não pede de novo o que já tem.

**Falcão.** O `listar_decisoes` do Falcão tem dois limites. Desde
05/12/2026, o servidor entrega a quem não fez login só os 200 primeiros
documentos de uma busca e recusa a página seguinte com HTTP 403 (a 21ª
página de 10, ou a 41ª de 5), enquanto a contagem segue até 10.000.

- Abaixo de 10.000, a contagem é o total real. Com `paginas=None` e
  `auto_chunk=True` (padrão), uma busca acima de 200 documentos é dividida
  por `data_juntada` até cada janela ter no máximo 200, com cortes de uma
  vez na proporção da contagem.
- Uma contagem de 10.000 pode esconder mais: a janela é partida ao meio, e
  os avisos dizem “pelo menos”.
- Uma página pedida além do 200º documento levanta `ValueError` antes de
  qualquer pedido.
- Sem divisão (a coleção `precedentes`, que não tem data de juntada, e
  `auto_chunk=False`), `paginas=None` baixa os 200 primeiros documentos com
  um `UserWarning`.
- Uma pasta de `retomada` gravada antes desse limite ainda retoma. Numa pasta
  dividida, uma janela acima de 200 é dividida de novo, e as páginas já
  gravadas no disco que ainda cabem não são pedidas de novo. Uma pasta com
  páginas de uma coleção sem divisão continua sem divisão, até os 200
  primeiros, e o aviso diz para usar uma pasta nova para coletar tudo.

**TJMG.** O `cjsg` do TJMG tem um teto mais baixo e não entrega nada acima
dele. Uma busca comum com mais de cerca de 5.000 resultados recebe a
resposta “Sua pesquisa encontrou muitos resultados (N) e não pode ser
exibida”, só com a contagem e sem lista. Medido em 30/11/2026: 4.927
resultados foram listados, e 5.023 foram recusados; `N` é o total real.

- Com `paginas=None` e `auto_chunk=True` (padrão), uma busca assim é
  dividida por data de julgamento do mesmo jeito: uma janela acima de 5.000,
  ou recusada pelo portal, é cortada pela contagem até ser listada.
- Uma janela com acórdãos de recursos repetitivos vem como a busca
  categorizada (“Resultado da busca (Categorizada)”), que não tem teto, e
  cada uma das suas listas é baixada.
- Com `paginas` explícito ou `auto_chunk=False`, a busca recusada levanta
  `ValueError`, e a mensagem dá o total.
- Cada pedido ao TJMG leva de alguns segundos a mais de um minuto. Por isso,
  dividir a busca de um termo amplo é uma coleta longa.
- O teto é só da busca de acórdãos. Nas outras (`base` diferente de
  `"acordaos"` e o `cjpg`), não há divisão, e `auto_chunk=False` é recusado
  no `cjsg`. Em 25/12/2026, o portal listou a última página de “dano moral” nas
  sentenças de 2016 (71.112), nas monocráticas (11.736) e na Vice-Presidência
  (9.102). As turmas recursais têm outro limite: o portal repete documentos,
  e a coleta pode não trazer todos (ver
  [Página que se repete](condutas-dos-sistemas.html.md#pagina-que-se-repete)).
- **50 resultados por página**, o máximo do portal (ver
  [Menos pedidos aos portais](pedidos-aos-portais.html.md)). O padrão era 10 até a
  0.7.0: a pasta de `retomada` começada com ele pede `tamanho_pagina=10` para
  continuar.

**TJPE.** O `cjsg` do TJPE (a API +Jurisprudência, desde dezembro de 2026)
entrega no máximo 10.000 decisões por busca, e a contagem para aí. Com
`paginas=None` e `auto_chunk=True` (padrão), uma busca que chega a esse
número é dividida por data de julgamento até cada janela caber. Sem data
inicial, as janelas começam em 01/01/1979 (a decisão mais antiga é de
22/10/1979). Uma página pedida além da 100 (10.000 decisões, 100 por página)
levanta `ValueError` antes de qualquer pedido.

```python
tjro = jus.scraper("tjro")
df = tjro.cjsg("servidor público", data_julgamento_inicio="01/01/2024")  # mais de 10.000 resultados
```

O que esperar de uma busca dividida:

- **Ordem.** As janelas vêm da mais recente para a mais antiga. A ordem do
  portal (relevância, no TJRO) vale dentro de cada janela, e não entre elas.
- **Aviso no começo.** A primeira divisão emite um `UserWarning` com o total
  e o número aproximado de pedidos, para que uma coleta longa não comece sem
  você perceber. Ele termina lembrando que `retomada=<pasta>` deixa uma
  coleta interrompida continuar sem pedir de novo as páginas já recebidas
  (ver [Coleta retomável](), abaixo). Todo método
  que divide aceita `retomada`.
- **Total desconhecido.** No TJPA, no TJPE e no ComunicaCNJ, o total real é
  desconhecido. Por isso, o primeiro aviso dá um número mínimo de pedidos, e
  um termo amplo (com 10.000 ou mais resultados por dia) pode levar a uma
  coleta muito longa. Passe `auto_chunk=False` para ficar com os primeiros
  10.000 resultados. No Falcão, o mesmo vale quando a contagem para em
  10.000; abaixo disso, o aviso dá um número aproximado. Com janelas de no
  máximo 200 documentos, um termo amplo leva milhares de pedidos, e muitos
  dias com mais de 200 voltam cortados em 200, informados juntos no fim (ver
  o item do dia único, abaixo). O Falcão bloqueia o IP por horas depois de
  uma rajada de pedidos, e o aviso de divisão diz isso: estreite a busca
  antes de dividir um termo amplo, e passe `retomada` para continuar depois
  do bloqueio.
- **Ordem no Falcão.** Sem `ordenacao`, o Falcão pede
  `ordenacao="menos_recente"` numa coleta de todas as páginas, dividida ou
  não (exceto em `precedentes`, que não tem data de juntada e mantém a ordem
  por relevância). O motivo é que a ordem por relevância muda entre as
  chamadas, e as páginas são pedidas uma a uma. Medido em 29/11/2026: a
  mesma página de `menos_recente` voltou idêntica em chamadas seguidas,
  inclusive com documentos juntados no mesmo dia. A página 1 da busca, que
  mostra que ela chega ao teto, é a primeira página da divisão e não é
  pedida de novo. A divisão não se aplica à coleção `precedentes`, que não
  tem data de juntada.
- **Busca sem datas.** Uma busca sem datas é dividida de 01/01/1990 (TJMG,
  TJMT, TJPB e TJRO), 01/02/1980 (TJBA), 01/01/2000 (ComunicaCNJ),
  01/01/1900 (Falcão, o mesmo início que ele manda quando só
  `data_juntada_fim` é dado) ou 01/01/0001 (TJPA, cujo índice tem datas de
  julgamento como 0015 e 1015) até hoje. Os registros sem a data do filtro,
  ou com data fora desse intervalo, não caem em nenhuma janela. Quando as
  janelas somam menos do que o total que o portal informou no começo, um
  `UserWarning` no fim dá os dois números. No TJPA, no ComunicaCNJ e no
  Falcão, cuja contagem para em 10.000, as janelas quase sempre somam mais,
  e esses registros podem ficar de fora sem esse aviso: no TJPA, 20 decisões
  com data depois de hoje (como o ano 8201) em 01/12/2026. No TJMT, as
  decisões monocráticas mais antigas vêm sem data de publicação (a API
  informa 0001-01-01) e ficam de fora assim.
- **Dia único acima do teto.** Um único dia acima do teto não pode ser
  dividido: vêm os seus primeiros 10.000 resultados. Um único `UserWarning`
  no fim da coleta (também quando ela para com `ColetaParcialError`, antes
  do erro) lista esses dias com a contagem de cada um (até 10 dias, depois
  “e mais N”) e quantos resultados ficaram de fora (“pelo menos” quando a
  contagem parou; no TJPA, no TJPE e no ComunicaCNJ, cuja contagem para no
  teto, ele diz que o número é desconhecido). No TJPA, mais de 10.000
  decisões tinham a data de julgamento 01/01/1970 em 01/12/2026; por isso,
  uma busca ampla dividida desde o começo chega a esse dia e avisa. No TJMG,
  que não lista nada acima do teto, nenhum resultado desses dias volta, o
  mesmo aviso diz isso, e o aviso final dá a diferença.
- **Linhas repetidas.** Uma linha que o portal devolve em duas janelas
  diferentes é mantida uma vez. A comparação usa o id do documento no TJMT,
  no TJPA, no TJPB e no TJRO; o id interno do acórdão (`procAno` a
  `procSeqAcordao` no seu link) no TJMG; `hash`, número do processo, data de
  publicação e órgão julgador no TJBA, onde `hash` sozinho se repete entre
  linhas distintas; e o documento inteiro no Falcão. As repetições dentro de
  uma mesma janela ficam como o portal as manda.
- **Total que cresce.** O portal continua indexando durante uma coleta
  longa; por isso, o número de linhas pode passar do total que a primeira
  página informou.
- **Tempo e memória.** A coleta é lenta e fica toda na memória: no TJRO,
  com 100 decisões por página, 10.000 resultados são 100 pedidos, de uns 4 a
  12 segundos cada (25/12/2026), com 1 segundo de pausa entre eles; “dano
  moral”, com mais de 120.000, leva horas. No
  TJBA e no TJMT, `tamanho_pagina` reduz o número de pedidos. Estreite a
  busca por data quando não precisar de tudo: uma decisão do TJBA ocupa
  cerca de 35 KB de memória com o texto completo (medido em 1.299
  decisões), e por isso uma busca com um milhão de resultados não cabe na
  memória RAM.
- **Falha no meio.** Se um pedido falha depois que uma página foi baixada,
  a coleta para e levanta `ColetaParcialError`, com a busca dividida ou não.
  `.resultado` guarda o DataFrame do que foi baixado (também no
  `cjsg_download`). Depois de uma divisão, a mensagem dá o intervalo que
  ainda falta, para retomar com `data_*_inicio` e `data_*_fim`. Sem divisão
  (uma busca abaixo do teto, ou um único dia no teto), ela dá as páginas que
  faltam, para pedir com `paginas=`, como com `paginas` explícito. No
  Falcão, as páginas baixadas também ficam no disco, como em toda coleta que
  falha.
- **Falcão com `retomada`.** O Falcão também divide com `retomada`, no
  formato SQLite compartilhado (ver
  [Coleta retomável](), abaixo). A primeira sessão
  grava no banco o fim das janelas (`data_juntada_fim`, ou hoje); assim, uma
  retomada em outro dia reconstrói as mesmas janelas, e os documentos
  juntados depois desse fim ficam de fora. Repetir a chamada pede só as
  páginas que faltam, sem repetir o aviso de divisão, que só a primeira
  sessão emite. `paginas` e `auto_chunk` fazem parte da busca; por isso, a
  pasta de uma coleta dividida só retoma com `paginas=None` e
  `auto_chunk=True`, e outro valor levanta `PastaRecusadaError`. Com esses
  padrões, a página 1 decide, como nos outros portais com teto: uma busca
  que cabe em 200 documentos vai para a pasta exatamente como com
  `auto_chunk=False`, e uma pasta completa volta sem nenhum pedido. Numa
  busca dividida, uma janela completa mantém a contagem gravada, e uma
  janela interrompida é contada de novo: com outro total, as páginas
  gravadas dela são descartadas, ela é baixada de novo, e um `UserWarning`
  diz isso.

Com `auto_chunk=False`, `paginas=None` baixa as páginas até o teto e emite
um `UserWarning`. Um `paginas` explícito nunca divide: os números das
páginas se referem à busca única, e uma página além do teto levanta
`ValueError`.

## Coleta retomável (`retomada`)

Coletar um tribunal inteiro leva de horas a dias (o TJDFT, com cerca de 3,5
milhões de decisões, leva cerca de 40 horas). Passe `retomada` com uma pasta:
cada página é gravada nela assim que é lida. Se a coleta for interrompida,
chame o método de novo com os mesmos parâmetros e a mesma pasta, e ele baixa
só o que falta:

```python
import juscraper as jus

tjdft = jus.scraper("tjdft")
df = tjdft.cjsg("", retomada="coletas/tjdft")   # interrompida na página 30.000...
df = tjdft.cjsg("", retomada="coletas/tjdft")   # ...continua dali
```

- **Onde fica.** Cada página (ou item de lote, ou pedido de cursor) é
  gravada de forma atômica (inteira ou nada) num único banco SQLite
  (`retomada.sqlite`, um arquivo de banco de dados) dentro da pasta. Cada
  tabela é guardada como JSON comprimido com gzip, que mantém os tipos das
  colunas (datas, data e hora com unidade e fuso horário, colunas de tipos
  misturados, listas e dicionários). Não é preciso instalar nenhum pacote a
  mais.
- **Onde funciona.** Em todo método cujas páginas passam pelo laço de
  páginas compartilhado ou pela divisão por data: o `cjsg` e o
  `listar_processos` do STM; o `cjsg` do TJBA, TJDFT, TJES, TJMG, TJMT,
  TJPA, TJPB, TJPE, TJPI, TJPR, TJRJ, TJRN, TJRO, TJRR, TJRS, TJSC, TJTO,
  TRF2, TRF3 e TRF4; o `cjpg` do TJES, do TJMG, do TJTO e do TRF4; o `listar_sessoes` do STM; o
  `listar_comunicacoes` do ComunicaCNJ; e o `listar_decisoes` e o
  `listar_decisoes_download` do Falcão.
  - Funciona também na família eSAJ (`cjsg` do TJSP, TJAC, TJAL, TJAM, TJCE
    e TJMS; `cjpg` do TJSP e do TJMS). Ali, as páginas vão para a pasta
    como tabelas, e não como arquivos HTML. Com `auto_chunk`, cada janela é
    gravada à parte: uma retomada pula as janelas já completas, a coleta
    para na primeira janela que falha (sem `retomada`, ela segue para as
    outras), e as decisões repetidas entre janelas saem do resultado e do
    resultado parcial (`cjsg_parse` na pasta devolve todas as linhas).
  - O `listar_decisoes` do STF usa o mesmo formato SQLite, com cada janela
    de data da coleta completa gravada à parte (ver a
    [página do STF](stf.html.md)).
  - No Falcão, as páginas vão para o banco como tabelas, e não como o JSON
    bruto de cada página: leia a pasta com `listar_decisoes_parse`. Uma
    falha com uma página gravada levanta `ColetaParcialError` (e não o
    `requests.HTTPError` da própria página), e duas execuções na mesma pasta
    são recusadas.
  - O `baixar_modais` do STM grava um item por modal (um par decisão ×
    modal, pela sua posição na entrada), e não uma página. Um modal já
    gravado não é pedido de novo, a menos que tenha falhado por um motivo
    passageiro (rede, status, bloqueio, resposta inesperada) ou voltado
    vazio; `nao_encontrado` é mantido.
  - No `baixar_modais`, no `movimentacoes` e no `pautas` do STM, uma
    resposta vazia (um modal vazio, um processo sem movimentações, uma
    sessão sem pauta) é pedida de novo numa segunda rodada da mesma chamada
    e, se ainda vier vazia, na chamada seguinte com a mesma pasta: o portal
    responde do mesmo jeito a um item vazio e a uma falha passageira.
- **Buscas por cursor.** As buscas por cursor, o `listar_processos` do
  DataJud e o `pesquisa` do PDPJ, gravam cada busca com o cursor da
  seguinte (no DataJud, cada alias à parte). Uma retomada continua do
  cursor da última busca gravada; um alias ou uma busca que chegou ao fim
  não é pedido de novo. Elas devolvem a tabela da pasta, e não a pasta. No
  DataJud, depois do recurso de emergência para o erro 504, uma página vem
  em pedaços, cada um gravado com o seu cursor; a sessão seguinte volta a
  `tamanho_pagina`, e o seu primeiro pedaço fecha a página onde a última
  parou.
- **Que pasta serve.** Uma pasta vazia ou inexistente começa uma coleta
  (também uma pasta só com os arquivos de trava ou de diário do SQLite
  deixados por uma primeira sessão que caiu). Uma pasta com a mesma busca a
  retoma. Uma pasta com outra busca (qualquer outro parâmetro, inclusive
  `paginas`) levanta `PastaRecusadaError`, um `ValueError`, antes de
  qualquer pedido, com a lista dos parâmetros diferentes; o mesmo vale para
  uma pasta com outros arquivos, com a lista deles.
  - Um parâmetro de caminho (`diretorio`) é gravado normalizado; assim,
    `"pdfs/"`, `"./pdfs"` e `Path("pdfs")` são a mesma busca. O caminho não
    é resolvido a partir da pasta atual; por isso, `"pdfs"` e o seu caminho
    absoluto são buscas diferentes.
  - Nada na pasta é apagado ou sobrescrito. Uma coleta já completa devolve o
    que está na pasta sem nenhum pedido.
  - Um `*_parse` que recebe a pasta de outro tribunal ou de outro método (a
    pasta do `cposg` passada ao `cpopg_parse`, por exemplo) levanta
    `PastaRecusadaError` em vez de devolver tabelas vazias. O mesmo vale
    para uma pasta cujo `retomada.sqlite` não pode ser lido.
- **Listas de ids.** Uma lista de ids é gravada em `retomada.sqlite` como o
  sha256 da lista (uma impressão digital do conteúdo), e não como a lista
  em si, que pode ter dezenas de milhares de ids: `id_cnj` no `cpopg` e no
  `cposg` e nas consultas do PDPJ, `numero_processo` do DataJud, e
  `id_processo` e `id_sessao` do STM. Outra lista, ou a mesma lista em outra
  ordem, é outra busca. Um id solto é gravado como a impressão de uma lista
  de um item.
  - No schema de entrada, um campo assim é anotado com
    `ImpressaoNaIdentidade` (`Annotated[list[str], ImpressaoNaIdentidade()]`,
    de `juscraper.utils.pagination`), que `identidade_da_busca` lê.
  - Um campo de lista de um schema com `retomada` que não tem nem o
    marcador nem `exclude` reprova em
    `tests/schemas/test_retomada_identidade.py`, a menos que seja um filtro
    de busca com poucos valores (`classe`, `relator`, `assunto`), listado
    ali.
- **O que é gravado.** É gravada a tabela que cada página produz, com as
  mesmas linhas e colunas que o método devolve, e não a página bruta. Uma
  página já gravada não é pedida de novo, e o resultado de uma coleta
  retomada é igual ao de uma coleta sem interrupção. Com `retomada`,
  `cjsg_download` (e `cjpg_download`) devolve a pasta, e `cjsg_parse` a lê;
  por isso, a anotação de retorno desses métodos `*_download` é
  `list | str`.
  Para guardar as páginas brutas, use o `diretorio` do `cjsg_download` e
  do `cjpg_download` da família eSAJ (no TJSP, com qualquer `fonte`) ou do
  `listar_decisoes_download` do Falcão, sem `retomada`: com os dois, eles
  levantam `ValueError` antes de qualquer pedido, porque a `retomada` já
  define onde gravar. No `cjsg` do TJRR, `diretorio` é a pasta dos PDFs das
  decisões monocráticas, baixados durante a busca, e vale com `retomada`:
  a página com um PDF que sumiu ou que teve falha passageira é pedida de
  novo, e a gravada fica na pasta até a nova chegar (salvo se o total da
  busca mudou, como abaixo). Se o portal cair antes disso, o resultado
  parcial traz a página gravada, ainda com o caminho do PDF que sumiu.
  Nos demais tribunais, `diretorio` levanta `TypeError` com a dica de usar
  `retomada`.
- **Total que mudou.** A sessão retomada pede de novo a primeira página
  pedida, só para ler o total atual. É um pedido a mais por sessão, e assim
  um total que diminuiu nunca faz a retomada pedir uma página além do fim.
  - Se o total mudou desde que as páginas gravadas foram lidas, a coleta
    recomeça: as páginas gravadas saem do resultado (os seus arquivos ficam
    na pasta), um `UserWarning` diz isso, e as páginas pedidas são baixadas
    de novo. Assim, páginas de dois momentos diferentes não se misturam (um
    item que saiu do portal empurra os seguintes, e uma página nova
    repetiria uma gravada).
  - A mesma regra vale para uma janela interrompida da divisão por data e
    para uma lista interrompida de um índice.
  - Uma coleta completa não recomeça. Onde o portal abre a busca na página
    1 (TJMG, TJRJ, TJRR, TRF3), a retomada ainda lê o total atual e só
    avisa, e a pasta fica como a sessão que a completou a deixou.
  - As buscas por cursor (o `listar_processos` do DataJud, o `pesquisa` do
    PDPJ) só avisam e continuam do cursor gravado: o cursor é uma posição na
    ordem do índice, e não um número de página, e recomeçar baixaria a
    busca inteira de novo. No DataJud, um cursor que termina antes do total
    atual só levanta erro quando fica aquém por mais do que o crescimento do
    total desde a sessão que começou o cursor, já que um processo
    acrescentado antes do cursor conta no total e nunca é alcançado.
  - Use uma pasta nova para ter um retrato atualizado.
- **Busca só com data inicial.** Uma busca só com `data_*_inicio` recebe
  `data_*_fim` igual a hoje. A pasta grava esse fim, e uma retomada em outro
  dia o usa no lugar do novo “hoje”; assim, ela repete a mesma busca.
- **Pasta sem nada gravado.** Uma pasta cuja chamada anterior parou antes de
  gravar qualquer coisa (um argumento recusado, um primeiro pedido que
  falhou) aceita uma busca nova.
- **Falha depois de gravar.** Quando um pedido falha depois que alguma
  página foi gravada, `ColetaParcialError.resultado` guarda todas as tabelas
  da pasta, desta sessão e das anteriores, e a mensagem diz para repetir a
  mesma chamada. As tabelas são lidas no primeiro acesso a `.resultado`, e
  não quando a coleta para; assim, o erro de uma pasta com dezenas de
  milhares de páginas sobe sem esperar essa leitura. Mantenha a pasta no
  lugar até ler `.resultado`. Se essa leitura falhar, a falha sobe no
  acesso, com uma nota. Interromper com Ctrl-C também mantém o que foi
  gravado.
- **Com a divisão por data.** Com a divisão por data (`auto_chunk`), a busca
  vai ao portal como foi pedida, também sem data final. Mas a primeira
  sessão grava na pasta o fim (hoje) que fecha as janelas em que ela divide
  a busca; assim, uma retomada em outro dia reconstrói as mesmas janelas, e
  o que o portal acrescentar depois desse fim fica de fora. A contagem de
  cada janela visitada é gravada, e uma retomada não a pede de novo, exceto
  na janela em que parou, que é contada de novo (e recomeçada com outro
  total).
- **Busca com índice de listas.** Uma busca que responde com um índice de
  listas (a busca categorizada do TJMG, uma lista por categoria) grava cada
  lista à parte, com a sua contagem. Uma retomada pula as listas já
  completas e, na divisão por data, as janelas cujas listas estão todas
  completas, sem pedir o índice delas. Uma retomada ainda abre a própria
  busca para ler o total atual: no TJMG, a sessão do captcha e a página 1.
- **Busca dividida continua dividida.** Uma busca dividida continua dividida
  nas mesmas janelas ao retomar, mesmo que o total depois caia abaixo do
  teto. Uma busca incompleta baixada sem divisão que agora passa do teto
  recomeça dividida: as páginas gravadas são descartadas com um
  `UserWarning`, para que a pasta não guarde a busca duas vezes.
- **Uma execução por vez.** Duas execuções não podem usar a mesma pasta ao
  mesmo tempo: a segunda levanta `ValueError`.
- **Consultas por número e downloads de documentos.** As consultas por
  número de processo e os downloads de documentos também aceitam
  `retomada`, um item por vez em vez de uma página:
  - o `cpopg` do TJSP, TJPE, TRF1, TRF3, TRF5, TRF6, JusBR e PDPJ;
  - o `cposg` do TJSP, TJAC, TJAL, TJAM, TJCE, TJMS, TJMG, TRF1 e TRF3;
  - o `vinculos` do TJMG, TJPE, TRF1, TRF3, TRF5, TRF6 e do eSAJ (TJSP, TJAC,
    TJAL, TJAM, TJCE e TJMS);
  - `documentos`, `movimentos`, `partes` e `existe` do PDPJ;
  - no eSAJ, `baixar_acordaos` (TJSP, TJMS, TJCE),
    `baixar_acordaos_por_processo` (TJSP, TJAC, TJAL, TJAM) e
    `baixar_sentencas` (TJSP, TJMS);
  - `baixar_sentencas` do TJMG;
  - `baixar_acordaos` do TJBA, do TJGO, do TJMG, do TJPB, do TJPI, do TJPR,
    do TJRJ, do TJSC, do TJTO, do TRF2, do TRF3, do TRF4 e do STF;
  - `baixar_inteiros_teores` do TSE e do STM;
  - `consultar_processos`, `listar_pecas`, `baixar_pecas` e
    `baixar_documentos_audiencias` do STF;
  - `pautas` do STM;
  - e o `download_documents` do JusBR e do PDPJ.

  Cada número de processo, id de sessão ou código (no `download_documents`,
  cada processo da tabela de entrada) é gravado como as linhas que o método
  devolve para ele. Uma retomada pula os itens gravados sem falha ou com uma
  falha definitiva (`nao_encontrado`, `sem_acordao`, `entrada_invalida`) e
  pede de novo os que tiveram uma falha passageira. O item com falhas dos
  dois tipos (um documento que não existe e outro que deu `timeout`) é
  pedido de novo. A pasta guarda uma
  lista: outra lista, ou a mesma lista em outra ordem, levanta
  `PastaRecusadaError`. No `baixar_modais`, no `movimentacoes` e no `pautas`
  do STM, a pasta guarda um sha256 dos ids em vez da própria lista.
  ```python
  trf1 = jus.scraper("trf1")
  df = trf1.cpopg(cnjs, retomada="coletas/trf1")   # interrompida no 2.000º processo...
  df = trf1.cpopg(cnjs, retomada="coletas/trf1")   # ...pede só o resto
  ```

  Com `retomada`:
  - `cpopg_download` e `cposg_download` devolvem a pasta, e `*_parse` a lê;
  - um lote parado por um bloqueio (ou pelo critério de parada) levanta
    `ColetaParcialError` com o que está na pasta, em vez de devolver os
    itens restantes sem consulta;
  - o `existe` do PDPJ precisa de uma lista (um número solto levanta
    `TypeError`);
  - os downloads do eSAJ devolvem a tabela com um índice novo (`0..n-1`);
  - nos downloads em lote (`baixar_acordaos`, `baixar_acordaos_por_processo`
    e `baixar_sentencas` do eSAJ, `baixar_sentencas` do TJMG, `baixar_acordaos` do TJBA, do TJGO, do TJMG, do TJPB, do TJPI,
    do TJPR, do TJRJ, do TJSC, do TJTO, do TRF2, do TRF3, do TRF4 e do STF,
    `baixar_inteiros_teores` do TSE e do STM, `baixar_pecas` do STF),
    a linha gravada sem falha cujo arquivo não está mais no caminho gravado
    (porque foi apagado ou movido) é baixada de novo; se o novo pedido
    falha, a linha sai sem caminho e com o `motivo_falha` dele;
  - com `retomada`, o caminho de cada arquivo (nesses lotes, nas `pecas` dos
    `cpopg` e `cposg` e no `cjsg` do TJRR) sai absoluto, mesmo com
    `diretorio` relativo, e retomar de outra pasta corrente acha os arquivos
    gravados, mas os novos vão para o `diretorio` relativo à pasta corrente
    de agora; se a coleta for levada a outra máquina ou os arquivos mudarem
    de lugar, eles são baixados de novo. O `cpopg` do eSAJ também grava o
    caminho absoluto, mas recusa (`PastaRecusadaError`) o `diretorio` relativo
    que, na outra pasta corrente, aponta para outro lugar;
  - no `cpopg` com `download_pecas=True` do TRF5 e do TJPE, e no `cpopg` e
    no `cposg` com `download_pecas=True` do TRF1 e do TRF3, o processo
    gravado com uma peça de `pecas` que não está mais no caminho gravado é
    consultado de novo, e a peça que já está na pasta das peças não é
    pedida: só as que faltam são baixadas quando a retomada usa a mesma
    pasta das peças da coleta (o mesmo `diretorio` ou `download_path`; sem
    nenhum dos dois, cada raspador grava numa pasta temporária nova e baixa
    todas as peças do processo de novo); a peça que falha vai para
    `pecas_falhas`;
  - nesses `cpopg` e `cposg` e no `cpopg` do JusBR, a consulta refeita de
    um processo gravado com os dados (com peça apagada, ou com peça,
    recurso ou detalhe de falha passageira) que falha ou não acha o
    processo não apaga a linha gravada: ela fica na pasta, sai um
    `UserWarning` com o CNJ e o motivo, e a retomada seguinte pede o
    processo de novo enquanto ele ainda precisar ser refeito;
  - no `cpopg` e no `cpopg_download` com `download_pecas=True` do eSAJ
    (TJSP, TJAC, TJAL, TJAM, TJCE e TJMS), o processo gravado com um PDF de
    `caminho_documento` que não está mais no caminho gravado é consultado
    de novo, e só os PDFs que faltam são baixados; no `cpopg` do eSAJ, com
    ou sem peças, a consulta refeita que falha ou não acha o processo
    mantém as tabelas gravadas (ver abaixo), como no `cposg`;
  - o aviso de falhas é montado a partir da tabela lida da pasta, com menos
    detalhe do que as consultas da sessão.

  No `cpopg` e no `cposg` do eSAJ (TJSP, TJAC, TJAL, TJAM, TJCE e TJMS),
  cada processo é baixado para uma pasta temporária, lido e gravado na
  pasta de `retomada` como tabelas, e não como arquivos HTML. O motivo de
  falha de cada processo vai para o índice da pasta, e não para
  `falhas_download.json`.
  - As tabelas do `cpopg` (`basicos`, `partes`, `movimentacoes`,
    `peticoes_diversas`, `audiencias`, `historico_classes`, `incidentes` e
    `delegacia`) são gravadas à parte para cada processo, e `cpopg_parse` na
    pasta devolve todas elas. `ColetaParcialError.resultado` guarda só
    `basicos`, porque ele é sempre um DataFrame.
  - A pasta gravada antes das colunas `id_cnj` e `cd_processo` do `cpopg` as
    ganha na leitura. A do `cposg` não guarda de onde tirar o código, e
    `cd_processo` sai vazio nos processos já gravados: para tê-lo, colete
    numa pasta nova. A coluna `outro_sistema` é preenchida na leitura das
    duas. O `.resultado` da `ColetaParcialError` traz as linhas
    como foram gravadas, sem completar as colunas.
  - O `diretorio` do `cpopg_download` e do `cposg_download` é a pasta dos
    HTMLs, que a `retomada` substitui: com ela, ele levanta `ValueError`
    antes de qualquer pedido, salvo no `cpopg_download` com
    `download_pecas=True`, em que guarda os PDFs.
  - Com `download_pecas=True`, os PDFs vão direto para `diretorio` (no
    `cpopg_download`, para `diretorio` ou `download_path`). O `diretorio`
    que você passa faz parte da busca, resolvido para um caminho absoluto:
    outro `diretorio` levanta `PastaRecusadaError`, e o mesmo escrito de
    outro jeito, não. O `download_path` padrão não faz parte da busca.
  - As linhas vêm na ordem de `id_cnj`, e um CNJ repetido é buscado e lido
    uma vez, como sem `retomada`.
  - Um PDF que falhou por um motivo passageiro faz a retomada pedir o
    processo de novo (o motivo vai para o índice da pasta, e não para a
    tabela, cujo `motivo_falha` fica vazio), e só os PDFs que faltam são
    baixados: os que já estão em `diretorio`, não.
  - O processo gravado com um PDF que não está mais no caminho gravado em
    `caminho_documento` (porque foi apagado ou movido) também é pedido de
    novo, e só os PDFs que faltam são baixados quando a retomada grava na
    mesma pasta dos PDFs (o mesmo `diretorio`; no `cpopg_download` sem
    `diretorio`, o mesmo `download_path` do construtor, pois sem ele cada
    raspador grava numa pasta temporária nova e baixa todos os PDFs do
    processo de novo). Com `retomada`, o `caminho_documento` vai para a
    pasta como caminho absoluto, e retomar de outra pasta corrente acha os
    PDFs gravados; sem `retomada`, ele continua como o `diretorio` passado.
    No TJMS, cada processo pedido de novo passa de novo pelo reCAPTCHA,
    com o Chrome aberto.
  - Se a consulta refeita de um processo gravado com os dados (com PDF
    apagado, com PDF de falha passageira ou com um arquivo de incidente ou,
    no `cposg`, de recurso que o parse recusou) falha ou não acha o processo
    (mesmo `nao_encontrado`),
    as tabelas gravadas ficam como estavam, sai um `UserWarning` com o CNJ
    e o motivo, e a retomada seguinte pede o processo de novo enquanto o
    PDF faltar ou o motivo passageiro seguir. Até lá, a linha mantida guarda
    em `caminho_documento` o caminho do PDF que falta.
  - Se a leitura de um processo falha com um erro inesperado, o erro sobe
    como `ColetaParcialError` (ou como ele mesmo, se nada foi gravado
    ainda), e os arquivos desse processo ficam na pasta da chamada dentro
    de `diretorio` (ou `download_path`), cujo caminho está numa nota do
    erro.

## Contagem antes da coleta (`count_only`)

Na pesquisa empírica em direito, muitas vezes vale saber quantos resultados
uma busca vai trazer antes de se comprometer com uma coleta longa. Com
`count_only=True`, todo `cjsg` e todo `cjpg` leem o total que o portal
informa na primeira página e param ali: devolvem o número, e não a tabela.

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")

n = tjsp.cjpg(
    pesquisa="dano moral",
    data_disponibilizacao_inicio="01/01/2024",
    data_disponibilizacao_fim="31/12/2024",
    count_only=True,
)
print(n, n.limite)
```

Em vários tribunais de uma vez, `jus.cjsg` e `jus.cjpg` devolvem uma tabela
com a contagem de cada um (ver
[Contar antes de baixar](varios-tribunais.html.md#id1)).

**Nem todo total é o número de linhas da coleta.** Alguns portais param de
contar num teto, contam cópias ou contam processos. O número devolvido é
sempre o do portal, sem correção, e diz o quanto vale. Ele é um `int` comum,
com dois atributos a mais: `limite` e `ressalva`, o motivo por escrito.

| `limite`       | O que quer dizer                                                                         |
|----------------|------------------------------------------------------------------------------------------|
| `"exato"`      | A coleta completa traz esse número de linhas, salvo o que o portal publicar no meio dela |
| `"minimo"`     | Traz ao menos isso                                                                       |
| `"maximo"`     | Traz isso ou menos                                                                       |
| `"aproximado"` | Traz um número próximo, para mais ou para menos                                          |

Quando o total não é exato, sai também um `ContagemInexataWarning` (subclasse
de `UserWarning`, em `juscraper.common.exceptions`), com o motivo. O zero é
sempre exato.

| Tribunal                                           | `limite`                       | Por quê                                                                                                                                               |
|----------------------------------------------------|--------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------|
| TJPA e TJPE                                        | `"minimo"`, com 10.000 ou mais | O portal para de contar em 10.000. A coleta completa divide a busca por data e pode passar disso                                                      |
| TJBA                                               | `"maximo"`                     | O portal conta em dobro muitas decisões de 2015 a 2023 e conta algumas que não lista                                                                  |
| TJES, no `cjpg` e no `core` `pje2g_mono`           | `"maximo"`                     | O portal guarda em dobro parte das decisões, e a coleta tira a cópia                                                                                  |
| TJGO                                               | `"maximo"`                     | O portal conta decisões que não lista                                                                                                                 |
| TJPR                                               | `"maximo"`                     | O portal conta os precedentes da Corte IDH, que a coleta tira. Com `incluir_corte_idh=True`, é exato                                                  |
| TJRJ                                               | `"maximo"`                     | O portal conta processos, e o que está em mais de uma competência ou instância conta em cada uma                                                      |
| TJTO, no `cjpg`                                    | `"maximo"`                     | O portal conta com o 1º grau as decisões das turmas recursais, que a coleta tira                                                                      |
| TJMG, nas turmas recursais                         | `"aproximado"`                 | O portal repete documentos e muda o total entre as páginas                                                                                            |
| TSE e TJGO, na busca maior do que o portal entrega | `"maximo"`                     | O portal só entrega as primeiras páginas, e a coleta não divide a busca por data. Vale também para os outros portais com teto, com `auto_chunk=False` |
| eSAJ, com período de mais de 1 ano                 | `"maximo"`                     | A contagem soma as janelas de um ano, e a decisão publicada de novo em outra janela conta nas duas                                                    |

**Quantos pedidos custa.** Um só, na maioria dos tribunais. Onde a página
cheia é pesada (até 18 MB no TJES), a contagem pede a menor que o portal
aceita. Custam mais de um pedido:

| Tribunal                            | Pedidos                      | Por quê                                                                                            |
|-------------------------------------|------------------------------|----------------------------------------------------------------------------------------------------|
| TJSP, TJAC, TJAL, TJAM, TJCE e TJMS | 2 por janela de um ano       | O eSAJ recebe a busca num pedido e mostra o resultado em outro                                     |
| TJPB e TJPR                         | 2                            | O portal pede antes a página do formulário                                                         |
| TJGO e TSE                          | 2, com o Chrome aberto       | A página do formulário e a busca, com o token do captcha                                           |
| TJMG                                | 3                            | O formulário, o captcha e a busca                                                                  |
| TRF3                                | 3 por instância, 6 no padrão | O formulário, a busca e a lista de resultados                                                      |
| TJRR                                | Até 4 no padrão              | O portal só diz o número de páginas. A última página de cada tabela diz quantas decisões ela tem   |
| TJRJ                                | 17 no padrão                 | O portal faz uma busca por origem e por competência. Com uma origem ou competência só, custa menos |

O filtro pelo nome pode somar o pedido da lista de opções do portal, como na
busca comum.

Outros casos:

- `paginas` e `retomada` são ignorados com `count_only=True`, com um
  `UserWarning`: a contagem só olha a página 1 e não grava nada.
- O período maior que o portal aceita segue a regra da busca comum: no eSAJ,
  `auto_chunk=False` com mais de um ano continua a levantar `ValueError`.
- Falhas de captcha ou de mudança no layout da página 1 sobem com o mesmo erro
  do caminho normal.
- `cjsg_download` e `cjpg_download` recusam `count_only=True` com
  `TypeError`: a contagem é do método público.
- O Falcão e o Comunica CNJ buscam por `listar_decisoes` e
  `listar_comunicacoes`, que não têm a opção.

As funções auxiliares `cjsg_n_results(html)` e `cjpg_n_results(html)`
ficam expostas em `juscraper.courts._esaj.parse` e
`juscraper.courts._esaj.cjpg_parse`, para quem já tem o HTML bruto.

## Baixar um documento só

Os métodos de download de documento são sempre em lote: recebem uma tabela e
devolvem as mesmas linhas com o caminho do arquivo e o `motivo_falha`. Para
um documento só, passe uma linha da busca:

```python
tjsp = jus.scraper("tjsp")
df = tjsp.cjsg("dano moral", paginas=1)
baixado = tjsp.baixar_acordaos(df.head(1))
baixado["caminho_acordao"].iloc[0]
```

Sem a busca, monte a tabela com o que identifica o documento:

```python
import pandas as pd

baixado = tjsp.baixar_acordaos(pd.DataFrame([{"cd_acordao": "2435067", "cd_foro": "9061"}]))
baixado[["caminho_acordao", "motivo_falha"]]
```

| Onde                   | Método                         | Colunas mínimas                                                                      |
|------------------------|--------------------------------|--------------------------------------------------------------------------------------|
| TJCE, TJMS, TJSP       | `baixar_acordaos`              | `cd_acordao`, `cd_foro`                                                              |
| TJSP, acórdão do eproc | `baixar_acordaos`              | `id_jurisprudencia`, `fonte` (com o valor `"eproc"`)                                 |
| TJAC, TJAL, TJAM, TJSP | `baixar_acordaos_por_processo` | `processo`, `data_julgamento` (melhor também com `data_publicacao` e `tipo_decisao`) |
| TJMS, TJSP             | `baixar_sentencas`             | `cd_processo`, `cd_foro`, `nm_alias` (pode ser `None`), `cd_documento`               |
| TJBA                   | `baixar_acordaos`              | `hash`                                                                               |
| TJGO                   | `baixar_acordaos`              | `id_arquivo`                                                                         |
| TJMG                   | `baixar_acordaos`              | `id_acordao`                                                                         |
| TJMG                   | `baixar_sentencas`             | `id_sentenca`                                                                        |
| TJPB, TJPI, TJPR       | `baixar_acordaos`              | `id_documento`                                                                       |
| TJRJ                   | `baixar_acordaos`              | `arq_ged`                                                                            |
| TJSC, TRF2, TRF4       | `baixar_acordaos`              | `id_jurisprudencia`                                                                  |
| TJTO                   | `baixar_acordaos`              | `uuid`                                                                               |
| TRF3                   | `baixar_acordaos`              | `processo`, `data_publicacao`                                                        |
| STF                    | `baixar_acordaos`              | `inteiro_teor_url`                                                                   |
| STF                    | `baixar_pecas`                 | `url_peca`                                                                           |
| STF                    | `baixar_documentos_audiencias` | `url_documento`                                                                      |
| STM                    | `baixar_inteiros_teores`       | `url_inteiro_teor`                                                                   |
| TSE                    | `baixar_inteiros_teores`       | `codigo_decisao`, ou uma lista: `baixar_inteiros_teores(["3400524"])`                |

A falha do download não levanta exceção: o caminho sai vazio, e o
`motivo_falha` diz o motivo. Para ver a mensagem do erro, ligue o log antes:
`logging.basicConfig()` e
`logging.getLogger("juscraper").setLevel(logging.INFO)`. Continuam levantando
exceção a tabela sem as colunas pedidas e a falta de um programa na máquina
(o extra do Playwright, o Chrome). Passe os códigos como texto, porque os
longos perdem dígitos como número.

## Inteiro teor dos acórdãos (eSAJ)

O `cjsg` devolve a ementa e o `cd_acordao`, e não a decisão completa. Há
dois caminhos para baixar o PDF do acórdão:

- `baixar_acordaos(df)`, no TJCE, no TJMS e no TJSP, usa os códigos da linha
  do `cjsg` (`cd_acordao` e `cd_foro`): um pedido por acórdão.
- `baixar_acordaos_por_processo(df)`, no TJAC, no TJAL, no TJAM e no TJSP,
  segue as movimentações do processo. É o único
  caminho no TJAC, no TJAL e no TJAM, onde o caminho direto pede um
  reCAPTCHA. No TJSP, serve a quem tem o número do processo e a data de
  julgamento, mas não o `cd_acordao`.

Os dois recebem um DataFrame do `cjsg` e acrescentam `caminho_acordao` e
`motivo_falha` às linhas.

**PDF que já está na pasta.** Todo download de PDF (esses dois caminhos,
`baixar_sentencas`, `baixar_inteiros_teores` do TSE e do STM) confere
o destino antes. Um arquivo que começa com `%PDF-` volta com o seu caminho
e sem pedido (no TSE, também sem a espera de 10 s); assim, rodar a mesma
chamada de novo baixa só o que falta. Um arquivo vazio, ou que não começa
com `%PDF-` (uma página HTML), é baixado de novo. Em
`baixar_acordaos_por_processo`, o processo ainda é buscado para achar o
documento; só a pasta e o PDF são pulados.

No TJAC, no TJAL e no TJAM, `getArquivo.do` devolve um reCAPTCHA mesmo com
`casChecked=true`; por isso, esses tribunais só têm o caminho pelas
movimentações do processo.

### Direto pelo `cd_acordao` (TJCE, TJMS e TJSP)

Nesses tribunais, o caminho direto do `cjsg` funciona sem login e sem
captcha. `baixar_acordaos(df)` lê as colunas `cd_acordao` e `cd_foro`, faz um
pedido a `cjsg/getArquivo.do` por linha e grava
`<diretorio>/acordaos/<cd_acordao>.pdf`:

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")
df = tjsp.cjsg("dano moral", paginas=1)
df = tjsp.baixar_acordaos(df)
df[["processo", "cd_acordao", "caminho_acordao", "motivo_falha"]]
```

No TJSP e, desde dezembro de 2026, no TJMS, o caminho sem parâmetros
responde com uma página que manda o navegador para o login do CAS (o
sistema de login) do eSAJ. Quando ninguém está logado, ela volta à mesma
URL com `casChecked=true`, que entrega o PDF de forma anônima. O método
manda `casChecked=true` desde o começo, em todos os tribunais desse caminho;
o TJCE entrega o PDF com ou sem ele.

O `cd_acordao` já identifica a decisão, acórdão ou monocrática; por isso, não
há escolha por data. O PDF da monocrática também vai para `caminho_acordao`.
Quando o tribunal responde com uma página HTML em vez do PDF (“Arquivo não
localizado” para um código desconhecido, ou uma página de captcha ou de
login), nada é gravado e a linha recebe `nao_pdf`. A linha com código vazio ou
que não tem só dígitos recebe `entrada_invalida`, sem pedido.

### Acórdãos do eproc (TJSP)

O acórdão do eproc não está no eSAJ. Em `baixar_acordaos`, a coluna `fonte`,
que o `cjsg` do TJSP preenche, escolhe a rota de cada linha: a de
`fonte="eproc"` é baixada pelo `id_jurisprudencia`, e as demais, pelo
`cd_acordao`. A mesma chamada serve à tabela de `fonte="ambos"`:

```python
df = tjsp.cjsg("usucapião", fonte="ambos",
               data_julgamento_inicio="01/12/2026", data_julgamento_fim="01/12/2026")
df = tjsp.baixar_acordaos(df)
```

- **O que volta.** Uma página HTML (ISO-8859-1), e não um PDF, gravada como
  veio em `<diretorio>/acordaos/<id_jurisprudencia>.html`, com o relatório, os
  votos, a ementa, o acórdão e, quando há, o extrato da ata.
  `juscraper.common.texto.html_para_texto` tira o texto dela.
- **Um documento só.** Uma tabela com `id_jurisprudencia` e `fonte="eproc"`
  ([exemplo]()).
- **Pausa.** 3 s ou mais entre dois pedidos ao eproc, mesmo com `sleep_time`
  menor. O pedido que o firewall recusa se repete uma vez, 5 minutos depois. O
  bloqueio de um dos sistemas encerra o lote inteiro: para seguir com
  o outro, passe só as linhas dele.
- **Tabela lida de CSV.** Use `dtype={"id_jurisprudencia": str}`: o id tem 30
  dígitos, e como número perde os últimos (`entrada_invalida`).
- **Erros.** O id que o portal não conhece recebe
  `resposta_inesperada`.

`baixar_acordaos_por_processo` e `baixar_sentencas` continuam só do eSAJ: neles,
a linha do eproc sai com `entrada_invalida`, sem pedido.

### Pelas movimentações do processo (TJAC, TJAL, TJAM e TJSP)

`baixar_acordaos_por_processo(df)` segue as movimentações do processo na consulta de segundo grau, como o pacote de R
[`tjsp`](https://github.com/jjesusfilho/tjsp), de José de Jesus Filho, faz
em `tjsp_baixar_acordaos_cposg`: sem login e sem captcha. Lê as colunas `processo`,
`data_julgamento`, `data_publicacao` e `tipo_decisao` da saída do `cjsg`, de
acórdãos ou de monocráticas:

```python
tjac = jus.scraper("tjac")
df = tjac.cjsg("dano moral", paginas=1)
df = tjac.baixar_acordaos_por_processo(df)
df[["processo", "data_julgamento", "caminho_acordao", "motivo_falha"]]
```

- **Qual documento.** Um processo pode ter várias decisões (uma monocrática,
  o recurso, os seus embargos de declaração, muitas vezes com o próprio
  `cdProcesso`). O método pega o documento do tipo da linha
  (`tipo_decisao`) que entrou no processo no dia da `data_publicacao`; a
  monocrática também vale até três dias antes. O acórdão que não está ali é o primeiro a partir da
  `data_julgamento`, desde que o processo não tenha outro julgamento entre os
  dois. Se nenhum documento corresponde à linha, ela sai `sem_acordao`, em
  vez de levar outra decisão do processo. Por que a data de julgamento não
  basta: [Condutas dos sistemas](condutas-dos-sistemas.html.md#data-de-julgamento-repetida-em-outra-decisao-do-processo).
- **Duas decisões no mesmo dia.** Quando dois incidentes têm acórdão no mesmo
  dia, a linha não os distingue: o método devolve o do incidente listado
  primeiro pela busca, e um aviso de `logging` cita o outro. Com duas
  monocráticas no mesmo dia, nenhuma é entregue (`sem_acordao`).
- **Tabela sem as duas colunas.** Com só `processo` e `data_julgamento`, só
  acórdão é procurado, a partir da data de julgamento. A linha de monocrática
  sai `sem_acordao` quando o processo mostra que ela não é de acórdão (uma
  monocrática no dia do julgamento, ou outro julgamento antes do acórdão
  achado). Nem todo caso deixa esse sinal: passe as quatro colunas.
- **O que volta.** O PDF como o tribunal o publica, em
  `<diretorio>/acordaos/<cnj>_<cdProcesso>_<cdDocumento>.pdf`, ou em
  `<diretorio>/monocraticas/`, com o mesmo nome, na linha de monocrática. O
  caminho vai para `caminho_acordao` nos dois casos. A extração
  do texto fica com quem chama. PDFs longos (100 páginas ou mais nas
  câmaras criminais do TJSP) são um único acórdão com votos longos, e não um
  pedaço maior dos autos.
- **Falhas.** Os valores de `motivo_falha` próprios deste caminho:
  - `nao_encontrado` quando a consulta pública não mostra o
    processo: o eSAJ responde do mesmo jeito para um número que não existe e
    para um processo em segredo de justiça.
  - `sem_acordao` quando nenhum documento acessível corresponde à decisão da
    linha; a mensagem no log diz por quê e conta os
    documentos que pediram a senha do processo. No TJSP e no TJAM, a decisão
    pode ter saído em outro sistema, para onde o tribunal levou o processo: um
    `ProcessoEmOutroSistemaWarning` por chamada diz quais processos e quando
    ([Condutas dos sistemas](condutas-dos-sistemas.html.md#processo-que-mudou-de-sistema-com-a-copia-parada-como-arquivado)).
    A falta do aviso não prova que o processo ficou no eSAJ: no TJSP, as
    movimentações vêm em páginas, e o registro da mudança pode estar numa que
    não é lida. Com `retomada`, ele traz só os processos consultados na chamada.
  - `nao_pdf` quando o endereço do PDF responde com outra coisa
    (nada é gravado).
  - `resposta_inesperada` quando uma página não está no formato
    conhecido.
  - `entrada_invalida` quando `processo` não tem 20
    dígitos, `data_julgamento` está vazio (`None`, `NaN`, `NaT`), uma das
    datas está num formato desconhecido ou é impossível (31/02), ou
    `tipo_decisao` não é `"acordao"` nem `"monocratica"`; nenhum pedido é feito.
  - `erro_de_gravacao` quando o PDF não pôde ser gravado no disco.
  - No TJSP, uma linha que veio do eproc (`fonte="eproc"`, do `cjsg` com
    `fonte="eproc"` ou `"ambos"`) vira `entrada_invalida` sem pedido: o
    acórdão dela não está no eSAJ. A conferência lê a coluna `fonte`; por
    isso, mantenha-a na tabela.
- **Documentos protegidos por senha.** Os documentos que pedem a senha do
  processo são pulados, e um aviso de `logging` diz quantos foram pulados
  antes do devolvido, que pode não ser o da linha se o dela pede senha.
- **Bloqueio anti-robô.** A primeira linha que recebe `bloqueio_anti_bot`
  encerra o lote, porque o bloqueio vale para a sessão inteira: as linhas
  seguintes recebem o mesmo motivo sem pedido, e as linhas já baixadas
  ficam no resultado. O mesmo vale para `baixar_acordaos` e para
  `baixar_sentencas`. Tente de novo só as linhas que falharam, mais tarde
  ou de outro IP.
- **Ritmo.** `sleep_time` é o intervalo mínimo entre dois pedidos ao
  tribunal, também dentro de uma única linha: um acórdão do TJSP leva a
  busca, uma página por incidente, as páginas de movimentação e a pasta de
  cada documento candidato.

## Documentos do processo no primeiro grau (eSAJ)

Dois métodos baixam em PDF os documentos públicos do primeiro grau, sem login
e sem captcha: o `download_pecas` do `cpopg`, no TJSP, no TJAC, no TJAL, no
TJAM e no TJCE, e o `baixar_sentencas` do `cjpg`, no TJSP e no TJMS. Os
documentos que pedem a senha do processo ficam de fora (ver
jtrecenti/juscraper#481).

**Documentos ligados às movimentações.** `cpopg(..., download_pecas=True, diretorio=...)` baixa, na mesma sessão que lista as movimentações, o PDF de
cada documento público ligado a uma movimentação:

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")
resultado = tjsp.cpopg("0000564-95.2025.8.26.0068", download_pecas=True, diretorio="pecas")
resultado["movimentacoes"][["data", "movimento", "cd_documento", "documento_publico", "caminho_documento"]]
```

- **Colunas.** Toda chamada de `cpopg` (com ou sem `download_pecas`) agora
  preenche `cd_documento` e `documento_publico` em `movimentacoes`, lidos
  do HTML da movimentação sem pedido a mais. `caminho_documento` tem o
  caminho do PDF, ou `None` sem `download_pecas`, nos documentos protegidos
  por senha e nos documentos cujo download falhou.
- **Onde ficam os arquivos.** Em
  `<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf`. O `cpopg` baixa
  para uma pasta nova dentro de `download_path`
  (`cpopg_composto/<timestamp>_<suffix>`) e apaga essa pasta no fim; por
  isso, `diretorio` é obrigatório com `download_pecas=True` e só é aceito
  com ele. Ele pode ficar dentro de `download_path`: os arquivos que já
  estão ali não são lidos nem apagados.
  `cpopg_download(..., download_pecas=True)` grava os PDFs ao lado do HTML
  do processo.
- **Custo.** Dois pedidos por documento público (a página da pasta e o PDF),
  depois das páginas de movimentação do processo: o eSAJ só abre um
  documento cuja página de movimentação a sessão já carregou. No TJAC, no
  TJAL, no TJAM e no TJCE, a própria página do processo já traz todas as
  movimentações. A página do processo não é pedida de novo.
- **Falhas.** Um documento que falha (o eSAJ recusa o acesso, a resposta
  não é um PDF, erro de rede) não interrompe o processo: o HTML é gravado,
  o PDF falta, e um único `UserWarning` lista as falhas no fim. Um
  `cpopg_download(..., download_pecas=True)` posterior na mesma pasta baixa
  o processo de novo só quando falta um PDF público (um arquivo vazio, ou
  que não começa com `%PDF-`, conta como faltando), e pede só os PDFs que
  faltam.
- **TJAC e TJCE.** Parte dos documentos públicos responde erro 415 ao pedido
  do PDF (ver [Condutas dos sistemas](condutas-dos-sistemas.html.md)), e não há
  outra rota sem login: o PDF falta, como nas outras falhas.
- `download_pecas=True` exige `baixar_movimentacoes=True`; sem isso, levanta
  `ValueError` antes de qualquer pedido.

**Sentenças do `cjpg`.** Cada linha do `cjpg` tem os quatro códigos do link
“Visualizar Inteiro Teor”: `cd_processo`, `cd_foro`, `nm_alias` (muitas
vezes vazio) e `cd_documento`. `baixar_sentencas(df)` usa esses códigos para
baixar o PDF de cada linha e acrescenta `caminho_sentenca` e `motivo_falha`:

```python
df = tjsp.cjpg("atraso de voo", paginas=1)
df = tjsp.baixar_sentencas(df)
df[["cd_processo", "cd_documento", "caminho_sentenca", "motivo_falha"]]
```

O PDF vai para `<diretorio>/sentencas/<cd_processo>_<cd_documento>.pdf`.
Cada sentença leva dois pedidos (`cjpg/obterArquivo.do`, que redireciona
para a pasta, e o PDF), em qualquer sessão, espaçados por `sleep_time`; uma
sentença cujo PDF já está na pasta não leva nenhum. A linha com um código fora
do formato do eSAJ sai com `motivo_falha="entrada_invalida"`, sem pedido. Os outros
valores são `nao_pdf`, `resposta_inesperada`, `erro_de_gravacao` (o PDF não
pôde ser gravado no disco) e os motivos de rede de
`juscraper.core.failures.MOTIVOS_FALHA`. A coluna de texto `decisao` do
`cjpg` já tem o texto da sentença; o PDF mantém a diagramação e as
assinaturas.

Os caminhos são os de `tjsp_baixar_doc_movimentacao` e
`tjsp_baixar_sentenca_cjpg` do pacote de R
[`tjsp`](https://github.com/jjesusfilho/tjsp), de José de Jesus Filho. Eles
ficam em `juscraper.courts._esaj.pasta`.

O TJMS tem o mesmo `cjpg`, com os mesmos filtros e colunas, e o mesmo
`baixar_sentencas`. O limite de 120 caracteres de
`pesquisa` (`QueryTooLongError`) vale só para o TJSP, onde foi medido.
`listar_varas` e `grau="1"` em `listar_classes` e `listar_assuntos` existem
nos dois tribunais, que compartilham o formulário do `cjpg`.

**Sentenças do TJMG.** O portal não mostra o texto na busca: o `inteiro_teor`
do `cjpg` sai vazio, e o arquivo vem à parte, em PDF ou em HTML, conforme o
sistema de origem. `baixar_sentencas(df)`
usa a coluna `id_sentenca` do `cjpg`, com as mesmas `caminho_sentenca` e
`motivo_falha`. O arquivo vai para `<diretorio>/sentencas/<id_sentenca>.pdf`
(ou `.html`), num pedido só e sem captcha. Parte das sentenças antigas não abre
nem no navegador e sai com `nao_pdf`.

## Funções de normalização

O módulo `juscraper.utils.params` traz funções de normalização usadas por
dentro de todos os raspadores:

- `normalize_paginas(paginas)`: normaliza `int | np.integer | list | range | None`.
- `normalize_pesquisa(pesquisa)`: devolve `pesquisa`, ou levanta `TypeError`
  quando ela é `None`.
- `normalize_datas(**kwargs)`: lê os filtros de data canônicos.
- `coerce_brazilian_date(value, backend_format)`: converte qualquer um dos
  quatro formatos de texto aceitos (ou `date` / `datetime`) para o formato
  que o servidor espera.
- `ler_data_usuario(value)`: lê uma data dada pelo usuário (os mesmos
  valores que `coerce_brazilian_date` aceita) como `date`, ou `None` para
  qualquer outra coisa.
- `apply_input_pipeline_search(schema_cls, method_name, *, ...)`: roda a
  sequência canônica de tratamento da entrada (conversão de datas →
  validação do intervalo → schema pydantic) dos endpoints `cjsg`/`cjpg`.
- `iter_date_windows(data_inicio, data_fim, *, max_anos)`: divide um
  intervalo de datas em janelas sem sobreposição, de até `max_anos` anos do
  calendário, para a divisão automática.

`warn_unsupported` saiu na 0.7.0: um parâmetro não aceito levanta
`TypeError` pelo `extra="forbid"` do schema.

## Falhas por linha

Os métodos em lote mantêm uma linha por item pedido, mesmo quando o item
falha, e dizem o motivo na coluna `motivo_falha` (`None` quando o item foi
lido por inteiro). Isso vale para:

- o `cpopg` (tabela `basicos`) e o `cposg` do TJSP, TJAC, TJAL, TJAM, TJCE
  e TJMS;
- o `cpopg` do TRF1, TRF3, TRF5, TRF6 e TJPE, e o `cposg` do TRF1, TRF3 e
  TJMG;
- `baixar_acordaos`, `baixar_acordaos_por_processo` e `baixar_sentencas` nos
  tribunais do eSAJ, `baixar_sentencas` no TJMG, e `baixar_acordaos` no TJBA, no TJGO, no TJMG, no TJPB, no TJPI,
  no TJPR, no TJRJ, no TJSC, no TJTO, no TRF2, no TRF3 e no TRF4;
- os métodos em lote do JusBR e do PDPJ.

As falhas de uma chamada vão para um único `UserWarning` no fim:

```python
res = tjsp.cpopg(cnjs)
falhas = res["basicos"].query("motivo_falha.notna()")
```

No `cpopg` do TRF1, TRF3, TRF5, TRF6 e TJPE e no `cposg` do TRF1 e do TRF3,
`nao_encontrado` é o processo que a consulta pública não devolve: o que não
existe, o que está sob sigilo e, no `cposg`, o que não tem recurso naquele
grau. O portal não diz qual dos casos é. No TRF5, o `cpopg`
(e o `vinculos`) procura também no PJe antigo (1.x), onde ficaram os baixados que não foram
migrados em 2025 ([Condutas dos sistemas](condutas-dos-sistemas.html.md)). Sem o
extra `captcha`, ele não consegue: o aviso diz isso, e a `retomada` feita depois
com o extra procura de novo os que ficaram `nao_encontrado`.

No `cpopg` do JusBR, é o que a listagem responde com 404. No PDPJ, é o que a
API diz não existir, menos no `existe`, em que a ausência é a resposta: a
linha sai com `existe` `False` e sem motivo. O `download_documents` dos dois
avisa quantas linhas da tabela do `cpopg` pulou por não terem o que baixar.

No `cpopg` e no `cposg` do eSAJ, `nao_encontrado` é também o
processo que a consulta pública não mostra (em segredo de justiça, ou que
pede a senha) e, no TJAC, no TJAM, no TJCE e no TJSP, o que corre no outro
sistema do tribunal, como diz o aviso. O que foi levado do eSAJ e deixou lá
uma cópia parada sai com os dados dela, o nome do sistema novo na coluna
`outro_sistema` e um `ProcessoEmOutroSistemaWarning`
([Condutas dos sistemas](condutas-dos-sistemas.html.md#processo-que-mudou-de-sistema-com-a-copia-parada-como-arquivado)).
`cpopg_download` e `cposg_download` devolvem as falhas como `{cnj: motivo_falha}` e as gravam em
`falhas_download.json`, na pasta `cpopg/` ou `cposg/`; assim,
`cpopg_parse` e `cposg_parse` devolvem as mesmas linhas de falha da chamada
em uma etapa. O `*_parse` lê a pasta inteira, e a chamada em uma etapa
guarda só os CNJs pedidos.

O `contar_processos` do DataJud usa os mesmos valores na sua coluna `error`,
sem o aviso; uma resposta parcial do Elasticsearch é `resposta_parcial`.

Todo lote, laço de páginas e retomada segue a mesma regra para cada tipo de
erro, qualquer que seja o método:

- **Falhas que sobem como vieram.** Uma falha que nenhum item seguinte
  conseguiria passar sobe como veio:
  - o HTTP 401 de uma credencial que você passa (a chave da API do
    DataJud, o token do PDPJ e do JusBR), levantado como
    `juscraper.core.exceptions.CredencialRecusadaError`, uma subclasse de
    `requests.HTTPError`;
  - um login que falhou;
  - qualquer `ImportError` (um extra opcional ausente ou uma instalação
    quebrada);
  - o navegador de que a coleta precisa, por instalar, ou o `navegador=`
    informado que não existe (`NavegadorIndisponivelError`): no STF e no TJPE,
    o Chromium do Playwright ou uma biblioteca do sistema de que ele precisa;
    no TSE, no TJGO e no TJMS, o Chrome, o Chromium ou o Edge da máquina;
  - uma pasta de `retomada=` recusada.

  O 401 e o login que falhou carregam as falhas dos itens anteriores numa
  nota (“Antes do 401, …”); o `ImportError` e o `NavegadorIndisponivelError`, não. Essa falha nunca vem
  embrulhada em `ColetaParcialError`, porque repetir a chamada falharia do
  mesmo jeito. O Ctrl-C também sobe, e uma pasta de `retomada=` mantém o que
  foi gravado. O mesmo vale para o serviço de login do PJe fora do ar
  (`SsoPdpjIndisponivelError`), que repetir a chamada pode resolver: com
  `retomada=` e algo gravado, ele vem como `ColetaParcialError`, dizendo
  para repetir a chamada. O `NavegadorIndisponivelError` também: instalado o
  navegador, a mesma chamada baixa o que falta. Num lote sem `retomada=`, as
  linhas já consultadas se perdem, como no `ImportError`. No
  `baixar_acordaos` do TJGO, os PDFs já baixados ficam na pasta de destino e
  não são pedidos de novo.
- **HTTP 401 nos outros raspadores.** Nos outros raspadores, o HTTP 401 é a
  sessão que o próprio portal abre (o captcha do TJMG), e não uma
  credencial: é uma falha do item como qualquer outro status (`http_401`).
- **Falhas que encerram o lote.** Um bloqueio anti-robô
  (`bloqueio_anti_bot`) e um erro de disco (`erro_de_gravacao`) encerram o
  lote: o item recebe o motivo, e os itens seguintes recebem o mesmo motivo
  sem pedido. A exceção é o bloqueio do PJe 1.x de uma seção judiciária, no
  TRF5 (abaixo).
- **Os demais erros.** Qualquer outro erro vira a linha do item, com o
  motivo da tabela abaixo. Um erro no próprio código do raspador (um
  `KeyError` ao ler uma página) vira `resposta_inesperada`, e o lote
  continua; o traceback (o rastro do erro) fica no log.

| `motivo_falha`             | Significado                                                                                                                                                                                                                                                                                                                                                                                          |
|----------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `nao_encontrado`           | A fonte diz que o item não existe (cada raspador documenta o sinal que lê).                                                                                                                                                                                                                                                                                                                          |
| `entrada_invalida`         | A linha de entrada não tem um valor utilizável (CNJ, data, código), e nada foi pedido; ou a própria fonte recusou o formato do valor (o id de documento, no `download_documents` do JusBR e do PDPJ).                                                                                                                                                                                                |
| `sem_consulta`             | O tribunal do número não tem a consulta no juscraper (`jus.cpopg`, `jus.cposg` e `jus.vinculos`); nada foi pedido.                                                                                                                                                                                                                                                                                   |
| `http_<status>`            | O pedido falhou com esse status HTTP.                                                                                                                                                                                                                                                                                                                                                                |
| `retry_esgotado_<status>`  | O servidor respondeu um status que permite nova tentativa até as tentativas acabarem.                                                                                                                                                                                                                                                                                                                |
| `timeout`                  | A resposta não chegou a tempo; o tempo limite do perfil pode ser curto demais.                                                                                                                                                                                                                                                                                                                       |
| `conexao`                  | A conexão falhou ou caiu, também no meio da resposta.                                                                                                                                                                                                                                                                                                                                                |
| `json_invalido`            | A resposta não é o JSON esperado.                                                                                                                                                                                                                                                                                                                                                                    |
| `compressao_nao_suportada` | A resposta veio comprimida numa codificação que o `urllib3` instalado não consegue descomprimir (`br` sem o pacote `brotli`, `zstd` sem suporte a zstd); a resposta não foi lida. Instale o que a mensagem de erro diz (`pip install 'urllib3[brotli]'` para `br`) e peça de novo as linhas que falharam.                                                                                            |
| `resposta_inesperada`      | Uma página fora do formato conhecido, uma resposta comprimida que não descomprime, ou outro erro sem motivo próprio. No `.resultado` de `jus.cpopg`, `jus.cposg` e `jus.vinculos`, também os números do tribunal que parou por falta de um extra ou do navegador; a mensagem do `ColetaParcialError` diz o que instalar.                                                                             |
| `nao_pdf`                  | O endereço do arquivo respondeu com outra coisa; nada foi gravado.                                                                                                                                                                                                                                                                                                                                   |
| `sem_acordao`              | O processo foi achado, mas sem documento acessível que corresponda à decisão da linha (acórdão ou monocrática). No `baixar_acordaos` do TJMG, a linha das monocráticas e da Vice-Presidência, cujo texto já veio na busca.                                                                                                                                                                           |
| `bloqueio_anti_bot`        | Um sistema contra robôs (Akamai, Cloudflare, CloudFront, AWS WAF, F5) desafiou ou bloqueou o pedido.                                                                                                                                                                                                                                                                                                 |
| `captcha_esgotado`         | O portal recusou o captcha resolvido em todas as tentativas.                                                                                                                                                                                                                                                                                                                                         |
| `limite_de_requisicoes`    | O serviço recusou o pedido por excesso de pedidos, numa resposta que não é um status de nova tentativa (o serviço de inteiro teor do TSE responde HTTP 200 com um texto; no `cpopg` e no `cposg` do eSAJ, o aviso “multiplas consultas simultâneas” em todas as tentativas, ver [Condutas dos sistemas](condutas-dos-sistemas.html.md)). Espere e peça de novo as linhas que falharam. |
| `resposta_parcial`         | A fonte respondeu, mas diz que a resposta está incompleta (`contar_processos` do DataJud: um shard, isto é, uma parte do índice do Elasticsearch, falhou, ou a busca estourou o tempo); por isso, a contagem pode ser menor que a real. Os motivos de cada shard ficam no log. No `cpopg` do TRF6, o HTML ou a pasta de uma versão anterior, que só tem os 10 últimos eventos do processo.           |
| `erro_de_gravacao`         | O arquivo chegou, mas a gravação no disco falhou com `OSError` (disco cheio, pasta sem permissão). Usado por `baixar_acordaos`, `baixar_acordaos_por_processo`, `baixar_sentencas`, `baixar_inteiros_teores` do TSE e do STM, `baixar_pecas` do STF, o `cpopg` do eSAJ, o `cposg` do TJSP e os documentos de `download_pecas=True` no TRF1, TRF3, TRF5 e TJPE.                                       |

**Bloqueio e erro de disco.** Um bloqueio anti-robô vale para a sessão
inteira. No `cpopg`/`cposg` do PJe (TRF1, TRF3, TRF5, TRF6 e TJPE, salvo o
PJe 1.x do TRF5, abaixo) e em
`baixar_acordaos`, `baixar_acordaos_por_processo` e `baixar_sentencas` do
eSAJ, o primeiro `bloqueio_anti_bot` encerra o lote: as linhas seguintes
recebem o mesmo motivo sem pedido, e as linhas já lidas ficam no
resultado. Em `baixar_acordaos`, `baixar_acordaos_por_processo`,
`baixar_sentencas`, `baixar_inteiros_teores` do TSE e do STM e
`baixar_pecas` do STF, um
`erro_de_gravacao` encerra o lote do mesmo jeito, porque um erro de disco
tende a se repetir no arquivo seguinte: corrija a pasta e peça de novo só
as linhas que falharam. Os métodos em lote do JusBR e do PDPJ, o `cpopg`
e o `cposg` do eSAJ também encerram o lote nos dois motivos.

Sempre que uma linha tem `bloqueio_anti_bot`, o aviso vem como
`juscraper.core.exceptions.BloqueioAntiBotWarning`, uma subclasse de
`UserWarning`. Espere alguns minutos ou troque de rede, e peça de novo só
as linhas que falharam. Os valores ficam em
`juscraper.core.failures.MOTIVOS_FALHA`.

No `cpopg` e no `vinculos` do TRF5, o PJe 1.x de cada seção judiciária é um
servidor à parte. O bloqueio de uma seção não encerra o lote: ela não recebe
mais pedidos, os números que só ela teria saem com `bloqueio_anti_bot`, e o
PJe 2.x e as outras seções continuam a ser consultados. A `retomada` pede
esses números de novo. O bloqueio do PJe 2.x encerra o lote.

**Captcha que falha seguidamente.** Um captcha que falha seguidas vezes
também encerra o lote:

- no `cpopg` do TRF6, depois de `max_captcha_esgotado_seguidos` CNJs
  seguidos com `captcha_esgotado` (padrão 3);
- no `cpopg` do TJMS, depois de 2 CNJs seguidos com `captcha_esgotado`, cada
  um com 3 tokens do reCAPTCHA recusados (ver [TJMS](setup.html.md#tjms));
- no `cposg` do TJMG, depois de 3 páginas seguidas (página de resultado ou
  de partes) cujo captcha o portal recusou, ou que ainda responderam HTTP
  401 depois de um captcha aceito.

O resto do lote recebe `captcha_esgotado` sem pedido, e o aviso diz que o
lote parou. No `cposg` do TJMG, uma linha é um recurso (`recurso`): um
número de processo sem recurso recebe uma linha só com `id_cnj` e
`motivo_falha` (`nao_encontrado` quando o portal responde “Nenhum processo
encontrado”), e um recurso cuja página de partes falhou mantém os seus
dados, com `partes=None` e o motivo em `motivo_falha`.

**Peças com `download_pecas=True`.** O `cpopg(..., download_pecas=True)` do
TRF1, TRF3, TRF5 e TJPE, e o `cposg(..., download_pecas=True)` do TRF1 e do
TRF3, acrescentam também `pecas_falhas`: uma lista, por processo, de
`{"id": ..., "motivo_falha": ...}` dos documentos que falharam. Um
documento que falhou não muda o `motivo_falha` do processo.

- Um documento que já está em `diretorio` não é pedido de novo (no TRF1 e
  no TRF3, um PDF que começa com `%PDF-`; no TRF5 e no TJPE, um arquivo HTML
  não vazio); assim, repetir a chamada com o mesmo `diretorio` (ou o mesmo
  `download_path` do construtor) baixa só os que faltam. Sem nenhum dos
  dois, cada raspador grava numa pasta temporária nova, e todos os
  documentos são baixados de novo. No TRF1 e no TRF3, uma resposta que não
  é PDF vai para `pecas_falhas` com `nao_pdf`.
- Com `retomada`, um processo com um documento que falhou por um motivo
  passageiro, ou cujo documento sumiu da pasta, é pedido de novo na
  retomada, que baixa só os documentos que faltam na pasta das peças. Se a
  consulta refeita falha ou não acha o processo, a linha gravada fica como
  estava, com um `UserWarning`.
- No TRF1, TRF3, TRF5 e TJPE, um erro ao gravar um documento no disco
  (disco cheio, sem permissão) interrompe os documentos daquele processo:
  ele e os ainda não pedidos vão para `pecas_falhas`, a linha mantém o
  detalhe com `motivo_falha` `erro_de_gravacao`, e o lote acaba ali, como
  em todo erro de disco.
- No TRF1 e no TRF3, uma parte paginada de um processo (partes,
  movimentações, documentos) que falha deixa aquela coluna `None` e o seu
  motivo em `motivo_falha`; assim, uma retomada com `retomada=` pede o
  processo de novo.
- No TRF5 e no TJPE, quando a sessão do PJe expira no meio dos documentos
  de um processo, a sessão é renovada uma vez por processo, e os documentos
  restantes são pedidos na sessão nova. No `cpopg` e no `cpopg_download`
  deles, sessões renovadas que voltam expiradas
  `max_renovacoes_falhas_seguidas` vezes seguidas (argumento do construtor,
  padrão 2, `None` desliga) encerram o lote: as linhas seguintes recebem
  `resposta_inesperada` (`None` no `cpopg_download`) sem pedido.

No TRF1 e no TRF3, a API JSON dispensa a renovação de sessão. Na 0.7.0,
retire `max_renovacoes_falhas_seguidas` do construtor do TRF1, inclusive se
o passava como quarto argumento posicional. Os dois usos levantam
`TypeError`.

**Métodos sem linha para o motivo.** Os métodos cuja unidade de trabalho não
tem uma linha para carregar o motivo (uma página, uma janela de datas, um
alias) levantam `juscraper.core.exceptions.ColetaParcialError` em vez de
devolver um resultado parcial como se fosse completo. São eles: a divisão
automática do eSAJ, o `cjpg` do TJSP e do TJMS, o `cjsg` e o `cjpg`
paginados dos outros tribunais (ver [Paginação]()), o
`listar_comunicacoes` do ComunicaCNJ, o `listar_diario` do TJSC, o `pesquisa`
do PDPJ e o `listar_processos` do DataJud.

- `erro.resultado` tem o que foi coletado, sempre como um DataFrame das
  páginas, linhas ou janelas lidas (também quando o erro sobe de um método
  `*_download`, que devolve páginas brutas).
- `erro.falhas` tem as unidades que falharam, com as suas exceções.
- `erro.__cause__` é a exceção da primeira falha.

```python
from juscraper.core.exceptions import ColetaParcialError

try:
    df = tjsp.cjpg("dano moral")
except ColetaParcialError as erro:
    df = erro.resultado
```

O `cjsg_parse` do eSAJ segue a mesma regra numa pasta de páginas já
gravadas: um arquivo que não pode ser lido levanta `ColetaParcialError`, e
uma pasta em que nenhum arquivo pode ser lido levanta `ValueError`.

Quando o `ColetaParcialError` de uma etapa vira o erro de outra (cada alias
do `listar_processos` do DataJud; o `listar_decisoes` do Falcão com uma
pasta de `retomada=` no formato antigo), o `__cause__` do erro de fora é o
`ColetaParcialError` de dentro, cujo `__cause__` é a exceção original;
assim, o traceback mostra as duas etapas.
`juscraper.core.exceptions.causa_original(erro)` desce a cadeia até a
exceção original, quantas etapas houver. Leia a falha original com ela, e
não com `__cause__`.

## Comportamentos do portal que parecem erros

Alguns resultados parecem errados, mas vêm do portal do tribunal, e o
juscraper os repassa como o portal os entrega. Esta seção lista os que
apareceram em coletas reais, para que as pessoas e os modelos de linguagem
que usam a biblioteca os reconheçam e os tratem na análise, em vez de
coletar de novo. Cada item traz a data da medição; os portais mudam sem
aviso.

### eSAJ `cjsg` (TJSP e os demais tribunais do eSAJ)

- **Janela de datas pedida e `data_julgamento`.** O portal aplica o filtro
  `data_julgamento_*`, e o juscraper manda as datas como foram dadas. No
  TJSP, parte dos acórdãos julgados em 2019 e 2021 casa com o filtro no dia
  *seguinte* à `data_julgamento` que o portal mostra.
  - Medido em 30/11/2026 com janelas de um dia: a janela `01/06/2021` a
    `01/06/2021` devolveu 8 de 41 acórdãos com data `31/05/2021`, e nenhum
    deles veio na janela `31/05/2021` a `31/05/2021`. O mesmo aconteceu em
    seis dos doze primeiros dias do mês testados em 2019 e 2021, e em
    nenhum dos seis testados em 2023.
  - Assim, uma janela pode trazer linhas com a data do dia anterior ao seu
    início e perder linhas com a data do seu último dia; ainda assim, uma
    coleta com janelas contíguas pega cada acórdão uma vez.
  - As linhas vêm como o portal as devolve, e o `cjsg` emite um
    `UserWarning` com o número de linhas cuja `data_julgamento` cai fora do
    intervalo pedido (conferido contra o intervalo inteiro, também quando
    `auto_chunk` o divide).
  - Para selecionar pela data mostrada, peça um dia a mais no fim e filtre
    a coluna `data_julgamento` localmente.
- **`pesquisa` e `ementa`.** `pesquisa` é a busca livre do portal e procura
  o termo no texto da decisão, e não só na ementa. Para uma expressão que
  precisa aparecer na ementa, passe-a em `ementa=` (no TJSP,
  `cjsg("", ementa='"apostas online"')`); a busca livre com palavras comuns
  traz muitas decisões sem relação com o tema.
- **HTTP 403 depois de algumas dezenas de pedidos seguidos.** É o limite de
  pedidos do portal, e não um erro do juscraper; ver
  [Limite de pedidos e novas tentativas]().
  Um termo amplo repetido por muitas páginas chega a ele primeiro.

### TJBA `cjsg`

- **`ementa` traz o texto que a API chama de ementa, que muitas vezes é a
  decisão inteira.** O juscraper tira os caracteres invisíveis do campo
  da API e troca os de controle, comuns no SAJ, pelos travessões e pelas aspas
  que eles representam; os códigos sem caractere correspondente (`\x81`)
  ficam como vieram. Medido em
  30/11/2026 (`cjsg('"apostas online"')`, 12 acórdãos): mediana de cerca de
  8.300 caracteres, começando pelo cabeçalho do tribunal, as partes e os
  seus advogados, e metade deles com o relatório. Trate a coluna como o
  texto da decisão e procure a ementa dentro dela se a análise precisar só
  dessa parte. Os filtros de data são de publicação (`data_publicacao_*`).
- **`inteiro_teor` só vem preenchida quando a API entrega o texto inteiro.**
  O critério é o sistema de onde a decisão veio (o campo `source` da API),
  conferido em 24/12/2026 contra o documento que o portal serve:

  | Sistema           | Decisões                             | `ementa`                    | `inteiro_teor`    |
  |-------------------|--------------------------------------|-----------------------------|-------------------|
  | Projudi           | Turmas Recursais                     | a decisão inteira           | a decisão inteira |
  | SAJ               | Câmaras, até junho de 2022           | só a ementa                 | a decisão inteira |
  | PJe, monocráticas | desde 2020                           | a decisão inteira           | a decisão inteira |
  | PJe, acórdãos     | Câmaras e, em 2026, Turmas Recursais | cabeçalho, ementa e acórdão | `None`            |

  Para os acórdãos do PJe, `baixar_acordaos(df)` baixa o documento com o
  relatório e o voto: `df[df["inteiro_teor"].isna()]` são as linhas que
  precisam dele. O arquivo é HTML no PJe, HTML, PDF ou DOC no Projudi e PDF
  no SAJ. As monocráticas do PJe não têm `hash` nem arquivo, e saem com
  `motivo_falha="entrada_invalida"`.
- **Só acórdãos, ou só monocráticas.** `tipo_decisoes_monocraticas=False`
  traz só o que o portal rotula de acórdão, e `tipo_acordaos=False`, só o que
  ele rotula de monocrática. Os dois em `False` levantam `ValidationError`,
  porque o portal ignoraria os dois. O mesmo vale para as instâncias:
  `segundo_grau=False` com `turmas_recursais=False` levanta `ValidationError`.
  - **O rótulo erra no SAJ.** As decisões das Câmaras vindas do SAJ,
    publicadas de 2012 a junho de 2022, têm o rótulo de monocrática, e as
    210 examinadas eram acórdãos. Sem as monocráticas, elas também saem, e a
    busca que alcança esse período no 2º grau emite um
    `AcordaosDoSajForaWarning` (subclasse de `UserWarning`, em
    `juscraper.courts.tjba.exceptions`).
  - **Para ter todos os acórdãos**, junte duas buscas. As monocráticas do PJe
    vêm sem `hash`, e as decisões do SAJ, com ele:
    ```python
    acordaos = tjba.cjsg("dano moral", tipo_decisoes_monocraticas=False)
    rotuladas = tjba.cjsg("dano moral", tipo_acordaos=False, data_publicacao_fim="2022-06-30")
    todos = pd.concat([acordaos, rotuladas[rotuladas["hash"].notna()]])
    ```
  - **Com termo de busca, o padrão não traz as monocráticas do PJe**, só as
    decisões do SAJ. Para tê-las, busque com `tipo_acordaos=False`. Os
    números estão em [Condutas dos sistemas](condutas-dos-sistemas.html.md).
- **A mesma decisão duas vezes, e outra faltando.** O portal desempata de
  um jeito diferente a cada pedido as decisões publicadas no mesmo dia, e
  não aceita outra ordenação além de `dataPublicacao` e `relevancia`. A
  paginação pode então repetir uma decisão em duas páginas e pular outra,
  com o número de linhas ainda batendo com o total.
  - Medido em 16/12/2026: três coletas de “dano moral” publicadas em
    14/03/2024 (520 decisões, 10 por página) perderam 8, 13 e 6 decisões;
    `relevancia` perdeu 1 em duas de três.
  - Uma coleta completa (`paginas=None`) tira as linhas repetidas (`hash`,
    `processo`, `data_publicacao`, `orgao_julgador_id` e o texto identificam
    uma decisão) e pede de novo as páginas de cada janela, até quatro passadas
    a mais, até as decisões distintas e as cópias da mesma página somarem o
    total da janela. Duas passadas seguidas sem nada novo param o processo, e
    um `DecisoesNaoServidasWarning` diz quantos resultados do total ficaram
    sem explicação: cópias separadas em páginas diferentes ou decisões que
    ficaram de fora.
  - Com `paginas=` explícito, as linhas ficam como foram entregues, e um
    `DecisoesRepetidasWarning` conta à parte as repetidas na mesma página, que
    são cópias, e as repetidas em outra página, que podem ter tomado o lugar
    de outra decisão. Os dois avisos são subclasses de `UserWarning`, em
    `juscraper.courts.tjba.exceptions`.
- **250 decisões por página.** O padrão era 10 até a 0.7.0 e subiu para mandar
  25 vezes menos pedidos ao portal. A página pesa mais: em “dano moral”, a
  busca de texto mais pesado, 250 decisões são 11 MB e levaram 23 segundos
  (25/12/2026); 1.000 são 44 MB e passam de 60 segundos. Para ver só uma
  amostra, use `tamanho_pagina=10` com `paginas=1`.
- **A pasta de `retomada` começada na 0.7.0 não continua.** O modo de
  reconhecer a decisão repetida mudou, e a pasta é recusada com
  `PastaRecusadaError`. Recomece numa pasta nova; o que a antiga guarda ainda
  se lê com `tjba.cjsg_parse("pasta")`.
- **O total do portal conta decisões em dobro.** De 2015 a 2023, o portal
  guarda duas cópias iguais de muitas decisões do SAJ e do Projudi: em
  14/03/2018, as 514 do SAJ são 257. Conte pelas linhas da coleta completa, que
  sai sem as cópias, e não pelo total do portal.
  - **Nesses anos, aumente `tamanho_pagina` ao coletar um período curto.** O
    dia com mais de 250 decisões, o padrão, se parte em páginas, e as cópias
    que caem em páginas diferentes parecem troca de ordem: a coleta sai certa,
    mas pede cada página três vezes e termina com o aviso. Com o dia inteiro
    numa página, as cópias são reconhecidas:
    ```python
    df = tjba.cjsg(
        "", data_publicacao_inicio="14/03/2018", data_publicacao_fim="14/03/2018", tamanho_pagina=2000
    )
    ```
  - Limite conhecido: na tabela lida de uma pasta de `retomada`, o aviso não
    separa as cópias, porque a pasta não guarda a página de cada linha.
  - Duas decisões do mesmo processo, dia e órgão podem ter o mesmo `hash` e
    textos diferentes (um caso achado, no SAJ, em 15/03/2016). A coleta
    completa traz as duas. Para tirar as repetidas por conta própria, compare
    também `ementa` e `inteiro_teor`.
  - Mais em [Condutas dos sistemas](condutas-dos-sistemas.html.md).

### STF `listar_decisoes`

- **O padrão são os acórdãos.** As monocráticas vêm com `base="decisoes"`.
  `contar_decisoes` conta as duas bases num pedido só.
- **O texto dos acórdãos vem por padrão.** A coluna `inteiro_teor` traz o texto inteiro. `incluir_inteiro_teor=False` o deixa de
  fora, com os mesmos pedidos e respostas cerca de seis vezes menores. Quase
  todos os julgados até 2011 vêm sem ele, com `None`. O das monocráticas já vem
  em `decisao_texto`, e com `base="decisoes"` o parâmetro não muda nada (ver a
  [página do STF](stf.html.md)).

### TJPR `cjsg`

- **O termo é procurado na ementa.** Ficam de fora as monocráticas sem ementa
  e os acórdãos que só trazem o termo no voto. `buscar_em="inteiro_teor"`
  procura no texto e na ementa (a opção “AMBAS” do portal; a opção “INTEIRO
  TEOR” dele deixa de fora as decisões com o termo só na ementa).
- **`ementa` é `None` em dois casos.** Parte das decisões, em geral
  monocráticas, não tem ementa no portal, que na busca no inteiro teor mostra
  o texto no lugar dela; o texto vem com `incluir_inteiro_teor=True`. As decisões cuja ementa o portal ainda não liberou
  mostram o aviso “Conteúdo pendente de análise e liberação para consulta
  pública.” no lugar do texto. Isso é comum, e não só em decisões recentes
  (79 das 100 primeiras linhas de `cjsg('"apostas online"')` em 30/11/2026;
  mais medições em `docs/condutas-dos-sistemas.md`). O juscraper devolve
  `None` nos dois casos e um `EmentaPendenteWarning` (uma subclasse de
  `UserWarning` em `juscraper.courts.tjpr.exceptions`) com a contagem do
  segundo.
- **Precedentes da Corte IDH.** O portal mistura à tabela precedentes da
  Corte Interamericana de Direitos Humanos, fora do filtro de data. Eles
  ficam de fora por padrão; `incluir_corte_idh=True` os mantém, com a coluna
  `fonte`.
- **O texto da decisão é opcional.** A lista do portal mostra a ementa.
  `cjsg(..., incluir_inteiro_teor=True)` traz o texto inteiro na coluna
  `inteiro_teor`, também nas monocráticas, sem pedido a mais: vem na mesma
  página das ementas completas (cerca de 1 MB). É a transcrição que o portal
  mostra, sem as imagens e sem o voto vencido.
- **São 2 pedidos por página.** A lista corta as ementas longas em “Leia
  mais..”, e um segundo pedido traz todas as da página inteiras. Se uma não
  casa com o trecho da lista, é pedida sozinha. Com `incluir_corte_idh=True`,
  os precedentes também são pedidos um a um, até 10 por página.
- **Ritmo e bloqueio.** O portal bloqueia por IP (HTTP 403 do CloudFront).
  Com o `sleep_time` padrão, de 1 s entre os pedidos, 300 páginas seguidas
  (601 pedidos em 19 minutos) vieram sem bloqueio em 24/12/2026; nesse
  ritmo, 1.000 páginas levam pouco mais de uma hora. No bloqueio, a coleta
  para com `BotChallengeBlockedError`, ou com `ColetaParcialError` e as
  páginas já baixadas. Numa coleta grande, use `retomada=`: repetir a
  chamada, depois de alguns minutos, continua da página em que parou.
- **O arquivo da decisão.** `baixar_acordaos(df)` baixa o documento original
  de cada linha, em dois pedidos por decisão: um PDF ou, nas mais novas, um
  ZIP com um ou mais PDFs. As antigas não têm arquivo, só o texto.
- **Segredo de justiça.** O portal lista essas decisões, às vezes com a
  ementa, mas sem o texto e sem o arquivo: `inteiro_teor` sai `None`, e
  `baixar_acordaos` devolve `motivo_falha="nao_encontrado"`.

### TJPE `cjsg`

- **A busca antiga responde “Nenhum documento encontrado” a tudo.** Em
  dezembro de 2026, o TJPE passou a sua busca de jurisprudência para o
  +Jurisprudência (`consultajurisprudencia.app.tjpe.jus.br`), e a busca
  antiga em JSF (`www.tjpe.jus.br/consultajurisprudenciaweb`) responde assim
  a todo termo (17 e 18/12/2026, também num navegador). O `cjsg` usa a API
  nova desde então.
- **Uma decisão que a API não consegue entregar.** Algumas decisões fazem a
  API responder HTTP 500 (“Erro ao processar a consulta.”) a toda página
  que as contém, também quando pedidas sozinhas (uma nas 2.000 primeiras de
  “dano moral”, em 18 e 19/12/2026).
  - Quando uma página ainda falha depois das novas tentativas, o `cjsg` a
    baixa uma decisão por vez, deixa de fora a decisão que falha e emite um
    `UserWarning` com a posição dela na busca (e a janela de datas, se
    houver). As outras decisões da página vêm normalmente, e a coleta
    continua.
  - Uma segunda decisão com falha na mesma página quer dizer que a API está
    fora do ar: a coleta para com `ColetaParcialError`, com as páginas já
    baixadas.
  - Com `retomada`, a pasta guarda a página sem a decisão pulada, e a
    retomada não avisa de novo.
- **Valores de filtro fora das listas do formulário devolvem zero.** Um
  `relator` que não está na lista do formulário (ou só parte do nome), ou
  uma `classe` ou um `assunto` que não é um código do CNJ da lista, faz a API
  responder zero decisões, sem erro. O `cjsg` confere os três contra as
  listas do formulário e levanta `ValueError` antes de buscar. Um valor que
  casa com mais de um item da lista (sem diferença de maiúsculas, acentos e
  espaços) também levanta `ValueError`, com a lista dos itens; o valor
  escrito exatamente como um deles o escolhe.

### TJDFT `cjsg`

- **HTTP 503 por dias.** Os testes de integração semanais do projeto no
  TJDFT falharam de 28/10 a 04/11/2026 e voltaram a passar em 11/11/2026,
  com o mesmo endereço. O juscraper tenta `503` de novo como em
  [Limite de pedidos e novas tentativas]();
  `politica={"cjsg": {"max_retries": 6}}` espera mais, mas um
  `RetryExhaustedError(status_code=503)` persistente quer dizer que a API
  está fora do ar, e não que a busca está errada.

### Falcão `listar_decisoes`

- **HTTP 400 “Request execution cancelled” em qualquer busca.** O servidor
  responde a alguns pedidos com HTTP 400 e `developerMessage: "Request execution cancelled"` em bem menos de um segundo, quaisquer que sejam os
  filtros. Em 05/12/2026, isso veio em 15 de 32 pedidos, com e sem
  `ordenacao`, data e outros filtros, nas cinco coleções, e o mesmo pedido
  repetido um segundo depois deu certo. Não é uma recusa da busca: o
  juscraper o repete até 20 vezes por página, esperando 1, 2, 3, 4 e depois
  5 segundos entre os pedidos (ou `sleep_time`, se for maior), e só então
  levanta `FalhaPassageiraDoBackendError` (um `requests.HTTPError`, que pode
  ser importado de `juscraper.aggregators.falcao`). Qualquer outro HTTP 400
  sobe na hora, com o `userMessage` do servidor na mensagem e o seu
  `developerMessage` em `error.response`.

## Limite de pedidos e novas tentativas

Todos os raspadores HTTP que herdam de `juscraper.core.http.HTTPScraper`
compartilham o mesmo laço de novas tentativas, por `_request_with_retry`.
Os padrões:

| Ajuste                                                    | Padrão                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | Onde mudar                                                                                                                                                                                                                                         |
|-----------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Status que levam a nova tentativa                         | `403`, `429`, `500`, `502`, `503`, `504`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | constante `RETRYABLE_STATUSES`                                                                                                                                                                                                                     |
| Máximo de tentativas                                      | `3` (contando a primeira)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | `max_retries=` por chamada                                                                                                                                                                                                                         |
| Espera entre tentativas (backoff)                         | `base_backoff ** attempt` → `2s` e depois `4s` (as esperas ficam entre as tentativas 1→2 e 2→3; a 3ª falha levanta `RetryExhaustedError` sem esperar, e por isso a espera padrão de `8s`, de `2 ** 3`, só aparece com `max_retries >= 4`); cada espera tem o teto de `max_backoff` (300 s)                                                                                                                                                                                                                                                                                                                                                                                | `base_backoff` e `max_backoff` em `politica=` (DataJud, JusBR, PDPJ, TRF2, TRF3, TRF4, TJMG, TJRS, TJSC)                                                                                                                                           |
| Conexão mantida aberta (keep-alive) fechada pelo servidor | Um `GET` ou `HEAD` que falha porque o servidor fechou a conexão reaproveitada no momento em que o pedido saía (`requests.ConnectionError` envolvendo `RemoteDisconnected`, `ConnectionResetError` ou `BrokenPipeError`) é repetido uma vez, na hora, sem espera e sem gastar uma tentativa; uma segunda falha seguida segue a linha abaixo. `POST` nunca é repetido                                                                                                                                                                                                                                                                                                       | não configurável                                                                                                                                                                                                                                   |
| Tempo esgotado e conexão caída                            | Sem nova tentativa: o primeiro `requests.Timeout` ou `requests.ConnectionError` sobe (fora a única repetição da linha acima)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | `retry_on_timeout` e `retry_on_connection_error` em `politica=`, nos raspadores com perfis HTTP; já ligados nos perfis do TJMG, TJRS e TRF3, da busca e do diário do TJSC e da busca do TRF2 e do TRF4 (os dois), JusBR e PDPJ (só tempo esgotado) |
| Prazo do pedido                                           | `timeout` limita cada leitura do socket, como no `requests`. O pedido inteiro (conexão, cabeçalhos, corpo e redirecionamentos) também é limitado ao tempo de conexão mais quatro tempos de leitura (`timeout=30` dá 150 s), estendido enquanto a resposta continua chegando a 32 KB/s ou mais; assim, downloads grandes não são cortados. Um servidor que manda a resposta poucos bytes por vez não prende mais o pedido sem fim: passado o prazo, ele levanta `juscraper.core.exceptions.PrazoTotalEsgotadoError`, um `requests.Timeout`, tratado como qualquer tempo esgotado (`retry_on_timeout`, motivo de falha `timeout`). Perfis sem `timeout` declarado usam 60 s | `timeout` em `politica=` (o prazo o acompanha); `timeout=None` desliga os dois                                                                                                                                                                     |
| `Retry-After` (segundos)                                  | Respeitado quando presente, com teto de `max_retry_after` (300 s); `inf` e `nan` voltam à espera padrão                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `max_retry_after` em `politica=`, nos raspadores com perfis HTTP                                                                                                                                                                                   |
| `Retry-After` (data HTTP)                                 | Ignorado: volta à espera padrão (#201)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | não se aplica                                                                                                                                                                                                                                      |
| Pausa entre pedidos                                       | `sleep_time=1.0` do construtor do raspador: o intervalo mínimo entre o fim de um pedido e o começo do seguinte; assim, o tempo gasto entre eles (lendo a página, gravando na pasta de `retomada`) conta para a pausa                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `jus.scraper("tjsp", sleep_time=5.0)`                                                                                                                                                                                                              |

Na tabela, o cabeçalho `Retry-After` é o aviso do servidor de quanto tempo
esperar antes de pedir de novo, e `politica=` é o argumento que ajusta o
perfil HTTP do raspador.

O `cpopg` do TRF6 não herda de `HTTPScraper` (a sua consulta é um laço de
captcha numa sessão própria) e não tem perfis HTTP. O prazo de pedido dele é
o argumento `timeout` do construtor (padrão 30 s), como em
`jus.scraper("trf6", timeout=90)`, e `politica=` levanta `TypeError`.

O `cpopg` e o `cposg` do eSAJ (e os seus `*_download`) também não
usam `HTTPScraper`, e os dois seguem a mesma regra:

- Cada processo é tentado até cinco vezes, e cada tentativa roda a busca de
  novo, porque é a busca que abre o processo na sessão do eSAJ.
- Uma nova tentativa vem depois de um status de `RETRYABLE_STATUSES`, de um
  tempo esgotado, de uma conexão caída, da página de erro do eSAJ servida
  com HTTP 200 e do aviso “multiplas consultas simultâneas”.
- A pausa entre as tentativas é `sleep_time`; depois desse aviso, ela cresce
  para 1, 2, 4 e 8 segundos.
- Qualquer outro `4xx` e redirecionamentos demais falham na primeira
  tentativa.
- No `cpopg`, um documento já baixado numa tentativa (a sua página, as
  movimentações e, com `download_pecas=True`, os seus PDFs) não é pedido de
  novo na tentativa seguinte; no `cposg`, também não. No
  TJSP, no TJAL e no TJMS, onde as movimentações do `cposg` vêm à parte e só
  depois de todos os processos do número abertos, o que ainda estava sem elas
  é aberto de novo.

O `cjpg` do eSAJ (TJSP e TJMS) aplica a mesma regra de transporte às
páginas da 2 em diante, com até cinco pedidos por página.

Todo raspador recusa com `TypeError` um argumento de construtor
desconhecido; assim, um nome digitado errado, como `sleep_tim=`, falha na
criação do raspador em vez de ser ignorado em silêncio.

A espera exponencial (`2s` e depois `4s` nas três tentativas padrão)
resolve bloqueios passageiros do WAF (o filtro de tráfego que protege o
portal), mas **nem sempre** escapa de bloqueios mais longos. Se você vê
`RetryExhaustedError(status_code=403)` (ou `429`) repetidas vezes no mesmo
raspador:

- **Primeiro**, aumente `sleep_time` no construtor, para que a pausa entre
  os pedidos fique maior que a janela do WAF. Dobrá-la (`sleep_time=2.0`)
  costuma bastar para o WAF do eSAJ do TJSP.
- Se isso não ajudar e você estiver numa rede de empresa ou de instituição,
  o bloqueio provavelmente é pelo IP. Trocar para uma rede residencial é a
  única solução confiável.
- A nova tentativa no `403` vale para todos os raspadores. Os que
  conseguem distinguir com segurança um `403` de falha de autenticação de
  um `403` do WAF (por exemplo, o PDPJ, onde `403` quer dizer JWT, o token
  de acesso, vencido) mantêm um laço de novas tentativas próprio em
  `aggregators/<name>/download.py` e ficam fora da regra geral.
