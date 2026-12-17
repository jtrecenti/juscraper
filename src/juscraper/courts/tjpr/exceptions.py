"""Avisos próprios do TJPR."""


class EmentaPendenteWarning(UserWarning):
    """O ``cjsg`` trouxe decisões cuja ementa o portal do TJPR ainda não liberou.

    No lugar do texto, o portal mostra "Conteúdo pendente de análise e liberação
    para consulta pública.", e a ``ementa`` dessas linhas sai ``None``. A ementa
    aparece quando o tribunal a libera, o que não depende só da idade da decisão
    (ver ``docs/condutas-dos-sistemas.qmd``).

    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=EmentaPendenteWarning)``.
    """
