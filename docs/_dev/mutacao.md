# Teste de mutação

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Cobertura diz que a linha rodou; o teste de mutação diz se algum teste repara quando ela muda. O `mutmut` altera o código de propósito (troca `<` por `<=`, inverte uma condição, troca um valor, apaga uma chamada) e roda os testes que passam por aquela função. O mutante **morto** (algum teste falhou) mostra comportamento protegido; o **sobrevivente** mostra código que nenhum teste confere de verdade.

A rodada é por área, com os módulos mutados, os testes e os testes deixados de fora em `AREAS`, no `scripts/mutacao.py`; para uma área nova, acrescente uma entrada ali. Da raiz do repositório, em segundo plano e com o log em arquivo:

```bash
uv run --with mutmut==3.9.0 python -u scripts/mutacao.py utils-core run --max-children 2 > mutacao.log 2>&1
uv run --with mutmut==3.9.0 python scripts/mutacao.py utils-core results --all true   # um mutante por linha, com o estado
uv run --with mutmut==3.9.0 python scripts/mutacao.py utils-core sobreviventes > sobreviventes.txt  # linhas trocadas de todos os sobreviventes
uv run --with mutmut==3.9.0 python scripts/mutacao.py utils-core show <nome do mutante>  # diff de um mutante
```

- O mutmut copia `src/`, `tests/` e `docs/` (o script acrescenta `docs/`, que alguns testes leem) para `mutants/` (no `.gitignore`) e roda os testes lá dentro, com `mutants/src` à frente do `sys.path` no lugar do `src/` da instalação editável. A cada `run`, ele recopia os módulos e refaz só os mutantes das funções que mudaram; trocar de área na mesma pasta refaz a coleta de quais testes passam por qual função.
- Com máquina compartilhada, `--max-children 2`; sem a opção, o mutmut abre um processo por núcleo.
- Uma área por vez na máquina: antes de disparar, `ps -Ao command | grep mutacao.py` mostra se outra sessão já roda uma. Na área `esaj` (30/11/2026), com quatro áreas ao mesmo tempo, cada mutante do cjsg levou cerca de 1 minuto e 1086 ficaram sem rodar.
- Para completar uma rodada ou medir o efeito de testes novos, passe ao `run` só os mutantes que interessam, por nome ou por padrão (`'juscraper.courts._esaj.download.x_download_cjsg_pages__mutmut_*'`); o mutmut roda só esses. No zsh, o padrão vai entre aspas, senão o shell tenta expandi-lo e para com "no matches found".
- Antes de confiar no número de uma área nova, conferir a montagem: escolher um mutante morto e um sobrevivente, aplicar cada um à mão no `src/` (a mudança que o `show` mostra; desfazer depois com `git checkout src/`) e rodar o `pytest` da área. Com o morto, a suíte tem de falhar; com o sobrevivente, passar. Se tudo sobrevive ou tudo morre, os testes estão importando o código original. O `mutmut apply` serve para isso, exceto em função com `@overload`: na 3.9.0 ele escreve a função mutada no lugar da primeira assinatura, e a definição original, que vem depois, prevalece.
- Teste que falha com o código reescrito, antes de qualquer mutante, impede a rodada (`failed to collect stats`) e vai para `fora`, com o motivo. Na área `utils-core` foram dois tipos: o que lê o fonte ou lista as funções do pacote ou os métodos das classes (o mutmut acrescenta cópias `x_<função>__mutmut_<n>`, e na área `esaj` foi o `test_endpoint_publico_tem_schema`) e o que confere o arquivo apontado por um aviso (o trampolim é um quadro a mais na pilha, e o `stacklevel` aponta para ele). Os mutantes que só esses testes matariam aparecem como sobreviventes; por isso, o teste que confere o `stacklevel` fica separado do que confere o resto do aviso, e só ele vai para `fora`.
- Código que roda na importação não é conferido contra o mutante: o mutmut importa os testes e o pacote antes de ativar cada mutante, e a classe criada no corpo do módulo de teste passa pelo `__init_subclass__` original. Para o teste de mutação enxergar esse código, a classe é criada dentro do teste (ex.: `test_embrulho_vale_para_a_classe_criada_depois_da_importacao`, em `tests/core/test_saida_tabular.py`).
- O script desliga o escape de não-ASCII nos ids de teste: o pytest guarda o id escapado na marca `parametrize` e, na segunda coleta do mesmo processo, escapa de novo; o mutmut não acha o teste e marca o mutante como `suspicious`. Com o escape desligado, o pytest não monta id a partir de `bytes`: parâmetro `bytes` em `parametrize` precisa de `ids=` explícito.
- O script também troca a trava do `tqdm` por uma de threads: a de multiprocessing é herdada pelos filhos forkados, e um filho que morre com ela na mão trava os seguintes, que saem como `timeout` falso.

- Uma área por vez. Com quatro rodadas ao mesmo tempo (load de 30 a 46), cada mutante do `cjsg` do eSAJ levou cerca de 1 minuto. O mutmut roda primeiro os mutantes rápidos, então o caminho mais usado fica para o fim e pode não caber no prazo; dá para passar os nomes das funções principais ao `run` primeiro.
- Mudar `pytest_add_cli_args` ou `pytest_add_cli_args_test_selection` depois de uma rodada zera todos os resultados (o mutmut guarda uma impressão digital da configuração). Mudar os testes zera os mutantes ligados a eles; para medir o "depois", gravar antes um retrato dos estados e rodar só os sobreviventes-alvo, pelo nome.
- Na triagem, não rodar `show` num laço, que abre um processo por mutante (7 minutos para 606). Ler os `.meta` num processo só, com `SourceFileMutationData` e `mutmut.__main__.get_diff_for_mutant`. No `.meta`, 0 é sobrevivente; 35, -24 e -11 são `suspicious`, `timeout` e `segfault`, não sobreviventes. Para refazer só os `timeout` e `suspicious`, pôr `exit_code` `None` neles e rodar de novo.
- Para conferir um teste novo contra um mutante já gerado, sem nova rodada: copiar o teste para `mutants/tests/<mesmo caminho>` e, de dentro de `mutants/`, rodar `MUTANT_UNDER_TEST=<nome> PYTHONPATH=src <venv>/bin/python -m pytest -x <arquivo>` (falha = morto). Leva segundos.

**Como ler.** Para cada sobrevivente:

1. Comportamento que importa e não tem teste: escrever o teste que o mata, de preferência contra resposta real (sample) e não contra detalhe de implementação. O teste novo tem de falhar com o mutante aplicado e passar sem ele.
2. Mutante equivalente ou irrelevante (texto de log, mensagem cosmética, default que não muda o resultado): só anotar no PR.
3. Código morto revelado pelo mutante: remover.

`no tests` é função que nenhum teste da área executa; `timeout` em geral é laço que o mutante tornou infinito e conta como morto.

**Remover teste.** Só com evidência das duas coisas: o teste não mata nenhum mutante que outro teste não mate, e o comportamento que ele descreve já está coberto por outro teste. Os testes de regra do repositório ficam mesmo assim (paridade docstring/schema, política de lint, complexidade, gates de `tests/schemas`, `_conferencia.py`, contratos de colunas): parecem testar texto, mas são deliberados. Na dúvida, não remova; liste no PR como candidato.

A mutação não roda no CI: é rotina manual, por área, quando uma área ganha muitos testes novos ou antes de uma refatoração. Os tempos medidos por área ficam registrados no PR de cada rodada.
