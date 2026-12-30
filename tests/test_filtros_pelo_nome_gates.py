"""Gates dos filtros pelo nome da opção e da regra de uma data só, em ``courts/`` e ``aggregators/``.

Regra: o filtro que
recebe o nome de uma opção do formulário ou de um catálogo e manda ao portal o
valor dela resolve o nome por :class:`~juscraper.common.opcoes.Opcoes`; o filtro
de nomes que aceita vários aceita também um nome solto
(:data:`~juscraper.schemas.NomeOuLista`); e o portal que tem um intervalo de
datas só herda :class:`~juscraper.schemas.UmaDataSoMixin`. Os gates reprovam:

* **Resolvedor próprio.** ``difflib`` (as sugestões do nome desconhecido) e
  :func:`~juscraper.common.texto.chave_de_comparacao` (a comparação sem acento,
  caixa e espaços) usados num raspador. O uso que não resolve nome de opção fica
  em :data:`PERMITIDOS`, pelo escopo, com o motivo.
* **Cópia da regra de uma data só.** O ``if`` que lê ``data_julgamento_*`` e
  ``data_publicacao_*`` (direto ou por um nome atribuído deles, na mesma
  função) e levanta.
* **Filtro de nomes só de lista.** O campo de ``Input*`` registrado que aceita
  lista, com :data:`~juscraper.schemas.SemItemVazio`, e não aceita texto; o de
  ids, códigos ou valores de domínio fica em :data:`SO_LISTA`, com o motivo.
* **Filtro de texto sem conferência nem limite declarado.** O campo de
  ``Input*`` registrado que aceita texto, de um valor ou de vários, diz na
  ``Field(description=...)`` o que acontece com o nome que não existe:
  :data:`~juscraper.common.opcoes.PELO_NOME_DA_OPCAO` (conferido na lista do
  portal), :data:`~juscraper.common.opcoes.SEM_CONFERENCIA` (o limite
  declarado) ou a coluna ``id`` de um ``listar_*``. O que não recebe nome de
  opção (texto livre, número, id, código, valor que o schema confere) fica em
  :data:`NAO_E_NOME`, com o motivo.

Fragilidades conhecidas: o gate de resolvedor vê só os dois nomes (a
comparação com ``.casefold()`` ou ``sem_acento`` passa, e a revisão cobre); o
da data, só o ``if`` com ``raise`` na mesma função (o ``model_validator`` que
chama outra função para comparar passa); o de lista não sabe se o campo é de
nomes, e o campo novo de ids que só aceita lista entra em :data:`SO_LISTA`; o
de texto confia na marca da descrição, e o teste de cada raspador é que mostra
a conferência antes da busca (``test_filtros_conferidos_contract.py`` e os
contratos de filtros dos demais).
"""
from __future__ import annotations

import ast

import pytest
from pydantic import BaseModel, Field
from pydantic.fields import FieldInfo

from juscraper.common.opcoes import PELO_NOME_DA_OPCAO, SEM_CONFERENCIA
from juscraper.schemas import SemItemVazio
from tests._ast_do_pacote import achados_nos_raspadores, importa_modulo, nome_de, nos_com_escopo, nos_da_arvore
from tests.schemas._filtro_de_lista_sem_item_vazio import CAMPOS_DE_LISTA, _tem_str, _tipos_de_entrada
from tests.schemas._registro import resolve, schemas_mapeados

