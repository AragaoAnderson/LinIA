# Como gerar e testar a ISO

A ISO atual é uma versão de teste. Ela abre a interface em três idiomas, conecta à internet, já traz as ferramentas de IA e conserta uma cópia dos discos antes de gravar. **Não use em um computador com dados importantes sem cópia.**

## O que é preciso

- Debian 13 em um computador, máquina virtual ou ambiente isolado (`chroot`).
- Acesso de administrador (root).
- Cerca de 15 GB livres.

```sh
apt install live-build qemu-system-x86 qemu-utils ovmf e2fsprogs debootstrap fdisk xorriso squashfs-tools xz-utils curl python3
```

## Gerar

```sh
scripts/gerar-iso.sh
```

A ISO inclui as ferramentas oficiais das quatro IAs, baixadas na geração. Duas delas não têm licença livre. **Para distribuir a ISO, use `IAS=livres`** e veja a [decisão 0002](decisoes/0002-login-e-agentes.md).

A geração compila o módulo ZFS, o que leva de 15 a 40 minutos. Para gerar sem ele, use `ZFS=nao`.

Para testar mais rápido, use `NIVEL=3 scripts/gerar-iso.sh`. A ISO fica um pouco maior.

O resultado fica em `dist/`, junto com o arquivo de verificação SHA-256. A versão vem do arquivo `VERSAO`.

A pasta de trabalho padrão é `/var/tmp/linia-iso`. Ela precisa ficar em um sistema de arquivos Linux, então não use uma pasta do Windows montada no WSL.

## Gravar no pendrive

Use um pendrive de 4 GB ou mais. **Tudo o que estiver nele será apagado.**

- **Windows:** abra o [Rufus](https://rufus.ie/pt_BR/), escolha o pendrive e a ISO e clique em Iniciar. Se ele perguntar, escolha **Gravar no modo Imagem DD**.
- **Linux:** confira o nome do pendrive com `lsblk` e rode `sudo dd if=dist/linia-0.1.0-dev-amd64.iso of=/dev/sdX bs=4M conv=fsync status=progress`, trocando `sdX` pelo nome dele. O disco errado seria apagado.

Depois, ligue o computador pelo menu de boot (F12, F11, F9 ou Esc, conforme a marca). O Secure Boot pode ficar ligado.

## Testar em máquina virtual

```sh
scripts/testar-iso.sh uefi dist/linia-*.iso /tmp/teste-linia
scripts/testar-iso.sh bios dist/linia-*.iso /tmp/teste-linia
```

O teste liga a ISO como um pendrive e:

- no modo `uefi`, usa as chaves da Microsoft com o Secure Boot ligado;
- espera a interface gráfica abrir e passa pelas telas de idioma, rede e escolha da IA;
- salva imagens de cada tela, para conferência visual;
- falha se o disco interno da máquina virtual tiver mudado.

## Testar os reparos

Estes testes consertam discos de verdade na oficina, em cópias. Um roteiro faz o papel da IA.

```sh
testes/criar-disco-linux.sh /tmp/linux.img
testes/testar-oficina.py dist/linia-*.iso linux /tmp/linux.img
testes/testar-oficina.py dist/linia-*.iso freebsd FreeBSD-15.2-RELEASE-amd64-zfs.raw
testes/testar-oficina.py dist/linia-*.iso ufs -
testes/testar-oficina.py dist/linia-*.iso windows -
testes/criar-disco-proxmox.sh /tmp/proxmox.img
testes/testar-oficina.py dist/linia-*.iso proxmox /tmp/proxmox.img
testes/criar-disco-proxmox-zfs.py dist/linia-*.iso /tmp/proxmox.img /tmp/proxmox-zfs.img
testes/testar-oficina.py dist/linia-*.iso proxmox-zfs /tmp/proxmox-zfs.img
testes/criar-disco-luks.sh /tmp/luks.img
testes/testar-oficina.py dist/linia-*.iso luks /tmp/luks.img
testes/testar-oficina.py dist/linia-*.iso bitlocker bitlk-images/bitlk-aes-xts-128.img
testes/testar-oficina.py dist/linia-*.iso privacidade -
testes/testar-oficina.py dist/linia-*.iso privacidade-lvm -
testes/testar-oficina.py dist/linia-*.iso privacidade-ufs -
testes/testar-oficina.py dist/linia-*.iso privacidade-zfs -
```

Cada um estraga o disco, confere o defeito, conserta a cópia, testa, grava, liga o disco consertado e desfaz. Os de UFS e Windows usam discos simulados, sem o sistema instalado. Para o Proxmox em ZFS, o primeiro disco precisa ter o sistema completo: `PACOTES="proxmox-ve postfix open-iscsi chrony" testes/criar-disco-proxmox.sh`. As imagens do BitLocker são as do [cryptsetup](https://gitlab.com/cryptsetup/cryptsetup/-/blob/v2.7.5/tests/bitlk-images.tar.xz), criadas no Windows. Os de privacidade conferem que as pastas pessoais ficam fechadas e só abrem com a permissão.

Para conferir, dentro da própria ISO, que a IA não alcança o disco real:

```sh
testes/testar-permissoes.sh dist/linia-*.iso /tmp/linux.img /tmp/teste-permissoes
```

## Testar só a interface

Abra `interface/index.html` no navegador. Aberta como arquivo, ela funciona como demonstração, com dados de exemplo.

Os testes dos serviços não precisam de Debian nem de root:

```sh
python3 -m unittest discover testes
```

## Organização

| Caminho | Conteúdo |
|---|---|
| `docs/imagens/` | Logo e telas |
| `interface/` | Página da interface, copiada para a ISO |
| `iso/auto/config` | Opções do `live-build` |
| `iso/config/package-lists/` | Pacotes instalados |
| `iso/config/includes.chroot/` | Arquivos copiados para o sistema |
| `iso/config/hooks/` | Ajustes feitos durante a geração |
| `scripts/` | Geração e teste |
| `testes/` | Testes dos serviços e do reparo |
