"""Troca por fictícios os nomes de pessoas físicas dos samples (consulta processual e jurisprudência).

Os samples são respostas reais num repositório público: não guardam nome de pessoa física, CPF nem OAB completos
(LGPD; decisão de 16/12/2026). Todo script de captura grava pelo ``dump`` de ``_util.py``, que passa por este
módulo; nenhum grava sample com ``write_bytes``, ``write_text`` ou ``open(..., "w")``
(``test_scripts_de_captura_gravam_pelo_dump``). Em resumo:

- cada família de páginas tem um extrator (:data:`FAMILIAS`) que acha, pela
  estrutura da página, os nomes das partes e dos representantes; no texto
  livre da jurisprudência, o nome é achado pelo papel processual que vem
  antes ou depois dele (:func:`nomes_por_rotulo`);
- :class:`Pseudonimizador` troca esses nomes, em qualquer arquivo do mesmo
  processo, por "Parte Ficticia N" e "Advogado Ficticio N", e zera os
  números de CPF, de OAB e dos outros registros profissionais (CRM, CRO...);
- :meth:`Pseudonimizador.sobras` acha a palavra de um nome trocado que ainda
  ficou no arquivo (citada só pelo sobrenome, com outra grafia); a captura
  recusa o lote com sobra;
- :func:`nomes_reais` diz quais nomes de um sample ainda são reais: ``dump``
  recusa gravar o sample com nome real, e ``tests/test_samples_pseudonimizados.py``
  confere os samples já gravados.

Ficam os entes públicos, as pessoas jurídicas e os magistrados (agentes
públicos no exercício da função: juiz, desembargador, relator, revisor, ministro, servidor e o encarregado do
inquérito do STM; os testes de relator dependem do nome), além do nome que a fonte já protege (``REDACTED``,
``[REDIGIDO]``, iniciais). Os PDFs de processo viram um PDF fictício. Texto livre que cita terceiros e que o teste
não lê sai inteiro (``[texto omitido no sample: cita pessoas]``). Os dígitos de CPF, de OAB e dos outros registros
profissionais viram zeros, mantido o formato; quem vem citado com o registro (o advogado, o médico do laudo) vira
fictício. Teste que confere nome confere o fictício; nome real não entra embutido em teste nem em fixture inline.
Os scripts de captura juntam os arquivos de um processo num lote
(:func:`lote_pseudonimizado`), porque a página das movimentações ou a pasta
citam os nomes sem trazer a tabela de partes.

Quando a conferência de sobras recusa o lote (o helper levanta ``RuntimeError`` com as palavras, e nada é
gravado), a saída depende da palavra: nome de alguém que o extrator não acha, ``--parte``/``--representante``; texto
livre que o sample não precisa, cortar no ``preparar`` da família; palavra em outro sentido (a comarca de mesmo nome, o
sobrenome do juiz), ``--ignorar``. Na captura, as mesmas opções vão em ``lote_pseudonimizado(ignorar=...,
partes_hash=..., representantes_hash=...)`` ou ``gravacao_conjunta(...)``: o script é commitado, e o nome entra nele
só pelo SHA-256 do nome normalizado (:func:`hash_do_nome`, impresso por ``--hash "NOME"``); a troca acha o nome pelo
hash das sequências de palavras do lote (decisão da #1354). Os arquivos de um mesmo processo vão juntos num
``lote_pseudonimizado()`` (ou ``dump_por_processo``), porque só um deles costuma trazer a tabela de partes, e
processos diferentes vão em lotes diferentes. Família nova: uma ``Familia`` em ``FAMILIAS`` (padrão de caminho,
extrator, texto neutro e ``preparar``); sample sem família entra em ``SEM_PESSOAS``
(``tests/test_samples_pseudonimizados.py``), com o motivo.

O HTML em Base64 numa string de sample JSON (o ``documento_text`` do eproc no TJRS) não se lê no JSON. Toda string do
JSON que se decodifica num HTML, em qualquer campo e também dentro de lista, é lida decodificada em todo passo: na busca
dos nomes, na troca (com os mesmos fictícios do resto do lote), na conferência de sobras e na guarda dos samples; se a
troca a muda, ela volta ao Base64, no mesmo encoding e com o mesmo espaço no fim (ver :func:`separar_base64`).

Na jurisprudência (ementas, acórdãos, despachos e as respostas JSON das buscas), o extrator acha (#1354):

- o nome depois do papel com dois-pontos ou travessão ("APELANTE: FULANA", "Agravante - FULANA"), do papel com "(S)"
  ("APELANTE(S) FULANA", também colado no nome, como no cabeçalho do TJDFT) e da abreviação no começo da linha;
- a lista depois do papel, separada por vírgula ou " E ", ou um nome por linha, também numerada e com linha em branco
  entre os itens ("1. FULANA", linha em branco, "2. BELTRANO", no PJe da Justiça do Trabalho);
- o papel sem dois-pontos na prosa, na frase do "em que" ("em que é RECORRENTE FULANA e é RECORRIDO BELTRANO", "em que
  figuram como apelante FULANA e como apelado o ESTADO") e no verbo ("ação proposta por FULANA", "em face de
  BELTRANO", "substituto processual de FULANA", "FULANA ajuizou");
- o nome antes do CPF e antes do registro profissional, também da OAB sem rótulo entre parênteses ("FULANA (RS -
  123456)"), cujo número :func:`zerar_documentos` zera.

O nome com " E " no meio não se parte: o sobrenome de uma palavra é do nome de antes ("FULANA DE TAL E SILVA"), e a
razão social fica pela palavra de empresa ("AGRICULTURA E PECUARIA LTDA"). Os campos de metadado da busca (os temas
do Falcão, as facetas e agregações) não são lidos.

Limites: um nome citado em texto livre, sem papel processual, sem CPF ou registro profissional ao lado e fora da tabela
de partes, só sai pelo corte ou pela troca manual (como as visitantes citadas numa ementa do TJSC); a string solta numa
lista do JSON (``"ementa": ["..."]``) não é lida pelo extrator nem pela conferência de sobras, só pela troca (medido em
24/12/2026 nos 52 samples JSON cobertos com string em lista: elas trazem magistrados, como o relator nas ``pessoas`` do
TJPA e o "Relator:" nas ementas do TJRS, assunto, legislação e datas, e nenhum nome de parte ou advogado; lê-las todas
multiplica o texto legível do TJRS por 13 e só traz falsos positivos); a lista de partes sem número e com linha em
branco entre os nomes rende só o primeiro (os advogados, a OAB depois de cada um acha); a razão social com " E " no meio
e sem palavra de empresa antes dele ("FANTASIA E PECUARIA LTDA") sai como pessoa e empresa, porque não se distingue de
"FULANA E CLARO S.A."; o cabeçalho antigo do TJDFT, de antes do PJe, que lista as partes sem papel, não é lido (nenhum
sample o tem); sobrenome igual a uma palavra de ``PALAVRAS_COMUNS`` passa pela conferência quando aparece sozinho; o
procurador é trocado como representante sem distinguir parte privada de ente público.

A área está fechada (24/12/2026, depois da #1354): PR novo nela só corrige nome real vazado num sample, com o teste
fictício em ``tests/test_samples_pseudonimizados.py`` que falha antes da correção. O resto fica como os limites acima.

Para pseudonimizar samples já gravados, cujo processo não se pode mais
capturar::

    python -m tests.fixtures.capture._pseudonimizar <arquivos do mesmo processo> \
        [--ignorar PALAVRA] [--parte NOME] [--representante NOME]
    python -m tests.fixtures.capture._pseudonimizar --hash NOME   # o hash do nome, para o script de captura
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import html
import json
import logging
import re
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from fnmatch import fnmatch
from functools import cache, lru_cache
from html.entities import codepoint2name
from pathlib import Path
from typing import Any

from juscraper.common.texto import sem_acento
from juscraper.core.html import css_select, element_text, parse_html
from juscraper.courts._esaj.cpopg_parse import _party_rows, _split_party_cell
from juscraper.courts._pje_api.parse import _parse_partes as partes_pje_api
from juscraper.courts._trf.parse import _parse_polo
from juscraper.courts.stm.listar_processos_parse import paineis, parse_painel
from juscraper.courts.tjmg.cposg_parse import parse_partes
from juscraper.courts.trf6.parse import _parse_partes as partes_eproc

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]

# Ente público, que fica no sample ("Fazenda Pública do Estado de São Paulo", "UNIÃO FEDERAL").
ENTE_PUBLICO = re.compile(
    r"fazenda|minist[ée]rio|justi[çc]a p[úu]blica|procuradoria|prefeitura|munic[íi]pio|defensoria"
    r"|estado d[aeo]|uni[ãa]o federal|^uni[ãa]o$|instituto nacional|\binss\b|conselho regional|ag[êe]ncia nacional"
    r"|caixa econ[ôo]mica|autarquia|universidade federal|departamento|secretaria|rep[úu]blica|receita federal"
    r"|auditor fiscal|assembleia legislativa|colegiado recursal|corpo de bombeiros|recursos h[íi]dricos|base a[ée]rea"
    r"|\bparquet\b|magist[ée]rio|^poder\b",
    re.I,
)
# Pessoa jurídica de direito privado, que também fica. A firma individual
# (ME, EPP, EIRELI, MEI) não entra: o nome dela é o do dono.
PESSOA_JURIDICA = re.compile(
    r"\bltda\b|\bs\s*[./]\s*a\b\.?|\bs\s+a\.?$|\bbanco\b|\bcompanhia\b|\bcia\b|\bcooperativa\b|\bassocia[çc][ãa]o\b"
    r"|\bsindicato\b|\bfunda[çc][ãa]o\b|\bcondom[íi]nio\b|\bseguros?\b|\bsociedade\b|\bclube\b|\bhospital\b"
    r"|\bigreja\b|\bconstrutora\b|\badvogados\b|linhas a[ée]reas|\btransportes?\b|\bempreendimentos\b"
    r"|\bparticipa[çc][õo]es\b|\bimobili[áa]ria\b|\beditora\b|\bincorporadora\b|\bsupermercados?\b"
    r"|\bdistribuidora\b|\bcom[ée]rcio\b|\bind[úu]stria\b|\bservi[çc]os\b|\bempresa\b|\blimitada\b|\bholding\b"
    r"|\btelecom|\bcelular\b|\bseguradora\b|\bengenharia\b|\bpagamentos\b|\binvestimentos\b|\bvarejo\b|\bambiental\b"
    r"|\bcons[óo]rcio\b|\badministradora\b|\bfinanceira\b|\bfinanciamentos?\b|\bcr[ée]d(?:ito)?\b|\blojas\b|\bmagazine\b"
    r"|\bcl[íi]nicas?\b|\bdrogaria\b|\bfarm[áa]cias?\b|\blaborat[óo]rios?\b"
    r"|\bonline\b|\bdelivery\b|\bformaturas\b|\beventos\b|\bpharma\b|\bgrupo\b|\bcentrais\b|\btecnologia\b|\bprodutos\b"
    r"|\binstituto\b|\bcentro\b|\bsenac\b|\bsesc\b|\bsenai\b|\bsesi\b|\bunibanco\b|\bbradesco\b|\bita[úu]\b"
    r"|\btelef[ôo]nica\b|\btelemar\b|\bunimed\b|\benergisa\b|\bequatorial\b|\bintermedica\b|\btecidos\b|\bjoalheria\b"
    r"|plano de sa[úu]de|mercado livre|\bcasas (?:bahia|pernambucanas)\b|ponto frio|\bsicoob\b|\bviagens\b"
    r"|\blog[íi]stica\b|\bconsultoria\b|\bautogest[ãa]o\b|\bderivados\b|\bcouros\b|\bgeap\b"
    r"|\bagricultura\b|\bagr[íi]cola\b|\b(?:agro)?pecu[áa]ria\b"
    # Partes da Justiça Eleitoral que são pessoa jurídica (TSE): partido, coligação, federação, diretório.
    r"|\bpartido\b|\bcoliga[çc][ãa]o\b|\bfedera[çc][ãa]o\b|\bdiret[óo]rio\b|\bcomiss[ãa]o provis[óo]ria\b"
    r"|^\S+\s+sa$",  # "METALURGICA SA"; com mais palavras, "Sa" é sobrenome ("ANTONIO CARLOS SA")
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
# Prenomes e sobrenomes mais frequentes no Brasil, que sozinhos não identificam ninguém. Na jurisprudência,
# uma página cita dezenas de pessoas (partes, magistrados, citados sem rótulo), e "Silva" ou "Maria" de um
# nome trocado aparece em outro nome: a conferência de sobras dela olha só as palavras raras.
NOMES_FREQUENTES = frozenset(
    {
        "silva", "santos", "oliveira", "souza", "sousa", "lima", "pereira", "ferreira", "costa", "rodrigues",
        "almeida", "alves", "nascimento", "carvalho", "araujo", "araújo", "ribeiro", "gomes", "martins", "rocha",
        "barbosa", "lopes", "melo", "mello", "cardoso", "soares", "fernandes", "vieira", "teixeira", "moreira",
        "mendes", "nunes", "marques", "machado", "freitas", "dias", "castro", "pinto", "ramos", "andrade", "moura",
        "cavalcante", "cavalcanti", "monteiro", "correia", "correa", "barros", "reis", "batista", "campos",
        "azevedo", "cunha", "miranda", "farias", "faria", "duarte", "jesus", "santana", "medeiros", "xavier",
        "pinheiro", "bezerra", "coelho", "brito", "nogueira", "leite", "tavares", "rezende", "resende", "sampaio",
        "queiroz", "neves", "macedo", "morais", "moraes", "borges", "cruz", "guimarães", "guimaraes", "fonseca",
        "siqueira", "braga", "vasconcelos", "lins", "aguiar", "paiva", "amorim", "prado", "franco", "mota", "motta",
        "pessoa", "maria", "jose", "josé", "joao", "joão", "antonio", "antônio", "francisco", "carlos", "paulo",
        "pedro", "lucas", "luiz", "luis", "luís", "marcos", "gabriel", "rafael", "daniel", "marcelo", "bruno",
        "eduardo", "felipe", "raimundo", "rodrigo", "manoel", "manuel", "mateus", "matheus", "andre", "andré",
        "fernando", "fabio", "fábio", "leonardo", "gustavo", "guilherme", "leandro", "tiago", "thiago", "anderson",
        "ricardo", "marcio", "márcio", "jorge", "sebastiao", "sebastião", "roberto", "edson", "sergio", "sérgio",
        "alexandre", "vitor", "victor", "joaquim", "severino", "ana", "francisca", "antonia", "antônia", "adriana",
        "juliana", "marcia", "márcia", "fernanda", "patricia", "patrícia", "aline", "sandra", "camila", "amanda",
        "bruna", "jessica", "letícia", "leticia", "julia", "júlia", "luciana", "vanessa", "mariana", "gabriela",
        "vera", "cristina", "lucia", "lúcia", "aparecida", "rosa", "helena", "fatima", "fátima", "conceição",
        "conceicao", "socorro", "paula", "junior", "júnior", "filho", "filha", "neto", "neta", "sobrinho",
    }
)
# Sobrenomes que também são palavras comuns das páginas ("danos morais", "prazo de 15 dias"),
# fora da conferência de sobras.
PALAVRAS_COMUNS = frozenset(
    {
        "amparo",
        "base",
        # País e marcas ("Multi Brasil", a federação "FÉ BRASIL"), sobrenome raro nos samples.
        "brasil",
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


def fica_no_sample(nome: str) -> bool:
    """Se ``nome`` pode ficar: ente público, pessoa jurídica ou nome já protegido."""
    nome = nome.strip()
    return not nome or any(padrao.search(nome) for padrao in (ENTE_PUBLICO, PESSOA_JURIDICA, ORGAO, JA_PROTEGIDO))


# Letras que a troca e a conferência tomam como a mesma ("Herica" e "Hérica" no mesmo processo).
_MESMA_LETRA = ("aáàâãä", "eéèêë", "iíìîï", "oóòôõö", "uúùûü", "cç", "nñ")


def _formas_da_letra(letra: str) -> list[str]:
    r"""A letra, as acentuações dela e cada uma como entidade HTML, ``&#N;``, ``&#xH;``, ``\uXXXX`` e mojibake."""
    grupo = next((g for g in _MESMA_LETRA if letra.lower() in g), letra.lower())
    formas = []
    for variante in dict.fromkeys(grupo + grupo.upper()):
        formas.append(re.escape(variante))
        codigo = ord(variante)
        if codigo > 127:
            entidade = codepoint2name.get(codigo)
            mojibake = re.escape(variante.encode().decode("latin-1"))
            formas.extend((rf"&#(?:{codigo}|(?i:x0*{codigo:x}));", rf"\\u(?i:{codigo:04x})", mojibake))
            if entidade:
                formas.append(f"&{entidade};")
    return formas


