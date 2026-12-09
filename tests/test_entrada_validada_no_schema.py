"""Gate: client e download não recusam nem avisam sobre a entrada já validada pelo schema.

Regra em ``CONTRIBUTING.md`` > **Schemas pydantic** > **A validação de entrada
fica no schema**. Depois que o método público monta o ``inp`` pelo schema, o
``raise ValueError`` ou ``raise TypeError`` decidido sobre um campo dele é
regra de entrada fora do schema: vai para um ``field_validator`` ou
``model_validator``, onde sai como ``ValidationError``. Era assim no Falcão
(``resume`` sem ``checkpoint_dir``, ``data_juntada_fim`` antes do piso), no
PDPJ (``with_text`` e ``with_binary`` desligados) e no TJMG (tamanho do número
do ``cposg``) até o PR desta regra. O aviso de entrada (``avisar(...)`` ou
``warnings.warn(...)``) segue a mesma regra e sai do validator: era assim o
``diretorio`` sem ``download_pecas`` do PJe, dos TRFs e do TJPE até o PR do
:class:`~juscraper.schemas.DownloadPecasMixin`.

O gate lê cada função de ``courts/`` e ``aggregators/`` e marca como derivado
de ``inp`` todo nome atribuído a partir de ``inp.<campo>`` ou de outro nome
derivado; a função aninhada herda os derivados de quem a contém. A
atribuição que passa por uma requisição (chamada com ``request`` no nome, como
``request_fn`` e ``_request_with_retry``) não deriva: o que volta é resposta do
portal, cujo erro fica no download. Reprova o ``if`` cujo teste lê
``inp.<campo>`` ou um nome derivado e cujo corpo levanta ``ValueError`` ou
``TypeError`` ou chama ``avisar`` ou ``warnings.warn``. Os métodos dos modelos pydantic leem ``self``, e não ``inp``, e
ficam de fora.

Limites conhecidos: só o nome ``inp`` é seguido. A regra sobre o argumento
cru do método, antes do schema (o ``core`` do TJES, o ``tribunal`` do
DataJud até o PR desta regra), e o argumento que nenhum schema declara
(``diretorio`` do Falcão e do ``cpopg_download``/``cposg_download`` do TJSP) não passam por ``inp`` e escapam; o
mesmo vale para o ajudante que recebe o campo já lido como argumento com
outro nome (o ``_pasta_das_pecas`` de ``core/base.py`` recebia ``diretorio`` e
``download_pecas`` assim; o contrato de cada família confere que sai um aviso
só). A revisão cobre esses casos.
"""
from __future__ import annotations

import ast
import functools
from collections.abc import Iterator

import pytest

from tests._ast_do_pacote import Funcao, arvores_do_pacote, nome_chamado, nome_qualificado, nos_com_escopo

_ERROS_DE_ENTRADA = frozenset({"ValueError", "TypeError"})
_AVISOS = frozenset({"avisar", "warn"})

#: ``caminho::função if <teste>`` que levanta ou avisa sobre algo derivado de ``inp`` sem ser regra da entrada.
PERMITIDOS: dict[str, str] = {
    "aggregators/falcao/_avisos.py::avisar_ordem_instavel if inp.ordenacao in (None, 'mais_relevante')": (
        "aviso sobre a coleta, e não sobre a entrada: sai só nos caminhos que juntam páginas "
        "(o schema não sabe se a busca vai paginar)"
    ),
    "aggregators/falcao/client.py::FalcaoScraper._baixar if _checkpoint.pasta_antiga(inp.retomada)": (
        "estado do disco: a pasta de retomada no formato antigo, lida no disco"
    ),
    "courts/stf/client.py::STFScraper.listar_decisoes if pasta_legada(inp.retomada)": (
        "estado do disco: a pasta de retomada no formato antigo, lida no disco"
    ),
}


def _le_inp(no: ast.AST, derivados: set[str]) -> bool:
    for filho in ast.walk(no):
        if isinstance(filho, ast.Attribute) and isinstance(filho.value, ast.Name) and filho.value.id == "inp":
            return True
        if isinstance(filho, ast.Name) and filho.id in derivados:
            return True
    return False


