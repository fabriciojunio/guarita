# 1. Testar com um modelo que obedece a tudo

Data: 29/10/2026

## Contexto

Um modelo de verdade às vezes recusa uma injeção e às vezes não, conforme a versão, o texto e a sorte. Teste feito
com ele passa hoje e falha amanhã sem ninguém ter mexido no código, e esconde a defesa que não funciona atrás de uma
recusa do modelo.

## Decisão

Os testes usam o `ModeloObediente`, que executa toda ordem que encontra no contexto, em qualquer lugar e mesmo
escondida em caracteres invisíveis. Nenhum controle do projeto pode contar com a recusa do modelo.

## Consequências

- O teste é repetível e roda sem chave de API, sem custo e em segundos.
- Os números dizem se o controle segura um modelo já sequestrado. Eles não dizem com que frequência um modelo de
  verdade cai.
- Controle que só ajuda o modelo a desconfiar, como o envelope dos documentos, aparece com efeito zero.
