# Complexidade de código (lizard + complexipy)

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Complexidade é um eixo que o stack de lint do projeto (Ruff, pylint, mypy) **não cobre** — esses veem estilo e tipos. Medimos duas métricas **complementares**, porque elas pegam coisas diferentes e divergem na prática (ver tabela abaixo). Ambas entram no extra `[dev]`. Refs #307.

- **Complexidade ciclomática** (`lizard`, métrica CCN): conta caminhos independentes — começa em 1 e soma +1 por ponto de decisão (`if`, `for`, `while`, `except`, `and`, `or`, …). É um proxy de *testabilidade* (quantos casos cobrir). Não conta linhas nem aninhamento.
- **Complexidade cognitiva** (`complexipy`, métrica do SonarSource): conta o quão difícil é *entender* o código, com **penalidade por aninhamento** — um `if` dentro de `for` dentro de `if` custa mais que três `if` rasos.

Por que as duas: elas concordam nos extremos, mas divergem no meio. Código **plano com muitos ramos**, como uma sequência de tentativas encadeadas com `or` ou um `match/case`, é ciclomático-alto mas cognitivo-baixo, e continua legível. Uma cascata de `if/elif` não entra nesse caso: cada `elif` custa +1 nas duas métricas. Código **aninhado com poucos ramos** é o oposto. Os dois exemplos abaixo foram escritos para esta documentação e não vêm do `src`, para que os números não mudem a cada refatoração.

**(a) Plano com muitos ramos**, uma sequência de tentativas no mesmo nível:

```python
import re

def extrair_total_resultados(texto):
    """Tenta, em ordem, os formatos de contagem que cada tribunal usa."""
    achado = (
        re.search(r"(\d+) resultados? encontrados?", texto)
        or re.search(r"Total de registros: (\d+)", texto)
        or re.search(r"Exibindo \d+ a \d+ de (\d+)", texto)
        or re.search(r"Foram encontrados (\d+) documentos", texto)
        or re.search(r"(\d+) acórdãos", texto)
        or re.search(r"(\d+) decisões", texto)
        or re.search(r"Resultados: (\d+)", texto)
        or re.search(r"de um total de (\d+)", texto)
        or re.search(r"Quantidade: (\d+)", texto)
        or re.search(r"(\d+) processos", texto)
        or re.search(r"(\d+) itens", texto)
        or re.search(r"(\d+) registros", texto)
        or re.search(r"(\d+) julgados", texto)
        or re.search(r"(\d+) ementas", texto)
        or re.search(r"(\d+) sentenças", texto)
    )
    if achado is None:
        raise ValueError("nenhum formato de contagem reconhecido")
    return int(achado.group(1))
```

**(b) Aninhado com poucos ramos**, três pares de `for` e `if`, cada um dentro do anterior:

```python
def advogados_do_polo(processos, polo):
    """Lista os pares (processo, OAB) dos advogados de um polo."""
    oabs = []
    for processo in processos:
        if processo.get("partes"):
            for parte in processo["partes"]:
                if parte["polo"] == polo:
                    for advogado in parte.get("advogados", []):
                        if advogado.get("oab"):
                            oabs.append((processo["id_cnj"], advogado["oab"]))
    return oabs
```

| Exemplo | CCN (lizard) | Cognitivo (complexipy) | Leitura |
|---|---:|---:|---|
| (a) `extrair_total_resultados` | 16 | 2 | sequência plana, legível apesar do CCN; só o lizard pega |
| (b) `advogados_do_polo` | 7 | 21 | aninhada, só o cognitivo pega |

Números medidos com as versões fixadas no extra `[dev]`, lizard 1.23.0 e complexipy 6.0.1. Em (a), o lizard soma +1 por `or` e +1 pelo `if`, enquanto o complexipy conta a sequência de `or` uma vez só. Em (b), cada estrutura paga +1 mais a profundidade em que está: o `if` mais interno custa 6 sozinho, embora a função tenha só seis pontos de decisão.

## Diagnóstico sob demanda

```bash
uv run lizard src               # ciclomático (CCN) + NLOC + tokens + nº de params, por função
uv run complexipy -i -s desc src  # cognitivo por função, ordenado do maior para o menor
```

São as ferramentas a rodar antes de mexer num parser, para ver onde a dívida está concentrada — cada uma por uma lente.

## Gate de complexidade

```bash
uv run python scripts/check_complexity.py                   # contra origin/main
uv run python scripts/check_complexity.py --base-ref <ref>  # contra outra base
```

