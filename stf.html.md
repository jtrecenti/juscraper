# Coleta no STF e retomada

`STFScraper.listar_decisoes` devolve um DataFrame do pandas (uma tabela) com
uma linha por documento. O padrão são os acórdãos; `base="decisoes"` traz as
decisões monocráticas. O método mantém as colunas que vêm da fonte e converte
`data_julgamento` e `data_publicacao` em datas. Com `paginas=None`, ele coleta
a busca inteira ou levanta uma exceção (um erro). Antes, ele emitia um aviso e
devolvia só os 10.000 primeiros documentos; isso não acontece mais.

## Contar antes de coletar

O STF guarda acórdãos e monocráticas em bases separadas, e `listar_decisoes`
traz uma por vez. `contar_decisoes` conta as duas num pedido só, sem baixar
documentos:

```python
import juscraper as jus

stf = jus.scraper("stf")
stf.contar_decisoes("pejotização")
# {'acordaos': 441, 'decisoes': 3491, 'sumulas': 0, 'informativos': 0}  (26/12/2026)

acordaos = stf.listar_decisoes("pejotização")
monocraticas = stf.listar_decisoes("pejotização", base="decisoes")
```

- **Os nomes.** `decisoes` é o nome que o STF dá às monocráticas. `acordaos` e
  `decisoes` são também os valores de `base`. As súmulas e os informativos só são
  contados: `listar_decisoes` não os traz. A lista dos informativos vem do
  `listar_informativos`, descrito mais abaixo. As súmulas não têm classe no índice, e os
  informativos não têm data de publicação: com esses filtros, a contagem deles sai `0`
  (conferido em 26/12/2026 com “aposentadoria”: 15 súmulas sem filtro, e nenhuma com
  `classe="RE"`).
- **As duas numa tabela.** Colete cada base e junte com
  `pd.concat([acordaos, monocraticas])`. A coluna `base` diz de onde veio cada
  linha. As colunas próprias de uma base ficam vazias na outra: `ementa` e
  `inteiro_teor` só há nos acórdãos, e `decisao_texto`, nas monocráticas.
- **Por classe, ministro, UF e órgão.** `listar_facetas` devolve as contagens que
  o portal mostra ao lado dos filtros, de uma base por vez, numa tabela com
  `faceta`, `valor` e `n`:

```python
facetas = stf.listar_facetas("pejotização")
facetas[facetas["faceta"] == "ministro_facet"]
```

- **Por ano, não é a série oficial.** A busca não reúne todos os acórdãos que o STF
  publicou. Em 27/12/2026, tinha 4.068 publicados em 2006; a estatística oficial do
  tribunal registra 11.421. Use a contagem para dimensionar a coleta, e a estatística
  do STF para dizer quantos acórdãos o tribunal publicou num ano.

## Uma linha pode valer por várias decisões

O STF junta decisões iguais numa linha só. A linha é a de um dos processos, e as
decisões dos outros ficam numa lista dentro dela, “no mesmo sentido”. Duas colunas
mostram a lista:

- `n_decisoes`: quantas decisões a linha reúne, contando a dela. É `1` na linha sem
  lista.
- `processos_mesmo_sentido`: os outros processos, como `["ARE 1439105 AgR"]`.

O texto do portal, com a data, o relator e a publicação de cada decisão, continua em
`documental_acordao_mesmo_sentido_lista_texto` e, nas monocráticas, em
`documental_decisao_mesmo_sentido_lista_texto`.

```python
df = stf.listar_decisoes('"ARE 1439105"')

df["n_decisoes"].sum()     # as decisões; len(df) conta as linhas

# As linhas de um processo, também quando ele só está na lista de outro.
numero = "ARE 1439105"
na_linha = df["processo"].str.startswith(numero)
na_lista = df["processos_mesmo_sentido"].map(lambda lista: any(p.startswith(numero) for p in lista))
df[na_linha | na_lista]
```

