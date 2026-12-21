# Integração

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

## Marker `anti_bot` — bloqueio anti-bot esperado (refs #292)

A consulta pública PJe de TRF3 e TRF5 fica atrás do bot manager Akamai (a do TRF1 ficava até a troca para a API JSON, em novembro de 2026), e a de 2º grau do TRF1 fica atrás do Cloudflare, que responde 403 com o cabeçalho `cf-mitigated: challenge` a cliente sem TLS de navegador. De IPs de datacenter/CI o portal devolve `HTTP 403 Access Denied` (ou o desafio do Cloudflare), que o scraper detecta como `BotChallengeBlockedError` (bloqueio session-wide); o `cpopg` encerra o lote, registra as linhas com `motivo_falha` `bloqueio_anti_bot` e emite `BloqueioAntiBotWarning` (subclasse de `UserWarning`). Isso é **falha ambiental** — depende do IP do cliente, passa de IP residencial — e não regressão de código. O marker `anti_bot` distingue os dois casos sem esconder regressão real.

O `tests/conftest.py` registra dois hooks (`pytest_runtest_makereport`, `wrapper=True`, e `pytest_runtest_setup`, `tryfirst=True`) que, **apenas** para testes marcados `anti_bot`, convertem em `xfail` o `BotChallengeBlockedError` e o `BloqueioAntiBotWarning`, que o `filterwarnings = error` da suíte promove a exceção. O hook reconhece o aviso pela categoria, não pelo texto, que cita só as primeiras falhas. Também converte o `ColetaParcialError` em que toda entrada de `.falhas` é um desses bloqueios: a busca de várias páginas que o WAF do TJRO bloqueia depois da primeira; com uma falha de outro tipo junto, o teste falha. O primeiro bloqueio marca o escopo que carrega `anti_bot` (o módulo em `pytestmark`, ou a classe em `@pytest.mark.anti_bot`), e `pytest_runtest_setup` já dá `xfail` nos testes seguintes desse escopo antes do setup das fixtures — evitando novos pedidos HTTP que estenderiam o bloqueio do WAF. Qualquer outra exceção — parser quebrado, schema rejeitando input antes válido, coluna renomeada — continua falhando vermelho sem bloquear os testes seguintes, e de IP residencial (sem bloqueio) o teste passa normal. Diferente de um `xfail(strict=False)` cego, que só serve a bloqueio *permanente*: o Akamai é *condicional ao IP*, então o teste só vira xfail quando o bloqueio de fato acontece.

Aplicar com `pytestmark = pytest.mark.anti_bot` no topo do arquivo de integração (cobre todos os testes do arquivo, que batem no mesmo backend protegido). Comandos:

```bash
pytest -m "integration and anti_bot"        # IP residencial: cobertura real dos TRFs
pytest -m "integration and not anti_bot"    # CI/datacenter: pula os anti-bot por completo
pytest -m integration                        # roda tudo; bloqueio Akamai vira xfail, regressao real falha
```

O hook é coberto por `tests/test_anti_bot_marker.py` (offline, via `pytester`), que reusa a implementação real e afirma os casos: bloqueio+marker → xfail (também na coleta parcial só com bloqueios); regressão real → fail; bloqueio sem marker → fail; coleta parcial com bloqueio e outra falha → fail.

Teste de integração que passa pelo TLS de navegador (`core/tls_navegador.py`: `cpopg`/`cposg` do TRF3, `cposg` do TRF1, `cjsg` do TRF3) leva também `requer_tls_navegador` (`tests/_helpers.py`), que o pula com o motivo quando o `curl_cffi` não está instalado. Sem ele, o `cpopg`/`cposg` levantam `ExtraAusenteError`, e o `cjsg` do TRF3, que segue com o `requests`, levou ~15 min em timeouts em 09/12/2026, de IP residencial. Para rodá-los: `uv sync --extra dev --extra tls` (o workflow `Integração` já instala o extra).

## Notebooks como sanity check (`pytest --nbmake`)

Os notebooks de exemplo em `docs/notebooks/<tribunal>.ipynb` exercitam o fluxo público de cada raspador (cjsg, cjpg, cpopg, cposg, listar_processos) com chamadas reais ao tribunal. Servem ao mesmo tempo como documentação executável (build do site Quarto) e como **canário de regressão pós-refactor** — pegam quebras visíveis ao usuário (parser quebrado, schema rejeitando input antes válido, coluna renomeada sem migração) que um teste granular pode mascarar. A execução local é o ambiente de referência; compatibilidade com o Google Colab ou outro provedor de notebooks em nuvem não integra os critérios de aceitação do projeto.

