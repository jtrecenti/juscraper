"""Gera as páginas que saem do código: a referência, a página de cada tribunal e o corpo da página de filtros.

O ``docs/conf.py`` chama :func:`gerar_tudo` a cada build. As páginas geradas ficam
em ``docs/reference/``, ``docs/tribunais/`` e ``docs/_gerado/``, fora do git
(``docs/.gitignore``): quem edita muda as docstrings, os schemas ou as tabelas
daqui, nunca o arquivo gerado.

O que é publicado vem do registro de :func:`juscraper.scraper`
(``juscraper._SCRAPERS``), e os métodos de cada raspador, da mesma regra da
tabela de cobertura (``scripts/tabela_cobertura.py``). Raspador novo ganha
página sem mexer aqui, mas o teste ``tests/test_docs_referencia.py`` reprova
enquanto ele não tiver nome em :data:`NOMES` e exemplo (notebook ou página própria).
"""

from __future__ import annotations

import hashlib
import importlib
import inspect
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path

DOCS = Path(__file__).resolve().parent
RAIZ = DOCS.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from tests._tooling import carregar_script  # noqa: E402 - depende do sys.path acima

#: Nome completo de cada raspador registrado, como o leitor o conhece.
NOMES: dict[str, str] = {
    "stf": "Supremo Tribunal Federal",
    "tse": "Tribunal Superior Eleitoral",
    "stm": "Superior Tribunal Militar",
    "tjac": "Tribunal de Justiça do Acre",
    "tjal": "Tribunal de Justiça de Alagoas",
    "tjam": "Tribunal de Justiça do Amazonas",
    "tjba": "Tribunal de Justiça da Bahia",
    "tjce": "Tribunal de Justiça do Ceará",
    "tjdft": "Tribunal de Justiça do Distrito Federal e dos Territórios",
    "tjes": "Tribunal de Justiça do Espírito Santo",
    "tjgo": "Tribunal de Justiça de Goiás",
    "tjmg": "Tribunal de Justiça de Minas Gerais",
    "tjms": "Tribunal de Justiça de Mato Grosso do Sul",
    "tjmt": "Tribunal de Justiça de Mato Grosso",
    "tjpa": "Tribunal de Justiça do Pará",
    "tjpb": "Tribunal de Justiça da Paraíba",
    "tjpe": "Tribunal de Justiça de Pernambuco",
    "tjpi": "Tribunal de Justiça do Piauí",
    "tjpr": "Tribunal de Justiça do Paraná",
    "tjrj": "Tribunal de Justiça do Rio de Janeiro",
    "tjrn": "Tribunal de Justiça do Rio Grande do Norte",
    "tjro": "Tribunal de Justiça de Rondônia",
    "tjrr": "Tribunal de Justiça de Roraima",
    "tjrs": "Tribunal de Justiça do Rio Grande do Sul",
    "tjsc": "Tribunal de Justiça de Santa Catarina",
    "tjsp": "Tribunal de Justiça de São Paulo",
    "tjto": "Tribunal de Justiça do Tocantins",
    "trf1": "Tribunal Regional Federal da 1ª Região",
    "trf2": "Tribunal Regional Federal da 2ª Região",
    "trf3": "Tribunal Regional Federal da 3ª Região",
    "trf4": "Tribunal Regional Federal da 4ª Região",
    "trf5": "Tribunal Regional Federal da 5ª Região",
    "trf6": "Tribunal Regional Federal da 6ª Região",
    "cnj": "Conselho Nacional de Justiça, os dados e os atos normativos que ele publica",
    "comunica_cnj": "Comunica, as comunicações processuais publicadas pelos tribunais (CNJ)",
    "datajud": "DataJud, a base nacional de dados processuais do CNJ",
    "falcao": "Falcão, a busca de jurisprudência da Justiça do Trabalho (TST e TRTs)",
    "jusbr": "Jus.br, o portal nacional de consulta processual do CNJ",
    "pdpj": "PDPJ, a Plataforma Digital do Poder Judiciário (base nacional de processos)",
}

