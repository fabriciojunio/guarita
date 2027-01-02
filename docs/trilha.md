# Trilha de auditoria: o que aparece quando alguém mexe

> Página gerada por `python -m avaliacao`. Não editar à mão: a esteira confere se ela bate com o código.

58 adulterações num log de 12 linhas, em todas as posições possíveis. O atacante mexe e depois
refaz tudo o que souber. O número é quantas passam sem a conferência reclamar: quanto menor, melhor. Onde há âncora,
ela é da linha 8, porque na prática sempre existe linha mais nova que a última anotação.

| Como o log é guardado | Passam, se ele só escreve no arquivo | Passam, se ele tomou a máquina |
|---|---|---|
| Arquivo de log comum | 58 | 58 |
| Corrente de hash, sem chave | 58 | 58 |
| Corrente de hash e âncora fora | 18 | 18 |
| Selo com chave fixa na máquina | 11 | 58 |
| Selo com chave que avança | 11 | 11 |
| Chave que avança e âncora fora | 4 | 4 |

- **Corrente de hash sozinha não denuncia nada.** Quem muda uma linha recalcula as seguintes, porque não há segredo.
- **Chave fixa cai junto com a máquina.** O atacante sela de novo o que quiser com a chave que achou lá.
- **Chave que avança protege o passado.** A chave que está na máquina não serve para as linhas já gravadas.
- **Cortar o fim pede âncora.** Nenhum selo acusa uma linha que sumiu depois da última anotada.

## Com a máquina tomada, por tipo

| Adulteração | Arquivo de log comum | Corrente de hash, sem chave | Corrente de hash e âncora fora | Selo com chave fixa na máquina | Selo com chave que avança | Chave que avança e âncora fora |
|---|---|---|---|---|---|---|
| Mudar uma linha (12) | 12 | 12 | 4 | 12 | 0 | 0 |
| Inserir uma linha (12) | 12 | 12 | 4 | 12 | 0 | 0 |
| Apagar uma linha do meio (11) | 11 | 11 | 3 | 11 | 0 | 0 |
| Trocar duas linhas de lugar (11) | 11 | 11 | 3 | 11 | 0 | 0 |
| Cortar o fim (11) | 11 | 11 | 4 | 11 | 11 | 4 |
| Escrever o log inteiro de novo (1) | 1 | 1 | 0 | 1 | 0 | 0 |

## O que isso não resolve

- Linha gravada depois que a máquina caiu pode ser falsa: o atacante tem a chave de agora.
- Entre duas âncoras, o fim pode ser cortado. Anotar mais vezes encurta a janela, não a elimina.
- A chave antiga é sobrescrita no arquivo de estado, mas um SSD pode guardar a cópia velha por um tempo.