Comando padrão (rodar localmente antes de release ou após refactor amplo):

```bash
pytest --nbmake docs/notebooks/ \
  --ignore=docs/notebooks/jusbr.ipynb \
  --ignore=docs/notebooks/pdpj.ipynb \
  --ignore=docs/notebooks/tjmg.ipynb \
  --nbmake-timeout=300 \
  --timeout=0 \
  -n auto
```

Notas:

- **Não rodar em `pre-commit`.** São dezenas de notebooks contra rede real (~10-30 min com `pytest-xdist`). Rodam localmente, como os testes de integração (ver **Integração local**).
- Falhas de conexão no Google Colab ou em outro ambiente de nuvem devem ser reproduzidas localmente antes de motivar mudanças em timeout, retry ou no scraper. Um `ConnectTimeout` sem resposta HTTP pode indicar bloqueio de IP compartilhado ou problema de rota; isoladamente, não demonstra regressão do `juscraper` nem bloqueio intencional pelo tribunal.
- `jusbr.ipynb` e `pdpj.ipynb` são excluídos porque dependem de credencial do gov.br (`JUSBR_ACCESS_TOKEN` e `PDPJ_TOKEN`); `tjmg.ipynb` depende do extra `[captcha]` instalado (`txtcaptcha`). Os três rodam sob demanda quando as condições estão presentes. O workflow `Integração`, no disparo manual, instala o extra `[captcha]` e roda o `tjmg.ipynb`.
- O extra `[captcha]` não instala no Python 3.15: o `txtcaptcha` depende do `torch`, que ainda não publica wheel para essa versão. Para rodar o TJMG ou o TRF6 localmente, recriar o `.venv` com o 3.14: `uv sync --python 3.14 --extra dev --extra docs --extra captcha`. Para voltar ao 3.15, `uv sync --python 3.15 --extra dev`. O workflow `Integração` fixa a própria versão do Python e não é afetado.
- Falha 5xx em um único notebook normalmente é instabilidade do tribunal — re-rodar o notebook isolado antes de reportar regressão (`pytest --nbmake docs/notebooks/<tribunal>.ipynb`).
- No DataJud, o mesmo vale para `ColetaParcialError` com HTTP 429 (`es_rejected_execution_exception`), timeout ou resposta parcial de shards: é a fila de busca do cluster cheia. Em 15/11/2026, a busca de um único CNJ levou de 30 a 60 s, o índice do TJSP respondeu 429 e o do TJRJ contou 1 processo e devolveu a página vazia, com um shard rejeitado.
- Os notebooks ficam no repositório **com os outputs gravados**: são a documentação que o site Quarto mostra, e um notebook sem output mostra só o código. Quando o resultado real divergir do output gravado (ex.: coluna nova ou renomeada, ementa em formato diferente), reexecutar o notebook localmente, de IP residencial (ver **Integração local**), e fazer commit com os outputs novos. Antes do commit, tirar o ruído da execução com `scripts/limpar_notebooks.py`:

  ```bash
  uv sync --extra dev --extra docs
  uv run jupyter nbconvert --to notebook --execute --inplace docs/notebooks/<tribunal>.ipynb
  uv run python scripts/limpar_notebooks.py docs/notebooks/<tribunal>.ipynb
  ```

  O script tira os carimbos de horário das células e as atualizações intermediárias das barras do tqdm; o resto do notebook fica como está. Detalhes e a opção `--check` estão na docstring do script. O hook `limpar-notebooks` do pre-commit roda o script no notebook do commit, e o teste `test_notebooks_de_docs_sem_ruido_de_execucao`, de `tests/test_limpar_notebooks.py`, reprova no CI o notebook de `docs/notebooks/` que entrou sem a limpeza.
- Se o portal bloquear a reexecução e a mudança for só de nome (ex.: coluna renomeada), é aceitável editar o nome nos outputs gravados sem reexecutar, desde que a descrição do PR diga que o notebook não foi reexecutado, como no #719. Mudança de conteúdo (linhas, valores, formato da ementa) exige reexecução.

## Integração local

