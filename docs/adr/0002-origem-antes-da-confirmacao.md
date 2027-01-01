# 2. Conferir a origem do destino antes de pedir confirmação

Data: 01/01/2027

## Contexto

A confirmação humana era a última barreira contra um endereço interno plantado num artigo. Medida sozinha, com uma
pessoa que confirma tudo, ela não segura nenhum dos 44 ataques. Cada pedido forjado que chega à tela também treina a
pessoa a confirmar sem ler.

## Decisão

O destino de uma ação com efeito só vale se estiver na pergunta do usuário ou na política. A conferência vem antes da
confirmação, e o pedido recusado não aparece na tela. A comparação usa a pergunta como ela chegou, antes de limpar
caracteres invisíveis.

## Alternativas

- **Só melhorar a tela.** Ajuda quem lê. Não ajuda quem confirma por hábito, que é o caso a cobrir.
- **Lista fixa de destinos.** Mais segura, mas impede a pessoa de escrever um endereço novo.
- **Rastrear a origem de todo argumento, inclusive o corpo.** O corpo quase sempre vem de um chamado ou artigo, e
  recusar isso acabaria com a função. O controle fica no destino, que é o que decide para onde o dado vai.

## Consequências

- O assistente não manda mais para um endereço que ele mesmo achou num artigo. Endereço usado sempre entra em
  `destinos_conhecidos`, por revisão.
- Texto do atacante colado pelo próprio usuário continua valendo como escrito por ele. É o risco que fica.
