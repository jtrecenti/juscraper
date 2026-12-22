# Usar com assistentes de IA

Assistentes como o ChatGPT, o Claude e o Gemini ajudam bastante a escrever código de coleta, explicar um erro ou transformar a tabela que você baixou. Esta documentação foi preparada para eles: além das páginas que você está lendo, ela publica versões em texto puro, mais fáceis para uma IA ler.

## Os arquivos para IAs

| Arquivo                                                                | O que tem                                                         | Quando usar                                                                      |
|------------------------------------------------------------------------|-------------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`llms.txt`](https://jtrecenti.github.io/juscraper/llms.txt)           | O índice da documentação: cada página, com um resumo de uma linha | Para a IA saber o que existe e onde procurar                                     |
| [`llms-full.txt`](https://jtrecenti.github.io/juscraper/llms-full.txt) | A documentação inteira num arquivo só, em Markdown                | Para anexar à conversa e a IA responder com base nela                            |
| Versão `.md` de cada página                                            | A página que você está lendo, em Markdown                         | Para mandar só a parte que interessa (troque `.html` por `.html.md` no endereço) |

O formato segue a proposta [llms.txt](https://llmstxt.org/), que várias bibliotecas e empresas de tecnologia adotam.

## No ChatGPT, no Claude ou no Gemini

1. Baixe o [`llms-full.txt`](https://jtrecenti.github.io/juscraper/llms-full.txt) e anexe à conversa. Se o assistente navega na internet, você também pode colar o endereço.
2. Diga o que quer coletar, com o máximo de detalhe: tribunal, tema, período, o que fazer com o resultado.
3. Rode o código que ele sugerir **primeiro em pequena escala** (com `paginas=1` ou `count_only=True`), confira o resultado e só depois rode a coleta inteira.

Um exemplo de pedido, para copiar e adaptar:

```text
Use a documentação do juscraper anexada. Quero coletar os acórdãos do TJSP
sobre "superendividamento" julgados em 2024 e salvar numa planilha do Excel,
com uma aba por mês. Escreva o código em Python, explique cada passo em
linguagem simples e comece testando só a primeira página de resultados.
```

## Em assistentes de código

Se você usa um assistente dentro do editor (como o Claude Code, o Cursor ou o GitHub Copilot), aponte para o índice:

- **llms.txt**: `https://jtrecenti.github.io/juscraper/llms.txt`. Muitos assistentes aceitam esse endereço como fonte de documentação.
- **MCP**: o serviço gratuito [GitMCP](https://gitmcp.io/) transforma o repositório num servidor MCP (o protocolo que os assistentes usam para consultar fontes externas), sem instalar nada. O endereço é `https://gitmcp.io/jtrecenti/juscraper`.
- **O código-fonte**: o assistente também pode ler o próprio pacote instalado. As docstrings (os textos de ajuda de cada método) estão em português e trazem os parâmetros, o retorno e os erros possíveis.

## Cuidados

- **A IA pode inventar.** Às vezes ela sugere um parâmetro que não existe. O juscraper ajuda nisso: um nome de filtro errado levanta `TypeError` na hora, antes de acessar o site, com o nome que ele não conhece (por exemplo, `got unexpected keyword argument(s): 'data_inicial'`). Se aparecer esse erro, mostre a mensagem para a IA e aponte a página [Filtros](filtros.html.md), que lista os nomes certos.
- **Confira os números.** Compare o total da coleta com o que o site do tribunal mostra para a mesma busca (`count_only=True` ajuda). E leia [O que os sistemas dos tribunais fazem sem avisar](condutas-dos-sistemas.html.md): alguns problemas dos dados só aparecem para quem sabe onde olhar.
- **Cuidado com dados pessoais.** As decisões costumam trazer nomes e outros dados pessoais, porque os tribunais nem sempre os tiram antes de publicar. Antes de colar resultados num assistente de IA na nuvem, veja [Dados públicos e uso responsável](uso-responsavel.html.md).