def _requisita(no: ast.AST) -> bool:
    """Há chamada com ``request`` no nome: o valor é resposta do portal, não entrada."""
    return any(
        isinstance(filho, ast.Call) and "request" in (nome_chamado(filho) or "").lower() for filho in ast.walk(no)
    )


def _sem_aninhadas(funcao: Funcao) -> Iterator[ast.AST]:
    """Os nós do corpo de ``funcao``, sem descer nas funções aninhadas, que têm escopo próprio."""
    pendentes: list[ast.AST] = list(funcao.body)
    while pendentes:
        no = pendentes.pop()
        yield no
        if not isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            pendentes.extend(ast.iter_child_nodes(no))


def _derivados_de_inp(funcao: Funcao, herdados: frozenset[str]) -> set[str]:
    """Nomes atribuídos na função a partir de ``inp.<campo>`` ou de outro nome derivado."""
    derivados = set(herdados)
    atribuicoes = [
        (destinos, no.value)
        for no in _sem_aninhadas(funcao)
        if isinstance(no, (ast.Assign, ast.AnnAssign)) and no.value is not None and not _requisita(no.value)
        for destinos in [no.targets if isinstance(no, ast.Assign) else [no.target]]
    ]
    while True:
        novos = {
            alvo.id
            for destinos, valor in atribuicoes
            if _le_inp(valor, derivados)
            for destino in destinos
            for alvo in ast.walk(destino)
            if isinstance(alvo, ast.Name) and alvo.id not in derivados
        }
        if not novos:
            return derivados
        derivados |= novos


def _recusa_ou_avisa(corpo: list[ast.stmt]) -> bool:
    """O corpo levanta ``ValueError``/``TypeError`` ou chama ``avisar``/``warnings.warn`` direto."""
    for instrucao in corpo:
        if isinstance(instrucao, ast.Expr) and nome_chamado(instrucao.value) in _AVISOS:
            return True
        if not isinstance(instrucao, ast.Raise) or instrucao.exc is None:
            continue
        excecao = instrucao.exc.func if isinstance(instrucao.exc, ast.Call) else instrucao.exc
        if isinstance(excecao, ast.Name) and excecao.id in _ERROS_DE_ENTRADA:
            return True
    return False


@functools.cache
def recusas(arvore: ast.Module, caminho: str) -> tuple[tuple[str, int], ...]:
    """``(caminho::função if <teste>, linha)`` de cada recusa decidida sobre o ``inp`` validado.

    Em cache: os dois testes do pacote leem as mesmas recusas.
    """
    achados: list[tuple[str, int]] = []
    derivados_por_funcao: dict[ast.AST, set[str]] = {}
    for escopo, no, contendo in nos_com_escopo(arvore):
        if not isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        herdados = frozenset(derivados_por_funcao.get(contendo, set())) if contendo is not None else frozenset()
        derivados = derivados_por_funcao[no] = _derivados_de_inp(no, herdados)
        achados.extend(
            (f"{caminho}::{nome_qualificado(escopo, no)} if {ast.unparse(teste.test)}", teste.lineno)
            for teste in _sem_aninhadas(no)
            if isinstance(teste, ast.If) and _le_inp(teste.test, derivados) and _recusa_ou_avisa(teste.body)
        )
    return tuple(sorted(achados, key=lambda achado: achado[1]))


def violacoes(arvore: ast.Module, caminho: str) -> list[str]:
    """``caminho::função:linha`` de cada recusa fora de :data:`PERMITIDOS`."""
    return [
        f"{chave.split(' if ', 1)[0]}:{linha}" for chave, linha in recusas(arvore, caminho) if chave not in PERMITIDOS
    ]


def _do_pacote() -> dict[str, ast.Module]:
    """As árvores de ``courts/`` e ``aggregators/``, onde ficam os clients e os downloads."""
    return {
        caminho: arvore
        for caminho, arvore in arvores_do_pacote().items()
        if caminho.startswith(("courts/", "aggregators/"))
    }