- **O aviso.** Quando a busca traz linhas assim, sai um
  `LinhaComVariasDecisoesWarning`, com o número de linhas e de decisões. Para
  silenciá-lo, use `warnings.filterwarnings("ignore", category=...)`, com a classe
  importada de `juscraper.courts.stf.exceptions`.
- **Somar não conta em dobro, no que medimos.** Em 28/12/2026, das 781 decisões
  que estavam nas listas de 8 buscas por número de processo, nenhuma tinha linha
  própria nem se repetia em outra lista.
- **`contar_decisoes` e `listar_facetas` contam linhas.** O portal não dá o total com
  as listas. Para tê-lo, é preciso coletar e somar `n_decisoes`.
- **A soma pode não chegar à estatística do STF.** No 1º semestre de 2025, a busca
  tinha 5.191 linhas de acórdãos, e o tribunal informa 11.353 decisões colegiadas.
  Não medimos quanto dessa diferença vem das listas.

## Operadores da busca

O juscraper traduz os operadores que o portal traduz: `e`, `ou` e `não` entre as
palavras, e `$` no fim da palavra (`terceiriz$`). Sem operador, a busca exige todas
as palavras. Entre aspas, procura a expressão (`"repercussão geral"`).

Os operadores de distância da pesquisa antiga do STF, `adj` e `prox`, que aparecem
em artigos e manuais, não existem mais. A busca procura `adj3` como uma palavra do
texto e quase sempre responde zero, sem erro. Hoje, a distância vai depois das aspas,
com `~` e um número:

| Busca                 |   Acórdãos em 27/12/2026 |
|-----------------------|--------------------------|
| `direito saúde`       |                    4.069 |
| `direito adj3 saúde`  |                    0     |
| `direito prox1 saúde` |                    0     |
| `"direito saúde"`     |                    9     |
| `"direito saúde"~1`   |                    1.317 |
| `"direito saúde"~3`   |                    1.467 |
| `"saúde direito"~3`   |                    1.392 |

O número é quantas posições as palavras podem se afastar da expressão escrita:
`"direito saúde"~1` acha “direito à saúde”. A busca com `~` aceita também a ordem
inversa, que gasta duas posições, e por isso não equivale exatamente ao `adj`: no
manual do STJ, que usa os mesmos operadores, ele exige a ordem das palavras. Ao refazer uma busca antiga, diga no trabalho qual forma usou e
confira uma amostra dos resultados.

## Coletar e retomar

```python
from pathlib import Path
import juscraper as jus

stf = jus.scraper("stf")
pasta = Path("stf-coleta")
filtros = {
    "base": "decisoes",
    "classe": "Rcl",
    "data_publicacao_fim": "2023-08-20",
    "tamanho_pagina": 250,
}
df = stf.listar_decisoes("pejotização", retomada=pasta, **filtros)

# Depois de uma interrupção, repita a mesma chamada: ela continua a partir da pasta.
df = stf.listar_decisoes("pejotização", retomada=pasta, **filtros)
```

Sem `retomada`, a coleta guarda as linhas lidas na memória e não grava
arquivos. Com `retomada`, a pasta usa o formato SQLite (um banco de dados
guardado num arquivo só), o mesmo de todos os métodos que podem ser retomados
(`retomada.sqlite`; veja a seção sobre a coleta retomável, `retomada`, em
[Convenções da API](api-conventions.html.md)).

- Cada página é gravada como a tabela que o método devolve.
- Cada janela de datas da divisão descrita mais abaixo é uma parte do banco.
  Ela guarda a sua contagem, as janelas filhas quando foi dividida (inclusive as
  descobertas pela agregação que acha as datas-limite) e uma marca de
  conclusão, gravada só depois que a janela é contada de novo.

O DataFrame final ainda precisa de memória RAM suficiente para todas as linhas
devolvidas.

Uma pasta vazia ou inexistente começa uma coleta nova, e uma pasta com a mesma
busca a retoma. A busca tem de ser a mesma, inclusive a seleção de páginas e o
tamanho da página. A comparação é feita depois de traduzir os operadores do
portal e de padronizar os filtros (ordem e repetição das classes, formatos de
data).