#: Usos de ``chave_de_comparacao`` em raspadores que não resolvem nome de opção:
#: ``(caminho relativo a src/juscraper, escopo) -> motivo``.
PERMITIDOS: dict[tuple[str, str], str] = {
    ("courts/trf3/cjsg_download.py", "_chave_orgao"): (
        "a chave do órgão (com a troca de '1a. seção'), passada a Opcoes por chave="
    ),
    ("courts/trf3/cjsg_schemas.py", "_caso_com_letra_ou_numero"): (
        "recusa no schema, antes do formulário, o trecho sem letra nem número"
    ),
    ("courts/tjrs/schemas.py", "InputCJSGTJRS._normalizar_secao"): (
        "a seção é Literal; a chave a leva ao valor do Literal, que recusa o resto"
    ),
    ("courts/stf/estatisticas.py", "_Tabela.titulo"): "acha a tabela pelo título, lido no arquivo do STF",
    ("courts/_esaj/outro_sistema.py", "avisar_copias_paradas"): (
        "reconhece a movimentação da mudança de sistema na resposta, não um nome digitado"
    ),
    ("courts/tjpr/parse.py", "<módulo>"): "lê a ementa pendente na resposta, não um nome digitado",
    ("courts/tjpr/parse.py", "_ementa_pendente"): "lê a ementa pendente na resposta, não um nome digitado",
}

#: Campos de lista sem texto solto: ``"Classe.campo" -> motivo``.
SO_LISTA: dict[str, str] = {
    "InputListarJusticaEmNumerosCNJ.ano": "anos (int), e o ano solto também vale",
    "InputCJSGTJRO.instancia": "1 ou 2, que o schema confere (int ou str)",
    "InputListarProcessosDataJud.assunto": "códigos TPU (int ou str)",
    "InputContarProcessosDataJud.assunto": "códigos TPU (int ou str)",
    "InputListarProcessosDataJud.movimentos_codigo": "códigos TPU inteiros",
    "InputContarProcessosDataJud.movimentos_codigo": "códigos TPU inteiros",
}

_ID_DO_PORTAL = "id ou código do portal, e não nome"
_CONFERIDO = "valor de uma lista fixa, que o schema confere"
_NUMERO = "número de processo"
_TEXTO = "texto livre, que o portal busca"

#: Campos de texto que não recebem nome de opção: ``"campo"``, em qualquer schema, ou ``"Classe.campo"`` -> motivo.
#: O nome que serve a filtro de nome em outro tribunal (``classe``, ``relator``) só entra com a classe.
NAO_E_NOME: dict[str, str] = {
    "pesquisa": _TEXTO,
    "ementa": _TEXTO,
    "indexacao": _TEXTO,
    "legislacao": _TEXTO,
    "nome_parte": "nome de pessoa, sem lista possível",
    "outro_nome_parte": "nome de pessoa, sem lista possível",
    "nome_representante": "nome de pessoa, sem lista possível",
    "numero_processo": _NUMERO,
    "numero_processo_sintetico": _NUMERO,
    "numero_recurso": _NUMERO,
    "numero_historico": _NUMERO,
    "numero_classe": _NUMERO,
    "id_processo": _NUMERO,
    "InputCJSGTJSC.processo": _NUMERO,
    "InputCJSGTRF2.processo": _NUMERO,
    "InputCJSGTRF4.processo": _NUMERO,
    "InputCJPGTRF4.processo": _NUMERO,
    "cpf_cnpj_parte": "documento de pessoa",
    "cpf_representante": "documento de pessoa",
    "oab_representante": "número de inscrição",
    "id": _ID_DO_PORTAL,
    "uuid": _ID_DO_PORTAL,
    "href": _ID_DO_PORTAL,
    "id_fonte_dados_codex": _ID_DO_PORTAL,
    "id_assunto_judicial": _ID_DO_PORTAL,
    "id_classe": _ID_DO_PORTAL,
    "InputPesquisaPdpj.id_orgao_julgador": _ID_DO_PORTAL,
    "InputContarPdpj.id_orgao_julgador": _ID_DO_PORTAL,
    "InputCJSGTJRS.assunto": _ID_DO_PORTAL,
    "InputCJSGTJPE.classe": "código do CNJ, conferido na lista do formulário",
    "InputCJSGTJPE.assunto": "código do CNJ, conferido na lista do formulário",
    "InputListarProcessosDataJud.classe": "código da TPU, e não nome",
    "InputContarProcessosDataJud.classe": "código da TPU, e não nome",
    "InputListarProcessosDataJud.tribunal": _CONFERIDO,
    "InputContarProcessosDataJud.tribunal": _CONFERIDO,
    "InputListarDecisoesFalcao.colecao": _CONFERIDO,
    "InputContarPorTribunalFalcao.colecao": _CONFERIDO,
    "InputListarDecisoesFalcao.ordenacao": _CONFERIDO,
    "InputCJSGTSE.tribunal": _CONFERIDO,
    "InputCJSGTJGO.id_instancia": _CONFERIDO,
    "InputCJSGTJGO.id_area": _CONFERIDO,
    "InputCJSGTJGO.id_serventia_subtipo": _CONFERIDO,
    "InputCJSGTJRJ.ano_inicio": "ano",
    "InputCJSGTJRJ.ano_fim": "ano",
    "InputCJSGTRF3.sistema_interamericano": "ID ou trecho do nome, conferido no formulário, que levanta sem casar",
    "InputCJSGTJPA.origem": "filtro deprecado, conferido pelo nome no schema",
    "InputListarProcessosDataJud.assunto": "códigos da TPU, e não nomes",
    "InputContarProcessosDataJud.assunto": "códigos da TPU, e não nomes",
    "diretorio": "pasta do usuário",
    "retomada": "pasta do usuário",
    "token": "credencial",
    "navegador": "navegador do login",
}

