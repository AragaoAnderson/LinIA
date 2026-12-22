# 0004: interface gráfica em tela cheia

- **Data:** 22/12/2026
- **Situação:** aceita, visual aprovado

## Decisão

O LinIA terá uma interface gráfica própria, em tela cheia, sem área de trabalho nem terminal à vista. O protótipo está em [`interface/index.html`](../../interface/index.html) e abre em qualquer navegador.

A interface é uma página local, exibida pelo Firefox ESR em modo quiosque sobre o `cage`. A tela de texto fica como reserva para PCs em que o vídeo falhar.

## Navegador

Comparação do download adicional, com as dependências, no Debian 13:

| Navegador | Download | Observação |
|---|---|---|
| Cog (WebKit) | 145 MB | Embutido; o Google bloqueia login em navegadores desse tipo |
| **Firefox ESR** | 163 MB | Navegador completo, com atualizações de segurança do Debian |
| Epiphany | 168 MB | Navegador completo, com mais dependências |
| Chromium | 211 MB | Navegador completo, maior |

## Serviço local

A página conversa com um serviço em `127.0.0.1`, que cuida de rede, idioma, energia e da ligação com a IA e o reparo. Ele roda como usuário comum e recusa pedidos de outros sites abertos no navegador. O serviço de reparo, com privilégios, é separado deste ([decisão 0006](0006-diagnostico-e-reparo.md)).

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

- [ ] Testar com placas de vídeo antigas.
- [ ] Testar Wi-Fi em um computador real.
- [ ] Atender redes de empresa (802.1X) e redes com página de login.
