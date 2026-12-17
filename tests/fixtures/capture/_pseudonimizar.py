"""Troca por fictícios os nomes de pessoas físicas dos samples de consulta processual.

Regra e definição de pronto em ``docs/_dev/testes.md`` > **Dados
pessoais nos samples**. Em resumo:

- cada família de páginas tem um extrator (:data:`FAMILIAS`) que acha, pela
  estrutura da página, os nomes das partes e dos representantes;
- :class:`Pseudonimizador` troca esses nomes, em qualquer arquivo do mesmo
  processo, por "Parte Ficticia N" e "Advogado Ficticio N", e zera os
  números de OAB e de CPF;
- :meth:`Pseudonimizador.sobras` acha a palavra de um nome trocado que ainda
  ficou no arquivo (citada só pelo sobrenome, com outra grafia); a captura
  recusa o lote com sobra;
- :func:`nomes_reais` diz quais nomes de um sample ainda são reais: ``dump``
  recusa gravar o sample com nome real, e ``tests/test_samples_pseudonimizados.py``
  confere os samples já gravados.

Ficam os entes públicos, as pessoas jurídicas e os magistrados (que não estão
na tabela de partes). Os scripts de captura juntam os arquivos de um processo
num lote (:func:`lote_pseudonimizado`), porque a página das movimentações ou a
pasta citam os nomes sem trazer a tabela de partes.

Para pseudonimizar samples já gravados, cujo processo não se pode mais
capturar::

    python -m tests.fixtures.capture._pseudonimizar <arquivos do mesmo processo>
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import re
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from fnmatch import fnmatch
from functools import cache
from html.entities import codepoint2name
from pathlib import Path
from typing import Any

from juscraper.core.html import css_select, element_text, parse_html
from juscraper.courts._esaj.cpopg_parse import _party_rows, _split_party_cell
from juscraper.courts.stm.listar_processos_parse import paineis, parse_painel
from juscraper.courts.tjmg.cposg_parse import parse_partes

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]

# Ente público, que fica no sample ("Fazenda Pública do Estado de São Paulo", "UNIÃO FEDERAL").
ENTE_PUBLICO = re.compile(
    r"fazenda|minist[ée]rio|justi[çc]a p[úu]blica|procuradoria|prefeitura|munic[íi]pio|defensoria"
    r"|estado d[aeo]|uni[ãa]o federal|^uni[ãa]o$|instituto nacional|\binss\b|conselho regional|ag[êe]ncia nacional"
    r"|caixa econ[ôo]mica|autarquia|universidade federal|departamento|secretaria",
    re.I,
)
# Pessoa jurídica de direito privado, que também fica. A firma individual
# (ME, EPP, EIRELI, MEI) não entra: o nome dela é o do dono.
PESSOA_JURIDICA = re.compile(
    r"\bltda\b|\bs[./]a\b\.?|\bbanco\b|\bcompanhia\b|\bcia\b|\bcooperativa\b|\bassocia[çc][ãa]o\b"
    r"|\bsindicato\b|\bfunda[çc][ãa]o\b|\bcondom[íi]nio\b|\bseguros?\b|\bsociedade\b|\bclube\b|\bhospital\b"
    r"|\bigreja\b|\bconstrutora\b|\badvogados\b|linhas a[ée]reas|\btransportes?\b|\bempreendimentos\b"
    r"|\bparticipa[çc][õo]es\b|\bimobili[áa]ria\b|\beditora\b|\bincorporadora\b|\bsupermercados?\b|\bdistribuidora\b|\bcom[ée]rcio\b|\bind[úu]stria\b|\bservi[çc]os\b|\bempresa\b",
    re.I,
)
# Órgão da Justiça e unidade militar, que também ficam ("Egrégia 6ª Câmara", "ADMINISTRACAO MILITAR").
ORGAO = re.compile(
    r"^(?:egr[ée]gi[oa]\s+)?(?:\d+[ªºa]\.?\s+)?(?:c[âa]mara|turma|tribunal|ju[íi]zo|vara)\b"
    r"|administra[çc][ãa]o militar|\brecrutas\b|em apura[çc][ãa]o|\bsistema\b",
    re.I,
)
# Nome que já é fictício ou redigido: com uma palavra de fictício ("Parte Ficticia 1",
# "Fulano de Tal"), só de papéis e números ("Advogado da Re", "Autora Dois"), só
# iniciais ("C. D. S. N.", "M.F.S.") ou a marca dos agregadores ("[REDIGIDO]").
_FICTICIO = r"fictici[oa]|fulan[oa]|beltran[oa]|sicran[oa]|ciclan[oa]"
_PAPEL = (
    r"advogad[oa]|autora?|r[ée]u?|exequente|executad[oa]|apelante|apelad[oa]|assistente|parte|d[aeo]s?|e"
    r"|um|uma|dois|duas|tr[êe]s|quatro|cinco|seis|sete|oito|nove|dez|\d+"
)
JA_PROTEGIDO = re.compile(
    rf"^(?:.*\b(?:{_FICTICIO})\b.*|(?:(?:{_PAPEL})(?:\s+|$))+|\[?(?:redigido|redacted|pii_redacted)\]?|(?:[A-ZÀ-Ý]?\.\s*)+)$",
    re.I,
)
# Sobrenomes que também são palavras comuns das páginas ("danos morais", "prazo de 15 dias"),
# fora da conferência de sobras.
PALAVRAS_COMUNS = frozenset(
    {
        "amparo",
        "base",
        "campos",
        "dias",
        "entre",
        "morais",
        "rocha",
        "vale",
        "porto",
        "prado",
        "matos",
        "união",
        "uniao",
    }
)
# Qualificador depois do nome: "(meeira)", "(menor)".
QUALIFICADOR = re.compile(r"\s*\([^)]*\)\s*$")
# Nome social e civil do PJe: "FULANA registrado(a) civilmente como FULANO".
NOME_CIVIL = re.compile(r"\s+registrad[oa](?:\(a\))? civilmente como\s+", re.I)
# Lista de advogados das publicações do eSAJ: "Advogados(s): Nome (OAB 123/SP), Outro (OAB 456/SP)".
ADVOGADO_PUBLICACAO = re.compile(r"(?:^|(?<=[,:()\n>]))([^,:()\n>]+?) \(OAB \d+/")
# CPF inteiro ou mascarado ("***.190.031-**", "003.XXX.XXX-XX").
CPF = re.compile(r"(?<![\w.])[\d*X]{3}\.[\d*X]{3}\.[\d*X]{3}-[\d*X]{2}(?![\w])")
# CPF sem pontuação depois do rótulo: "CPF nº 41106890230".
CPF_SOLTO = re.compile(r"(\bCPF\s*(?:n[º°o.]*)?\s*:?\s*)(\d{11})\b")
# Número de OAB: "(OAB 123/SP)", "OAB GO11125-A", "OAB/PE nº 43.210", "OAB: MG 12.345", "OAB SP-123456".
OAB = re.compile(r"(\bOAB\s*[:/-]?\s*(?:[A-Z]{2}\b\s*-?\s*)?(?:n[º°o.]*\s*)?(?:[A-Z]{2}\s*-?\s*)?)(\d[\d.]*)")
# Número de OAB em campo de JSON: "numero_oab": "8204" (Comunica CNJ).
OAB_JSON = re.compile(r'("(?:numero_?oab|num_?oab|oab)"\s*:\s*")(\d[\d.]*)', re.I)


def fica_no_sample(nome: str) -> bool:
    """Se ``nome`` pode ficar: ente público, pessoa jurídica ou nome já protegido."""
    nome = nome.strip()
    return not nome or any(padrao.search(nome) for padrao in (ENTE_PUBLICO, PESSOA_JURIDICA, ORGAO, JA_PROTEGIDO))


# Letras que a troca e a conferência tomam como a mesma ("Herica" e "Hérica" no mesmo processo).
_MESMA_LETRA = ("aáàâãä", "eéèêë", "iíìîï", "oóòôõö", "uúùûü", "cç", "nñ")


def _formas_da_letra(letra: str) -> list[str]:
    r"""A letra, as acentuações dela e cada uma como entidade HTML, ``&#N;``, ``\uXXXX`` e mojibake."""
    grupo = next((g for g in _MESMA_LETRA if letra.lower() in g), letra.lower())
    formas = []
    for variante in dict.fromkeys(grupo + grupo.upper()):
        formas.append(re.escape(variante))
        if ord(variante) > 127:
            entidade = codepoint2name.get(ord(variante))
            formas.extend(
                (f"&#{ord(variante)};", rf"\\u{ord(variante):04x}", re.escape(variante.encode().decode("latin-1")))
            )
            if entidade:
                formas.append(f"&{entidade};")
    return formas