# Tag que o portal põe em volta do termo buscado, no meio do nome.
_TAG_DE_DESTAQUE = r"</?(?:em|b|strong|mark|span)\b[^<>]{0,200}>"
# Um espaço do texto bruto: em branco, o espaço inseparável nas formas de :func:`_formas_da_letra` ou como ``&nbsp``
# sem o ";", a quebra escapada no JSON ou a tag de destaque. Cada espaço casa com uma alternativa só: com duas
# (o U+00A0 cru também é ``\s``), uma sequência de espaços que não fecha o padrão leva tempo exponencial.
_NBSP = "|".join(forma for forma in _formas_da_letra("\xa0") if forma != "\xa0")
_ESPACO = rf"(?:\s|&nbsp(?!;)|{_NBSP}|\\[rnt]|{_TAG_DE_DESTAQUE})"
# Começo de nome: sem letra antes, ou logo depois da quebra ou do caractere escapados no JSON ("\nFULANA").
ANTES_DO_NOME = r"(?:(?<!\w)|(?<=\\[nrt])|(?<=\\u[0-9a-fA-F]{4}))"


def padrao_do_nome(nome: str, *, tag_na_palavra: bool = False) -> str:
    r"""Regex de ``nome`` que aceita a letra com ou sem acento, como entidade HTML, ``\uXXXX`` ou mojibake.

    Os espaços aceitam qualquer espaço em branco, inclusive ``&nbsp;`` e o
    ``\u00a0`` ou a quebra escapados no JSON, e a tag de destaque da busca
    ("FULANA <em>DE</em> TAL"). Com ``tag_na_palavra`` (ver :func:`tem_tag_na_palavra`),
    a tag também pode vir entre duas letras: o padrão fica bem mais lento, por isso só vale
    para o texto que tem palavra partida. Uma sequência de espaços vira um
    padrão só: dois seguidos fariam o regex testar cada partição dos espaços do texto.
    """
    pedacos = []
    for letra in re.sub(r"\s+", " ", nome):
        if letra.isspace():
            pedacos.append(f"{_ESPACO}+")
        elif letra.isalpha():
            formas = _formas_da_letra(letra)
            pedacos.append(f"(?:{'|'.join(formas)})" if len(formas) > 1 else formas[0])
        else:
            pedacos.append(re.escape(letra))
    return (f"(?:{_SPAN_NA_PALAVRA})?" if tag_na_palavra else "").join(pedacos)


# O Word parte a palavra em vários <span> ("JOSÉ A</span><span class=...>LMIR").
_SPAN_NA_PALAVRA = r"</span><span\b[^<>]{0,200}>"
_TAG_NA_PALAVRA = re.compile(rf"[^\W\d_]{_SPAN_NA_PALAVRA}[^\W\d_]")


def tem_tag_na_palavra(texto: str) -> bool:
    """Se ``texto`` tem palavra partida por tag, caso em que o nome é procurado com :func:`padrao_do_nome` lento."""
    return _TAG_NA_PALAVRA.search(texto) is not None


# O "nº" antes do número, em qualquer grafia do texto bruto: "nº", "Nº", "N.º", "n°", "No", "n&ordm;", "N&deg;",
# "n&#186;", "N\u00ba". O texto não é desescapado antes da troca, porque :func:`zerar_documentos` reescreve o sample.
_NUMERO = rf"(?i:n(?:{'|'.join(_formas_da_letra('º') + _formas_da_letra('°'))}|o|\.)*)"
# ":", "-", "/" ou o "\/" do JSON, entre espaços, depois do rótulo, da UF ou do "nº".
_SEPARADOR = rf"{_ESPACO}*(?:(?:[:-]|\\?/){_ESPACO}*)?"
# CPF sem pontuação depois do rótulo: "CPF nº 41106890230", "CPF/MF: 41106890230", "cpf - 41106890230".
CPF_SOLTO = re.compile(rf"(\b(?i:cpf)(?:\\?/MF)?{_SEPARADOR}(?:{_NUMERO}{_SEPARADOR})?)(\d{{11}})\b")
# Conselhos profissionais cujo registro segue o nome da pessoa: OAB, Medicina, Odontologia, Psicologia, Enfermagem,
# Fisioterapia, Nutrição, Engenharia, Serviço Social, Medicina Veterinária, Educação Física, Biomedicina.
# Fica de fora o CRF (Farmácia), que nas decisões é quase sempre a Constituição ("CRF/88") ou o certificado do FGTS.
_CONSELHO = r"OAB|CRM|CRO|CRP|COREN|CREFITO|CRN|CREA|CRESS|CRMV|CREF|CRBM"
# Número de registro profissional: "(OAB 123/SP)", "OAB GO11125-A", "OAB/PE nº 43.210", "OAB/PA N.º 29.825",
# "OAB: MG 12.345", "OAB SP-123456", "OAB/PA: 12.345", "OAB/PA sob o nº 12.345", "CRM/DF 31.520", "CRM-SP 85020".
REGISTRO = re.compile(
    rf"(\b(?:{_CONSELHO})\b{_SEPARADOR}(?:[A-Z]{{2}}\b{_SEPARADOR})?(?:(?:sob(?:{_ESPACO}+o)?{_ESPACO}*)?{_NUMERO}{_SEPARADOR})?"
    rf"(?:[A-Z]{{2}}{_SEPARADOR})?)(\d[\d.]*)"
)
_UF = "AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO"
# O travessão cru ou em entidade HTML e no escape do JSON.
_TRAVESSAO = r"(?:[-–—]|&#821[12];|&[nm]dash;|\\u201[34])"
# OAB sem rótulo, entre parênteses depois do nome: "FULANA DE TAL (RS - 123456)", "FULANA ( SP  -  123456 )" (a lista
# de advogados do PJe da Justiça do Trabalho). O número tem de fechar o parêntese: "(RR-1000-00.2021...)" é processo;
# e "(DF - 10.03.2020)", data.
OAB_ENTRE_PARENTESES = re.compile(
    rf"(\({_ESPACO}*(?:{_UF}){_ESPACO}*{_TRAVESSAO}{_ESPACO}*)(?!\d{{1,2}}\.\d{{1,2}}\.\d)(\d[\d.]*)(?=-?[A-Z]?{_ESPACO}*\))"
)
# Número de OAB em campo de JSON: "numero_oab": "8204" (Comunica CNJ).
OAB_JSON = re.compile(r'("(?:numero_?oab|num_?oab|oab)"\s*:\s*")(\d[\d.]*)', re.I)
# Uma string JSON com as aspas e os escapes, na forma sem alternância por caractere: dez vezes mais rápida na
# string longa, como o texto das comunicações.
_STRING_JSON = r'"[^"\\]*(?:\\.[^"\\]*)*"'


def _zerar(texto: str) -> str:
    return re.sub(r"\d", "0", texto)


