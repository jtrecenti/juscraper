# Consultar processos de vários tribunais

`jus.cpopg` e `jus.cposg` recebem uma lista de números CNJ, de tribunais quaisquer, e consultam cada um no tribunal dele, numa chamada só:

```python
import juscraper as jus

numeros = [
    "1000149-71.2024.8.26.0346",  # TJSP
    "0800123-45.2023.4.05.8300",  # TRF5
    "1008828-35.2021.4.01.3502",  # TRF1
]
res = jus.cpopg(numeros)
res["processos"][["tribunal", "processo", "classe", "orgao_julgador", "motivo_falha"]]
```

O tribunal sai do próprio número: em `NNNNNNN-DD.AAAA.J.TR.OOOO`, o segmento `J` (8 é a Justiça Estadual, 4 a Federal) e o tribunal `TR` (26 é São Paulo, 05 a 5ª Região). Por dentro, cada número vai ao `cpopg` (ou ao `cposg`) do raspador desse tribunal, como em `jus.scraper("tjsp").cpopg(...)`, um tribunal por vez, na ordem em que aparece na lista. Cada portal devolve os dados numa forma diferente; `jus.cpopg` e `jus.cposg` os juntam nas mesmas tabelas.

## Quais tribunais

| Método   | Tribunais                                                                                                                 |
|----------|---------------------------------------------------------------------------------------------------------------------------|
| `cpopg`  | TJAC, TJAL, TJAM, TJCE, TJMS e TJSP (eSAJ); TJPE e TRF5 (consulta pública do PJe); TRF1 e TRF3 (API do PJe); TRF6 (eproc) |
| `cposg`  | TJSP, TJAC, TJAL, TJAM, TJCE, TJMS, TJMG, TRF1 e TRF3                                                                     |

O número de outro tribunal não é pedido: ele aparece na tabela `processos` com `motivo_falha` igual a `sem_consulta`, e um `UserWarning` diz quantos números de cada tribunal ficaram sem consulta e por quê. É o caso dos tribunais sem raspador no juscraper (os TRTs e os TREs, entre outros) e dos que têm raspador mas não a consulta (no `cpopg`, o TJRS, o TJBA, o TRF2 e o TRF4, por exemplo). O número inválido (letras, tamanho errado, célula vazia, segmento e tribunal que não existem) sai com `entrada_invalida`, também sem pedido.

