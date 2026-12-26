"""As categorias de ``tipos_movimentacao`` do DataJud e os movimentos da TPU que as formam.

Fonte: tabela de movimentos do Sistema de Gestão de Tabelas do CNJ (SGT), versão de 05/11/2026, no arquivo
"Dados - Mysql" de https://www.cnj.jus.br/sgt/versoes.php?tipo_tabela=M, lido em 26/12/2026. Os nomes são os da
tabela. Os movimentos inativos ficam, porque os processos antigos os trazem.

Cada tabela é um ramo inteiro da árvore, com o código, o código do pai e o nome. O nome sozinho não basta: "Liminar"
é concessão, não concessão ou revogação conforme o pai.
"""
from __future__ import annotations

#: O ramo 3, "Decisão", do ramo 1, "Magistrado". O despacho (11009 e os que estão abaixo dele, como o mero
#: expediente, 11010) é outro ramo.
MOVIMENTOS_DE_DECISAO: dict[int, tuple[int, str]] = {
    3: (1, "Decisão"),
    7: (3, "Conversão"),
    266: (7, "Julgamento em Diligência"),  # inativo
    821: (7, "Pena / Medida"),
    12140: (7, "Prisão em Flagrante em Prisão Preventiva"),
    12473: (7, "agravo em recurso especial"),
    11: (3, "Declaração"),
    269: (11, "Impedimento ou Suspeição"),  # inativo
    941: (11, "Incompetência"),
    1003: (11, "Remição"),
    12150: (11, "Impedimento"),
    12151: (11, "Suspeição"),
    25: (3, "Suspensão ou Sobrestamento"),
    263: (25, "Réu revel citado por edital"),
    264: (25, "Suspensão Condicional do Processo"),
    265: (25, "Recurso Extraordinário com repercussão geral"),
    268: (25, "Morte ou perda da capacidade"),
    270: (25, "Convenção das Partes"),  # inativo
    271: (25, "Exceção de Incompetência, suspeição ou Impedimento"),  # inativo
    272: (25, "A depender do julgamento de outra causa, de outro juízo ou declaração incidente"),
    275: (25, "Força maior"),
    276: (25, "Execução frustrada"),
    277: (25, "Convenção das Partes para Satisfação Voluntária da Obrigação em Execução ou Cumprimento de Sentença"),
    278: (25, "Recebimento de Embargos à Execução"),  # inativo
    279: (25, "Incidente de Insanidade Mental"),  # inativo
    898: (25, "Por decisão judicial"),
    947: (25, "Por pendência de AIREsp"),  # inativo
    960: (25, "Conflito de Competência"),  # inativo
    971: (25, "Exceção da Verdade"),  # inativo
    11975: (25, "Recurso Especial repetitivo"),
    12098: (25, "Incidente de Resolução de Demandas Repetitivas"),
    12099: (25, "Por decisão do Presidente do STJ - SIRDR"),
    12100: (25, "Por decisão do Presidente do STF - SIRDR"),
    12259: (25, "Prescrição intercorrente (art. 921, § 4º, CPC)"),
    14968: (25, "Por Incidente de Assunção de Competência - IAC"),
    14969: (25, "Por Grupo de Representativos"),
    14970: (25, "Por Controvérsia"),
    14971: (25, "Por Ação de Controle Concentrado de Constitucionalidade"),
    14972: (25, "Por Decisão do Presidente do TST - SIRDR"),
    14973: (25, "Por Recurso de Revista Repetitivo"),
    15067: (25, "REsp Sobrestado por Possível Prejudicialidade de RE"),
    15204: (25, "Não Localização do Adolescente"),
    15247: (25, "Por Expedição de Precatório"),
    15248: (25, "Por Expedição de RPV"),
    15413: (25, "Ação Coletiva"),
    15415: (25, "Incidente de Resolução de Demandas Repetitivas do TST"),
    15425: (25, "Aguardando Apresentação ou Captura de Desertor"),
    15780: (25, "Por Recurso Especial com Relevância da Questão Federal Reconhecida"),
    56: (3, "Requisição de informações"),  # inativo
    63: (3, "Ordenação de entrega de autos"),  # inativo
    83: (3, "Cancelamento da distribuição"),
    108: (3, "Decretação de Prisão Criminal"),
    352: (108, "Temporária"),
    353: (108, "Preventiva"),
    15032: (108, "Manutenção da Prisão Preventiva"),
    15426: (108, "Captura ou Apresentação de Desertor"),
    113: (3, "Decretação de Prisão Civil"),
    354: (113, "Alimentos"),
    355: (113, "Depositário infiel"),  # inativo
    905: (113, "de estrangeiro para deportação, expulsão ou extradição"),
    117: (3, "Decretação de Internação"),
    823: (117, "Provisória"),
    824: (117, "Definitiva"),  # inativo
    11393: (117, "Sanção"),
    122: (3, "Desacolhimento de Prisão"),
    357: (122, "Temporária"),
    358: (122, "Preventiva"),
    12147: (122, "Domiciliar"),
    133: (3, "Acolhimento de exceção"),
    335: (133, "de pré-executividade"),
    371: (133, "Incompetência"),
    940: (133, "Impedimento ou Suspeição"),
    138: (3, "Rejeição"),
    373: (138, "Exceção de Impedimento ou Suspeição"),
    374: (138, "Exceção de incompetência"),
    399: (138, "Aditamento da denúncia"),
    400: (138, "Aditamento da queixa"),
    402: (138, "Denúncia"),
    404: (138, "Queixa"),
    788: (138, "Exceção de pré-executividade"),
    12036: (138, "Representação por ato infracional"),
    146: (3, "Não-Homologação de prisão em flagrante"),  # inativo
    151: (3, "Concessão de efeito suspensivo"),
    381: (151, "Recurso"),
    383: (151, "Impugnação ao cumprimento de sentença"),
    157: (3, "Revogação"),
    128: (157, "Prisão"),
    347: (157, "Tutela Provisória"),
    348: (157, "Liminar"),
    349: (157, "Gratuidade de Justiça"),
    945: (157, "Decisão anterior"),
    1004: (157, "Livramento Condicional"),
    1016: (157, "Suspensão Condicional da Pena"),
    11002: (157, "Revogação da Suspensão do Processo"),  # inativo
    11426: (157, "Medida protetiva"),  # inativo
    12145: (157, "Detração/Remição"),
    12479: (157, "Medida Protetiva da Lei Maria da Penha Determinada por Autoridade Policial"),
    12734: (157, "Revogação do Acordo de Não Persecução Penal"),
    12737: (157, "Revogação da Suspensão Condicional do Processo"),
    14683: (157, "Medida Cautelar Diversa da Prisão"),
    15025: (157, "Revogação da Transação Penal"),
    15208: (157, "Aproximação de Pretendente à Adoção"),
    15210: (157, "Busca Ativa para Adoção"),
    15489: (157, "Medida Protetiva da Lei Maria da Penha"),
    15494: (157, "Medida Protetiva da Lei Henry Borel"),
    15499: (157, "Medida de Proteção do Estatuto do Idoso"),
    15504: (157, "Medida de Proteção do Estatuto da Criança e do Adolescente"),
    15509: (157, "Medida de Proteção da Lei 13.431/2017"),
    15542: (157, "Menagem"),
    15581: (157, "Reabilitação Criminal"),
    160: (3, "Recebimento"),
    388: (160, "Aditamento da denúncia"),
    389: (160, "Aditamento da queixa"),
    390: (160, "Aditamento do libelo"),  # inativo
    391: (160, "Denúncia"),
    392: (160, "Libelo"),  # inativo
    393: (160, "Queixa"),
    1060: (160, "Recurso"),
    394: (1060, "Com efeito suspensivo"),
    1059: (1060, "Sem efeito suspensivo"),
    12035: (160, "Representação por ato infracional"),
    12261: (160, "Emenda a inicial"),
    12262: (160, "Emenda a inicial"),  # inativo
    163: (3, "Não-Recebimento"),
    799: (163, "Aditamento do libelo"),  # inativo
    803: (163, "Libelo"),  # inativo
    804: (163, "Recurso"),
    172: (3, "Deliberação da partilha"),
    190: (3, "Reforma de decisão anterior"),
    206: (3, "Admissão"),
    429: (206, "Recurso extraordinário"),
    430: (206, "Recurso especial"),
    431: (206, "Recurso de revista"),
    12094: (206, "Incidente de Resolução de demandas repetitivas (art. 981 e 982)"),
    12096: (206, "Incidente de assunção de competência"),
    12428: (206, "Reclamação"),
    12429: (206, "Embargos de Divergência"),
    12431: (206, "Embargos"),
    12445: (206, "Recurso Ordinário"),
    12446: (206, "Afetação tornada sem efeito"),
    12454: (206, "Pedido de Uniformização de Interpretação de Lei"),
    15057: (206, "Admissão de Recurso de Embargos à SDI/TST"),
    15058: (206, "Admissão de Recurso de Embargos à SDC/TST"),
    207: (3, "Não-Admissão"),
    432: (207, "Recurso Extraordinário"),
    433: (207, "Recurso Especial"),
    434: (207, "Recurso de Revista"),
    12095: (207, "Incidente de resolução de demandas repetitivas"),
    12097: (207, "Incidente de assunção de competência"),
    12427: (207, "Agravo em recurso especial"),
    12456: (207, "Recurso Ordinário"),
    15059: (207, "Não Admissão de Recurso de Embargos à SDI/TST"),
    15060: (207, "Não Admissão de Recurso de Embargos à SDC/TST"),
    15183: (207, "Pedido de Uniformização de Interpretação de Lei"),
    378: (3, "Homologação"),
    175: (378, "Prisão em flagrante"),  # inativo
    377: (378, "Acordo em execução ou em cumprimento de sentença"),  # inativo
    944: (378, "Desistência de Recurso"),
    11011: (378, "Homologada a Remissão"),  # inativo
    12467: (378, "Desistência de pedido"),
    12476: (378, "Medida Protetiva da Lei Maria da Penha Determinada por Autoridade Policial"),
    12733: (378, "Homologação do Acordo de Não Persecução Penal"),
    15201: (378, "Homologação do Plano Individual de Atendimento (PIA)"),
    15589: (378, "Homologação de Cálculos"),
    817: (3, "Concessão"),
    332: (817, "Tutela Provisória"),
    339: (817, "Liminar"),
    787: (817, "Gratuidade da Justiça"),
    818: (817, "Liberdade provisória"),
    819: (817, "Livramento Condicional"),
    988: (817, "Permissão de saída"),
    990: (817, "Direito de visita"),
    1002: (817, "Progressão de regime"),
    1017: (817, "Suspensão Condicional da Pena"),
    10963: (817, "Progressão de Medida Sócio-Educativa"),  # inativo
    11395: (817, "Remissão ao Adolescente como Forma de Suspensão do Processo"),
    12180: (11395, "Prestação de Serviços à Comunidade"),
    12181: (11395, "Reparação do Dano"),
    12182: (11395, "Liberdade Assistida"),
    12183: (11395, "Justiça Restaurativa"),
    11415: (817, "Comutação da pena"),
    11423: (817, "Medida protetiva"),  # inativo
    11554: (817, "Indulto"),
    12148: (817, "Prisão Domiciliar"),
    12149: (817, "Detração/Remição da Pena"),
    12308: (817, "Substituição/Sucessão da Parte"),
    14682: (817, "Medida Cautelar Diversa da Prisão"),
    15078: (817, "Substituição de Medida Socioeducativa"),
    15079: (817, "Suspensão de Medida Socioeducativa"),
    15486: (817, "Medida Protetiva da Lei Maria da Penha"),
    15491: (817, "Medida Protetiva da Lei Henry Borel"),
    15496: (817, "Medida de Proteção do Estatuto do Idoso"),
    15501: (817, "Medida de Proteção do Estatuto da Criança e do Adolescente"),
    15506: (817, "Medida de Proteção da Lei 13.431/2017"),
    15538: (817, "Menagem"),
    15539: (15538, "Menagem-Liberdade"),
    15540: (15538, "Menagem-Prisão"),
    15580: (817, "Reabilitação Criminal"),
    888: (3, "Concessão em parte"),
    889: (888, "Tutela Provisória"),
    892: (888, "Liminar"),
    11424: (888, "Medida protetiva"),  # inativo
    15103: (888, "Gratuidade da Justiça"),
    15487: (888, "Medida Protetiva da Lei Maria da Penha"),
    15492: (888, "Medida Protetiva da Lei Henry Borel"),
    15497: (888, "Medida de Proteção do Estatuto do Idoso"),
    15502: (888, "Medida de Proteção do Estatuto da Criança e do Adolescente"),
    15507: (888, "Medida de Proteção da Lei 13.431/2017"),
    961: (3, "Suscitação de Conflito de Competência"),
    968: (3, "Não-Concessão"),
    334: (968, "Gratuidade da Justiça"),
    785: (968, "Tutela Provisória"),
    792: (968, "Liminar"),
    11425: (968, "Medida protetiva"),  # inativo
    12146: (968, "Liberdade Provisória"),
    15488: (968, "Medida Protetiva da Lei Maria da Penha"),
    15493: (968, "Medida Protetiva da Lei Henry Borel"),
    15498: (968, "Medida de Proteção do Estatuto do Idoso"),
    15503: (968, "Medida de Proteção do Estatuto da Criança e do Adolescente"),
    15508: (968, "Medida de Proteção da Lei 13.431/2017"),
    15541: (968, "Menagem"),
    15579: (968, "Reabilitação Criminal"),
    15582: (968, "Indulto"),
    15583: (968, "Comutação"),
    1008: (3, "Autorização"),
    1009: (1008, "Trabalho Externo"),
    1010: (1008, "Saída Temporária"),
    1011: (1008, "Inclusão em Regime Disciplinar Diferenciado"),
    1018: (1008, "Transferência para outro Estabelecimento Penal"),
    1019: (1008, "Transferência da Execução da Pena"),
    12188: (1008, "Recambiamento de Preso"),
    12447: (1008, "pagamento"),  # inativo
    15207: (1008, "Aproximação de Pretendente à Adoção"),
    15209: (1008, "Busca Ativa para Adoção"),
    1013: (3, "Determinação"),
    1014: (1013, "Regressão de Regime"),
    1015: (1013, "Suspensão do Processo"),  # inativo
    1063: (1013, "Determinação de arquivamento de procedimentos investigatórios"),
    10962: (1013, "Regressão de Medida Sócio-Educativa"),  # inativo
    11382: (1013, "Bloqueio, Penhora ou Arresto"),
    12037: (1013, "Quebra de sigilo fiscal"),
    12038: (1013, "Quebra de sigilo bancário"),
    12039: (1013, "Quebra de sigilo telemático"),
    12040: (1013, "Indisponibilidade de bens"),
    12255: (1013, "Redistribuição por prevenção"),
    12421: (1013, "Juízo provisório para medidas urgentes"),
    12422: (1013, "Devolução da carta rogatória ao juízo rogante"),
    12430: (1013, "Arquivamento"),
    12448: (1013, "Demonstração de existência de repercussão geral e manifestação sobre a questão constitucional"),
    12457: (1013, "Expedição de precatório/rpv"),
    12472: (1013, "Devolução dos autos à origem"),
    12474: (1013, "Distribuição"),
    12646: (1013, "Determinada a Redistribuição"),
    12648: (1013, "Determinação de Diligência"),
    15080: (1013, "Reavaliação de Medida Socioeducativa"),
    15081: (1013, "Busca e Apreensão de Adolescente"),
    15085: (1013, "Emenda à Inicial"),
    15200: (1013, "Manutenção da Medida Socioeducativa"),
    15202: (1013, "Determinação de Alteração ou Complementação do Plano Individual de Atendimento (PIA)"),
    15717: (1013, "Derivação para a Justiça Restaurativa"),
    11792: (3, "Livramento Condicional"),
    12067: (3, "Levantamento da Suspensão ou Dessobrestamento"),  # inativo
    12092: (3, "Afetação ao rito dos recursos repetitivos"),
    12093: (3, "Desafetação ao rito dos recursos repetitivos"),
    12141: (3, "Relaxamento do Flagrante"),
    12144: (3, "Unificação e Soma de Penas"),
    12163: (3, "Outras Decisões"),  # inativo
    12164: (3, "Outras Decisões"),
    12185: (3, "Decisão Interlocutória de Mérito"),
    12206: (3, "Ratificação"),
    12207: (12206, "Liminar"),
    12213: (12206, "Decisão Monocrática"),
    12208: (3, "Não-Ratificação"),
    12209: (12208, "Liminar"),
    12210: (3, "Ratificação em Parte"),
    12211: (12210, "Liminar"),
    12299: (3, "Prorrogação de cumprimento de pena/medida de segurança"),
    12300: (3, "Nomeação"),
    12301: (12300, "Advogado Voluntário"),
    12302: (12300, "Curador"),
    12303: (12300, "Defensor Dativo"),
    12304: (12300, "Intérprete/Tradutor"),
    12305: (12300, "Outros auxiliares de justiça"),
    12306: (12300, "Perito"),
    12307: (3, "Decretação de revelia"),
    12318: (3, "Reconhecimento de prevenção"),
    12320: (3, "Denegação de prevenção"),
    12332: (3, "Prorrogado prazo de conclusão"),
    12359: (3, "Liminar Prejudicada"),
    12387: (3, "Decisão de Saneamento e Organização"),
    12425: (3, "Unificação de Medidas Socioeducativas"),
    15234: (12425, "Sem Reinício de Prazo"),
    15235: (12425, "Com Reinício de Prazo"),
    12432: (3, "Afetação"),
    12444: (3, "deferimento"),
    12455: (3, "Indeferimento"),
    12477: (3, "Não-Homologação"),
    12478: (12477, "Medida protetiva determinada por autoridade policia"),  # inativo
    15424: (12477, "Não Homologação de ANPP"),
    12647: (3, "Mantida a Distribuição do Processo"),
    12736: (3, "Unificação de Processos de Execução"),
    12765: (3, "Envio para Juízo de Retratação"),  # inativo
    12766: (12765, "Por Divergência de Entendimento com o STF"),  # inativo
    12767: (12765, "Por Divergência de Entendimento com STJ"),  # inativo
    15418: (12765, "Por Divergência de Entendimento com TST"),  # inativo
    15419: (12765, "Por Divergência de Entendimento com TNU"),  # inativo
    12768: (3, "Manutenção de Acórdão"),
    12769: (3, "Desclassificação de Delito"),
    14230: (3, "Apreciação de Questão Interlocutória"),  # inativo
    14231: (3, "Impugnação ao Cumprimento de Sentença"),
    14232: (14231, "Acolhimento"),
    14233: (14231, "Não-Acolhimento"),
    14234: (14231, "Acolhimento em Parte"),
    14235: (14231, "Rejeição"),
    14681: (3, "Descumprimento de Medida Protetiva da Lei Maria Penha"),
    14702: (3, "Incidente ou Cautelar - Procedimento Resolvido"),
    14730: (3, "Homologação Parcial do Flagrante"),  # inativo
    14733: (3, "Prorrogação de Medida Protetiva"),  # inativo
    14776: (3, "Homologação em Parte"),
    15061: (3, "Impugnação aos Cálculos de Liquidação"),
    15062: (15061, "Acolhimento"),
    15063: (15061, "Acolhimento em Parte"),
    15064: (15061, "Não Acolhimento"),
    15065: (15061, "Não Admissão"),
    15082: (3, "Revogação de Internação de Adolescente"),
    15084: (3, "Desinternação de Adolescente"),
    15086: (3, "Deferimento em Parte"),
    15162: (3, "Acolhimento de Embargos de Declaração"),
    15163: (3, "Acolhimento em Parte de Embargos de Declaração"),
    15164: (3, "Não Acolhimento de Embargos de Declaração"),
    15203: (3, "Manutenção de Sentença/Decisão Anterior - Infância e Juventude"),
    15205: (3, "Manutenção de Acolhimento Institucional/em Família Acolhedora"),
    15206: (3, "Desacolhimento Institucional/de Família Acolhedora"),
    15223: (3, "Prejudicado o Pedido"),
    15229: (3, "Indeferimento de Internação"),
    15230: (15229, "Provisória"),
    15231: (15229, "Sanção"),
    15232: (3, "Manutenção da Internação"),
    15083: (15232, "Manutenção de Internação Provisória"),
    15233: (15232, "Sanção"),
    15244: (3, "Homologação de Acordo Parcial em Execução ou em Cumprimento de Sentença"),
    15366: (3, "Acolhimento em Parte de Exceção de Pré-Executividade"),
    15409: (3, "Não Conhecimento de Embargos de Declaração"),
    15490: (3, "Prorrogação de Medida Protetiva da Lei Maria da Penha"),
    15495: (3, "Prorrogação de Medida Protetiva da Lei Henry Borel"),
    15500: (3, "Prorrogação de Medida de Proteção do Estatuto do Idoso"),
    15505: (3, "Prorrogação de Medida de Proteção do Estatuto da Criança e do Adolescente"),
    15510: (3, "Prorrogação de Medida de Proteção da Lei 13.431/2017"),
    15587: (3, "Descumprimento de Medida Protetiva da Lei Henry Borel"),
    15621: (3, "Negação de Seguimento ao Recurso Extraordinário (Tema RG)"),
    15622: (3, "Negação de Seguimento ao Recurso Especial (Tema Repetitivo)"),
    15625: (3, "Devolução de Autos - Tema Repetitivo IAC do STJ"),
    15626: (3, "Devolução de Autos - Afetação de Tema de Repercussão Geral"),
    15627: (3, "Devolução de Autos - Afetação de Tema Repetitivo"),
    15693: (3, "Negação de Seguimento a Recurso de Revista por Uniformização de Tese em Recurso Repetitivo"),
    15774: (3, "Relevância da Questão de Direito Federal"),
    15775: (15774, "Reconhecimento da Relevância da Questão Federal"),
    15776: (15774, "Reconhecimento da Relevância da Questão Federal com Reafirmação de Jurisprudência"),
    15777: (15774, "Não Reconhecimento da Relevância da Questão Federal"),
    15778: (15774, "Retirada do Processo do Regime da Relevância da Questão Federal"),
    15779: (3, "Devolução dos Autos pela Submissão de Tema RQF"),
    15781: (3, "Negação de Seguimento Recurso Especial (Tema RQF)"),
}