A pasta é recusada com `PastaRecusadaError` (um `ValueError`) quando guarda
outra busca, quando o banco está corrompido, quando tem arquivos que não são de
uma coleta retomável ou quando as janelas concluídas têm identificadores de
documento repetidos. A recusa acontece antes de qualquer pedido e antes de
obter o token do WAF (o filtro de acesso que protege o portal), e nada na pasta
é apagado. Até a 0.7.0, a busca sem `base` trazia as monocráticas: para continuar
uma pasta daquelas, repita a chamada com `base="decisoes"`. Uma segunda execução na mesma pasta, ao mesmo tempo, levanta o mesmo
erro.

A pasta guarda dados dos documentos e informações sobre a busca, mas não
guarda cabeçalhos dos pedidos, cookies nem tokens do WAF. Proteja esses
arquivos locais de acordo com a sensibilidade dos documentos.

Uma janela concluída não é pedida nem contada de novo: ela fica com o que foi
observado na sessão que a concluiu. Uma janela interrompida é contada de novo:

- Com a mesma contagem, a coleta continua de onde parou, sem pedir de novo as
  páginas já gravadas. Se essas páginas não combinam mais com as lidas agora
  (um documento passou de uma página para outra sem mudar a contagem), um
  `UserWarning` avisa, e a janela é baixada de novo a partir da página 1, uma
  vez, na mesma sessão.
- Com outra contagem, um `UserWarning` avisa, as páginas da tentativa anterior
  são descartadas e a janela recomeça na página 1.

Uma janela dividida numa sessão anterior também gera aviso e é concluída quando
a sua contagem, na conferência final, não bate mais com a contagem daquela
sessão ou com a soma das filhas.

Quando um pedido falha depois que alguma página já foi gravada, a coleta
levanta `ColetaParcialError`, com o que está na pasta em `.resultado` e o erro
original em `__cause__`. Repetir a mesma chamada baixa só o que falta. Uma
pasta com a coleta toda concluída devolve as linhas salvas, sem consultar a
fonte de novo. Para observar a base de novo, use uma pasta nova.

## O texto inteiro das decisões

Nas monocráticas (`base="decisoes"`), a coluna `decisao_texto` já traz
a decisão inteira, até a assinatura, sem o cabeçalho com as partes, que saem em
`partes_lista_texto`.

Nos acórdãos (o padrão), a busca traz a `ementa` e a ata
(`acordao_ata`). O texto inteiro, com a ementa, o relatório, os votos e o extrato
de ata, vem na coluna `inteiro_teor`:

```python
df = stf.listar_decisoes("pejotização", retomada="stf-acordaos")
```

- **O texto pesa.** O número de pedidos é o mesmo com ou sem ele, mas cada resposta
  fica cerca de seis vezes maior: em 24/12/2026, três páginas de 250 acórdãos de “dano
  moral” passaram de 1,7 a 2,4 MB para 10 a 16 MB, e de 4 a 5 segundos para 4 a 8.
  Se você não precisa do texto, passe `incluir_inteiro_teor=False`. Numa coleta
  grande, conte antes com `contar_decisoes` e use `retomada`.
- **Quase não há texto antes de 2012.** Em 24/12/2026, o STF tinha o texto de
  119.630 dos 119.658 acórdãos julgados de 2012 em diante e de só 2.657 dos
  254.810 anteriores. Nos demais, `inteiro_teor` sai `None`. Parte dos antigos que
  têm texto vem de documento digitalizado, com palavras trocadas de ordem ou
  faltando.
- **O texto é o do PDF.** Cada página repete o cabeçalho, com o número da página,
  e o rodapé da assinatura digital, e as linhas quebram onde quebram no PDF.
- **O PDF.** A coluna `inteiro_teor_url` leva ao arquivo, que `baixar_acordaos` baixa
  (veja [O PDF dos acórdãos]()).
- **Com `retomada`,** a pasta de uma busca sem o texto, como as de acórdãos começadas
  até a versão 0.7.0, não serve à busca com ele: use uma pasta nova ou, para
  continuar aquela, passe `incluir_inteiro_teor=False`.

