# Jus.br: portal da Plataforma Digital do Poder Judiciário

Este notebook mostra como usar o raspador `jusbr` para consultar processos pelo número (`cpopg`) e baixar os documentos dos autos (`download_documents`). O acesso exige um token de acesso (um código temporário que comprova o login), obtido no portal com a conta gov.br, como explicado abaixo.

```ipython3
import juscraper as jus
import json

jusbr = jus.scraper("jusbr")
```

## Autenticação manual pelo gov.br

1. Acesse https://www.jus.br.
2. Faça login com o gov.br.
3. Entre na página [https://portaldeservicos.pdpj.jus.br/consulta](https://portaldeservicos.pdpj.jus.br/consulta) (ou clique no botão “Consultar processo”, que aparece depois do login).
4. Nessa página, abra a aba Network (Rede) das ferramentas do navegador (tecla F12 ou “Inspecionar elemento”).
5. Atualize a página (F5, Ctrl+R ou o botão de atualizar).
6. Entre as requisições que aparecerem, procure a que se chama `token` e clique nela.
7. No painel ao lado, clique em “Resposta”.
8. Selecione e copie o valor do campo `access_token`.

A célula abaixo lê o token da variável de ambiente `JUSBR_ACCESS_TOKEN` ou, se ela não existir, pede que você cole o token.

```ipython3
import os
from getpass import getpass

access_token = os.environ.get("JUSBR_ACCESS_TOKEN")
if access_token is None:
    # input como senha oculta
    access_token = getpass("Digite o token JWT: ")
```

```ipython3

jusbr.auth(token=access_token)
```

## Metadados dos processos

Para baixar uma lista de processos, passe os números a `cpopg`:

```ipython3
processos = ['3005317-12.2025.8.06.0000']

resultados = jusbr.cpopg(processos)

resultados
```

```ipython3
result_list = resultados['detalhes'].iloc[0]

print(json.dumps(result_list['tramitacaoAtual']['grau'], indent=2, ensure_ascii=False))
```

```myst-ansi
{
  "sigla": "G2",
  "nome": "2° Grau",
  "numero": 2
}
```

Para ver o texto dos documentos do processo, use `download_documents`, como mostra a seção abaixo.

## Autos dos processos

`download_documents` recebe a tabela devolvida por `cpopg` e baixa os documentos de cada processo; a coluna `texto` traz o texto de cada documento.

```ipython3
df_docs = jusbr.download_documents(resultados)

print(df_docs.shape)
df_docs.head(3)
```

```myst-ansi
(1, 18)
```

```ipython3
df_docs.head(3)
```

```ipython3
print(df_docs['texto'][0][:200])
```

```myst-ansi
TRIBUNAL DE JUSTIÇA DO ESTADO DE SÃO PAULO
COMARCA de São Vicente
Foro de São Vicente
1ª Vara Criminal
Rua Jacob Emmerich, 1367, Sala 13, Parque Bitarú - CEP 11310-906, Fone: (13) 2102-6454, São Vicen
```

## Lista grande de processos

Se a lista de processos for muito grande, é uma boa prática baixar um processo por vez e salvar os resultados em arquivos, por exemplo no formato parquet (um formato compacto para tabelas).

O script abaixo cria, dentro da pasta atual, a pasta `jusbr/cpopg/`. Nela, para cada processo, cria uma pasta com o número do processo e salva 2 arquivos: um com os metadados do processo e outro com os textos dos documentos. O número do processo é a chave para juntar as duas bases.

```ipython3
import os
import pandas as pd
from tqdm import tqdm

processos = ['15006452620228260536']

resultados = jusbr.cpopg(processos)
```

```ipython3

def download_document(proc_no, jusbr, verbose=True):
    if verbose:
        print(f"Baixando documentos do processo {proc_no}\n")
    
    resultado = jusbr.cpopg([proc_no])
    row = resultado.iloc[0]
    processo = row['processo']
    row_df = pd.DataFrame([row])
    # cria a pasta
    process_path = os.path.join('jusbr/cpopg', processo)
    os.makedirs(process_path, exist_ok=True)
    
    # baixa documentos do processo
    if verbose:
        print(f"Baixando autos do processo {proc_no}\n")
    
    df_docs = jusbr.download_documents(row_df)
    #df_docs = pd.DataFrame()
    # salva documentos
    df_docs.to_parquet(os.path.join(process_path, 'documents.parquet'), index=False)
    # salva metadata
    row_df.to_parquet(os.path.join(process_path, 'metadata.parquet'), index=False)

for proc_no in processos:
    download_document(proc_no, jusbr)
```

```myst-ansi
Baixando documentos do processo 15006452620228260536

Baixando autos do processo 15006452620228260536
```