#: O que a descrição do filtro de texto traz: conferido na lista, limite declarado ou id que um ``listar_*`` lista.
_MARCAS = (PELO_NOME_DA_OPCAO, SEM_CONFERENCIA, "oluna ``id`` de ``listar_")

_RESOLVEDOR = frozenset({"chave_de_comparacao", "get_close_matches", "difflib"})


def _uso_de_resolvedor(no: ast.AST) -> str | None:
    """``"difflib"`` no import dele; o nome de :data:`_RESOLVEDOR` lido em ``no``; ``None`` no resto."""
    if importa_modulo(no, "difflib"):
        return "difflib"
    if isinstance(no, (ast.Name, ast.Attribute)) and nome_de(no) in _RESOLVEDOR:
        return nome_de(no)
    return None


def resolvedores(arvore: ast.Module) -> list[tuple[int, str, str]]:
    """``(linha, escopo, nome)`` de cada uso de ``difflib`` ou ``chave_de_comparacao`` em ``arvore``.

    Conta o nome lido (``Name``/``Attribute``) e o ``import`` de ``difflib``; a
    importação de ``chave_de_comparacao`` não conta, só o uso.
    """
    return [
        (no.lineno, escopo, nome)
        for escopo, no, _ in nos_com_escopo(arvore)
        if isinstance(no, ast.stmt | ast.expr) and (nome := _uso_de_resolvedor(no)) is not None
    ]


def _datas_lidas(no: ast.AST, nomes: dict[str, set[str]]) -> set[str]:
    """``"julgamento"``/``"publicacao"`` que ``no`` lê, direto ou por um nome de ``nomes``."""
    lidas: set[str] = set()
    for filho in ast.walk(no):
        if isinstance(filho, ast.Attribute):
            if filho.attr.startswith("data_julgamento_"):
                lidas.add("julgamento")
            if filho.attr.startswith("data_publicacao_"):
                lidas.add("publicacao")
        elif isinstance(filho, ast.Name):
            lidas |= nomes.get(filho.id, set())
    return lidas


def _nomes_das_datas(funcao: ast.AST) -> dict[str, set[str]]:
    """Os nomes atribuídos em ``funcao`` a partir de uma data, com as datas que cada um lê."""
    nomes: dict[str, set[str]] = {}
    for no in ast.walk(funcao):
        if isinstance(no, ast.Assign) and (lidas := _datas_lidas(no.value, nomes)):
            for alvo in no.targets:
                if isinstance(alvo, ast.Name):
                    nomes[alvo.id] = nomes.get(alvo.id, set()) | lidas
    return nomes


