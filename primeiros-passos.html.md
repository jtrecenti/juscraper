# Primeiros passos

Este tutorial leva você do zero até a sua primeira coleta de jurisprudência, salva numa planilha. Não precisa saber programar: basta copiar os comandos, na ordem. Leva uns 15 minutos.

``
```rst
- Um computador com Windows, macOS ou Linux.
- Internet de casa ou do escritório, no Brasil. Vários tribunais bloqueiam acessos de servidores de nuvem e do exterior ([por quê](setup.md#onde-rodar)).

O que você precisa

Um computador com Windows, macOS ou Linux.

Internet de casa ou do escritório, no Brasil. Vários tribunais bloqueiam acessos de servidores de nuvem e do exterior (por quê).
```

## 1. Instale o uv

O [uv](https://docs.astral.sh/uv/) é um programa gratuito que instala o Python e os pacotes de que você precisa, sem complicação. Abra o terminal (no Windows, o **PowerShell**; no macOS, o **Terminal**) e rode o comando do seu sistema:

### Windows

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### macOS e Linux

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Feche e abra o terminal de novo, para ele reconhecer o comando `uv`.

## 2. Crie a pasta da sua pesquisa

Estes comandos criam uma pasta chamada `minha-pesquisa`, com o Python, o juscraper e o Jupyter (o caderno onde você vai escrever o código):

```bash
uv init minha-pesquisa
cd minha-pesquisa
uv add juscraper jupyterlab openpyxl
```

O `openpyxl` é o pacote que salva planilhas do Excel. Se o uv pedir para instalar uma versão do Python, aceite.

## 3. Abra o Jupyter

```bash
uv run jupyter lab
```

O navegador abre o JupyterLab. Clique em **Python 3** em “Notebook” para criar um caderno novo. Cada caixa do caderno é uma **célula**: escreva o código nela e aperte **Shift + Enter** para rodar.

#### TIP
Prefere o VS Code? Ele também abre cadernos do Jupyter. Instale a extensão “Jupyter” e escolha o Python da pasta `minha-pesquisa` (o `.venv` que o uv criou).

## 4. Faça a primeira busca

Cole na primeira célula e rode:

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")
acordaos = tjsp.cjsg("golpe do pix", paginas=1)
acordaos
```

O que cada linha faz:

1. `import juscraper as jus` carrega o juscraper com o apelido `jus`.
2. `jus.scraper("tjsp")` cria o **raspador** do TJSP, o objeto que sabe conversar com o site do tribunal. Para outro tribunal, troque a sigla: `"tjmg"`, `"tjrs"`, `"stf"` e assim por diante ([lista completa](tribunais.html.md)).
3. `tjsp.cjsg(...)` faz a **busca de jurisprudência** (acórdãos) pelo termo “golpe do pix”. `paginas=1` pede só a primeira página de resultados, para o teste ser rápido. Sem esse parâmetro, o juscraper baixa todas as páginas.
4. `acordaos` mostra o resultado.

O resultado é uma **tabela** (no Python, um *DataFrame* do pacote pandas), com uma linha por decisão e colunas como `processo`, `classe_assunto` (com `classe` e `assunto` também em colunas separadas), `relator`, `comarca`, `orgao_julgador`, `data_julgamento` e `ementa`.

## 5. Salve em Excel

```python
acordaos.to_excel("acordaos.xlsx", index=False)
```

O arquivo `acordaos.xlsx` aparece na pasta `minha-pesquisa`. Para CSV, que abre em qualquer programa, use `acordaos.to_csv("acordaos.csv", index=False)`.

## 6. Refine a busca com filtros

A busca do site tem vários campos além do termo. No juscraper, cada campo é um **parâmetro** com nome. A busca abaixo pega os acórdãos sobre golpe do pix julgados no primeiro trimestre de 2024, em todas as páginas:

```python
acordaos = tjsp.cjsg(
    "golpe do pix",
    data_julgamento_inicio="01/01/2024",
    data_julgamento_fim="31/03/2024",
)
len(acordaos)  # quantas decisões vieram
```

Como os campos do formulário do TJSP viram parâmetros:

| No site do TJSP                                   | No juscraper                                                                                           |
|---------------------------------------------------|--------------------------------------------------------------------------------------------------------|
| Pesquisa livre                                    | o primeiro valor, `pesquisa` (aqui, `"golpe do pix"`)                                                  |
| Ementa                                            | `ementa="..."`                                                                                         |
| Número do recurso                                 | `numero_recurso="..."`                                                                                 |
| Data de julgamento (de / até)                     | `data_julgamento_inicio="..."`, `data_julgamento_fim="..."`                                            |
| Classe, assunto, relator, comarca, órgão julgador | `classe=`, `assunto=`, `relator=`, `comarca=`, `orgao_julgador=`                                       |
| Acórdãos ou decisões monocráticas                 | `tipo_decisao="acordao"` ou `"monocratica"`                                                            |
| Segundo grau ou colégio recursal                  | vêm os dois; só o 2º grau com `turmas_recursais=False`, só o colégio recursal com `segundo_grau=False` |

A lista de cada tribunal está na página [Filtros](filtros.html.md).

#### TIP
Quer saber quantos resultados uma busca traz antes de baixar tudo? Passe `count_only=True`: o juscraper devolve só o número.

```python
tjsp.cjsg("golpe do pix", count_only=True)
```

Vale em todo `cjsg` e `cjpg`. Em alguns tribunais o número não é exato, e um aviso diz por quê ([como ler a contagem](api-conventions.html.md#contagem-antes-da-coleta-count-only)).

## 7. Consulte um processo pelo número

Além de buscar decisões por tema, dá para abrir processos pelo número, como na consulta processual do site:

```python
processo = tjsp.cpopg("1000149-71.2024.8.26.0346")
```

O número pode vir com ou sem pontos e traços. Para vários processos, passe uma lista: `tjsp.cpopg(["número 1", "número 2"])`.

## Boas práticas

- **Comece pequeno.** Teste com `paginas=1` ou `count_only=True` antes de uma coleta grande.
- **Tenha paciência.** O juscraper espera um pouco entre um pedido e outro, para não sobrecarregar o site do tribunal. Uma busca com milhares de resultados pode levar horas.
- **Guarde o que baixou.** Salve a tabela assim que a coleta terminar. Para coletas longas, o parâmetro `retomada` grava o progresso numa pasta e continua de onde parou se algo der errado ([como funciona](api-conventions.html.md)).
- **Desconfie dos números.** Os sites dos tribunais às vezes devolvem dados incompletos sem avisar. Leia [O que os sistemas dos tribunais fazem sem avisar](condutas-dos-sistemas.html.md) antes de tirar conclusões.

## Próximos passos

- [O que dá para coletar](o-que-coletar.html.md): os tipos de consulta, com imagens dos sites.
- [Tribunais e agregadores](tribunais.html.md): o que cada tribunal oferece, com um exemplo completo de cada um.
- [Usar com assistentes de IA](para-ias.html.md): peça ajuda a uma IA para montar a sua coleta.
