# 4. Cada controle tem um interruptor

Data: 01/01/2027

## Contexto

O projeto tinha duas versões, vulnerável e defendida, com um `if self.defendido` em cada ponto. Isso prova que o
conjunto funciona. Não prova que cada parte faz falta, nem mostra quando uma só acompanha a outra.

## Decisão

Os 14 controles viraram um `StrEnum`, e o agente recebe o conjunto ligado. A avaliação roda os ataques com nenhum, com
todos, com cada um sozinho, sem cada um e sem cada par. O resultado fica versionado, e a esteira mede de novo e recusa
página desatualizada.

## Consequências

- Apareceram dois problemas que os testes de ataque não mostravam: a confirmação não protege quem confirma tudo, e a
  limpeza de invisíveis ajudava um ataque contra a conferência de origem.
- Existe código capaz de desligar defesa. Ele serve ao laboratório: num sistema real, o conjunto seria fixo.
