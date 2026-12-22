"""Fundações compartilhadas pelos testes do grafo e do custo de importação."""

MODULOS_L0: frozenset[str] = frozenset(
    {
        "core/__init__.py",
        "core/avisos.py",
        "core/celula.py",
        "core/exceptions.py",
        "core/intervalo.py",
        "core/thread_interrompivel.py",
        "utils/__init__.py",
        "utils/cnj.py",
        "utils/janelas_de_data.py",
        "utils/logging_cfg.py",
        "utils/opcoes.py",
        "utils/pagination/_identidade.py",
        "utils/pagination/chamada.py",
        "utils/pagination/selecao.py",
        "utils/texto.py",
    }
)
