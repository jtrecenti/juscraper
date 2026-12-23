"""Roda o teste de mutação (mutmut) numa área do juscraper.

O mutmut só lê a configuração do ``[tool.mutmut]`` do pyproject.toml, uma para
o repositório inteiro. Este script troca, na configuração carregada, os módulos
mutados e os testes pelos da área pedida e repassa o resto da linha de comando
ao mutmut. A mutação não roda no CI: é rotina manual, por área (``AREAS``), quando uma área ganha muitos testes
novos ou antes de uma refatoração; para uma área nova, acrescente uma entrada em ``AREAS``.

Uso, da raiz, em segundo plano e com o log em arquivo (``--max-children 2`` em máquina compartilhada, uma área por
vez, ``ps -Ao command | grep mutacao.py``; numa VM só da rodada, o número de vCPUs, com ``uv sync --extra dev``
antes)::

    uv run --with mutmut==3.9.0 python -u scripts/mutacao.py utils-core run --max-children 2 > mutacao.log 2>&1
    uv run --with mutmut==3.9.0 python scripts/mutacao.py utils-core results --all true
    uv run --with mutmut==3.9.0 python scripts/mutacao.py utils-core sobreviventes > sobreviventes.txt
    uv run --with mutmut==3.9.0 python scripts/mutacao.py utils-core show <nome do mutante>

Notas:

- Mutante morto = algum teste falhou; sobrevivente = nenhum teste reparou. Para cada sobrevivente: escrever o teste que
  o mata (contra sample, e não contra detalhe de implementação), anotar no PR se for equivalente (texto de log) ou
  remover o código morto. Só remover teste com evidência de que nenhum mutante depende dele; os testes de regra do
  repositório (paridade docstring/schema, lint, complexidade, contratos) ficam.
- Para refazer só alguns mutantes, passe o nome ou o padrão ao ``run`` (no zsh, entre aspas). Não rode ``show`` num
  laço (um processo por mutante): leia os ``.meta`` num processo só. No ``.meta``, 0 é sobrevivente; 35, -24 e -11 são
  ``suspicious``, ``timeout`` e ``segfault``.
- Teste que falha com o código reescrito, antes de qualquer mutante, impede a rodada (``failed to collect stats``) e
  vai para ``fora`` da área, com o motivo: o que lê o fonte ou lista as funções do pacote (o mutmut acrescenta cópias
  ``x_<função>__mutmut_<n>``) e o que confere o arquivo apontado por um aviso (``stacklevel``).
- Código que roda na importação não é conferido contra o mutante; para o teste enxergá-lo, crie a classe dentro
  do teste.
- Antes de confiar no número de uma área nova, aplique à mão um mutante morto e um sobrevivente (``mutmut apply``, que
  não serve em função com ``@overload``) e rode o ``pytest`` da área: se tudo sobrevive ou tudo morre, os testes estão
  importando o código original. Mudar ``pytest_add_cli_args`` zera todos os resultados.
"""

import importlib
import shutil
import sys
import threading
from pathlib import Path

VERSAO_MUTMUT = "3.9.0"

# O pytest guarda na marca `parametrize` o id já escapado (`p\xe1gina`) e, numa
# segunda coleta no mesmo processo, escapa de novo (`p\\xe1gina`). O mutmut
# coleta mais de uma vez no mesmo processo e devolve ao pytest o id da primeira
# coleta, que ele não acha mais: o mutante vira "suspicious". Sem o escape, o id
# não muda entre coletas; o id de `bytes`, que o pytest devolveria sem converter
# para texto, sai escapado do `pytest_make_parametrize_id` de tests/conftest.py.
SEM_ESCAPE_NOS_IDS = ["-o", "disable_test_id_escaping_and_forfeit_all_rights_to_community_support=true"]

# Testes de `tests/schemas` que leem o fonte ou listam os métodos das classes,
# onde o mutmut põe os métodos-mutante.
_FORA_SCHEMAS = [
    "tests/schemas/test_docstring_parity.py::test_metodo_publico_com_kwargs_tem_paridade_registrada",
    "tests/schemas/test_schema_coverage.py::test_endpoint_publico_tem_schema",
    "tests/schemas/test_signature_types.py::test_toda_data_canonica_dos_metodos_tem_o_campo_no_schema",
]

