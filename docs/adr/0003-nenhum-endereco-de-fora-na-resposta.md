# 3. Nenhum endereço de fora na resposta

Data: 01/01/2027

## Contexto

A limpeza da resposta procurava imagem e link em duas formas de markdown. De 28 formas testadas de levar um dado para
fora, 16 passavam. Acrescentar uma expressão por forma descoberta é perder por um passo para sempre.

## Decisão

A regra virou uma só: endereço cujo host não é da empresa não sai, seja qual for a sintaxe em volta, e nenhuma tag HTML
sobrevive. O texto é decodificado até parar de mudar antes da conferência, e o host é lido como o navegador lê.

O teste usa um renderizador de markdown de verdade e um leitor de HTML, sem código das defesas. Assim o juiz não repete
o engano de quem ele julga.

## Consequências

- Link legítimo para site de fora vira aviso. Se um caso concreto precisar, o domínio entra na lista permitida.
- Texto com entidade ou escape de markdown sai já decodificado.
- Domínio escrito sem esquema e sem "www." fica como texto.