#: Raspadores cujo exemplo é uma página escrita à mão, e não um notebook.
PAGINA_PROPRIA: dict[str, str] = {
    # A coleta do STF leva horas e se retoma de uma pasta; um notebook com saídas gravadas não mostra isso.
    "stf": "stf",
    # O exemplo é uma base inteira, baixada uma vez, e não uma busca.
    "cnj": "cnj",
}


@dataclass(frozen=True)
class Tipo:
    """Grupo de métodos com o mesmo papel, como aparece no diagrama de cada tribunal."""

    titulo: str
    saida: str


TIPOS: dict[str, Tipo] = {
    # Títulos curtos: o Mermaid não reserva espaço para o título que quebra de linha, e as caixas o cobrem.
    "busca": Tipo("Buscar", "Tabela com os resultados"),
    "processo": Tipo("Abrir pelo número", "Tabela com os dados dos processos"),
    "contagem": Tipo("Contar resultados", "Contagens, sem a lista"),
    "dados": Tipo("Baixar dados publicados", "Tabela com os dados"),
    "arquivo": Tipo("Baixar arquivos", "Arquivos (PDF ou HTML) numa pasta"),
}

#: Método -> (rótulo curto, tipo). A descrição completa sai da primeira linha da docstring.
METODOS: dict[str, tuple[str, str]] = {
    "cjsg": ("Jurisprudência (acórdãos)", "busca"),
    "cjsg_ementa": ("Ementas de acórdãos", "busca"),
    "cjpg": ("Sentenças de 1ª instância", "busca"),
    "listar_decisoes": ("Decisões", "busca"),
    "listar_noticias": ("Notícias do tribunal", "busca"),
    "listar_informativos": ("Julgados dos Informativos", "dados"),
    "listar_processos": ("Processos", "busca"),
    "listar_comunicacoes": ("Comunicações processuais", "busca"),
    "listar_diario": ("Diário da Justiça eletrônico", "busca"),
    "listar_sessoes": ("Sessões de julgamento", "busca"),
    "pautas": ("Pautas de julgamento", "busca"),
    "pesquisa": ("Processos por filtros", "busca"),
    "cpopg": ("Processo de 1ª instância", "processo"),
    "cposg": ("Processo de 2ª instância", "processo"),
    "vinculos": ("Processos ligados (recursos, cumprimentos de sentença)", "processo"),
    "existe": ("O processo existe?", "processo"),
    "movimentacoes": ("Movimentações", "processo"),
    "movimentos": ("Movimentações", "processo"),
    "partes": ("Partes", "processo"),
    "documentos": ("Lista de documentos", "processo"),
    "consultar_processos": ("Partes, andamentos e decisões", "processo"),
    "listar_audiencias": ("Audiências públicas", "busca"),
    "baixar_documento_audiencia": ("Um documento de audiência pública", "arquivo"),
    "baixar_documentos_audiencias": ("Documentos de audiências públicas", "arquivo"),
    "listar_pecas": ("Lista de peças dos autos", "processo"),
    "contar": ("Quantos processos", "contagem"),
    "contar_decisoes": ("Quantas decisões", "contagem"),
    "listar_estatisticas": ("Estatísticas oficiais", "dados"),
    "listar_justica_em_numeros": ("Base do Justiça em Números", "dados"),
    "listar_indicadores": ("Indicadores da base", "dados"),
    "listar_atos": ("Atos normativos", "busca"),
    "detalhar_atos": ("Texto e ficha dos atos", "dados"),
    "listar_facetas": ("Quantas por classe, ministro e UF", "contagem"),
    "contar_por_tribunal": ("Quantas por tribunal e período", "contagem"),
    "contar_processos": ("Quantos processos", "contagem"),
    "baixar_acordao": ("PDF de um acórdão", "arquivo"),
    "baixar_acordaos": ("PDFs de acórdãos", "arquivo"),
    "baixar_acordao_eproc": ("HTML de um acórdão do eproc", "arquivo"),
    "baixar_acordao_por_processo": ("Acórdão pelo nº do processo", "arquivo"),
    "baixar_acordaos_por_processo": ("Acórdãos pelos nºs dos processos", "arquivo"),
    "baixar_sentenca": ("PDF de uma sentença", "arquivo"),
    "baixar_sentencas": ("PDFs de sentenças", "arquivo"),
    "baixar_inteiro_teor": ("Inteiro teor de uma decisão", "arquivo"),
    "baixar_inteiros_teores": ("Inteiros teores", "arquivo"),
    "baixar_peca": ("PDF de uma peça", "arquivo"),
    "baixar_pecas": ("PDFs das peças", "arquivo"),
    "baixar_modais": ("Documentos das sessões", "arquivo"),
    "download_documents": ("Documentos dos processos", "arquivo"),
}


