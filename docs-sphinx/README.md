# Prova de conceito: documentação em Sphinx

Esta pasta gera, com Sphinx, a referência do `TJSPScraper`, os schemas do
TJSP e o notebook do TJSP, para comparar com o site atual (Quarto e
quartodoc). Ela não substitui nada: `docs/` e o workflow `Docs - Publish`
continuam como estão.

## Gerar o site

```bash
uv venv .venv-sphinx -p 3.11
uv pip install -p .venv-sphinx -e . sphinx furo myst-nb autodoc-pydantic sphinx-copybutton
.venv-sphinx/Scripts/sphinx-build -b html docs-sphinx docs-sphinx/_build/html   # no Linux: .venv-sphinx/bin/
```

As dependências ficam fora do `pyproject.toml` e do `uv.lock` enquanto a
mudança não for decidida.

## O que a configuração faz

- `sphinx.ext.napoleon` lê as docstrings Google como estão. As seções
  próprias do projeto (`Avisos:`, `Aliases deprecados:`) entram por
  `napoleon_custom_sections`, e o título `Examples: Exemplo` é trocado por um
  gancho de 6 linhas no `conf.py`.
- `autodoc_pydantic` documenta os schemas `Input*` com campos, tipos,
  defaults, `extra=forbid` e os validadores de cada campo.
- `myst-nb` publica os notebooks com as saídas gravadas, sem executar.
- `nitpicky = True`: toda referência cruzada que não resolve vira aviso.
  Com `-W`, aviso vira erro, e o build reprova sozinho o que hoje os gates
  `test_docs_*` conferem.

## Resultado do build

O build termina sem erro e com 118 avisos. Todos são referências cruzadas
para objetos que ainda não têm página nesta prova de conceito (as bases do
eSAJ, os mixins, as exceções). Nenhum aviso é de formato de docstring: as
docstrings que o quartodoc lê o napoleon também lê.

## Prints

Os prints em `prints/` comparam o `cjpg` do TJSP no site atual e aqui:

- `quartodoc-tjsp-cjpg.png`: o site publicado.
- `sphinx-tjsp-cjpg.png`: este build.
- `sphinx-schema-InputCJPGTJSP.png`: a página do schema, que hoje não existe.
