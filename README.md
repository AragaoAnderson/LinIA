# LinIA

**Um pendrive Linux que liga direto numa IA para consertar computadores com problema.**

> [!WARNING]
> O projeto está em testes. Ainda não existe ISO para baixar, só para gerar. O reparo foi testado apenas em máquina virtual, e o diagnóstico com uma IA real ainda não foi confirmado. Não use em um computador com dados importantes sem cópia.

*English: LinIA is a planned bootable Linux rescue system that opens straight into an AI assistant to diagnose and repair Windows, Linux and pfSense machines. Available languages will start with Brazilian Portuguese, English and Spanish. It is in early testing, with nothing to download yet.*

## A ideia

1. Você liga o computador com problema pelo pendrive do LinIA.
2. Conecta à internet.
3. Escolhe a IA e entra com a sua conta, ou usa um modelo gratuito.
4. Pede para corrigir, com as suas palavras.
5. A IA identifica o sistema, descobre o que está errado e apresenta um plano.
6. Você escolhe corrigir ou não. Sem a sua confirmação, nada é alterado.

## Objetivos

- **Simples:** feito para quem não conhece Linux nem linha de comando.
- **Em vários idiomas:** português do Brasil, inglês e espanhol primeiro, com espaço para outros.
- **Sua escolha de IA:** mais de um provedor, usando a conta da própria pessoa.
- **Windows, Linux e pfSense:** diagnóstico e reparo, incluindo sistemas que pararam depois de uma atualização.
- **Seguro por padrão:** proteção aplicada pelo sistema, não apenas pedida à IA.

## Princípios de segurança

Uma IA com acesso aos discos de alguém pode causar perda de dados. Por isso, o LinIA deve seguir estas regras:

- O diagnóstico acontece com os discos em modo somente leitura.
- As alterações são apresentadas em um plano claro e só começam depois da confirmação.
- O que puder ser salvo antes de uma alteração é salvo.
- Todos os comandos executados ficam registrados.
- Credenciais não são gravadas no pendrive, a menos que a pessoa peça.
- A pessoa é avisada de que as informações analisadas são enviadas ao provedor de IA escolhido.

## Etapas

- [x] Definir a distribuição base e a forma de login
- [ ] Confirmar com a Anthropic as condições para instalar o Claude Code
- [x] Gerar a primeira ISO que inicializa em máquina virtual, com Secure Boot
- [x] Interface gráfica e rede
- [x] Serviço de diagnóstico somente leitura e primeiros reparos com aprovação, testados em máquina virtual
- [ ] Confirmar o login e o diagnóstico com cada IA
- [ ] Ampliar os reparos de Windows e atender pfSense
- [ ] Testes em computadores reais, com Secure Boot
- [ ] Primeira versão pública

A arquitetura e as decisões em aberto estão em [docs/arquitetura.md](docs/arquitetura.md). O que o LinIA já consegue reparar está na [decisão 0006](docs/decisoes/0006-diagnostico-e-reparo.md).

Para gerar a ISO de teste, veja [docs/gerar-iso.md](docs/gerar-iso.md). O protótipo da interface está em [interface/index.html](interface/index.html).

## Como participar

Ideias, relatos de problemas reais e código são bem-vindos. Veja [CONTRIBUTING.md](CONTRIBUTING.md). Para falhas de segurança, siga [SECURITY.md](SECURITY.md).

## Licença

O código do LinIA é distribuído sob a [GNU GPL v3](LICENSE) ou posterior. Programas de terceiros incluídos em futuras ISOs mantêm as próprias licenças.

O LinIA é um projeto independente, sem vínculo com Anthropic, OpenAI, Google ou outros provedores de IA.
