# TSE: Tribunal Superior Eleitoral

Notebook de exemplo do raspador do TSE.

O portal de jurisprudência do TSE ([jurisprudencia.tse.jus.br](https://jurisprudencia.tse.jus.br/)) exige, em toda busca, um token de CAPTCHA (um teste para barrar robôs), gerado no navegador e conferido pelo servidor. O raspador faz pedidos HTTP simples e não consegue gerar esse token; por isso, **a busca de jurisprudência não está implementada**: `cjsg` levanta `NotImplementedError`.

O que o portal oferece sem CAPTCHA está coberto. O portal dos tribunais regionais eleitorais ([jurisprudencia-tres.tse.jus.br](https://jurisprudencia-tres.tse.jus.br/)) usa os mesmos serviços, com o mesmo CAPTCHA na busca. Por isso, os catálogos aceitam `tribunal=`, e o download do inteiro teor também funciona com o código de uma decisão de um TRE:

| Método                   | O que faz                                                                                                 |
|--------------------------|-----------------------------------------------------------------------------------------------------------|
| `baixar_inteiro_teor`    | Baixa o PDF do inteiro teor de uma decisão do TSE ou de um TRE, a partir do seu `codigoDecisao`           |
| `baixar_inteiros_teores` | O mesmo, para uma coleção de códigos: uma linha por código, com o caminho do arquivo ou o motivo da falha |
| `listar_classes`         | Classes processuais do formulário de busca                                                                |
| `listar_relatores`       | Relatores do formulário de busca                                                                          |
| `listar_eleicoes`        | Anos de eleição do formulário de busca                                                                    |
| `listar_normas`          | Legislação do formulário de busca                                                                         |
```ipython3
import juscraper as jus

tse = jus.scraper("tse")
```

## Catálogos

Cada catálogo é um pedido só e volta como um DataFrame, com os valores exatamente como o portal os devolve.

```ipython3
classes = tse.listar_classes()
print(classes.shape)
classes.head()
```

```myst-ansi
(141, 2)
```

```ipython3
relatores = tse.listar_relatores()
print(relatores.shape)
relatores.head()
```

```myst-ansi
(236, 1)
```

```ipython3
tse.listar_eleicoes()["eleicao"].tolist()
```

```ipython3
normas = tse.listar_normas()
print(normas.shape)
normas[["sigla", "tipo", "numero", "ano"]].head()
```

```myst-ansi
(75, 5)
```

### Tribunais regionais eleitorais (TREs)

Os métodos `listar_*` aceitam `tribunal`: `"tse"` (padrão), um TRE (`"tre-sp"`) ou `"tres"`, os 27 TREs juntos.

```ipython3
classes_tre_sp = tse.listar_classes(tribunal="tre-sp")
print(classes_tre_sp.shape)
classes_tre_sp.head()
```

```myst-ansi
(128, 2)
```

```ipython3
tse.listar_eleicoes(tribunal="tres")["eleicao"].tolist()
```

## Inteiro teor de uma decisão

`baixar_inteiro_teor` recebe o código da decisão (`codigoDecisao`), que é o último trecho do link do inteiro teor mostrado pelo portal (`.../rest/download/pdf/<código>`), e devolve o caminho do PDF salvo. O arquivo vai para `<diretorio>/inteiro_teor/<código>.pdf`; sem `diretorio`, vai para o `download_path` do raspador.

O PDF é salvo como o tribunal o publica. A extração do texto fica por conta de quem usa.

```ipython3
import tempfile
from pathlib import Path

pasta = tempfile.mkdtemp()
caminho = Path(tse.baixar_inteiro_teor(2972172, diretorio=pasta))

print(caminho.relative_to(pasta), caminho.stat().st_size, "bytes")
print(caminho.read_bytes()[:8])
```

```myst-ansi
inteiro_teor/2972172.pdf 38777 bytes
b'%PDF-1.7'
```

### Intervalo entre pedidos

O serviço de inteiro teor recusa pedidos muito próximos (aceitou um a cada 10 s e recusou a cada 5 s, em medição de 16 de novembro de 2026). Por isso, o raspador espera `sleep_time` segundos (padrão 10) entre chamadas seguidas de `baixar_inteiro_teor`, e a célula abaixo leva cerca de 10 s. Para mudar a espera, use `jus.scraper("tse", sleep_time=...)`. A espera vale para todas as instâncias do raspador no mesmo processo Python, porque o serviço não as distingue; processos separados não enxergam uns aos outros.

Se o serviço ainda assim recusar, a chamada levanta `LimiteDeRequisicoesError` e nada é salvo; espere e chame de novo. Um código que não existe levanta `InteiroTeorIndisponivelError`. As duas exceções ficam em `juscraper.courts.tse.download`.

```ipython3
from juscraper.courts.tse.download import InteiroTeorIndisponivelError

try:
    tse.baixar_inteiro_teor(1, diretorio=pasta)
except InteiroTeorIndisponivelError as erro:
    print(type(erro).__name__, "-", erro)
```

```myst-ansi
InteiroTeorIndisponivelError - Decisão 1: o TSE respondeu 'text/plain;charset=UTF-8' sem PDF ('Erro ao tentar recuperar PDF: Falha ao recuperar arquivo do SitDoc.'); nada foi gravado.
```

### Várias decisões de uma vez

`baixar_inteiros_teores` recebe uma coleção de códigos e devolve uma linha por código: `caminho_inteiro_teor`, com o caminho do PDF, e `motivo_falha`, com o motivo quando o download falhou (`nao_pdf` para uma resposta sem PDF, como a de um código que não existe; `limite_de_requisicoes` quando o serviço recusou o pedido). Uma falha não interrompe o lote, e todas as falhas vêm num único `UserWarning` (um aviso do Python) no fim. As chamadas mantêm `sleep_time` entre si, e por isso a célula abaixo leva cerca de 30 s. O código `3419640` é uma decisão do TRE-RS: o serviço de inteiro teor é o mesmo para o TSE e para os TREs.

```ipython3
import warnings

with warnings.catch_warnings(record=True) as avisos:
    warnings.simplefilter("always")
    baixados = tse.baixar_inteiros_teores([3419640, 1, 3522031], diretorio=pasta)

print(avisos[0].message)
baixados.assign(caminho_inteiro_teor=baixados["caminho_inteiro_teor"].map(lambda c: c and str(Path(c).relative_to(pasta))))
```

```myst-ansi
TSEScraper.baixar_inteiros_teores: 1 download(s) de inteiro teor falharam. Falhas: 1: nao_pdf. As linhas correspondentes saem com o conteúdo None.
```
