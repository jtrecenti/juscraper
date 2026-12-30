# TSE: Tribunal Superior Eleitoral

Notebook de exemplo do raspador do TSE.

O portal de jurisprudência do TSE ([jurisprudencia.tse.jus.br](https://jurisprudencia.tse.jus.br/)) exige, em cada página da busca, um token de CAPTCHA (um teste para barrar robôs), gerado no navegador e conferido pelo servidor. Pedidos HTTP simples não geram esse token, mas um Chrome comum o gera sem pedir nada a quem usa. Por isso, o `cjsg` abre o Chrome da máquina (ou o Chromium, ou o Edge) numa janela, só para gerar os tokens, e a deixa aberta para as chamadas seguintes, até `tse.close()` ou o fim do programa; as decisões vêm por pedidos HTTP comuns.

Isso tem duas consequências para quem roda o `cjsg`:

- é preciso ter o Chrome, o Chromium ou o Edge instalado;
- é preciso um computador com tela, porque a janela do Chrome abre de verdade. O `cjsg` não roda no Google Colab nem em CI.

O portal dos tribunais regionais eleitorais ([jurisprudencia-tres.tse.jus.br](https://jurisprudencia-tres.tse.jus.br/)) usa os mesmos serviços, com o mesmo CAPTCHA na busca. Por isso, o `cjsg` e os catálogos aceitam `tribunal=`, e o download do inteiro teor também funciona com o código de uma decisão de um TRE. O download e os catálogos não pedem CAPTCHA nem navegador:

| Método                   | O que faz                                                                                                                                                                                          |
|--------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `cjsg`                   | Busca jurisprudência do TSE ou dos TREs; abre o Chrome para gerar o token do CAPTCHA                                                                                                               |
| `baixar_inteiros_teores` | Baixa o PDF do inteiro teor de decisões do TSE ou de um TRE, a partir da tabela do `cjsg` ou de uma lista de `codigoDecisao`: uma linha por decisão, com o caminho do arquivo ou o motivo da falha |
| `listar_classes`         | Classes processuais do formulário de busca                                                                                                                                                         |
| `listar_relatores`       | Relatores do formulário de busca                                                                                                                                                                   |
| `listar_eleicoes`        | Anos de eleição do formulário de busca                                                                                                                                                             |
| `listar_normas`          | Legislação do formulário de busca                                                                                                                                                                  |
```ipython3
import juscraper as jus

tse = jus.scraper("tse")
```

## Busca de jurisprudência (`cjsg`)

`cjsg` recebe o termo de busca e as páginas desejadas (`paginas=1` é a primeira; sem `paginas`, vêm todas). Cada página traz até 250 decisões e pede um token novo do CAPTCHA, e por isso uma janela do Chrome abre e fecha enquanto a célula roda. Se o CAPTCHA mostrar um desafio na janela (escolher imagens, por exemplo), a coleta para com `TokenDoCaptchaError`; espere alguns minutos e tente de novo.

A API só entrega os primeiros 10.000 resultados de uma busca. Para ir além, divida a busca por data.

```ipython3
df = tse.cjsg("propaganda antecipada", paginas=1)
print(df.shape)
df[["processo", "classe", "relator", "data_julgamento", "codigo_decisao"]].head()
```

```myst-ansi
(100, 58)
```

A coluna `codigo_decisao` é o código que `baixar_inteiros_teores` recebe, mais abaixo. As chaves da API sem nome próprio no juscraper saem com o nome que a API usa (`siglaTribunalJE`, `partes`, `publicacoes`…).

### Busca num TRE

`tribunal="tre-sp"` busca só no TRE de São Paulo; `tribunal="tres"`, nos 27 TREs juntos.

```ipython3
df_tre_sp = tse.cjsg("abuso de poder", paginas=1, tribunal="tre-sp")
print(df_tre_sp.shape)
df_tre_sp[["processo", "classe", "siglaTribunalJE", "data_julgamento"]].head()
```

```myst-ansi
(100, 58)
```

### Filtros

Os filtros são argumentos nomeados. `data_julgamento_inicio` e `data_julgamento_fim` limitam a data do julgamento (há também `data_publicacao_*`). `tipo_decisao` escolhe os tipos de decisão pelo nome do portal, que a tabela traz em `tipo_decisao_portal`; sem ele, a busca segue o padrão do portal, que deixa de fora as decisões monocráticas e as sentenças. Nesses dois tipos, a busca já traz o texto inteiro, em `decisao` e em `inteiro_teor`; nos acórdãos, `decisao` é só o resultado do julgamento, e o texto inteiro está no PDF.

`classe` recebe o nome ou a sigla de uma classe de `listar_classes` e traz todas as siglas dela: `"Consulta"` traz `CTA`, `CTA_` e `CtaEl`. Com `classe` ou uma data, o termo pode ficar em branco, para listar tudo o que os filtros alcançam: `tse.cjsg("", classe="Consulta", tipo_decisao=["Acórdão", "Resolução", "Decisão monocrática"], data_julgamento_inicio="01/01/2020", data_julgamento_fim="31/12/2020")`.

```ipython3
df_filtro = tse.cjsg(
    "propaganda antecipada",
    paginas=1,
    tipo_decisao="Decisão monocrática",
    data_julgamento_inicio="01/01/2025",
    data_julgamento_fim="30/06/2025",
)
print(df_filtro.shape)
print(df_filtro["tipo_decisao_portal"].value_counts().to_dict())
print(df_filtro["data_julgamento"].min(), "a", df_filtro["data_julgamento"].max())
```

```myst-ansi
(100, 58)
{'Decisão monocrática': 100}
2025-05-27 a 2025-06-30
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
(129, 2)
```

```ipython3
tse.listar_eleicoes(tribunal="tres")["eleicao"].tolist()
```

## Inteiro teor de uma decisão

`baixar_inteiros_teores` recebe a tabela do `cjsg` ou uma lista de códigos de decisão (`codigoDecisao`, o último trecho do link do inteiro teor mostrado pelo portal, `.../rest/download/pdf/<código>`) e devolve uma linha por decisão, com o caminho do PDF salvo em `caminho_inteiro_teor`. Para uma decisão só, passe uma lista de um código. O arquivo vai para `<diretorio>/inteiro_teor/<código>.pdf`; sem `diretorio`, vai para o `download_path` do raspador.

O PDF é salvo como o tribunal o publica. A extração do texto fica por conta de quem usa.

```ipython3
import tempfile
from pathlib import Path

pasta = tempfile.mkdtemp()
baixada = tse.baixar_inteiros_teores([2972172], diretorio=pasta)
caminho = Path(baixada["caminho_inteiro_teor"].iloc[0])

print(caminho.relative_to(pasta), caminho.stat().st_size, "bytes")
print(caminho.read_bytes()[:8])
```

```myst-ansi
inteiro_teor/2972172.pdf 38777 bytes
b'%PDF-1.7'
```

### Intervalo entre pedidos

O serviço de inteiro teor recusa pedidos muito próximos (aceitou um a cada 10 s e recusou a cada 5 s, em medição de 16 de novembro de 2026). Por isso, o raspador espera `sleep_time` segundos (padrão 10) entre um PDF e outro. Para mudar a espera, use `jus.scraper("tse", sleep_time=...)`. A espera vale para todas as instâncias do raspador no mesmo processo Python, porque o serviço não as distingue; processos separados não enxergam uns aos outros.

Se o serviço ainda assim recusar, a linha sai com `motivo_falha` igual a `limite_de_requisicoes` e nada é salvo; espere e chame de novo.

### Várias decisões de uma vez

`baixar_inteiros_teores` recebe o DataFrame do `cjsg` (`tse.baixar_inteiros_teores(df)`) ou uma coleção de códigos e devolve uma linha por decisão: `caminho_inteiro_teor`, com o caminho do PDF, e `motivo_falha`, com o motivo quando o download falhou (`nao_pdf` para uma resposta sem PDF, como a de um código que não existe; `limite_de_requisicoes` quando o serviço recusou o pedido; `nao_encontrado` para a linha do `cjsg` que a busca marca como sem PDF, como as decisões monocráticas e as sentenças, que nem chega a ser pedida). Uma falha não interrompe o lote, e todas as falhas vêm num único `UserWarning` (um aviso do Python) no fim. As chamadas mantêm `sleep_time` entre si, e por isso a célula abaixo leva cerca de 30 s. O código `3419640` é uma decisão do TRE-RS: o serviço de inteiro teor é o mesmo para o TSE e para os TREs.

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
