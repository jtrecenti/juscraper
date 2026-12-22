# Schemas pydantic

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

## Onde ficam os modelos

- `src/juscraper/schemas/cjsg.py`: `SearchBase` para busca textual e `OutputCJSGBase` para o resultado. `SearchBase` herda paginação e não inclui filtros de data, pois nem todo tribunal os suporta.
- `src/juscraper/schemas/mixins.py`: contratos compartilhados de paginação, datas e relatoria. Compor apenas os mixins aplicáveis ao endpoint; filtros não suportados devem ser rejeitados por `extra="forbid"`, e não por `NotImplementedError` no downloader, que `tests/test_notimplemented_so_em_stub.py` só aceita em stub.
- `src/juscraper/schemas/consulta.py` — `CnjInputBase` (`id_cnj: str | list[str]`), `OutputCnjConsultaBase` para os cpopg/cposg que entregam `id_cnj` (TRFs, TJPE, TJMG); o `cpopg` do eSAJ e o `cposg` do TJSP declaram o número com o nome que entregam (`id_processo` em `basicos`, `processo`).
- `src/juscraper/courts/_<familia>/schemas.py`: schemas compartilhados pela família, sujeitos à **Regra de generalização** de `CONTRIBUTING.md` > **Regras de todo PR**.
- `src/juscraper/courts/<xx>/schemas.py` / `aggregators/<yy>/schemas.py` — um arquivo por tribunal/agregador com Input/Output de todos os endpoints.

## Campos comuns entre endpoints da mesma família

Quando dois endpoints da mesma família aceitam os mesmos filtros (`listar`/`contar`, `cjsg`/`cjpg`, eSAJ puro/TJSP), os filtros e os validators que valem para os dois ficam numa base comum, e cada schema concreto declara só o que é dele. A base fica no `schemas.py` do pacote quando os dois endpoints são do mesmo tribunal ou agregador (`_InputFiltrosDataJud`, `_InputFiltrosSTF`, `_InputFiltrosTJTO`), ou em `_<familia>/schemas.py` quando atravessa tribunais (`InputCJSGEsajBase`). Isso aplica a **Regra de generalização**: dois schemas que repetem o bloco já são as 2 ocorrências concretas.

`tests/schemas/test_campos_repetidos.py` cobra a regra; a docstring dele diz o que conta como família, repetição e exceção.

## Registro, paridade e wiring

`tests/schemas/_registro.py` mantém os registros de endpoints: `EXPECTED_COURT_SCHEMAS` e `EXPECTED_AGGREGATOR_SCHEMAS` para os modelos Input, `EXPECTED_COURT_OUTPUT_SCHEMAS` e `EXPECTED_AGGREGATOR_OUTPUT_SCHEMAS` para os Output. Os testes de `tests/schemas/` derivam os casos desses mapas e dos helpers do mesmo módulo, que falham alto quando um raspador não importa ou um schema não resolve. `tests/schemas/test_schema_coverage.py` reprova método público implementado sem entrada e entrada sem método. Os candidatos saem das próprias classes: todo método público do raspador que não vem de `juscraper.core` precisa de entrada, salvo os `<endpoint>_download`/`_parse` e os nomes de `FORA_DO_REGISTRO` (tabelas de códigos, download de documento de uma linha, configuração), cada um com o motivo. A chave é o nome do método, e não a classe que o define: mover o método para um mixin da família não muda o registro. As tabelas de códigos e a configuração vêm da lista única de auxiliares de `scripts/tabela_cobertura.py` (`LISTAS_DE_VALORES` e `CONFIGURACAO`); um `listar_*` novo entra lá, e não aqui. O mesmo arquivo reprova atributo `INPUT_<ENDPOINT>` que diverge do mapa e `Input*`/`Output*` público que não está mapeado nem é base de um mapeado. `tests/schemas/test_output_parity.py` exige Output mapeado para todo endpoint mapeado cujo retorno anotado contém `pd.DataFrame`, e só para eles. No download em lote (`juscraper.core.lote.baixar_em_lote`), o Output declara a coluna do caminho e `motivo_falha` e, quando a entrada é o DataFrame de outro endpoint (`cjsg`, `cjpg`), herda o Output dele; a paridade confere só o que o lote acrescenta, contra o `DownloadEmLote` que o método usa. Métodos stub com `NotImplementedError` ficam fora desse contrato.

`tests/schemas/test_signature_parity.py` compara campos e parâmetros explícitos, descontando só `self` e `diretorio` (infraestrutura). Em métodos com `**kwargs`, verifica se os parâmetros explícitos estão no schema, permitindo filtros adicionais no modelo. Vale também para endpoints que validam pelo atributo `INPUT_<ENDPOINT>`. A presença no registro não comprova wiring: conferir o método e seus contratos de validação.

`tests/schemas/test_signature_types.py` compara a anotação de cada parâmetro explícito com a do campo no schema. A assinatura só difere quando o pipeline converte o valor antes do pydantic: o tipo de entrada vem do próprio campo (`DataConvertida` aceita `date`), e as demais diferenças ficam nas regras por categoria do arquivo (`REGRAS`). Os filtros de `**kwargs` são conferidos em `test_docstring_parity.py`. Ao divergir, usar na assinatura o tipo do schema; regra ou exceção nova só quando o runtime aceita mais do que o schema declara.

O campo que recebe um id ou uma coleção de ids de um lote (a coluna de outro método, em que o id inválido vira linha `entrada_invalida` sem recusar o lote) declara o tipo guardado com `IdsDoLote` (`src/juscraper/schemas/lote.py`) no `Annotated`; no schema com `retomada`, a marca da busca da pasta segue `tests/schemas/test_retomada_identidade.py` (em geral `ImpressaoNaIdentidade` no mesmo `Annotated`). As diferenças entre campos (aceitar um id solto, ler o DataFrame inteiro, normalizar cada id, o texto da recusa) são parâmetros dele, e não `field_validator` próprio. A área está fechada; campo novo de lote está pronto quando:

- Declara o tipo guardado com `IdsDoLote` no `Annotated`, sem `field_validator` próprio, e o schema está em `tests/schemas/_registro.py`.
- Recusa o que se percorre mas não é coleção de ids (`NAO_SAO_COLECAO`: o DataFrame, quando o campo não o lê por `tabela`, o dicionário, `bytes`, `bytearray` e `memoryview`), sem parâmetro para mudar: levanta o `TypeError` da `recusa` ou, com `recusa=None`, `ValidationError`. Confere: `test_campo_do_registro_nao_percorre_o_que_nao_e_colecao`.
- Com `recusa`, passa um `Recusa` com o texto do campo, começando pelo nome do parâmetro, e a coluna de origem; a mensagem (`<texto>, não <tipo>`, mais `; passe só a coluna, como df["<coluna>"]` para o DataFrame e o dicionário) sai do `Recusa.mensagem`, e a dica própria de outros valores vai em `Recusa.dica` (o código solto do TSE aponta `baixar_inteiro_teor()`). Confere: `test_recusa_do_registro_diz_o_campo_o_tipo_e_a_coluna`.
- A assinatura do método anota `IdsDoLote.assinatura`. Confere: a regra `ids_do_lote` de `test_signature_types.py`; `test_canonical_types.py` dispensa o campo do tipo canônico sem exceção por classe.

Os testes acima ficam em `tests/schemas/test_ids_do_lote.py` e percorrem todo campo dos schemas mapeados; o comportamento de cada campo (o que vira `entrada_invalida`, a coluna lida) fica nos testes do tribunal. Limites conhecidos:

- O `numero_processo` do DataJud não é lote neste sentido: o resultado não tem uma linha por número, e o item inválido recusa a chamada inteira (seção **Números de processo nas consultas**). O `id_cnj` das consultas é lote, com o número solto conferido no schema.
- `acordaos` do `baixar_modais` (STM) tem `recusa=None`: lê o DataFrame por `tabela` e levanta `ValidationError`, como a docstring do método promete, sem a dica da coluna. Passar a `TypeError` trocaria o tipo da exceção pública só por uniformidade.