def zerar_documentos(texto: str) -> str:
    """Zera os dígitos dos CPFs e dos números de OAB e de outros registros profissionais, mantendo o formato."""
    # A máscara de campo dos formulários ("999.999.999-99") não é CPF.
    texto = CPF.sub(lambda m: m.group(0) if set(re.sub(r"\D", "", m.group(0))) == {"9"} else _zerar(m.group(0)), texto)
    texto = CPF_SOLTO.sub(lambda m: m.group(1) + _zerar(m.group(2)), texto)
    texto = OAB_JSON.sub(lambda m: m.group(1) + _zerar(m.group(2)), texto)

    # O número de uma só casa diferente de zero ("000001") já é fictício e fica.
    def zerar_registro(m: re.Match[str]) -> str:
        return m.group(0) if len(m.group(2).lstrip("0")) <= 1 else m.group(1) + _zerar(m.group(2))

    return OAB_ENTRE_PARENTESES.sub(zerar_registro, REGISTRO.sub(zerar_registro, texto))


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
        if not self.trocas:
            return zerar_documentos(texto)
        partida = tem_tag_na_palavra(texto)
        for real in sorted(self.trocas, key=len, reverse=True):
            padrao = padrao_do_nome(real, tag_na_palavra=partida)
            texto = re.sub(rf"{ANTES_DO_NOME}{padrao}(?!\w)", self.trocas[real], texto, flags=re.I)
        return zerar_documentos(texto)

    def palavras(self, ignorar: Iterable[str] = ()) -> set[str]:
        """Palavras (4 letras ou mais) dos nomes trocados, menos as de ``ignorar`` e as comuns."""
        ignoradas = " ".join(ignorar)
        return {
            palavra
            for nome in self.trocas
            for palavra in re.findall(r"[^\W\d_]{4,}", nome)
            if palavra.lower() not in PALAVRAS_COMUNS
            and not re.search(rf"{ANTES_DO_NOME}{padrao_do_nome(palavra)}(?!\w)", ignoradas, re.I)
        }

    def sobras(self, texto: str, neutros: Iterable[str] = (), ignorar: Iterable[str] = ()) -> list[str]:
        """Palavras dos nomes trocados que ainda aparecem em ``texto`` já pseudonimizado.

        ``neutros`` são trechos de ``texto`` em que palavra de nome não é nome
        (o foro com a cidade da comarca, o ente que fica, os scripts): a
        palavra dentro de um deles não conta, e a mesma palavra fora deles
        conta. ``ignorar`` são palavras que não contam em ponto nenhum.
        """
        neutros = list(neutros)
        sobras = []
        partida = tem_tag_na_palavra(texto)
        for palavra in sorted(self.palavras(ignorar)):
            padrao = re.compile(rf"{ANTES_DO_NOME}{padrao_do_nome(palavra, tag_na_palavra=partida)}(?!\w)", re.I)
            ocorrencias = [achado.span() for achado in padrao.finditer(texto)]
            if not ocorrencias:
                continue
            # Só os trechos neutros com a palavra são procurados no texto.
            com_a_palavra = (trecho for trecho in neutros if padrao.search(trecho))
            cobertos = _posicoes_dos_trechos(texto, com_a_palavra, partida=partida)
            if any(not any(ini <= i and f <= fim for ini, fim in cobertos) for i, f in ocorrencias):
                sobras.append(palavra)
        return sobras


# Trecho mais longo que isto (um script) só conta como está; o padrão de cada letra ficaria enorme.
_TRECHO_MAXIMO = 300


def _posicoes_dos_trechos(texto: str, trechos: Iterable[str], *, partida: bool) -> list[tuple[int, int]]:
    """Onde cada um dos ``trechos`` inteiros aparece em ``texto``, com ou sem acento e em entidade HTML.

    Trecho de menos de quatro letras (o " da " entre tags) não conta: cobriria
    o pedaço de um sobrenome ("Almeida").
    """
    posicoes: list[tuple[int, int]] = []
    for trecho in {trecho.strip() for trecho in trechos}:
        if len(trecho) < 4:
            continue
        # O trecho curto é procurado em todas as grafias, mesmo quando também aparece literal.
        if len(trecho) <= _TRECHO_MAXIMO:
            padrao = padrao_do_nome(trecho, tag_na_palavra=partida)
        elif trecho in texto:
            padrao = re.escape(trecho)
        else:
            continue
        posicoes.extend(achado.span() for achado in re.finditer(rf"{ANTES_DO_NOME}{padrao}(?!\w)", texto, re.I))
    return posicoes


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


# Tabelas dos polos na página de detalhe do PJe: ``...ResumidoList`` (TRF5, TJPE) e
# ``...ResumidoTableBinding`` (a página antiga do TRF1).
def nomes_pje_html(texto: str) -> Nomes:
    """Tabelas de participantes da página de detalhe do PJe (TRFs e TJPE), lidas pelo parser do ``cpopg``.

    Todas as ``processoPartesPolo*``, não só a do polo ativo e a do passivo: a de
    outros interessados também traz nomes.
    """
    doc = parse_html(texto)
    tabelas = dict.fromkeys(
        identificador.rsplit(":", 1)[-1]
        for tabela in doc.iter("table")
        if "processoPartesPolo" in (identificador := tabela.get("id") or "")
    )
    participantes = [linha["participante"] or "" for tabela in tabelas for linha in _parse_polo(doc, tabela)]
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
    """``participante`` das páginas de partes (pelo parser do ``cpopg``) e ``nomeParte`` da busca da API do PJe."""
    dado = _json(texto)
    pagina = [dado] if isinstance(dado, dict) and isinstance(dado.get("result"), list) else []
    participantes = [parte["participante"] or "" for parte in partes_pje_api(pagina) or []]
    participantes.extend(
        f"{valor} (PARTE)" for chave, valor in _andar(dado) if chave == "nomeParte" and isinstance(valor, str)
    )
    partes, representantes = nomes_de_participantes(participantes)
    return partes + [html.unescape(nome) for nome in _PRAZO_DA_PARTE.findall(texto)], representantes


def nomes_eproc(texto: str) -> Nomes:
    """Tabela "Partes e Representantes" do eproc (TRF6), lida pelo parser do ``cpopg``.

    Cada célula traz a parte e, depois, os advogados, um por linha.
    """
    partes: list[str] = []
    representantes: list[str] = []
    for celulas in partes_eproc(parse_html(texto)).values():
        for celula in celulas:
            linhas = [linha.strip() for linha in (celula["descricao"] or "").split(" | ") if linha.strip()]
            for indice, linha in enumerate(linhas):
                # "FULANA DE TAL MG142599" (a OAB, ou o código da procuradoria, depois do nome),
                # "- FULANA" (o marcador da lista).
                nome = re.split(r"\s+-\s+|\s*\(|\s+(?=[A-Z]+\d)", linha.lstrip("- "))[0].strip()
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
_PALAVRA_OU_INICIAL = rf"(?:{_PALAVRA_DE_NOME}|[A-ZÀ-Ý]\.)"
# Pessoa citada com o registro profissional logo depois ("FULANA (OAB/PA Nº 18.678-B)", "pela médica Fulana de Tal,
# CRM/DF 31.520"): as palavras com maiúscula antes do registro, na mesma linha; :func:`_fim_do_nome` corta o resto.
_NOME_ANTES_DO_REGISTRO = re.compile(
    rf"(?<![\w.])({_PALAVRA_OU_INICIAL}(?:[ \t]+(?:d[aeo]s?[ \t]+)?{_PALAVRA_OU_INICIAL}){{1,8}})\s*[,(–—-]?\s*\(?$"
)
# Sem o ``\b`` do começo, o motor pula direto para a sigla; o ``REGISTRO`` confere a fronteira depois.
_TEM_CONSELHO = re.compile(_CONSELHO)


def nomes_antes_do_cpf(texto: str) -> list[str]:
    """Nomes seguidos do CPF (ou do CNPJ da firma individual) em qualquer ponto do texto.

    Fica de fora o que tem palavra de texto ("DUPLICIDADE DE CPF", numa ementa). O filtro é
    mais frouxo que o do texto livre: perto do CPF, o nome quase sempre é nome.
    """
    legivel = html.unescape(texto)
    if not any(marca in legivel for marca in ("CPF", "C.P.F.", "CNPJ")):  # atalho: a busca é cara
        return []
    nomes = (_PAPEL_NO_INICIO.sub("", nome) for nome in _NOME_ANTES_DO_CPF.findall(legivel))
    return [nome for nome in nomes if not any(palavra.upper().strip(".") in _NAO_E_NOME for palavra in nome.split())]


def nomes_antes_do_registro(texto: str) -> Nomes:
    """Nomes seguidos do número de registro num conselho profissional, em qualquer ponto do texto.

    Quem tem OAB entra como representante, também com a OAB sem rótulo entre parênteses ("FULANA (RS - 123456)");
    o médico, o dentista e os outros, como parte. Sem o número depois do conselho, não há registro ("EXAME DA
    ORDEM (OAB)"), e o nome com palavra de texto fica de fora.
    """
    # Atalho: sem conselho nem OAB entre parênteses, não monta o texto legível.
    if not _TEM_CONSELHO.search(texto) and not OAB_ENTRE_PARENTESES.search(texto):
        return [], []
    legivel = _texto_legivel(texto)
    partes: list[str] = []
    representantes: list[str] = []
    registros = [(registro.start(), registro.group(1).startswith("OAB")) for registro in REGISTRO.finditer(legivel)]
    registros += [(oab.start(), True) for oab in OAB_ENTRE_PARENTESES.finditer(legivel)]
    for inicio, advogado in registros:
        achado = _NOME_ANTES_DO_REGISTRO.search(legivel, max(0, inicio - 200), inicio)
        if achado is None:
            continue
        nome = _fim_do_nome(achado.group(1))
        if _parece_nome(nome) and not fica_no_sample(nome):
            (representantes if advogado else partes).append(nome)
    return partes, representantes


def _fim_do_nome(trecho: str) -> str:
    """As palavras de nome no fim de ``trecho``, de trás para a frente até o cargo, o tratamento ou a palavra de texto.

    "PROCURADORA-GERAL Fulana de Tal" dá "Fulana de Tal"; "Dr Fulano" e "Médica Fulana", "Fulano" e "Fulana".
    """
    palavras: list[str] = []
    for palavra in reversed(trecho.split()):
        if _fora_do_nome(palavra, inicio=False) or _PREFIXO_DO_NOME.match(f"{palavra} "):
            break
        palavras.insert(0, palavra)
    while palavras and re.fullmatch(_CONECTIVO, palavras[0], re.I):
        palavras.pop(0)
    return " ".join(palavras)


# ---------- texto livre: o nome depois do papel processual (jurisprudência, documentos) ----------

# Abreviações (STF e outros): "RECTE.(S)", "AGTE.", "Apte", "BENEF.(A/S)".
_ABREVIACAO_DE_PARTE = (
    r"recte|recdo|reclte|recldo|agte|agdo|agrte|agrdo|apte|apdo|apda|pacte|impte|intdo|embte|embdo|reqte|reqdo|benef"
)
# Papel de parte seguido de dois-pontos ou travessão: "APELANTE:", "Requerido(a):", "AGDO.(A/S) :", "APELADO 2:",
# "Agravante - " (o SAJ antigo do TJRN).
_PAPEL_DE_PARTE = (
    r"apelantes?|apelad[oa]s?|agravantes?|agravad[oa]s?|autor(?:a|es|as)?|r[ée]us?|ré|requerentes?|requerid[oa]s?"
    r"|recorrentes?|recorrid[oa]s?|embargantes?|embargad[oa]s?|impetrantes?|impetrad[oa]s?|pacientes?|exequentes?"
    r"|executad[oa]s?|reclamantes?|reclamad[oa]s?|interessad[oa]s?|v[íi]timas?|querelantes?|querelad[oa]s?"
    r"|indiciad[oa]s?|denunciad[oa]s?|acusad[oa]s?|investigad[oa]s?|representad[oa]s?|partes?|demandantes?"
    r"|demandad[oa]s?|litisconsortes?|assistentes?|suscitantes?|suscitad[oa]s?|polo (?:ativo|passivo)"
    r"|sucedid[oa]s?|sucessor(?:a|es|as)?|benefici[áa]ri[oa]s?"
)
_ROTULO_DE_PARTE = f"{_PAPEL_DE_PARTE}|{_ABREVIACAO_DE_PARTE}"
# Papel de representante: "Advogado do(a) APELANTE:", "ADV.(A/S) :", "REPRESENTANTE(S) POLO ATIVO:".
_ROTULO_DE_REPRESENTANTE = (
    r"advogad[oa]s?|adv|procurador(?:a|es|as)?|proc|curador(?:a|es)?|defensor(?:a|es)?"
    r"|representantes?(?:\s*\(s\))?(?: polo (?:ativo|passivo))?"
)
# Em minúsculas, sem ``re.I``: ver :func:`_rotulos`.
_ROTULO = re.compile(
    rf"(?<![\w.])(?:(?P<representante>{_ROTULO_DE_REPRESENTANTE})|(?:{_ROTULO_DE_PARTE}))\.?"
    r"(?:\s*\([^()\n]{0,8}\))*(?:\s+d[oa]s?(?:\([oa]s?\))?\s+[^\W\d_]+)?(?:\s*\d{1,2})?"
    # O travessão com espaço antes e depois (ou no fim da linha), que não é o hífen de dentro da palavra ou do
    # número; só vale no começo da linha (ver :func:`_rotulos`).
    r"(?:[ \t\xa0]*:|[ \t\xa0]+(?P<travessao>[–—-])(?=\s))"
    # A abreviação no começo da linha também sem dois-pontos: "\n RECTE FULANA" (cabeçalho do ``legado`` do TJES).
    rf"|(?m:^)[ \t\xa0]*(?:{_ABREVIACAO_DE_PARTE})(?=[ \t\xa0]+[^\W\d_])"
    # O papel com "(S)" também sem dois-pontos: "APELANTE(S) FULANA" (cabeçalho do acórdão do TJDFT, descolado).
    rf"|(?<![\w.])(?:{_ROTULO_DE_PARTE})\(s\)(?=[ \t\xa0]+[^\W\d_])"
    # Na prosa da ementa e da sentença, o papel vem no verbo: "ação proposta por FULANA", "em face de BELTRANO",
    # "ação que lhe move FULANA", "substituto processual de FULANA".
    r"|\b(?:requerid|ajuizad|propost|movid|interpost|impetrad|oferecid|apresentad|formulad|promovid|manejad"
    r"|opost|ofertad)[oa]s?\s+(?:por|pel[oa])\b|\bem (?:face|favor|desfavor|benef[íi]cio) d[eoa]s?\b"
    r"|\bsubstitut[oa] processual d[eoa]s?\b|\blhe\s+mov(?:e|em)\b",
)
# As letras que o ``re.I`` também casa com "i" e "s" e que o ``lower`` não troca, ou troca por duas ("İ").
_COMO_NO_RE_I = str.maketrans("İıſ", "iis")


