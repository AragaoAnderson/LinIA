<img src="docs/imagens/logo/horizontal.svg" alt="LinIA" height="110">

[Português](README.md) | **English**

# LinIA

**A Linux USB stick that boots straight into an AI to repair broken computers.**

> [!WARNING]
> The project is in testing. There is no ISO to download yet, only one you can build. Repairs have only been tested in virtual machines, and diagnosis with a real AI has not been confirmed yet. Do not use it on a computer with important data unless you have a backup.

![Analysis screen, in Portuguese: the AI checks the disks, investigates and repairs a copy, and tests whether the system starts](docs/imagens/telas/analise.png)

Your computer won't start after an update. What if all you needed was a USB stick and your AI account?

## The idea

1. You start the broken computer from the LinIA USB stick.
2. You connect to the internet.
3. You choose the AI and sign in with your account, or use a free model.
4. You ask for a repair, in your own words.
5. The AI identifies the system, finds out what is wrong and repairs **a copy** of the disk, kept in memory.
6. The copy is started as a test. You see the problem, what was repaired and the test screen.
7. You choose whether to apply the repair. Without your confirmation, the disk is not changed. After a repair, you can undo it until you shut down.

## Will the AI read my files?

Not unless you allow it. Personal folders, such as `Users` on Windows and `/home` on Linux, stay closed during the diagnosis. If the system is fine and the cause may be in them, LinIA explains why and asks for your permission. You can say no.

![Permission screen, in Portuguese: LinIA explains why it wants to look at the personal folders, with the options to deny or allow](docs/imagens/telas/consentimento.png)

This protection has limits, such as personal data stored outside those folders. See [how it works and what it does not cover](docs/decisoes/0007-pastas-pessoais.md) (in Portuguese).

## Goals

- **Simple:** made for people who don't know Linux or the command line.
- **Multilingual:** Brazilian Portuguese, English and Spanish first, with room for more.
- **Your choice of AI:** more than one provider, using your own account.
- **Windows, Linux, Proxmox and pfSense:** diagnosis and repair, including systems that stopped working after an update.
- **Safe by default:** protection enforced by the system, not just requested from the AI.

## Safety principles

An AI with access to someone's disks can cause data loss. LinIA must therefore follow these rules:

- **Personal folders stay closed.** `Users`, `/home` and data-only partitions are not read during the diagnosis without permission.
- The AI works on a copy. The real disk is protected against writing.
- Changes are presented in a clear plan and are only written after confirmation.
- The original content is saved before writing, so the repair can be undone until shutdown.
- Every command that runs is logged.
- Credentials are not saved to the USB stick unless the person asks for it.
- The person is told that the AI reads system files and that this information goes to the chosen provider. LinIA hides the passwords it recognizes, but this filter is not perfect.

## Roadmap

- [x] Choose the base distribution and the sign-in method
- [x] Build the first ISO that boots in a virtual machine, with Secure Boot
- [x] Graphical interface and networking
- [x] Workshop: the AI repairs a copy of the disks, with approval and undo, tested in a virtual machine
- [x] Closed personal folders, with an on-screen permission request, tested in a virtual machine
- [x] Proxmox VE on LVM and ZFS, tested in a virtual machine
- [x] BitLocker and LUKS disks: the key is typed on screen and never reaches the AI
- [ ] Confirm sign-in and diagnosis with each AI
- [ ] Test repairs on full Windows and pfSense installations
- [ ] Tests on real computers, with Secure Boot
- [ ] First public release

The detailed documentation is in Portuguese for now: [architecture](docs/arquitetura.md), [how repairs work, their limits and what has been tested](docs/decisoes/0006-diagnostico-e-reparo.md), and [how to build the test ISO](docs/gerar-iso.md).

## Contributing

Ideas, reports of real problems and code are welcome, in Portuguese or English. See [CONTRIBUTING.md](CONTRIBUTING.md). For security issues, follow [SECURITY.md](SECURITY.md).

## License

LinIA's code is distributed under the [GNU GPL v3](LICENSE) or later. Third-party programs included in future ISOs keep their own licenses.

LinIA is an independent project, not affiliated with Anthropic, OpenAI, Google or other AI providers.