def _levanta(no: ast.If) -> bool:
    return any(isinstance(filho, ast.Raise) for corpo in no.body for filho in ast.walk(corpo))


def copias_da_regra_de_datas(arvore: ast.Module) -> list[int]:
    """As linhas dos ``if`` que leem as duas datas e levantam (a regra de :class:`UmaDataSoMixin`)."""
    funcoes = [no for no in nos_da_arvore(arvore) if isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef)]
    return [
        no.lineno
        for funcao in funcoes
        for nomes in (_nomes_das_datas(funcao),)
        for no in ast.walk(funcao)
        if isinstance(no, ast.If) and _datas_lidas(no.test, nomes) == {"julgamento", "publicacao"} and _levanta(no)
    ]


def test_nenhum_resolvedor_de_nome_fora_do_comum():
    achados = achados_nos_raspadores(resolvedores, pistas=tuple(_RESOLVEDOR))
    fora = [
        (caminho, linha, escopo, nome)
        for caminho, lista in achados.items()
        for linha, escopo, nome in lista
        if (caminho, escopo) not in PERMITIDOS
    ]
    assert not fora, (
        "Filtro pelo nome da opção resolve por juscraper.common.opcoes.Opcoes, e não com difflib ou "
        f"chave_de_comparacao no raspador: {fora}"
    )


def test_permitidos_ainda_valem():
    achados = achados_nos_raspadores(resolvedores, pistas=tuple(_RESOLVEDOR))
    usados = {(caminho, escopo) for caminho, lista in achados.items() for _, escopo, _ in lista}
    assert set(PERMITIDOS) <= usados, f"Exceções sem uso, a retirar: {set(PERMITIDOS) - usados}"


def test_regra_de_uma_data_so_so_no_mixin():
    achados = achados_nos_raspadores(copias_da_regra_de_datas, pistas=("data_julgamento_",))
    assert not achados, (
        "O portal com um intervalo de datas só herda juscraper.schemas.UmaDataSoMixin, sem cópia da regra: "
        f"{achados}"
    )


def _so_lista() -> set[str]:
    """Os campos de lista com :data:`SemItemVazio` (de :data:`CAMPOS_DE_LISTA`) que não aceitam texto solto."""
    campos = set()
    for caso in CAMPOS_DE_LISTA:
        schema, campo = caso.values
        info = schema.model_fields[campo]
        if any(meta is SemItemVazio for meta in info.metadata) and not any(map(_tem_str, _tipos_de_entrada(info))):
            campos.add(f"{schema.__name__}.{campo}")
    return campos


def test_filtro_de_lista_aceita_um_nome_solto():
    """O filtro de nomes que aceita vários aceita também um: ``relator="Fulano"`` como ``["Fulano"]``."""
    so_lista = _so_lista()
    assert so_lista == set(SO_LISTA), (
        "Filtro de nomes que aceita lista usa juscraper.schemas.NomeOuLista, que aceita também o nome solto; "
        f"campo de ids ou códigos vai em SO_LISTA com o motivo. Sem texto: {sorted(so_lista - set(SO_LISTA))}; "
        f"exceções que não valem mais: {sorted(set(SO_LISTA) - so_lista)}"
    )


def _aceita_texto(info: FieldInfo) -> bool:
    """O campo recebe texto, solto ou em lista."""
    return any(_tem_str(tipo) or "list[str]" in str(tipo) for tipo in _tipos_de_entrada(info))


def sem_conferencia_nem_limite(schema: type[BaseModel]) -> list[str]:
    """Os campos de texto de ``schema`` sem nenhuma das :data:`_MARCAS` na descrição, fora os de data."""
    return [
        campo
        for campo, info in schema.model_fields.items()
        if not campo.startswith("data_")
        and _aceita_texto(info)
        and not any(marca in (info.description or "") for marca in _MARCAS)
    ]