## O PDF dos acórdãos

`baixar_acordaos` baixa o PDF de cada linha da tabela que recebe, um por vez. Serve
sobretudo aos julgados até 2011, em que `inteiro_teor` quase sempre sai `None`.
Filtre a tabela antes, porque cada linha é um download:

```python
antigos = stf.listar_decisoes("aborto", data_julgamento_fim="31/12/2011")
# acórdãos diferentes com o mesmo endereço, que recebem o mesmo PDF
url = antigos["inteiro_teor_url"]
antigos["pdf_repetido"] = url.notna() & url.duplicated(keep=False)
sem_texto = antigos[antigos["inteiro_teor"].isna()]
pdfs = stf.baixar_acordaos(sem_texto, diretorio="stf", retomada="stf-pdfs")
```

A tabela volta com `caminho_acordao` e `motivo_falha`. Para um acórdão só,
passe uma linha: `stf.baixar_acordaos(df.head(1))`. O servidor dos PDFs fica atrás do AWS WAF, como o das
peças: instale `juscraper[navegador]` e o Chromium.

- **O PDF antigo é imagem.** Em 27/12/2026, baixamos 11 acórdãos julgados entre 1947
  e 2009. As páginas eram legíveis, mas todas eram imagem: não há texto para copiar
  nem para buscar. Um acórdão de 2025, para comparar, tinha texto. Não testamos
  julgados de 2010 e 2011. Para analisar os antigos por programa, é preciso
  reconhecer o texto das imagens (OCR), que o juscraper não faz.
- **O tamanho.** Os 11 tinham de 5 a 40 páginas e de 128 KB a 1,2 MB, e cada um levou
  de 2 a 3 segundos, fora o primeiro, que abre o navegador.
- **Dois acórdãos, um PDF.** Nos antigos, o endereço só diz a classe e o número do
  processo. Quando o mesmo processo tem dois acórdãos da mesma classe, o STF responde
  o mesmo PDF para os dois. O ACO 312 AgR tem acórdãos de 1983, 2003 e 2007, e vem
  sempre o de 2003. Um aviso os aponta quando a tabela recebida traz os dois. Por
  isso, marque os repetidos antes de filtrar, como no exemplo. Se a busca trouxe só um
  deles, nada avisa: confira a data do julgamento na primeira página.

## Buscas acima do limite da API

A API do STF entrega no máximo 10.000 registros por busca e 250 por página.
Para coletar tudo, o raspador divide as janelas de datas ao meio, de novo e de
novo, até cada uma caber no limite. Se há filtro de data de publicação, a
divisão usa a data de publicação; senão, usa a data de julgamento. As janelas
cobrem intervalos de dias corridos que não se sobrepõem, com as duas pontas
incluídas, e mantêm os outros filtros. Um único dia acima do limite levanta
`ValueError`, em vez de devolver um resultado parcial.

Filtros de data abertos (sem início ou sem fim) continuam abertos: o raspador
não preenche 1990 nem a data de hoje. Quando um intervalo aberto precisa ser
dividido, uma agregação filtrada (uma consulta que resume os resultados em vez
de listá-los) descobre a menor e a maior data e conta os documentos que não têm
essa data. O raspador coleta esse resto à parte se ele couber no limite; um
resto maior levanta `ValueError`. Uma resposta inválida ou não suportada da
agregação também levanta uma exceção.

Páginas explícitas, como `paginas=[2, 4]`, mantêm a posição original e não
disparam a divisão por datas. Uma página que começa depois do registro 10.000
falha antes de qualquer pedido. Uma última página que ultrapassa o limite é
encurtada até os registros que restam, inclusive quando o tamanho da página não
divide 10.000.

## O que as conferências garantem

Toda janela exige três coisas: um total exato (`relation="eq"`), o número
esperado de linhas recebidas e documentos com identidade única `(base, id)`. O
número do processo não identifica o documento. O raspador compara o total que
vem em cada página com o da primeira, sem pedidos só de contagem, e confere o total de cada janela dividida contra
as filhas concluídas. Ele recusa identificadores que faltam ou se repetem,
contagens que não batem e páginas incompletas.