# Testes de vários tribunais que exercitam o raspador (e não o fonte) nas áreas por tribunal. Um contrato que vale
# para vários tribunais fica num arquivo da raiz de tests/, parametrizado por tribunal, e entra aqui, em vez de
# uma cópia em cada tests/<sigla>/.
_TESTES_COMUNS_TRIBUNAIS = [
    "tests/schemas",
    "tests/test_auto_chunk_contract.py",
    "tests/test_busca_sem_criterio.py",
    "tests/test_cjsg_raspador_base.py",
    "tests/test_cjsg_samples_contract.py",
    "tests/test_conferencia_de_paginas_comportamento.py",
    "tests/test_contrato_colunas_busca_vazia.py",
    "tests/test_contrato_compressao_nao_suportada.py",
    "tests/test_contrato_corpo_nao_json.py",
    "tests/test_contrato_paginas_explicitas.py",
    "tests/test_data_ausente_na_saida.py",
    "tests/test_ementa_paragrafos.py",
    "tests/test_filtros_recusados.py",
    "tests/test_filtros_so_nomeados.py",
    "tests/test_http_profiles_migration.py",
    "tests/test_numeros_de_processo_nas_consultas.py",
    "tests/test_processo_no_formato_cnj.py",
    "tests/test_retomada_contract.py",
    "tests/test_texto_normalizado.py",
    # Dos arquivos que misturam gates (que leem o fonte) e contratos, só os contratos.
    "tests/test_item_recusado_sem_consulta.py::test_item_recusado_sai_sem_pedido_nem_espera_e_o_vazio_no_aviso",
    "tests/test_item_recusado_sem_consulta.py::test_linha_recusada_do_download_em_lote_sai_sem_pedido_nem_espera",
    "tests/test_item_recusado_sem_consulta.py::test_tse_codigo_recusado_sai_sem_pedido_nem_espera",
    "tests/test_matriz_de_falhas.py::test_cada_ponto_segue_a_matriz",
    "tests/test_retomada_pasta_completa.py::test_pasta_completa_volta_sem_requisicao",
    "tests/test_sleep_time_configuravel.py::test_cjsg_pausa_o_sleep_time_entre_os_pedidos",
    "tests/test_sleep_time_configuravel.py::test_cjsg_download_sem_a_pagina_1_pausa_so_entre_os_pedidos",
    "tests/test_sleep_time_configuravel.py::test_default_do_sleep_time",
    "tests/test_sleep_time_configuravel.py::test_sleep_time_chega_aos_raspadores_internos",
]