def padrao_do_nome(nome: str) -> str:
    r"""Regex de ``nome`` que aceita a letra com ou sem acento, como entidade HTML, ``\uXXXX`` ou mojibake.

    Os espaços aceitam qualquer espaço em branco, inclusive ``&nbsp;``.
    """
    pedacos = []
    for letra in nome:
        if letra.isspace():
            pedacos.append(r"(?:\s|&nbsp;?|&#160;)+")
        elif letra.isalpha():
            formas = _formas_da_letra(letra)
            pedacos.append(f"(?:{'|'.join(formas)})" if len(formas) > 1 else formas[0])
        else:
            pedacos.append(re.escape(letra))
    return "".join(pedacos)


def _zerar(texto: str) -> str:
    return re.sub(r"\d", "0", texto)


def zerar_documentos(texto: str) -> str:
    """Zera os dígitos dos CPFs e dos números de OAB, mantendo o formato."""
    # A máscara de campo dos formulários ("999.999.999-99") não é CPF.
    texto = CPF.sub(lambda m: m.group(0) if set(re.sub(r"\D", "", m.group(0))) == {"9"} else _zerar(m.group(0)), texto)
    texto = CPF_SOLTO.sub(lambda m: m.group(1) + _zerar(m.group(2)), texto)
    texto = OAB_JSON.sub(lambda m: m.group(1) + _zerar(m.group(2)), texto)
    # O número de uma só casa diferente de zero ("000001") já é fictício e fica.
    return OAB.sub(lambda m: m.group(0) if len(m.group(2).lstrip("0")) <= 1 else m.group(1) + _zerar(m.group(2)), texto)


def _variantes(nome: str) -> list[str]:
    """O nome como vem e as formas em que ele aparece no resto do processo."""
    nome = re.sub(r"\s+", " ", nome).strip(" .,;-")
    variantes = [nome]
    for pedaco in NOME_CIVIL.split(nome):
        variantes.append(pedaco.strip())
        variantes.append(QUALIFICADOR.sub("", pedaco).strip())
    return [v for v in dict.fromkeys(variantes) if v]


