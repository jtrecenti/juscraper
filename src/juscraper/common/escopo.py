"""Descrição do escopo padrão das buscas de jurisprudência (``ESCOPO_CJSG``)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Literal


@dataclass(frozen=True)
class EscopoDoCjsg:
    """O que o ``cjsg`` de um tribunal busca sem nenhum filtro além do termo.

    Declarado em ``ESCOPO_CJSG`` de cada raspador, é a fonte única do aviso de ``jus.cjsg``, da tabela de
    ``docs/varios-tribunais.md`` e da conferência das docstrings (``tests/test_escopo_do_cjsg.py``).

    Attributes:
        traz: O que a busca traz, para a tabela da documentação.
        por_pagina: Decisões por página, para a tabela.
        le_o_termo: Como o portal lê ``pesquisa``, para a tabela.
        monocraticas: Se as decisões monocráticas entram; ``None`` se não se sabe. Conta o que a busca com termo
            traz: ``False`` onde elas quase nunca têm a ementa em que o termo é procurado.
        monocraticas_sem_termo: O mesmo na busca só por data, onde muda; ``None`` se é igual.
        monocraticas_com_julgamento: O mesmo na busca com data de julgamento, onde muda; ``None`` se é igual.
        turmas_recursais: Se as turmas recursais entram; ``None`` onde não existem.
        uma_linha_por_decisao: ``False`` onde a mesma decisão pode sair em mais de uma linha.
        procura: Onde o termo é procurado; ``None`` se não se sabe.
        palavras: Quais das palavras soltas a decisão precisa ter; ``None`` se não se sabe.
        padrao: Os filtros que restringem o escopo, com o valor padrão que a descrição supõe.
    """

    traz: str
    por_pagina: str
    le_o_termo: str
    monocraticas: bool | None
    monocraticas_sem_termo: bool | None = None
    monocraticas_com_julgamento: bool | None = None
    turmas_recursais: bool | None = True
    uma_linha_por_decisao: bool = True
    procura: Literal["ementa", "inteiro teor"] | None = None
    palavras: Literal["todas", "qualquer"] | None = "todas"
    padrao: Mapping[str, object] = field(default_factory=dict)

    def na_busca(self, *, com_termo: bool, com_julgamento: bool) -> EscopoDoCjsg:
        """O escopo da busca com ou sem termo e data de julgamento; sem termo, não importa como ele é lido."""
        monocraticas = self.monocraticas
        if com_julgamento and self.monocraticas_com_julgamento is not None:
            monocraticas = self.monocraticas_com_julgamento
        if com_termo:
            return replace(self, monocraticas=monocraticas)
        if self.monocraticas_sem_termo is not None:
            monocraticas = self.monocraticas_sem_termo
        return replace(self, monocraticas=monocraticas, procura=None, palavras=None)