O wiring do schema (conectar o schema ao método) vai em PR separado do PR de contratos, que não muda o runtime; se a issue de contratos deixar o wiring em aberto, abrir um follow-up. Antes de refatorar um tribunal, seus contratos devem passar (`testes.md` > **Convergência com a refatoração #84**).

## Estado-alvo dos testes de schema (área fechada)

Cada teste de `tests/schemas/` tem um papel e uma fonte de verdade. A regra: o que o schema já declara (tipo, marca, `json_schema_input_type`, herança) o teste lê do schema, e não copia numa tabela. Tabela no teste só guarda o que o schema não sabe dizer: um caso de entrada (valor aceito ou recusado), uma política (nome proibido) ou uma exceção com o motivo, e cada uma delas tem um teste que a reprova quando fica sem uso ou sem correspondência no schema (`test_grace_period_exceptions_are_still_needed`, `test_regras_em_uso`, `test_tamanho_pagina_cases_cobre_os_schemas_mapeados`).

**Tipo de data.** A fonte única é o campo: `DataConvertida` declara `json_schema_input_type=str | date | None`, e `docs/_filtros.py::tipo_de_entrada` o lê. `test_signature_types.py` exige que a assinatura do método anote esse tipo (regra `entrada_declarada`), sem lista de nomes, e que todo campo com nome de `DATE_CANONICAL` (os nomes que `normalize_datas` converte) declare `date` na entrada. Data nova com outro nome (`data_juntada_*`) só precisa usar `DataConvertida`. O teste de duas regras para a mesma coisa (`test_date_annotations.py`) saiu.

| Arquivo | O que garante | De onde tira a verdade |
| --- | --- | --- |
| `_filtros_docs.py` | carrega `docs/_filtros.py` (`tipo_de_entrada`) para os testes | o gerador da página de filtros |
| `_registro.py` | mapas Input e Output por endpoint, helpers que falham alto | mapas escritos à mão, reprovados por `test_schema_coverage.py` |
| `test_schema_coverage.py` | todo método público implementado tem Input mapeado, e o contrário | classes dos raspadores (`endpoints_publicos`) |
| `test_output_parity.py` | Output mapeado para todo endpoint que devolve DataFrame; campo do Output aparece no parser | retorno anotado do método, fonte do parser |
| `test_signature_parity.py` | campos do schema e parâmetros explícitos do método coincidem | assinatura do método, `model_fields` |
| `test_signature_types.py` | a anotação do parâmetro é o tipo de entrada do campo; todo parâmetro e campo de `DATE_CANONICAL` aceita `date` | `model_fields`, `tipo_de_entrada`, marcas dos tipos comuns |
| `test_docstring_parity.py` | filtros de `**kwargs` na docstring, com o tipo que o schema aceita | docstring, `tipo_de_entrada` |
| `test_docstring_schemas.py` | estado-alvo das docstrings dos schemas (`docstrings.md`) | docstrings dos schemas |
| `test_canonical_types.py` | campo com nome canônico tem o tipo da base ou do mixin; nome deprecado proibido | bases e mixins; `DEPRECATED_SYNONYMS` é política (nome substituído), e `TYPE_GRACE_PERIOD` guarda cada exceção com o motivo |
| `test_campos_repetidos.py` | schemas da mesma família não repetem filtro nem validator | herança dos schemas |
| `test_schema_contract.py` | todo Input instancia com o payload mínimo e recusa kwarg desconhecido; todo Output guarda coluna extra | `model_fields` de cada schema |
| `test_paginas_acceptance.py` | `paginas` vem só de `PaginasMixin`, com as formas aceitas | herança de `PaginasMixin` |
| `test_cjsg_schemas.py` | defaults, parâmetros aceitos e recusados dos Input do eSAJ e `AutoChunkMixin` | casos de entrada |
| `test_domain_rejection.py` | valor fora do domínio levanta `ValidationError` | casos de entrada; os campos de tamanho de página são conferidos contra o schema |
| `test_id_filtro.py` | coerção de `IdFiltro` e a ligação aos campos | tipo `IdFiltro` e `model_fields` |
| `test_filtro_de_lista_sem_item_vazio.py` | filtro de lista recusa item vazio e vira `None` quando vazio | anotação e marcas (`IdsDoLote`, `NumeroDeProcessoConferido`) |
| `test_ids_do_lote.py` | tipo `IdsDoLote` e todo campo que o usa | marca `IdsDoLote` |
| `test_numeros_de_processo.py` | número de processo vazio ou inválido recusado | `_NOMES` escolhe os campos pelo nome (o nome é o critério da regra), marcas dos tipos |
| `test_lote_entrada_validada.py`, `test_lote_tabela_vazia.py` | download em lote valida a entrada e aceita a tabela vazia | `DownloadEmLote` de cada método |
| `test_download_pecas_no_schema.py` | `diretorio` sem `download_pecas` avisa (ou recusa, em `ESTRITOS`) | herança de `DownloadPecasMixin`; `ESTRITOS` é política |
| `test_diretorio_aceita_path.py` | `diretorio` aceita texto e `Path` | herança de `DiretorioMixin`, assinatura |
| `test_retomada_identidade.py` | campo de lista de schema com `retomada` leva a marca da impressão | `ImpressaoNaIdentidade` no campo; `FILTROS_DE_BUSCA` e `IMPRESSAO_A_MAO` guardam o motivo de cada exceção |
| `test_tipos_embrulhados.py` | os tipos comuns sobrevivem a outro `Annotated` e ao JSON schema | modelos de teste próprios, `schemas/types.py` |
| `test_output_columns.py` | colunas que o parser entrega sobre os samples | samples de `tests/<sigla>/samples/`; as tabelas do arquivo guardam cada exceção com o motivo |

Tipo novo que o método aceita além da anotação: declare no campo (`json_schema_input_type` ou marca do tipo comum), e não numa regra nova de `test_signature_types.py`.

## Nomes e tipos canônicos

As bases e os mixins em `src/juscraper/schemas/` definem os tipos compartilhados. `tests/schemas/test_canonical_types.py::DEPRECATED_SYNONYMS` mapeia os nomes substituídos; `TYPE_GRACE_PERIOD` registra exceções com justificativa. Consultar essas fontes ao criar campos, sem copiar suas listas para documentação.

O Output reflete o shape real do parser e usa `extra="allow"` para campos auxiliares do backend. Renomear chaves brutas para os nomes canônicos antes de construir o DataFrame; não preencher lacunas com valores provisórios. Campos específicos, como texto integral ou datas próprias do tribunal, continuam no schema concreto quando não representam o mesmo conceito de um campo compartilhado.

## Tipos comuns embrulhados

`schemas/types.py` reúne os tipos que mais de um schema usa. Dois deles valem para qualquer campo:

- `InteiroSemBool` recusa `bool` e `numpy.bool_`, que o pydantic converteria em 1. `InteiroPositivo` é um `InteiroSemBool` maior que zero, e `TamanhoPagina` é o mesmo tipo, com o nome do campo de tamanho de página. O limite próprio do endpoint vai no `Field(...)` do campo. O piso é `gt=0` e vem antes da recusa de `bool`: depois dela, o pydantic não o põe no `int` e o JSON schema sai com a chave crua `"ge"`; com `ge=1` no lugar de `gt=0`, o piso sobrescreveria o `ge` do campo (o `ge=5` do ComunicaCNJ), que vai para o mesmo `int`.
- `NoneUsaOPadrao[T]` é para o filtro em que `None` quer dizer "use o padrão": o campo aceita `T` ou `None`, e o `None` vira o `default` do campo, que é obrigatório (sem ele, o `None` levanta `SchemaError`). A página de filtros (`docs/_filtros.py`) e o JSON schema de entrada mostram `T | None`, e o valor validado é sempre `T`. Não escreva à mão um validador que levante `PydanticUseDefault`.

Os dois podem ser embrulhados: `NoneUsaOPadrao[TamanhoPagina]`, ou `Annotated[TamanhoPagina, BeforeValidator(...)]`, com `= Field(...)` no campo. Para isso, os validadores dos tipos de `schemas/types.py` (`_ValidadorComum`, uma subclasse de `BeforeValidator`) e a marca do `NoneUsaOPadrao` têm classe própria. O motivo está no pydantic do 2.9 (o piso do projeto) ao 2.11. Quando o campo tem um `Field()` dentro do `Annotated` (o `gt=0` do `InteiroPositivo`) e outro `= Field(...)` atribuído, a junção dos dois (`FieldInfo.merge_field_infos`) guarda um metadado só de cada classe. Um segundo `BeforeValidator` no campo apagava então a recusa de `bool`, e `True` passava como 1. Da 2.12 em diante, o pydantic guarda todos os metadados, e por isso a falha só aparece na perna do piso no CI. Foi o caso do `tamanho_pagina` do TJDFT no #1185 (run 50717944736).

Validador novo de tipo comum usa `_ValidadorComum`, um por campo: dois deles no mesmo campo cairiam na mesma armadilha. `tests/schemas/test_tipos_embrulhados.py` reprova o `BeforeValidator` comum em `schemas/types.py`, o campo `NoneUsaOPadrao` sem `default` e a restrição crua (`ge`, `gt`, `le`, `lt`) no JSON schema dos schemas registrados, e embrulha os tipos das formas acima, o que reprova no piso se a classe própria sumir. Para conferir no piso sem esperar o CI: `uv run --isolated --python 3.11 --extra dev --with 'pydantic==2.9.2' pytest -p no:asyncio tests/schemas`.

## Colunas entregues

`extra="allow"` deixa passar qualquer coluna, inclusive um sinônimo que o parser gera sem declarar: assim escaparam `relatora` no `cjsg` do eSAJ (#717) e `magistrado` no `cjpg`. `tests/schemas/test_output_columns.py` roda o parser público de cada endpoint de `EXPECTED_*_OUTPUT_SCHEMAS` sobre os samples de `tests/<sigla>/samples/` e confere as colunas efetivamente entregues:

1. Nenhuma coluna tem nome de `DEPRECATED_SYNONYMS`, em todos os endpoints.
2. Toda coluna está declarada no `Output*` do endpoint. Ficam sem esta conferência os endpoints de `SO_NOMES_DEPRECADOS`, que repassam o JSON do backend ou cujo Output cobre só o pivot.
3. Todo campo obrigatório do `Output*` sai em algum sample, em todos os endpoints: nos de `SO_NOMES_DEPRECADOS`, confere o pivot. Até 21/12/2026, o `Output` do `cpopg` do eSAJ e do `cposg` do TJSP declarava `id_cnj`, que nenhum dos dois entrega; o número sai em `id_processo` (tabela `basicos`) e em `processo`.

Quando o teste reprovar:

- Coluna com nome canônico (conteúdo para quem usa o DataFrame): declarar o campo no `Output*`.
- Sinônimo de um nome canônico: renomear no parser, como breaking change no `CHANGELOG.md`. Se a renomeação vier em outro PR, ou se o nome tiver outro sentido naquela saída (como `assuntos`, a lista de assuntos do processo, ao lado do `assunto` em texto), registrar `(tribunal, endpoint, coluna)` em `SINONIMOS_TOLERADOS` com o PR ou o motivo.
- Código interno do backend, ao lado de um nome já declarado: registrar em `AUXILIARES_NAO_DECLARADAS` com o motivo.
- Sample novo que não é página de resultado (formulário, captcha, script, README, erro que o parser levanta de propósito) ou que foi escrito à mão com rótulos inventados: pôr em `Leitura.ignorar` com o motivo. O teste lê todo arquivo da pasta, qualquer que seja a extensão; arquivo que o parser não lê e não está ali reprova o teste.
- Endpoint novo em `EXPECTED_*_OUTPUT_SCHEMAS`: incluir em `LEITURAS` ou, sem sample que o parser leia sozinho, em `SEM_LEITURA` com o motivo.

Exceção cuja coluna sumiu dos samples reprova `test_excecoes_ainda_sao_necessarias`: remover a entrada no PR que faz a correção.

A busca sem resultados traz as colunas da busca com resultados, na mesma ordem, para que `df["processo"]` não levante `KeyError`. Parser de colunas fixas monta o DataFrame com a lista delas (`pd.DataFrame(linhas, columns=_COLUNAS)`); o que monta as colunas pelos rótulos do portal devolve essa lista só quando não há linha; o que repassa as chaves do backend devolve, sem linha, as colunas canônicas que garante (`core.parse_utils.tabela`). `tests/test_contrato_colunas_busca_vazia.py` confere sobre os samples de `LEITURAS`: todo sample lido sem linhas é uma busca vazia. Endpoint sem sample assim vai em `SEM_BUSCA_VAZIA` com o motivo; quando o `*_parse` devolve lista de dicts, `Leitura.parser` aponta a função que monta o DataFrame do método público.

A data que o backend grava no lugar da que falta (01/01/1970, 30/12/1899, 01/01/1900, 01/01/0001) sai vazia, e o `Returns:` do método diz qual é e de onde vem: a regra, a guarda sobre os samples de `LEITURAS` e os marcadores medidos estão em `datas.md` > **Data ausente na saída**.

## Modelos são irmãos de `SearchBase`

Modelos de endpoints diferentes herdam da base apropriada e de mixins, não de outro modelo concreto. Por exemplo, `InputCJSGEsajPuro` e `InputCJSGTJSP` são irmãos porque suas APIs divergem. Para extrair campos compartilhados, aplicar a **Regra de generalização** de `CONTRIBUTING.md` > **Regras de todo PR**.

## `paginas`: contrato único, redeclaração é drift

`PaginasMixin` em `src/juscraper/schemas/mixins.py` declara o campo e seus validadores; `SearchBase` o herda. Schemas concretos herdam esse contrato sem redeclarar `paginas`, evitando divergências de tipo, default e validação. `tests/schemas/test_paginas_acceptance.py` verifica as formas aceitas em todo schema mapeado com `PaginasMixin` e exige que o método exponha `paginas` se e somente se o schema herda o mixin; limitações de runtime devem ser tratadas no contrato do endpoint.

## Tratamento de divergências de nome

- **Output**: divergências são corrigidas no parser via renomeação. Isso é **breaking change** declarado em `CHANGELOG.md`. Output bate o nome canônico após a renomeação.
- **Input**: divergências viram **alias deprecado**, emitindo `DeprecationWarning`. O campo canônico não é removido do Input ao deprecar um alias.

## Pipeline canônico (wiring)

Usar `juscraper.utils.params.apply_input_pipeline_search` como referência para buscas: resolver aliases e validações específicas antes de instanciar o pydantic; construir o payload a partir do modelo validado. Essa ordem preserva os avisos de deprecação e as exceções específicas, em vez de transformá-los em erros genéricos do schema. `raise_on_extra_kwargs` converte a exceção em `TypeError` apenas quando todos os erros são `extra_forbidden`; nos demais casos, o chamador relança o `ValidationError` original. Os contratos de filtros de eSAJ exercitam essa ordem. Para limites de janela e coerção de datas, consultar a implementação do pipeline e a configuração do scraper.

## A validação de entrada fica no schema

O client, o download e os builders de payload recebem o `inp` já validado pelo método público e não conferem a entrada de novo: validação de entrada fica só no schema. Tipo, faixa (`Field(ge=..., le=...)`), domínio (`Literal` ou `field_validator`) e regra entre campos (`model_validator`) vão no modelo, e a recusa sai como `ValidationError`, subclasse de `ValueError`. A recusa que já era `TypeError` continua `TypeError`: o validator `mode="before"` a levanta, e o pydantic não a converte em `ValidationError` (`incluir_corte_idh` do TJPR, `codigos_decisao` do TSE). A exceção pública própria, subclasse de `ValueError`, também fica com o tipo: o validator a levanta, e o `__init__` do modelo a tira do `ValidationError` (`_PesquisaAte120` em `courts/tjsp/schemas.py`, com o `QueryTooLongError` dos 120 caracteres de `pesquisa` do TJSP). O `model_validate` não passa pelo `__init__` e devolve o `ValidationError`, com a exceção em `ctx["error"]`. A mensagem que orienta (o `cjpg` para quem pede `core="pje1g"` no TJES) vai no próprio validator, com `mode="before"` quando precisa vir antes do erro de tipo; entre validadores do mesmo modelo, o que diz o que falta num caso específico vem antes do genérico (no DataJud, `query` sem `tribunal` antes de "informe `tribunal` ou `numero_processo`"). O client só lê os kwargs, monta o `inp` e despacha; o download só leva o valor validado à forma do portal (maiúsculas, código da API, data no formato do backend).

O aviso sobre a entrada segue a mesma regra: a combinação aceita, mas sem efeito, que vira `UserWarning` em vez de erro, sai do validator do schema com `avisar` (que pula os quadros do juscraper e do pydantic e atribui o aviso à linha de quem chamou), e não do client. É o `diretorio` sem `download_pecas=True` de `DownloadPecasMixin`. A mensagem que cita o método público recebe o rótulo pelo `context` da validação (`schema.model_validate(..., context={"metodo": rotulo})`), e sem `context` sai sem o prefixo. O `cpopg` do TJSP sobrescreve o validador, com o mesmo nome, pela recusa (`ValidationError`), porque apaga a pasta em que baixou; `tests/schemas/test_download_pecas_no_schema.py` confere a herança e as duas regras.

Ficam fora do schema, cada um com o motivo:

- **Resposta do portal:** envelope com erro, opção que o formulário não tem, nome fora das opções lidas ou ambíguo entre elas (seção **Filtros pelo nome da opção**), o teto de páginas da paginação (`recusar_alem_do_teto`) e o limite de registros por busca da API do STF. São erros da resposta ou do portal, não da entrada.
- **Argumento que o método não aceita:** `TypeError` de nome desconhecido com dica de onde o argumento vale, como `incluir_corte_idh` em `TJPRScraper.cjsg_download`, `diretorio` em `FalcaoScraper.listar_decisoes` e `recusar_kwargs_sem_efeito`. Segue a regra do kwarg desconhecido.
- **Argumento sem schema:** construtor (`timeout`, `max_captcha_*`, `politica`), setter (`TJSPScraper.set_method`), método de parse (`htmls` e `id_cnj_list` do mesmo tamanho, `incluir_corte_idh` em `TJPRScraper.cjsg_parse`, que chama a mesma função do validator do schema), catálogo sem schema (`tribunal` dos catálogos do TSE, `tree_key` das árvores do eSAJ).
- **Estado do raspador ou do disco:** checkpoint gravado com a busca dividida no Falcão, `retomada` com `diretorio` no Falcão (o `diretorio` é destino do download, fora do schema, como o `session=`).
- **Colunas da tabela dos downloads em lote:** `baixar_em_lote` confere a tabela contra `DownloadEmLote.colunas`, a lista que também identifica as linhas na pasta da retomada. O mesmo schema serve rotas que leem colunas diferentes (`InputBaixarAcordaosEsaj`, de `baixar_acordaos` e `baixar_acordaos_por_processo`), e a lista no schema seria uma segunda cópia.
- **Datas do usuário:** o caminho de `converter_intervalo_usuario` e `validate_intervalo_datas`, inclusive a conferência antes de o auto-chunk do eSAJ dividir a busca (ver **`BACKEND_DATE_FORMAT` é só formato de saída**).

Pendente, ainda fora do estado-alvo:

- **STM:** `_clausula_do_termo`, tratado no PR do campo `tudo` (#702).

Pronto, para cada regra de entrada nova ou movida:

1. A regra está num validator do schema, e nenhum `raise ValueError`, `raise TypeError` ou `avisar` do client ou do download a repete.
2. `tests/<sigla>/test_<endpoint>_schema.py` testa a recusa e a aceitação pelo schema.
3. O contrato do tribunal testa a recusa pelo método público sem rede: `_request_with_retry` trocado por mock e `assert_not_called()`, ou `len(responses.calls) == 0`.
4. A troca de tipo de exceção ou de mensagem visível está no `CHANGELOG.md`, em `[Unreleased]` > **Changed**.

Duas guardas seguram a regra. `tests/test_entrada_validada_no_schema.py` reprova, em `courts/` e `aggregators/`, o `if` que lê `inp.<campo>` (ou um nome atribuído a partir dele, também na função aninhada) e levanta `ValueError` ou `TypeError` ou chama `avisar` (`warnings.warn` direto já é proibido fora de `core/avisos.py`); o valor que volta de uma requisição não conta como derivado do `inp`, e a exceção deliberada fica em `PERMITIDOS`, com o motivo (o aviso sobre a coleta, como a ordem instável do Falcão, e o da pasta de retomada no formato antigo, que é estado do disco). Escapam dela a regra sobre o argumento cru, antes do schema (o `core` do TJES e o `tribunal` do DataJud eram assim), e o ajudante que recebe o campo com outro nome (o `_pasta_das_pecas` de `core/base.py` avisava assim do `diretorio` sem `download_pecas`); a revisão cobre esses casos, e o aviso movido para o schema tem no contrato do método um teste de que sai um aviso só.

`tests/test_download_confia_no_schema.py` reprova o teste que monta o `inp` com `model_construct` (que pula o schema) e espera `TypeError`, `ValueError` ou `ValidationError`: essa recusa o usuário nunca alcança, e o teste mantinha viva a validação duplicada no download (TJMT, até o PR que trouxe esta regra). `model_construct` continua válido para montar payload sem validação ou para provocar erro do portal com outro tipo de exceção; o erro que o download levanta com `ValueError` (teto de páginas, opção ambígua) se testa com o `inp` montado pelo construtor, que valida. Limites das duas guardas estão nas docstrings delas.

## Item vazio e texto em branco nos filtros de lista

O filtro que aceita um valor ou uma lista segue uma convenção só, que `docs/api-conventions.qmd` > **Filtros que aceitam lista** descreve para quem usa a biblioteca. A área está fechada; estado-alvo:

- `None`, `[]` e o texto solto em branco (`""`, `" "`) são "sem filtro" e saem do schema como `None`.
- O item vazio na lista (texto em branco, `None`, `NaN`, `pd.NA`, por `celula_vazia` de `core/celula.py`) levanta `ValidationError` no schema. O download não descarta item vazio (`if nome`, `if id_.strip()`) e confia no `inp`.
- Onde o campo aceita texto separado por vírgula, que o raspador ou o backend parte em itens, o valor vazio entre vírgulas (`"94,,1"`, `",TRT1"`) também é recusado: `IdFiltro` e os filtros do Falcão.
- O id usa `IdFiltro` (`schemas/types.py`), que monta o CSV: os do eSAJ e o `id_orgao_julgador` do PDPJ. O filtro que não é id (nome, sigla, código de domínio próprio) declara `Annotated[<tipo>, SemItemVazio]`, com o `SemItemVazio` por último no `Annotated`: é um `WrapValidator`, que vê o valor cru antes dos outros validadores do campo e confere de novo a lista validada (o pydantic também a monta de `set` e de gerador). Usam-no `NomeOuLista` (TJMG, TJRR `relator`, TJPA `origem` e `tipo`, TJBA `relatores` e DataJud `tipos_movimentacao`; seção **Filtros pelo nome da opção**), TJMT `classe`, STF `classe`, Falcão, TJBA `orgaos` e `classe`, TJRO, TJRR `orgao_julgador` e DataJud `assunto` e `movimentos_codigo`. O `SemItemVazio` não monta CSV: nome pode ter vírgula, e cada raspador a trata do seu jeito (o TJMT a troca por U+FF0C).

Pronto, para cada filtro de lista novo:

1. O campo usa `IdFiltro` (id) ou `SemItemVazio` (o resto), sem `field_validator` próprio para o vazio; o campo que aceita texto com vírgula recusa também o valor vazio entre vírgulas.
2. O download não descarta item vazio nem confere o vazio de novo.
3. `tests/schemas/test_filtro_de_lista_sem_item_vazio.py` passa: percorre todo campo de `Input*` registrado em `tests/schemas/_registro.py` que aceita lista (pela anotação ou pelo `json_schema_input_type` de um `BeforeValidator`), confere que `[""]`, `[<item>, " "]`, `[<item>, None]`, `[<item>, nan]`, `[<item>, pd.NA]` e `{<item>, " "}` levantam `ValidationError`, que `[]` sai `None` (salvo `paginas` e STM `tipos`) e, no campo que aceita texto, que `""` e `" "` saem `None`. Os campos de `IdsDoLote` e de `NumeroDeProcessoConferido` saem sozinhos, pela marca.
4. `tests/<sigla>/test_<endpoint>_schema.py` testa a recusa do item vazio no campo.

Limites conhecidos:

- **Filtro só de texto, sem lista:** o texto em branco segue cada raspador e está fora da guarda. É "sem filtro" no TJRS (códigos), no TJRN (`classe`, `orgao_julgador`, `relator`, `colegiado`, que o download manda como lista de um nome), no TJRO (`classe`), no `relator`, `orgao_julgador` e `tipo_processo` do TJMT, e nos filtros de nome do TJES (`relator`, `orgao_julgador`, `classe`, `assunto`, `jurisdicao` e `comarca`, que saem aparados); nos demais, vai ao portal como veio. Uniformizar pediria tocar todo filtro de texto do repositório, e o efeito de `" "` em cada portal não foi medido.
- **Campo só de lista** (os ids e códigos de `SO_LISTA` em `tests/test_filtros_pelo_nome_gates.py`: TJBA `orgaos` e `classe`, TJRO, TJRR `orgao_julgador` e DataJud `assunto` e `movimentos_codigo`): o `SemItemVazio` não sabe se o campo aceita texto e devolve `None` para o texto solto em branco, que o tipo recusaria; o texto com conteúdo continua recusado pelo tipo.
- **Fora da convenção por desenho:** `paginas` (seleção de páginas, com contrato próprio em `PaginasMixin`) e STM `tipos` do `baixar_modais` (quais modais baixar, em que `None` são os três e `[]` levanta `ValidationError`, porque não pediria modal nenhum) recusam o item vazio pelo tipo (`Literal` ou inteiro), com a mensagem do pydantic, sem `SemItemVazio`.
- **Listas de processos e de ids de lote:** os campos de `IdsDoLote` fazem do item vazio a linha `entrada_invalida`, sem recusar o lote (seção **Registro, paridade e wiring**); o `id_cnj` dos `cpopg`/`cposg` e o `numero_processo` do DataJud seguem a seção **Números de processo nas consultas**.

## Filtros pelo nome da opção

A área são os filtros que recebem o nome de uma opção do formulário do portal ou de um catálogo (o relator, a classe, o órgão, o valor de um catálogo fixo) e mandam ao portal o valor dela (o código, o bean, o nome como o portal o escreve); com eles, o tipo de entrada dos filtros de nomes e a regra de uma data só, do portal que tem um intervalo de datas e um seletor de qual data ele filtra. A área está fechada (20/12/2026); mudança nela confere a lista abaixo.

O levantamento que motivou o fechamento, em 20/12/2026 (`main` em `184047bb`, antes da mudança), por `grep` de `chave_de_comparacao`, `difflib`, `valores_da_lista`, dos campos de lista dos schemas e das comparações de `data_julgamento_*` com `data_publicacao_*` em `courts/` e `aggregators/`:

| Filtro | Opções | Antes | Agora |
| --- | --- | --- | --- |
| TJRR `relator` | as três listas de relatores do formulário (bean) | `valores_da_lista` (`utils/texto.py`); só lista; dois nomes de mesma chave levantavam, salvo o nome exato; o desconhecido listava todos os nomes | `NomeOuLista`; `Opcoes.valores`; os de mesma chave vão juntos |
| TJRR `classe` | "Espécie de Recurso" do formulário | `valores_da_lista(...)[0]` | `Opcoes.valor` (o portal aceita uma) |
| TJMG `orgao_julgador`, `relator`, `classe`, `assunto` | caixas do formulário | `_opcao` e `_codigos` próprios, com `difflib`; o último nível do assunto num índice à parte | `Opcoes.valores`; o último nível do assunto é atalho; o relator sem o sufixo do juiz de direito é apelido |
| TRF3 `orgao_julgador` | dropdown da aba (rótulo e nome indexado) | comparação própria; o texto fora do dropdown ia como veio | `Opcoes.procurar`, com a chave do órgão; o texto fora segue como veio |
| TRF3 `sistema_interamericano` | dropdown da aba | trecho próprio; o desconhecido listava todas as opções com o ID | `Opcoes.valor` com `por_trecho` |
| TJPA `origem`, `tipo` | catálogo fixo (`ORIGENS`, `TIPOS`) | `_valores_do_catalogo` no schema; só lista; o valor sem acento levantava com o valor com acento | `NomeOuLista`; `Opcoes.valores` no schema; o valor sem acento vai como o catálogo o escreve |
| TJPE `relator`, `classe`, `assunto` | listas do formulário (um `GET` por filtro) | `valores_da_lista(...)[0]` | `Opcoes.valor` (a API aceita um) |
| DataJud `tipos_movimentacao` | `TIPOS_MOVIMENTACAO` | igualdade exata no schema; só lista | `NomeOuLista`; `Opcoes.valores` no schema |
| TJBA `relatores` | lista de relatores do GraphQL (`findAllRelatores`, lida antes da busca desde #1181) | só lista; o nome fora do nome exato (minúsculas, acento, trecho) dava 0 resultados sem erro | `NomeOuLista`; `Opcoes.valores` com a lista, lida antes da busca |
| Uma data só: TJRR e TRF3 | | `_um_intervalo_de_datas` (TJRR) e o começo de `_combinacoes_do_formulario` (TRF3), com mensagens diferentes; `_consultar_janela` (`tests/_helpers.py`) descobria a regra pelo `ValidationError` | `UmaDataSoMixin`; o teste de release lê a herança |

Estado-alvo:

1. **Tipo.** O filtro de nomes, ou de valores de um catálogo, que aceita vários declara `NomeOuLista` (`schemas/types.py`): um nome ou uma lista, guardado como `list[str] | None`, com a regra de `SemItemVazio` (seção **Item vazio e texto em branco nos filtros de lista**): `relator="Fulano"` vale `["Fulano"]` em todo tribunal. O filtro que o portal aceita com um valor só fica `str`. Confere: `test_filtro_de_lista_aceita_um_nome_solto` (`tests/test_filtros_pelo_nome_gates.py`), em que o campo de lista com `SemItemVazio` sem texto solto (ids, códigos, valores de domínio) fica em `SO_LISTA`, com o motivo.
2. **Resolvedor.** O nome vai ao valor da opção por `Opcoes` (`utils/opcoes.py`), com uma regra só:
   - casa pela `chave_de_comparacao`: sem acento, sem caixa e com os espaços juntados;
   - o nome ou um apelido da opção (`Opcao.apelidos`) leva todas as opções com a mesma chave (as grafias "Responsabilidade Fiscal" e "Responsabilidade fiscal" do TJMG vão juntas);
   - o atalho (`Opcao.atalhos`, o último nível do caminho do assunto do TJMG) ou o trecho (`por_trecho`, o caso do TRF3) vale quando alcança um nome só; com nomes diferentes, levanta `ValueError` com eles e manda passar o nome inteiro;
   - no filtro de valor único (`Opcoes.valor`), o nome que casa com opções de valores diferentes levanta, salvo quando é exatamente o nome de uma delas; a opção repetida na lista, com o mesmo valor, não é ambígua;
   - no filtro de vários valores (`Opcoes.valores`), a opção alcançada por dois nomes vai uma vez, e os nomes desconhecidos saem todos numa mensagem;
   - o nome desconhecido levanta `ValueError` com os nomes mais parecidos (`SUGESTOES`, pela semelhança com o nome inteiro ou com um trecho dele de tantas palavras quantas as digitadas; nenhum para o nome vazio), e a `dica` do filtro diz o que fazer com o valor fora da lista; com `com_valor`, as mensagens mostram o valor ao lado do nome, quando ele também vale como entrada (o ID do Sistema Interamericano do TRF3, cuja `dica` lista as 12 opções com o ID, como antes).
   Confere: `tests/utils/test_opcoes.py`.
3. **Antes do pedido caro.** As opções são lidas antes de qualquer pedido que custa: no TJMG, o formulário antes do captcha; no TJRR, o formulário antes do AJAX dos relatores; no TJBA, a lista de relatores do GraphQL antes da busca; com catálogo fixo, no schema (TJPA, DataJud). Confere: `test_nome_fora_do_formulario_levanta_antes_do_captcha` (TJMG), `test_classe_desconhecida_levanta_antes_da_busca` e `test_cjsg_relator_unknown_name_raises_value_error` (TJRR), `test_cjsg_filtro_fora_da_lista_levanta_antes_da_busca` (TJPE), `test_relator_fora_da_lista_levanta_antes_da_busca_com_os_parecidos` (TJBA), `test_cjsg_tipo_e_origem_fora_do_catalogo_levantam` (TJPA) e `test_cjsg_sistema_interamericano_nome_sem_opcao_unica_levanta_sem_buscar` (TRF3).
4. **Uma leitura por instância.** A lista com endereço próprio, que não depende da sessão da busca (a de relatores do GraphQL do TJBA, as três do formulário do TJPE), é lida na primeira busca que a usa e guardada na instância do raspador, em `CatalogosLidos` (`utils/opcoes.py`): as buscas seguintes da mesma instância não a pedem de novo. Não há cache global nem em disco, nem validade ou jeito de limpar: para a lista nova, cria-se outro raspador (está na docstring do `cjsg` dos dois e, pela dica que `CatalogosLidos.ler` acrescenta à lista guardada, na mensagem do nome que não está na lista). A leitura que falha, também a da lista que vem sem opção nenhuma, não fica guardada. Confere: `test_lista_de_relatores_e_lida_uma_vez_por_instancia` (TJBA), `test_cjsg_le_cada_lista_do_formulario_uma_vez_por_instancia` (TJPE) e `test_catalogos_lidos_le_cada_lista_uma_vez_e_nao_guarda_a_falha` (`tests/utils/test_opcoes.py`).
5. **Nenhuma leitura na retomada completa.** A lista com endereço próprio é lida antes do primeiro pedido da busca, e não no começo do download (`functools.cache` em volta da conferência, chamado por quem pede a página): o `cjsg` com `retomada` cuja pasta já está completa não pede página nem a lista, e os avisos que a retomada repete continuam saindo. Na coleta nova, a leitura vem antes do primeiro pedido da busca, e o nome fora da lista levanta antes dele (item 3). Confere: `test_retomada_completa_nao_pede_a_lista_de_relatores` (TJBA) e `test_cjsg_retomada_completa_nao_pede_a_lista_do_formulario` (TJPE).
6. **Mensagem única.** `<rótulo>: <filtro> '<nome>' não está <onde> (<n> opções). Os nomes mais parecidos: [...]` e `<rótulo>: <filtro> '<nome>' casa com mais de uma opção <onde>: [...]. Passe o nome inteiro de uma delas, exatamente como está lá.`, montadas só em `Opcoes`.
7. **Relator do TJMG com sufixo** (decisão do Bruno em 20/12/2026). O formulário lista "X" e "X (JD Convocado)" com códigos diferentes; o sufixo `(JD...)` vira apelido: `"X"` leva os dois, e `"X (JD Convocado)"` só o convocado. Confere: `test_relator_sem_o_sufixo_do_jd_leva_tambem_o_convocado`.
8. **Uma data só.** O portal com um intervalo de datas e um seletor de qual data ele filtra herda `UmaDataSoMixin` (`schemas/mixins.py`), que recusa `data_julgamento_*` com `data_publicacao_*` pela `MENSAGEM_UMA_DATA_SO` e dá `por_publicacao` ao download. O teste de release (`_conjuntos_de_datas` em `tests/_helpers.py`) lê a herança e não pede as duas juntas; o `ValidationError` de qualquer conjunto é regressão. Confere: `tests/tjrr/test_cjsg_schema.py` e `tests/trf3/test_cjsg_schema.py`.
9. **Guarda.** `tests/test_filtros_pelo_nome_gates.py` reprova, em `courts/` e `aggregators/`, `difflib` e `chave_de_comparacao` fora de `PERMITIDOS` (os usos que não resolvem nome de opção, pelo escopo, com o motivo), o `if` que lê as duas datas e levanta, e o filtro de lista sem texto solto fora de `SO_LISTA`. As fragilidades estão na docstring dele.

Pronto, para filtro novo pelo nome da opção: as opções vão a `Opcoes` (com `apelidos`, `atalhos`, `chave` ou `por_trecho` quando o portal pede), lidas antes do pedido caro e, quando a lista tem endereço próprio, guardadas em `CatalogosLidos` da instância e lidas só antes do primeiro pedido da busca; o filtro que aceita vários declara `NomeOuLista`; o contrato do tribunal testa o nome desconhecido sem o pedido caro; e o gate passa.

Limites conhecidos:

- **Opções do formulário que abre a sessão** (TJMG, TJRR, TRF3): são lidas de novo em cada busca, com o formulário, e também na retomada completa. O `GET` dele é o primeiro passo da busca e não se poupa: abre a sessão que o captcha valida e dá o `JSESSIONID` (TJMG), o `ViewState` e os ids JSF do `POST` (TJRR, que ainda descarta o `JSESSIONID` antes de cada busca, porque o portal guarda nele a busca anterior) e a sessão da aba que o `POST` usa (TRF3). Guardar as opções pouparia só a leitura do HTML, não o pedido. Na retomada completa, os três abrem a busca antes do laço de páginas (o TJMG, com o captcha e a página 1; o TJRR e o TRF3, com o `POST` da busca), e a pasta completa não os poupa (`retomada.md` > **Limites conhecidos**). Uma marca de pasta concluída, que voltasse da pasta sem chamar o download, foi tentada e descartada (21/12/2026): calaria os avisos que a retomada da divisão repete, do dia cortado no teto e do que ficou fora das listas (`test_retomada_pula_o_dia_subdividido_completo_e_repete_o_aviso_da_lista_cortada`, `tests/utils/test_subdivisao_do_dia.py`). Poupar esses pedidos pede abrir a sessão no primeiro pedido de página, em cada um dos três.
- **eSAJ** (`comarca`, `relator`, `juiz_prolator`): recebem ids, que os `listar_*` dão; não resolvem nome (`esaj.md` > **Filtros de seleção múltipla do formulário**, área fechada).
- **Filtro de texto sem lista de opções** (os do STM, TJRO `classe`, TJMT `relator`): vai ao portal como veio, porque o juscraper não lê lista para comparar; segue o limite **Filtro só de texto, sem lista** da seção **Item vazio e texto em branco nos filtros de lista**.
- **TJPA `relator`, `orgao_julgador_colegiado`, `classe` e `assunto`:** vão como vieram, embora o BFF compare o valor exato (`tjpa.md`) e publique o catálogo deles em `GET /bff/api/decisoes/filtros`. Resolvê-los por `Opcoes` pede um pedido a mais por busca e a medição de como o BFF trata caixa e acento nesses campos e o valor fora do catálogo. A sessão que resolveu o TJBA (#1181) não a fez: a busca respondeu HTTP 400 ("Request execution cancelled") das 19h às 23h30 de 20/12/2026, também ao POST cru sem filtro. O catálogo respondia e mostra o que a migração precisa tratar: relatores por origem, com nomes de mesma chave (`"EVA DO AMARAL COELHO"` e `"EVA DO AMARAL COELHO "`); 210 classes em minúsculas e sem acento, enquanto a faceta da busca as traz com acento (`"198 - apelação cível"`); e exatamente 250 assuntos, o que sugere corte (o assunto fora do catálogo pode trazer decisões e não poderia ser recusado).
- **Siglas e domínios** (DataJud e TSE `tribunal`, TJRS `secao`): comparam sigla ou `Literal`, sem lista de nomes; ficam fora.
- **TRF3 `orgao_julgador` fora do dropdown:** segue como veio, com log `INFO`, e não levanta: o portal filtra pelo texto, e o órgão que não está no dropdown da aba ainda acha documentos (comportamento publicado antes desta área).
- **Opções repetidas com o mesmo nome no filtro de valor único:** `Opcoes.valor` levanta, e o nome exato não desempata. Nenhuma lista do TJPE, do TJRR ou do TRF3 tinha nomes assim em 18/12/2026.

## Números de processo nas consultas

A área está fechada (decisão do Bruno em 19/12/2026: erro no número solto, linha `entrada_invalida` na coleção). A área são os campos com a **lista de processos a consultar**: o `id_cnj` dos `cpopg`/`cposg` (e dos `*_download`) e o `numero_processo` do DataJud. O filtro de busca por número e a coluna de processo de uma tabela de entrada ficam fora (limites, no fim).

O levantamento que motivou o fechamento, em 19/12/2026 (`main` em `1cb1ed25`, antes da mudança), conferido no schema por `model_validate` e na consulta com `responses`, ou pela leitura do código onde indicado. "Inválido" é o texto sem 20 dígitos depois de `clean_cnj` (`"123"`) ou só com letras (`"abc"`).

| Campo (schemas) | O schema confere | Outra conferência | Item vazio (`""`, `" "`) | Número inválido | Tribunal fora |
| --- | --- | --- | --- | --- | --- |
| eSAJ `id_cnj` (`InputCPOPGEsaj` de TJAC, TJAL, TJAM e TJCE, `InputCPOPGTJSP`, `InputCPOSGTJSP`) | nada: `IdsDoLote` guarda a coleção (`_esaj/schemas.py:320`) | o laço, por `cnj_invalido` (`_esaj/falhas_processo.py:46` e `:225`) | linha `entrada_invalida`, sem pedido, também solto (`cpopg("")`) | `entrada_invalida`; com 20 dígitos e letras (`"...0100x"`) passa, porque `clean_cnj` tira as letras | não confere: o portal não acha (`nao_encontrado`) |
| TJMG `id_cnj` (`InputCPOSGTJMG`) | `field_validator`: 17 ou 20 dígitos depois de `clean_cnj` (`tjmg/schemas.py:112`) | nenhuma | `ValidationError`, solto e na lista | `ValidationError`; letras com 17 ou 20 dígitos passam | não confere |
| TRF5 e TJPE `id_cnj` (`InputCpopgTRF`, de `CnjInputBase`, `schemas/consulta.py:22`) | nada | `format_cnj` dentro da consulta (`_trf/base.py:295`), depois do `GET` do formulário que abre a sessão (`_trf/base.py:193`) | linha `resposta_inesperada` (o `ValueError` do `format_cnj` cai em `consultar_processo`, `core/failures.py:576`), com o pedido do formulário se a sessão não estava aberta | como o vazio | não confere: linha sem dado e sem motivo |
| TRF1 e TRF3 `id_cnj` (`InputCpopgTRF1`, `InputCposgTRF1`, `InputCpopgTRF3`, `InputCposgTRF3`) | nada | `format_cnj` na consulta (`_pje_api/base.py:157`) | linha `resposta_inesperada`, sem pedido | como o vazio | não confere |
| TRF6 `id_cnj` (`InputCpopgTRF6`) | nada | `format_cnj` na consulta (`trf6/client.py:147`) | linha `resposta_inesperada`, sem pedido (leitura) | como o vazio | não confere |
| JusBR `id_cnj` (`InputCPOPGJusBR`) | nada | `_consultar_cnj` recusa só o texto sem dígito nenhum (`jusbr/client.py:478`) | linha `status_consulta="CNJ Invalido"` com `motivo_falha` `None`, sem pedido e fora do aviso | vai à API: `"123"` sai `"Nao encontrado na lista inicial"`, como processo inexistente | não confere |
| PDPJ `id_cnj` (`InputCnjPdpj`: `cpopg`, `existe`, `documentos`, `movimentos`, `partes`) | nada | nenhuma: `clean_cnj` e o pedido (`pdpj/client.py:292`) | pedido a `/processos/` (no `existe`, `/processos//existe`), e a linha sai pelo que a API responder; com 404, `nao_encontrado` | pedido; com 404, `nao_encontrado`, como processo ausente | não confere |
| DataJud `numero_processo` (`InputListarProcessosDataJud`, `InputContarProcessosDataJud`) | só "`tribunal` ou `numero_processo`" (`datajud/schemas.py:184`): `""` solto levanta por isso, `" "` passa | sem `tribunal`, `_resolve_cnj_alias` no client (`datajud/client.py:84`) | `UserWarning` "Processo será ignorado" e o item some; se somem todos, tabela vazia sem pedido | como o vazio | sem `tribunal`, `UserWarning` e o item some. Com `tribunal`, nada é conferido: `["", "123"]` vai em `terms.numeroProcesso` e conta 0, e o CNJ de outro tribunal é buscado no índice informado |

Os documentos também divergiam: `docs/api-conventions.qmd` > **Filtros que aceitam lista** prometia que o item inválido das listas de processos "vira a linha `entrada_invalida`", e a seção **Registro, paridade e wiring**, acima, dizia que `CnjInputBase`, PDPJ e DataJud "conferem cada item" e recusam a chamada. O código fazia uma das duas coisas só no eSAJ e no TJMG.

No mesmo schema do DataJud, `_coerce_to_int_list` (`datajud/schemas.py:31`) fazia de `movimentos_codigo=[True]` o código `1`: separava o `bool` no primeiro ramo e o aceitava no `int(x)` do segundo.

Estado-alvo:

- O número válido é texto só com dígitos ASCII e os separadores da máscara (`.`, `-`, `/`, espaço), com 20 dígitos; no TJMG, 17 ou 20 (`DIGITOS_TJMG`). Uma função só decide, para o schema e para os laços: `numero_de_processo_valido` (`utils/cnj.py`).
- O `id_cnj` de toda consulta é `IdCnjDoLote` (`schemas/consulta.py`, herdado de `CnjInputBase`; no PDPJ, declarado; no TJMG, o mesmo `Annotated` com `DIGITOS_TJMG`): `IdsDoLote` (`IDS_CNJ_DO_LOTE`), que aceita um número ou uma coleção (lista, tupla, a coluna de um DataFrame) e guarda a lista, com a célula vazia como `None`, mais `NumeroDeProcessoConferido`, que confere o número solto, e `ImpressaoNaIdentidade`. A assinatura pública anota `str | Iterable[str]`. A identidade da `retomada` não mudou: o texto solto e a lista dele dão a mesma impressão (`utils/pagination/_identidade.py:41`).
- O número solto inválido (vazio, em branco, tamanho errado, letras) levanta `ValidationError` no schema, antes de qualquer pedido; o `existe("123")` do PDPJ não devolve `bool`.
- Na coleção, o item inválido, incluída a célula vazia (`None`, `NaN`, `pd.NA`, `""`), vira a linha `motivo_falha="entrada_invalida"`, sem pedido, entra no `UserWarning` agregado, e os demais seguem; a célula vazia sai `None` na coluna do número, e os schemas de saída (`OutputCnjConsultaBase.id_cnj`, o `id_processo` do `cpopg` do eSAJ, o `processo` do `cposg` do TJSP, do JusBR e do PDPJ) a declaram `str | None`; na `retomada`, o motivo é definitivo (`MOTIVOS_DEFINITIVOS`). O `_validar` de cada consulta tira a máscara só do número válido (`cnj_da_entrada`), e o laço comum confere com `numero_de_processo_valido` no `valido=`, sem pedido nem a espera de `sleep_time`, em todas as consultas (`falhas.md` > **Item recusado sem consulta**); o aviso escreve a célula vazia como `(vazio)`.
- No DataJud, o resultado não tem uma linha por número: `numero_processo` declara `NumeroDeProcessoConferido(na_lista=True)`, que confere os itens depois do tipo (também no conjunto, no `deque` e na `pd.Series` que o `list[str]` aceita), e o número inválido, solto ou na coleção, levanta `ValidationError`; sem `tribunal`, o número cujo segmento e tribunal não têm alias (`alias_do_cnj`, `datajud/mappings.py`) também. O client só agrupa os números pelo alias, sem conferir nem avisar.
- `movimentos_codigo` recusa `bool` (também `numpy.bool_`), como o `list[int]` estrito.

Pronto (e conferido no fechamento):

1. `tests/schemas/test_numeros_de_processo.py` passa: percorre os `Input*` de `tests/schemas/_registro.py`, reprova o campo de número de processo (`id_cnj`, `numero_processo` e semelhantes) que aceita lista sem `NumeroDeProcessoConferido`, confere que o campo sem `IdsDoLote` confere também os itens (`na_lista`) e, em cada um, que `""`, `" "`, `"123"`, `"abc"`, o número com letra e o de dígitos de largura cheia soltos levantam `ValidationError` e que a lista com um deles (ou `None`, `NaN`) passa no campo de lote, com a célula vazia guardada como `None`, e levanta no DataJud em toda coleção que o tipo aceita.
2. `tests/schemas/test_filtro_de_lista_sem_item_vazio.py` deixa os campos de `NumeroDeProcessoConferido` de fora pela marca, como os de `IdsDoLote`, sem lista de exceções.
3. `tests/test_numeros_de_processo_nas_consultas.py` passa: em cada consulta com uma linha por número (TRF1, TRF3, TRF5, TJPE e TRF6; os cinco métodos do PDPJ), a coleção só de inválidos sai em linhas `entrada_invalida`, sem pedido, e o número solto inválido levanta sem pedido, também no eSAJ. O TJMG, o JusBR e o DataJud têm o seu nos testes deles. Os testes falham no código de 19/12/2026.
4. Os contratos de `listar_processos` e `contar_processos` do DataJud com CNJ válido passam sem mudar o corpo da consulta.

Campo novo de número de processo a consultar usa `IdCnjDoLote` (ou o `Annotated` dele com outros tamanhos), e o laço da consulta confere o item com `numero_de_processo_valido`.

Limites conhecidos:

- **Filtro de busca por número** (texto solto, que filtra a busca e não consulta o processo): `numero_processo` do TJPB, TJRN, TJRO, TJRR, TJTO (`cjsg` e `cjpg`), do `cjsg` do TRF3, da `pesquisa` e do `contar` do PDPJ (com `numero_processo_sintetico`) e do ComunicaCNJ; `processo` do TJSC; `id_processo` do `cjpg` do eSAJ. Conferem o número só o TJRR (13 ou 20 dígitos, `tjrr/schemas.py:45`), o TJRO (`tjro/schemas.py:48`) e o ComunicaCNJ (sem dígito conta como ausente); os demais vão ao portal como vieram. Segue o limite **Filtro só de texto, sem lista** da seção anterior: o portal pode aceitar parte do número, e isso não foi medido.
- **Coluna de processo de uma tabela de entrada** (`baixar_acordaos_por_processo`, `download_documents` do PDPJ e do JusBR): segue a regra da célula de `falhas.md`.
- **Tribunal do número nos raspadores de um tribunal só:** o `J.TR` não é conferido, e o número de outro tribunal sai como processo não encontrado. O TJMG aceita o número interno de 17 dígitos, e o efeito de um `J.TR` de outro tribunal em cada portal não foi medido.
- **DataJud com `tribunal`:** o número de outro tribunal é buscado no índice informado, sem aviso; quem passa `tribunal` escolheu o índice.
- **Dígito verificador:** não é conferido; o número com o dígito errado sai como processo não encontrado.

## Número do processo na saída

A área está fechada (21/12/2026). A área é a coluna do número do processo nas tabelas dos `cjsg` e `cjpg` (`processo`; no `cjpg` do eSAJ, `id_processo`), que é a chave de quem cruza a tabela com outras fontes: o número fora do formato CNJ (`0000000-00.0000.0.00.0000`) faz o cruzamento perder a linha, sem erro. O número que se passa às consultas fica na seção **Números de processo nas consultas**.

O levantamento que motivou o fechamento, em 21/12/2026 (`main` em `403c6706`, antes da mudança), leu pelo parser público os samples de todo `cjsg` e `cjpg` de `LEITURAS` (`tests/schemas/test_output_columns.py`); as formas do `legado` do TJES foram medidas também ao vivo (`docs/_dev/tjes.md`):

| Tribunal e endpoint | Linhas fora do CNJ | Forma | Por quê | Agora |
| --- | --- | --- | --- | --- |
| TJRS `cjsg` | 40 de 40 | `50517078820228210001` | o Solr guarda o CNJ só com os dígitos | CNJ, por `format_cnj(..., strict=False)` (#1146) |
| TJES `cjsg`, `legado` | 18 de 25 | `024.08.040308-2 \| 0040308-32.2008.8.08.0024` | o campo junta o número antigo, o CNJ e às vezes outros números | o primeiro CNJ em `processo`; os outros números, como vieram, em `numero_antigo` |
| TJPI `cjsg` | 3 de 55, vazias | `None` | o parser procurava "Processo nº" no texto da decisão; o título de cada resultado traz o CNJ | CNJ do título |
| TJES `cjsg`, `turma_recursal_legado` | 3 | `17320118831275`, `9598820148080545` | número antigo dos Juizados; CNJ com o dígito errado na fonte | como veio (#1147) |
| STM `cjsg` | 29 de 209 | `2008.01.034516-7` | número anterior ao CNJ, sem o CNJ na página | como veio |
| TJDFT `cjsg` | 9 de 53 | `20151010074516APC` | número anterior ao CNJ com a sigla da classe, sem o CNJ no registro | como veio |
| TJMT `cjsg` | 2 de 32 | `396/2007` | Turma Recursal no sistema Proteus, sem o CNJ no registro | como veio |
| TJPR `cjsg` | 2 de 125 | `1196654-2`, `0000000-01.1966.5.4-.2/01` | número anterior ao CNJ; o portal encaixa o antigo com sufixo na máscara do CNJ | como veio |
| TJRN `cjsg` | 20 de 120 | `20120028287` | número do SAJ, anterior ao CNJ, sem o CNJ no registro | como veio |
| TJSC `cjsg` | 15 de 70 | `2012.70.08.910001-0` | Turmas de Recursos, anterior ao CNJ, sem o CNJ na página | como veio |

Os demais (o `cjsg` e o `cjpg` do eSAJ, o `cjpg` do TJES e do TJTO, TJBA, TJMG, TJPA, TJPB, TJPE, TJRJ, TJRO, TJRR, TJTO e TRF3) já entregavam o CNJ em toda linha.

Estado-alvo:

1. **CNJ quando a fonte o traz.** O parser entrega o número no formato CNJ sempre que a fonte traz o CNJ, em qualquer forma: só com os dígitos (`format_cnj(..., strict=False)`), sem os zeros à esquerda (TJES, `_cnj_sem_zeros_a_esquerda`), junto de outros números (TJES, `_processo_do_legado`) ou em outro elemento da página (TJPI, o título). O CNJ é procurado com `CNJ_FORMATADO_RE` (`utils/cnj.py`).
2. **Como veio quando não o traz.** O número anterior ao CNJ sai como a fonte o manda, sem completar nem converter: não há como derivar o CNJ do número antigo. O número que a fonte junta ao CNJ vai para uma coluna à parte (`numero_antigo` no TJES), e não se perde.
3. **Guarda.** `tests/test_processo_no_formato_cnj.py` lê os samples de todo `cjsg` e `cjpg` de `LEITURAS` e reprova o número fora do formato CNJ que não casa com uma forma de `EXCECOES`, registrada por tribunal e endpoint com o motivo; reprova também a exceção cuja forma sumiu dos samples. O número vazio reprova (não há exceção para ele).
4. **Mudança de formato é quebra.** O PR que muda o formato do número na saída registra a entrada **BREAKING** em `[Unreleased]` do `CHANGELOG.md`, com o antes, o depois e como voltar ao valor antigo, e o caso em `docs/condutas-dos-sistemas.qmd` (**O número do processo em formatos diferentes**), quando é comportamento do portal.

Pronto, para `cjsg` ou `cjpg` novo, ou para sample novo: o gate passa sobre os samples dele (o endpoint entra sozinho, por `LEITURAS`); a forma nova fora do CNJ é convertida no parser, se a fonte traz o CNJ, ou entra em `EXCECOES` com o motivo e um exemplo.

Limites conhecidos:

- **Só os samples.** O gate vê as formas que os samples trazem; ao vivo, um tribunal pode entregar decisões antigas com o número anterior ao CNJ que os samples não têm (no TJRS, o número sem os 20 dígitos sai como veio). Os testes ao vivo do TJRS, do TJPI e do `legado` do TJES conferem o formato na página 1 de uma busca.
- **Dígito verificador.** A saída não confere o dígito; só a Turma Recursal do TJES o usa, para decidir se completa os zeros. A conta fica em `courts/tjes/parse.py` (`_digito_verificador_confere`), o único uso no `src/`; `cnj_ficticio` (`tests/fixtures/capture/_esaj_cpopg.py`) e `testes.md` a repetem à mão. Vai para `utils/cnj.py` quando houver o segundo uso no `src/`.
- **O que cabe em `numero_antigo`.** O número anterior ao CNJ sai em `numero_antigo` no TJES, no TJPE e no TJRJ. No TJES, a coluna guarda também os outros números que a fonte junta ao CNJ (um segundo CNJ, "0", "2333"), como vieram.
- **Nome da coluna do número.** No `cjpg` do eSAJ, a coluna é `id_processo` (ao lado do código interno `cd_processo`), e não `processo`.
- **Outros endpoints.** `listar_decisoes` do STF e do Falcão, a `pesquisa` do PDPJ, o Comunica CNJ e as consultas (`cpopg`, `cposg`) também entregam números de processo, fora desta área e sem levantamento.
- **Pasta de `retomada` antiga.** A pasta guarda as tabelas já lidas: as páginas gravadas antes desta mudança continuam com o número no formato antigo (no TJRS, só com os dígitos; no `legado` do TJES, sem `numero_antigo`; no TJPI, vazio). Para ter a coluna num formato só, colete numa pasta nova.

## `session=` fica fora do schema pydantic (decisão #185)

Métodos públicos que aceitam `session: requests.Session | None = None` (caminho de transporte para reuso de cookies/TLS) **não declaram esse parâmetro no schema pydantic**. O parâmetro é detalhe de transporte, não filtro de backend, e a validação `isinstance(session, requests.Session)` fica centralizada em `juscraper.core.http.HTTPScraper._request_with_retry` — que levanta `TypeError` na fronteira quando recebe valor inválido. Tribunais ainda não migrados para `HTTPScraper` chamam essa mesma validação assim que migrarem (Fases 1-4 do refactor #194). Resolve #185.

## `BACKEND_DATE_FORMAT` é só formato de saída

Cada `Input*` declara um `BACKEND_DATE_FORMAT: ClassVar[str]` (default `"%d/%m/%Y"` para eSAJ; tribunais com backend ISO declaram `"%Y-%m-%d"`). Esse formato governa **apenas** o que sai para o backend — o que o pydantic guarda no campo e o que `validate_intervalo_datas` usa para parsear. Na **entrada** (kwargs vindos do usuário), o pipeline aceita as quatro variações de string (`DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD`, `AAAA/MM/DD`) e também `datetime.date` / `datetime.datetime`, e coage para `BACKEND_DATE_FORMAT` antes da validação (refs #173). O autor de schema só precisa escolher o formato de saída e declarar; a tolerância de entrada é gratuita.

A data do usuário segue um caminho só, em `juscraper.utils.params`:

- **Conversão:** `coerce_brazilian_date` (ou `to_br_date`, que a embrulha para `DD/MM/AAAA`) para texto no formato do backend; `ler_data_usuario` quando o raspador precisa de `date` (pós-filtro local, como no TJPB e no TJMT).
- **Validação:** `validate_intervalo_datas`, que confere o formato de cada limite informado, também do limite sozinho, e, com os dois, a ordem e a janela. O valor ilegível levanta `ValueError` antes da requisição, em vez de ir ao backend.
- **Par de datas:** `converter_intervalo_usuario(datas, rotulo, BACKEND_DATE_FORMAT)` converte e confere o par sem completar o limite aberto; o limite ilegível levanta `ValueError` com os formatos aceitos na mensagem. Devolve os limites lidos, `(inicio, fim)` em `date`, para quem divide o intervalo sem reler o texto convertido (STF). Chamam-no o método que não passa por `apply_input_pipeline_search` (ComunicaCNJ, Falcão, STF), e o próprio pipeline (também na busca do eSAJ), os dois antes de completar o limite aberto e só nos pares que o schema declara; o par que o schema não declara sai como `TypeError` de campo desconhecido.
- **Sem reconversão:** depois do pipeline, a data já está no `BACKEND_DATE_FORMAT`, e o cliente a repassa como está; `to_br_date(inp.x)` ou `coerce_brazilian_date(inp.x, ...)` sobre ela não faz nada e esconde de quem lê qual é o formato do portal. Se o portal recebe outro formato, o schema declara esse formato (TJRN com `"%d-%m-%Y"`, TJTO). A exceção é o raspador com divisão por data (`baixar_com_teto` lê os limites em `AAAA-MM-DD`): o schema fica em ISO e o payload converte, como no `build_cjsg_payload` do TJPB.
- **Validador de schema:** o schema que recebe a data direto do usuário, sem o pipeline, a converte num `model_validator(mode="before")` que chama `converter_intervalo_usuario` com o `BACKEND_DATE_FORMAT` dele (DataJud, `data_ajuizamento_*`); o `ValueError` sai como `ValidationError`, subclasse dele.
- **Guarda:** `tests/core/test_datas_usuario.py` reprova, em `courts/` e `aggregators/` (validadores de schema incluídos), `strftime("%d/%m/%Y")` e a reescrita de `AAAA-MM-DD` por fatias, toda leitura de data com `strptime` ou `fromisoformat`, o conversor aplicado a um campo de `inp` (a reconversão) e a função que chama `coerce_brazilian_date` e `validate_intervalo_datas` juntas. A data do usuário é lida por `ler_data_usuario` ou `converter_intervalo_usuario`, e a do portal, por `ler_data_br` (parágrafo abaixo). Ficam em `PERMITIDOS`, com a justificativa, só as leituras que não são da data do usuário: a data ISO de resposta (TRF3, ComunicaCNJ, a agregação do STF) e os limites das janelas que a coleta do STF gravou na pasta (`Janela.da_chave`). As janelas da divisão do STF guardam `date` (na pasta, pela chave `AAAA-MM-DD_AAAA-MM-DD`), e o limite do usuário chega a elas em `date`, devolvido por `converter_intervalo_usuario`.
- **Pronto:** a data nova do usuário entra pelo pipeline ou por `converter_intervalo_usuario`, e um teste de contrato confere que o limite sozinho ilegível levanta sem requisição.
- **Limites conhecidos:** instantes com hora passados pelo usuário (PDPJ, `data_atualizacao_*`) não passam por esse caminho e vão à API como vieram (ver `datas.md`). A guarda só vê a reconversão escrita sobre `inp.<campo>`; um conversor próprio do raspador sobre a data do schema escapa dela.

Na **saída** (datas `DD/MM/AAAA` lidas do portal), a leitura é estrita e passa por `ler_data_br` (valor solto, com `com_hora=True` para aceitar `DD/MM/AAAA HH:MM[:SS]` e descartar a hora), `ler_data_hora_br` (a data com hora, que guarda a hora: a autuação e as movimentações do STM) ou `coerce_br_date_columns` (colunas do DataFrame), de `juscraper.core.parse_utils`: dia e mês com dois dígitos, ano com quatro e data possível. `strptime` ou `pd.to_datetime` com `"%d/%m/%Y"` escrito na chamada, tupla de formatos com ele e `dayfirst=True` fora deles reprovam (o formato passado por constante escapa da guarda, mas segue a mesma regra) em `tests/core/test_datas_br.py`; a coerção da entrada do usuário em `utils/params.py` é a exceção. A trava de documento fora da janela (`data_do_item` em `utils/divisao_por_data.py`) depende dessa leitura.

## Checklist ao adicionar um tribunal novo

1. Criar `courts/<xx>/schemas.py` com Input+Output para cada método **implementado**.
2. Herdar `SearchBase` + mixins aplicáveis; Output herda `OutputCJSGBase` + `OutputRelatoriaMixin`/`OutputDataPublicacaoMixin` conforme o parser entregue. Campos não-herdados do Output são declarados Optional.
3. Se o parser usa nomes divergentes do canônico (`classe_cnj`, `magistrado`, `nr_processo`, ...), renomear no parser antes de commitar — Output fica com o nome canônico.
4. Registrar em `tests/schemas/_registro.py`, em `EXPECTED_COURT_SCHEMAS` **e** `EXPECTED_COURT_OUTPUT_SCHEMAS`, e rodar `pytest tests/schemas/`.
5. Se já refatorado, wirar o schema no método público seguindo o pipeline canônico de `_esaj/base.py`.