# O papel sem dois-pontos na prosa do acórdão, depois de "é", "são", "como" ou "e", e o artigo depois dele: "em que é
# RECORRENTE FULANA e é RECORRIDO BELTRANO", "em que figuram como apelante FULANA e como apelado o ESTADO", "como
# recorrentes/recorridos o Ministério Público e FULANA". Em minúsculas, como o ``_ROTULO``.
_PAPEL_NA_PROSA = re.compile(
    rf"(?<![\w.])(?:é|são|como|e)\s+(?:parte\s+)?(?:{_PAPEL_DE_PARTE})(?:/(?:{_PAPEL_DE_PARTE}))?"
    r"(?:\s+(?:o|a|os|as))?(?=\s+[^\W\d_])"
)
# A frase do papel na prosa: do "em que" ao ponto que fecha a frase, até 400 letras.
# Sem o "\b" do começo, que impediria a busca de pular até o literal; o vizinho de antes se confere à parte.
_EM_QUE = re.compile(r"em que\b")
_FRASE_DO_EM_QUE = 400
# Fim de frase: o ponto e a palavra que começa a seguinte ("FULANA. ACORDAM", "FULANA. Os"), e não o ponto da
# abreviação seguido da conjunção ("EMPRESA S.A. e BELTRANO", "LTDA. E SICRANO") nem o da inicial do nome ("FULANA M.
# TAL").
_FIM_DE_FRASE = re.compile(r"(?<![\s(][A-ZÀ-Ý])\.\s+(?:[A-ZÀ-Ý]{2}|[A-ZÀ-Ý][a-zà-ÿ])")


@dataclass(frozen=True)
class _Rotulo:
    """Onde está um rótulo no texto legível e de que tipo ele é."""

    inicio: int
    fim: int
    representante: bool = False
    # Onde acaba a frase do papel na prosa, e com ela o trecho dele.
    limite: int | None = None


def _rotulos(legivel: str) -> list[_Rotulo]:
    """Os rótulos de ``legivel``, procurados no texto em minúsculas, com as mesmas posições.

    As letras do padrão são todas minúsculas. Com ``re.I``, cada começo de palavra tentaria as
    dezenas de rótulos um a um; sem ele, o rótulo que não começa pela letra é pulado na hora, e a
    busca leva menos da metade do tempo, com os mesmos achados (o grupo achado vem em minúsculas).

    O rótulo com travessão ("Agravante - FULANA", do SAJ antigo do TJRN) só conta no começo da linha: no
    meio dela, o travessão separa os tópicos da ementa ("RECURSO DO AUTOR - CULPA EXCLUSIVA"). O papel na prosa
    só conta na frase que o "em que" abre: fora dela, "PARTE AUTORA E RÉ CONHECIDOS" não cita parte. Ele é
    procurado só nessas frases: no texto inteiro, o "e" antes de cada papel custaria um quarto do tempo da busca.
    """
    minusculo = legivel.translate(_COMO_NO_RE_I).lower()
    rotulos = [
        _Rotulo(rotulo.start(), rotulo.end(), representante=rotulo.group("representante") is not None)
        for rotulo in _ROTULO.finditer(minusculo)
        if not rotulo.group("travessao") or _abre_a_linha(legivel, rotulo.start())
    ]
    rotulos += _papeis_na_prosa(legivel, minusculo)
    return sorted(rotulos, key=lambda rotulo: rotulo.inicio)


def _papeis_na_prosa(legivel: str, minusculo: str) -> list[_Rotulo]:
    """Os papéis sem dois-pontos de cada frase aberta por "em que" ("autos de Apelação, em que é apelante")."""
    papeis: list[_Rotulo] = []
    visto = 0
    for em_que in _EM_QUE.finditer(minusculo):
        antes = minusculo[em_que.start() - 1 : em_que.start()]
        if antes.isalnum() or antes == "_":
            continue
        fim_da_frase = _FIM_DE_FRASE.search(legivel, em_que.end(), em_que.end() + _FRASE_DO_EM_QUE)
        limite = fim_da_frase.start() if fim_da_frase else em_que.end() + _FRASE_DO_EM_QUE
        # O papel que começa antes do fim da frase, com folga para o fim dele e o começo do nome depois.
        papeis.extend(
            _Rotulo(papel.start(), papel.end(), limite=limite)
            for papel in _PAPEL_NA_PROSA.finditer(minusculo, max(em_que.end(), visto), limite + 40)
            if papel.start() < limite
        )
        visto = max(visto, limite)
    return papeis


def _abre_a_linha(texto: str, posicao: int) -> bool:
    """Se entre o começo da linha e ``posicao`` só há espaço."""
    while posicao and texto[posicao - 1] in " \t\xa0":
        posicao -= 1
    return not posicao or texto[posicao - 1] == "\n"


# Onde termina o trecho do rótulo, além do rótulo seguinte e da quebra de linha.
_FIM_DO_TRECHO = re.compile(
    r"(?i:\b(?:relator[a]?|revisor[a]?|redator[a]?|desembargador[a]?|ju[íi]z[a]?|ministr[oa]|ementa"
    r"|ac[óo]rd[ãa]o|decis[ãa]o|vistos|senten[çc]a|processo|origem|comarca|[óo]rg[ãa]o|assunto|classe)\b"
    r"|\bdesa?\.(?!\w))"
)
# Separa os nomes de uma lista: "FULANA, BELTRANA E SICRANO", "FULANA - SP123456", "FULANA (OAB 1/SP)".
_ENTRE_NOMES = re.compile(r"([,;(]|\s[–—-]\s|\s+[eE]\s+|\s{3,})")
_PREFIXO_DO_NOME = re.compile(
    r"^(?:(?:dr|dra|sr|sra|des|exm[oa]|ilm[oa])\.?\s+|(?:esp[óo]lio|herdeiros?|sucessores?|massa falida)\s+d[aeo]s?\s+"
    r"|(?:representad[oa]s?|assistid[oa]s?)(?:\s+legalmente)?(?:\s+neste ato)?\s+por\s+)+",
    re.I,
)
_PALAVRA_DO_NOME = r"[A-ZÀ-Ý][A-Za-zÀ-ÿ'’´`-]*\.?"
_CONECTIVO = r"(?:d[aeo]s?|d'|e|di|del|du|van|von|der)"
_NOME_NO_INICIO = re.compile(rf"^{_PALAVRA_DO_NOME}(?:[ \t\xa0]+(?:{_CONECTIVO}[ \t\xa0]+)*{_PALAVRA_DO_NOME})*")
# Palavras que não são de nome e encerram o nome antes delas (o rótulo seguinte sem dois-pontos,
# o cargo, a ementa em maiúsculas que vem depois do rótulo).
_NAO_E_NOME = frozenset(
    {
        "APELANTE", "APELANTES", "APELADO", "APELADA", "APELADOS", "AGRAVANTE", "AGRAVADO", "AGRAVADA", "AUTOR",
        "AUTORA", "REU", "RÉU", "RE", "RÉ", "REQUERENTE", "REQUERIDO", "REQUERIDA", "RECORRENTE", "RECORRIDO",
        "RECORRIDA", "EMBARGANTE", "EMBARGADO", "EMBARGADA", "IMPETRANTE", "IMPETRADO", "IMPETRADA", "PACIENTE",
        "EXEQUENTE", "EXECUTADO", "EXECUTADA", "RECLAMANTE", "RECLAMADO", "INTERESSADO", "INTERESSADA", "VITIMA",
        "VÍTIMA", "ADVOGADO", "ADVOGADA", "ADVOGADOS", "ADV", "PROCURADOR", "PROCURADORA", "CURADOR", "DEFENSOR",
        "DEFENSORA", "REPRESENTANTE", "RELATOR", "RELATORA", "REVISOR", "REDATOR", "DES", "DESEMBARGADOR",
        "DESEMBARGADORA", "JUIZ", "JUÍZA", "JUIZA", "MINISTRO", "MINISTRA", "PROMOTOR", "PROMOTORA", "PARTE",
        "PARTES", "POLO", "ATIVO", "PASSIVO", "OUTRO", "OUTROS", "OUTRA", "OUTRAS", "SEM", "REPRESENTAÇÃO",
        "REPRESENTACAO", "NOS", "AUTOS", "NÃO", "NAO", "CONSTA", "JUÍZO", "JUIZO", "DIREITO", "VARA", "COMARCA",
        "CÍVEL", "CIVEL", "CRIMINAL", "ESPECIAL", "JUIZADO", "TURMA", "CÂMARA", "CAMARA", "TRIBUNAL", "SECRETÁRIO",
        "SECRETARIO", "DELEGADO", "DELEGADA", "COMANDANTE", "DIRETOR", "DIRETORA", "PRESIDENTE", "GERENTE", "CHEFE",
        "PREFEITO", "GOVERNADOR", "PÚBLICO", "PUBLICO", "PÚBLICA", "PUBLICA", "FEDERAL", "ESTADUAL", "MUNICIPAL",
        "NACIONAL", "ESTADO", "MUNICÍPIO", "MUNICIPIO", "JUSTIÇA", "JUSTICA", "RECURSO", "AGRAVO", "AÇÃO", "ACAO",
        "CRIME", "CIVIL", "PENAL", "LEI", "ART", "ARTIGO", "EMENTA", "ACÓRDÃO", "ACORDAO", "DECISÃO", "DECISAO",
        "VISTOS", "SENTENÇA", "SENTENCA", "PROCESSO", "ORIGEM", "ÓRGÃO", "ORGAO", "ASSUNTO", "CLASSE", "DATA",
        "MENOR", "MESMO", "MESMA", "MESMOS", "IDEM", "DESCONHECIDO", "DESCONHECIDOS", "INCERTOS", "TERCEIROS",
        "HERDEIROS", "SUCESSORES", "OAB", "CPF", "CNPJ", "INTEIRO", "TEOR", "COM", "PARA", "POR", "PELO", "PELA",
        "PELOS", "PELAS", "QUE", "NO", "NA", "NAS", "AO", "AOS", "OS", "AS", "UM", "UMA", "CUSTOS", "LEGIS", "DANO",
        "MORAL", "MATÉRIA", "MATERIA", "ABORDADA", "AUDITOR", "FISCAL", "CENTRAIS", "COLEGIADO", "RECURSAL",
        "JUIZADOS", "PRELIMINAR", "PRELIMINARES", "REPRESENTADO", "REPRESENTADA", "REPRESENTADOS", "NESTE", "ATO",
        "LEGALMENTE", *_UF.split("|"), "II", "III", "IV", "VI", "VII",
        "VIII", "IX", "XI", "XII", "LV", "CPC", "CPP", "CDC", "CLT", "CID", "INCISO", "ALÍNEA", "ALINEA", "ANEXO",
        "ANEXOS", "FLS", "PROVIDO", "PROVIDA", "PROVIDOS", "DESPROVIDO", "DESPROVIDA", "PARCIALMENTE", "DANOS",
        "MANTIDO", "MANTIDA", "MANTIDOS", "CONFIGURADO", "CONFIGURADOS", "AFASTADO", "AFASTADA", "COBRANÇA",
        "PRETÉRITA", "ASSINATURAS", "ASSINATURA", "FALSIFICADAS", "CONTRATO", "EMPRÉSTIMO", "CONSIGNADO",
        "DESCONTOS", "INDEVIDOS", "JUROS", "DUPLICIDADE", "MORATÓRIO", "MORATÓRIOS", "TERMO", "INICIAL", "VALOR",
        "QUANTUM", "INDENIZATÓRIO", "QUANTITATIVO", "EXPRESSO", "ARBITRADO", "PROVA", "PERICIAL", "POSSE", "ILEGAL",
        "ARMA", "FOGO", "USO", "RESTRITO", "PRETENSÃO", "EXPOSTA", "APENAS", "AMPLA", "DEFESA", "DENEGO",
        "SEGURANÇA", "ORDEM", "CONCEDIDA", "DEMORA", "INJUSTIFICADA", "EXTINGO", "EXTINTO", "JULGO", "JULGOU",
        "INDEFERIU", "CONFORME", "ESCRITURA", "OCUPANTES", "IMÓVEL", "IMOVEL", "CREDOR", "CREDORA", "DEVEDOR",
        "DEVEDORA", "FIDUCIÁRIO", "ATINGIDA", "CONTRA", "COMO", "EMBARGOS", "TERCEIRO", "CABE", "JUSTAMENTE",
        "ESSA", "ESSE", "ESTA", "ESTE", "NESTA", "CONTUDO", "RELATIVAMENTE", "RAZÕES", "GENITORA", "GENITOR",
        "CIDADÃOS", "BRASILEIROS", "CINCO", "MIL", "NOVE", "REAIS", "SESSENTA", "CENTAVOS", "VENDA", "OFICIAL",
        "MÉDICO", "MÉDICA", "MEDICO", "MEDICA", "PERITO", "PERITA", "DENTISTA", "PSICÓLOGO", "PSICÓLOGA", "ENFERMEIRO",
        "ENFERMEIRA", "ASSESSOR", "ASSESSORA", "PERFIL", "JURÍDICA", "JURIDICA", "CASO", "EXAME", "SUAS", "SEUS", "SUA",
        "SEU", "ONIX", "TNL",
        "PCS", "RIACHO", "RELATÓRIO", "RELATORIO", "VOTO", "SAÚDE", "SAUDE",
    }
)
# Firma individual: o nome antes dela é o do dono, e a marca não é palavra do nome.
_MARCA_DE_FIRMA = frozenset({"ME", "EPP", "EIRELI", "MEI"})
# Fim de palavra de texto, não de nome ("RESPONSABILIDADE", "INDEFERIMENTO", "AUSÊNCIA", "ALEGAÇÃO").
_FIM_QUE_NAO_E_DE_NOME = re.compile(
    r"(?:DADE|MENTO|ÊNCIA|ENCIA|ÂNCIA|ANCIA|ISMO|ÇÃO|CAO|ÇÕES|COES|IVEL|ÍVEL|SSÃO|SSAO|IVOS|IVAS)$|-LHE"
)
# Nomes com esses fins ("NASCIMENTO", "CONCEIÇÃO"), que continuam sendo nome.
_NOMES_COM_FIM_DE_TEXTO = frozenset(
    {
        "CONCEIÇÃO", "CONCEICAO", "ASSUNÇÃO", "ASSUNCAO", "ASSUMPÇÃO", "ASSUMPCAO", "ENCARNAÇÃO", "ENCARNACAO",
        "ANUNCIAÇÃO", "ANUNCIACAO",
        "ASCENÇÃO", "ASCENCAO", "FALCAO", "PURIFICAÇÃO", "PURIFICACAO", "CONSOLAÇÃO", "CONSOLACAO",
        "NASCIMENTO", "SACRAMENTO", "PIEDADE", "TRINDADE", "SOLEDADE", "CARIDADE",
        "PRUDÊNCIA", "PRUDENCIA", "FLORÊNCIA", "FLORENCIA", "CONSTÂNCIA", "CONSTANCIA", "CLEMÊNCIA", "CLEMENCIA",
        "VALÊNCIA", "VALENCIA",
    }
)
# Raízes dos papéis em maiúsculas, para o rótulo colado no nome: "APELAD" + "O"/"A", "APELANT" + "E".
_RAIZ_EM_OA = "APELAD|AGRAVAD|EMBARGAD|RECLAMAD|RECORRID|REQUERID|IMPETRAD|INTERESSAD|EXECUTAD|QUERELAD"
_RAIZ_EM_E = "APELANT|AGRAVANT|EMBARGANT|RECLAMANT|RECORRENT|REQUERENT|IMPETRANT|EXEQUENT|QUERELANT"
# Rótulo colado no nome, sem espaço, como o TJPI às vezes manda ("FULANA DE TALAPELADO: BANCO").
_ROTULO_COLADO = re.compile(
    rf"(?<=[A-ZÀ-Ý]{{2}})((?:{_RAIZ_EM_OA}|ADVOGAD)[OA]S?|(?:{_RAIZ_EM_E})ES?)(?=\s*(?:\([^()]{{0,8}}\)\s*)?:)"
)