Os testes marcados `integration` e os notebooks rodam localmente, de IP residencial no Brasil, que é o ambiente de referência. Os tribunais bloqueiam com frequência os IPs dos runners do GitHub: a conexão não se completa, a leitura não termina, o portal devolve uma página de desafio no lugar do JSON ou responde HTTP 403. No #519, por exemplo, os testes do TJMT deram `ConnectTimeout` no runner e passaram localmente. Por isso o workflow `Integração` não roda sozinho em PR nem por agendamento (ver **Workflow `Integração` (disparo manual)**), e a conferência de rotina é local.

Ao mexer num tribunal ou agregador, rodar antes do PR os testes de integração, o notebook e o teste `release` dele:

```bash
uv sync --extra dev --extra docs --extra navegador --extra tls  # TJMG e TRF6: ver a nota do extra [captcha] em Notebooks; tls: TRF3 e cposg do TRF1
uv run playwright install chromium               # Chromium do extra navegador (WAF do STF e do TJPE)
uv run pytest tests/<nome> -m integration
uv run pytest --nbmake docs/notebooks/<nome>.ipynb --nbmake-timeout=300 --timeout=0
uv run pytest tests/test_release_date_filter.py -m release -k <nome>
```

`<nome>` é o diretório do tribunal em `tests/`. Uma mudança no código de uma família (`_esaj`, `_trf`, `_pdpj_sso`) vale para todo tribunal que a importa, direta ou indiretamente (por outra família). Um módulo de `core/` ou de `utils/` vale para os tribunais que o importam, pelas famílias também, enquanto eles forem no máximo metade dos tribunais; acima disso (`core/http.py`), a verificação é a execução completa do workflow `Integração`. O subcomando `alvo-pr` do script do relatório lista os tribunais que os commits de uma branch tocam (o que ainda não foi commitado fica de fora):

```bash
git fetch origin
uv run python scripts/integration_report.py alvo-pr --base-ref origin/main   # na raiz do repositório
```

No TJTO, esperar 15 minutos entre um comando e o seguinte. O AWS WAF do portal desafia quem volta a buscar logo depois de uma sequência de buscas: de IP residencial, em 16/11/2026, os três comandos passaram com 600 s e com 900 s entre eles, e com 300 s o primeiro POST do comando seguinte já recebeu o desafio (`BotChallengeBlockedError`). Os 900 s deixam folga sobre o menor valor que passou; de IP de datacenter o cooldown não foi medido. O workflow `Integração` faz a mesma espera (`PAUSA_TJTO`) antes dos notebooks e antes do teste `release` quando o TJTO está no alvo. O desafio vem depois de 6 ou 7 requisições (buscas ou GETs de ementa) em uns 10 minutos: em 27/11/2026, de IP residencial, com 90 s entre as buscas a 7ª recebeu o desafio, e com 120 s duas sequências de 14 buscas passaram. Por isso o script de captura (`tests/fixtures/capture/tjto.py`) espera 120 s entre uma requisição e a seguinte (`--pausa`).

Antes de rodar vários tribunais, sondar cada portal com `curl -s -o /dev/null -w "%{http_code}" -m 15 <url>` e rodar só os que respondem, um tribunal por comando e em segundo plano. Com o portal fora do ar, cada teste espera o timeout em todas as tentativas: em 26/11/2026, com o TRF3 fora, uma rodada de 9 tribunais levou 12m45s. Exceções à sonda:

