# TJMS: Tribunal de Justiça de Mato Grosso do Sul

Raspador das buscas de jurisprudência do Tribunal de Justiça de Mato Grosso do Sul, de segundo grau e das turmas recursais (`cjsg`) e de primeiro grau (`cjpg`), dos PDFs das decisões que elas devolvem e da consulta de processos de primeiro grau pelo número (`cpopg`). O tribunal usa o sistema eSAJ. Este notebook mostra as duas buscas, os filtros, o download separado da leitura, o download dos PDFs das sentenças e a consulta de processos.

| Funcionalidade                     | Disponível                    |
|------------------------------------|-------------------------------|
| cjsg                               | Sim                           |
| cjpg                               | Sim                           |
| baixar_acordao / baixar_acordaos   | Sim                           |
| baixar_sentenca / baixar_sentencas | Sim                           |
| cpopg                              | Sim (com o Chrome da máquina) |
| cposg                              | Não                           |

## Busca básica

```ipython3
import juscraper as jus

tjms = jus.scraper('tjms')
```

```ipython3
df = tjms.cjsg('dano moral', paginas=range(1, 3))
print(df.shape)
df.head(3)
```

```myst-ansi
(200, 12)
```

```myst-ansi
Baixando CJSG TJMS: 100%|██████████| 2/2 [00:01<00:00,  1.80s/it]
Processando documentos: 100%|██████████| 2/2 [00:00<00:00, 47.25it/s]
```

## Colunas disponíveis

```ipython3
df.columns.tolist()
```

## Ver uma ementa

```ipython3
print(df['ementa'].iloc[0][:300])
```

```myst-ansi
EMBARGOS DE DECLARAÇÃO EM APELAÇÃO CÍVEL – AÇÃO DE REPARAÇÃO DE DANOS POR ACIDENTE DE VEÍCULO C/C DANOS MORAIS – ERRO MATERIAL NA INDICAÇÃO DO VALOR CUJA MAJORAÇÃO FOI REJEITADA – CORREÇÃO – NATUREZA DO PRONUNCIAMENTO QUANTO AO ANTIGO PROPRIETÁRIO REGISTRAL – IMPROCEDÊNCIA COM RESOLUÇÃO DE MÉRITO –
```

## Filtros

É possível filtrar por data de julgamento, data de publicação, tipo de decisão e outros campos.

```ipython3
df_filtered = tjms.cjsg(
    'direito',
    data_julgamento_inicio='01/01/2024',
    data_julgamento_fim='30/06/2024',
    paginas=1,
)
print(df_filtered.shape)
df_filtered.head(3)
```

```myst-ansi
(100, 12)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 33.05it/s]
```

## Baixar e ler em etapas separadas

Também é possível baixar os arquivos HTML brutos (as páginas do jeito que o site entrega) e lê-los numa etapa separada.

```ipython3
import tempfile, os

tmp = tempfile.mkdtemp()
pasta = tjms.cjsg_download('direito', paginas=1, diretorio=tmp)
print('Downloaded to:', pasta)
print('Files:', os.listdir(pasta))
```

```myst-ansi
Downloaded to: /var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/tmphzdhrg3_/cjsg/20261224105853_q8pu06v5
Files: ['cjsg_00001.html']
```

```ipython3
df_parsed = tjms.cjsg_parse(pasta)
print(df_parsed.shape)
df_parsed.head(3)
```

```myst-ansi
(100, 12)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 27.05it/s]
```

## Decisões de primeiro grau (`cjpg`)

`cjpg()` busca as decisões de primeiro grau (sentenças) do TJMS. Diferente do `cjsg`, aqui `pesquisa` pode ficar vazia, para buscar só por filtros (por exemplo `classe`, `vara`, `data_disponibilizacao_inicio`). O filtro `data_disponibilizacao_*` vale para a data em que a sentença foi disponibilizada, que pode vir dias depois da data em que ela foi dada. Cada linha traz o texto da sentença em `inteiro_teor` e os códigos que `baixar_sentencas` usa para baixar o PDF.

```ipython3
sentencas = tjms.cjpg('dano moral', paginas=1)
print(sentencas.shape)
sentencas.head(3)
```

```myst-ansi
(10, 13)
```

```myst-ansi
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 114.23it/s]
```

## PDFs das sentenças (`baixar_sentencas`)

`baixar_sentencas()` baixa o PDF da sentença de cada linha do `cjpg`, sem login nem captcha (o teste que alguns sites usam para barrar robôs), e acrescenta as colunas `caminho_sentenca` (`None` quando o download falhou) e `motivo_falha`. `baixar_sentenca()` baixa uma sentença só.

```ipython3
pdfs = tjms.baixar_sentencas(sentencas.head(3), diretorio=tmp)
pdfs[['processo', 'caminho_sentenca', 'motivo_falha']]
```

## Processos de primeiro grau (`cpopg`)

`cpopg()` recebe números de processo (CNJ) e devolve um dicionário de tabelas: `basicos` (uma linha por processo), `partes`, `movimentacoes`, `audiencias` e as demais da página do processo. O número que o portal não acha sai com `motivo_falha` igual a `nao_encontrado`.

A busca exige, a cada processo, um token do Google reCAPTCHA v3 (um teste para barrar robôs, sem caixa, que dá uma nota ao navegador). O raspador abre o Chrome da máquina (ou o Chromium, ou o Edge) numa janela com perfil temporário, só para gerar os tokens, e a deixa aberta para as chamadas seguintes, até `tjms.close()` ou o fim do programa; as páginas vêm por pedidos HTTP comuns. Precisa do extra `navegador` (`pip install "juscraper[navegador]"`) e de um computador com tela: não roda no Google Colab. Como a nota do reCAPTCHA cai com a pressa, o raspador pede no máximo um token a cada 3 segundos. Mais detalhes em [Instalação e acesso](../setup.html.md#tjms).

```ipython3
processos = tjms.cpopg(["0823846-34.2022.8.12.0001", "0000001-00.2024.8.12.0001"])
processos["basicos"][["processo", "classe", "assunto", "foro", "orgao_julgador", "motivo_falha"]]
```

```myst-ansi
Baixando processos: 100%|██████████| 2/2 [00:10<00:00,  5.10s/it]
Processando documentos: 100%|██████████| 1/1 [00:00<00:00, 61.35it/s]
/var/folders/rv/jfmtd5hx5kv11464k5s9yjg80000gn/T/ipykernel_24309/3498913382.py:1: UserWarning: TJMSScraper.cpopg: 1 consulta(s) de processo falharam. Falhas: 0000001-00.2024.8.12.0001: nao_encontrado. nao_encontrado: a consulta pública não mostra o número, que pode não existir ou estar em segredo de justiça. Eles saem na tabela basicos, com o motivo em motivo_falha.
  processos = tjms.cpopg(["0823846-34.2022.8.12.0001", "0000001-00.2024.8.12.0001"])
```

```ipython3
processos["movimentacoes"][["data", "movimento"]].head()
```
