# Achar os recursos e cumprimentos de sentença de um processo

`jus.vinculos` recebe uma lista de números CNJ, de tribunais quaisquer, e devolve os processos ligados a cada um: recursos, cumprimentos de sentença, incidentes, apensos. Quando a fonte informa, ele também volta do recurso ou do cumprimento ao processo principal.

```python
import juscraper as jus

df = jus.vinculos([
    "1000149-71.2024.8.26.0346",  # TJSP
    "1005229-55.2023.4.06.3801",  # TRF6
    "0000001-00.2024.8.21.0001",  # TJRS, que não tem a consulta
])
df[["id_cnj", "tribunal", "fonte", "situacao", "sentido", "tipo", "processo_vinculado", "motivo_falha"]]
```

| id_cnj                    | tribunal   | fonte   | situacao      | sentido     | tipo        | processo_vinculado        | motivo_falha   |
|---------------------------|------------|---------|---------------|-------------|-------------|---------------------------|----------------|
| 1000149-71.2024.8.26.0346 | TJSP       | cpopg   | vinculado     | derivado    | cumprimento | 0000586-95.2025.8.26.0346 |                |
| 1000149-71.2024.8.26.0346 | TJSP       | cpopg   | vinculado     | derivado    | cumprimento | 0000788-72.2025.8.26.0346 |                |
| 1000149-71.2024.8.26.0346 | TJSP       | cposg   | vinculado     | derivado    | recurso     | 1000149-71.2024.8.26.0346 |                |
| 1005229-55.2023.4.06.3801 | TRF6       | cpopg   | vinculado     | relacionado | outro       | 1004217-60.2023.4.06.0000 |                |
| 1005229-55.2023.4.06.3801 | TRF6       | cpopg   | vinculado     | relacionado | outro       | 1005229-55.2023.4.06.3801 |                |
| 1005229-55.2023.4.06.3801 | TRF6       | cpopg   | vinculado     | relacionado | outro       | 1002345-87.2022.4.06.3801 |                |
| 0000001-00.2024.8.21.0001 | TJRS       |         | nao_informado |             |             |                           | sem_consulta   |

O tribunal sai do próprio número, como em [`jus.cpopg`](processos-varios-tribunais.html.md), e cada número vai ao `vinculos` do raspador dele, um tribunal por vez. O da Justiça Federal de Minas anterior ao TRF6 (`4.01.38xx`) vai ao TRF6 e, se ele não o tem, ao TRF1. Do que o TRF6 tem, os recursos antigos no 2º grau do TRF1 não vêm: para eles, chame `jus.scraper("trf1").vinculos`. Para um tribunal só, `jus.scraper("tjsp").vinculos(...)` devolve a mesma tabela.

## O que cada tribunal mostra

Cada portal mostra uma parte das ligações. A coluna `fonte` diz de qual consulta veio a linha: `cpopg` é a de 1º grau, e `cposg`, a de 2º.

| Tribunal                            | Consulta      | Do processo ao que saiu dele                                                      | De volta ao principal                                     | Declara que não há (`sem_vinculo`)   |
|-------------------------------------|---------------|-----------------------------------------------------------------------------------|-----------------------------------------------------------|--------------------------------------|
| TJSP, TJAC, TJAL, TJAM, TJCE e TJMS | 1º e 2º graus | cumprimentos, incidentes, apelação, agravos                                       | sim                                                       | sim                                  |
| TJMG                                | só 2º grau    | recursos, sem os cumprimentos                                                     | sim, do agravo de instrumento                             | nunca                                |
| TRF1 e TRF3                         | 1º e 2º graus | só o recurso que mantém o número, como a apelação                                 | sim, quando o campo “Processo referência” está preenchido | nunca                                |
| TRF5 e TJPE                         | só 1º grau    | processos de 1º grau que citam o número em “Processo referência”, sem os recursos | sim, pelo mesmo campo                                     | nunca                                |
| TRF6                                | só 1º grau    | os “Processos relacionados”, sem dizer qual é o principal                         | idem, como `relacionado`                                  | nunca                                |

Os exemplos e os detalhes de cada portal estão em [O que coletar](o-que-coletar.html.md), na parte “Do processo aos recursos e cumprimentos de sentença”.

Os demais tribunais não têm `vinculos` no juscraper: o número sai com `motivo_falha` igual a `sem_consulta`, sem pedido nenhum. O JusBR e o PDPJ, que pedem login, também não são usados.

## A tabela

Uma linha por vínculo. O número sem vínculo encontrado sai com uma linha por consulta feita, para que todo número pedido apareça, na ordem da lista (o número válido repetido, uma vez só).