def test_client_e_download_nao_recusam_o_inp_validado():
    achados = [achado for caminho, arvore in _do_pacote().items() for achado in violacoes(arvore, caminho)]
    assert not achados, (
        "Recusa de entrada fora do schema; mova a regra para um validator do schema "
        "(CONTRIBUTING.md > Schemas pydantic > A validação de entrada fica no schema):\n" + "\n".join(achados)
    )


def test_permitidos_ainda_existem():
    """Entrada de ``PERMITIDOS`` que não acha mais nada sai da lista."""
    achados = {chave for caminho, arvore in _do_pacote().items() for chave, _ in recusas(arvore, caminho)}
    assert set(PERMITIDOS) <= achados, sorted(set(PERMITIDOS) - achados)


_ANTIGOS = '''
class Falcao:
    def _baixar(self, inp):
        if inp.checkpoint_dir is None:
            if inp.resume:
                raise ValueError("resume=True exige checkpoint_dir.")

    def _validar_input(self, inp):
        fim = inp.data_juntada_fim
        if inp.data_juntada_inicio is None and fim is not None and fim < PISO:
            raise ValueError("antes do piso")

def download_documents(inp):
    conteudos = Conteudos(texto=inp.with_text, binario=inp.with_binary)
    if not conteudos.texto and not conteudos.binario:
        raise ValueError("Pelo menos um")

def _coerce_id_cnj(inp):
    raw = inp.id_cnj if isinstance(inp.id_cnj, list) else [inp.id_cnj]
    numeros = [clean_cnj(c) for c in raw]
    invalid = [n for n in numeros if len(n) not in (17, 20)]
    if invalid:
        raise ValueError("17 ou 20")

def validar_combinacoes(inp):
    tem_julgamento = bool(inp.data_julgamento_inicio)
    tem_publicacao = bool(inp.data_publicacao_inicio)
    if tem_julgamento and tem_publicacao:
        raise ValueError("um só tipo de data")

def externa(inp):
    fim = inp.data_fim
    def interna():
        if fim is None:
            raise TypeError("aninhada herda os derivados")

def _consulta(inp):
    if inp.diretorio is not None and not inp.download_pecas:
        avisar("diretorio sem download_pecas")
    if inp.diretorio is not None and not inp.download_pecas:
        warnings.warn("diretorio sem download_pecas", UserWarning)
'''

_PERMITIDOS = '''
def cjsg_download(inp, request_fn):
    def _fetch_page(pagina):
        payload = {"filtro": inp.pesquisa, "pagina": pagina}
        resp = request_fn("POST", URL, json=payload)
        data = exigir_json(resp, dict)
        if "errors" in data:
            raise ValueError("erro do portal")

def baixar(inp, resp):
    dados = resp.json()
    if dados.get("status") != "ok":
        raise ValueError("resposta do portal")
    if inp.paginas is None:
        raise PaginaInesperadaError("outro tipo de erro")

class InputX(BaseModel):
    @model_validator(mode="after")
    def _regra(self):
        if self.resume and self.checkpoint_dir is None:
            raise ValueError("no schema")
        return self

def parse(htmls, id_cnj_list):
    if len(htmls) != len(id_cnj_list):
        raise ValueError("argumento do parse, sem schema")

def avisar_falhas(inp, df):
    falhas = df["motivo_falha"].notna()
    if falhas.any():
        avisar("falhas do portal")
'''


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        (
            _ANTIGOS,
            [
                "antigo::Falcao._baixar:5",
                "antigo::Falcao._validar_input:10",
                "antigo::download_documents:15",
                "antigo::_coerce_id_cnj:22",
                "antigo::validar_combinacoes:28",
                "antigo::externa.interna:34",
                "antigo::_consulta:38",
                "antigo::_consulta:40",
            ],
        ),
        (_PERMITIDOS, []),
    ],
    ids=["pega-os-casos-antigos", "deixa-portal-schema-e-parse"],
)
def test_regra_pega_o_padrao_antigo_e_deixa_o_resto(codigo, esperado):
    assert violacoes(ast.parse(codigo), "antigo") == esperado