# Cabeçalho do acórdão do TJDFT, todo colado: "0716185-12.2024.8.07.0018APELANTE(S)FULANA DE TALAPELADO(S)DISTRITO
# FEDERALRelatorDesembargador BELTRANO". Os pontos em que falta o espaço: antes e depois do papel com "(S)", e antes
# e depois do cargo. "CORRÉU(S)" e "COAUTOR(S)" são palavras, e não o nome colado no papel; o "\\n" escapado do
# JSON não é letra.
_PAPEL_COM_S = re.compile(rf"(?:(?:{_RAIZ_EM_E})E|(?:{_RAIZ_EM_OA})[OA]|AUTORA?|RÉU?|REU|PACIENTE)\(S\)")
_COLADO_ANTES_DO_PAPEL = re.compile(r"(?<=[\dA-Za-zÀ-ÿ.])(?<!\\[nrt])(?<!\bCO)(?<!\bCOR)")
_COLADO_DEPOIS_DO_PAPEL = re.compile(r"\(S\)(?=[A-ZÀ-Ý])")
_CARGO_COLADO = re.compile(r"(Relator|Revisor)(a?)(Ju[íi]z|Desembargador)")
_COLADO_ANTES_DO_CARGO = re.compile(r"(?<=[A-ZÀ-Ý]{2})|(?<=\.)")


def _descolar_cabecalho(texto: str) -> str:
    """O cabeçalho do TJDFT com os espaços que faltam em volta do papel com "(S)" e do cargo.

    Procura os literais e confere só o vizinho deles: o lookbehind no início de cada alternativa
    rodaria em cada letra de cada sample.
    """
    if "(S)" in texto:
        texto = _PAPEL_COM_S.sub(
            lambda papel: (" " if _COLADO_ANTES_DO_PAPEL.match(papel.string, papel.start()) else "") + papel[0], texto
        )
        texto = _COLADO_DEPOIS_DO_PAPEL.sub("(S) ", texto)
    if "Relator" in texto or "Revisor" in texto:
        texto = _CARGO_COLADO.sub(
            lambda cargo: (" " if _COLADO_ANTES_DO_CARGO.match(cargo.string, cargo.start()) else "")
            + f"{cargo[1]}{cargo[2]} {cargo[3]}",
            texto,
        )
    return texto


def descolar_rotulos(texto: str) -> str:
    """Põe o espaço que falta entre o nome e o rótulo colado nele."""
    return _ROTULO_COLADO.sub(r" \1", _descolar_cabecalho(texto))


# Tag em linha, que não separa as palavras de um nome ("<b>FULANA</b> DE TAL").
_TAG_EM_LINHA = re.compile(r"</?(?:b|i|u|em|strong|span|font|a|mark|small|sup|sub)\b[^>]*>", re.I)


@lru_cache(maxsize=4)  # o extrator da família e o de nomes antes do registro leem o mesmo texto
def _texto_legivel(texto: str, *, todas: bool = False) -> str:
    """O texto de ``texto`` sem JSON, entidades e tags: os valores do JSON e o texto de HTML ou XML.

    Tag de bloco vira quebra de linha, e a quebra encerra o trecho de um rótulo. ``todas`` é passado a
    :func:`_textos_do_json`.
    """
    dado = _json(texto)
    if dado is not None:
        texto = "\n".join(_textos_do_json(dado, todas=todas))
    for _ in range(2):  # o XML do TJPE e do TJRR traz o HTML da ementa escapado
        texto = html.unescape(texto)
    texto = _TAG_EM_LINHA.sub("", descolar_rotulos(texto))
    return re.sub(r"<[^>]*>", "\n", texto).replace("\xa0", " ")


# Metadado da busca, que não cita parte: os temas do Falcão ("Horas Extras", que o rótulo de antes tomaria por nome)
# e as facetas e agregações dos portais (magistrados, órgãos, contagens). O extrator e o texto neutro não o leem.
_CHAVE_DE_METADADO = re.compile(r"temasTopFive|agrega[cç][oõ]es|aggregations|facet", re.I)


def _textos_do_json(dado: Any, *, todas: bool = False) -> Iterator[str]:
    """Os valores em string das chaves de ``dado``, fora os do metadado da busca (:data:`_CHAVE_DE_METADADO`).

    Como em :func:`_andar`, a string solta numa lista (``"ementa": ["..."]``) não entra. Com ``todas``, entram as
    duas, que :func:`nomes_pelo_hash` também lê.
    """
    if isinstance(dado, dict):
        for chave, valor in dado.items():
            if not todas and _CHAVE_DE_METADADO.match(chave):
                continue
            if isinstance(valor, str):
                yield valor
            else:
                yield from _textos_do_json(valor, todas=todas)
    elif isinstance(dado, list):
        for item in dado:
            if not isinstance(item, str):
                yield from _textos_do_json(item, todas=todas)
            elif todas:
                yield item


def _parece_nome(nome: str) -> bool:
    """Se ``nome`` tem de 2 a 9 palavras e nenhuma delas é de texto (cargo, rótulo, ementa em maiúsculas)."""
    palavras = [
        p for p in nome.split() if not re.fullmatch(_CONECTIVO, p, re.I) and p.upper().strip(".") not in _MARCA_DE_FIRMA
    ]
    if not 2 <= len(palavras) <= 9:
        return False
    for palavra in palavras:
        maiuscula = palavra.upper().strip(".")
        if maiuscula in _NAO_E_NOME:
            return False
        if _FIM_QUE_NAO_E_DE_NOME.search(maiuscula) and maiuscula not in _NOMES_COM_FIM_DE_TEXTO:
            return False
    return True


def _fora_do_nome(palavra: str, *, inicio: bool) -> bool:
    """Se ``palavra`` não é do nome: palavra de texto ou letra solta no início ("D E C I S Ã O")."""
    maiuscula = palavra.upper().strip(".")
    if any(pedaco in _NAO_E_NOME or pedaco in _MARCA_DE_FIRMA for pedaco in maiuscula.split("-")):
        return True
    return len(palavra) == 1 and inicio


def _nomes_da_lista(trecho: str) -> list[str]:
    """Os nomes da lista ``trecho`` ("FULANA, BELTRANA E SICRANO"), um por item, sem partir o nome no " E ".

    O pedaço de uma palavra só depois do " E " é do nome de antes, se o de antes é nome e os dois juntos também: o
    sobrenome ("FULANA DE TAL E SILVA") e o da firma individual ("FULANA E SILVA ME"). Com outra palavra, como a marca
    de empresa, ou com a empresa de uma palavra, o pedaço é outro item ("FULANA E CLARO S.A.", "FULANA E UNIMED"); a
    razão social com " E " no meio ("AGRICULTURA E PECUARIA LTDA") fica pela palavra de empresa.
    """
    itens = _ENTRE_NOMES.split(trecho)
    pedacos = [itens[0]]
    for separador, pedaco in zip(itens[1::2], itens[2::2], strict=True):
        palavras = [p for p in pedaco.split() if p.upper().strip(".") not in _MARCA_DE_FIRMA]
        junto = pedacos[-1] + separador + pedaco
        e_de_um_nome = len(palavras) == 1 and _nome_do_pedaco(pedacos[-1]) and _nome_do_pedaco(junto)
        if separador.strip() in ("e", "E") and e_de_um_nome:
            pedacos[-1] = junto
        else:
            pedacos.append(pedaco)
    return [nome for pedaco in pedacos if (nome := _nome_do_pedaco(pedaco))]


