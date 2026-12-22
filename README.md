# LinIA

**Um pendrive Linux que liga direto numa IA para consertar computadores com problema.**

> [!WARNING]
> O projeto está em fase de planejamento. Ainda não existe ISO para baixar, e o que está descrito abaixo é o objetivo, não o estado atual.

*English: LinIA is a planned bootable Linux rescue system that opens straight into an AI assistant to diagnose and repair Windows and Linux PCs. Brazilian Portuguese first. Nothing to download yet.*

## A ideia

1. Você liga o computador com problema pelo pendrive do LinIA.
2. Conecta à internet.
3. Escolhe a IA e entra com a sua conta.
4. Descreve o problema com as suas palavras.
5. A IA investiga, explica o que encontrou e só altera algo depois da sua aprovação.

## Objetivos

- **Simples:** feito para quem não conhece Linux nem linha de comando.
- **Em português do Brasil** desde o início, com espaço para outros idiomas.
- **Sua escolha de IA:** mais de um provedor, usando a conta da própria pessoa.
- **Windows e Linux:** diagnóstico e reparo dos dois sistemas.
- **Seguro por padrão:** proteção aplicada pelo sistema, não apenas pedida à IA.

## Princípios de segurança

Uma IA com acesso aos discos de alguém pode causar perda de dados. Por isso, o LinIA deve seguir estas regras:

- O diagnóstico acontece com os discos em modo somente leitura.
- Toda alteração é mostrada em linguagem clara e precisa de aprovação.
- O que puder ser salvo antes de uma alteração é salvo.
- Todos os comandos executados ficam registrados.
- Credenciais não são gravadas no pendrive, a menos que a pessoa peça.
- A pessoa é avisada de que as informações analisadas são enviadas ao provedor de IA escolhido.

## Etapas

- [x] Definir a distribuição base e a forma de login
- [ ] Confirmar com a Anthropic as condições para instalar o Claude Code
- [ ] Gerar a primeira ISO que inicializa em máquina virtual
- [ ] Rede e login na primeira tela
- [ ] Diagnóstico somente leitura
- [ ] Reparos com aprovação e backup
- [ ] Testes em computadores reais, com Secure Boot
- [ ] Primeira versão pública

A arquitetura e as decisões em aberto estão em [docs/arquitetura.md](docs/arquitetura.md).

## Como participar

Ideias, relatos de problemas reais e código são bem-vindos. Veja [CONTRIBUTING.md](CONTRIBUTING.md). Para falhas de segurança, siga [SECURITY.md](SECURITY.md).

## Licença

O código do LinIA é distribuído sob a [GNU GPL v3](LICENSE) ou posterior. Programas de terceiros incluídos em futuras ISOs mantêm as próprias licenças.

O LinIA é um projeto independente, sem vínculo com Anthropic, OpenAI, Google ou outros provedores de IA.