A coleta integral (`paginas=None`) ordena só pelo campo `id`, um campo de
palavra-chave. Numa busca por texto, a nota de relevância varia entre as cópias
do índice (as réplicas). Por isso, uma ordem pela nota muda de um pedido de
página para o seguinte, e a paginação repete ou pula documentos. Páginas
explícitas mantêm a ordem do portal: a nota, seguida de `id`. A coleta integral
fixa o horário de referência da nota durante a sessão. Esse horário não é
gravado na pasta, porque a ordem por `id` torna os documentos recebidos
independentes dele.

Essas conferências não garantem uma fotografia fixa da base. Documentos podem
ser trocados ou editados sem mudar o total, inclusive entre um pedido de página
e outro. Uma coleta retomada pode juntar janelas observadas em momentos
diferentes, e uma janela interrompida com a mesma contagem pode juntar páginas
lidas antes e depois da interrupção. A pasta registra essas observações; ela
não certifica que o índice ficou igual. O raspador não conta com o PIT nem com
o `search_after` (recursos de busca que mantêm a paginação estável).

## Acompanhamento processual

`consultar_processos` traz o que a página do processo mostra no
[portal do STF](https://portal.stf.jus.br/processos/): relator, partes,
andamentos, decisões e deslocamentos. Não pede login, navegador nem extra.

```python
import juscraper as jus

stf = jus.scraper("stf")
tabelas = stf.consultar_processos(["ADI 4277", "Rcl 11000", "11872"])

tabelas["processos"][["processo", "relator", "relator_acordao", "motivo_falha"]]
partes = tabelas["partes"]
partes[partes["tipo"].str.startswith("AM. CURIAE")]

# Só as decisões, com os assuntos e a origem do processo
stf.consultar_processos(["ADI 4277"], abas=["informacoes", "decisoes"])
```

- **O resultado é um dicionário de tabelas**, ligadas por `processo` e
  `incidente`. `processos` tem uma linha por processo pedido, e cada aba, uma
  tabela. A aba que não foi pedida não entra no dicionário.
- **As abas.** O portal carrega cada aba com um pedido próprio. O padrão traz
  `partes` e `andamentos`; as outras são `informacoes` (assuntos, protocolo,
  origem, volumes), que acrescenta colunas a `processos`, `decisoes`, que são os
  andamentos com decisão, e `deslocamentos`. As abas de petições, recursos,
  pautas e sessão virtual não são lidas.
- **Quantos pedidos.** No padrão, quatro por processo passado por classe e número, e três por
  incidente. Com `sleep_time` de 1 segundo, conte uns 5 segundos por processo.
- **O processo.** Classe e número (`"ADI 4277"`) ou incidente, como no
  `listar_pecas`. O número único do CNJ não é aceito; ele sai em `id_cnj`.
- **Relatores.** `relator` é o do processo. `relator_acordao` é o que o portal
  chama de “Redator do acórdão”, e `relator_ultimo_incidente`, o do recurso ou
  incidente mais novo, cuja sigla está em `ultimo_incidente` (`ADO-ED`).
- **Andamentos anulados.** O portal risca o andamento lançado por engano e o
  mantém na lista. Aqui ele sai com `invalido=True`: tire-o antes de contar.
- **Julgamentos com o texto cortado.** Em alguns, até 2022, o portal corta a
  `observacao` em cerca de 1.000 caracteres, no meio da frase (15 dos 4.033
  andamentos de 20 processos, em 27/12/2026). O texto inteiro está no arquivo
  “Decisão de Julgamento”, cujo endereço sai em `documentos`.
- **Advogados.** O portal repete o último advogado de um grupo; a repetição
  não entra em `partes`.
- **O que falta no portal sai vazio.** O processo sigiloso traz andamentos, mas não as
  partes. Os antigos podem vir sem assunto ou com “PROCESSO ANTIGO” no lugar dele.
- **Falhas.** O processo que falha, mesmo que numa aba só, sai apenas em
  `processos`, com `motivo_falha`: assim, a falta de linhas em `partes` não se
  confunde com um processo sem partes. O processo repetido na lista repete as linhas.
- **Coletas longas.** Use `retomada`, com uma pasta. Conferimos 20 processos em
  27/12/2026, sem bloqueio; o ritmo que o portal aceita em milhares deles não foi
  medido. Se ele recusar um pedido, a coleta para.

## Audiências públicas

`listar_audiencias` traz todas as audiências públicas do STF, desde a de 2007
sobre células-tronco, com os arquivos de cada uma: despacho de convocação,
edital, cronograma, lista de expositores, transcrição.
`baixar_documentos_audiencias` baixa as linhas que você escolher. Nenhum dos
dois pede login, navegador nem extra.

```python
import juscraper as jus

stf = jus.scraper("stf")
audiencias = stf.listar_audiencias()

# Uma linha por audiência
audiencias.drop_duplicates("titulo")[["numero", "data_inicio", "ministro", "processos"]]

# As transcrições, que nas mais antigas se chamam "Notas Taquigráficas"
nomes = audiencias["documento"].str.contains("transcri|taquigr|degrava", case=False, na=False)
transcricoes = stf.baixar_documentos_audiencias(audiencias[nomes], diretorio="stf")
```

- **Uma linha por documento.** Os dados da audiência se repetem em cada uma.
  Conte audiências por `titulo`, porque a mais nova pode não ter `numero`.
- **As datas** são o período que o portal informa. Nas mais novas, ele começa
  na convocação, e não no dia da audiência; o dia está em `descricao`.
- **O ministro e os processos saem do texto da página**, que é livre. Em 5 das
  52 audiências (as de nº 21 a 25), o texto não diz quem convocou, e `ministro`
  fica vazio. `processos` traz primeiro os que têm link e depois os que o texto
  só cita, como a ADPF 324 na nº 47.
- **Confira o processo pelo incidente.** Na audiência nº 48, sobre o ARE 1542420,
  o portal escreveu “ADI 7788”, que é o processo da nº 46, e os dois saem em
  `processos`. `incidentes` traz o número dos links, que `consultar_processos` aceita.
- **O que não entra.** Vídeos, notícias, os textos publicados como página do
  portal, e não como arquivo (as notas taquigráficas da audiência nº 4, por
  exemplo), e as peças que o portal liga ao visualizador de autos, que são do
  `listar_pecas`.
- **Onde ficam os arquivos.** Em `<diretorio>/audiencias/`, em PDF ou, em alguns
  dos antigos, em DOCX. O arquivo que já está lá não é pedido de novo.

## Peças dos autos eletrônicos

`listar_pecas` lista o que há nos autos eletrônicos de um processo: petição
inicial, decisões, manifestações, certidões e petições avulsas, com o título que
o STF dá a cada uma. `baixar_pecas` baixa em PDF as linhas que você escolher
dessa lista.

O visualizador de autos do STF fica atrás do AWS WAF, um filtro que só libera o
acesso depois que um navegador executa um desafio em JavaScript. O raspador
abre um navegador sem janela, só para isso, e faz os pedidos seguintes sem ele.
Instale antes o extra `navegador` e o Chromium:

```console
$ pip install "juscraper[navegador]"
$ playwright install chromium
```

```python
import juscraper as jus

stf = jus.scraper("stf")
pecas = stf.listar_pecas(["ADI 3220", "ADPF 623"])
pecas["titulo"].value_counts()   # os nomes das peças que existem

disponiveis = pecas[pecas["situacao"] == "disponivel"]
iniciais = disponiveis[disponiveis["titulo"].str.contains("petição inicial", case=False)]
iniciais = stf.baixar_pecas(iniciais, diretorio="stf")
iniciais[["processo", "titulo", "caminho_peca", "motivo_falha"]]
```

- **O processo.** Passe a classe e o número (`"ADI 3220"`) ou o incidente, o
  número interno que aparece no endereço do processo no portal
  (`detalhe.asp?incidente=2224694`). Um texto só com dígitos é lido como
  incidente. O número único do CNJ não é aceito.
- **Os títulos não são padronizados.** A mesma peça sai como “Petição inicial”,
  “Petição inicial - Peticao inicial 1” ou “PETIÇÃO INICIAL - Integradorws -
  Petição Inicial”. Em processos antigos, digitalizados inteiros, a petição
  pode estar dentro de uma peça chamada só “Volume”, como na ADI 3220. Confira os títulos
  antes de filtrar e veja quais processos ficaram sem nenhuma linha.
- **A situação da peça.** `disponivel` tem `url_peca` e pode ser baixada.
  `excluida` é o documento que o STF tirou dos autos; muitas vezes há outro
  com o mesmo título. `indisponivel` é o que o portal descreve só como “Ausência
  de peça eletrônica ou visualização restrita”, sem dizer qual dos dois. O
  processo sem nenhuma peça sai numa linha sem `titulo` nem `situacao`.
- **O grupo.** `grupo` diz em que petição avulsa, protocolo ou incidente
  (`ADI-MC`) a peça está; fica vazio nas peças do próprio processo.
- **Onde ficam os arquivos.** Em
  `<diretorio>/pecas/<incidente>_<id_peca>.pdf`. O PDF que já está lá não é
  pedido de novo. Para uma peça só, passe uma linha
  (`pecas.head(1)`).
- **Falhas.** O processo ou a peça que falha sai com `motivo_falha`, e o resto
  segue. A linha sem `url_peca` sai `entrada_invalida`, e a peça que o STF recusa
  com “Documento de acesso restrito”, `nao_pdf`.
- **Coletas longas.** Os dois métodos aceitam `retomada`, com uma pasta para
  cada um. `sleep_time` (1 segundo) é o intervalo mínimo entre dois pedidos.

## Informativos

O Informativo STF é o resumo periódico dos julgamentos que o tribunal considera
mais relevantes. `listar_informativos` traz a planilha oficial, com todos os
julgados desde o nº 1, de agosto de 1995: em 27/12/2026, eram 11.674, até o
nº 1.241.

```python
import juscraper as jus
import pandas as pd

stf = jus.scraper("stf")
informativos = stf.listar_informativos()

# Repercussão geral em Direito Tributário, julgada desde 2020
recente = informativos["data_julgamento"] >= pd.Timestamp("2020-01-01").date()
tributario = informativos["ramo_direito"].str.contains("Tributário", na=False)
informativos[recente & tributario & (informativos["repercussao_geral"] == "Sim")]
```

- **É uma seleção.** O tribunal escolhe o que entra. A planilha serve para achar
  julgados importantes por tema, e não para contar decisões.
- **Um pedido.** O arquivo tem cerca de 9 MB. O raspador o guarda enquanto existe;
  para ver um informativo novo, crie outro raspador.
- **O texto.** `noticia_completa` traz a notícia com o resumo, a legislação e as
  notas; `noticia`, só a notícia. O `resumo` separado só existe nos informativos
  mais novos (3.212 das 11.674 linhas). O Excel não guarda mais de 32.767 letras por célula, e
  os textos que chegam a esse tamanho vêm cortados pelo STF.
- **O que falta na fonte.** Onze números não estão na planilha (124, 139, 154, 169,
  184, 199, 420, 447, 653, 683 e 685), e um julgado está sem data (RE 1.417.155).
  O mesmo processo pode aparecer em vários informativos.

## Notícias

`listar_noticias` traz as notícias do portal do STF, com o texto inteiro, da mais nova
para a mais antiga. A primeira é de 22/01/2001; em 27/12/2026, eram 65.550.

```python
sobre_a_adi = stf.listar_noticias("ADI 3510")

de_maio = stf.listar_noticias(data_publicacao_inicio="01/05/2008", data_publicacao_fim="31/05/2008")
```

- **Como o termo é procurado.** As palavras têm de aparecer inteiras e seguidas, no título,
  no resumo ou no texto, sem diferença de acento, caixa nem pontuação: `"ADI 3510"` acha
  `(ADI) 3510` e `ADI 3.510`. O portal só sabe procurar as palavras soltas; o raspador baixa
  o que ele acha e tira o que sobra. Por isso, vêm mais notícias do que saem na tabela.
- **Ordinal pede período.** Para o portal, “1ª Turma” e “1a Turma” são buscas diferentes, e
  as notícias usam as duas grafias. O raspador pede só o número e confere aqui, sem perder
  nenhuma, mas baixa muito mais: 9.215 notícias para `"1ª Turma"` no portal inteiro (93
  pedidos, em 29/12/2026). Com o período, são poucos.
- **Vários processos numa frase.** `"ADPF 931"` não acha `(ADPFs) 930 e 931`. Para não
  perder esses casos, procure só o número (`"931"`) e confira o que veio.
- **Sem termo, informe o período.** Vêm 100 notícias por pedido. Um trimestre de 2021 levou
  10 segundos (573 notícias, 6 pedidos); o portal inteiro são mais de 650 pedidos, cerca de
  20 minutos no intervalo padrão.
- **A agenda do presidente vem junto.** O portal a publicava como notícia, desde 2001. Em
  2021, cada compromisso é um item, muitos só com o título “Despachos.” e sem texto: 147
  das 573 do último trimestre. Tire essas linhas antes de contar notícias.

## Estatísticas oficiais

`listar_estatisticas` traz os números que o STF publica por ano, uma série por
chamada, com uma linha para cada número:

| `serie`                | O que conta            | Período     | `indicador`                                                                                                                              |
|------------------------|------------------------|-------------|------------------------------------------------------------------------------------------------------------------------------------------|
| `movimento` (padrão)   | O tribunal inteiro     | 1940 a 2019 | `recebidos`, `distribuidos`, `acordaos_publicados`; até 2007, `julgamentos`; desde 2008, `julgados_monocraticos` e `julgados_colegiados` |
| `classes`              | Cada classe processual | 1990 a 2020 | `protocolados`, `registrados_presidencia`, `distribuidos`, `julgamentos`                                                                 |
| `controle_concentrado` | ADI, ADC, ADO e ADPF   | 1988 a 2025 | `autuados`, `baixados`, `decisoes_finais`; desde 2000, `decisoes_finais_por_resultado`                                                   |
```python
movimento = stf.listar_estatisticas()
movimento.pivot(index="ano", columns="indicador", values="n")

controle = stf.listar_estatisticas("controle_concentrado")
controle[controle["indicador"] == "decisoes_finais_por_resultado"]
```

- **O ano incompleto.** `ano_em_curso` é `True` no ano que ainda corria quando o STF
  gerou o arquivo. Em 27/12/2026, eram 2024 no movimento (só os primeiros meses) e
  2025 no controle concentrado (até 06/12/2025). Tire essas linhas de uma série anual.
- **O buraco de 2020 a 2023.** O arquivo do movimento passa de 2019 para 2024. Para
  2020, a série `classes` tem os números.
- **As séries não batem entre si.** Em 2007, os distribuídos são 112.938 no movimento
  e 112.812 na soma das classes. Em 2019, são 87.595 e 42.310: nesse ano, o movimento parece
  somar os processos registrados à Presidência (45.306), que nos outros anos ficam de fora.
  Use uma série só em cada comparação.
- **O que cada tabela conta.** Em 2008, o movimento troca `julgamentos` por julgados
  monocráticos e colegiados, e a soma dos dois não continua a série antiga.
  `decisoes_finais_por_resultado` reparte as mesmas decisões de `decisoes_finais`: não some
  os dois. Os resultados saem com o nome que o STF dá, que varia (`PROCEDENTE EM PARTE`,
  `Provido em parte`).
- **Célula em branco.** O número que o STF deixou em branco não tem linha.
- **A conferência.** O raspador soma as linhas e compara com a linha de total de cada tabela das
  séries `classes` e `controle_concentrado`; se não bater, levanta `PaginaInesperadaError`.
  O arquivo do movimento não traz total.