class Pseudonimizador:
    """Troca os nomes das partes e dos representantes de um processo por fictícios.

    Cada parte vira "Parte Ficticia N" e cada representante, "Advogado
    Ficticio N", na ordem em que aparecem, sem distinguir maiúsculas e com a
    letra acentuada também como entidade HTML. O nome mais longo é trocado
    primeiro ("Fulano de Tal" não quebra "Fulano de Tal Junior"). Entes
    públicos e pessoas jurídicas ficam (:func:`fica_no_sample`).
    """

    def __init__(self, partes: Iterable[str] = (), representantes: Iterable[str] = ()) -> None:
        self.trocas: dict[str, str] = {}
        self._contagem = {"Parte Ficticia": 0, "Advogado Ficticio": 0}
        self.adicionar(partes, representantes)

    def continuar_depois_de(self, texto: str) -> None:
        """Numera os nomes novos depois dos fictícios que ``texto`` já traz (sample já pseudonimizado)."""
        for rotulo in self._contagem:
            numeros = [int(numero) for numero in re.findall(rf"{rotulo} (\d+)", texto)]
            self._contagem[rotulo] = max([self._contagem[rotulo], *numeros])

    def adicionar(self, partes: Iterable[str] = (), representantes: Iterable[str] = ()) -> None:
        """Acrescenta nomes à troca (os já conhecidos mantêm o fictício)."""
        for nomes, rotulo in ((partes, "Parte Ficticia"), (representantes, "Advogado Ficticio")):
            for nome in nomes:
                if fica_no_sample(nome):
                    continue
                variantes = _variantes(nome)
                conhecidas = {real.lower(): falso for real, falso in self.trocas.items()}
                falso = next((conhecidas[v.lower()] for v in variantes if v.lower() in conhecidas), None)
                if falso is None:
                    self._contagem[rotulo] += 1
                    falso = f"{rotulo} {self._contagem[rotulo]}"
                for variante in variantes:
                    if variante.lower() not in conhecidas and not fica_no_sample(variante):
                        self.trocas[variante] = falso

    def __call__(self, texto: str) -> str:
        """``texto`` com os nomes trocados e os CPFs e OABs zerados."""
        for real in sorted(self.trocas, key=len, reverse=True):
            texto = re.sub(rf"(?<!\w){padrao_do_nome(real)}(?!\w)", self.trocas[real], texto, flags=re.I)
        return zerar_documentos(texto)

    def palavras(self, ignorar: Iterable[str] = ()) -> set[str]:
        """Palavras (4 letras ou mais) dos nomes trocados, menos as de ``ignorar`` e as comuns."""
        ignoradas = " ".join(ignorar)
        return {
            palavra
            for nome in self.trocas
            for palavra in re.findall(r"[^\W\d_]{4,}", nome)
            if palavra.lower() not in PALAVRAS_COMUNS
            and not re.search(rf"(?<!\w){padrao_do_nome(palavra)}(?!\w)", ignoradas, re.I)
        }

    def sobras(self, texto: str, neutros: Iterable[str] = (), ignorar: Iterable[str] = ()) -> list[str]:
        """Palavras dos nomes trocados que ainda aparecem em ``texto`` já pseudonimizado.

        ``neutros`` são trechos de ``texto`` em que palavra de nome não é nome
        (o foro com a cidade da comarca, o ente que fica, os scripts): saem
        antes da busca, e a mesma palavra fora deles conta. ``ignorar`` são
        palavras que não contam em ponto nenhum.
        """
        palavras = self.palavras(ignorar)
        if not palavras:
            return []
        texto = _sem_trechos(texto, neutros)
        return sorted(
            palavra
            for palavra in palavras
            if re.search(rf"(?<!\w){padrao_do_nome(palavra)}(?!\w)", texto, re.I)
        )


# Trecho mais longo que isto (um script) só sai como está; o padrão de cada letra ficaria enorme.
_TRECHO_MAXIMO = 300


def _sem_trechos(texto: str, trechos: Iterable[str]) -> str:
    """``texto`` sem os ``trechos`` inteiros, com ou sem acento e em entidade HTML.

    Trecho de menos de quatro letras (o " da " entre tags) não sai: tiraria o
    pedaço de um sobrenome ("Almeida") da conferência.
    """
    for trecho in sorted({trecho.strip() for trecho in trechos}, key=len, reverse=True):
        if len(trecho) < 4:
            continue
        if trecho in texto:
            padrao = re.escape(trecho)
        elif len(trecho) <= _TRECHO_MAXIMO:
            padrao = padrao_do_nome(trecho)
        else:
            continue
        texto = re.sub(rf"(?<!\w){padrao}(?!\w)", " ", texto, flags=re.I)
    return texto


# ---------- extratores: (partes, representantes) de cada família ----------

Nomes = tuple[list[str], list[str]]


def nomes_esaj(texto: str) -> Nomes:
    """Tabela de partes (``tableTodasPartes``/``tablePartesPrincipais``) e advogados das publicações do eSAJ."""
    partes: list[str] = []
    advogados: list[str] = []
    for tabela in css_select(parse_html(texto), "table#tableTodasPartes, table#tablePartesPrincipais"):
        for celulas in _party_rows(tabela):
            nome, representantes = _split_party_cell(celulas[1])
            partes.append(nome)
            advogados.extend(representantes)
    advogados.extend(html.unescape(nome).strip() for nome in ADVOGADO_PUBLICACAO.findall(texto))
    return partes, advogados


# "NOME - CPF: ... (TIPO)", "NOME - OAB GO11125 - CPF: ... (ADVOGADO)", "NOME (RECLAMANTE)".
_PARTICIPANTE = re.compile(r"^(?P<nome>.+?)(?:\s+-\s+(?P<doc>CPF|CNPJ|OAB)\b.*?)?(?:\s*\((?P<tipo>[^()]*)\))?\s*$")
_TIPO_REPRESENTANTE = re.compile(r"advogad|procurador|defensor|representante", re.I)
# Movimentação do PJe que cita a parte: "Decorrido prazo de FULANO em 04/11/2025 23:59.".
_PRAZO_DA_PARTE = re.compile(r"Decorrido prazo de ([^<>\"]+?) em \d{2}/\d{2}/\d{4}")


def nomes_de_participantes(participantes: Iterable[str]) -> Nomes:
    """Nomes das descrições de participante do PJe, sem os de CNPJ."""
    partes: list[str] = []
    representantes: list[str] = []
    for participante in participantes:
        achado = _PARTICIPANTE.match(re.sub(r"\s+", " ", participante).strip())
        if achado is None or "CNPJ" in participante:
            continue
        nome = achado.group("nome")
        if achado.group("doc") == "OAB" or _TIPO_REPRESENTANTE.search(achado.group("tipo") or ""):
            representantes.append(nome)
        else:
            partes.append(nome)
    return partes, representantes


