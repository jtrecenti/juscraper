"""Onde termina a classe no texto "Classe/Assunto" do cjsg do eSAJ (#1466).

O portal escreve as duas num texto só, separadas por barra, e as duas também podem ter barra:
"Apelação / Remessa Necessária / Reajuste de Prestações", "Apelação Cível / Obrigação de Fazer / Não Fazer".
"""
from __future__ import annotations

from juscraper.common.sob_demanda import pd

from ...common.avisos import avisar

_BARRA = " / "

#: As classes que o formulário do cjsg deixa escolher (``listar_classes()``, ``selecionavel``) no TJAC,
#: TJAL, TJMS e TJSP, juntas, em 26/12/2026; valem para o tribunal e para as turmas recursais. A lista do TJAM
#: (sem conexão) e a do TJCE (o portal redireciona para fora do cjsg) não vieram. A classe que não está aqui
#: só deixa de se separar quando o texto tem duas barras ou mais.
CLASSES_DO_CJSG = frozenset({
    "Acordo de Não Persecução Penal",
    "Agravo Interno Criminal",
    "Agravo Interno Cível",
    "Agravo Regimental Cível",
    "Agravo de Execução Penal",
    "Agravo de Instrumento",
    "Agravo de Instrumento em Recurso Especial",
    "Agravo de Instrumento em Recurso Extraordinário",
    "Agravo em Recurso Especial",
    "Apelação / Remessa Necessária",
    "Apelação Criminal",
    "Apelação Cível",
    "Apelação em Mandado de Segurança",
    "Arresto",
    "Arresto / Hipoteca Legal",
    "Arrolamento de Bens",
    "Assistência Judiciária",
    "Atentado",
    "Auto de Prisão em Flagrante",
    "Avocatória",
    "Ação Civil Pública",
    "Ação Civil Pública Cível",
    "Ação Civil de Improbidade Administrativa",
    "Ação Declaratória de Constitucionalidade",
    "Ação Direta de Inconstitucionalidade",
    "Ação Penal - Procedimento Ordinário",
    "Ação Penal - Procedimento Sumaríssimo",
    "Ação Penal - Procedimento Sumário",
    "Ação Penal Militar - Procedimento Ordinário",
    "Ação Penal de Competência do Júri",
    "Ação Popular",
    "Ação Rescisória",
    "Busca e Apreensão",
    "CLASSES DO STF",
    "CLASSES DO STJ",
    "Carta Precatória Criminal",
    "Carta Precatória Cível",
    "Carta Rogatória Cível",
    "Carta Testemunhável",
    "Carta de Ordem Criminal",
    "Carta de Ordem Cível",
    "Cautelar Inominada",
    "Cautelar Inominada Criminal",
    "Cautelar Inominada Infância e Juventude",
    "Caução",
    "Comunicado de Mandado de Prisão",
    "Comunicação",
    "Conflito de Competência",
    "Conflito de Competência Infância e Juventude",
    "Conflito de Jurisdição",
    "Conflito de competência cível",
    "Conselho de Justificação",
    "Consignação em Pagamento",
    "Conversão de Pena",
    "Correição Parcial",
    "Correição Parcial Criminal",
    "Correição Parcial Cível",
    "Correição Parcial ou Reclamação Correicional",
    "Crimes de Calúnia, Injúria e Difamação de Competência do Juiz Singular",
    "Crimes de Responsabilidade dos Funcionários Públicos",
    "Cumprimento Provisório de Decisão",
    "Cumprimento Provisório de Sentença",
    "Cumprimento de Sentença contra a Fazenda Pública",
    "Cumprimento de Sentença de Ações Coletivas",
    "Cumprimento de Sentença de Obrigação de Prestar Alimentos",
    "Cumprimento de sentença",
    "Declaratória de Constitucionalidade",
    "Desaforamento de Julgamento",
    "Direta de Inconstitucionalidade",
    "Dissídio Coletivo de Greve",
    "Embargos",
    "Embargos Infringentes",
    "Embargos Infringentes e de Nulidade",
    "Embargos de Declaração Criminal",
    "Embargos de Declaração Cível",
    "Embargos de Terceiro",
    "Embargos de Terceiro Criminal",
    "Embargos de Terceiro Cível",
    "Embargos do Acusado",
    "Embargos em Ação Penal Militar",
    "Embargos à Arrematação",
    "Embargos à Execução",
    "Excesso ou Desvio",
    "Exceção da Verdade",
    "Exceção de Coisa Julgada",
    "Exceção de Ilegitimidade de Parte",
    "Exceção de Impedimento",
    "Exceção de Impedimento Infância e Juventude",
    "Exceção de Incompetência",
    "Exceção de Incompetência Infância e Juventude",
    "Exceção de Incompetência de Juízo",
    "Exceção de Litispendência",
    "Exceção de Suspeição",
    "Exceção de Suspeição Infância e Juventude",
    "Exceções",
    "Execução Contra a Fazenda Pública",
    "Execução de Título Extrajudicial contra a Fazenda Pública",
    "Execução de Título Judicial",
    "Exibição",
    "Exibição de Documento ou Coisa Criminal",
    "Exibição de Documento ou Coisa Cível",
    "Exibição de Documento ou Coisa Infância e Juventude",
    "Feito não Especificado",
    "Habeas Corpus Criminal",
    "Habeas Corpus Cível",
    "Habeas Data",
    "Habeas Data Criminal",
    "Habeas Data Cível",
    "Habilitação",
    "Homologação em Acordo de Colaboração Premiada",
    "Impugnação ao Cumprimento de Decisão",
    "Impugnação ao Cumprimento de Sentença",
    "Impugnação ao Pedido de Assistência Litisconsorcial ou Simples",
    "Impugnação ao Valor da Causa Cível",
    "Impugnação ao Valor da Causa Infância e Juventude",
    "Impugnação de Assistência Judiciária",
    "Incidente De Arguição de Inconstitucionalidade Cível",
    "Incidente de Arguição de Inconstitucionalidade Criminal",
    "Incidente de Assunção de Competência",
    "Incidente de Desconsideração de Personalidade Jurídica",
    "Incidente de Falsidade",
    "Incidente de Falsidade Infância e Juventude",
    "Incidente de Impedimento Cível",
    "Incidente de Resolução de Demandas Repetitivas",
    "Incidente de Suspeição Cível",
    "Incidente de Uniformização de Jurisprudência",
    "Inquérito Policial",
    "Inquérito Policial Militar",
    "Insanidade Mental do Acusado",
    "Inspeção",
    "Interpelação",
    "Intervenção em Município",
    "Investigação contra magistrado",
    "Justificação",
    "Liberdade Provisória com ou sem fiança",
    "Liquidação Provisória de Sentença pelo Procedimento Comum",
    "Liquidação de Sentença pelo Procedimento Comum",
    "Liquidação por Arbitramento",
    "Mandado de Injunção",
    "Mandado de Segurança Coletivo",
    "Mandado de Segurança Criminal",
    "Mandado de Segurança Cível",
    "Mandado de Segurança Infância e Juventude",
    "Mandado de Segurança Infância e Juventude Cível",
    "Medidas Investigatórias Sobre Organizações Criminosas",
    "Medidas Protetivas - Criança e Adolescente (Lei 13.431)",
    "Medidas Protetivas - Estatuto do Idoso Criminal",
    "Medidas Protetivas de Urgência (Lei Maria da Penha)  - Criminal",
    "Medidas Protetivas de urgência (Lei Maria da Penha) Criminal",
    "Notificação",
    "Notificação para Explicações",
    "Notícia-Crime",
    "Oposição",
    "Outras medidas provisionais",
    "Pedido de Arquivamento em Representação Criminal",
    "Pedido de Busca e Apreensão Criminal",
    "Pedido de Efeito Suspensivo à Apelação",
    "Pedido de Prisão Preventiva",
    "Pedido de Prisão Temporária",
    "Pedido de Providências",
    "Pedido de Quebra de Sigilo de Dados e/ou Telefônico",
    "Pedido de Uniformização de Interpretação de Lei Cível",
    "Petição Criminal",
    "Petição Cível",
    "Petição Infracional",
    "Petição Infância e Juventude Cível",
    "Precatório",
    "Procedimento Comum Cível",
    "Procedimento Especial dos Crimes de Abuso de Autoridade",
    "Procedimento Investigatório Criminal (PIC-MP)",
    "Processo Administrativo",
    "Processo Administrativo Disciplinar em face de Magistrado",
    "Processo Administrativo Disciplinar em face de Servidor",
    "Produção Antecipada da Prova",
    "Protesto",
    "Reabilitação",
    "Reclamação",
    "Reclamação Criminal",
    "Reclamação Disciplinar",
    "Recurso Administrativo",
    "Recurso Especial",
    "Recurso Extraordinário",
    "Recurso Inominado Cível",
    "Recurso Inonimado",
    "Recurso Ordinário",
    "Recurso Ordinário em Habeas Corpus",
    "Recurso em Processo Administrativo Disciplinar em face de Servidor",
    "Recurso em Sentido Estrito",
    "Recurso em sentido estrito/Recurso ex officio",
    "Relaxamento de Prisão",
    "Remessa Necessária Criminal",
    "Remessa Necessária Cível",
    "Remição de Pena",
    "Representação Criminal/Notícia de Crime",
    "Representação p/ Declaração de Indignidade/Incompatibilidade",
    "Representação p/ Perda da Graduação",
    "Representação por Excesso de Prazo",
    "Requisição de Pequeno Valor",
    "Restauração de Autos",
    "Restauração de Autos Criminal",
    "Restauração de Autos Cível",
    "Restituição de Coisas Apreendidas",
    "Revisão Criminal",
    "Seqüestro",
    "Sindicância",
    "Suspensão de Execução de Sentença",
    "Suspensão de Liminar e de Sentença",
    "Suspensão de Liminar ou Antecipação de Tutela",
    "Suspensão de Segurança Cível",
    "Termo Circunstanciado",
    "Tutela Antecipada Antecedente",
    "Tutela Cautelar Antecedente",
    "Tutela Cível",
    "Tutela Provisória de Urgência e Tutela Provisória de Evidência",
    "Unificação de penas",
})