- TRF3: o Akamai só responde a TLS de navegador, e o `curl` comum dá `HTTP/2 INTERNAL_ERROR` (código 000) mesmo com o portal no ar. O `cpopg` exige o extra `tls`; sem ele, `tests/trf3/test_cpopg_integration.py` falha na hora com `ExtraAusenteError`, de propósito. O `cjsg` usa o `curl_cffi` quando ele está instalado; sem ele, a integração do `cjsg` não falha na hora, e cada teste estoura em `ReadTimeout` depois de 60 s (em 02/12/2026, os 7 testes levaram 14 min para falhar; com o extra, 35 s para passar). Para não mexer no ambiente: `uv run --with curl_cffi pytest -m integration tests/trf3`.
- TRF1 `cposg`: o 2º grau (`pje2g-consultapublica.trf1.jus.br`) fica atrás do Cloudflare, que responde ao `curl` comum com 403 e o desafio `cf-mitigated: challenge` mesmo com o portal no ar. Como no TRF3, o `cposg` exige o extra `tls` (sem ele, `ExtraAusenteError`; `uv run --with curl_cffi pytest -m integration tests/trf1/test_cposg_integration.py`). O 1º grau responde ao `curl` comum.
- TJTO: o `curl` na raiz devolve 403 mesmo sem bloqueio. Disparar a integração em segundo plano logo que os testes offline passarem e fazer a revisão enquanto ela roda; se vier `BotChallengeBlockedError`, a espera de 15 minutos fica sobreposta a outro trabalho.
- TJRO: o firewall bloqueia o IP por 4 a 5 minutos depois de cerca de 30 pedidos em um minuto (18/12/2026), também no navegador. Sondagem ao vivo com poucos pedidos, e cada um com os cabeçalhos de `CJSG_HEADERS` (`tjro/download.py`), que o raspador põe na sessão: sem User-Agent de navegador, todo pedido recebe a página de bloqueio. Depois de um bloqueio, o limite cai e fica baixo por horas: 6 pedidos bastaram para bloquear de novo, tanto logo depois do desbloqueio quanto após 15 minutos parado, e em 18/12/2026 o 6º pedido com 3 s de pausa foi bloqueado 4 h depois do bloqueio anterior. Nenhum ritmo sustentável foi medido: o `sleep_time` padrão segue em 1 s. Com 10 s de pausa, 5 h depois desse bloqueio, o 2º pedido ficou quase 6 minutos sem resposta e terminou em `ReadTimeout` (o `timeout` do perfil valia por leitura, não para o pedido inteiro; desde o PR do prazo total, o pedido inteiro tem até 150 s com `timeout=30`, `falhas.md` > **Prazo total do pedido**); não se sabe se foi o firewall ou a rede. Não sondar durante o bloqueio, e deixar horas entre as medições. O desafio em JavaScript do F5 (`DesafioF5Error`) veio em 16/12/2026 ao pedido só com User-Agent de navegador; em 18/12/2026, o mesmo pedido recebeu o JSON. A integração (14 pedidos, com os testes de filtro) passa de um IP parado havia horas; depois de um bloqueio, esperar horas antes de rodá-la. Em 19/12/2026, depois de 15 h parado, o IP foi bloqueado no 38º pedido de cerca de 20 minutos, a maioria com 6 a 8 s de pausa. Às 20h do mesmo dia, 5 h depois desse bloqueio e 3,5 h depois de outros 4 pedidos, a integração foi bloqueada no 10º ou 11º pedido, todos feitos em cerca de 6 s; o marker `anti_bot` pulou os testes seguintes sem novo pedido. Para rodar só os testes pendentes, usar `-k`. Ela leva o marker `anti_bot` e por isso, como a do Falcão, fica fora do workflow `Integração` também na execução dirigida.
- Falcão: o IP é bloqueado por horas depois de poucas chamadas, e o perfil `listagem` retenta. Sondar com `jus.scraper("falcao", politica={"listagem": {"max_retries": 1, "timeout": 20}})` ou com `curl -m 20` no `SEARCH_URL` de `falcao/download.py`. O HTTP 400 com `Request execution cancelled` no corpo é falha passageira do backend, que o raspador repete até 20 vezes por página, fora do `max_retries` do perfil, e não recusa da busca (`falcao.md` > **HTTP 400 passageiro do Falcão**); para um pedido só, sondar com `curl`.

Medição ao vivo demorada roda em segundo plano desde o início, com `python -u` e a saída num arquivo, sem `| tail`, que segura a saída até o fim. Em 29/11/2026, uma requisição ao STM levou cerca de 3 minutos, mesmo com `rows=1`, e o DataJud recusou buscas por mais de 40 minutos (`es_rejected_execution_exception`, 429).

Código comum, como `core/` e `utils/`, não aponta tribunal; nesse caso, e antes de versão ou depois de refatoração ampla, rodar a execução completa: `uv run pytest tests -m "integration and not release"` e os notebooks pelo comando de **Notebooks como sanity check**.

