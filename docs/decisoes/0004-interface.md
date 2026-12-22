# 0004: interface gráfica em tela cheia

- **Data:** 22/12/2026
- **Situação:** direção aceita, visual em avaliação

## Decisão

O LinIA terá uma interface gráfica própria, em tela cheia, sem área de trabalho nem terminal à vista. O protótipo está em [`interface/index.html`](../../interface/index.html) e abre em qualquer navegador.

A interface será uma página local, exibida por um navegador em modo quiosque sobre o `cage`. A tela de texto atual fica como reserva para PCs em que o vídeo falhar.

## Fluxo

1. Conectar à internet.
2. Escolher a IA e entrar pela ferramenta oficial, ou usar os modelos gratuitos.
3. Contar o problema, se quiser.
4. Acompanhar o diagnóstico automático, sem alterações.
5. Ver o que foi encontrado, o plano e o risco.
6. Escolher **Corrigir** ou **Não corrigir**. Se não corrigir, nada é alterado.

## Regras

- Textos em linguagem comum. Os detalhes técnicos ficam recolhidos.
- Tudo funciona só com o teclado, porque o mouse pode falhar.
- O rodapé sempre informa se algo já foi alterado.
- O botão de confirmação pertence ao LinIA. A IA não consegue acioná-lo.
- Nada é carregado da internet para montar a tela.
- Precisa funcionar em 800×600.

## Pendências

- [ ] Escolher o navegador, comparando tamanho e memória.
- [ ] Definir como exibir o login oficial dentro da tela.
- [ ] Testar com placas de vídeo antigas.
