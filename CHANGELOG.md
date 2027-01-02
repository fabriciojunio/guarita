# Histórico

## 1.2.0 - 02/01/2027

### Corrigido

- Dois processos na mesma trilha produziam número repetido, e a conferência acusava uma adulteração que não existiu.
- A conferência carregava a trilha inteira na memória.

### Novo

- Servidor por HTTP com token de acesso conferido: emissor, público, prazo, duração, tipo e permissão.
- Medição de 19 tokens falsos contra o servidor, em `docs/acesso.md`.
- Ler chamado e enviar e-mail são permissões separadas.
- A conferência da trilha aceita várias âncoras e diz quantas linhas ficaram depois da última.
- A âncora sai sozinha, a cada 50 linhas, pelo canal `guarita.ancora`.

### Mudou

- `criar_servidor` recebe uma função que devolve a sessão, e não a sessão pronta.

## 1.1.0 - 02/01/2027

### Corrigido

- A ação saía antes do registro: com o log falhando, o e-mail ia embora sem rastro. Agora a autorização é gravada antes.
- O nome de ferramenta inventado pelo modelo ia inteiro para o log, e podia levar dado pessoal.

### Novo

- `guarita.trilha`: log de auditoria com selo por linha, chave que avança e âncora, com comando para criar e conferir.
- Medição de 58 adulterações contra seis jeitos de guardar o log, em `docs/trilha.md`.
- Alerta para ação autorizada que ficou sem desfecho.
- Runbook para ação sem desfecho e para trilha rompida.

## 1.0.0 - 01/01/2027

### Corrigido

- Endereço interno plantado num artigo passava quando a pessoa confirmava por hábito (GUA-11).
- A resposta levava dado para fora por 16 formas que a limpeza não conhecia, como imagem por referência e tag HTML (GUA-12).
- Seletores de variação e outros caracteres invisíveis passavam pela limpeza.
- Endereço mal formado num link derrubava a limpeza da resposta.
- Os alertas apontavam para seções do runbook que o GitHub não abria.

### Novo

- Cada um dos 14 controles liga e desliga sozinho.
- Avaliação com 44 ataques gerados e 15 pedidos legítimos: o que cada controle segura, o que volta sem ele e o que se perde.
- Ferramenta que a política não classifica é negada.
- O pedido de confirmação mostra de onde veio o destino.
- Alerta no primeiro destino que o usuário não pediu.
- Quatro registros de decisão em `docs/adr`.

### Mudou

- `Agente(defendido=...)` virou `Agente(controles=...)`, e `criar_servidor` também recebe os controles.
- `confirmar` recebe um `PedidoDeConfirmacao`, com a chamada e a origem de cada destino.
- `politica.toml` ganhou a tabela obrigatória `com_efeito`.

## 0.1.0 - 05/11/2026

- Versões vulnerável e defendida, nove achados, detecção sobre a auditoria e runbook.
