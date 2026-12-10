"""A identidade da busca que a pasta da retomada guarda no manifesto (:mod:`.retomada`).

Tribunal, método e os parâmetros validados; o campo de lista de ids marcado
com :class:`ImpressaoNaIdentidade` entra pelo sha256 da lista, e o campo de
caminho (:func:`campos_de_caminho`) entra normalizado.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import PurePath
from typing import TYPE_CHECKING, Any, get_args

from .selecao import identificar_selecao

if TYPE_CHECKING:
    from pydantic import BaseModel
    from pydantic.fields import FieldInfo


class ImpressaoNaIdentidade:
    """Marca do campo que entra na busca da pasta só pela impressão: ``Annotated[list[str], ImpressaoNaIdentidade()]``.

    É a do campo que recebe uma lista de ids (``id_cnj``, ``id_processo``),
    que vai a dezenas de milhares: :func:`identidade_da_busca` grava o sha256
    dela (:func:`impressao_dos_itens`), e não a lista. O campo de lista de um
    schema com ``retomada`` leva a marca, ``exclude`` ou entra na lista dos
    filtros de busca da guarda (``tests/schemas/test_retomada_identidade.py``).
    """

    @staticmethod
    def no_campo(campo: FieldInfo) -> bool:
        """``True`` se o campo do schema leva a marca."""
        return any(isinstance(marca, ImpressaoNaIdentidade) for marca in campo.metadata)


def impressao_dos_itens(itens: Iterable[object]) -> str:
    """O sha256 da lista de itens em JSON, em texto: a lista de itens na busca da pasta, sem guardá-la inteira.

    Outra lista (outro item, outra ordem) é outra busca, e a pasta a recusa.
    O item que o JSON não representa (uma data) entra pelo texto dele.
    """
    return hashlib.sha256(json.dumps(list(itens), ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _impressoes_marcadas(inp: BaseModel) -> dict[str, str | None]:
    """A impressão de cada campo de ``inp`` com :class:`ImpressaoNaIdentidade` (e sem ``exclude``).

    O texto só entra como a lista de um item.
    """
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
    """Os campos de ``modelo`` que aceitam um caminho (``str | Path``, como ``diretorio``)."""
    return frozenset(nome for nome, campo in modelo.model_fields.items() if _tem_caminho(campo.annotation))


def normalizar_caminhos(identidade: dict[str, Any], campos: Iterable[str]) -> dict[str, Any]:
    """``identidade`` com o texto de cada campo de caminho na forma normalizada: ``PurePath(valor).as_posix()``.

    A mesma pasta escrita de outro jeito (``"pdfs/"``, ``"./pdfs"``,
    ``Path("pdfs")``) é a mesma busca, com ``/`` em todo sistema (a pasta
    começada no Windows retoma no Linux). O caminho não é resolvido contra a
    pasta atual: ``"pdfs"`` e ``"/abs/pdfs"`` seguem buscas diferentes. O
    texto vazio fica como veio: o raspador o lê como ausente
    (``diretorio or download_path``), e ``PurePath("")`` seria ``"."``, a
    pasta atual. Vale também para a identidade lida do manifesto gravado
    antes da normalização e para o valor de ``extra`` com o nome do campo (o
    ``diretorio`` que o ``cpopg`` do TJSP já põe resolvido, e que fica assim).
    """
    busca = identidade.get("busca")
    if not isinstance(busca, dict):
        return identidade
    normalizados = {
        nome: PurePath(valor).as_posix() for nome in campos if isinstance(valor := busca.get(nome), str) and valor
    }
    return {**identidade, "busca": {**busca, **normalizados}} if normalizados else identidade


def diferencas_da_busca(gravada: dict[str, Any], atual: dict[str, Any], caminhos: Iterable[str]) -> str | None:
    """``None`` se a busca gravada no manifesto é a pedida agora; senão, os campos que diferem, para a mensagem.

    A gravada passa antes por :func:`normalizar_caminhos`: a pasta gravada
    antes da normalização, com ``"pdfs/"``, é a mesma busca de ``Path("pdfs")``.
    """
    gravada = normalizar_caminhos(gravada, caminhos)
    if gravada == atual:
        return None
    campos = [chave for chave in ("tribunal", "metodo") if gravada.get(chave) != atual.get(chave)]
    busca_gravada, busca_atual = gravada.get("busca", {}), atual.get("busca", {})
    campos += sorted(
        chave for chave in busca_gravada.keys() | busca_atual.keys()
        if busca_gravada.get(chave) != busca_atual.get(chave)
    )
    return "parâmetros que diferem: " + ", ".join(campos) if campos else "formato diferente"


def identidade_da_busca(
    inp: BaseModel, *, tribunal: str, metodo: str, extra: dict[str, Any] | None = None
) -> dict[str, Any]:
    """A busca que a pasta guarda: tribunal, método e os parâmetros validados, sem a própria ``retomada``.

    A seleção ``paginas`` entra na forma canônica (``paginas=3`` e
    ``range(1, 4)`` são a mesma), e a pasta só retoma a mesma seleção. O
    campo com :class:`ImpressaoNaIdentidade` entra pelo sha256 da lista
    (o id só, como a lista dele). ``extra`` acrescenta à busca o que não
    está no schema (as chaves dos itens de uma tabela de entrada, por
    exemplo), em JSON. O campo que guarda uma tabela (``DataFrame``) não
    entra: quem a recebe põe em ``extra`` as colunas que identificam os itens
    dela. O campo com o nome de uma chave de ``extra`` também não: o valor de
    ``extra`` toma o lugar dele. O campo de caminho (``diretorio``) entra
    normalizado (:func:`normalizar_caminhos`).
    """
    extra = {**_impressoes_marcadas(inp), **(extra or {})}
    tabelas = {nome for nome, valor in inp if hasattr(valor, "columns") and hasattr(valor, "itertuples")}
    busca = inp.model_dump(mode="json", exclude={"retomada", "paginas", *tabelas, *extra})
    busca["paginas"] = identificar_selecao(getattr(inp, "paginas_normalizadas", None))
    busca.update(extra)
    return normalizar_caminhos({"tribunal": tribunal, "metodo": metodo, "busca": busca}, campos_de_caminho(type(inp)))
