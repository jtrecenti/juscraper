"""A regra única do nome digitado à opção do portal (:class:`juscraper.common.opcoes.Opcoes`)."""
from __future__ import annotations

import pytest

from juscraper.common.opcoes import SUGESTOES, CatalogosLidos, Opcao, Opcoes


def _opcoes(*opcoes: Opcao[str], **kwargs) -> Opcoes[str]:
    return Opcoes(list(opcoes), rotulo="TJXX cjsg", filtro="relator", onde="no formulário", **kwargs)


_RELATORES = _opcoes(
    Opcao("CRISTÓVÃO SUTER", "c"),
    Opcao("Responsabilidade Fiscal", "r1"),
    Opcao("Responsabilidade fiscal", "r2"),
    Opcao("Newton Teixeira Carvalho", "n"),
    Opcao("Newton Teixeira Carvalho (JD Convocado)", "n-jd", apelidos=("Newton Teixeira Carvalho",)),
    Opcao("CIVIL > Dano Moral", "a1", atalhos=("Dano Moral",)),
    Opcao("CONSUMIDOR > Dano Moral", "a2", atalhos=("Dano Moral",)),
    Opcao("CIVIL > Dano Material", "a3", atalhos=("Dano Material",)),
)


@pytest.mark.parametrize("nome", ["cristovao suter", "Cristóvão Suter", "  CRISTÓVÃO   suter ", "CRISTOVAO SUTER"])
def test_casa_sem_acento_caixa_nem_espacos(nome: str):
    assert _RELATORES.valores([nome]) == ["c"]


def test_nome_solto_e_lista():
    assert _RELATORES.valores("cristovao suter") == _RELATORES.valores(["cristovao suter"]) == ["c"]


def test_nomes_com_a_mesma_chave_vao_juntos():
    assert _RELATORES.valores(["responsabilidade fiscal"]) == ["r1", "r2"]
    # Também quando o nome vem exatamente como um deles: a mesma grafia, a menos de caixa, é o mesmo nome.
    assert _RELATORES.valores(["Responsabilidade fiscal"]) == ["r1", "r2"]


def test_apelido_une_e_nome_inteiro_escolhe_a_sua():
    """O relator sem o sufixo leva também o convocado; com o sufixo, só o convocado."""
    assert _RELATORES.valores(["newton teixeira carvalho"]) == ["n", "n-jd"]
    assert _RELATORES.valores(["Newton Teixeira Carvalho (JD Convocado)"]) == ["n-jd"]


def test_atalho_que_aponta_um_nome_vale():
    assert _RELATORES.valores(["dano material"]) == ["a3"]


def test_atalho_com_nomes_diferentes_levanta_com_eles():
    with pytest.raises(ValueError, match="casa com mais de uma opção no formulário") as erro:
        _RELATORES.valores(["dano moral"])
    assert "'CIVIL > Dano Moral', 'CONSUMIDOR > Dano Moral'" in str(erro.value)
    assert "Passe o nome inteiro" in str(erro.value)


def test_nome_desconhecido_levanta_com_os_mais_parecidos():
    mensagem = r"TJXX cjsg: relator 'Cristovam Suter' não está no formulário \(8 opções\)"
    with pytest.raises(ValueError, match=mensagem) as erro:
        _RELATORES.valores(["Cristovam Suter"])
    assert "Os nomes mais parecidos: ['CRISTÓVÃO SUTER']" in str(erro.value)


def test_nome_desconhecido_sem_parecido_e_com_dica():
    opcoes = _opcoes(Opcao("acórdão", "acórdão"), dica="Use outro filtro.")
    with pytest.raises(ValueError, match=r"Os nomes mais parecidos: \(nenhum\)\. Use outro filtro\.$"):
        opcoes.valores(["xyzw"])


def test_sugestoes_tem_teto():
    opcoes = _opcoes(*(Opcao(f"Fulano de Tal {i}", str(i)) for i in range(20)))
    with pytest.raises(ValueError, match="mais parecidos") as erro:
        opcoes.valores(["Fulano de Tal"])
    assert str(erro.value).count("'Fulano de Tal ") == SUGESTOES


def test_nao_casa_por_trecho_sem_por_trecho():
    with pytest.raises(ValueError, match="não está no formulário"):
        _RELATORES.valores(["Cristóvão"])


def test_valor_unico_escolhe_o_nome_exato_entre_os_de_mesma_chave():
    assert _RELATORES.valor("Responsabilidade fiscal") == "r2"
    with pytest.raises(ValueError, match="casa com mais de uma opção"):
        _RELATORES.valor("responsabilidade fiscal")


def test_procurar_devolve_none_para_o_desconhecido_e_levanta_no_ambiguo():
    assert _RELATORES.procurar("Fulano") is None
    assert _RELATORES.procurar("cristovao suter") == "c"
    with pytest.raises(ValueError, match="casa com mais de uma opção"):
        _RELATORES.procurar("responsabilidade fiscal")