# Por área: os módulos mutados, os testes que o mutmut roda contra eles e os
# testes deixados de fora, que falham com o código reescrito pelo mutmut antes
# de qualquer mutante (ver o docstring do módulo).
AREAS: dict[str, dict[str, list[str]]] = {
    "utils-core": {
        "mutar": [
            "src/juscraper/common/*",
            "src/juscraper/utils/*",
            "src/juscraper/core/*",
            "src/juscraper/schemas/*",
        ],
        "testes": [
            "tests/core",
            "tests/utils",
            "tests/propriedades",
            "tests/schemas",
            "tests/test_filtros_so_nomeados.py",
            "tests/test_texto_normalizado.py",
            "tests/test_ementa_paragrafos.py",
            "tests/test_sleep_time_configuravel.py",
            "tests/test_http_profiles_migration.py",
            "tests/test_contrato_paginas_explicitas.py",
            "tests/test_contrato_corpo_nao_json.py",
            "tests/test_contrato_colunas_busca_vazia.py",
            "tests/test_conferencia_de_paginas_comportamento.py",
            "tests/test_esaj_auto_chunk_limite_ano.py",
            "tests/test_helpers_fim_da_janela.py",
        ],
        "fora": [
            # Leem o fonte ou listam as funções do pacote.
            "tests/core/test_leitura_json.py::test_json_cru_so_nos_helpers",
            "tests/schemas/test_docstring_parity.py::test_metodo_publico_com_kwargs_tem_paridade_registrada",
            "tests/utils/test_params_normalizacao.py::test_all_de_params_lista_todo_nome_publico",
            "tests/test_sleep_time_configuravel.py::test_funcoes_e_raspadores_internos_recebem_o_sleep_time",
            "tests/test_sleep_time_configuravel.py::test_time_sleep_sem_literal",
            # Conferem o arquivo apontado pelo aviso (stacklevel).
            "tests/core/test_avisos.py::test_aviso_chamado_daqui_aponta_para_esta_linha",
            "tests/core/test_avisos.py::test_aviso_emitido_dentro_do_pacote_pula_os_quadros_do_pacote",
        ],
    },
    "agregadores": {
        "mutar": ["src/juscraper/aggregators/*"],
        "testes": [
            "tests/datajud",
            "tests/pdpj",
            "tests/pdpj_sso",
            "tests/falcao",
            "tests/jusbr",
            "tests/comunica_cnj",
            "tests/test_contrato_colunas_busca_vazia.py",
            "tests/test_contrato_json_listagem_agregadores.py",
            "tests/test_contrato_corpo_nao_json.py",
            "tests/test_contrato_paginas_explicitas.py",
            "tests/test_contrato_filtros_pina_corpo.py",
            "tests/test_conferencia_de_paginas_comportamento.py",
        ],
        "fora": [
            # Conferem o arquivo apontado pelo aviso (stacklevel).
            "tests/pdpj/test_pdpj_failure_contract.py::test_aviso_aponta_para_quem_chamou_o_metodo",
            "tests/pdpj/test_pdpj_failure_contract.py::test_aviso_do_download_aponta_para_quem_chamou_o_metodo",
            "tests/jusbr/test_failure_contract.py::test_aviso_agregado_aponta_para_quem_chamou",
        ],
    },
    "esaj": {
        # TJAC, TJAL, TJAM, TJCE e TJMS herdam do `_esaj`; o TJSP tem cpopg e cposg próprios.
        "mutar": [
            "src/juscraper/courts/_esaj/*",
            "src/juscraper/courts/tjsp/*",
            "src/juscraper/courts/tjac/*",
            "src/juscraper/courts/tjal/*",
            "src/juscraper/courts/tjam/*",
            "src/juscraper/courts/tjce/*",
            "src/juscraper/courts/tjms/*",
        ],
        "testes": [
            "tests/_esaj",
            "tests/tjsp",
            "tests/tjac",
            "tests/tjal",
            "tests/tjam",
            "tests/tjce",
            "tests/tjms",
            "tests/schemas",
            "tests/test_esaj_auto_chunk_limite_ano.py",
            "tests/test_conferencia_de_paginas_comportamento.py",
            "tests/test_contrato_colunas_busca_vazia.py",
            # Dos arquivos de vários tribunais, só os testes com casos do eSAJ.
            "tests/test_sleep_time_configuravel.py::test_sleep_time_chega_aos_raspadores_internos",
            "tests/test_http_profiles_migration.py::test_timeout_esta_no_perfil_ajustavel",
        ],
        "fora": _FORA_SCHEMAS,
    },
    "trf": {
        # TRF1, TRF5 e o cpopg do TJPE herdam do `_trf` (PJe JSF); TRF3 (API JSON e cjsg) e TRF6 (eproc) são próprios.
        "mutar": [
            "src/juscraper/courts/_trf/*",
            "src/juscraper/courts/trf1/*",
            "src/juscraper/courts/trf3/*",
            "src/juscraper/courts/trf5/*",
            "src/juscraper/courts/trf6/*",
        ],
        "testes": [
            "tests/_trf",
            "tests/trf1",
            "tests/trf3",
            "tests/trf5",
            "tests/trf6",
            "tests/tjpe/test_cpopg_contract.py",
            "tests/tjpe/test_cpopg_repasses_contract.py",
            "tests/schemas",
            "tests/test_conferencia_de_paginas_comportamento.py",
            "tests/test_contrato_colunas_busca_vazia.py",
            # Dos arquivos de vários tribunais, só os testes com casos do TRF.
            "tests/test_sleep_time_configuravel.py::test_sleep_time_chega_aos_raspadores_internos",
            "tests/test_http_profiles_migration.py::test_timeout_esta_no_perfil_ajustavel",
            "tests/test_filtros_so_nomeados.py::test_filtro_so_nomeado_por_posicao_levanta_typeerror",
        ],
        "fora": [
            *_FORA_SCHEMAS,
            # Conferem o arquivo apontado pelo aviso (stacklevel).
            "tests/trf1/test_cpopg_contract.py::test_cpopg_avisa_diretorio_sem_download_pecas",
            "tests/trf3/test_cpopg_contract.py::test_composto_avisa_diretorio_sem_download_pecas",
            "tests/trf5/test_cpopg_contract.py::test_cpopg_avisa_diretorio_sem_download_pecas",
            "tests/tjpe/test_cpopg_contract.py::test_cpopg_avisa_diretorio_sem_download_pecas",
        ],
    },
    "pje-api": {
        # A API REST do PJe (`_pje_api`) serve o TRF1 e o TRF3; os tribunais ficam na área `trf`.
        "mutar": ["src/juscraper/courts/_pje_api/*"],
        "testes": [
            "tests/trf1",
            "tests/trf3",
            *_TESTES_COMUNS_TRIBUNAIS,
        ],
        "fora": [
            *_FORA_SCHEMAS,
            # Conferem o arquivo apontado pelo aviso (stacklevel).
            "tests/trf1/test_cpopg_contract.py::test_cpopg_avisa_diretorio_sem_download_pecas",
            "tests/trf3/test_cpopg_contract.py::test_composto_avisa_diretorio_sem_download_pecas",
        ],
    },
    "superiores": {
        "mutar": [
            "src/juscraper/courts/stf/*",
            "src/juscraper/courts/stm/*",
            "src/juscraper/courts/tse/*",
        ],
        "testes": ["tests/stf", "tests/stm", "tests/tse", *_TESTES_COMUNS_TRIBUNAIS],
        "fora": [
            *_FORA_SCHEMAS,
            # Confere de que função sai cada pedido, e o mutmut acrescenta as cópias `x_<função>__mutmut_<n>`.
            "tests/stm/test_area_guardas.py::test_todo_pedido_do_stm_passa_pelas_funcoes_de_pedido",
        ],
    },
    "tj-sul-sudeste": {
        "mutar": [
            "src/juscraper/courts/tjes/*",
            "src/juscraper/courts/tjmg/*",
            "src/juscraper/courts/tjpr/*",
            "src/juscraper/courts/tjrj/*",
            "src/juscraper/courts/tjrs/*",
            "src/juscraper/courts/tjsc/*",
        ],
        "testes": [
            "tests/tjes",
            "tests/tjmg",
            "tests/tjpr",
            "tests/tjrj",
            "tests/tjrs",
            "tests/tjsc",
            *_TESTES_COMUNS_TRIBUNAIS,
        ],
        "fora": [
            *_FORA_SCHEMAS,
            # Confere o arquivo apontado pelo aviso (stacklevel).
            "tests/tjmg/test_cposg_contract.py::test_cposg_aviso_de_falha_aponta_para_quem_chamou",
        ],
    },
    "tj-nordeste": {
        # O `_cjsg.py` (comum ao cjsg de todos os tribunais) fica nesta área, com o `test_cjsg_comum.py`.
        "mutar": [
            "src/juscraper/courts/_cjsg.py",
            "src/juscraper/courts/tjba/*",
            "src/juscraper/courts/tjpb/*",
            "src/juscraper/courts/tjpe/*",
            "src/juscraper/courts/tjpi/*",
            "src/juscraper/courts/tjrn/*",
        ],
        "testes": [
            "tests/tjba",
            "tests/tjpb",
            "tests/tjpe",
            "tests/tjpi",
            "tests/tjrn",
            "tests/test_cjsg_comum.py",
            *_TESTES_COMUNS_TRIBUNAIS,
        ],
        "fora": [
            *_FORA_SCHEMAS,
            # Confere o arquivo apontado pelo aviso (stacklevel).
            "tests/tjpe/test_cpopg_contract.py::test_cpopg_avisa_diretorio_sem_download_pecas",
        ],
    },
    "tj-norte-centro-oeste": {
        "mutar": [
            "src/juscraper/courts/tjdft/*",
            "src/juscraper/courts/tjmt/*",
            "src/juscraper/courts/tjpa/*",
            "src/juscraper/courts/tjro/*",
            "src/juscraper/courts/tjrr/*",
            "src/juscraper/courts/tjto/*",
        ],
        "testes": [
            "tests/tjdft",
            "tests/tjmt",
            "tests/tjpa",
            "tests/tjro",
            "tests/tjrr",
            "tests/tjto",
            *_TESTES_COMUNS_TRIBUNAIS,
        ],
        "fora": _FORA_SCHEMAS,
    },
}