| Coluna                               | O que é                                                                                                               |
|--------------------------------------|-----------------------------------------------------------------------------------------------------------------------|
| `id_cnj`                             | O número pedido, com a máscara (o inválido, como veio)                                                                |
| `tribunal`                           | A sigla, em maiúsculas; vazia no número inválido                                                                      |
| `fonte`                              | `cpopg` ou `cposg`; vazia no número que não chegou a ser consultado                                                   |
| `situacao`                           | `vinculado`, `sem_vinculo` ou `nao_informado` (ver abaixo)                                                            |
| `sentido`                            | O que o outro processo é para o pedido: `derivado`, `principal` ou `relacionado` (a fonte não diz qual é o principal) |
| `tipo`                               | `cumprimento`, `recurso` ou `outro`, só pelo nome da classe                                                           |
| `processo_vinculado`, `id_vinculado` | O número do outro processo e o código dele no portal                                                                  |
| `classe`, `relacao`, `data`          | Como a fonte escreve; a data, em `datetime.date`                                                                      |
| `motivo_falha`                       | Por que não há resposta (ver [Falhas por linha](api-conventions.html.md#falhas-por-linha))        |

A coluna `situacao` separa três respostas:

- `vinculado`: a fonte aponta o outro processo.
- `sem_vinculo`: a fonte diz, por escrito, que não há nada ligado ao processo.
- `nao_informado`: não dá para saber. Com `motivo_falha` vazio, a consulta respondeu e não mostrou vínculo, ou mostrou só parte deles. Com motivo: `nao_encontrado` (a consulta pública não tem o número), `sem_consulta` (tribunal sem `vinculos`), `entrada_invalida` (número inválido) ou a falha do pedido, como `conexao`.

## Limites

#### WARNING
`sem_vinculo` vale só para a consulta da coluna `fonte`. A página de 1º grau pode dizer que não há recursos quando há, porque a apelação e o agravo costumam ficar só na de 2º grau. Não conte `sem_vinculo` nem `nao_informado` como “processo sem recurso”.

- **Um nível só.** `jus.vinculos` não segue os processos que encontra. Para ver os embargos de um agravo, chame de novo com o número do agravo.
- **O cumprimento nos mesmos autos não aparece.** O número do processo não muda, só a classe.
- **Nada é deduzido.** Dois processos com as mesmas partes ou o mesmo assunto só aparecem ligados quando a fonte os liga.
- **Taxas não se comparam entre tribunais.** Como cada portal mostra uma parte, a diferença entre dois tribunais pode ser só a do que cada um publica.
- **No TJMS, o 1º grau abre o Chrome.** A busca de 1º grau pede um reCAPTCHA, como no `cpopg`; a de 2º grau, não. O número antigo do próprio processo, que as páginas de 2º grau do TJMS e do TJSP também citam, não vira vínculo; nos outros quatro, ele pode aparecer como `relacionado`.
- **No TJSP, a consulta é a do eSAJ.** O processo que corre no eproc sai `nao_encontrado`.
- **No TRF5, os vínculos são só os do PJe 2.x.** O processo que ficou no PJe 1.x, como os baixados que não foram migrados em 2025, sai `nao_informado`, com `motivo_falha` vazio: o juscraper confere que ele existe, mas não traz os vínculos. Se algum derivado dele estiver no 2.x, saem só as linhas `vinculado`. Os embargos e cumprimentos que ficaram no 1.x também não aparecem a partir do principal, mesmo que ele esteja no 2.x. A conferência pede o extra `captcha`; sem ele, o número sai `nao_encontrado`, e um aviso diz por quê. O motivo do limite está em [Condutas dos sistemas](condutas-dos-sistemas.html.md#processo-encerrado-que-ficou-so-no-sistema-antigo).

## Quando um tribunal falha

A falha de um tribunal não descarta os outros. A chamada segue para o próximo e, no fim, levanta `ColetaParcialError`. O `.resultado` dele é a tabela, com os números do tribunal que falhou como `nao_informado`, com o motivo. Nos tribunais em que `vinculos` consulta os dois graus, se só um deles falha, as linhas do outro ficam, e a do grau que falhou traz o motivo:

```python
from juscraper.core.exceptions import ColetaParcialError

try:
    df = jus.vinculos(numeros, retomada="vinculos")
except ColetaParcialError as erro:
    print(erro)          # quais tribunais falharam e por quê
    df = erro.resultado
```

Com `retomada=`, cada tribunal grava na subpasta com a sigla dele (`vinculos/tjsp`, `vinculos/trf1`). Repita a mesma chamada com a mesma pasta, e cada tribunal consulta só o que falta. Use uma pasta só para `jus.vinculos`: a de um `jus.cpopg` ou `jus.cposg` é recusada.