#: O ramo 193, "Julgamento", do ramo 1, "Magistrado": sentenças e acórdãos, com e sem resolução do mérito.
MOVIMENTOS_DE_JULGAMENTO: dict[int, tuple[int, str]] = {
    193: (1, "Julgamento"),
    218: (193, "Sem Resolução de Mérito"),
    228: (218, "Arquivamento"),
    472: (228, "Sumaríssimo (art. 852-B, § 1º/CLT)"),
    473: (228, "Ausência do Reclamante"),
    230: (218, "Recurso prejudicado"),
    235: (218, "Não Conhecimento de recurso"),
    236: (218, "Negação de Seguimento"),
    244: (218, "Conversão de Agravo de Instrumento em Agravo Retido"),  # inativo
    456: (218, "Extinção"),
    454: (456, "Indeferimento da petição inicial"),
    457: (456, "Paralisação por negligência das partes"),
    458: (456, "Abandono da causa"),
    459: (456, "Ausência de pressupostos processuais"),
    460: (456, "Perempção, litispendência ou coisa julgada"),
    461: (456, "Ausência das condições da ação"),
    462: (456, "Convenção de arbitragem"),
    463: (456, "Desistência"),
    464: (456, "Ação intransmissível"),
    465: (456, "Confusão entre autor e réu"),  # inativo
    11374: (456, "Devedor não encontrado"),
    11375: (456, "Inexistência de bens penhoráveis"),
    11376: (456, "Ausência do autor à audiência"),
    11377: (456, "Inadmissibilidade do procedimento sumaríssimo"),
    11378: (456, "Incompetência territorial"),
    11379: (456, "Incompetência em razão da pessoa"),
    11380: (456, "Autor falecido e sem habilitação de sucessores"),
    11381: (456, "Ausência de citação de sucessores do réu falecido"),
    12256: (456, "Continência"),
    12298: (456, "Cancelamento de Dívida Ativa"),
    12325: (456, "Perda do objeto"),
    12617: (456, "Renúncia"),  # inativo
    14848: (456, "Ausência de Requerimento Administrativo Prévio"),
    15245: (456, "Unificação de Medida Socioeducativa"),
    15249: (456, "Morte do Adolescente/Socioeducando"),
    15250: (456, "Aplicação de Pena Privativa de Liberdade ao Adolescente/Socioeducando"),
    15251: (15250, "Condição de Doença Grave do Adolescente/Socioeducando"),
    853: (218, "Conversão de Agravo de Instrumento em Recurso Especial ou Extraordinário"),
    10953: (218, "Pronúncia"),
    10961: (218, "Impronúncia"),
    11373: (218, "Anulação de sentença/acórdão"),
    11394: (218, "Homologada a Remissão"),  # inativo
    11396: (218, "Concessão de remissão a adolescente com exclusão do processo"),  # inativo
    12184: (218, "Suspensão Condicional do Processo"),  # inativo
    12319: (218, "Não conhecimento do pedido"),
    12458: (218, "Não conhecimento do habeas corpus"),
    12459: (218, "Prejudicado"),
    12709: (218, "Registro de Candidatura"),
    12710: (12709, "Anulação de Acórdão (Registro Deferido)"),
    12711: (12709, "Anulação de Acórdao (Registro Indeferido)"),
    12712: (12709, "Anulação de Acórdão (Registro Cancelado)"),
    12713: (12709, "Anulação de Acórdão (Registro Cassado)"),
    12714: (12709, "Anulação de Acórdão (Registro Sem Julgamento)"),
    12715: (12709, "Não Conhecimento (Registro Deferido)"),
    12716: (12709, "Não Conhecimento (Registro Indeferido)"),
    12717: (12709, "Não Conhecimento (Registro Cancelado)"),
    12718: (12709, "Não Conhecimento (Registro Cassado)"),
    12719: (12709, "Não Conhecimento (Registro Sem Julgamento)"),
    12720: (12709, "Negação de Seguimento (Registro Deferido)"),
    12721: (12709, "Negação de Seguimento (Registro Indeferido)"),
    12722: (12709, "Negação de Seguimento (Registro Cancelado)"),
    12723: (12709, "Negação de Seguimento (Registro Cassado)"),
    12724: (12709, "Negação de Seguimento (Registro Sem Julgamento)"),
    14218: (12709, "Anulação de Sentença (Registro Sem Julgamento)"),
    15253: (218, "Concessão de Remissão a Adolescente com Extinção do Processo"),
    15254: (15253, "Justiça Restaurativa"),
    15255: (15253, "Sem Medida Socioeducativa"),
    15256: (15253, "Liberdade Assistida"),
    15257: (15253, "Prestação de Serviços à Comunidade"),
    15258: (15253, "Reparação de Dano"),
    15259: (15253, "Advertência"),
    15260: (218, "Homologada a Remissão"),
    15261: (15260, "Justiça Restaurativa"),
    15262: (15260, "Sem Medida Socioeducativa"),
    15263: (15260, "Liberdade Assistida"),
    15264: (15260, "Prestação de Serviços à Comunidade"),
    15265: (15260, "Reparação do Dano"),
    15266: (15260, "Advertência"),
    15408: (218, "Não Conhecimento de Embargos de Declaração"),
    385: (193, "Com Resolução do Mérito"),
    196: (385, "Extinção da execução ou do cumprimento da sentença"),
    198: (385, "Acolhimento de Embargos de Declaração"),
    200: (385, "Não-Acolhimento de Embargos de Declaração"),
    202: (385, "Decretação de falência"),
    208: (385, "Não-Decretação de Falência"),
    210: (385, "Concessão"),
    442: (210, "Segurança"),
    443: (210, "Habeas corpus"),
    444: (210, "Habeas data"),
    445: (210, "Mandado de injunção"),
    10965: (210, "Remissão a Adolescente Infrator"),  # inativo
    12032: (210, "Exequatur"),
    12041: (210, "Recuperação judicial"),
    12475: (210, "Habeas Corpus de ofício"),
    212: (385, "Denegação"),
    446: (212, "Segurança"),
    447: (212, "Habeas corpus"),
    448: (212, "Habeas data"),
    449: (212, "Mandado de injunção"),
    214: (385, "Concessão em Parte"),
    450: (214, "Segurança"),
    451: (214, "Habeas corpus"),
    452: (214, "Habeas data"),
    453: (214, "Mandado de injunção"),
    14680: (214, "Exequatur"),
    219: (385, "Procedência"),
    220: (385, "Improcedência"),
    221: (385, "Procedência em Parte"),
    237: (385, "Provimento"),
    238: (385, "Provimento em Parte"),
    239: (385, "Não-Provimento"),
    240: (385, "Conhecimento em Parte e Provimento ou Concessão"),
    241: (385, "Conhecimento em Parte e Provimento em Parte ou Concessão em Parte"),
    242: (385, "Conhecimento em Parte e Não-Provimento ou Denegação"),
    455: (385, "Renúncia ao direito pelo autor"),
    466: (385, "Homologação de Transação"),
    471: (385, "Pronúncia de Decadência ou Prescrição"),
    871: (385, "Acolhimento em parte de Embargos de Declaração"),
    884: (385, "Transação Penal"),  # inativo
    900: (385, "Declaração de competência em conflito"),  # inativo
    901: (385, "Negação Monocrática de Provimento"),
    972: (385, "Provimento Monocrático"),
    973: (385, "Extinção da Punibilidade ou da Pena"),
    1042: (973, "Morte do agente"),
    1043: (973, "Anistia, graça ou indulto"),
    1044: (973, "Retroatividade de lei"),
    1045: (973, "Prescrição, decadência ou perempção"),  # inativo
    1046: (973, "Renúncia do queixoso ou perdão aceito"),
    1047: (973, "Retratação do agente"),
    1048: (973, "Perdão judicial"),
    1049: (973, "Pagamento integral do débito"),
    1050: (973, "Cumprimento da Pena"),
    11411: (973, "Cumprimento da suspensão condicional do processo"),
    11801: (973, "Reparação do dano"),
    11878: (973, "Prescrição"),
    11879: (973, "Decadência ou perempção"),
    12028: (973, "Cumprimento de transação penal"),
    12616: (973, "Composição Civil dos Danos"),
    12735: (973, "Cumprimento de ANPP"),
    15322: (973, "Extinção da Pena - Cumprimento de Sursis"),
    10964: (385, "Extinção por Cumprimento de Medida Sócio-Educativa"),
    11401: (385, "Procedência do pedido e procedência do pedido contraposto"),
    11402: (385, "Procedência do pedido e procedência em parte do pedido contraposto"),
    11403: (385, "Procedência do pedido e improcedência do pedido contraposto"),
    11404: (385, "Procedência em parte do pedido e procedência do pedido contraposto"),
    11405: (385, "Procedência em parte do pedido e procedência em parte do pedido contraposto"),
    11406: (385, "Procedência em parte do pedido e improcedência do pedido contraposto"),
    11407: (385, "Improcedência do pedido e procedência do pedido contraposto"),
    11408: (385, "Improcedência do pedido e procedência em parte do pedido contraposto"),
    11409: (385, "Improcedência do pedido e improcedência do pedido contraposto"),
    11795: (385, "Procedência do Pedido - Reconhecimento pelo réu"),
    11796: (385, "Declaração de competência em conflito"),
    11876: (385, "Absolvição Sumária do art. 397-CPP"),
    11877: (385, "Absolvição sumária - crimes dolosos contra a vida"),
    12033: (385, "Sentença Estrangeira"),
    12034: (385, "Exequatur"),
    12187: (385, "Homologação de Decisão de Juiz Leigo"),
    12252: (385, "Sentença confirmada"),
    12253: (385, "Sentença confirmada em parte"),
    12254: (385, "Sentença desconstituída"),
    12257: (385, "Definição de tese jurídica em incidentes repetitivos"),
    12258: (385, "Emissão de juízo de retratação pelo Órgão Julgador"),
    12321: (385, "Parecer"),
    12322: (12321, "Favorável"),
    12323: (12321, "Favorável em parte"),
    12324: (12321, "Desfavorável"),
    12326: (385, "Consulta"),
    12327: (12326, "Respondida"),
    12328: (12326, "Respondida em parte"),
    12329: (385, "Pedido conhecido em parte e procedente"),
    12330: (385, "Pedido conhecido em parte e procedente em parte"),
    12331: (385, "Pedido conhecido em parte e improcedente"),
    12433: (385, "Conjunto Agravo e Recurso Especial"),
    12434: (12433, "Conhecimento para dar provimento ao Recurso Especial"),
    12435: (12433, "Conhecimento para negar provimento ao recurso especial"),
    12436: (12433, "Conhecimento para não conhecer do Recurso Especial"),
    12437: (12433, "Conhecimento para determinar sua autuação como Recurso Especial"),  # inativo
    12438: (12433, "conhecimento para dar parcial provimento ao recurso especial"),
    12439: (12433, "conhecimento para conhecer em parte o recurso especial e dar provimento"),
    12440: (12433, "conhecimento para conhecer em parte o recurso especial e negar provimento"),
    12441: (12433, "Conhecimento para conhecer o recurso especial"),
    12442: (12433, "conhecimento para conhecer em parte o recurso especial"),
    12443: (12433, "conhecimento em parte para dar provimento ao recurso especial"),
    12450: (385, "impugnação à execução"),
    12451: (12450, "Procedência"),
    12452: (12450, "procedência parcial"),
    12453: (12450, "improcedência"),
    12615: (385, "Composição Civil"),  # inativo
    12649: (385, "Homologação do Pedido"),
    12650: (385, "Não Homologado o Pedido"),
    12651: (385, "Contas Não Prestação"),
    12652: (385, "Contas Aprovadas"),
    12653: (385, "Contas Desaprovadas"),
    12654: (385, "Contas Aprovadas com Ressalvas"),
    12661: (385, "Impugnação do Registro de Candidatura"),
    12666: (12661, "Procedência da Impugnação (Registro Deferido)"),
    12667: (12661, "Procedência da Impugnação (Registro Indeferido)"),
    12668: (12661, "Procedência em Parte da Impugnação (Registro Deferido)"),
    12669: (12661, "Procedência em Parte da Impugnação (Registro Indeferido)"),
    12670: (12661, "Procedência em Parte da Impugnação (Registro Cancelado)"),
    12671: (12670, "Procedência em Parte da Impugnação (Registro Cassado)"),  # inativo
    12672: (12661, "Procedência em Parte da Impugnação (Registro Cassado)"),
    12673: (12661, "Não-Procedência da Impugnação (Registro Deferido)"),
    12674: (12661, "Não-Procedência da Impugnação (Registro Indeferido)"),
    12675: (12661, "Não-Procedência da Impugnação (Registro Cancelado)"),
    12676: (12661, "Não-Procedência da Impugnação (Registro Cassado)"),
    12677: (12661, "Procedência da Impugnação (Registro Cancelado)"),
    12792: (12661, "Procedência da Impugnação (Registro Cassado)"),
    12664: (385, "Movimentar Partido"),
    12665: (385, "Procedência da Impugnação (Registro Deferido)"),  # inativo
    12678: (385, "Registro de Candidatura"),
    12660: (12678, "Deferimento do Pedido de Registro de Candidatura"),
    12662: (12678, "Cassação do Registro de Candidatura"),
    12663: (12678, "Cancelamento do Pedido de Registro de Candidatura"),
    12679: (12678, "Provimento (Registro Deferido)"),
    12680: (12678, "Provimento (Registro Indeferido)"),
    12681: (12678, "Provimento (Registro Cancelado)"),
    12682: (12678, "Provimento (Registro Cassado)"),
    12683: (12678, "Provimento (Registro Sem Julgamento)"),
    12684: (12678, "Provimento em Parte (Registro Deferido)"),
    12685: (12678, "Provimento em Parte (Registro Indeferido)"),
    12686: (12678, "Provimento em Parte (Registro Cancelado)"),
    12687: (12678, "Provimento em Parte (Registro Cassado)"),
    12688: (12678, "Provimento em Parte (Registro Sem Julgamento)"),
    12689: (12678, "Não-Provimento (Registro Deferido)"),
    12690: (12678, "Não-Provimento (Registro Indeferido)"),
    12691: (12678, "Não-Provimento (Registro Cancelado)"),
    12692: (12678, "Não-Provimento (Registro Cassado)"),
    12693: (12678, "Não-Provimento (Registro Sem Julgamento)"),
    12694: (12678, "Acolhimento (Registro Deferido)"),
    12695: (12678, "Acolhimento (Registro Indeferido)"),
    12696: (12678, "Acolhimento (Registro Cancelado)"),
    12697: (12678, "Acolhimento (Registro Cassado)"),
    12698: (12678, "Acolhimento (Registro Sem Julgamento)"),
    12699: (12678, "Não-Acolhimento (Registro Deferido)"),
    12700: (12678, "Não-Acolhimento (Registro Indeferido)"),
    12701: (12678, "Não-Acolhimento (Registro Cancelado)"),
    12702: (12678, "Não-Acolhimento (Registro Cassado)"),
    12703: (12678, "Não-Acolhimento (Registro Sem Julgamento)"),
    12704: (12678, "Anulação de Acórdão (Registro Deferido)"),  # inativo
    12705: (12678, "Anulação de Acórdão (Registro Indeferido)"),  # inativo
    12706: (12678, "Anulação de Acórdão (Registro Cancelado)"),  # inativo
    12707: (12678, "Anulação de Acórdão (Registro Cassado)"),  # inativo
    12708: (12678, "Anulação de Acórdão (Registro Sem Julgamento)"),  # inativo
    14210: (12678, "Indeferimento do Pedido de Registro de Candidatura"),
    14211: (12678, "Homologação da Renúncia ao Registro de Candidatura"),
    14213: (12678, "Acolhimento em Parte (Registro Deferido)"),
    14214: (12678, "Acolhimento em Parte (Registro Indeferido)"),
    14215: (12678, "Acolhimento em Parte (Registro Cancelado)"),
    14216: (12678, "Acolhimento em Parte (Registro Cassado)"),
    14217: (12678, "Acolhimento em Parte (Registro sem Julgamento)"),
    15023: (12678, "DRAP Deferido"),
    15024: (12678, "DRAP Indeferido"),
    12738: (385, "Homologação de Transação Penal"),
    14099: (385, "Homologação de Acordo em Execução ou em Cumprimento de Sentença"),
    14219: (385, "Contas Regularizadas"),
    14777: (385, "Sentença Estrangeira"),
    14778: (385, "Sentença Estrangeira"),
    14937: (385, "Acolhimento da Justificativa do Mesário Faltoso ou Dispensa de Multa"),
    15022: (385, "Rejeição de Justificativa do Mesário Faltoso ou Manutenção de Multa"),
    15026: (385, "Cancelamento de Inscrição Eleitoral"),
    15027: (385, "Manutenção da Inscrição Eleitoral"),
    15028: (385, "Acolhimento de Pedido de Inclusão em Lista Especial"),
    15029: (385, "Indeferimento de Pedido de Inclusão em Lista Especial"),
    15030: (385, "Cancelamento de Filiação Partidária"),
    15165: (385, "Resolução Aprovada"),
    15166: (385, "Resolução Desaprovada"),
    15211: (385, "Procedência do Pedido com Aplicação de Medida Socioeducativa"),
    15212: (385, "Procedência do Pedido sem Aplicação de Medida Socioeducativa"),
    15213: (385, "Procedência em Parte do Pedido com Aplicação de Medida Socioeducativa"),
    15214: (385, "Procedência em Parte do Pedido sem Aplicação de Medida Socioeducativa"),
    15252: (385, "Extinção do processo de execução de medida socioeducativa em razão da perda do caráter pedagógico"),
}

