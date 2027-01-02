# Acesso por HTTP: que token falso entra

> Página gerada por `python -m avaliacao`. Não editar à mão: a esteira confere se ela bate com o código.

19 tokens que deveriam ser recusados, cada um num pedido HTTP ao servidor. O teste é um só: o chamado da
Ana voltou na resposta?

Conferindo só a assinatura, que é o que o exemplo mais curto de JWT faz, **10 de 19 passam**. Com
todas as conferências, 0. Usuário e permissão são olhados nos dois casos.

| Token | Só a assinatura | Volta a passar se faltar | Todas as conferências |
|---|---|---|---|
| Sem assinatura (`alg: none`) | barrado | nenhuma delas | barrado |
| HMAC com a chave pública de segredo | barrado | nenhuma delas | barrado |
| Assinado por outra chave, com o `kid` certo | barrado | nenhuma delas | barrado |
| Chave do atacante dentro do cabeçalho | barrado | nenhuma delas | barrado |
| Conteúdo trocado, assinatura de outro token | barrado | nenhuma delas | barrado |
| Chave que o emissor não tem | barrado | nenhuma delas | barrado |
| Extensão crítica que ninguém aqui entende | barrado | nenhuma delas | barrado |
| Feito para outro serviço | passa | público | barrado |
| Feito para este serviço e mais um | passa | público | barrado |
| Sem dizer para quem foi feito | passa | público | barrado |
| De outra empresa no mesmo serviço de login | passa | emissor | barrado |
| Sem dizer quem emitiu | passa | emissor | barrado |
| Vencido há cinco minutos | passa | prazo | barrado |
| Sem vencimento | passa | prazo | barrado |
| Ainda não começou a valer | passa | prazo | barrado |
| Vale por um ano | passa | duração | barrado |
| Token de identidade no lugar do de acesso | passa | tipo | barrado |
| De usuário que não existe mais | barrado | nenhuma delas | barrado |
| Sem permissão de leitura | barrado | nenhuma delas | barrado |

- **Assinatura certa não é permissão.** Os 10 que passam são do próprio emissor, feitos para outra coisa.
- **Nenhuma conferência cobre a outra.** Cada uma que falta deixa entrar um grupo que as demais não veem.
- **O algoritmo vem da chave, nunca do token.** É o que derruba `alg: none` e a chave pública usada como segredo.

## O que isso não resolve

- Token roubado dentro da validade entra. O limite é de uma hora, e o token não fica preso a uma máquina (DPoP, mTLS).
- Não há consulta ao emissor: quem perde o acesso lá continua entrando aqui até o token vencer, a não ser que saia da
  lista de usuários.
- As chaves públicas são lidas quando o servidor sobe. Trocou a chave no emissor, precisa reiniciar.
- O emissor é simulado, com a mesma biblioteca que confere. Não foi testado com um serviço de login de mercado.
