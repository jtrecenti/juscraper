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
  contados: `listar_decisoes` não os traz. As súmulas não têm classe no índice, e os
  informativos não têm data de publicação: com esses filtros, a contagem deles sai `0`
  (conferido em 26/12/2026 com "aposentadoria": 15 súmulas sem filtro, e nenhuma com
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

## Uma linha pode valer por várias decisões

O STF junta decisões iguais numa linha só. A linha é a de um dos processos, e as
decisões dos outros ficam numa lista dentro dela, "no mesmo sentido". Duas colunas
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
[Convenções da API](api-conventions.md)).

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
  fica cerca de seis vezes maior: em 24/12/2026, três páginas de 250 acórdãos de "dano
  moral" passaram de 1,7 a 2,4 MB para 10 a 16 MB, e de 4 a 5 segundos para 4 a 8.
  Se você não precisa do texto, passe `incluir_inteiro_teor=False`. Numa coleta
  grande, conte antes com `contar_decisoes` e use `retomada`.
- **Quase não há texto antes de 2012.** Em 24/12/2026, o STF tinha o texto de
  119.630 dos 119.658 acórdãos julgados de 2012 em diante e de só 2.657 dos
  254.810 anteriores. Nos demais, `inteiro_teor` sai `None`. Parte dos antigos que
  têm texto vem de documento digitalizado, com palavras trocadas de ordem ou
  faltando.
- **O texto é o do PDF.** Cada página repete o cabeçalho, com o número da página,
  e o rodapé da assinatura digital, e as linhas quebram onde quebram no PDF.
- **O PDF.** A coluna `inteiro_teor_url` leva ao arquivo. Nos acórdãos, o endereço
  passa pelo AWS WAF, e o juscraper não o baixa.
- **Com `retomada`,** a pasta de uma busca sem o texto, como as de acórdãos começadas
  até a versão 0.7.0, não serve à busca com ele: use uma pasta nova ou, para
  continuar aquela, passe `incluir_inteiro_teor=False`.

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
- **Os títulos não são padronizados.** A mesma peça sai como "Petição inicial",
  "Petição inicial - Peticao inicial 1" ou "PETIÇÃO INICIAL - Integradorws -
  Petição Inicial". Em processos antigos, digitalizados inteiros, a petição
  pode estar dentro de uma peça chamada só "Volume", como na ADI 3220. Confira os títulos
  antes de filtrar e veja quais processos ficaram sem nenhuma linha.
- **A situação da peça.** `disponivel` tem `url_peca` e pode ser baixada.
  `excluida` é o documento que o STF tirou dos autos; muitas vezes há outro
  com o mesmo título. `indisponivel` é o que o portal descreve só como "Ausência
  de peça eletrônica ou visualização restrita", sem dizer qual dos dois. O
  processo sem nenhuma peça sai numa linha sem `titulo` nem `situacao`.
- **O grupo.** `grupo` diz em que petição avulsa, protocolo ou incidente
  (`ADI-MC`) a peça está; fica vazio nas peças do próprio processo.
- **Onde ficam os arquivos.** Em
  `<diretorio>/pecas/<incidente>_<id_peca>.pdf`. O PDF que já está lá não é
  pedido de novo. `baixar_peca(url_peca)` baixa uma peça só.
- **Falhas.** O processo ou a peça que falha sai com `motivo_falha`, e o resto
  segue. A linha sem `url_peca` sai `entrada_invalida`, e a peça que o STF recusa
  com "Documento de acesso restrito", `nao_pdf`.
- **Coletas longas.** Os dois métodos aceitam `retomada`, com uma pasta para
  cada um. `sleep_time` (1 segundo) é o intervalo mínimo entre dois pedidos.