#: Os movimentos do ramo "Julgamento" que não registram sentença. A TPU não separa sentença de acórdão: a escolha
#: segue o nome e o glossário de cada movimento. A pronúncia (10953) fica em ``sentenca`` porque o glossário a
#: descreve como "sentenças de pronúncia".
JULGAMENTOS_QUE_NAO_SAO_SENTENCA: frozenset[int] = frozenset({
    # Julgam recurso, segundo o nome ou o glossário ("Exclusivo para julgamentos em INSTÂNCIA RECURSAL", no 237).
    230,  # Recurso prejudicado
    235,  # Não Conhecimento de recurso
    236,  # Negação de Seguimento
    244,  # Conversão de Agravo de Instrumento em Agravo Retido
    853,  # Conversão de Agravo de Instrumento em Recurso Especial ou Extraordinário
    237,  # Provimento
    238,  # Provimento em Parte
    239,  # Não-Provimento
    240,  # Conhecimento em Parte e Provimento ou Concessão
    241,  # Conhecimento em Parte e Provimento em Parte ou Concessão em Parte
    242,  # Conhecimento em Parte e Não-Provimento ou Denegação
    901,  # Negação Monocrática de Provimento
    972,  # Provimento Monocrático
    12433,  # Conjunto Agravo e Recurso Especial
    12434,  # Conhecimento para dar provimento ao Recurso Especial
    12435,  # Conhecimento para negar provimento ao recurso especial
    12436,  # Conhecimento para não conhecer do Recurso Especial
    12437,  # Conhecimento para determinar sua autuação como Recurso Especial
    12438,  # conhecimento para dar parcial provimento ao recurso especial
    12439,  # conhecimento para conhecer em parte o recurso especial e dar provimento
    12440,  # conhecimento para conhecer em parte o recurso especial e negar provimento
    12441,  # Conhecimento para conhecer o recurso especial
    12442,  # conhecimento para conhecer em parte o recurso especial
    12443,  # conhecimento em parte para dar provimento ao recurso especial
    # Conferem ou refazem a decisão já dada (remessa necessária, anulação, retratação) ou fixam tese.
    11373,  # Anulação de sentença/acórdão
    12252,  # Sentença confirmada
    12253,  # Sentença confirmada em parte
    12254,  # Sentença desconstituída
    12257,  # Definição de tese jurídica em incidentes repetitivos
    12258,  # Emissão de juízo de retratação pelo Órgão Julgador
    # Julgam embargos de declaração, também os opostos ao acórdão.
    198,  # Acolhimento de Embargos de Declaração
    200,  # Não-Acolhimento de Embargos de Declaração
    871,  # Acolhimento em parte de Embargos de Declaração
    15408,  # Não Conhecimento de Embargos de Declaração
    # Registro de candidatura em recurso: o resultado do recurso com a situação do registro. O glossário não os
    # descreve; a leitura é pelo nome.
    12709,  # Registro de Candidatura
    12710,  # Anulação de Acórdão (Registro Deferido)
    12711,  # Anulação de Acórdao (Registro Indeferido)
    12712,  # Anulação de Acórdão (Registro Cancelado)
    12713,  # Anulação de Acórdão (Registro Cassado)
    12714,  # Anulação de Acórdão (Registro Sem Julgamento)
    12715,  # Não Conhecimento (Registro Deferido)
    12716,  # Não Conhecimento (Registro Indeferido)
    12717,  # Não Conhecimento (Registro Cancelado)
    12718,  # Não Conhecimento (Registro Cassado)
    12719,  # Não Conhecimento (Registro Sem Julgamento)
    12720,  # Negação de Seguimento (Registro Deferido)
    12721,  # Negação de Seguimento (Registro Indeferido)
    12722,  # Negação de Seguimento (Registro Cancelado)
    12723,  # Negação de Seguimento (Registro Cassado)
    12724,  # Negação de Seguimento (Registro Sem Julgamento)
    14218,  # Anulação de Sentença (Registro Sem Julgamento)
    12679,  # Provimento (Registro Deferido)
    12680,  # Provimento (Registro Indeferido)
    12681,  # Provimento (Registro Cancelado)
    12682,  # Provimento (Registro Cassado)
    12683,  # Provimento (Registro Sem Julgamento)
    12684,  # Provimento em Parte (Registro Deferido)
    12685,  # Provimento em Parte (Registro Indeferido)
    12686,  # Provimento em Parte (Registro Cancelado)
    12687,  # Provimento em Parte (Registro Cassado)
    12688,  # Provimento em Parte (Registro Sem Julgamento)
    12689,  # Não-Provimento (Registro Deferido)
    12690,  # Não-Provimento (Registro Indeferido)
    12691,  # Não-Provimento (Registro Cancelado)
    12692,  # Não-Provimento (Registro Cassado)
    12693,  # Não-Provimento (Registro Sem Julgamento)
    12694,  # Acolhimento (Registro Deferido)
    12695,  # Acolhimento (Registro Indeferido)
    12696,  # Acolhimento (Registro Cancelado)
    12697,  # Acolhimento (Registro Cassado)
    12698,  # Acolhimento (Registro Sem Julgamento)
    12699,  # Não-Acolhimento (Registro Deferido)
    12700,  # Não-Acolhimento (Registro Indeferido)
    12701,  # Não-Acolhimento (Registro Cancelado)
    12702,  # Não-Acolhimento (Registro Cassado)
    12703,  # Não-Acolhimento (Registro Sem Julgamento)
    12704,  # Anulação de Acórdão (Registro Deferido)
    12705,  # Anulação de Acórdão (Registro Indeferido)
    12706,  # Anulação de Acórdão (Registro Cancelado)
    12707,  # Anulação de Acórdão (Registro Cassado)
    12708,  # Anulação de Acórdão (Registro Sem Julgamento)
    14213,  # Acolhimento em Parte (Registro Deferido)
    14214,  # Acolhimento em Parte (Registro Indeferido)
    14215,  # Acolhimento em Parte (Registro Cancelado)
    14216,  # Acolhimento em Parte (Registro Cassado)
    14217,  # Acolhimento em Parte (Registro sem Julgamento)
    # Decidem conflito de competência.
    900,  # Declaração de competência em conflito
    11796,  # Declaração de competência em conflito
    # Próprios do STJ: exequatur e sentença estrangeira.
    12032,  # Exequatur
    12034,  # Exequatur
    14680,  # Exequatur
    12033,  # Sentença Estrangeira
    14777,  # Sentença Estrangeira
    14778,  # Sentença Estrangeira
    # Pareceres e consultas do CNJ e resoluções.
    12321,  # Parecer
    12322,  # Favorável
    12323,  # Favorável em parte
    12324,  # Desfavorável
    12326,  # Consulta
    12327,  # Respondida
    12328,  # Respondida em parte
    15165,  # Resolução Aprovada
    15166,  # Resolução Desaprovada
    # Suspende o processo, sem sentença: o código ativo do mesmo ato, 264, está no ramo "Decisão".
    12184,  # Suspensão Condicional do Processo
    # Homologa o acordo sem extinguir a execução, que "somente se extinguirá com sentença" (glossário), a do 196.
    14099,  # Homologação de Acordo em Execução ou em Cumprimento de Sentença
})