O número da Justiça Federal de Minas Gerais anterior ao TRF6 (`4.01.38xx`) diz TRF1, mas quase todos esses processos passaram ao TRF6 em 2022, e no TRF1 faltam ou aparecem parados. O `jus.cpopg` consulta o TRF6 e, só para os que ele não tem, o TRF1; a coluna `tribunal` diz qual respondeu. O TRF6 pede o extra `juscraper[captcha]`; sem ele, esses números saem com a falha, e não com a cópia do TRF1. Um processo pode seguir ativo no TRF1 e ter também um registro no TRF6 (1 de 12 em 26/12/2026): para comparar, chame `jus.scraper("trf1").cpopg`. Como o TRF6 não baixa peças, `download_pecas=True` recusa a lista com esses números. O `jus.cposg` só tem o TRF1, e avisa. Os números que começaram no 2º grau (`4.01.0000`) não dizem o estado, e vão só ao TRF1. Veja [o que foi medido](condutas-dos-sistemas.html.md#processo-que-mudou-de-tribunal-com-uma-copia-parada-no-antigo).

O JusBR e o PDPJ consultam processos de qualquer tribunal, mas pedem login; `jus.cpopg` não os usa. Para eles, veja `jus.scraper("jusbr")` e `jus.scraper("pdpj")`.

No TJSP, a consulta é a do eSAJ. O processo que corre no eproc, para onde o TJSP leva as competências em ciclos desde 2025, não aparece no eSAJ e sai com `nao_encontrado`. Pelo número não dá para saber se o processo está no eproc. O mesmo acontece no TJAC (eproc), no TJAM (Projudi) e no TJCE (PJe), e o aviso das falhas diz isso. O processo que saiu do eSAJ depois de começar nele pode vir com a história cortada no dia da mudança: um `ProcessoEmOutroSistemaWarning` diz quais, e a coluna `outro_sistema` de `processos` os marca com o nome do sistema novo, menos no TJAC.

No TRF5, a consulta é a do PJe 2.x e, para o que ela não acha, a do PJe 1.x da seção judiciária do número, onde continuam os processos que não foram migrados em 2025, como os baixados. O PJe 1.x pede um captcha por busca, lido pelo extra `captcha` ([Instalação](setup.html.md)); sem ele, esses processos saem com `nao_encontrado`, e o aviso diz que faltou consultar o 1.x.

Para os recursos e cumprimentos de sentença ligados a cada número, use [`jus.vinculos`](vinculos.html.md).

## O que vem

Um dicionário de tabelas, ligadas pelas colunas `tribunal`, `id_cnj` (o número pedido, com a máscara), `processo` (o número que o tribunal devolveu) e `pagina`. Elas abrem todas as tabelas.

Quase sempre o número traz uma página só, com `pagina` igual a 1. O eSAJ traz uma página por processo e incidente do mesmo número (o processo e os embargos de declaração dele, por exemplo), muitas vezes com o mesmo `processo`; `pagina` (1, 2…) as separa, e as linhas de `partes` e `movimentacoes` de cada uma se ligam a ela pelas quatro colunas.

### `processos`

Os números pedidos, e só eles, uma linha por página, na ordem da lista (sem repetir o número que veio duas vezes). Abrem a tabela, nesta ordem, presentes mesmo quando nenhum tribunal as traz:

| Coluna              | O que é                                                                                                                                   |
|---------------------|-------------------------------------------------------------------------------------------------------------------------------------------|
| `tribunal`          | Sigla do tribunal, em maiúsculas (`"TJSP"`); `None` no número inválido                                                                    |
| `id_cnj`            | O número pedido, com a máscara (o inválido, como veio)                                                                                    |
| `processo`          | O número que o tribunal devolveu; `None` quando o processo não veio                                                                       |
| `pagina`            | A página entre as que o número trouxe (1, 2…); vazia quando o processo não veio                                                           |
| `motivo_falha`      | `None` no processo lido; o motivo, no que não veio (ver [Falhas por linha](api-conventions.html.md#falhas-por-linha)) |
| `classe`            | Classe processual, como o portal a escreve                                                                                                |
| `assunto`           | Assunto; no TRF6, o assunto principal (a lista vem na tabela `assuntos`)                                                                  |
| `orgao_julgador`    | Vara, câmara ou turma                                                                                                                     |
| `data_distribuicao` | Data da distribuição (`datetime.date`)                                                                                                    |

Seguem as demais colunas de cada tribunal, vazias nas linhas dos outros: `foro`, `juiz`, `valor_acao`, `situacao`, `outro_sistema` (o sistema para onde o processo foi levado, quando a página é a cópia parada) e `cd_processo` (o código do processo no portal, que distingue as páginas do mesmo número) no eSAJ; `jurisdicao` e `endereco_orgao` no PJe; `relator` e `data_autuacao` no TRF6, e assim por diante. Nada do que o raspador devolve se perde.

No `cposg`, o número pedido pode trazer mais de um recurso: uma página por recurso, com o número pedido em `id_cnj` e o do recurso em `processo`. O TJMG traz todos os recursos do número; o eSAJ, os que a busca dele lista (a apelação e os embargos, por exemplo).

### `partes`

Uma linha por parte, com `polo`, `tipo`, `nome`, `documento` e `advogados` na frente:

- `polo`: `ativo`, `passivo`, `outros`, `mpf` ou `perito` onde a página separa as partes por polo (PJe e eproc); `None` no eSAJ e no TJMG, que dizem só o tipo;
- `tipo`: como o portal escreve (“Autor”, “APELANTE”, “EXECUTADO(A)”); o eproc do TRF6 não diz o tipo da parte no polo;
- `documento`: o CPF ou CNPJ que a página mostra, muitas vezes mascarado (`"000.***.***-**"`); o eSAJ e o TJMG não mostram;
- `advogados`: lista de `{"nome", "oab"}`. O advogado que o PJe lista como pessoa do polo, e o que o `cposg` do eSAJ lista abaixo da parte, entra aqui, na parte que ele representa. A OAB vem onde a página a traz (PJe, TRF6, TJMG).

### `movimentacoes`

Uma linha por movimentação, com `data`, `data_hora`, `movimento` (o andamento: “Conclusos para sentença”) e `observacao` (o complemento, onde o portal o separa: eSAJ) na frente. No PJe, `documento` diz o documento ligado à movimentação.

### As outras tabelas

As listas que só parte dos tribunais tem viram tabelas com o nome delas, com `tribunal`, `id_cnj`, `processo` e `pagina` na frente: `documentos` (PJe), `pecas` e `pecas_falhas` (PJe, com `download_pecas`), `assuntos` (TRF6), `peticoes_diversas`, `audiencias`, `historico_classes`, `incidentes` e `delegacia` (eSAJ), e, no `cposg` do eSAJ, `decisoes`, `composicao`, `primeira_inst` e `historico`.

Mesmo nome não quer dizer mesmo valor: a classe sai “Procedimento Comum Cível” no eSAJ e “PROCEDIMENTO COMUM CÍVEL (7)” no PJe. Confira os valores antes de comparar tribunais.

## Os parâmetros

`jus.cpopg` e `jus.cposg` aceitam só os parâmetros que querem dizer o mesmo em todo tribunal:

- `retomada`: a pasta da coleta retomável (ver abaixo);
- `download_pecas` e `diretorio`: baixam as peças de cada processo, em `<diretorio>/<sigla>`. Os dois vão juntos. Só onde o raspador baixa peças: no `cpopg`, o TRF6 não baixa; no `cposg`, o eSAJ e o TJMG não baixam.

O parâmetro que algum tribunal da lista não tem levanta `ValueError` antes de qualquer pedido, com os tribunais. Os parâmetros próprios de um portal, como o `baixar_movimentacoes` do eSAJ, ficam de fora: para eles, chame o raspador do tribunal.

## Quando um tribunal falha

A falha de um tribunal não descarta os outros. A chamada segue para o próximo e, no fim, levanta `ColetaParcialError`. O `.resultado` dele é o dicionário de tabelas, com os números do tribunal que falhou em `processos`, com o motivo da falha (`conexao`, `http_503`…), e o que esse tribunal baixou antes de falhar:

```python
from juscraper.core.exceptions import ColetaParcialError

try:
    res = jus.cpopg(numeros, retomada="coleta")
except ColetaParcialError as erro:
    print(erro)           # quais tribunais falharam e por quê
    res = erro.resultado  # o dicionário de tabelas
```

## Coleta retomável

Com `retomada=`, cada tribunal grava na subpasta com a sigla dele (`coleta/tjsp`, `coleta/trf1`). Se a coleta cair no meio, repita a mesma chamada com a mesma pasta: cada tribunal consulta só o que falta. Use pastas diferentes para o `cpopg` e o `cposg`.
