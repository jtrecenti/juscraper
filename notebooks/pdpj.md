# PDPJ: Plataforma Digital do Poder Judiciário (API de processos do Data Lake)

Este notebook mostra como usar o agregador `pdpj` do `juscraper` para consultar a [API DATALAKE - API Processos do PDPJ](https://api-processo-integracao.data-lake.pdpj.jus.br/processo-api/swagger-ui.html). A API é parecida com a do Jus.br: exige um JWT (um token de acesso, código temporário que comprova o login) no cabeçalho `Authorization: Bearer <token>`. Mas ela oferece vários endpoints documentados (endereços de consulta): busca profunda com filtros, contagem, partes, movimentos, documentos, texto e arquivo binário.

## Sumário

1. [Autenticação]()
2. [Verificar se um processo existe (`existe`)]()
3. [Detalhes de um processo (`cpopg`)]()
4. [Documentos, movimentos e partes]()
5. [Busca profunda (`pesquisa` / `contar`)]()
6. [Download dos textos e binários (`download_documents`)]()

<a id="pdpj-autenticacao"></a>

## Como obter o token JWT

1. Acesse [https://www.jus.br](https://www.jus.br) e faça login com o gov.br.
2. Entre em [https://portaldeservicos.pdpj.jus.br/consulta](https://portaldeservicos.pdpj.jus.br/consulta).
3. Abra a aba **Network** (Rede) das ferramentas do navegador (F12) e atualize a página (F5).
4. Procure a requisição `token` (POST) e clique nela.
5. Na aba **Resposta**, copie o valor de `access_token`: esse é o JWT.

> O token expira em algumas horas. Para uso interativo, prefira guardá-lo na variável de ambiente `JUSCRAPER_PDPJ_TOKEN`.
```ipython3
import os
from getpass import getpass

import juscraper as jus

pdpj = jus.scraper("pdpj", sleep_time=0.2)

token = os.environ.get("JUSCRAPER_PDPJ_TOKEN") or getpass("Cole o JWT do PDPJ: ")
pdpj.auth(token=token)
```

<a id="pdpj-existe"></a>

## Verificar se um processo existe

O endpoint `/existe` aceita um número CNJ (com ou sem máscara, isto é, com ou sem pontos e traços) e devolve `True`/`False`. O raspador aceita um texto (e devolve `bool`) ou uma lista (e devolve um DataFrame).

```ipython3
pdpj.existe("10029886420194014100")
```

```ipython3
pdpj.existe([
    "10029886420194014100",
    "50211226520184036100",
    "00000000000000000000",  # nao existe
])
```

<a id="pdpj-cpopg"></a>

## Detalhes do processo

`cpopg(id_cnj)` chama `GET /processos/{numeroProcesso}` e devolve um DataFrame. Cada linha tem:

- `processo`: CNJ pesquisado (só dígitos)
- `numero_processo`: CNJ formatado pela API (`NNNNNNN-DD.AAAA.J.TR.OOOO`)
- `sigla_tribunal`, `segmento_justica`, `nivel_sigilo`, `data_atualizacao`
- `detalhes`: dicionário completo da resposta (tramitações, classes, assuntos, partes etc.)

```ipython3
df = pdpj.cpopg("1002988-64.2019.4.01.4100")
df[["processo", "numero_processo", "sigla_tribunal", "segmento_justica"]]
```

```ipython3
# o dict completo fica em 'detalhes' -- util para extrair campos especificos
import json

detalhes = df.iloc[0]["detalhes"]
tramitacao = detalhes["tramitacoes"][0]
print(json.dumps({
    "instancia": tramitacao.get("instancia"),
    "natureza": tramitacao.get("natureza"),
    "competencia": tramitacao.get("dadosCompetencia"),
    "tribunal": tramitacao.get("tribunal"),
}, indent=2, ensure_ascii=False))
```

```myst-ansi
{
  "instancia": "PRIMEIRO_GRAU",
  "natureza": "CIVEL",
  "competencia": {
    "id": 7065,
    "idLocal": 248451,
    "nome": "Cível (exceto Ambiental/Agrário)"
  },
  "tribunal": {
    "idCodex": 3,
    "sigla": "TRF1",
    "nome": "Tribunal Regional Federal da 1ª Região",
    "segmento": "JUSTICA_FEDERAL",
    "jtr": "401"
  }
}
```

### Vários processos de uma vez

`cpopg` aceita uma lista. Cada CNJ vira uma linha (ou mais) no DataFrame final, e a coluna `processo` liga o número pedido ao resultado.

```ipython3
processos = [
    "10029886420194014100",
    "50211226520184036100",
    "10122143420204013300",
]

df_multi = pdpj.cpopg(processos)
df_multi[["processo", "numero_processo", "sigla_tribunal", "data_atualizacao"]]
```

<a id="pdpj-sub-recursos"></a>

## Documentos, movimentos e partes

Para cada processo, a API oferece sub-recursos (endereços próprios) com cada uma dessas listas. O raspador achata o JSON em DataFrames, isto é, transforma a estrutura aninhada em tabelas.

```ipython3
# Lista de documentos: cada linha e um documento. id_documento e o UUID
# que identifica o documento na API (usado depois em download_documents).
docs = pdpj.documentos("10029886420194014100")
docs[["sequencia", "data_juntada", "nome", "tipo_nome", "id_documento", "arquivo_tipo"]].head()
```

```ipython3
# Lista de movimentos -- omitimos `descricao` do display por LGPD
# (pode citar nome de partes). A coluna existe no DataFrame retornado.
movs = pdpj.movimentos("10029886420194014100")
movs[["sequencia", "data_hora", "tipo_nome"]].head()
```

```ipython3
# Lista de partes -- omitimos `nome` e `documento_numero` do display
# por LGPD; ambas as colunas existem no DataFrame retornado.
partes = pdpj.partes("10029886420194014100")
partes[["polo", "tipo_parte", "tipo_pessoa", "situacao"]].head()
```

<a id="pdpj-pesquisa"></a>

## Busca profunda (`pesquisa`) e contagem (`contar`)

O endpoint `GET /processos` aceita muitos filtros. O raspador confere os filtros com pydantic (uma biblioteca de validação), usando nomes em snake_case (`numero_processo`), e os converte para o camelCase aceito pela API (`numeroProcesso`). Principais filtros:

| snake_case (juscraper)                    | camelCase (API)                           | Tipo / exemplo                          |
|-------------------------------------------|-------------------------------------------|-----------------------------------------|
| `numero_processo`                         | `numeroProcesso`                          | `"1002988..."`                          |
| `cpf_cnpj_parte`                          | `cpfCnpjParte`                            | `"123.456.789-00"`                      |
| `nome_parte`                              | `nomeParte`                               | `"FULANO"`                              |
| `polo_parte`                              | `poloParte`                               | `"ATIVO"` / `"PASSIVO"`                 |
| `oab_representante`                       | `oabRepresentante`                        | `"123456"`                              |
| `id_classe`                               | `idClasse`                                | `"7,12728"`                             |
| `id_assunto_judicial`                     | `idAssuntoJudicial`                       | `"7,8"`                                 |
| `id_orgao_julgador`                       | `idOrgaoJulgador`                         | `["12345", "67890"]` -> `"12345,67890"` |
| `instancia`                               | `instancia`                               | `"PRIMEIRO_GRAU"`                       |
| `segmento_justica`                        | `segmentoJustica`                         | `"JUSTICA_FEDERAL"`                     |
| `tribunal`                                | `tribunal`                                | `"TRF1,TJSP"` (máximo 5)                |
| `data_atualizacao_inicio` / `_fim`        | `dataHoraAtualizacaoInicio`/`Fim`         | data e hora ISO                         |
| `data_primeiro_ajuizamento_inicio`/`_fim` | `dataHoraPrimeiroAjuizamentoInicio`/`Fim` | data e hora ISO                         |
| `campo_ordenacao`                         | `campoOrdenacao`                          | `"dataHoraUltimoMovimento"`             |
| `itens_por_pagina`                        | `maxElementsSize`                         | 1 a 100, padrão 100                     |

A paginação usa o cursor `searchAfter`; o raspador cuida disso e respeita `paginas` (`int`, `list`, `range` ou `None` = todas).

```ipython3
# Quantos processos tem o numero CNJ fornecido?
pdpj.contar(numero_processo="10029886420194014100")
```

```ipython3
# Busca por um CNJ especifico (1 pagina, normalmente devolve 1 resultado).
df_search = pdpj.pesquisa(
    numero_processo="10029886420194014100",
    paginas=1,
)
df_search[["numero_processo", "sigla_tribunal", "data_atualizacao", "data_ultimo_movimento"]]
```

```ipython3
# Exemplo com varios filtros: processos do TRF1 atualizados em uma janela.
# Descomente para rodar -- pode demorar conforme volume.
#
df_janela = pdpj.pesquisa(
    tribunal="TRF1",
    data_atualizacao_inicio="2026-04-01T00:00:00.000",
    data_atualizacao_fim="2026-04-30T23:59:59.999",
    paginas=range(1, 4),
)
df_janela.shape
```

### Validação dos argumentos

Nomes inválidos geram `TypeError`, com sugestão do nome certo quando parece erro de digitação (como em `cjsg`/`cjpg`):

```ipython3
try:
    pdpj.pesquisa(numero_porcesso="10029886420194014100")  # typo
except TypeError as exc:
    print(exc)
```

```myst-ansi
PdpjScraper.pesquisa() got unexpected keyword argument(s): 'numero_porcesso' (você quis dizer 'numero_processo'?)
```

<a id="pdpj-download"></a>

## Baixar textos e binários dos documentos

`download_documents(base_df, ...)` aceita dois formatos de entrada:

1. **DataFrame de `documentos(cnj)`**: uma linha por documento, já com a coluna `id_documento`.
2. **DataFrame de `cpopg(cnj)`**: uma linha por processo. O raspador tira a lista de documentos do campo `detalhes`.

Opções:

- `with_text=True` (padrão): baixa o texto extraído pela API (UTF-8, já limpo).
- `with_binary=False` (padrão): quando `True`, baixa o arquivo original (HTML, PDF, imagem…).
- `max_docs_per_process=None`: limite de documentos baixados por processo.

```ipython3
# Baixa apenas o primeiro documento do processo, com texto.
# Nao imprimimos o conteudo aqui por LGPD (documentos podem citar
# nomes de partes/advogados); apenas confirmamos que veio.
docs = pdpj.documentos("50211226520184036100")
out = pdpj.download_documents(docs, max_docs_per_process=1, with_text=True)
print("colunas:", list(out.columns))
print("tamanho do texto:", len(out.iloc[0]["texto"]), "chars")
```

```myst-ansi
colunas: ['processo', 'numero_processo', 'id_documento', 'id_codex', 'id_origem', 'sequencia', 'data_juntada', 'data_hora_juntada', 'nome', 'nivel_sigilo', 'tipo_codigo', 'tipo_nome', 'arquivo_id', 'arquivo_tipo', 'arquivo_tamanho', 'arquivo_tamanho_texto', 'arquivo_paginas', '_raw', 'texto', '_raw_texto']
tamanho do texto: 23532 chars
```

```ipython3
# Tambem da pra passar o resultado de cpopg direto
df_cpopg = pdpj.cpopg("50211226520184036100")
out2 = pdpj.download_documents(df_cpopg, max_docs_per_process=2, with_text=True, with_binary=True)
out2[["processo", "id_documento", "nome", "tipo_nome"]]
```

```ipython3
# 'binario' contem os bytes brutos -- HTML, PDF, etc.
print(type(out2.iloc[0]["binario"]))
print(out2.iloc[0]["binario"][:60])
```

```myst-ansi
<class 'bytes'>
b'<div style="color: #000000; font-style: normal; font-variant'
```

## Gravar em disco

Uma estratégia simples: salvar metadados e documentos em parquet (um formato compacto para tabelas), um arquivo por processo, separados pelo número CNJ. É útil para baixar lotes grandes.

```ipython3
import os
from tqdm import tqdm

processos = [
    "10029886420194014100",
    "50211226520184036100",
    "10122143420204013300",
]

raiz = "pdpj/cpopg"
os.makedirs(raiz, exist_ok=True)

for cnj in tqdm(processos):
    base = pdpj.cpopg(cnj)
    if base.empty:
        continue
    pasta = os.path.join(raiz, cnj)
    os.makedirs(pasta, exist_ok=True)
    base.to_parquet(os.path.join(pasta, "metadata.parquet"), index=False)
    docs = pdpj.download_documents(base, with_text=True, with_binary=False)
    if not docs.empty:
        docs.to_parquet(os.path.join(pasta, "documents.parquet"), index=False)
```

```myst-ansi
100%|██████████| 3/3 [00:26<00:00,  8.73s/it]
```

## Erros comuns

- **`RuntimeError: Autenticacao necessaria`**: chame `pdpj.auth(token)` antes de qualquer endpoint.
- **`ValueError: Token JWT expirado`**: gere um novo token no portal (ele vale algumas horas).
- **HTTP 500 em binários antigos**: nem todo documento tem binário disponível no Codex; o `download_documents` emite um aviso (warning) e segue.
- **HTTP 429**: o raspador já espera cada vez mais entre as novas tentativas (backoff exponencial). Se o erro continuar, aumente `sleep_time` ao criar o raspador (`jus.scraper("pdpj", sleep_time=1.0)`).

## Referência rápida da API pública

| Método                   | Endpoint REST                                        | Saída                 |
|--------------------------|------------------------------------------------------|-----------------------|
| `auth(token)`            | -                                                    | `True` (bool)         |
| `existe(cnj)`            | `GET /processos/{n}/existe`                          | `bool` ou `DataFrame` |
| `cpopg(cnj)`             | `GET /processos/{n}`                                 | `DataFrame`           |
| `documentos(cnj)`        | `GET /processos/{n}/documentos`                      | `DataFrame`           |
| `movimentos(cnj)`        | `GET /processos/{n}/movimentos`                      | `DataFrame`           |
| `partes(cnj)`            | `GET /processos/{n}/partes`                          | `DataFrame`           |
| `pesquisa(**filtros)`    | `GET /processos`                                     | `DataFrame`           |
| `contar(**filtros)`      | `GET /processos:contar`                              | `int`                 |
| `download_documents(df)` | `GET /processos/{n}/documentos/{id}/{texto,binario}` | `DataFrame`           |

Os schemas pydantic, que são a fonte da verdade dos filtros, ficam em `juscraper.aggregators.pdpj.schemas`.