def nomes_pje_html(texto: str) -> Nomes:
    """Tabelas dos polos da página de detalhe do PJe (TRFs e TJPE)."""
    doc = parse_html(texto)
    participantes = []
    for tabela in doc.iter("table"):
        if "processoPartesPolo" in (tabela.get("id") or ""):
            for linha in tabela.iter("tr"):
                celulas = [element_text(celula, " ").strip() for celula in linha.iter("td")]
                celulas = [c for c in celulas if c]
                if len(celulas) >= 2:
                    participantes.append(celulas[-2])
    partes, representantes = nomes_de_participantes(participantes)
    return partes + [html.unescape(nome) for nome in _PRAZO_DA_PARTE.findall(texto)], representantes


def _andar(dado: Any) -> Iterator[tuple[str, Any]]:
    if isinstance(dado, dict):
        for chave, valor in dado.items():
            yield chave, valor
            yield from _andar(valor)
    elif isinstance(dado, list):
        for item in dado:
            yield from _andar(item)


def _json(texto: str) -> Any:
    try:
        return json.loads(texto)
    except ValueError:
        return None


def nomes_pje_api(texto: str) -> Nomes:
    """``participante`` e ``nomeParte`` dos JSON da API do PJe (TRF1, TRF3)."""
    participantes = []
    for chave, valor in _andar(_json(texto)):
        if chave == "participante" and isinstance(valor, str):
            participantes.append(valor)
        elif chave == "nomeParte" and isinstance(valor, str):
            participantes.append(f"{valor} (PARTE)")
    partes, representantes = nomes_de_participantes(participantes)
    return partes + [html.unescape(nome) for nome in _PRAZO_DA_PARTE.findall(texto)], representantes


def nomes_eproc(texto: str) -> Nomes:
    """Tabela "Partes e Representantes" do eproc (TRF6): cada célula traz a parte e, depois, os advogados."""
    partes: list[str] = []
    representantes: list[str] = []
    doc = parse_html(texto)
    for tabela in doc.iter("table"):
        if tabela.get("summary") != "Partes e Representantes":
            continue
        for celula in tabela.iter("td"):
            linhas = [linha.strip() for linha in element_text(celula, "\n").split("\n") if linha.strip()]
            for indice, linha in enumerate(linhas):
                # "FULANA DE TAL   MG142599" (a OAB depois de espaços), "- FULANA" (o marcador da lista).
                nome = re.split(r"\s+-\s+|\s*\(|\s{2,}", linha.replace("\xa0", " ").lstrip("- "))[0].strip()
                if not re.search(r"[^\W\d_]{2,}\s+[^\W\d_]{2,}", nome):
                    continue
                (representantes if indice else partes).append(nome)
    return partes, representantes


def nomes_tjmg_cposg(texto: str) -> Nomes:
    """Partes e advogados da página ``proc_partes_advogados2.jsp`` do TJMG."""
    partes: list[str] = []
    advogados: list[str] = []
    for parte in parse_partes(texto):
        partes.append(parte.get("nome") or "")
        advogados.extend(advogado.get("nome") or "" for advogado in parte.get("advogados") or [])
    return partes, advogados


def nomes_stm_processos(texto: str) -> Nomes:
    """Partes e representantes de cada painel da consulta processual do STM."""
    partes: list[str] = []
    representantes: list[str] = []
    for painel in paineis(texto):
        linha = parse_painel(painel)
        partes.extend(parte.get("nome") or "" for parte in linha.get("partes") or [])
        representantes.extend(rep.get("nome") or "" for rep in linha.get("representantes") or [])
    return partes, representantes


def nomes_comunica_cnj(texto: str) -> Nomes:
    """Destinatários e advogados das comunicações do Comunica PJe (CNJ)."""
    partes: list[str] = []
    advogados: list[str] = []
    for chave, valor in _andar(_json(texto)):
        if chave == "destinatarios" and isinstance(valor, list):
            partes.extend(d.get("nome") or "" for d in valor if isinstance(d, dict))
        elif chave == "advogado" and isinstance(valor, dict):
            advogados.append(valor.get("nome") or "")
    return partes, advogados


# Pessoa citada com o CPF em texto livre: "conta de titularidade de FULANO DE TAL, CPF 000.000.000-00".
# Com CNPJ, só a firma individual, que leva o nome do dono (a pessoa jurídica fica por fica_no_sample).
_PALAVRA_DE_NOME = r"[A-ZÀ-Ý][A-Za-zÀ-ÿ'´`]+"
_NOME_ANTES_DO_CPF = re.compile(
    rf"({_PALAVRA_DE_NOME}(?:\s+(?:d[aeo]s?\s+|e\s+)?{_PALAVRA_DE_NOME}){{1,8}})\s*,?\s*(?:-\s*)?(?:CPF|C\.P\.F\.|CNPJ)"
)
_PAPEL_NO_INICIO = re.compile(rf"^(?:(?:{_PAPEL})\s+)+", re.I)
# Advogado citado em texto livre com a OAB logo depois: "nomeio o Dr. Fulano A. de Tal, OAB/RJ 43.973".
_PALAVRA_OU_INICIAL = rf"(?:{_PALAVRA_DE_NOME}|[A-ZÀ-Ý]\.)"
_NOME_ANTES_DA_OAB = re.compile(
    rf"\bDra?\.?\s+({_PALAVRA_OU_INICIAL}(?:\s+(?:d[aeo]s?\s+)?{_PALAVRA_OU_INICIAL}){{1,8}})\s*,?\s*\(?OAB\b"
)


def nomes_antes_do_cpf(texto: str) -> list[str]:
    """Nomes seguidos do CPF (ou do CNPJ da firma individual) em qualquer ponto do texto."""
    return [_PAPEL_NO_INICIO.sub("", nome) for nome in _NOME_ANTES_DO_CPF.findall(html.unescape(texto))]


def nomes_antes_da_oab(texto: str) -> list[str]:
    """Nomes de advogado tratados por "Dr."/"Dra." e seguidos da OAB, em qualquer ponto do texto."""
    return _NOME_ANTES_DA_OAB.findall(html.unescape(texto))