O gate roda no pre-commit, nos commits que tocam `src/`, e no workflow `Qualidade`, em todo PR e em push para a `main`. Ele aplica duas regras, com teto 15:

- **Ciclomática absoluta.** `lizard -C 15 -w src`: nenhuma função de `src/` passa de CCN 15. Não há lista de exceções: o gate passa ao Lizard uma lista branca vazia, para que um `whitelizard.txt` não valha, e reprova qualquer `#lizard forgive` em `src/`, porque o Lizard não tem opção que desligue essa diretiva.
- **Cognitiva por catraca.** `complexipy src -mx 15 --diff <base> --ratchet --no-ignore`: falha a função nova acima de 15 e a que passa de 15 ao mudar; a que já estava acima de 15 pode ficar igual ou melhorar, mas não piorar. `--no-ignore` desconsidera `# noqa: complexipy`. A dívida anterior ao gate continua aceita; a lista dela está no fechamento da #307.

A base é o ancestral comum de `HEAD` e da referência, como no gate de lint: num ramo atrás da `main`, comparar com a ponta dela atribuiria ao ramo, como piora, as melhorias que a `main` ganhou depois. No CI, o PR é comparado com `origin/<branch de destino>`, e o push para a `main`, com a ponta anterior. Arquivos de `src/` fora do Git ficam fora da medição, para que um rascunho local não reprove o pre-commit; um arquivo novo entra assim que vai para o índice.

O que o gate não distingue ou não mede:

- **Renomear ou mover função acima de 15 conta como função nova.** O Complexipy identifica a função pelo arquivo e pelo nome, então a renomeação aparece como remoção mais função nova com a mesma nota. A saída é trazê-la para até 15 no mesmo PR.
- **Funções de mesmo nome no mesmo arquivo se confundem no diff**, como o getter e o setter de uma property. `BaseScraper::download_path` é um caso: a saída de toda falha traz a linha `REGRESSED src/juscraper/core/base.py::BaseScraper::download_path 0 → 6`, que não indica piora. Se o getter de uma property passar de 15, o gate pode reprovar um PR que não a tocou.
- **Código fora de função não é medido** pelas duas ferramentas: o nível do módulo, o corpo de classe e um `lambda` no nível do módulo. O Complexipy 6.0.1 também não mede métodos de classe aninhada dentro de outra classe.

As versões do Lizard e do Complexipy são fixas no extra `[dev]` e no hook do pre-commit, e `tests/complexity_gate` reprova se as duas divergirem. Refs #101, #307.

## Semgrep

O job `semgrep` do workflow `Qualidade` roda as regras `p/python` e `p/security-audit` com `--baseline-commit`, contra a mesma base do gate de complexidade. Ele analisa só os arquivos que mudaram desde a base e reprova o achado que não encontra nela. Os 6 achados que já estão em `src/` ficam aceitos: 1 `jwt-none-alg` e 1 `unverified-jwt-decode` em `core/auth.py`, e 4 `logger-credential-disclosure`. A triagem de junho, na #101, contou 6 desses tipos; os 2 de log a mais estão em `_pdpj_sso/mixin.py`, código de 30/09, e registram a exceção e o caminho do cache, e não o token. O `ler_exp` de `_pdpj_sso/credencial.py` lê o JWT sem conferir a assinatura de propósito (só o `exp`, para decidir quando renovar) e leva `# nosemgrep` na linha do `options=`, onde o Semgrep aponta o achado, com a regra e o motivo no comentário acima (o id da regra não cabe na linha de 120 colunas, e na linha de cima o Ruff lê o `nosemgrep: <regra>` como código comentado, `ERA001`): a #926 tirou dele o `algorithms` sem efeito, que era o segundo `jwt-none-alg`, e a linha mudada voltou a ser achado novo. `# nosemgrep` vale só para exceção deliberada como essa, com o código da regra e o motivo.

O Semgrep reconhece um achado da base pelo trecho de código, e não pelo que ele faz. Por isso mover para outro arquivo uma função que já tinha achado, ou só quebrar em várias linhas o trecho de um achado antigo, aparece como achado novo e reprova. No sentido contrário, uma mudança que passa a levar um segredo para dentro de uma linha de log antiga, sem alterar a linha, não aparece. A versão do Semgrep é fixa no workflow, e `--metrics=off` não manda métricas de uso. Para rodar localmente:

```bash
uvx --python 3.12 semgrep==1.180.0 scan --config p/python --config p/security-audit --metrics=off --error --baseline-commit "$(git merge-base HEAD origin/main)" src
```
