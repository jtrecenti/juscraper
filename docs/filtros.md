# Filtros

Além do termo de busca, quase toda busca do juscraper aceita **filtros**: datas, classe processual, assunto, relator, órgão julgador e outros. Esta página lista os filtros de cada método, tribunal por tribunal.

Para cada filtro, você vê:

- o **nome**, que é o que você escreve na chamada;
- o **tipo** de valor aceito (texto, número, data, lista);
- o **padrão**, que vale quando você não passa o filtro;
- o **limite**, quando existe;
- uma **descrição** ou exemplo, quando o tipo não basta.

Passe os filtros pelo nome, depois do termo de busca:

```python
import juscraper as jus

tjsp = jus.scraper("tjsp")
resultados = tjsp.cjsg("dano moral", data_julgamento_inicio="01/01/2024", data_julgamento_fim="31/03/2024")
```

As regras que valem para todos os tribunais, como o formato das datas e os filtros pelo nome da opção do formulário, estão nas [convenções da API](api-conventions.md). Os parâmetros principais de cada método, como `pesquisa` (o termo de busca) e `paginas` (quantas páginas de resultado baixar), ficam na [referência](reference/index.md).

:::{tip}
Errou o nome de um filtro? O juscraper avisa na hora, com um `TypeError`, antes de acessar o site. Um valor no formato errado (uma data impossível, por exemplo) levanta `ValidationError`.
:::

No Python, você também consulta os filtros de um método assim: `jus.scraper("tjsp").INPUT_CJSG.model_fields`.

```{include} _gerado/filtros.md
```