def _sem_nomes(_texto: str) -> Nomes:
    return [], []


def _sem_neutro(_texto: str) -> list[str]:
    return []


# Rótulos do cabeçalho do processo (``span.unj-label``) cujo valor, no elemento seguinte, é
# o tribunal, o lugar ou o tema, nunca a parte: a "Origem" do cposg ("Comarca de Manaus /
# Capital - Fórum Ministro Henoch Reis / 3ª Vara Cível") não tem ``id`` como o foro e a vara do cpopg.
ROTULOS_NEUTROS_ESAJ = frozenset(
    {
        "classe", "assunto", "outros assuntos", "seção", "órgão julgador", "área", "origem", "distribuição",
        "local físico",
    }
)


def neutro_esaj(texto: str) -> list[str]:
    """Foro, vara, juiz, scripts, a ajuda da busca do eSAJ ("caio Silva") e os rótulos neutros do cabeçalho.

    Nome de parte não entra nesses trechos (ver :data:`ROTULOS_NEUTROS_ESAJ`).
    """
    doc = parse_html(texto)
    # A composição do julgamento lista os magistrados (relator, vogais), que ficam.
    seletores = (
        "script, #foroProcesso, #varaProcesso, #juizProcesso, #relatorProcesso, .tooltip-campos,"
        " tr.itemComposicaoJulgamento"
    )
    elementos = list(css_select(doc, seletores))
    for rotulo in css_select(doc, "span.unj-label"):
        valor = rotulo.getnext()
        if valor is not None and " ".join(element_text(rotulo).split()).lower() in ROTULOS_NEUTROS_ESAJ:
            elementos.append(valor)
    # Cada pedaço de texto entre tags é contínuo no HTML cru, e sai dele inteiro.
    return [pedaco for elemento in elementos for pedaco in elemento.itertext()]


# Texto livre da página do processo, que cita partes e advogados com outra grafia, o advogado
# da sustentação oral e magistrados com sobrenome de parte: o texto da decisão que o eSAJ
# reproduz em cada movimentação (o ``span`` em itálico da descrição) e a coluna "Decisão" dos
# julgamentos. Os parsers do cpopg e do cposg do TJSP leem o primeiro (``observacao``,
# ``descricao``); nas páginas do acórdão por processo, ``parse_movimentacoes`` usa só a data e
# o link do documento, e ninguém lê os julgamentos.
_TEXTO_DA_MOVIMENTACAO = re.compile(
    r'(<td[^>]*class="descricaoMovimentacaoProcesso"(?:(?!</td>).)*?<span style="font-style: italic;">)'
    r"(?:(?!</td>).)*?(</span>)",
    re.S,
)
# A seção vai até o fim da segunda tabela: a do cabeçalho e a dos julgamentos.
_JULGAMENTOS = re.compile(r'<h2 class="subtitle">Julgamentos</h2>(?:(?:(?!</table>).)*</table>){2}', re.S)
# Linha de julgamento: data, situação e, na terceira célula, a decisão.
_DECISAO_DO_JULGAMENTO = re.compile(
    r'(<tr class="fundo(?:Claro|Escuro)">\s*(?:<td[^>]*>(?:(?!</td>).)*</td>\s*){2}<td[^>]*>)(?:(?!</td>).)*(</td>)',
    re.S,
)


def preparar_esaj_acordao(texto: str) -> str:
    """Troca pelo aviso o texto livre das movimentações e dos julgamentos nas páginas do acórdão por processo."""

    def omitir(achado: re.Match[str]) -> str:
        return f"{achado.group(1)}{TEXTO_OMITIDO}{achado.group(2)}"

    texto = _TEXTO_DA_MOVIMENTACAO.sub(omitir, texto)
    return _JULGAMENTOS.sub(lambda bloco: _DECISAO_DO_JULGAMENTO.sub(omitir, bloco.group(0)), texto)


_CAMPO_DE_AGENTE_STM = re.compile(
    r"<dt>\s*(?:Encarregado|Juiz\(a\)|Relator[^<]*|Revisor[^<]*|Org[ãa]o|Origem|Cidade de Origem):?\s*</dt>"
    r"\s*<dd>(.*?)</dd>",
    re.S,
)


def neutro_stm(texto: str) -> list[str]:
    """Encarregado do inquérito, juiz, relator, órgão e cidade de origem, que ficam no sample do STM."""
    return _CAMPO_DE_AGENTE_STM.findall(texto)


# Decisão e observação da consulta do STM: texto livre que cita acusados e vítimas por
# variantes do nome ("O ACUSADO SANDRO", "CONTRA PAULOHENRIQUE ..."). Sai, menos o
# fundamento legal curto que fecha o texto ("COM BASE NO ART. 439, ALÍNEA “E”, DO CPPM."),
# que não cita ninguém.
_TEXTO_LIVRE_STM = re.compile(r"(<dt>\s*(?:Decis[ãa]o|Observa[çc][ãa]o):?\s*</dt>\s*<dd>)(.*?)(</dd>)", re.S)
_FUNDAMENTO_LEGAL = re.compile(r".*\b((?:COM BASE|COM FULCRO|C/ FULCRO|NOS TERMOS)\b.{0,60})$", re.I | re.S)
TEXTO_OMITIDO = "[texto omitido no sample: cita pessoas]"


def preparar_stm(texto: str) -> str:
    """Troca a decisão e a observação de cada processo do STM pelo aviso, mantendo o fundamento legal."""

    def cortar(achado: re.Match[str]) -> str:
        if achado.group(2).startswith(TEXTO_OMITIDO):
            return achado.group(0)
        fundamento = _FUNDAMENTO_LEGAL.search(achado.group(2))
        resto = f" {fundamento.group(1)}" if fundamento else ""
        return f"{achado.group(1)}{TEXTO_OMITIDO}{resto}{achado.group(3)}"

    return _TEXTO_LIVRE_STM.sub(cortar, texto)