def separar_classe_e_assunto(texto: str) -> tuple[str | None, str | None]:
    """A classe e o assunto do ``texto``, cortado na barra em que termina uma das :data:`CLASSES_DO_CJSG`.

    Os dois saem vazios quando mais de um começo do texto é classe ("Arresto" e "Arresto / Hipoteca Legal") e
    quando nenhum é e o texto não tem uma barra só. O assunto falta quando o texto inteiro é a classe.
    """
    partes = texto.split(_BARRA)
    cortes = [n for n in range(1, len(partes) + 1) if _BARRA.join(partes[:n]) in CLASSES_DO_CJSG]
    if not cortes and len(partes) == 2:
        return partes[0], partes[1]
    if len(cortes) != 1:
        return None, None
    corte = cortes[0]
    return _BARRA.join(partes[:corte]), _BARRA.join(partes[corte:]) or None


def com_classe_e_assunto(tabela: pd.DataFrame) -> pd.DataFrame:
    """A tabela com ``classe`` e ``assunto`` ao lado de ``classe_assunto``, preenchidos onde estão vazios.

    A classe de rótulo próprio ("Classe:") fica como veio. Serve à página recém-lida e às que a pasta de
    ``retomada`` da 0.7.0 guardou, já em tabela, sem as duas colunas.
    """
    if "classe_assunto" not in tabela:
        return tabela
    ausentes = [coluna for coluna in ("assunto", "classe") if coluna not in tabela]
    if not ausentes and not (tabela["classe_assunto"].notna() & tabela["classe"].isna()).any():
        return tabela
    tabela = tabela.copy()
    for coluna in ausentes:
        tabela.insert(list(tabela.columns).index("classe_assunto") + 1, coluna, None)
    separados = [
        separar_classe_e_assunto(texto) if isinstance(texto, str) else (None, None)
        for texto in tabela["classe_assunto"]
    ]
    for posicao, coluna in enumerate(("classe", "assunto")):
        tabela[coluna] = [
            par[posicao] if vazio else valor
            for par, valor, vazio in zip(separados, tabela[coluna], tabela[coluna].isna(), strict=True)
        ]
    return tabela


def avisar_classe_sem_separar(tabela: pd.DataFrame, tribunal: str) -> None:
    """Emite um ``UserWarning`` com quantas linhas trazem ``classe_assunto`` e saem sem ``classe``."""
    if not {"classe_assunto", "classe"} <= set(tabela.columns):  # o cjpg não as tem
        return
    com_texto = tabela[tabela["classe_assunto"].notna()]
    sem_separar = com_texto.loc[com_texto["classe"].isna(), "classe_assunto"]
    if sem_separar.empty:
        return
    avisar(
        f"{tribunal}: {len(sem_separar)} de {len(com_texto)} linha(s) saem com 'classe' e 'assunto' vazios, porque o "
        f"texto do portal não deixa saber onde a classe termina, como em {sem_separar.iloc[0]!r}. O texto inteiro "
        "está em 'classe_assunto'."
    )