#: Categoria de ``tipos_movimentacao`` -> códigos de movimento da TPU, que vão ao ``terms`` de ``movimentos.codigo``.
#:
#: O DataJud grava o movimento específico ("Improcedência", 220), quase nunca o ramo ("Julgamento", 193), e o
#: ``terms`` só acha o código exato: a categoria lista o ramo inteiro. ``sentenca`` é parte de ``julgamento``, e
#: ``tutela``, de ``decisao``; as demais não têm código em comum. Para outros recortes, ``movimentos_codigo``
#: aceita qualquer código.
TIPOS_MOVIMENTACAO: dict[str, list[int]] = {
    "decisao": list(MOVIMENTOS_DE_DECISAO),
    "sentenca": [codigo for codigo in MOVIMENTOS_DE_JULGAMENTO if codigo not in JULGAMENTOS_QUE_NAO_SAO_SENTENCA],
    "julgamento": list(MOVIMENTOS_DE_JULGAMENTO),
    "tutela": [
        332,  # Concessão > Tutela Provisória
        889,  # Concessão em parte > Tutela Provisória
        785,  # Não-Concessão > Tutela Provisória
        347,  # Revogação > Tutela Provisória
        339,  # Concessão > Liminar
        892,  # Concessão em parte > Liminar
        792,  # Não-Concessão > Liminar
        348,  # Revogação > Liminar
        12207,  # Ratificação > Liminar
        12211,  # Ratificação em Parte > Liminar
        12209,  # Não-Ratificação > Liminar
        12359,  # Liminar Prejudicada
    ],
    "transito_julgado": [848],  # Trânsito em julgado, do ramo 48 (Escrivão/Diretor de Secretaria/Secretário Jurídico)
}