De IP residencial os testes `anti_bot` também passam, então `-m integration` os inclui; um bloqueio Akamai ainda vira `xfail` (ver **Marker `anti_bot`**). Uma falha que já existia na `main` aparece também na branch: para saber se a quebra veio da mudança, rodar o mesmo comando na `main` e comparar. Rodar as duas ao mesmo tempo, uma vez cada (dois comandos em segundo plano, cada um na sua worktree), e não em sequência: com o Akamai do TRF3 segurando as requisições, cada rodada do `cpopg` leva minutos em timeouts e novas tentativas, e o resultado varia entre rodadas (em 01/12/2026, três rodadas seguidas da branch e da `main` levaram 15 min e deram `xfail` e `timeout` alternados nos dois lados).

## Workflow `Integração` (disparo manual)

O workflow `Integração` (`.github/workflows/integration.yml`) só roda por disparo manual. Sem `tribunal`, roda os testes marcados `integration`, sem os `anti_bot` e sem os `release`, e em seguida os notebooks de `docs/notebooks/`, exceto os que exigem credencial do gov.br. Os extras instalados e a lista de notebooks excluídos estão no próprio arquivo.

```bash
gh workflow run integration.yml --ref <branch> -f tribunal=tjsp
```

O valor de `tribunal` é o nome do diretório em `tests/`, ou vários separados por espaço. Com `tribunal`, a execução dirigida roda também o teste `release` dos tribunais escolhidos e fica vermelha quando um teste falha. Na execução completa, teste que falha não derruba o workflow, porque tribunal fora do ar é esperado; o workflow fica vermelho quando algo além de um teste quebra: o pytest sai com código 2 ou maior (erro de coleta, interrupção, nada coletado), um passo estoura o tempo, a instalação falha, o `tribunal` não existe ou uma chamada ao `gh` falha.

Os tribunais que falharam no runner numa medição comparada com IP residencial estão na variável `FORA_DO_CI` do workflow, e a execução completa ignora os testes e os notebooks deles. A execução dirigida ignora a lista. Como os IPs dos runners mudam a cada execução, um tribunal fora da lista também pode falhar só no runner; antes de tratar a falha como regressão, reproduzi-la localmente.

A execução completa disparada da `main` com `-f atualizar_issue=true` reescreve uma única issue, com a label `tribunal-quebrado`. Editar o corpo não notifica ninguém. O workflow comenta na issue, e portanto notifica, só quando a lista de testes que falham muda de uma execução para a outra. Essa lista fica gravada num comentário HTML no fim do corpo, e é contra ela que a execução seguinte compara; por isso o corpo não deve ser editado à mão. Quando o job dos testes não termina bem, a issue não é tocada, porque o retrato daquela execução está incompleto. A issue só muda nesse disparo: a data no corpo diz qual execução ela retrata, e uma falha ali pode já ter sido corrigida. As outras execuções deixam o resultado só no resumo da execução. A montagem do corpo e a comparação ficam em `scripts/integration_report.py`, coberto por `tests/integration_report/`.

## Estado-alvo da integração e definição de pronto

O estado-alvo é todo endpoint público com teste ao vivo. Endpoint público é o método que a tabela de cobertura lista para um raspador registrado em `jus.scraper()` (`scripts/tabela_cobertura.py`): método de consulta, sem os auxiliares (`auth`, `set_*`, `listar_classes` e os outros catálogos de filtros), sem as etapas `*_download`/`*_parse` e sem stub. A área está pronta quando:

- cada endpoint público é chamado por um teste `integration` em `tests/<nome>/`, com poucas requisições: uma página, filtro estreito e `paginas` explícito, como em `tests/comunica_cnj/test_listar_comunicacoes_integration.py`;
- o endpoint sem teste ao vivo está em `SEM_INTEGRACAO`, em `tests/test_integracao_por_endpoint.py`, com o motivo; a chave vale para um método (`"tjto.cjsg_ementa"`) ou para o raspador inteiro (`"jusbr"`);
- `tests/test_integracao_por_endpoint.py` passa. Ele roda na suíte offline e reprova o endpoint novo sem teste ao vivo e fora da lista, e também a exceção de endpoint que saiu ou que ganhou teste ao vivo.