def _nome_do_pedaco(pedaco: str) -> str | None:
    """O nome de pessoa no começo de ``pedaco``, até a primeira palavra que não é de nome."""
    pedaco = pedaco.strip()
    if fica_no_sample(pedaco):  # "TELEFONICA BRASIL S.A.", que o corte abaixo reduziria a "TELEFONICA BRASIL S."
        return None
    nome = _inicio_do_nome(pedaco)
    return nome if nome and _parece_nome(nome) and not fica_no_sample(nome) else None


def _inicio_do_nome(pedaco: str) -> str:
    """As palavras de nome no começo de ``pedaco``, sem o tratamento ("Dr.") e até a primeira que não é de nome."""
    achado = _NOME_NO_INICIO.match(_PREFIXO_DO_NOME.sub("", pedaco.strip()))
    if achado is None:
        return ""
    palavras: list[str] = []
    for palavra in achado.group(0).split():
        if _fora_do_nome(palavra, inicio=not palavras):
            break
        if len(palavra) > 2 and palavra.endswith("."):  # fim da frase ou abreviação ("Serv. da Sec.")
            palavras.append(palavra.rstrip("."))
            break
        palavras.append(palavra)
    while palavras and re.fullmatch(_CONECTIVO, palavras[-1], re.I):
        palavras.pop()
    return " ".join(palavras)


def nomes_por_rotulo(texto: str) -> Nomes:
    """Nomes depois de um papel processual com dois-pontos ("APELANTE: FULANA DE TAL") ou travessão ("Agravante - ").

    O trecho de cada rótulo vai até o rótulo seguinte, a quebra de linha ou o
    cargo do magistrado ("RELATOR"); uma lista ("ADVOGADO: FULANA, BELTRANA E
    SICRANO") rende um nome por item. Nome que não parece nome (a ementa em
    maiúsculas depois do rótulo, o órgão) fica de fora.
    """
    legivel = _texto_legivel(texto)
    rotulos = _rotulos(legivel)
    partes: list[str] = []
    representantes: list[str] = []
    for indice, rotulo in enumerate(rotulos):
        fim = rotulos[indice + 1].inicio if indice + 1 < len(rotulos) else len(legivel)
        fim = min(fim, rotulo.fim + 400, rotulo.limite or fim)
        trecho = _linhas_de_nomes(legivel[rotulo.fim : fim].lstrip(" \t\n\r["))
        corte = _FIM_DO_TRECHO.search(trecho)
        trecho = trecho[: corte.start()] if corte else trecho
        destino = representantes if rotulo.representante else partes
        destino.extend(_nomes_da_lista(trecho))
    for verbo in _VERBO_DA_PARTE.finditer(legivel):
        # Só a frase antes do verbo, até 200 letras: "Vistos. FULANA e BELTRANO ajuizaram" dá "FULANA e BELTRANO".
        trecho = re.split(r"[\n.;:]", legivel[max(0, verbo.start() - 200) : verbo.start()])[-1]
        partes.extend(_nomes_da_lista(trecho))
    return partes, representantes


# O número do item de uma lista: "1. FULANA", "2 .   BELTRANO" (o PJe da Justiça do Trabalho).
_ITEM_DE_LISTA = re.compile(r"^[ \t]*\d{1,2}[ \t]*[.)][ \t]+")


def _linhas_de_nomes(trecho: str) -> str:
    """A primeira linha de ``trecho`` e as seguintes que começam por nome ("Agravado(s): FULANO", "BELTRANO").

    Na lista numerada ("1. FULANA", "2. BELTRANO"), o número sai, e a linha em branco antes do item não encerra a
    lista; fora dela, encerra.
    """
    linhas = trecho.split("\n")
    fica = [_ITEM_DE_LISTA.sub("", linhas[0], count=1)]
    em_branco = False
    for linha in linhas[1:]:
        if not linha.strip():
            em_branco = True
            continue
        nomes = _ITEM_DE_LISTA.sub("", linha, count=1)
        if em_branco and nomes == linha:
            break
        if _nome_do_pedaco(_ENTRE_NOMES.split(nomes.strip())[0]) is None:
            break
        fica.append(nomes)
        em_branco = False
    return " ; ".join(fica)


# O verbo que tem a parte antes dele, na prosa: "Vistos. FULANA e BELTRANO ajuizaram ação", "Fulana propôs".
_VERBO_DA_PARTE = re.compile(
    r"(?<=\s)(?:ajuiz(?:ou|aram)|prop(?:[ôo]s|useram)|interp(?:[ôo]s|useram)|impetr(?:ou|aram)"
    r"|ingress(?:ou|aram)|mov(?:eu|eram))\b"
)


_NOME_COMPOSTO = rf"{_PALAVRA_DO_NOME}(?:[ \t]+(?:{_CONECTIVO}[ \t]+)*{_PALAVRA_DO_NOME})+"
# Magistrado citado pelo cargo, que fica ("Relator: Des. FULANO", "Juíza de Direito Fulana").
_MAGISTRADO = re.compile(
    r"(?i:\b(?:relator[a]?|rel\.|revisor[a]?|redator[a]?|vogal|presidente|desa?\.|desembargador(?:a|es|as)?|ju[íi]z[a]?"
    r"|ministr[oa]|min\.|magistrad[oa]|julgador[a]?)(?:\s*\([^()]{0,4}\))?"
    r"(?:\s+(?:de direito|federal|convocad[oa]|substitut[oa]|designad[oa]|para o ac[óo]rd[ãa]o))*\s*[:.,-]?\s*"
    r"(?:(?:des\.|desembargador[a]?|ju[íi]z[a]?|dr[aª]?\.?|min\.|ministr[oa])\s+)*)"
    rf"({_NOME_COMPOSTO})"
)
# Magistrado que assina, com o cargo na linha de baixo ("FULANO DE TAL\nJuiz de Direito Relator").
_MAGISTRADO_QUE_ASSINA = re.compile(
    rf"^[ \t]*({_NOME_COMPOSTO})[ \t]*\n\s*"
    r"(?i:ju[íi]z[a]?|desembargador[a]?|relator[a]?|ministr[oa])\b",
    re.M,
)
# Lugar com nome de santo ou de pessoa ("São Paulo", "Santa Maria", "Lei Maria da Penha").
_LUGAR = re.compile(
    rf"\b(?:S[ãa]o|Sant[oa]|SÃO|SANT[OA]|Lei|LEI|Rio|RIO|Vila|VILA|Jardim|JARDIM|Rua|RUA|Avenida|AVENIDA|Riacho|RIACHO"
    rf"|Munic[íi]pio d[eoa]|MUNIC[ÍI]PIO D[EOA]|Comarca d[eoa]|COMARCA D[EOA]|Ju[íi]zo d[eoa])"
    rf"[ \t]+(?:{_CONECTIVO}[ \t]+)?{_PALAVRA_DO_NOME}(?:[ \t]+(?:{_CONECTIVO}[ \t]+)?{_PALAVRA_DO_NOME})?"
)


def neutro_jurisprudencia(texto: str) -> list[str]:
    """Magistrados citados pelo cargo, lugares e os campos de órgão e relator do JSON."""
    legivel = _texto_legivel(texto)
    return [
        *neutro_json(texto),
        *(
            nome
            for achado in (*_MAGISTRADO.findall(legivel), *_MAGISTRADO_QUE_ASSINA.findall(legivel))
            if (nome := _inicio_do_nome(achado))
        ),
        *(achado.group(0) for achado in _LUGAR.finditer(legivel)),
    ]


# OAB sem o rótulo, depois do nome e de um travessão: "FULANA - SP246553-A", "FULANA – OAB/PA" fica com o OAB.
_OAB_SEM_ROTULO = re.compile(rf"(\s[–—-]\s*(?:{_UF}))(\d{{3,7}})(?=-?[A-Z]?\b)")
# Sigla da UF colada no número, em qualquer ponto (texto dos documentos do PDPJ).
_OAB_DE_UF = re.compile(rf"\b({_UF})(\d{{4,7}})(?=-?[A-Z]?\b)")


def zerar_oab_sem_rotulo(texto: str) -> str:
    """Zera a inscrição na OAB escrita sem o rótulo depois do nome ("FULANA - SP246553-A")."""
    return _OAB_SEM_ROTULO.sub(lambda m: m.group(1) + _zerar(m.group(2)), texto)


# Nome em maiúsculas grudado na palavra de antes ou no "da" de depois ("absolverJOANA", "JOANA EXEMPLARda").
_GRUDADO_ANTES = re.compile(r"(?<=[a-zà-ÿ]{3})(?=[A-ZÀ-Ý]{3,} [A-ZÀ-Ý]{2,})")
_GRUDADO_DEPOIS = re.compile(r"(\b[A-ZÀ-Ý]{2,} [A-ZÀ-Ý]{3,})(?=d[aeo]s? )")


def preparar_jurisprudencia(texto: str) -> str:
    """Descola o rótulo e a palavra grudados no nome, para a troca achar o nome inteiro, e zera a OAB sem rótulo."""
    texto = _GRUDADO_DEPOIS.sub(r"\1 ", _GRUDADO_ANTES.sub(" ", descolar_rotulos(texto)))
    return zerar_oab_sem_rotulo(texto)


# ---------- API do PDPJ (JusBR e PDPJ) ----------