# ``texto`` das comunicações: o começo do diário, com partes, advogados, endereços e CPF.
_TEXTO_COMUNICACAO = re.compile(r'("texto":\s*)"(?:[^"\\]|\\.)*"')
# Mantém um "\r\n": é o que a normalização do ``texto`` troca (tests/comunica_cnj/test_comunica_cnj_granular.py).
TEXTO_OMITIDO_COMUNICACAO = TEXTO_OMITIDO + "\r\n"


def preparar_comunica_cnj(texto: str) -> str:
    """Troca o ``texto`` de cada comunicação pelo aviso."""
    return _TEXTO_COMUNICACAO.sub(
        lambda m: m.group(1) + json.dumps(TEXTO_OMITIDO_COMUNICACAO, ensure_ascii=False), texto
    )


# Inscrição na OAB numa célula própria da página de partes do TJMG: "<td>165085N/MG</td>".
_OAB_TJMG = re.compile(r"(<td>\s*)(\d[\d.]*)(-?[A-Z]?/[A-Z]{2}\s*</td>)")


def preparar_tjmg_cposg(texto: str) -> str:
    """Zera a inscrição na OAB, que o TJMG põe numa célula sem o rótulo "OAB"."""
    return _OAB_TJMG.sub(lambda m: m.group(1) + _zerar(m.group(2)) + m.group(3), texto)


# Na tabela de partes do eproc, a OAB vem sem rótulo depois do advogado ("FULANA&nbsp;&nbsp;MG142599")
# e o CPF da parte, só com os três primeiros dígitos ("(017.**********)").
_OAB_EPROC = re.compile(r"((?:&nbsp;|\s)[A-Z]{2})(\d{4,7})(?=<br|\s|&nbsp;)")
_CPF_EPROC = re.compile(r"\((\d{3})(\.\*{6,})\)")


def preparar_eproc(texto: str) -> str:
    """Zera a OAB e os dígitos do CPF que a tabela de partes do eproc mostra sem rótulo."""
    texto = _OAB_EPROC.sub(lambda m: m.group(1) + _zerar(m.group(2)), texto)
    return _CPF_EPROC.sub(lambda m: f"({_zerar(m.group(1))}{m.group(2)})", texto)


def neutro_json(texto: str) -> list[str]:
    """Órgão julgador, jurisdição, endereço do órgão e meio de publicação nos JSON (PJe, Comunica CNJ)."""
    return [
        valor
        for chave, valor in _andar(_json(texto))
        if isinstance(valor, str) and re.search(r"orgao|jurisdicao|endereco|magistrad|relator|meio", chave, re.I)
    ]


@dataclass(frozen=True)
class Familia:
    """Samples de uma família de páginas, o extrator dos nomes e o texto neutro delas."""

    nome: str
    padroes: tuple[str, ...]
    # Sem campo de nome, só os extratores genéricos (antes do CPF ou da OAB) valem.
    extrator: Callable[[str], Nomes] = _sem_nomes
    # Trechos do arquivo em que palavra de nome não é nome (ver Pseudonimizador.sobras).
    neutro: Callable[[str], list[str]] = _sem_neutro
    # Tira o que identifica e o extrator não alcança: texto livre que cita pessoas,
    # documento fora do formato de zerar_documentos.
    preparar: Callable[[str], str] = str

    def cobre(self, caminho: Path) -> bool:
        """Se o sample em ``caminho`` é desta família."""
        return _casa(caminho, self.padroes)


def _casa(caminho: Path, padroes: Iterable[str]) -> bool:
    """Se ``caminho`` (no repositório) casa com algum dos ``padroes`` relativos à raiz."""
    try:
        relativo = caminho.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:  # fora do repositório (teste com tmp_path)
        return False
    return any(fnmatch(relativo, padrao) for padrao in padroes)


_ESAJ = "tests/tj[a-z][a-z]/samples"
FAMILIAS: tuple[Familia, ...] = (
    Familia(
        "eSAJ", tuple(f"{_ESAJ}/{pasta}/*.html" for pasta in ("cpopg", "cposg", "documentos")), nomes_esaj, neutro_esaj
    ),
    # As páginas do acórdão por processo, sem o texto livre das movimentações, que só os
    # parsers do cpopg e do cposg leem.
    Familia(
        "eSAJ (acórdão)",
        (f"{_ESAJ}/acordao/*.html", f"{_ESAJ}/acordao/*/*.html"),
        nomes_esaj,
        neutro_esaj,
        preparar_esaj_acordao,
    ),
    Familia(
        "PJe (página)",
        ("tests/trf[0-9]/samples/cpopg/*.html", "tests/tjpe/samples/cpopg/*.html", "tests/_trf/samples/cpopg/*.html"),
        nomes_pje_html,
    ),
    Familia(
        "PJe (API)",
        ("tests/trf[0-9]/samples/cpopg/*.json", "tests/trf[0-9]/samples/cposg/*.json"),
        nomes_pje_api,
        neutro_json,
    ),
    Familia("eproc", ("tests/trf6/samples/cpopg/*.html",), nomes_eproc, preparar=preparar_eproc),
    Familia("TJMG cposg", ("tests/tjmg/samples/cposg/*.html",), nomes_tjmg_cposg, preparar=preparar_tjmg_cposg),
    Familia("STM movimentações", ("tests/stm/samples/movimentacoes/*.html",)),
    Familia("STM processos", ("tests/stm/samples/processos/*.html",), nomes_stm_processos, neutro_stm, preparar_stm),
    Familia(
        "Comunica CNJ", ("tests/comunica_cnj/samples/*/*.json",), nomes_comunica_cnj, neutro_json, preparar_comunica_cnj
    ),
)


@cache
def familias_de(caminho: Path) -> tuple[Familia, ...]:
    """As famílias que cobrem o sample em ``caminho`` (nenhuma fora da consulta processual)."""
    return tuple(familia for familia in FAMILIAS if familia.cobre(caminho))


