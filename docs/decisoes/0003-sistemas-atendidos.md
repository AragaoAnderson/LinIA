# 0003: sistemas que o LinIA deve reparar

- **Data:** 22/12/2026
- **Situação:** aceita. A solução para pfSense é a opção 2, detalhada na [decisão 0006](0006-diagnostico-e-reparo.md)

## Decisão

O LinIA deve diagnosticar e reparar:

1. **Windows**
2. **Linux**, incluindo servidores Proxmox VE, em LVM ou ZFS
3. **Sistemas baseados em FreeBSD**, como pfSense e OPNsense

O caso típico é o computador que parou de iniciar depois de uma atualização.

## Primeiros casos

| Sistema | Problema | Reparo esperado |
|---|---|---|
| Windows | Não inicia depois de uma atualização | Recuperar os arquivos de boot e desfazer atualizações pendentes |
| Linux | Kernel ou GRUB quebrado depois de uma atualização | Voltar ao kernel anterior, reinstalar o GRUB, concluir pacotes interrompidos |
| Proxmox VE (LVM-thin ou ZFS) | Kernel ou GRUB quebrado depois de uma atualização | Recriar o initramfs, concluir pacotes interrompidos e refazer o boot, sem abrir os discos das máquinas virtuais |
| pfSense com ZFS | Não inicia depois de uma atualização | Voltar ao ambiente de boot anterior |
| pfSense com UFS | Não inicia ou perdeu a configuração | Copiar o `config.xml` para reinstalar e restaurar |
| Todos | Disco com defeito | Avisar e copiar os dados antes de qualquer reparo |

## Desafios do pfSense

- **ZFS:** o Linux consegue abrir discos ZFS do FreeBSD quando as versões são compatíveis. O módulo ZFS não faz parte do kernel do Debian nem tem a assinatura dele, então é bloqueado com Secure Boot ligado.
- **UFS:** o suporte do Linux deve ser tratado como somente leitura. Reparar esse sistema de arquivos exige ferramentas do FreeBSD.
- **Equipamentos sem vídeo:** muitos firewalls só têm porta serial, e alguns usam processador ARM, que a ISO atual não atende.
- **Rede:** quando o firewall para, a internet pode parar junto. Será preciso usar outra conexão, como a do celular por USB.

## Opções técnicas para FreeBSD

1. **Módulo ZFS no próprio LinIA:** mais simples. Funciona só com Secure Boot desligado e exige verificar a licença para distribuir o módulo compilado.
2. **Mini FreeBSD em máquina virtual dentro do LinIA:** usa as ferramentas nativas para ZFS e UFS e não depende do Secure Boot. Aumenta a ISO e o consumo de memória.
3. **Assistência a partir de outro computador:** o LinIA se conecta ao firewall por cabo serial ou SSH. Atende equipamentos sem vídeo e ARM.

A opção 2 foi escolhida para o FreeBSD. A 1 foi adotada depois, só para Linux com a raiz em ZFS e só dentro da oficina, onde o Secure Boot não interfere ([decisão 0008](0008-discos-criptografados-e-zfs.md)). A 3 fica para depois.

## Consequências

- Todos os sistemas usam a mesma oficina, com as mesmas regras de aprovação e registro.
- A identificação do sistema instalado vem antes de qualquer sugestão de reparo.
- `config.xml` do pfSense contém senhas, chaves e certificados. A IA não deve receber esse arquivo sem que os segredos sejam removidos.

## Fontes

- [Fórum Netgate: recuperação de boot do pfSense com ZFS](https://forum.netgate.com/topic/200385/pfsense-plus-zfs-boot-recovery-guide-error-cannot-open-loader.lua)
- [Fórum Netgate: atualização que falhou](https://forum.netgate.com/topic/188022/23-09-1-update-failed-now-it-won-t-restart-what-now/10)
- [Fórum FreeBSD: compatibilidade de ZFS com o Linux](https://forums.freebsd.org/threads/zfs-features-annoyance.80150/post-508990)
- [Debian Wiki: módulos bloqueados pelo Secure Boot](https://wiki.debian.org/SecureBoot)
