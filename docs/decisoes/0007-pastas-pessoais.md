# 0007: pastas pessoais fechadas até a pessoa permitir

- **Situação:** aceita
- **Data:** 23/12/2026

## Contexto

O que a IA lê vai para o provedor escolhido. Quem usa o LinIA precisa ter certeza de que documentos, fotos e conversas não serão lidos só porque o computador parou de ligar. Até aqui, isso era apenas uma instrução para a IA.

## Decisão

1. **Durante o diagnóstico, as pastas pessoais ficam fechadas:**
   - `Users` e `Documents and Settings`, no Windows;
   - `/home` e os arquivos ocultos de `/root`, no Linux. No FreeBSD, `/home` e toda a pasta `/root`;
   - partições e volumes (LVM, RAID e ZFS) que só têm dados, como um `/home` separado ou um disco `D:`;
   - discos e backups de máquinas virtuais e contêineres, no Proxmox e no libvirt.
2. A IA investiga primeiro o sistema. Ela só pode pedir acesso **depois de testar a inicialização**.
3. Se a suspeita cair nas pastas pessoais, o LinIA mostra o motivo e pergunta. A opção em destaque é **Não permitir**. Ficar 30 minutos sem responder vale como não.
4. A permissão vale só para aquela análise. Uma recusa vale até o fim dela.
5. O resultado informa se as pastas ficaram fechadas ou foram abertas.

## Como o bloqueio funciona

| Onde | Como |
|---|---|
| Linux e Windows | Os comandos da IA rodam sob regras do AppArmor, aplicadas pelo kernel da oficina. Ler, listar ou alterar o que está nessas pastas é negado, mesmo para o administrador |
| Partições só de dados e discos de máquinas virtuais | São retirados da oficina antes do primeiro comando e conferidos de novo a cada montagem. Por isso, a oficina liga o LVM e o RAID da cópia ao abrir. O mesmo vale para o que está dentro de um volume criptografado, assim que ele abre |
| Volumes ZFS no Linux | O kernel da oficina só monta os do sistema: os que estão em `ROOT` ou `BOOT` ou que vão para uma pasta do sistema |
| FreeBSD e pfSense | Os comandos que montam discos cobrem `home`, `usr/home`, `root` e partições só de dados com uma pasta vazia, logo depois de montar |
| Todos | O serviço de reparo recusa comandos conhecidos para contornar o bloqueio, como montar `/home` com outro nome ou usar `debugfs` e `ntfscat` |

Se a proteção não puder ser ligada, nenhum comando da IA é executado.

A resposta da pessoa vai da tela para o serviço de reparo. A IA não tem acesso a esse canal e não consegue responder por ela.

## O que isto não garante

- **No FreeBSD, a proteção é mais simples.** O kernel dele não oferece uma regra que valha para o administrador: o módulo `mac_bsdextended` foi testado e não barrou a leitura. A cobertura das pastas evita leituras no uso normal, mas uma IA que ignorasse as instruções teria mais formas de contorná-la, como as cópias antigas em `.zfs/snapshot`.
- **O nome da pasta de cada usuário aparece**, como `Users\Ana`. O conteúdo, não.
- **Leitura direta do disco:** a oficina precisa do disco inteiro para consertar partições e o boot. Uma IA que ignorasse as instruções e lesse os blocos do disco, sem passar pelos arquivos, não seria barrada pelo kernel. Os comandos ficam registrados.
- **Volumes ZFS no Linux:** um volume de dados com ponto de montagem em `/var`, `/usr`, `/opt` ou `/srv` é tratado como do sistema. Uma IA que ignorasse as instruções poderia mudar o ponto de montagem para lá.
- **Discos de máquinas virtuais em outros lugares:** só são reconhecidos os volumes com o nome padrão do Proxmox (`vm-100-disk-0`) e as pastas `/var/lib/vz` e `/var/lib/libvirt/images`.
- **Dados pessoais fora dessas pastas**, como um banco de dados em `/var` ou uma pasta criada em `C:\`, não são reconhecidos.
- **Imagem do teste:** se o computador entrar direto na área de trabalho, a tela enviada à IA pode mostrar o que está nela.
- **Depois da permissão**, a IA pode ler tudo nessas pastas durante aquela análise. Ela é instruída a olhar só o necessário.