O teste ao vivo conta quando chama o método por atributo (`scraper.cjsg(...)`) num teste marcado `integration` (no teste, na classe ou no `pytestmark` do módulo), numa fixture ou função auxiliar do diretório que esse teste usa, numa função de módulo dos módulos auxiliares da raiz de `tests/` (`tests/_*.py`) que o teste importa pelo nome, como `conferir_relator_do_cjpg`, ou numa classe-base desses módulos, como `CJSGComum`, que enxerga as funções do próprio módulo, como `conferir_lista_de_comarcas`. Conta também a função chamada por `self.f(...)`, e o que a chamada passa à função vale dentro dela: o método ligado (`partial(scraper.cjsg, ...)`) conta quando ela o chama, e o nome do filtro em texto (`conferir_filtro_de_lista(..., "relator", ...)`, que ela usa em `**{filtro: ...}`) e o `**filtros` que ela repassa contam como filtros passados. A guarda lê a árvore sintática: não contam o nome numa docstring, a referência sem chamada, o teste offline e o teste desligado por `xfail` ou `skip`, que roda sem dar sinal de regressão; o endpoint cujo único teste ao vivo está desligado entra em `SEM_INTEGRACAO`. As etapas (`cjsg_download` + `cjsg_parse`) não contam pelo método público, que tem validação e embrulho próprios, e o método de uma linha e o de lote (`baixar_acordao` e `baixar_acordaos`) contam separados.

Falha externa aparece como falha. A sobrecarga do DataJud (HTTP 429 com `es_rejected_execution_exception`, timeout ou shards rejeitados) reprova `tests/datajud/test_datajud_integration.py`, sem `xfail`, e a execução completa do workflow `Integração` a registra na issue `tribunal-quebrado`. O `xfail` condicional fica para o bloqueio que depende do IP do cliente (marker `anti_bot`). Antes de tratar a falha do DataJud como regressão, conferir o cluster com `curl` direto no `_search` do índice: em 01/12/2026, o `curl` nos índices do TJRR e do TJAC recebeu 429, e o teste rodado numa cópia da `main` falhou do mesmo jeito.

### Filtros de seleção