def ancora(titulo: str) -> str:
    """Âncora de um título: sem acentos, minúsculas e hífen no lugar do resto ("Onde rodar" -> ``onde-rodar``).

    É a regra do ``myst_heading_slug_func`` do ``docs/conf.py``; os testes que conferem
    remissões a seções usam a mesma função.
    """
    sem_acento = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")


@cache
def _tabela_cobertura():  # noqa: ANN202 - módulo carregado do arquivo, sem tipo estático
    return carregar_script("tabela_cobertura", RAIZ / "scripts" / "tabela_cobertura.py")


@dataclass(frozen=True)
class Raspador:
    """Um raspador registrado, com o que as páginas mostram dele."""

    sigla: str
    nome: str
    exibicao: str
    agregador: bool
    classe: type
    metodos: tuple[str, ...]

    @property
    def caminho(self) -> str:
        return f"{self.classe.__module__}.{self.classe.__qualname__}"

    @property
    def exemplo(self) -> str:
        """Documento do exemplo, relativo a ``docs/`` e sem extensão."""
        return PAGINA_PROPRIA.get(self.sigla, f"notebooks/{self.sigla}")


@cache
def raspadores() -> tuple[Raspador, ...]:
    """Os raspadores registrados, na ordem da tabela de cobertura: tribunais, depois agregadores."""
    tabela = _tabela_cobertura()
    grupos = tabela.em_exibicao(tabela.cobertura())
    lista = []
    for grupo in ("tribunais", "agregadores"):
        for item in grupos[grupo]:
            sigla = item["sigla"]
            modulo, nome = tabela.REGISTRO[sigla].split(":")
            classe = getattr(importlib.import_module(modulo), nome)
            lista.append(
                Raspador(
                    sigla=sigla,
                    nome=NOMES[sigla],
                    exibicao=str(item["nome"]),
                    agregador=grupo == "agregadores",
                    classe=classe,
                    metodos=tuple(item["metodos"]),
                )
            )
    return tuple(lista)


def resumo(classe: type, metodo: str) -> str:
    """Primeira frase da docstring do método, como a referência a mostra."""
    doc = inspect.getdoc(getattr(classe, metodo)) or ""
    texto = doc.strip().split("\n\n", 1)[0].replace("\n", " ")
    # A docstring é rST e a célula da tabela é Markdown: papel e ``código`` viram `código`.
    texto = re.sub(r":[\w:]+:`~?([^`<]+?)(?:\s*<[^>]+>)?`", r"`\1`", texto)
    texto = texto.replace("``", "`")
    return texto.replace("|", "\\|")


def _ancora_metodo(raspador: Raspador, metodo: str) -> str:
    return f"{raspador.caminho}.{metodo}"