def test_por_trecho_prefere_o_nome_inteiro_e_recusa_trecho_de_dois():
    casos = _opcoes(
        Opcao("CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL", "3"),
        Opcao("CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL - CUMPRIMENTO", "4"),
        Opcao("CORTE IDH - CASO GOMES LUND", "5"),
        por_trecho=True,
    )
    assert casos.valor("CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL") == "3"
    assert casos.valor("gomes lund") == "5"
    with pytest.raises(ValueError, match="casa com mais de uma opção"):
        casos.valor("herzog")


def test_chave_propria():
    """O TRF3 troca "1a. seção" na chave; os dois lados passam por ela."""
    opcoes = _opcoes(Opcao("QUINTA TURMA - 1a. SEÇÃO", "q"), chave=lambda texto: texto.replace(".", "").casefold())
    assert opcoes.valor("quinta turma - 1a seção") == "q"


def test_opcao_alcancada_por_dois_nomes_vai_uma_vez():
    nomes = ["Newton Teixeira Carvalho", "Newton Teixeira Carvalho (JD Convocado)", "newton teixeira carvalho"]
    assert _RELATORES.valores(nomes) == ["n", "n-jd"]


def test_nomes_desconhecidos_saem_todos_numa_mensagem():
    with pytest.raises(ValueError, match=r"\['Cristovao Sutter', 'Xyzw'\] não estão no formulário") as exc:
        _RELATORES.valores(["Cristovao Sutter", "Newton Teixeira Carvalho", "Xyzw"])
    assert "'Cristovao Sutter': ['CRISTÓVÃO SUTER']" in str(exc.value)
    assert "'Xyzw': (nenhum)" in str(exc.value)


def test_opcao_repetida_com_o_mesmo_valor_nao_e_ambigua():
    assert _opcoes(Opcao("FULANO", "f"), Opcao("FULANO", "f")).valor("fulano") == "f"


def test_mesmo_nome_com_valores_diferentes_mostra_o_valor():
    opcoes = _opcoes(Opcao("CASO X", "1"), Opcao("CASO X", "2"), com_valor=True)
    with pytest.raises(ValueError, match=r"\['1: CASO X', '2: CASO X'\]\. Passe o nome inteiro ou o valor"):
        opcoes.valor("CASO X")


def test_nome_vazio_nao_sugere_nada():
    with pytest.raises(ValueError, match=r"Os nomes mais parecidos: \(nenhum\)"):
        _RELATORES.valor("")


def test_catalogos_lidos_le_cada_lista_uma_vez_e_nao_guarda_a_falha():
    lidas: list[str] = []

    def ler(nome: str) -> dict[str, Opcoes[str]]:
        lidas.append(nome)
        if len(lidas) == 1:
            raise ConnectionError("portal fora")
        return {nome: Opcoes([Opcao(nome, nome)], rotulo="X", filtro=nome, onde="na lista")}

    catalogos = CatalogosLidos()
    with pytest.raises(ConnectionError):
        catalogos.ler_do_conjunto("listas", "relator", lambda: ler("relator"))
    relatores = catalogos.ler_do_conjunto("listas", "relator", lambda: ler("relator"))

    assert catalogos.ler_do_conjunto("listas", "relator", lambda: ler("relator")) is relatores
    with pytest.raises(ValueError, match="crie outro raspador"):  # a lista guardada pode estar velha
        relatores.valor("Novo Relator")
    assert catalogos.ler_do_conjunto("listas", "classe", lambda: ler("classe")).valor("classe") == "classe"
    assert lidas == ["relator", "relator", "classe"]


def test_parecidos_mantem_empate_alfabetico_com_cache():
    """O cache de trechos repetidos preserva a ordem e o desempate alfabético entre candidatos empatados."""
    # Candidatos sem o termo ``zzz`` empatam no topo com candidatos que têm ``zzz`` fora do nome;
    # a poda por piso não pode descartar empates que vencem na ordem alfabética.
    opcoes = _opcoes(
        Opcao("AAAA > Dano Moral 1", "1", atalhos=("Dano Moral 1",)),
        Opcao("AAAA > Dano Moral 2", "2", atalhos=("Dano Moral 2",)),
        Opcao("BBBB > Dano Moral 3", "3", atalhos=("Dano Moral 3",)),
        Opcao("CCCC > Dano Moral 4", "4", atalhos=("Dano Moral 4",)),
        Opcao("DDDD > Dano Moral 5", "5", atalhos=("Dano Moral 5",)),
        Opcao("ZZZZ > Dano Moral 6", "6", atalhos=("Dano Moral 6",)),
        Opcao("ZZZZ > Dano Moral 7", "7", atalhos=("Dano Moral 7",)),
    )
    with pytest.raises(ValueError, match="mais parecidos") as erro:
        opcoes.valores(["Dano Moral 9"])
    esperado = [
        "AAAA > Dano Moral 1",
        "AAAA > Dano Moral 2",
        "BBBB > Dano Moral 3",
        "CCCC > Dano Moral 4",
        "DDDD > Dano Moral 5",
    ]
    assert str(esperado) in str(erro.value)