# Campos de dado pessoal fora do nome, que saem com "REDACTED" (número fica com os dígitos zerados).
_CAMPOS_PESSOAIS = (
    "email|telefone|celular|endereco|logradouro|bairro|cep|complemento|rg|passaporte|login|cpf"
    "|nomeMae|nomePai|nomeGenitora|nomeGenitor|filiacao|dataNascimento|oab|numeroOab|inscricaoOab"
)
_CAMPO_PESSOAL = re.compile(rf'("(?:{_CAMPOS_PESSOAIS})"\s*:\s*)({_STRING_JSON}|-?\d+)', re.I)
# O que a fonte (ou a captura antiga do JusBR) já redigiu: "[REDIGIDO]", "REDACTED", "[CPF_REDACTED]".
_MARCA_DE_REDIGIDO = re.compile(r"\[?(?:redigido|redacted|[a-z]+_redacted)\]?", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _cpf_ou_cnpj_valido(digitos: str) -> bool:
    """Se ``digitos`` (11 ou 14) têm o dígito verificador de CPF ou CNPJ, que distingue o documento de um id."""
    if len(set(digitos)) == 1:
        return False

    def digito(numeros: str, pesos: Iterable[int]) -> int:
        resto = sum(int(n) * p for n, p in zip(numeros, pesos, strict=False)) % 11
        return 0 if resto < 2 else 11 - resto

    if len(digitos) == 11:
        return all(digito(digitos[:n], range(n + 1, 1, -1)) == int(digitos[n]) for n in (9, 10))
    pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return len(digitos) == 14 and all(digito(digitos[:n], pesos[13 - n :]) == int(digitos[n]) for n in (12, 13))


def _documentos_do_json(dado: Any) -> set[str]:
    """Números de CPF e CNPJ do JSON do PDPJ: o ``numero`` ao lado de ``tipo`` CPF/CNPJ e o valor com dígito válido.

    O PDPJ manda o CPF ora como texto, ora como número, que perde o zero à esquerda.
    """
    numeros: set[str] = set()
    for valor in (dado, *(valor for _, valor in _andar(dado))):
        if isinstance(valor, dict) and str(valor.get("tipo", "")).upper() in {"CPF", "CNPJ"}:
            numeros.add(str(valor.get("numero", "")))
    for _, valor in _andar(dado):
        if isinstance(valor, str) and valor.isdigit() and _cpf_ou_cnpj_valido(valor):
            numeros.add(valor)
        elif (
            isinstance(valor, int)
            and not isinstance(valor, bool)
            and valor > 0
            and any(_cpf_ou_cnpj_valido(str(valor).zfill(n)) for n in (11, 14))
        ):
            numeros.add(str(valor))
    return {numero for numero in numeros if numero.isdigit() and set(numero) != {"0"}}


def preparar_pdpj(texto: str) -> str:
    """Tira do JSON e do texto dos documentos o dado pessoal que não é nome: CPF, e-mail, endereço, telefone.

    O nome da parte e do representante fica para a troca por fictício, que vale
    também no texto dos documentos do mesmo processo.
    """

    def redigir(achado: re.Match[str]) -> str:
        valor = achado.group(2)
        cru = valor.strip('"')
        if not cru or set(cru) <= set("0.-/") or _MARCA_DE_REDIGIDO.fullmatch(cru):
            return achado.group(0)
        if not valor.startswith('"'):  # número do JSON, que não pode ter zero à esquerda
            return achado.group(1) + "0"
        return achado.group(1) + (_zerar(valor) if cru.isdigit() else '"REDACTED"')

    texto = _CAMPO_PESSOAL.sub(redigir, texto)
    for numero in sorted(_documentos_do_json(_json(texto)), key=len, reverse=True):
        texto = re.sub(rf"([:,\[]\s*){numero}(?=\s*[,}}\]])", r"\g<1>0", texto)
        texto = re.sub(rf"(?<![\w.]){numero}(?![\w.])", _zerar(numero), texto)
    texto = _EMAIL.sub("[EMAIL_REDACTED]", texto)
    # OAB no texto do documento, sem rótulo: "FULANA DF12345-A".
    return _OAB_DE_UF.sub(lambda m: m.group(1) + _zerar(m.group(2)), texto)


def nomes_pdpj(texto: str) -> Nomes:
    """Partes, outros nomes, representantes e signatários do JSON, e os nomes por rótulo do texto dos documentos."""
    partes, representantes = nomes_por_rotulo(texto)
    for chave, valor in _andar(_json(texto)):
        if chave == "partes" and isinstance(valor, list):
            for parte in (p for p in valor if isinstance(p, dict)):
                partes.append(parte.get("nome") or "")
                partes.extend(o.get("nome") or "" for o in parte.get("outrosNomes") or [] if isinstance(o, dict))
                representantes.extend(
                    r.get("nome") or "" for r in parte.get("representantes") or [] if isinstance(r, dict)
                )
        elif chave == "signatarios" and isinstance(valor, list):
            representantes.extend(s.get("nome") or "" for s in valor if isinstance(s, dict))
    return partes, representantes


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
    r'(<td[^>]*class="descricaoMovimentacaoProcesso"(?:[^<]|<(?!/td>))*?<span style="font-style: italic;">)'
    r"(?:[^<]|<(?!/td>))*?(</span>)",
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
_TEXTO_COMUNICACAO = re.compile(rf'("texto":\s*){_STRING_JSON}')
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
    """Órgão julgador, jurisdição, endereço do órgão, magistrado e meio de publicação nos JSON (PJe, Comunica CNJ).

    A lista sob a chave também conta, com os textos dela e os dos dicionários
    dela: as ``facets`` do Solr do TJES trazem os juízes e desembargadores como
    ``["NOME", 5, "OUTRO", 3]``, e as ``agregacoes`` do TJDFT, como
    ``[{"nome": "NOME", "total": 5}]``.
    """
    return [
        trecho
        for chave, valor in _andar(_json(texto))
        if isinstance(valor, (str, list)) and _CHAVE_NEUTRA.search(chave)
        for item in (valor if isinstance(valor, list) else [valor])
        for trecho in (item.values() if isinstance(item, dict) else [item])
        if isinstance(trecho, str)
    ]


_CHAVE_NEUTRA = re.compile(r"orgao|jurisdicao|endereco|magistrad|relator|revisor|juiz|desembargador|meio", re.I)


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
    # Página que cita muitas pessoas: a conferência de sobras deixa passar os NOMES_FREQUENTES.
    muitas_pessoas: bool = False

    def cobre(self, caminho: Path) -> bool:
        """Se o sample em ``caminho`` é desta família."""
        return casa_com(caminho, self.padroes)


@cache
def _no_repositorio(caminho: Path) -> str | None:
    """``caminho`` relativo à raiz do repositório, ou ``None`` fora dele (teste com tmp_path).

    Guardado por processo: o ``resolve`` consulta o disco, e a coleta da guarda dos samples
    confere cada sample contra todas as famílias.
    """
    try:
        return caminho.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return None


def casa_com(caminho: Path, padroes: Iterable[str]) -> bool:
    """Se ``caminho`` (no repositório) casa com algum dos ``padroes`` relativos à raiz."""
    relativo = _no_repositorio(caminho.absolute())  # o relativo resolvido na pasta de agora
    return relativo is not None and any(fnmatch(relativo, padrao) for padrao in padroes)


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
    Familia(
        "PDPJ (API)", ("tests/pdpj/samples/*/*", "tests/jusbr/samples/*/*"), nomes_pdpj, neutro_json, preparar_pdpj
    ),
    Familia(
        "Jurisprudência",
        tuple(
            f"tests/{pasta}/*.{extensao}"
            for pasta in ("*/samples/cjsg", "*/samples/cjpg", "stf/samples/listar_decisoes", "falcao/samples/pesquisa")
            for extensao in ("html", "json", "xml")
        ),
        nomes_por_rotulo,
        neutro_jurisprudencia,
        preparar_jurisprudencia,
        muitas_pessoas=True,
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


_MARCA_DO_BASE64 = "__html_em_base64_"
"""Começo da string que fica no lugar de cada HTML em Base64 enquanto o resto se troca: o JSON continua válido para os
extratores e o texto neutro (:func:`neutro_json`), e a marca, em minúsculas e sem dígito, não parece nome nem número."""
# O índice da marca vai em letras (``0`` -> ``a``), para nenhum padrão de número a tocar.
_PARA_LETRAS = str.maketrans("0123456789", "abcdefghij")
_PARA_DIGITOS = str.maketrans("abcdefghij", "0123456789")
_MARCA_RE = re.compile(rf'"{_MARCA_DO_BASE64}([a-j]+)__"')


def _marca(indice: int) -> str:
    """A string JSON da marca do ``indice``-ésimo HTML."""
    return f'"{_MARCA_DO_BASE64}{str(indice).translate(_PARA_LETRAS)}__"'


@dataclass(frozen=True)
class Base64Embutido:
    """O HTML em Base64 de uma string do JSON, decodificado (ver :func:`separar_base64`)."""

    literal: str
    """O valor como está no arquivo, com as aspas e os escapes do JSON."""
    texto: str
    """O HTML decodificado, lido como em :func:`ler`."""
    encoding: str
    fim: str
    """O espaço no fim do valor (o fim de linha que o portal põe), que volta depois do Base64."""

    def recodificado(self, texto: str) -> str:
        """A string JSON com ``texto`` no lugar do HTML; a original, se ``texto`` não mudou.

        O Base64 novo sai numa linha só, ainda que o original viesse quebrado em linhas.
        """
        if texto == self.texto:
            return self.literal
        return json.dumps(base64.b64encode(texto.encode(self.encoding)).decode("ascii") + self.fim)


@dataclass(frozen=True)
class Separado:
    """O texto do sample com a marca no lugar de cada HTML em Base64, e esses HTMLs (ver :func:`separar_base64`)."""

    moldura: str
    embutidos: tuple[Base64Embutido, ...] = ()

    @property
    def textos(self) -> list[str]:
        """A moldura e os HTMLs decodificados: o que os extratores e a conferência leem."""
        return [self.moldura, *(embutido.texto for embutido in self.embutidos)]

    def juntar(self, valores: Iterable[str]) -> str:
        """A moldura com os ``valores`` (strings JSON, na ordem dos HTMLs) no lugar das marcas.

        A marca que o ``preparar`` da família apagou, junto com a string inteira (o ``texto`` das comunicações, o
        campo pessoal do PDPJ), leva o valor dela embora.
        """
        if not self.embutidos:
            return self.moldura
        valores = list(valores)
        return _MARCA_RE.sub(lambda achado: valores[int(achado[1].translate(_PARA_DIGITOS))], self.moldura)


# Uma string JSON só com caracteres do Base64, espaço e escapes (``\n``, ``\/``, ``\u003d``): a candidata a HTML
# em Base64. Na forma sem alternância por caractere, que percorre o Base64 longo dez vezes mais rápido.
# Mais curta que isto (16 caracteres, 12 bytes, como ``<b>Ana</b>``) não guarda um HTML com nome; o lookahead
# descarta a string curta antes do ``json.loads``.
_BASE64_MINIMO = 16
_CARACTERE_BASE64 = r"[A-Za-z0-9+/= ]"
_STRING_BASE64 = re.compile(
    rf'"(?=[^"]{{{_BASE64_MINIMO}}}){_CARACTERE_BASE64}*(?:\\(?:[rnt/]|u[0-9a-fA-F]{{4}}){_CARACTERE_BASE64}*)*"'
)
# Com controle C0 (fora tabulação e quebras) no começo, o decodificado é binário, e não HTML. Só o começo: o HTML
# pode trazer um ``\x0b`` solto no meio, como a quebra manual do Word. O começo são os primeiros 256 caracteres.
_CONTROLE_C0 = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _html_em_base64(literal: str) -> Base64Embutido | None:
    """O HTML que a string JSON ``literal`` traz em Base64; ``None`` se não é Base64 ou não dá um HTML."""
    try:
        valor = json.loads(literal)
        compacto = "".join(valor.split())
        if len(compacto) < _BASE64_MINIMO:
            return None
        conteudo = binascii.a2b_base64(compacto, strict_mode=True)
    except (ValueError, binascii.Error):
        return None
    texto, encoding = ler(conteudo)
    if not texto.lstrip().startswith("<") or _CONTROLE_C0.search(texto, 0, 256):
        return None
    return Base64Embutido(literal, texto, encoding, valor[len(valor.rstrip()):])


def separar_base64(caminho: Path, texto: str) -> Separado:
    """``texto`` com cada HTML em Base64 das strings do JSON trocado por uma marca, e esses HTMLs.

    Vale para o sample JSON de uma família (também com BOM), em qualquer campo e
    dentro de lista. A string que não é Base64 (o texto puro, o Base64 cortado
    pela captura em ``"..."``) ou que não dá um HTML fica no JSON.
    :meth:`Separado.juntar` desfaz a separação.
    """
    if (
        not familias_de(caminho)
        or texto.lstrip("\ufeff \t\r\n")[:1] not in ("{", "[")
        or _MARCA_DO_BASE64 in texto
    ):
        return Separado(texto)
    pedacos: list[str] = []
    embutidos: list[Base64Embutido] = []
    fim = 0
    for achado in _STRING_BASE64.finditer(texto):
        embutido = _html_em_base64(achado.group(0))
        if embutido is not None:
            pedacos += [texto[fim:achado.start()], _marca(len(embutidos))]
            embutidos.append(embutido)
            fim = achado.end()
    if not embutidos:
        return Separado(texto)
    return Separado("".join([*pedacos, texto[fim:]]), tuple(embutidos))


def nomes_do_sample(caminho: Path, conteudo: bytes) -> Nomes:
    """Partes e representantes que as famílias de ``caminho`` acham em ``conteudo`` (e no HTML em Base64 dele)."""
    familias = familias_de(caminho)
    if not familias:
        return [], []
    return _nomes_dos_textos(familias, separar_base64(caminho, ler(conteudo)[0]).textos)


def _nomes_dos_textos(familias: Iterable[Familia], textos: Iterable[str]) -> Nomes:
    partes: list[str] = []
    representantes: list[str] = []
    for texto in textos:
        achadas, reps = nomes_antes_do_registro(texto)
        partes.extend(achadas + nomes_antes_do_cpf(texto))
        representantes.extend(reps)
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
    return _pessoas(*nomes_do_sample(caminho, conteudo))


def _pessoas(partes: Iterable[str], representantes: Iterable[str]) -> list[str]:
    return sorted({nome.strip() for nome in (*partes, *representantes) if not fica_no_sample(nome)})


_HASH = re.compile(r"[0-9a-f]{64}")


def hash_do_nome(nome: str) -> str:
    """O SHA-256 do nome normalizado: sem acento, em minúsculas e com um espaço entre as palavras.

    É como o script de captura cita o nome que o extrator não acha (``partes_hash=``), sem pôr o nome no repositório:
    ``python -m tests.fixtures.capture._pseudonimizar --hash "NOME"`` o imprime.
    """
    return hashlib.sha256(" ".join(sem_acento(nome).casefold().split()).encode()).hexdigest()


# Uma palavra de nome e uma sequência delas, só com espaço entre as palavras.
_PALAVRA = r"[^\W\d_]+(?:['’-][^\W\d_]+)*"
_SEQUENCIA_DE_PALAVRAS = re.compile(rf"{_PALAVRA}(?:\s+{_PALAVRA})*")
# Palavras do nome mais longo que se procura pelo hash.
_PALAVRAS_DO_HASH = 10


def nomes_pelo_hash(hashes: Iterable[str], textos: Iterable[str]) -> list[str]:
    """Os nomes dos ``textos`` cujo :func:`hash_do_nome` está em ``hashes``, como aparecem no texto.

    Cada sequência de até dez palavras seguidas é candidata, também a quebrada em linhas, em qualquer string do JSON
    (a da lista e a do metadado da busca, que o extrator não lê) e no texto do HTML.
    """
    procurados = set(hashes)
    if not procurados:
        return []
    achados: dict[str, None] = {}
    for texto in textos:
        for sequencia in _SEQUENCIA_DE_PALAVRAS.finditer(_texto_legivel(texto, todas=True)):
            palavras = sequencia.group(0).split()
            for inicio in range(len(palavras)):
                for fim in range(inicio + 1, min(inicio + _PALAVRAS_DO_HASH, len(palavras)) + 1):
                    nome = " ".join(palavras[inicio:fim])
                    if hash_do_nome(nome) in procurados:
                        achados[nome] = None
    return list(achados)


def pseudonimizar_lote(  # noqa: PLR0913 - as opções do CLI e dos blocos, cada uma com o seu nome
    arquivos: dict[Path, bytes],
    ignorar: Iterable[str] = (),
    partes: Iterable[str] = (),
    representantes: Iterable[str] = (),
    partes_hash: Iterable[str] = (),
    representantes_hash: Iterable[str] = (),
) -> dict[Path, bytes]:
    """Os arquivos de um processo com os nomes trocados, achados em qualquer um deles.

    ``ignorar`` são palavras dos nomes que o arquivo usa em outro sentido (a
    cidade da comarca, o sobrenome de um juiz) e que a conferência de sobras
    deixa passar. ``partes`` e ``representantes`` são nomes que o extrator não
    acha (o advogado citado com outra grafia no texto livre), trocados também;
    ``partes_hash`` e ``representantes_hash``, os mesmos pelo :func:`hash_do_nome`,
    como os scripts de captura os passam.
    O HTML em Base64 das strings dos samples JSON entra decodificado em cada passo.

    Raises:
        RuntimeError: Sobrou em algum arquivo uma palavra de nome trocado, ou
            um nome real que o extrator acha; nada é devolvido.
        ValueError: Um valor de ``partes_hash`` ou ``representantes_hash``
            não tem a forma de :func:`hash_do_nome` (64 hexadecimais).
    """
    partes_hash, representantes_hash = tuple(partes_hash), tuple(representantes_hash)
    if invalidos := [valor for valor in (*partes_hash, *representantes_hash) if not _HASH.fullmatch(valor)]:
        # O valor não entra na mensagem: o erro mais provável é o nome escrito no lugar do hash.
        raise ValueError(f"{len(invalidos)} valor(es) de partes_hash/representantes_hash sem a forma do hash_do_nome")
    pseudonimizar = Pseudonimizador()
    # O nome que fica (ente, empresa) é neutro: "AMORIM & AMORIM LTDA" não é sobra de "Fulano Amorim".
    mantidos: list[str] = []
    separados = {caminho: separar_base64(caminho, ler(conteudo)[0]) for caminho, conteudo in arquivos.items()}
    achados = {
        caminho: _nomes_dos_textos(familias_de(caminho), separados[caminho].textos)
        for caminho in arquivos
        if familias_de(caminho)
    }
    for caminho in achados:
        for texto in separados[caminho].textos:
            pseudonimizar.continuar_depois_de(texto)
    for achadas, reps in achados.values():
        pseudonimizar.adicionar(achadas, reps)
        mantidos.extend(nome for nome in (*achadas, *reps) if fica_no_sample(nome))
    # O nome passado à mão entra só no lote em que aparece: o de um bloco de fora vale para
    # vários processos, e nos outros não tomaria número nem viraria palavra a conferir.
    textos = [texto for separado in separados.values() for texto in separado.textos]
    pseudonimizar.adicionar(
        [nome for nome in partes if _no_lote(nome, textos)] + nomes_pelo_hash(partes_hash, textos),
        [nome for nome in representantes if _no_lote(nome, textos)] + nomes_pelo_hash(representantes_hash, textos),
    )
    saida: dict[Path, bytes] = {}
    for caminho, conteudo in arquivos.items():
        if pdf_de_processo(caminho):
            saida[caminho] = trocar_pdf(conteudo)
            continue
        if caminho not in achados:
            saida[caminho] = conteudo
            continue
        trocado = _trocar_no_sample(caminho, separados[caminho], pseudonimizar, (*ignorar,), mantidos)
        novo = trocado.encode(ler(conteudo)[1])
        # Sem mudança, os nomes do sample são os já achados.
        reais = _pessoas(*achados[caminho]) if novo == conteudo else nomes_reais(caminho, novo)
        if reais:
            raise RuntimeError(f"{caminho.name}: o sample ainda traz nomes reais: {reais}")
        saida[caminho] = novo
    return saida


def _trocar_no_sample(
    caminho: Path,
    separado: Separado,
    pseudonimizar: Pseudonimizador,
    ignorar: tuple[str, ...],
    mantidos: list[str],
) -> str:
    """O texto do sample com os nomes trocados no JSON e em cada HTML em Base64, que volta recodificado.

    Raises:
        RuntimeError: Sobrou no texto ou num dos HTMLs uma palavra de nome trocado.
    """
    familias = familias_de(caminho)
    frequentes = NOMES_FREQUENTES if any(familia.muitas_pessoas for familia in familias) else ()

    def trocar(texto: str) -> str:
        for familia in familias:
            texto = familia.preparar(texto)
        trocado = pseudonimizar(texto)
        sobras = (
            pseudonimizar.sobras(trocado, (*mantidos, *neutro_do_sample(caminho, trocado)), (*ignorar, *frequentes))
            if pseudonimizar.trocas
            else []
        )
        if sobras:
            raise RuntimeError(f"{caminho.name}: o sample ainda traz palavras dos nomes trocados: {sobras}")
        return trocado

    trocado = Separado(trocar(separado.moldura), separado.embutidos)
    return trocado.juntar(embutido.recodificado(trocar(embutido.texto)) for embutido in separado.embutidos)


def _no_lote(nome: str, textos: Iterable[str]) -> bool:
    """Se ``nome`` aparece, em qualquer grafia, em algum dos ``textos``."""
    for texto in textos:
        padrao = padrao_do_nome(nome, tag_na_palavra=tem_tag_na_palavra(texto))
        if re.search(rf"{ANTES_DO_NOME}{padrao}(?!\w)", texto, re.I):
            return True
    return False


MARCA_DO_PDF_FICTICIO = b"Documento ficticio"
# PDFs de peça, de sentença e de inteiro teor, gravados pelo pdf_ficticio. O do TSE pode vir
# dentro de um envelope multipart, que fica em volta do PDF fictício.
PDFS_DE_PROCESSO = (
    "tests/trf[0-9]/samples/cpopg_pecas/*.pdf",
    "tests/tjms/samples/sentenca/*.pdf",
    "tests/stm/samples/inteiro_teor/*.pdf",
    "tests/tjrj/samples/inteiro_teor/*.pdf",
    "tests/tse/samples/inteiro_teor/*.bin",
)


def pdf_de_processo(caminho: Path) -> bool:
    """Se ``caminho`` é PDF de peça, de sentença ou de inteiro teor, que vira o :func:`pdf_ficticio`."""
    return casa_com(caminho, PDFS_DE_PROCESSO)


def trocar_pdf(conteudo: bytes) -> bytes:
    """``conteudo`` com o PDF de dentro (do ``%PDF-`` ao último ``%%EOF``) trocado pelo :func:`pdf_ficticio`.

    O que vem antes e depois do PDF (o envelope multipart do TSE) fica.
    """
    if MARCA_DO_PDF_FICTICIO in conteudo:
        return conteudo
    inicio = max(conteudo.find(b"%PDF-"), 0)
    fim = conteudo.rfind(b"%%EOF")
    if fim >= inicio:
        fim += len(b"%%EOF")
        # A quebra depois do %%EOF é a do fictício, que termina com uma.
        fim += next((len(quebra) for quebra in (b"\r\n", b"\n") if conteudo.startswith(quebra, fim)), 0)
    else:  # PDF truncado: vai até a fronteira do envelope, se houver
        fronteira = conteudo.find(b"\r\n--", inicio)
        fim = fronteira if fronteira >= 0 else len(conteudo)
    return conteudo[:inicio] + pdf_ficticio(conteudo[inicio:fim]) + conteudo[fim:]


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
        (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>"),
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

    ``opcoes`` são as de :func:`pseudonimizar_lote` (``ignorar``, ``partes_hash``,
    ``representantes_hash``): as do próprio bloco somadas às dos blocos de fora.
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
    *, pseudonimiza: bool, ignorar: Iterable[str], partes_hash: Iterable[str], representantes_hash: Iterable[str]
) -> Generator[None, None, None]:
    de_fora = _opcoes_em_vigor()
    opcoes = {
        # Um valor só, passado sem a tupla, não vira uma letra por item.
        chave: (*de_fora.get(chave, ()), *((valores,) if isinstance(valores, str) else valores))
        for chave, valores in (
            ("ignorar", ignorar), ("partes_hash", partes_hash), ("representantes_hash", representantes_hash)
        )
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
    ignorar: Iterable[str] = (), partes_hash: Iterable[str] = (), representantes_hash: Iterable[str] = ()
) -> Generator[None, None, None]:
    """Junta o que ``dump`` gravaria no bloco e grava tudo pseudonimizado ao sair.

    Os arquivos de um processo citam os mesmos nomes, e só alguns trazem a
    tabela de partes; por isso a troca vale para o lote inteiro. Se o bloco ou
    a conferência falham, nada é gravado. Serve também de decorador.

    As opções são as do CLI (``--ignorar``, ``--parte``, ``--representante``),
    com o nome que o extrator não acha pelo hash (:func:`hash_do_nome`), para o
    script commitado não guardar o nome. Valem também para os blocos abertos
    dentro deste, que as somam às suas: o script pode envolver num bloco com
    opções a função de captura que abre os lotes por conta própria.
    """
    with _bloco(pseudonimiza=True, ignorar=ignorar, partes_hash=partes_hash, representantes_hash=representantes_hash):
        yield


@contextmanager
def gravacao_conjunta(
    ignorar: Iterable[str] = (), partes_hash: Iterable[str] = (), representantes_hash: Iterable[str] = ()
) -> Generator[None, None, None]:
    """Grava ao sair, e só se nada falhar, os arquivos já pseudonimizados no bloco.

    Junta vários processos, cada um no seu :func:`lote_pseudonimizado` (ou
    sozinho), sem trocar os nomes de um no outro. As opções passam aos lotes
    de dentro, como em :func:`lote_pseudonimizado`.
    """
    with _bloco(pseudonimiza=False, ignorar=ignorar, partes_hash=partes_hash, representantes_hash=representantes_hash):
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
    tabela de partes. O sample fora das famílias, sem pessoas (``SEM_PESSOAS``
    da guarda), é gravado como veio.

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
    parser.add_argument("arquivos", nargs="*", type=Path)
    parser.add_argument("--ignorar", action="append", default=[], help="palavra de nome usada em outro sentido")
    parser.add_argument("--parte", action="append", default=[], help="nome de parte que o extrator não acha")
    parser.add_argument("--representante", action="append", default=[], help="idem, de representante")
    parser.add_argument(
        "--hash", action="append", default=[], help="imprime o hash do nome, para o partes_hash= do script de captura"
    )
    args = parser.parse_args(argv)
    if not args.arquivos and not args.hash:
        parser.error("passe os arquivos a pseudonimizar ou --hash NOME")
    for nome in args.hash:
        print(hash_do_nome(nome))  # noqa: T201 - a saída do comando
    if not args.arquivos:
        return
    lote = {caminho: caminho.read_bytes() for caminho in args.arquivos}
    for caminho, conteudo in pseudonimizar_lote(lote, args.ignorar, args.parte, args.representante).items():
        if conteudo != lote[caminho]:
            caminho.write_bytes(conteudo)
            logger.info("%s", caminho)


if __name__ == "__main__":
    main()