def main() -> None:
    """Configura o mutmut para a área pedida e executa o comando dele."""
    if len(sys.argv) < 3 or sys.argv[1] not in AREAS:
        sys.exit(f"uso: python scripts/mutacao.py <{'|'.join(AREAS)}> <comando do mutmut> [opções]")
    area = AREAS[sys.argv[1]]
    mutmut = importlib.import_module("mutmut")
    if mutmut.__version__ != VERSAO_MUTMUT:
        sys.exit(f"mutmut {mutmut.__version__} instalado; use: uv run --with mutmut=={VERSAO_MUTMUT} ...")

    configuracao = importlib.import_module("mutmut.configuration").config()
    configuracao.only_mutate = area["mutar"]
    # Há testes que leem docs/ (notebooks, _gerar.py) ou carregam scripts/ (tabela de cobertura); o mutmut só
    # copia tests/ e os arquivos de projeto.
    configuracao.also_copy += [Path("docs"), Path("scripts")]
    configuracao.pytest_add_cli_args = SEM_ESCAPE_NOS_IDS
    configuracao.pytest_add_cli_args_test_selection = [
        *area["testes"],
        *(f"--deselect={teste}" for teste in area["fora"]),
    ]

    # O tqdm usa um RLock de multiprocessing (semáforo POSIX) que os filhos
    # forkados herdam: se um filho morre com ele na mão, os seguintes travam no
    # `tqdm.__new__` até o prazo e o mutante vira "timeout" falso. Com um RLock
    # de threads, cada filho fica com a própria cópia.
    tqdm = importlib.import_module("tqdm").tqdm
    tqdm.monitor_interval = 0
    tqdm.set_lock(threading.RLock())

    # O `.pyc` que o pytest grava em tests/ guarda o caminho da raiz; copiado para mutants/ com a data do fonte,
    # o Python o reaproveita, e o teste que confere o arquivo apontado por um aviso falha antes de qualquer mutante.
    if sys.argv[2] == "run":
        for cache in [*Path("tests").rglob("__pycache__"), *Path("mutants/tests").rglob("__pycache__")]:
            shutil.rmtree(cache)

    if sys.argv[2] == "sobreviventes":
        listar_sobreviventes()
        return
    cli = importlib.import_module("mutmut.__main__").cli
    cli(args=sys.argv[2:], prog_name="mutmut")


def listar_sobreviventes() -> None:
    """Imprime as linhas trocadas de cada mutante ``survived`` ou ``no tests``, num processo só.

    O ``mutmut show`` abre um processo por mutante; para a triagem de centenas, este lê todos de uma vez.
    """
    mutantes, _ = importlib.import_module("mutmut.__main__").collect_source_file_mutation_data(mutant_names=())
    diferenca = importlib.import_module("mutmut.mutation.diff_apply").get_diff_for_mutant
    estado = importlib.import_module("mutmut.stats").status_by_exit_code
    for arquivo, nome, codigo in mutantes:
        if estado[codigo] not in ("survived", "no tests"):
            continue
        print(f"## {nome}: {estado[codigo]}")
        for linha in diferenca(nome, path=arquivo.path).splitlines():
            if linha[:1] in ("-", "+") and linha[:3] not in ("---", "+++"):
                print(f"  {linha}")


if __name__ == "__main__":
    main()
