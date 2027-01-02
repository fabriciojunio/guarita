# 5. O log de auditoria leva selo com chave que avança

Data: 02/01/2027

## Contexto

O log dizia quem fez o quê, mas era um arquivo comum. Quem escrevesse nele apagava a própria negação e a detecção não
via nada. Ele também era gravado depois da ação: com o disco cheio, o e-mail saía sem registro.

## Decisão

A autorização é gravada antes de executar. Se a gravação falha, a ação não acontece.

Cada linha leva o número dela e um HMAC-SHA256. Depois de gravar, a chave vira a próxima por um HMAC dela mesma, e a
antiga é sobrescrita. A chave inicial sai da máquina quando a trilha nasce e fica com quem confere. O número e o selo da
última linha, a âncora, são anotados fora de tempos em tempos.

## Alternativas

- **Corrente de hash sem chave.** É a mais comum em tutorial. Medida aqui, sozinha não denunciou nenhuma das 58
  adulterações: quem muda uma linha recalcula o resto.
- **Selo com chave fixa.** Segura quem só escreve no arquivo. Com a máquina tomada, passa tudo.
- **Assinatura com chave pública.** Quem confere não precisaria de segredo. Pede biblioteca de criptografia e também
  precisa de chave que avança, porque a de assinar fica na máquina. Vale se houver mais de um conferente.
- **Mandar cada linha para outro servidor.** Resolve mais e melhor onde existe esse servidor. A trilha continua útil
  enquanto a linha não chega lá.

## Consequências

- Cada ação espera dois `fsync`, um da linha e um do estado.
- Vários processos podem gravar na mesma trilha, um de cada vez, com uma trava de arquivo. Quem espera mais de dez
  segundos desiste, e a ação dele não acontece. A trava vale numa máquina só, não em pasta de rede.
- A âncora sai sozinha a cada 50 linhas pelo canal `guarita.ancora`. Ela só protege se esse canal for para outro lugar.
- Perder a chave inicial é perder a conferência. Não há como recuperá-la pela máquina, e a ideia é essa.
- Com a chave inicial dá para forjar a trilha inteira. Ela precisa ficar longe de quem opera o agente.

Os números estão em [trilha](../trilha.md).
