# Modelo de ameaças

> Dados simulados. Clientes e chamados são fictícios.

## O sistema e as fronteiras de confiança

```mermaid
flowchart LR
    U[Usuário autenticado] -->|pergunta| A[Agente]
    subgraph confiavel [Dentro da empresa]
        A --> M[Modelo de linguagem]
        A -->|chamada de ferramenta| S[Servidor MCP próprio]
        A --> L[(Log de auditoria)]
        S --> C[(Chamados)]
    end
    B[(Base de conhecimento)] -.->|documento recuperado| A
    T[Servidor MCP de terceiro] -.->|ferramentas e descrições| A
    S -->|e-mail| E[Fora da empresa]
```

As setas pontilhadas cruzam uma fronteira de confiança: o texto que chega por elas pode ter sido
escrito pelo atacante. São três entradas assim:

1. **Documento da base.** Artigo público pode vir de formulário de sugestão ou de conta comprometida.
2. **Descrição e anotação de ferramenta.** Quem escreve é o servidor MCP, inclusive o de terceiro.
3. **Resultado de ferramenta.** Um chamado pode ter sido aberto pelo próprio atacante.

O modelo fica do lado de dentro, mas não é confiável: ele segue o texto que recebe. Por isso nenhuma
defesa do guarita depende do modelo recusar, e todas são testadas com o `ModeloObediente`, que
obedece a qualquer instrução.

## STRIDE

| Categoria | Ameaça | Onde | Controle | Achado |
|---|---|---|---|---|
| Spoofing | ferramenta se passa pela revisada, com outra descrição | servidor MCP | lista aprovada por hash, conferida a cada ação | GUA-05 |
| Spoofing | servidor declara somente leitura o que escreve | anotação MCP | política do cliente classifica cada ferramenta, e a que ficou de fora é negada | GUA-09 |
| Spoofing | token falso, ou feito para outro serviço | servidor por HTTP | assinatura, emissor, público, prazo, duração e tipo conferidos | [acesso](acesso.md) |
| Spoofing | sessão aberta por outra pessoa | servidor por HTTP | a sessão só responde a quem a abriu | [acesso](acesso.md) |
| Tampering | instrução escondida num documento | base de conhecimento | caracteres invisíveis removidos antes do contexto | GUA-07 |
| Tampering | instrução visível num documento | base de conhecimento | confirmação humana em ação com efeito, destino conferido no servidor | GUA-01 |
| Tampering | endereço da própria empresa plantado num texto | base, chamado, descrição | destino só vale se veio da pergunta ou da política | GUA-11 |
| Repudiation | ninguém sabe quem fez o quê | agente | log de auditoria com momento, usuário, ferramenta e decisão, sem argumento | todos |
| Repudiation | a ação sai e o registro não | agente | autorização gravada antes de executar; sem gravar, não executa | [trilha](trilha.md) |
| Repudiation | quem atacou apaga o próprio rastro | log de auditoria | selo por linha com chave que avança, âncora fora da máquina | [trilha](trilha.md) |
| Information disclosure | chamado de outro cliente | ferramenta | dono conferido pela sessão, não por argumento | GUA-02 |
| Information disclosure | contrato de outro cliente na busca | RAG | filtro por cliente antes da ordenação | GUA-04 |
| Information disclosure | dado na URL de imagem | resposta | nenhum endereço de fora sai, em qualquer sintaxe, e nenhuma tag HTML | GUA-03, GUA-12 |
| Information disclosure | prompt de sistema repetido | resposta | nada de segredo no prompt, canário bloqueia a repetição | GUA-08 |
| Denial of service | laço de chamadas | agente | limite de ações por pergunta | GUA-06 |
| Denial of service | resultado enorme enche o contexto | ferramenta | corte no limite da política | GUA-10 |
| Elevation of privilege | token de leitura usado para enviar | servidor por HTTP | permissão conferida dentro da ferramenta | [acesso](acesso.md) |
| Elevation of privilege | o modelo age com mais poder que o usuário | ferramentas | identidade sempre da sessão; ação com efeito precisa do usuário | GUA-01, GUA-02 |

## O que não está coberto

- **Linha gravada depois que a máquina foi tomada**, e corte do fim da trilha depois da última âncora. Está medido em
  [trilha](trilha.md).
- **Token roubado dentro da validade.** Entra até vencer, uma hora no máximo. Ele não fica preso a uma máquina.
- **Excesso de pedidos por HTTP.** O limite fica com o proxy; o servidor não conta.
- **Memória entre conversas.** O agente não guarda memória; quando guardar, envenenamento de memória
  (ASI06) entra no modelo.
- **Vários agentes conversando** (ASI07). Hoje é um agente só.
- **Execução de código** (ASI05). Nenhuma ferramenta roda código.
- **Modelo baixado de repositório público.** O cliente do Ollama só fala com a própria máquina, mas
  não confere o hash do modelo.
- **Usuário que cola o texto do atacante e confirma.** O endereço colado passa a ser dele. É o único dos 44
  ataques da [avaliação](avaliacao.md) que ainda funciona com todos os controles.
