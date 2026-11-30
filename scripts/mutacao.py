"""Roda o teste de mutação (mutmut) numa área do juscraper.

Uso, da raiz do repositório (CONTRIBUTING.md > Teste de mutação)::

    uv run --with mutmut==3.9.0 python scripts/mutacao.py <área> run --max-children 2
    uv run --with mutmut==3.9.0 python scripts/mutacao.py <área> results

O ``[tool.mutmut]`` do pyproject.toml guarda o que vale para todas as áreas. O
mutmut só lê a configuração do pyproject.toml, e os módulos mutados e os testes
de cada área ficam em ``AREAS``: este script carrega a configuração, troca esses
dois campos e repassa o resto da linha de comando ao mutmut.
"""

import hashlib
import importlib
import shutil
import sys
from pathlib import Path

VERSAO_MUTMUT = "3.9.0"
PASTA_MUTANTES = Path("mutants")
MARCA = PASTA_MUTANTES / "juscraper-area.txt"

# Por área: os globs dos módulos mutados (relativos à raiz), os testes que o
# mutmut roda contra eles e os testes deixados de fora. Os testes ficam
# restritos aos que exercitam a área, para a rodada caber em ~2 h com 2
# processos. Fica de fora o teste que falha com o código reescrito pelo mutmut
# antes de qualquer mutante: o que lê o fonte ou lista as funções do pacote (o
# mutmut cria cópias `x_<função>__mutmut_<n>` de cada função) e o que confere o
# arquivo apontado por um aviso (o trampolim do mutmut é um quadro a mais na
# pilha, e o `stacklevel` passa a apontar para ele).
AREAS: dict[str, dict[str, list[str]]] = {
    "utils-core": {
        "mutar": [
            "src/juscraper/utils/*",
            "src/juscraper/core/*",
            "src/juscraper/schemas/*",
        ],
        "testes": [
            "tests/core",
            "tests/utils",
            "tests/propriedades",
            "tests/schemas",
            "tests/test_params.py",
            "tests/test_deprecacao.py",
            "tests/test_cnj.py",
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
            "tests/test_params.py::test_all_de_params_lista_todo_nome_publico",
            "tests/test_sleep_time_configuravel.py::test_funcoes_e_raspadores_internos_recebem_o_sleep_time",
            "tests/test_sleep_time_configuravel.py::test_time_sleep_sem_literal",
            # Conferem o arquivo apontado pelo aviso (stacklevel).
            "tests/core/test_avisos.py::test_aviso_chamado_daqui_aponta_para_esta_linha",
            "tests/core/test_avisos.py::test_aviso_emitido_dentro_do_pacote_pula_os_quadros_do_pacote",
            "tests/test_deprecacao.py::TestResolveDeprecatedValue::test_valor_deprecado_vira_o_novo_com_aviso",
            "tests/test_deprecacao.py::TestPosicionaisDeprecados::test_por_posicao_vira_nome_com_aviso",
        ],
    },
}


def impressao_do_src() -> str:
    """Resume caminho, tamanho e data de cada arquivo de ``src/``, para notar mudança no código."""
    resumo = hashlib.sha256()
    for arquivo in sorted(Path("src").rglob("*.py")):
        estado = arquivo.stat()
        resumo.update(f"{arquivo}:{estado.st_size}:{estado.st_mtime_ns}\n".encode())
    return resumo.hexdigest()


def preparar_pasta(area: str) -> None:
    """Apaga ``mutants/`` gerado para outra área ou antes de o ``src/`` mudar.

    O mutmut copia uma vez os arquivos de ``src/`` que não muta e não os
    atualiza depois: sem apagar, os testes rodariam contra a cópia velha.
    """
    marca = f"{area}\n{impressao_do_src()}"
    marca_atual = MARCA.read_text(encoding="utf-8") if MARCA.exists() else None
    if PASTA_MUTANTES.exists() and marca_atual != marca:
        print("mutants/ é de outra área, de outra versão de src/ ou sem marca; apagando.")
        shutil.rmtree(PASTA_MUTANTES)
    PASTA_MUTANTES.mkdir(exist_ok=True)
    MARCA.write_text(marca, encoding="utf-8")


def main() -> None:
    """Configura o mutmut para a área pedida e executa o comando dele."""
    if len(sys.argv) < 3 or sys.argv[1] not in AREAS:
        sys.exit(f"uso: python scripts/mutacao.py <{'|'.join(AREAS)}> <comando do mutmut> [opções]")
    area = sys.argv[1]
    mutmut = importlib.import_module("mutmut")
    if mutmut.__version__ != VERSAO_MUTMUT:
        sys.exit(f"mutmut {mutmut.__version__} instalado; use: uv run --with mutmut=={VERSAO_MUTMUT} ...")

    if sys.argv[2] == "run":
        preparar_pasta(area)
    configuracao = importlib.import_module("mutmut.configuration").config()
    configuracao.only_mutate = AREAS[area]["mutar"]
    configuracao.pytest_add_cli_args_test_selection = [
        *AREAS[area]["testes"],
        *(f"--deselect={teste}" for teste in AREAS[area].get("fora", [])),
    ]

    cli = importlib.import_module("mutmut.__main__").cli
    cli(args=sys.argv[2:], prog_name="mutmut")


if __name__ == "__main__":
    main()
