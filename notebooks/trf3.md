# TRF3: Tribunal Regional Federal da 3ª Região

Consulta processual pública da Justiça Federal da 3ª Região (SP e MS), pela API JSON por trás dos aplicativos de consulta pública do PJe: [pje1g-consultapublica.trf3.jus.br](https://pje1g-consultapublica.trf3.jus.br/) (primeira instância, `cpopg`) e [pje2g-consultapublica.trf3.jus.br](https://pje2g-consultapublica.trf3.jus.br/) (segunda instância, `cposg`). A busca de jurisprudência (`cjsg`) usa outro portal, em [web.trf3.jus.br/jurisprudencia](https://web.trf3.jus.br/jurisprudencia/).

Instale o extra `tls` (`pip install 'juscraper[tls]'`), que envia os pedidos com a impressão digital TLS do Chrome, isto é, abrindo a conexão do jeito que o navegador abre. Sem ele, `cpopg` e `cposg` levantam `ExtraAusenteError`. `cjsg` roda sem ele, mas em 09/12/2026 o Akamai do portal (o serviço que filtra o acesso) deixou sem resposta, até o tempo limite, todos os pedidos feitos com o `requests` comum, mesmo de um IP residencial.

| Funcionalidade   | Disponível   |
|------------------|--------------|
| cpopg            | Sim          |
| cposg            | Sim          |
| cjsg             | Sim          |
| cjpg             | Não          |
| vinculos         | Sim          |

## Consulta de um processo

```ipython3
import juscraper as jus

trf3 = jus.scraper("trf3")
```

```ipython3
df = trf3.cpopg("5003536-21.2025.4.03.6342")
print(df.shape)
df[["id_cnj", "processo", "classe", "data_distribuicao", "orgao_julgador"]]
```

```myst-ansi
(1, 15)
```

```myst-ansi
TRF3 cpopg: 100%|██████████| 1/1 [00:04<00:00,  4.87s/it]
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

As colunas escalares (um valor por célula) vêm primeiro; `polo_ativo`, `polo_passivo`, `outros_interessados`, `movimentacoes` e `documentos` são listas de dicionários. As seções paginadas (as movimentações vêm de 15 em 15) são baixadas inteiras.

## Movimentações

```ipython3
movs = df.iloc[0]["movimentacoes"]
print(f"{len(movs)} events recorded")
for m in movs[:3]:
    print(f"  {m['data']} - {m['descricao']}")
```

```myst-ansi
70 events recorded
  2026-09-24 - Juntada de Petição de recurso inominado
  2026-09-23 - Juntada de Petição de ciência
  2026-09-23 - Expedição de Outros documentos.
```

## Partes

```ipython3
for polo in ["polo_ativo", "polo_passivo"]:
    print(polo)
    for p in df.iloc[0][polo]:
        print(f"  - {p['nome']} ({p['tipo']})")
```

```myst-ansi
polo_ativo
  - CINTIA REGIANE CORREA DOS SANTOS (AUTOR)
  - FERNANDO VANCETTI DA SILVA (ADVOGADO)
  - PAULO LEANDRO FAUSTINO (ADVOGADO)
polo_passivo
  - INSTITUTO NACIONAL DO SEGURO SOCIAL - INSS (REU)
```

## Segunda instância (`cposg`)

`cposg` recebe os mesmos argumentos e devolve as mesmas colunas, consultando o aplicativo da segunda instância. O recurso costuma manter o número CNJ do processo de origem; `orgao_julgador_colegiado` traz a turma.

```ipython3
df_2g = trf3.cposg("5021122-65.2018.4.03.6100")
df_2g[["id_cnj", "processo", "classe", "orgao_julgador", "orgao_julgador_colegiado"]]
```

```myst-ansi
TRF3 cposg: 100%|██████████| 1/1 [00:02<00:00,  2.92s/it]
```

## Processos que o portal público não devolve

Quando um CNJ não aparece na consulta pública (sob sigilo ou simplesmente não encontrado), a linha traz só `id_cnj`, com `motivo_falha` igual a `nao_encontrado`. Uma consulta que falha (erro de rede ou HTTP na busca ou em `/dados` depois das novas tentativas, resposta inesperada, erro do parser) também gera uma linha só com `id_cnj`, mas `motivo_falha` diz o motivo (`timeout`, `conexao`, `retry_esgotado_<status>`, `resposta_inesperada`), e as falhas vêm num único `UserWarning` (um aviso do Python) no fim. Um bloqueio do Akamai interrompe o lote: o CNJ bloqueado e os seguintes voltam como `bloqueio_anti_bot`, sem novos pedidos, com um `BloqueioAntiBotWarning`.

```ipython3
df_missing = trf3.cpopg("00000000020994030000")
df_missing
```

```myst-ansi
TRF3 cpopg: 100%|██████████| 1/1 [00:00<00:00, 17.88it/s]
```

## Download das peças

Com `download_pecas=True`, cada documento listado é salvo em PDF em `<diretorio>/<cnj>/<id>.pdf`, e a coluna `pecas` lista os caminhos. Os documentos que não puderam ser baixados vão para `pecas_falhas`, como `{"id": ..., "motivo_falha": ...}`.

```ipython3
import tempfile
from pathlib import Path

df_pecas = trf3.cpopg("5003536-21.2025.4.03.6342", download_pecas=True, diretorio=tempfile.mkdtemp())
for caminho in df_pecas.iloc[0]["pecas"]:
    print(Path(caminho).parent.name, Path(caminho).stat().st_size, "bytes")
```

```myst-ansi
50035362120254036342 41357 bytes
50035362120254036342 5555 bytes
50035362120254036342 22494 bytes
```

```myst-ansi
TRF3 cpopg: 100%|██████████| 1/1 [00:04<00:00,  4.84s/it]
```

## Download separado da leitura

`cpopg_download` devolve, para cada CNJ, um dicionário com os envelopes JSON brutos de cada rota da API (ou `None` quando o processo não foi encontrado ou a consulta falhou, com as falhas num `UserWarning`); `cpopg_parse` transforma essa lista no DataFrame, sem a coluna `motivo_falha`. Serve para guardar as respostas brutas antes de processá-las.

```ipython3
brutos = trf3.cpopg_download("5003536-21.2025.4.03.6342")
if brutos[0] is None:
    print("download failed (see the warning)")
else:
    print(sorted(brutos[0]))

df_again = trf3.cpopg_parse(brutos, ["50035362120254036342"])
df_again[["id_cnj", "processo", "data_distribuicao"]]
```

```myst-ansi
['busca', 'dados', 'documentos', 'movimentacoes', 'outrosInteressados', 'poloAtivo', 'poloPassivo']
```

```myst-ansi
TRF3 cpopg: 100%|██████████| 1/1 [00:12<00:00, 12.44s/it]
```

## Busca de jurisprudência (`cjsg`)

`cjsg` busca no portal de jurisprudência do TRF3, em [web.trf3.jus.br/jurisprudencia](https://web.trf3.jus.br/jurisprudencia/), um sistema separado do PJe. O argumento `base` escolhe um dos quatro conjuntos de resultados que o portal mantém separados:

| `base`                            | Conteúdo                                                            |
|-----------------------------------|---------------------------------------------------------------------|
| `"acordaos"` (padrão)             | acórdãos do TRF3                                                    |
| `"turmas_recursais"`              | acórdãos das turmas recursais dos juizados especiais federais (JEF) |
| `"monocraticas"`                  | decisões monocráticas (de um só juiz) do TRF3                       |
| `"monocraticas_turmas_recursais"` | decisões monocráticas das turmas recursais                          |

Cada chamada abre uma sessão própria no portal e lê a lista de resultados, que já traz a ementa e o texto completo (`inteiro_teor`) de quase todos os documentos recentes. Em quase todos os acórdãos julgados até 2016, e em parte dos de 2017 a 2023, o portal só manda o parágrafo do resultado: ele sai em `decisao`, `inteiro_teor` fica vazio, e `baixar_acordaos` baixa o documento completo. O custo é de três pedidos fixos (abrir a aba, o POST da busca e o GET do redirecionamento, que é a página 1), mais um por página adicional, com `sleep_time` entre as páginas.

```ipython3
df_cjsg = trf3.cjsg(
    "medicamento",
    paginas=range(1, 3),
    data_julgamento_inicio="2026-01-01",
    data_julgamento_fim="2026-06-30",
)
print(df_cjsg.shape)
df_cjsg[["processo", "classe", "orgao_julgador", "relator", "data_julgamento", "meio_publicacao"]].head()
```

```myst-ansi
(100, 13)
```

```myst-ansi
Baixando CJSG TRF3: 100%|██████████| 2/2 [00:01<00:00,  1.46it/s]
```

### As outras bases

Nas bases monocráticas, `ementa` traz o texto da decisão (não há ementa) e `orgao_julgador` fica vazio; `data_julgamento` é a data da decisão.

Em parte dos acórdãos mais antigos das turmas recursais (`turmas_recursais`), `ementa` vem nula, porque o portal envia um bloco de ementa vazio; `inteiro_teor` ainda traz o texto completo. Na medição, todas as ementas de 2013 e 2014 estavam vazias, e algumas de 2011.

```ipython3
for base in ["turmas_recursais", "monocraticas", "monocraticas_turmas_recursais"]:
    df_base = trf3.cjsg(
        "medicamento",
        base=base,
        paginas=1,
        data_julgamento_inicio="2026-01-01",
        data_julgamento_fim="2026-06-30",
    )
    print(base, df_base.shape, df_base["relator"].iloc[0])
```

```myst-ansi
turmas_recursais (50, 13) Juíza Federal MAIRA FELIPE LOURENCO
monocraticas (50, 13) Desembargadora Federal GISELLE DE AMARO E FRANCA
monocraticas_turmas_recursais (50, 13) Juíza Federal LIN PEI JENG
```

### Filtros

`relator` e `classe` são texto livre, comparado com o índice do portal, e não códigos das listas de opções. Use a grafia das listas do formulário: `relator="NERY JUNIOR"`, `classe="AI - AGRAVO DE INSTRUMENTO"`.

`orgao_julgador` escolhe uma opção da lista de órgãos da aba, pelo rótulo (`"3ª Turma"`, `"11ª Turma Recursal da Seção Judiciária de São Paulo"`) ou pelo nome indexado (`"TERCEIRA TURMA"`, `"11ª TURMA RECURSAL DE SÃO PAULO"`), sem diferenciar maiúsculas de minúsculas nem espaços. O valor da coluna `orgao_julgador` também funciona: como no formulário do portal, `"1a. seção"` vira `"1A"`, e assim `"QUINTA TURMA - 1A. SEÇÃO"` corresponde à opção `QUINTA TURMA - 1a. SEÇÃO`. A busca lê a lista de opções na aba que ela já abre e envia o mesmo par que o navegador envia, o rótulo e o nome indexado da opção. O portal devolve os documentos registrados com qualquer um dos dois (medição com “medicamento”: `"QUINTA TURMA"` encontra 576 documentos, contra 443 só com o rótulo e 133 só com o nome indexado). Um rótulo comum a mais de uma opção, como `"5ª Turma"` na base de acórdãos, levanta `ValueError` com a lista dos nomes indexados que resolvem a dúvida; um texto que não corresponde a nenhuma opção é enviado como está e só encontra o que o portal registra com essa grafia. As bases monocráticas não têm filtro de órgão.

O formulário tem um só par de datas: passe `data_julgamento_*` ou `data_publicacao_*`, não os dois.

```ipython3
df_filtrado = trf3.cjsg(
    "medicamento",
    relator="NERY JUNIOR",
    classe="AI - AGRAVO DE INSTRUMENTO",
    data_publicacao_inicio="2026-01-01",
    data_publicacao_fim="2026-06-30",
    paginas=1,
)
df_filtrado[["processo", "relator", "relator_acordao", "data_publicacao"]]
```
