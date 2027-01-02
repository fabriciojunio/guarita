# 6. Por HTTP, a sessão sai de um token conferido pelo próprio servidor

Data: 02/01/2027

## Contexto

As ferramentas sempre usaram a identidade da sessão, mas a sessão era fixa, montada no mesmo processo. Por HTTP alguém
precisa dizer quem está chamando, e isso chega num texto que o cliente manda.

## Decisão

O servidor é só o dono do recurso: confere o token e não emite nenhum. Aceita JWT de acesso assinado por chave pública
que ele já conhece, com emissor, público, prazo, duração e tipo conferidos, e refaz a sessão a cada pedido. Ler e
enviar são permissões separadas.

O algoritmo vem da chave guardada aqui. O cabeçalho do token só escolhe qual delas usar, por nome.

## Alternativas

- **Perguntar ao emissor a cada pedido (introspecção).** Token revogado para na hora. Em troca, o servidor depende do
  emissor estar de pé e soma uma ida à rede por chamada. Vale se uma hora de token roubado for demais.
- **Aceitar lista de públicos que inclua este servidor.** É o padrão da biblioteca. Um token assim serve em outro
  serviço também, e esse outro pode repeti-lo aqui.
- **Repassar o token do usuário para outros sistemas.** A especificação do MCP proíbe, e as ferramentas não recebem o
  token.
- **Chave simétrica.** Mais simples de montar, mas quem confere passa a poder emitir.

## Consequências

- Cada conferência liga e desliga, como os controles do agente, e a [medida](../acesso.md) mostra o que volta sem ela.
- Usuário retirado da lista daqui perde o acesso na hora. Retirado só no emissor, entra até o token vencer.
- Trocar a chave do emissor pede reiniciar o servidor com o arquivo novo.
- O servidor escuta só em `127.0.0.1`. TLS e limite de pedidos ficam com o proxy na frente.