def _entradas() -> dict[str, type[BaseModel]]:
    """Os ``Input*`` registrados, pelo nome."""
    schemas = {mapeado.classe: resolve(mapeado.modulo, mapeado.classe) for mapeado in schemas_mapeados()}
    return {nome: schema for nome, schema in schemas.items() if nome.startswith("Input")}


def test_filtro_de_texto_confere_o_nome_ou_declara_o_limite():
    sem_marca = {
        (nome, campo): {campo, f"{nome}.{campo}"} & set(NAO_E_NOME)
        for nome, schema in _entradas().items()
        for campo in sem_conferencia_nem_limite(schema)
    }
    faltam = sorted(f"{nome}.{campo}" for (nome, campo), motivos in sem_marca.items() if not motivos)
    assert not faltam, (
        "Filtro que recebe o nome de uma opção confere o nome na lista do portal antes da busca (Opcoes, "
        "juscraper.utils.catalogo) e diz PELO_NOME_DA_OPCAO na descrição; sem lista a consultar, diz SEM_CONFERENCIA; "
        "o que não é nome vai em NAO_E_NOME, com o motivo. "
        f"Ver 'Filtro pelo nome da opção' no CONTRIBUTING.md: {faltam}"
    )
    sem_uso = set(NAO_E_NOME) - {motivo for motivos in sem_marca.values() for motivo in motivos}
    assert not sem_uso, f"Exceções sem uso, a retirar de NAO_E_NOME: {sorted(sem_uso)}"


class _FiltroDeValorUnico(BaseModel):
    sem_descricao: str | None = None
    com_descricao: str | None = Field(default=None, description="Nome exato, como na lista do formulário.")
    de_lista: list[str] | None = None
    conferido: str | None = Field(default=None, description=f"Nome, {PELO_NOME_DA_OPCAO}.")
    com_limite: str | None = Field(default=None, description=f"Nome, {SEM_CONFERENCIA}.")
    id_listado: str | None = Field(default=None, description="A coluna ``id`` de ``listar_classes()``.")
    pagina: int = 1


def test_gate_de_texto_pega_o_filtro_de_valor_unico():
    assert sem_conferencia_nem_limite(_FiltroDeValorUnico) == ["sem_descricao", "com_descricao", "de_lista"]


@pytest.mark.parametrize(
    "codigo",
    [
        "def f(inp):\n    if inp.data_julgamento_inicio and inp.data_publicacao_fim:\n        raise ValueError\n",
        (
            "def f(self):\n    j = self.data_julgamento_inicio or self.data_julgamento_fim\n"
            "    p = self.data_publicacao_inicio\n    if j and p:\n        raise ValueError('x')\n"
        ),
    ],
)
def test_gate_de_datas_pega_a_copia(codigo: str):
    assert copias_da_regra_de_datas(ast.parse(codigo))


@pytest.mark.parametrize(
    "codigo",
    [
        # Escolher o par que vai ao portal não é a regra.
        "def f(inp):\n    p = inp.data_publicacao_inicio\n    return p or inp.data_julgamento_inicio\n",
        # O TJPA levanta só pela data de julgamento e avisa pela de publicação.
        (
            "def f(self):\n    i = self.data_julgamento_inicio\n    if i:\n        raise ValueError\n"
            "    if self.data_publicacao_inicio:\n        avisar('x')\n"
        ),
    ],
)
def test_gate_de_datas_deixa_o_resto(codigo: str):
    assert not copias_da_regra_de_datas(ast.parse(codigo))


@pytest.mark.parametrize(
    "codigo",
    [
        "import difflib\n",
        "from difflib import get_close_matches\n",
        "def f(n, ops):\n    return [o for o in ops if chave_de_comparacao(o) == chave_de_comparacao(n)]\n",
    ],
)
def test_gate_de_resolvedor_pega_o_proprio(codigo: str):
    assert resolvedores(ast.parse(codigo))


def test_gate_de_resolvedor_ignora_o_import_da_chave():
    assert not resolvedores(ast.parse("from juscraper.common.texto import chave_de_comparacao\n"))
