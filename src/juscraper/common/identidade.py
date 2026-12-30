"""Identidade da busca gravada no banco da retomada (:mod:`~juscraper.utils.pagination.retomada`).

Tribunal, método e parâmetros validados; campos de lista de ids marcados com
:class:`ImpressaoNaIdentidade` entram pelo sha256 da lista, e campos de
caminho (:func:`campos_de_caminho`) entram normalizados em POSIX.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from pathlib import PurePath
from typing import TYPE_CHECKING, Any, get_args

from .selecao import identificar_selecao

if TYPE_CHECKING:
    from pydantic import BaseModel
    from pydantic.fields import FieldInfo


class ImpressaoNaIdentidade:
    """Marca o campo que entra na identidade da busca só pelo sha256 da lista."""

    @staticmethod
    def no_campo(campo: FieldInfo) -> bool:
        """``True`` se o campo do schema leva a marca."""
        return any(isinstance(marca, ImpressaoNaIdentidade) for marca in campo.metadata)


def impressao_dos_itens(itens: Iterable[object]) -> str:
    """SHA-256 da lista de itens em JSON: identifica a lista e a ordem sem gravá-la inteira."""
    return hashlib.sha256(json.dumps(list(itens), ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _impressoes_marcadas(inp: BaseModel) -> dict[str, str | None]:
    impressoes: dict[str, str | None] = {}
    for nome, campo in type(inp).model_fields.items():
        if not campo.exclude and ImpressaoNaIdentidade.no_campo(campo):
            valor = getattr(inp, nome)
            itens = [valor] if isinstance(valor, str) else valor
            impressoes[nome] = None if valor is None else impressao_dos_itens(itens)
    return impressoes


def _tem_caminho(anotacao: object) -> bool:
    if isinstance(anotacao, type) and issubclass(anotacao, PurePath):
        return True
    return any(_tem_caminho(arg) for arg in get_args(anotacao))


def campos_de_caminho(modelo: type[BaseModel]) -> frozenset[str]:
    """Campos de ``modelo`` que aceitam caminho (``str | Path``, como ``diretorio``)."""
    return frozenset(nome for nome, campo in modelo.model_fields.items() if _tem_caminho(campo.annotation))


def normalizar_caminhos(identidade: dict[str, Any], campos: Iterable[str]) -> dict[str, Any]:
    """Normaliza campos de caminho não vazios com ``PurePath(valor).as_posix()``."""
    busca = identidade.get("busca")
    if not isinstance(busca, dict):
        return identidade
    normalizados = {
        nome: PurePath(valor).as_posix() for nome in campos if isinstance(valor := busca.get(nome), str) and valor
    }
    return {**identidade, "busca": {**busca, **normalizados}} if normalizados else identidade


#: ``(tribunal, método)`` -> parâmetros que saíram da API, com o único valor que a pasta gravada antes da
#: saída pode trazer na busca. É a migração das pastas do formato 1 (``FORMATO`` de :mod:`.retomada`):
#: :func:`atualizar_busca_gravada` os tira da busca gravada antes da comparação, e a busca nova já não os
#: grava. Sai inteira quando o formato mudar. O padrão que mudou entra aqui com o valor vazio e em
#: :data:`CAMPOS_ACRESCENTADOS` com o padrão antigo: a pasta da busca sem o parâmetro vira a do padrão antigo.
CAMPOS_RETIRADOS: Mapping[tuple[str, str], Mapping[str, Any]] = {
    # ``method`` do TJSP, que só aceitava ``"html"``, saiu depois da 0.7.0.
    ("TJSP", "cpopg"): {"method": "html"},
    ("TJSP", "cposg"): {"method": "html"},
    # O ``tipo`` vazio do TJRO era só a ementa até a #1330; hoje é a ementa e o acórdão.
    ("TJRO", "cjsg"): {"tipo": None},
    # O vazio do TJRJ era o ano corrente e a primeira competência do formulário até a #1455; hoje são todos os anos
    # e todas as competências, que a pasta grava por extenso (``InputCJSGTJRJ``).
    ("TJRJ", "cjsg"): {"ano_inicio": None, "competencia": None},
}


_FILTROS_DO_EPROC_1G = dict.fromkeys(("assunto_eproc", "classe_eproc", "vara_eproc", "relator_eproc", "tipo_decisao"))
_FILTROS_DO_EPROC_2G = dict.fromkeys(("assunto_eproc", "classe_eproc", "orgao_julgador_eproc", "relator_eproc"))

_AS_DUAS_INSTANCIAS = {"segundo_grau": True, "turmas_recursais": True}
_SO_SEGUNDO_GRAU = {"segundo_grau": True, "turmas_recursais": False}
_SO_TURMAS_RECURSAIS = {"segundo_grau": False, "turmas_recursais": True}

#: ``(tribunal, método)`` -> parâmetros que entraram na API, com o valor que repete a busca de antes. A pasta
#: gravada antes da entrada não os traz: :func:`atualizar_busca_gravada` os completa antes da comparação.
#: Sai inteira quando o formato mudar, como :data:`CAMPOS_RETIRADOS`.
CAMPOS_ACRESCENTADOS: Mapping[tuple[str, str], Mapping[str, Any]] = {
    # O TJRS só procurava na ementa até a 0.7.0, e nem ele nem o TJPE filtravam pelo número do processo.
    ("TJRS", "cjsg"): {"buscar_em": "ementa", "numero_processo": None},
    ("TJPE", "cjsg"): {"numero_processo": None},
    # O TJSC não tinha filtro de tipo até a #1332: vinham todos, em páginas de 10.
    ("TJSC", "cjsg"): {"tipo_documento": None, "tamanho_pagina": 10, **_AS_DUAS_INSTANCIAS},
    # O TRF3 buscava só no tribunal; as ``base`` das turmas recursais estão em :data:`CAMPOS_TROCADOS`.
    ("TRF3", "cjsg"): _SO_SEGUNDO_GRAU,
    # O padrão antigo do ``tipo`` do TJRO, tirado por :data:`CAMPOS_RETIRADOS`, e as páginas de 10.
    ("TJRO", "cjsg"): {"tipo": ["EMENTA"], "tamanho_pagina": 10},
    # O padrão antigo do TJRJ, tirado por :data:`CAMPOS_RETIRADOS`: nenhum valor de hoje o repete.
    ("TJRJ", "cjsg"): {"ano_inicio": "ano corrente", "competencia": "primeira do formulário"},
    # O tamanho das páginas que a versão anterior pedia: a página 5 de 20 não é a página 5 de 100, e a pasta
    # começada com outro tamanho é recusada em vez de seguir e pular decisões.
    ("STM", "cjsg"): {"tamanho_pagina": 100},
    ("STM", "listar_sessoes"): {"tamanho_pagina": 100},
    ("TJPA", "cjsg"): {"tamanho_pagina": 25},
    ("TJTO", "cjpg"): {"tamanho_pagina": 20},
    ("TJTO", "cjsg"): {"tamanho_pagina": 20},
    # Os filtros do eproc do TJSP, que a 0.7.0 não tinha; o schema público os leva também à pasta do eSAJ.
    # A data do julgamento, no ``cjpg``, também é só do eproc.
    ("TJSP", "cjpg"): {**_FILTROS_DO_EPROC_1G, "data_julgamento_inicio": None, "data_julgamento_fim": None},
    ("TJSP", "cjpg_eproc"): _FILTROS_DO_EPROC_1G,
    ("TJSP", "cjsg"): _FILTROS_DO_EPROC_2G,
    ("TJSP", "cjsg_eproc"): _FILTROS_DO_EPROC_2G,
    # No TJES, cada core tem uma das duas datas, e a pasta de antes só trazia uma (:data:`CAMPOS_RENOMEADOS`).
    ("TJES", "cjsg"): dict.fromkeys(
        ("data_julgamento_inicio", "data_julgamento_fim", "data_juntada_inicio", "data_juntada_fim")
    ),
    # O ``diretorio`` dos PDFs das monocráticas do TJRR, que entrou depois da 0.7.0.
    ("TJRR", "cjsg"): {"diretorio": None},
    # O texto das decisões do TJPR e a busca nele, que entraram depois da 0.7.0: só se procurava na ementa.
    ("TJPR", "cjsg"): {"incluir_inteiro_teor": False, "buscar_em": "ementa", "numero_processo": None},
    # As outras buscas do TJMG, que só tinha a de acórdãos na 0.7.0.
    ("TJMG", "cjsg"): {"base": "acordaos", "modo_busca": "todas", "comarca": None, "numero_processo": None},
    # O texto dos acórdãos do STF, que entrou depois da 0.7.0 e vem por padrão.
    ("STF", "listar_decisoes"): {"incluir_inteiro_teor": False},
}

#: ``(tribunal, método)`` -> parâmetro trocado por outros -> os novos que repetem a busca de cada valor gravado.
#: A pasta gravada com o nome antigo continua a mesma busca com os nomes novos, e recusa a que os muda.
#: Sai inteira quando o formato mudar, como :data:`CAMPOS_RETIRADOS`.
CAMPOS_TROCADOS: Mapping[tuple[str, str], Mapping[str, Mapping[Any, Mapping[str, Any]]]] = {
    # Até a 0.7.0, o cjsg do eSAJ buscava no 2º grau ou no Colégio Recursal, e o padrão era só o 2º grau.
    **{
        ("TJSP", metodo): {"baixar_sg": {True: _SO_SEGUNDO_GRAU, False: _SO_TURMAS_RECURSAIS}}
        for metodo in ("cjsg", "cjsg_eproc")
    },
    **{
        (tribunal, "cjsg"): {"origem": {"T": _SO_SEGUNDO_GRAU, "R": _SO_TURMAS_RECURSAIS}}
        for tribunal in ("TJAC", "TJAL", "TJAM", "TJCE", "TJMS")
    },
    # A ``origem`` do TJRJ, com o padrão "1", escolhe ainda os Tribunais de Alçada e o Conselho da Magistratura.
    ("TJRJ", "cjsg"): {
        "origem": {
            "1": {"origem": None, **_SO_SEGUNDO_GRAU},
            "4": {"origem": None, **_SO_TURMAS_RECURSAIS},
            **{origem: {"origem": origem, "segundo_grau": False, "turmas_recursais": False} for origem in "235"},
        }
    },
    ("TJES", "cjsg"): {
        "jurisdicao": {
            None: _AS_DUAS_INSTANCIAS, "Tribunal de Justiça": _SO_SEGUNDO_GRAU, "Turma Recursal": _SO_TURMAS_RECURSAIS,
        }
    },
    # A ``base`` do TRF3 continua, sem as duas das turmas recursais.
    ("TRF3", "cjsg"): {
        "base": {
            "turmas_recursais": {"base": "acordaos", **_SO_TURMAS_RECURSAIS},
            "monocraticas_turmas_recursais": {"base": "monocraticas", **_SO_TURMAS_RECURSAIS},
        }
    },
}


#: ``(tribunal, método)`` -> parâmetro que só mudou de nome -> o nome novo; o valor gravado não muda.
#: Sai inteira quando o formato mudar, como :data:`CAMPOS_RETIRADOS`.
CAMPOS_RENOMEADOS: Mapping[tuple[str, str], Mapping[str, str]] = {
    # O filtro de data do TJPI, que sempre foi o da publicação (#1454).
    ("TJPI", "cjsg"): {
        "data_julgamento_inicio": "data_publicacao_inicio",
        "data_julgamento_fim": "data_publicacao_fim",
    },
    # O do cjpg do eSAJ, que sempre foi o da disponibilização (#1469).
    **{
        (tribunal, "cjpg"): {
            "data_julgamento_inicio": "data_disponibilizacao_inicio",
            "data_julgamento_fim": "data_disponibilizacao_fim",
        }
        for tribunal in ("TJSP", "TJMS")
    },
    # O do TJES nos cores do PJe, que sempre foi o da juntada.
    **{
        ("TJES", metodo): {
            "data_julgamento_inicio": "data_juntada_inicio",
            "data_julgamento_fim": "data_juntada_fim",
        }
        for metodo in ("cjsg", "cjpg")
    },
}

#: ``(tribunal, método)`` -> os ``core`` em que o nome antigo de :data:`CAMPOS_RENOMEADOS` continua sendo o certo.
CORES_SEM_RENOMEAR: Mapping[tuple[str, str], tuple[str, ...]] = {
    # As bases antigas do TJES filtram a data do julgamento.
    ("TJES", "cjsg"): ("legado", "turma_recursal_legado"),
}


def renomear_campos(gravada: Mapping[str, Any], campos: Mapping[str, Any]) -> dict[str, Any]:
    """Os ``campos`` da pasta de identidade ``gravada`` com os nomes de hoje (:data:`CAMPOS_RENOMEADOS`).

    A pasta que já traz o nome novo fica como está: no TJSP, o nome antigo continua no filtro do eproc.
    """
    chave = (gravada.get("tribunal", ""), gravada.get("metodo", ""))
    nomes = CAMPOS_RENOMEADOS.get(chave, {})
    core = (gravada.get("busca") or {}).get("core")
    if core in CORES_SEM_RENOMEAR.get(chave, ()) or any(novo in campos for novo in nomes.values()):
        return dict(campos)
    return {nomes.get(campo, campo): valor for campo, valor in campos.items()}


def _trocar_campos(busca: dict[str, Any], trocas: Mapping[str, Mapping[Any, Mapping[str, Any]]]) -> dict[str, Any]:
    trocada = dict(busca)
    for campo, valores in trocas.items():
        if campo in trocada and trocada[campo] in valores:
            trocada.update(valores[trocada.pop(campo)])
    return trocada


def atualizar_busca_gravada(gravada: dict[str, Any]) -> dict[str, Any]:
    """A identidade ``gravada`` na pasta com os parâmetros de hoje.

    Os :data:`CAMPOS_RENOMEADOS` e os :data:`CAMPOS_TROCADOS` passam aos nomes novos, saem os
    :data:`CAMPOS_RETIRADOS` que trazem o valor de antes, e entram os :data:`CAMPOS_ACRESCENTADOS` que ela não traz.
    """
    busca = gravada.get("busca")
    if not isinstance(busca, dict):
        return gravada
    chave = (gravada.get("tribunal", ""), gravada.get("metodo", ""))
    busca = _trocar_campos(renomear_campos(gravada, busca), CAMPOS_TROCADOS.get(chave, {}))
    retirados = CAMPOS_RETIRADOS.get(chave, {})
    busca.pop("count_only", None)  # o eSAJ gravava o ``False`` até a contagem chegar aos demais tribunais
    mantidos = {campo: valor for campo, valor in busca.items() if campo not in retirados or valor != retirados[campo]}
    return {**gravada, "busca": {**CAMPOS_ACRESCENTADOS.get(chave, {}), **mantidos}}


#: Abaixo dos 64 caracteres do sha256 com que a lista de ids entra na identidade.
_MAIOR_VALOR_MOSTRADO = 40


def _mostravel(valor: object) -> bool:
    """O número, o booleano, o ``None`` ou a palavra solta (``"decisoes"``), gravados como foram passados.

    A data, a frase e a lista entram na busca normalizadas, e o valor delas não serviria na chamada.
    """
    if isinstance(valor, str):
        return valor.isidentifier() and len(valor) <= _MAIOR_VALOR_MOSTRADO
    return isinstance(valor, int | None)


def _parametro_que_difere(campo: str, gravada: dict[str, Any], atual: dict[str, Any]) -> str:
    """O nome do parâmetro e, quando os dois valores são mostráveis, o que passar para continuar a pasta."""
    if campo in gravada and campo in atual and _mostravel(gravada[campo]) and _mostravel(atual[campo]):
        return f"{campo} ({gravada[campo]!r} na pasta, {atual[campo]!r} agora)"
    return campo


def diferencas_da_busca(gravada: dict[str, Any], atual: dict[str, Any]) -> str | None:
    """``None`` se ``gravada == atual``; senão, os parâmetros que diferem para a mensagem."""
    if gravada == atual:
        return None
    campos = [chave for chave in ("tribunal", "metodo") if gravada.get(chave) != atual.get(chave)]
    busca_gravada, busca_atual = gravada.get("busca", {}), atual.get("busca", {})
    campos += [
        _parametro_que_difere(chave, busca_gravada, busca_atual)
        for chave in sorted(busca_gravada.keys() | busca_atual.keys())
        if busca_gravada.get(chave) != busca_atual.get(chave)
    ]
    return "parâmetros que diferem: " + ", ".join(campos) if campos else "formato diferente"


def identidade_da_busca(
    inp: BaseModel, *, tribunal: str, metodo: str, extra: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Identidade canônica da busca: tribunal, método e parâmetros validados, sem ``retomada`` nem ``count_only``."""
    extra = {**_impressoes_marcadas(inp), **(extra or {})}
    tabelas = {nome for nome, valor in inp if hasattr(valor, "columns") and hasattr(valor, "itertuples")}
    busca = inp.model_dump(mode="json", exclude={"retomada", "paginas", "count_only", *tabelas, *extra})
    busca["paginas"] = identificar_selecao(getattr(inp, "paginas_normalizadas", None))
    busca.update(extra)
    return normalizar_caminhos({"tribunal": tribunal, "metodo": metodo, "busca": busca}, campos_de_caminho(type(inp)))