def ler(conteudo: bytes) -> tuple[str, str]:
    """O texto do sample e o encoding em que ele está (UTF-8, senão latin-1, que lê qualquer byte)."""
    try:
        return conteudo.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return conteudo.decode("latin-1"), "latin-1"


def nomes_do_sample(caminho: Path, conteudo: bytes) -> Nomes:
    """Partes e representantes que as famílias de ``caminho`` acham em ``conteudo``."""
    familias = familias_de(caminho)
    if not familias:
        return [], []
    texto, _ = ler(conteudo)
    partes = nomes_antes_do_cpf(texto)
    representantes = nomes_antes_da_oab(texto)
    for familia in familias:
        achadas, reps = familia.extrator(texto)
        partes.extend(achadas)
        representantes.extend(reps)
    return partes, representantes


def neutro_do_sample(caminho: Path, texto: str) -> list[str]:
    """Os trechos de ``texto`` em que palavras de nome não contam como sobra (ver :attr:`Familia.neutro`)."""
    return [trecho for familia in familias_de(caminho) for trecho in familia.neutro(texto)]


def nomes_reais(caminho: Path, conteudo: bytes) -> list[str]:
    """Os nomes de pessoa física que ainda estão no sample (vazio quando ele está pseudonimizado)."""
    partes, representantes = nomes_do_sample(caminho, conteudo)
    return sorted({nome.strip() for nome in (*partes, *representantes) if not fica_no_sample(nome)})


def pseudonimizar_lote(
    arquivos: dict[Path, bytes],
    ignorar: Iterable[str] = (),
    partes: Iterable[str] = (),
    representantes: Iterable[str] = (),
) -> dict[Path, bytes]:
    """Os arquivos de um processo com os nomes trocados, achados em qualquer um deles.

    ``ignorar`` são palavras dos nomes que o arquivo usa em outro sentido (a
    cidade da comarca, o sobrenome de um juiz) e que a conferência de sobras
    deixa passar. ``partes`` e ``representantes`` são nomes que o extrator não
    acha (o advogado citado com outra grafia no texto livre), trocados também.

    Raises:
        RuntimeError: Sobrou em algum arquivo uma palavra de nome trocado, ou
            um nome real que o extrator acha; nada é devolvido.
    """
    pseudonimizar = Pseudonimizador()
    # O nome que fica (ente, empresa) é neutro: "AMORIM & AMORIM LTDA" não é sobra de "Fulano Amorim".
    mantidos: list[str] = []
    for caminho, conteudo in arquivos.items():
        if familias_de(caminho):
            pseudonimizar.continuar_depois_de(ler(conteudo)[0])
    for caminho, conteudo in arquivos.items():
        achadas, reps = nomes_do_sample(caminho, conteudo)
        pseudonimizar.adicionar(achadas, reps)
        mantidos.extend(nome for nome in (*achadas, *reps) if fica_no_sample(nome))
    # Depois dos achados: o nome passado à mão que não está no lote (o de um bloco de fora,
    # que vale para vários processos) não toma o número de um nome achado.
    pseudonimizar.adicionar(partes, representantes)
    saida: dict[Path, bytes] = {}
    for caminho, conteudo in arquivos.items():
        if pdf_de_processo(caminho):
            saida[caminho] = conteudo if MARCA_DO_PDF_FICTICIO in conteudo else pdf_ficticio(conteudo)
            continue
        if not familias_de(caminho):
            saida[caminho] = conteudo
            continue
        texto, encoding = ler(conteudo)
        for familia in familias_de(caminho):
            texto = familia.preparar(texto)
        trocado = pseudonimizar(texto)
        sobras = (
            pseudonimizar.sobras(trocado, (*mantidos, *neutro_do_sample(caminho, trocado)), ignorar)
            if pseudonimizar.trocas
            else []
        )
        if sobras:
            raise RuntimeError(f"{caminho.name}: o sample ainda traz palavras dos nomes trocados: {sobras}")
        novo = trocado.encode(encoding)
        reais = nomes_reais(caminho, novo)
        if reais:
            raise RuntimeError(f"{caminho.name}: o sample ainda traz nomes reais: {reais}")
        saida[caminho] = novo
    return saida


MARCA_DO_PDF_FICTICIO = b"Documento ficticio"
# PDFs de peça e de sentença, gravados pelo pdf_ficticio.
PDFS_DE_PROCESSO = ("tests/trf[0-9]/samples/cpopg_pecas/*.pdf", "tests/tjms/samples/sentenca/*.pdf")


def pdf_de_processo(caminho: Path) -> bool:
    """Se ``caminho`` é PDF de peça ou de sentença, que vira o :func:`pdf_ficticio`."""
    return _casa(caminho, PDFS_DE_PROCESSO)


def pdf_ficticio(original: bytes) -> bytes:
    """PDF de uma página com o aviso, no lugar do documento, que cita as partes.

    O texto do PDF não se pseudonimiza com segurança (pode vir em pedaços, em
    imagem ou comprimido); os testes só leem o cabeçalho (``%PDF-1.4`` e a linha
    binária que cada servidor põe), que fica o do original.
    """
    cabecalho = re.match(rb"%PDF-[^\r\n]*[\r\n]+(?:%[^\r\n]*[\r\n]+)?", original)
    fim_do_cabecalho = cabecalho.end() if cabecalho else 0
    texto = MARCA_DO_PDF_FICTICIO + b": o original cita as partes e saiu do sample."
    conteudo = b"BT /F1 12 Tf 72 720 Td (" + texto + b") Tj ET"
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(conteudo)).encode() + b" >>\nstream\n" + conteudo + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = bytearray(original[:fim_do_cabecalho])
    posicoes = []
    for numero, objeto in enumerate(objetos, start=1):
        posicoes.append(len(pdf))
        pdf += b"%d 0 obj\n" % numero + objeto + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % posicao for posicao in posicoes)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, xref)
    return bytes(pdf)


