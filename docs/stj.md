# STJ: acórdãos pelos dados abertos

O raspador do STJ não usa a pesquisa de jurisprudência do site. Ele copia para
o seu computador os **espelhos dos acórdãos** que o tribunal publica no
[Portal de Dados Abertos](https://dadosabertos.web.stj.jus.br/) e busca ali. O
espelho é a ficha do acórdão: classe, número, relator, datas, ementa, resultado
do julgamento, legislação e jurisprudência citadas. O inteiro teor em PDF é
baixado à parte, só dos acórdãos que você escolher.

:::{warning}
Nem todo acórdão do STJ tem espelho. O tribunal só faz a ficha do acórdão que
traz novidade à jurisprudência e anota nela os números de alguns de mesmo teor.
A contagem de espelhos **não** é a de acórdãos julgados. Veja
[O que a fonte não traz](#limites-da-fonte).
:::

## Buscar

```python
import juscraper as jus

stj = jus.scraper("stj")
stj.contar_decisoes('"dano moral" ou "danos morais"', orgao_julgador="Segunda Seção")
# {'acordaos': 573}  (26/12/2026)

df = stj.listar_decisoes(
    "plano$ saúde",
    orgao_julgador="Segunda Seção",
    data_julgamento_inicio="01/01/2024",
)
```

- **`orgao_julgador` é obrigatório**, porque diz o que baixar. Aceita um órgão
  (`"Terceira Turma"` ou `"3ª Turma"`), uma lista deles ou `"todos"`. Os órgãos
  são a Corte Especial, as três Seções e as seis Turmas.
- **Outros filtros:** `classe` (`"REsp"`, `"AgInt no AREsp"`), `relator`,
  `data_julgamento_inicio` e `_fim`, `data_publicacao_inicio` e `_fim`. A classe e o
  relator que os órgãos pedidos não têm são recusados, com os nomes mais parecidos.
- **Sem termo**, a busca traz tudo o que os filtros selecionam.

A lista completa está em [Filtros](filtros.md).

## O que fica no computador

A primeira busca num órgão avisa quantos megabytes vai baixar
(`PrimeiroDownloadWarning`), baixa os arquivos e monta um índice. Nas
seguintes, o raspador pergunta ao portal, uma vez por sessão e por órgão, a lista
de arquivos, e baixa só o que é novo ou foi alterado. O STJ publica um
arquivo por mês e órgão, além de um com todo o histórico até maio de 2022.

Medido em 26/12/2026, num Mac e com uma conexão residencial:

| Órgão | Espelhos | Baixado | Em disco, com o índice | Sessão seguinte |
| --- | ---: | ---: | ---: | ---: |
| Segunda Seção | 13.636 | 16 MB | 41 MB | 2 s |
| Quinta Turma | 211.485 | 284 MB | 728 MB | menos de 1 s |

Na Quinta Turma, montar o índice levou 66 segundos e 800 MB de memória; baixar os 56 arquivos
mensais (169 MB), com a pausa de um segundo entre eles, pouco mais de um minuto. O arquivo do
histórico, de 115 MB, ficou fora dessa medida de tempo. Os dez órgãos juntos somam cerca de
1,2 GB de download e, se a proporção for a da Quinta Turma, uns 3 GB em disco.

- **Outra pasta:** `jus.scraper("stj", cache_path="D:/stj")`. O padrão é
  `~/.cache/juscraper/stj`.
- **Download interrompido:** repita a chamada. Ela continua do ponto em que o arquivo
  parou.
- **Sem internet, ou para repetir uma análise com os mesmos dados:**
  `atualizar=False` busca no que já está no computador, sem nenhum pedido. O órgão cujo primeiro
  download não terminou é recusado, para a contagem não sair pela metade.
- **Baixar antes de buscar:** `stj.atualizar_espelhos(["Terceira Turma", "Quarta Turma"])`
  devolve uma tabela com a situação de cada arquivo (`novo`, `alterado` ou `inalterado`).
- **Liberar espaço:** apague a pasta do órgão. A próxima busca baixa tudo de novo.

## Como a busca lê o termo

O termo é procurado na ementa, no resultado e nos campos de indexação do espelho,
sem diferença de maiúscula nem de acento, e **não** no inteiro teor.

| Você escreve | O que vem |
| --- | --- |
| `plano saúde` | as duas palavras, em qualquer lugar |
| `"dano moral"` | a expressão exata; as aspas curvas do Word também valem |
| `voo ou aéreo` | qualquer uma das duas |
| `plano não saúde` | a primeira sem a segunda |
| `terceiriz$` | palavras que começam assim |
| `(voo ou aéreo) atraso` | os parênteses agrupam |

A sintaxe segue a da pesquisa do site (o SCON), mas o resultado não é o mesmo:

- `adj` e `prox`, os operadores de proximidade do site, não existem aqui. A busca que
  os usa é recusada, em vez de procurar a palavra "adj".
- O plural e o singular são palavras diferentes. Na Segunda Seção, `"dano moral"`
  traz 298 espelhos, `"danos morais"` traz 407, e as duas formas ligadas por `ou`, 573.
- O site alcança também o que não está nos dados abertos: decisões monocráticas,
  súmulas e informativos.

A pesquisa do site barra programas, e por isso não medimos a diferença entre as
duas contagens. Não cite a daqui como se fosse a do site.

## Baixar o inteiro teor

```python
escolhidos = df[df["relator"] == "RAUL ARAÚJO"].head(5)
escolhidos = stj.baixar_acordaos(escolhidos, diretorio="stj")
escolhidos[["processo", "caminho_acordao", "motivo_falha"]]
```

É um pedido por acórdão, com pausa entre eles: filtre a tabela antes. O PDF que já
está na pasta não é pedido de novo. Os acórdãos antigos são digitalizações, das quais só se
tira texto com reconhecimento de caracteres (OCR). Para um acórdão só, use
`stj.baixar_acordao(numero_registro, data_publicacao)`.

(limites-da-fonte)=
## O que a fonte não traz

- **Os acórdãos sem espelho.** `acordaos_similares` traz os números que o STJ anotou como de
  mesmo teor. Na Segunda Seção, um em cada cinco espelhos tem algum. Não sabemos se a
  anotação é completa: ela não serve para reconstruir o total de julgados.
- **As decisões monocráticas**, que são a maior parte das decisões do tribunal.
- **O número CNJ.** O STJ identifica o processo pela classe e pelo número dele
  (`REsp 1860649`) e pelo número de registro, em `numero_registro`.
- **As partes e os advogados.**
- **Uma garantia de que está completa.** Os espelhos vão de 1989 até hoje, mas o tribunal não diz
  quantos deveriam existir. Compare anos com cuidado.

Um mesmo acórdão pode aparecer em duas linhas, com `id_espelho` diferentes, mesmo registro
e mesma data de publicação: são 81 casos na Segunda Seção. Os dois levam ao mesmo PDF. Para
contar acórdãos, e não espelhos, tire a repetição:

```python
df.drop_duplicates(["numero_registro", "data_publicacao"])
```

Mais sobre isso em [O que os sistemas dos tribunais fazem sem avisar](condutas-dos-sistemas.md).
