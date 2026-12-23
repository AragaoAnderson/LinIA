# 0002: login pelas ferramentas oficiais de cada IA

- **Data:** 22/12/2026
- **Situação:** aceita, com uma confirmação pendente da Anthropic

> Este documento é uma leitura técnica das regras públicas, não um parecer jurídico.

## O que cada provedor permite

| Provedor | Conta por assinatura | Chave de API |
|---|---|---|
| **Claude** | Só pelo Claude Code oficial, sem modificações, com a própria pessoa fazendo login. Outros aplicativos não podem oferecer login do Claude.ai nem intermediar credenciais. | Permitida |
| **ChatGPT** | Pelo Codex CLI, inclusive com código digitado em outro aparelho (beta, precisa ser ativado na conta). Há também um programa em prévia para aplicativos de código aberto. | Permitida |
| **Gemini** | Pelo Antigravity CLI oficial, sem modificações. Os termos permitem esse uso e proíbem levar as credenciais para outro software. O antigo Gemini CLI deixou de atender contas pessoais em 18/06/2026. | Permitida |
| **OpenCode** | Não exige conta: sem login, o programa libera apenas os modelos gratuitos. | Permitida |

## Decisão

1. O LinIA **não terá tela própria de login**. Ele abre a ferramenta oficial do provedor, e a pessoa entra por ela.
2. O LinIA não lê, copia, guarda nem transmite credenciais dos provedores.
3. As ferramentas oficiais são usadas sem modificações e com todas as formas de login disponíveis.
4. A primeira versão terá **Claude Code, Codex CLI e Antigravity CLI** (Gemini).
   Quem não tem conta ou não quer entrar pode usar os **modelos gratuitos do OpenCode**.
5. As ferramentas **vêm dentro da ISO**. Elas são baixadas dos fornecedores oficiais quando a ISO é gerada, sem modificações, e abrem na hora. Se a ISO tiver mais de 30 dias, ou se o provedor recusar a versão, o LinIA baixa a atual em segundo plano.
6. As ações de reparo são oferecidas por um serviço próprio do LinIA, via MCP, protocolo aceito pelas quatro ferramentas.

## Motivos

- O Claude Code não é software livre: seu uso segue os termos comerciais da Anthropic. O Codex CLI usa a licença Apache 2.0. O OpenCode usa a licença MIT. O Antigravity CLI segue os termos do Google, e não encontramos uma licença de redistribuição.
- Um único serviço de reparo atende a todas as IAs, e as regras de segurança ficam em um só lugar.
- Quem está com o computador parado não pode esperar downloads de centenas de megabytes. A primeira versão baixava na hora, e o teste mostrou que a espera era longa demais.

## Distribuição da ISO

O repositório tem só os scripts, sem nenhuma dessas ferramentas. O cuidado é com quem distribui uma ISO pronta:

- **ISO para uso próprio** (`scripts/gerar-iso.sh`): inclui as quatro ferramentas.
- **ISO para distribuir:** `IAS=livres ZFS=nao scripts/gerar-iso.sh` inclui só Codex e OpenCode. As outras duas são baixadas quando a pessoa as escolhe. O motivo de deixar o ZFS de fora está na [decisão 0008](0008-discos-criptografados-e-zfs.md).
- **Claude Code:** a Anthropic permite a pré-instalação em produtos, desde que o responsável aceite os termos comerciais, o programa não seja modificado, todas as formas de login continuem disponíveis e cada pessoa use a própria conta.
- **Antigravity:** falta uma autorização do Google para redistribuir.

## Consequências

- O login precisa de um navegador no próprio pendrive ou de outro aparelho.
- O uso depende de internet.
- O Antigravity guarda o login no chaveiro do sistema, então a ISO precisa ter um serviço de chaveiro ativo.
- Pelos termos, o Google pode coletar e usar as interações no Antigravity, com opção de desativar. O LinIA deve avisar a pessoa antes do login.
- Contas pessoais do Antigravity são para maiores de 18 anos e países atendidos.
- Os modelos gratuitos do OpenCode têm limites, e ao menos parte deles é oferecida por tempo limitado. A lista precisa ser atualizada pela internet.
- Em contas não pagas, os termos do OpenCode permitem usar os dados para melhorar o serviço. O LinIA avisa antes de continuar.
- Os nomes e logotipos dos provedores não podem sugerir parceria.
- As credenciais ficam na memória e somem ao desligar, porque o sistema não grava no pendrive por padrão.

## Pendências

- [ ] Antes de publicar uma ISO com o Claude Code, aceitar os termos comerciais da Anthropic, que valem para pré-instalação.
- [ ] Perguntar ao Google se o Antigravity CLI pode ir dentro de uma ISO pública.
- [ ] Confirmar com o OpenCode se o uso sem conta em um pendrive público respeita os termos, que restringem uso em nome de terceiros e processos sem login.
- [ ] Testar o login completo de Claude, ChatGPT e Gemini no sistema ao vivo. As três ferramentas já abrem a página oficial no Debian 13, mas ninguém entrou em uma conta ainda.
- [ ] Avaliar o programa da OpenAI para aplicativos de código aberto.
- [ ] Confirmar se o Antigravity CLI guarda o login no chaveiro em memória do LinIA.

## Fontes

- [Claude Code: termos e conformidade](https://code.claude.com/docs/en/legal-and-compliance)
- [Claude Code: autenticação](https://code.claude.com/docs/en/authentication)
- [Codex: autenticação](https://learn.chatgpt.com/docs/auth)
- [Codex CLI: repositório e licença](https://github.com/openai/codex)
- [OpenAI: uso do plano ChatGPT em apps abertos](https://developers.openai.com/siwc/token-sharing-open-source)
- [Antigravity: termos](https://antigravity.google/terms)
- [Antigravity: instalação e login](https://antigravity.google/docs/install)
- [Antigravity: MCP](https://antigravity.google/docs/mcp)
- [OpenCode: modelos](https://opencode.ai/docs/zen/)
- [OpenCode: termos](https://opencode.ai/legal/terms-of-service)
- [OpenCode: liberação dos modelos gratuitos no código](https://github.com/anomalyco/opencode/blob/dev/packages/core/src/plugin/provider/opencode.ts)
- [Gemini CLI: aviso de encerramento para contas pessoais](https://x.com/geminicli/status/2067702889837953512)