@dataclass
class _Bloco:
    """Arquivos guardados até o fim de um bloco; ``pseudonimiza`` diz se o bloco os troca ao sair.

    ``opcoes`` são as de :func:`pseudonimizar_lote` (``ignorar``, ``partes``,
    ``representantes``): as do próprio bloco somadas às dos blocos de fora.
    """

    pseudonimiza: bool
    opcoes: dict[str, tuple[str, ...]]
    arquivos: dict[Path, bytes] = field(default_factory=dict)
    # Samples antigos que saem quando os arquivos forem gravados (ver apagar_ao_gravar).
    apagar: list[Path] = field(default_factory=list)


_BLOCOS: list[_Bloco] = []


def _opcoes_em_vigor() -> dict[str, tuple[str, ...]]:
    """As opções do bloco aberto mais de dentro (vazio fora de bloco)."""
    return _BLOCOS[-1].opcoes if _BLOCOS else {}


@contextmanager
def _bloco(
    *, pseudonimiza: bool, ignorar: Iterable[str], partes: Iterable[str], representantes: Iterable[str]
) -> Iterator[None]:
    de_fora = _opcoes_em_vigor()
    opcoes = {
        # Um nome só, passado sem a tupla, não vira uma letra por item.
        chave: (*de_fora.get(chave, ()), *((valores,) if isinstance(valores, str) else valores))
        for chave, valores in (("ignorar", ignorar), ("partes", partes), ("representantes", representantes))
    }
    bloco = _Bloco(pseudonimiza=pseudonimiza, opcoes=opcoes)
    _BLOCOS.append(bloco)
    try:
        yield
    finally:
        _BLOCOS.pop()
    _entregar(pseudonimizar_lote(bloco.arquivos, **opcoes) if pseudonimiza else bloco.arquivos, bloco.apagar)


@contextmanager
def lote_pseudonimizado(
    ignorar: Iterable[str] = (), partes: Iterable[str] = (), representantes: Iterable[str] = ()
) -> Iterator[None]:
    """Junta o que ``dump`` gravaria no bloco e grava tudo pseudonimizado ao sair.

    Os arquivos de um processo citam os mesmos nomes, e só alguns trazem a
    tabela de partes; por isso a troca vale para o lote inteiro. Se o bloco ou
    a conferência falham, nada é gravado. Serve também de decorador.

    As opções são as do CLI (``--ignorar``, ``--parte``, ``--representante``)
    e valem também para os blocos abertos dentro deste, que as somam às suas:
    o script pode envolver num bloco com opções a função de captura que abre
    os lotes por conta própria.
    """
    with _bloco(pseudonimiza=True, ignorar=ignorar, partes=partes, representantes=representantes):
        yield


@contextmanager
def gravacao_conjunta(
    ignorar: Iterable[str] = (), partes: Iterable[str] = (), representantes: Iterable[str] = ()
) -> Iterator[None]:
    """Grava ao sair, e só se nada falhar, os arquivos já pseudonimizados no bloco.

    Junta vários processos, cada um no seu :func:`lote_pseudonimizado` (ou
    sozinho), sem trocar os nomes de um no outro. As opções passam aos lotes
    de dentro, como em :func:`lote_pseudonimizado`.
    """
    with _bloco(pseudonimiza=False, ignorar=ignorar, partes=partes, representantes=representantes):
        yield


def escrever(caminho: Path, conteudo: bytes) -> None:
    """Grava o arquivo pronto (os testes da captura trocam esta função)."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(conteudo)


def apagar_ao_gravar(antigos: Iterable[Path]) -> None:
    """Apaga os samples ``antigos`` só quando os arquivos dos blocos abertos forem gravados.

    O script que regrava um cenário inteiro tira os arquivos que o portal
    deixou de servir; dentro de blocos, eles ficam até o bloco mais de fora
    gravar, e ficam de vez se algum lote for recusado.
    """
    if _BLOCOS:
        _BLOCOS[-1].apagar.extend(antigos)
        return
    for antigo in antigos:
        antigo.unlink(missing_ok=True)


def _entregar(prontos: dict[Path, bytes], apagar: Iterable[Path] = ()) -> None:
    """Passa os arquivos pseudonimizados ao bloco de fora, se houver, ou apaga os antigos e os grava."""
    apagar_ao_gravar(apagar)
    if _BLOCOS:
        _BLOCOS[-1].arquivos.update(prontos)
        return
    for caminho, conteudo in prontos.items():
        escrever(caminho, conteudo)


def gravar(caminho: Path, conteudo: bytes) -> None:
    """Grava o sample pseudonimizado, ou o guarda no lote aberto por :func:`lote_pseudonimizado`.

    Fora de um lote, o arquivo é um lote sozinho: basta quando ele mesmo traz a
    tabela de partes. O sample fora das famílias (jurisprudência, por ora) é
    gravado como veio.

    Raises:
        RuntimeError: Como em :func:`pseudonimizar_lote`; nada é gravado.
    """
    if _BLOCOS and _BLOCOS[-1].pseudonimiza:
        _BLOCOS[-1].arquivos[caminho] = conteudo
        return
    _entregar(pseudonimizar_lote({caminho: conteudo}, **_opcoes_em_vigor()))


def main(argv: list[str] | None = None) -> None:
    """Pseudonimiza no lugar samples já gravados de um mesmo processo."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("arquivos", nargs="+", type=Path)
    parser.add_argument("--ignorar", action="append", default=[], help="palavra de nome usada em outro sentido")
    parser.add_argument("--parte", action="append", default=[], help="nome de parte que o extrator não acha")
    parser.add_argument("--representante", action="append", default=[], help="idem, de representante")
    args = parser.parse_args(argv)
    lote = {caminho: caminho.read_bytes() for caminho in args.arquivos}
    for caminho, conteudo in pseudonimizar_lote(lote, args.ignorar, args.parte, args.representante).items():
        if conteudo != lote[caminho]:
            caminho.write_bytes(conteudo)
            logger.info("%s", caminho)


if __name__ == "__main__":
    main()