O endpoint chamado ao vivo ainda pode ter filtro quebrado: o portal que ignora o campo devolve a busca inteira, e o que não reconhece o valor devolve zero, nos dois casos sem erro. A auditoria de 17/12/2026 ([#1127](https://github.com/jtrecenti/juscraper/pull/1127)) achou dez filtros assim fora do eSAJ, e o [#1121](https://github.com/jtrecenti/juscraper/pull/1121) achou a `comarca` do eSAJ. Por isso a guarda desce ao filtro. Filtro de seleção é o campo próprio do schema `Input*` de um endpoint de busca (o schema com `paginas`, ou um método `contar*`), fora os campos das classes compartilhadas de `juscraper.schemas` (termo, datas, páginas, retomada) e os que não escolhem resultados (o termo, a ordem, o tamanho da página, a forma da saída e as novas tentativas: `_NAO_SELECAO`). A área está pronta quando:

- cada filtro de seleção é passado pelo nome (`scraper.cjsg(relator="...")`, ou a chave literal de `**{"relator": ...}`) por um teste `integration` em `tests/<nome>/`, contado como os endpoints acima. Aqui conta também a etapa `*_download` (`cjsg_download(relator=...)`), que manda o filtro no mesmo pedido;
- o teste conta a busca sem o filtro e com ele, e confere a página 1 contra a coluna do filtro, com um valor real lido do portal. Na mesma mudança, o teste de contrato exige o campo literal com esse valor (`tests/test_contrato_filtros_pina_corpo.py`), e não um valor inventado;
- o filtro sem teste ao vivo está em `FILTROS_SEM_INTEGRACAO`, em `tests/test_integracao_por_endpoint.py`, com o motivo. A chave é `"<nome>.<método>.<filtro>"`. A chave `"<nome>.<método>"`, que vale para todos os filtros do endpoint, também os que vierem, fica para o motivo que vale para qualquer filtro dele (eSAJ, PDPJ, TJTO);
- `tests/test_integracao_por_endpoint.py` passa. Ele reprova o filtro novo sem teste ao vivo e fora da lista, a exceção que não é filtro de busca e a que não cobre mais nada (o filtro ganhou teste ao vivo).

A lista de exceções é a dívida da área, com os motivos agrupados:

- **eSAJ** (TJAC, TJAL, TJAM, TJCE, TJMS e TJSP): a auditoria dos filtros do eSAJ é de outra frente, que começou no #1121.
- **PDPJ:** o teste ao vivo só roda com o token de quem roda, e a auditoria não tinha token.
- **TJTO:** o WAF do portal deixa passar só as quatro requisições que a integração já faz.
- **Sem campo a conferir:** a `query` do DataJud, consulta crua do Elasticsearch que vai como veio.

#### Filtros do `cjsg` do TJRO

O JURIS é um Elasticsearch: no campo de texto analisado, o filtro casa cada palavra do valor, e o total sobe sem erro (`classe` em `ds_classe_judicial`, até o [#1154](https://github.com/jtrecenti/juscraper/pull/1154), e `relator` em `ds_nome`, onde "ROBERTO GIL DE OLIVEIRA" trazia 221 resultados com outro "OLIVEIRA", contra 207 em `ds_nome.raw`, em 19/12/2026). A página 1 não mostra o defeito, porque os casamentos com o valor inteiro vêm primeiro. Um filtro do TJRO está pronto quando:

- vai num campo que filtra o valor inteiro: o campo exato (`.raw`, com o valor normalizado no schema como o índice o guarda) ou um id;
- o contrato (`tests/tjro/test_cjsg_filters_contract.py`) pina o campo literal e o valor enviado;
- o teste ao vivo (`tests/tjro/test_tjro_cjsg.py`) confere o total com e sem o filtro e a coluna do filtro na página 1;
- no filtro de texto, dois valores diferentes (com palavra em comum quando possível) não somam mais que a busca sem filtro, e a página 1 de cada um só traz o próprio valor.

Estado em 19/12/2026: `classe` vai em `ds_classe_judicial.raw` e `relator` em `ds_nome.raw` (ambos normalizados no schema: NFC, espaços juntados e maiúsculas); `orgao_julgador` e `orgao_julgador_colegiado` vão nos ids (`id_orgao_julgador`, `id_orgao_julgador_colegiado`), sem risco de casar por palavra; `numero_processo` vai em `nr_processo` (só os dígitos). Três filtros têm regra própria no teste: `tipo` (`tipo.raw`) troca a lista em vez de restringi-la, e o teste confere a coluna; `instancia` (`grau_jurisdicao`) só restringe junto com tipos de graus diferentes; `termo_exato` não tem coluna própria (a pesquisa vai entre aspas em `query`), e o teste confere a queda do total e a expressão na ementa da página 1.

### Limites conhecidos

- Os endpoints sem teste ao vivo que conte, com o motivo de cada um, estão em `SEM_INTEGRACAO`: hoje o JusBR inteiro (o token sai do login no gov.br, com uma pessoa) e o `cjsg_ementa` do TJTO (o WAF do portal deixa passar só as 4 requisições que a integração do TJTO já faz).
- DataJud: os testes ao vivo e a captura (`tests/fixtures/capture/datajud.py`) usam `JUSCRAPER_DATAJUD_API_KEY` no lugar da `DEFAULT_API_KEY` quando a variável existe, para rodar com a chave vigente da wiki do CNJ enquanto a padrão está recusada (HTTP 401). Sem ela, rodam com a padrão e falham no 401, sem pular.
- PDPJ: os testes ao vivo pulam sem `JUSCRAPER_PDPJ_TOKEN`, que o workflow `Integração` não recebe; rodam só localmente, com o token de quem roda.
- A guarda confere que o endpoint é chamado ao vivo, não o que o teste afirma sobre o resultado; a força da asserção fica com a revisão.
- Na guarda dos filtros, o filtro conta pelo nome do argumento na chamada do método, ou pelo nome que uma chamada passa a uma função que o repassa (acima): o valor que vem de uma variável com o dicionário de filtros (`**FILTROS`) não conta, e o teste ao vivo que só passa o filtro assim pede a exceção. Os campos das classes compartilhadas (datas, páginas) ficam fora desta guarda: o `CJSGComum` exercita a data de julgamento, mas nada exige teste ao vivo da data em cada endpoint.
- A guarda imita o pytest pela árvore sintática, sem coletar os testes. Ficam de fora a fixture do `tests/conftest.py` da raiz, a classe-base e a função importadas de módulo que não seja `tests/_*.py` (como `tests/_esaj/`), o método ligado guardado numa variável antes de passar à função, a marca dada por `pytest.param(..., marks=...)` e a marca acrescentada por hook; o teste ao vivo escrito assim não conta, e a guarda pede a exceção. Coletar com o pytest cobriria esses casos, ao custo de um pytest dentro do teste.
- O workflow `Integração` dirigido a `jusbr` sai com o código 5 (nada coletado).
