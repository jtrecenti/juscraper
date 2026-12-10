# Testes de propriedade dos defeitos já corrigidos

Cada teste daqui guarda um defeito que já foi corrigido em função pura
(número CNJ, datas, janelas de data, texto, parâmetros, paginação, saída
tabular). O teste afirma a propriedade que o defeito violava, para qualquer
entrada que o Hypothesis gere, e não só para o exemplo da correção. A
docstring de cada teste cita o commit ou a issue da correção.

Defeitos de conversa com portal (seletor que mudou, resposta inesperada,
retry) ficam com os testes de regressão por sample em `tests/<sigla>/`: lá
a entrada é a resposta real gravada, e gerar HTML aleatório não acharia o
defeito.

Ao corrigir um defeito numa função pura, acrescente aqui a propriedade que
ele violava.