def _escrever(caminho: Path, texto: str) -> None:
    """Grava só quando muda, para o Sphinx (e o sphinx-autobuild) não refazerem páginas iguais."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if not caminho.exists() or caminho.read_text(encoding="utf-8") != texto:
        caminho.write_text(texto, encoding="utf-8")


# --- diagrama ------------------------------------------------------------------


def diagrama(raspador: Raspador, prefixo_referencia: str) -> str:
    """Diagrama Mermaid: o raspador, os métodos agrupados por tipo e o que cada grupo devolve.

    Cada método é clicável e leva à sua entrada na referência.
    """
    por_tipo: dict[str, list[tuple[str, str]]] = {}
    for metodo in raspador.metodos:
        rotulo, tipo = METODOS.get(metodo, (metodo, "busca"))
        por_tipo.setdefault(tipo, []).append((metodo, rotulo))

    linhas = [
        "flowchart LR",
        f'  S(["jus.scraper(&quot;{raspador.sigla}&quot;)"])',
    ]
    cliques = []
    for tipo, info in TIPOS.items():
        metodos_do_tipo = por_tipo.get(tipo)
        if not metodos_do_tipo:
            continue
        linhas.append(f'  subgraph G_{tipo}["{info.titulo}"]')
        # Os métodos não se ligam entre si: no mesmo nível, LR os empilha (TB os poria lado a lado,
        # e o diagrama largo encolheria até o texto ficar ilegível).
        linhas.append("    direction LR")
        for metodo, rotulo in metodos_do_tipo:
            linhas.append(f'    M_{metodo}["<b>{metodo}</b><br/>{rotulo}"]')
            alvo = f"{prefixo_referencia}#{_ancora_metodo(raspador, metodo)}"
            cliques.append(f'  click M_{metodo} "{alvo}" "Abrir {metodo} na referência"')
        linhas.append("  end")
        linhas.append(f"  S --> G_{tipo}")
        linhas.append(f'  G_{tipo} --> O_{tipo}[/"{info.saida}"/]')
    return "\n".join(linhas + cliques)


# --- página de cada tribunal ------------------------------------------------------


@cache
def _prints() -> dict[tuple[str, str], dict]:
    """O manifesto dos prints (``scripts/capturar_prints_docs.py``), por (sigla, método)."""
    manifesto = DOCS / "_static" / "prints" / "manifesto.json"
    if not manifesto.exists():
        return {}
    entradas = json.loads(manifesto.read_text(encoding="utf-8"))
    if isinstance(entradas, dict):
        entradas = entradas.get("entradas", [])
    return {(e["sigla"], e["metodo"]): e for e in entradas if e.get("arquivo")}


def _figura(entrada: dict) -> list[str]:
    arquivo = Path(entrada["arquivo"]).name
    data = str(entrada.get("data") or entrada.get("data_captura") or "")[:10]
    legenda = entrada.get("legenda", "").rstrip(".")
    fonte = f" Captura de {data}." if data else ""
    return [
        f":::{{figure}} ../_static/prints/{arquivo}",
        f":alt: {legenda}",
        ":width: 100%",
        "",
        f"{legenda}.{fonte} [Abrir o site]({entrada['url']})",
        ":::",
        "",
    ]


def _secao_prints(raspador: Raspador) -> list[str]:
    """Seção de capturas do site para um raspador, vazia quando não há prints."""
    todos_prints = _prints()
    prints = [(m, todos_prints[(raspador.sigla, m)]) for m in raspador.metodos if (raspador.sigla, m) in todos_prints]
    # Página do serviço, sem método correspondente.
    prints += [(m, e) for (s, m), e in todos_prints.items() if s == raspador.sigla and m not in raspador.metodos]
    if not prints:
        return []
    linhas = [
        "## O site que o juscraper consulta",
        "",
        (
            "Os métodos fazem, por você, a mesma consulta que uma pessoa faria nestas páginas. "
            "A diferença é que o resultado já chega organizado numa tabela, pronto para analisar."
        ),
        "",
    ]
    for metodo, entrada in prints:
        if metodo in raspador.metodos:
            titulo = METODOS.get(metodo, (metodo, ""))[0]
            linhas += [f"### `{metodo}`: {titulo}", ""]
        else:
            linhas += ["### Página do serviço", ""]
        linhas += _figura(entrada)
    return linhas


def pagina_tribunal(raspador: Raspador) -> str:
    """Markdown da página do tribunal: o que dá para coletar, prints, diagrama, exemplo e links."""
    r = raspador
    ref = f"../reference/{r.sigla}.md"
    # Minúscula só na primeira letra, e não em sigla ("PDFs de acórdãos" fica como está).
    rotulos = list(
        dict.fromkeys(
            rotulo if rotulo[1:2].isupper() else rotulo[:1].lower() + rotulo[1:]
            for rotulo in (METODOS.get(m, (m, ""))[0] for m in r.metodos)
        )
    )
    oferece = ", ".join(rotulos[:-1]) + " e " + rotulos[-1] if len(rotulos) > 1 else rotulos[0]
    linhas = [
        f"# {r.exibicao}: {r.nome}",
        "",
        (
            f"O que o juscraper coleta do {r.exibicao}: {oferece}. Tudo direto no Python, "
            "sem abrir o site e copiar resultado por resultado. Comece criando o raspador:"
        ),
        "",
        "```python",
        "import juscraper as jus",
        "",
        f'{r.sigla} = jus.scraper("{r.sigla}")',
        "```",
        "",
        "## O que dá para coletar",
        "",
        (
            "Cada caixa do diagrama é um método, ou seja, um comando do raspador. Clique num método para ver "
            "todos os parâmetros dele na referência."
        ),
        "",
        "```{mermaid}",
        diagrama(r, f"../reference/{r.sigla}.html"),
        "```",
        "",
        "| Método | O que faz |",
        "| --- | --- |",
        *[f"| {{py:meth}}`{m} <{_ancora_metodo(r, m)}>` | {resumo(r.classe, m)} |" for m in r.metodos],
        "",
        *_secao_prints(r),
    ]
    exemplo = f"../{r.exemplo}.md" if r.sigla in PAGINA_PROPRIA else f"../{r.exemplo}.ipynb"
    linhas += [
        "## Para continuar",
        "",
        f"- [Exemplo completo]({exemplo}): código e resultados de verdade, passo a passo.",
        f"- [Referência do {r.exibicao}]({ref}): todos os métodos e parâmetros.",
        "- [Filtros](../filtros.md): os filtros que cada busca aceita.",
        (
            "- [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.md): "
            "cuidados antes de analisar os dados."
        ),
        "",
        ":::{toctree}",
        ":hidden:",
        "",
        f"Exemplo <../{r.exemplo}>",
        ":::",
        "",
    ]
    return "\n".join(linhas)


# --- referência ------------------------------------------------------------------


@cache
def _schemas_por_sigla() -> dict[str, list[type]]:
    """Os schemas de entrada de cada sigla, pelo registro dos pares (raspador, método, schema)."""
    from tests.schemas._registro import schemas_mapeados  # noqa: PLC0415 - registro dos testes, só no build

    por_sigla: dict[str, dict[type, None]] = {}
    for par in schemas_mapeados():
        por_sigla.setdefault(par.sigla, {})[par.schema] = None
    return {sigla: list(schemas) for sigla, schemas in por_sigla.items()}


def _membros(schema: type) -> list[str]:
    """Opções que publicam os campos do schema, próprios e herdados, e mais nada.

    Sem a lista, o autodoc só publica os campos declarados na própria classe. O ``:inherited-members:``
    traria os herdados, mas também as constantes, as propriedades e os métodos das classes de base, que
    não são parâmetros.
    """
    campos = schema.model_fields  # type: ignore[attr-defined]  # todo schema do registro é um BaseModel
    return [
        f"   :members: {', '.join(campos)}",
        # O autodoc junta estes dois à lista por causa do ``autodoc_class_signature = "separated"`` do conf.py.
        "   :exclude-members: __init__, __new__",
    ]


def pagina_referencia(raspador: Raspador, indexados: set[type]) -> str:
    """Markdown da referência de um raspador: a classe, com os herdados, e os schemas de entrada."""
    r = raspador
    linhas = [
        f"# {r.exibicao}: `{r.classe.__name__}`",
        "",
        (
            f"Referência completa do raspador do {r.exibicao}. Para uma visão geral, com exemplos e "
            f"imagens do site, veja a [página do {r.exibicao}](../tribunais/{r.sigla}.md)."
        ),
        "",
        "```{eval-rst}",
        f".. autoclass:: {r.caminho}",
        "   :members:",
        "   :inherited-members:",
        "   :show-inheritance:",
        "```",
        "",
    ]
    schemas = _schemas_por_sigla().get(r.sigla, [])
    if schemas:
        linhas += [
            "## Schemas de entrada",
            "",
            (
                "Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes "
                "de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora."
            ),
            "",
        ]
        for schema in schemas:
            # O schema de uma família (o cjsg dos eSAJ) aparece na página de cada tribunal dela;
            # só a primeira entra no índice, para a referência cruzada ter um destino só.
            repetido = schema in indexados
            indexados.add(schema)
            linhas += [
                "```{eval-rst}",
                f".. autopydantic_model:: {schema.__module__}.{schema.__qualname__}",
                *_membros(schema),
                *(["   :no-index:"] if repetido else []),
                "```",
                "",
            ]
    return "\n".join(linhas)


def indice_referencia() -> str:
    tribunais = [r for r in raspadores() if not r.agregador]
    agregadores = [r for r in raspadores() if r.agregador]
    linhas = [
        "# Referência da API",
        "",
        (
            "Esta parte lista tudo o que o juscraper oferece, método por método, com cada parâmetro, "
            "o que ele devolve e os erros possíveis. Ela é gerada a partir do próprio código, então "
            "está sempre de acordo com a versão publicada."
        ),
        "",
        (
            "Se você está começando, prefira a [página de cada tribunal](../tribunais.md), que explica "
            "com exemplos e imagens."
        ),
        "",
        "## Função principal",
        "",
        "```{eval-rst}",
        ".. autofunction:: juscraper.scraper",
        "```",
        "",
        "## Busca em vários tribunais",
        "",
        "```{eval-rst}",
        ".. autofunction:: juscraper.cjsg",
        "```",
        "",
        "```{eval-rst}",
        ".. autofunction:: juscraper.cjpg",
        "```",
        "",
        "## Processos de vários tribunais",
        "",
        "```{eval-rst}",
        ".. autofunction:: juscraper.cpopg",
        "```",
        "",
        "```{eval-rst}",
        ".. autofunction:: juscraper.cposg",
        "```",
        "",
        "```{eval-rst}",
        ".. autofunction:: juscraper.vinculos",
        "```",
        "",
        "## Raspadores de tribunais",
        "",
        *[f"- [{r.exibicao}]({r.sigla}.md): `{r.classe.__name__}`" for r in tribunais],
        "",
        "## Raspadores de agregadores",
        "",
        *[f"- [{r.exibicao}]({r.sigla}.md): `{r.classe.__name__}`" for r in agregadores],
        "",
        "## Erros",
        "",
        "- [Exceções](excecoes.md): os erros que o juscraper levanta e quando.",
        "",
        ":::{toctree}",
        ":hidden:",
        "",
        *[f"{r.sigla}" for r in raspadores()],
        "excecoes",
        ":::",
        "",
    ]
    return "\n".join(linhas)


def pagina_excecoes() -> str:
    return "\n".join(
        [
            "# Exceções",
            "",
            "Os erros próprios do juscraper. Cada um diz o que aconteceu e, quando dá, o que fazer.",
            "",
            "```{eval-rst}",
            ".. automodule:: juscraper.core.exceptions",
            "   :members:",
            "   :show-inheritance:",
            "```",
            "",
            "## Avisos do escopo do `cjsg`",
            "",
            "```{eval-rst}",
            ".. automodule:: juscraper.common.exceptions",
            "   :members: EscoposDiferentesWarning, MonocraticasDeForaWarning, TermoSoNaEmentaWarning",
            "   :show-inheritance:",
            "```",
            "",
        ]
    )


# --- filtros ------------------------------------------------------------------------


def corpo_filtros() -> str:
    filtros = carregar_script("_filtros", DOCS / "_filtros.py")
    texto: str = filtros.markdown()
    return texto


def corpo_escopos() -> str:
    """Tabela do escopo padrão de cada ``cjsg``, uma linha por escopo, do ``ESCOPO_CJSG`` dos raspadores."""
    por_escopo: dict[tuple[str, str, str], list[str]] = {}
    for r in raspadores():
        if escopo := getattr(r.classe, "ESCOPO_CJSG", None):
            por_escopo.setdefault((escopo.traz, escopo.por_pagina, escopo.le_o_termo), []).append(r.exibicao)
    linhas = [f"| {', '.join(siglas)} | {' | '.join(celulas)} |" for celulas, siglas in por_escopo.items()]
    cabecalho = "| Tribunal | O que a busca traz por padrão | Decisões por página | Como `pesquisa` é lida |"
    return "\n".join([cabecalho, "| --- | --- | --- | --- |", *linhas, ""])


CARIMBO = DOCS / "_gerado" / ".carimbo.json"
ENTRADAS_FIXAS = (
    DOCS / "_gerar.py",
    DOCS / "_filtros.py",
    DOCS / "_static" / "prints" / "manifesto.json",
    RAIZ / "scripts" / "tabela_cobertura.py",
    RAIZ / "tests" / "schemas" / "_registro.py",
    RAIZ / "tests" / "_tooling.py",
)


def assinatura_entradas() -> str:
    """Hash do caminho, da data e do tamanho de tudo que alimenta as páginas geradas, sem ler os arquivos."""
    resumo_entradas = hashlib.sha256()
    for caminho in (*ENTRADAS_FIXAS, *sorted((RAIZ / "src" / "juscraper").rglob("*.py"))):
        st = caminho.stat()
        resumo_entradas.update(f"{caminho.relative_to(RAIZ)}|{st.st_mtime_ns}|{st.st_size}\n".encode())
    return resumo_entradas.hexdigest()


def gerado_atualizado(assinatura: str) -> bool:
    """Diz se o carimbo bate com as entradas e todos os arquivos gerados continuam no disco."""
    if not CARIMBO.is_file():
        return False
    try:
        dados = json.loads(CARIMBO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    arquivos = dados.get("arquivos")
    if dados.get("assinatura") != assinatura or not isinstance(arquivos, list) or not arquivos:
        return False
    return all((DOCS / rel).is_file() for rel in arquivos)


def gerar_tudo() -> None:
    """Grava todas as páginas geradas. Chamado pelo ``docs/conf.py`` antes de cada build.

    Em builds incrementais sem alteração nas entradas, pula o import de pandas,
    pydantic e dos 36 raspadores; basta conferir o carimbo em ``docs/_gerado/.carimbo.json``.
    """
    assinatura = assinatura_entradas()
    if gerado_atualizado(assinatura):
        return
    gerados: list[Path] = []
    indexados: set[type] = set()
    for r in raspadores():
        for destino, texto in (
            (DOCS / "tribunais" / f"{r.sigla}.md", pagina_tribunal(r)),
            (DOCS / "reference" / f"{r.sigla}.md", pagina_referencia(r, indexados)),
        ):
            _escrever(destino, texto)
            gerados.append(destino)
    for destino, texto in (
        (DOCS / "reference" / "index.md", indice_referencia()),
        (DOCS / "reference" / "excecoes.md", pagina_excecoes()),
        (DOCS / "_gerado" / "filtros.md", corpo_filtros()),
        (DOCS / "_gerado" / "escopos.md", corpo_escopos()),
        (DOCS / "_gerado" / "toctree-tribunais.md", toctree_tribunais()),
    ):
        _escrever(destino, texto)
        gerados.append(destino)
    payload = {"assinatura": assinatura, "arquivos": [p.relative_to(DOCS).as_posix() for p in gerados]}
    _escrever(CARIMBO, json.dumps(payload, separators=(",", ":")))


def toctree_tribunais() -> str:
    """Índice das páginas de tribunal, na ordem da tabela de cobertura, em dois grupos."""
    todos = raspadores()
    partes = []
    for agregador, titulo in ((False, "Tribunais"), (True, "Agregadores")):
        # Caminho absoluto (com "/"): o {include} lê este arquivo de _gerado/, e um caminho relativo
        # seria resolvido a partir de lá.
        nomes = [f"{r.exibicao} </tribunais/{r.sigla}>" for r in todos if r.agregador is agregador]
        partes += [":::{toctree}", f":caption: {titulo}", ":maxdepth: 1", "", *nomes, ":::", ""]
    return "\n".join(partes)
