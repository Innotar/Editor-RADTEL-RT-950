# Editor RT-950

Programa para Windows que lê, edita e grava os canais do rádio **Radtel RT-950** por **Bluetooth**, sem cabo.
Também importa e exporta listas no formato CSV do CHIRP e permite usar o programa da Radtel (CPS) pelo Bluetooth.

![Tela principal](docs/img/tela.png)

> **Projeto independente e experimental.** Não tem vínculo com a Radtel nem com o CHIRP. Gravar na memória do rádio
> tem risco. Faça uma leitura completa antes da primeira gravação e guarde o backup. Use por sua conta.

## O que faz

- Lê o rádio inteiro ou só uma zona.
- Edita os 990 canais em tabela: nome, frequências, desvio, tons CTCSS e DCS, modo, potência e varredura.
- Insere, apaga e renomeia: canal, linha, zona ou toda a memória de canais.
- Abre e salva CSV do CHIRP, com escolha da zona de destino.
- Liga o programa da Radtel ao rádio por uma porta COM virtual.
- Guarda um backup antes de cada gravação, relê o que gravou e retoma o que foi interrompido.

## Instalação

Requer Windows 10 ou 11 com Bluetooth LE e o Microsoft Edge ou o Google Chrome.

1. Baixe o arquivo `Editor_RT-950_<versão>.zip` em [Releases](https://github.com/Innotar/Editor-RADTEL-RT-950/releases).
   Se ainda não houver uma versão publicada, [monte o pacote](docs/arquitetura.md#montar-o-pacote).
2. Clique nele com o botão direito e escolha **Extrair tudo**.
3. Abra `Abrir Editor RT-950.bat`.

O pacote já traz o Python oficial. Não é preciso instalar nada.

## Primeiros passos

1. Ligue o Bluetooth do rádio e desconecte-o do celular.
2. Clique em **Ler rádio** e espere terminar. Um backup é salvo em `Documentos\Editor RT-950\Backups`.
3. Mude o que quiser na tabela. O rádio ainda não muda.
4. Clique em **Gravar no rádio** e não desligue o rádio até aparecer *Gravado e conferido no rádio*.

O [manual](docs/manual.md) explica cada função.

## Documentação

| Documento | Conteúdo |
|---|---|
| [Manual](docs/manual.md) | Uso de todas as funções |
| [Solução de problemas](docs/solucao-de-problemas.md) | Bluetooth fraco, antivírus, gravação recusada |
| [Protocolo](docs/protocolo.md) | Conversa com o rádio por Bluetooth |
| [Memória](docs/memoria.md) | Mapa da memória, formato do canal e apagamento por setores |
| [Arquitetura](docs/arquitetura.md) | Organização do código, testes e montagem do pacote |
| [Mudanças](CHANGELOG.md) | Histórico de versões |

## Situação

| Item | Situação |
|---|---|
| Leitura completa | Usada em um RT-950 real |
| Gravação, correção e exclusão de canais | Usadas em um RT-950 real (versões 1.2 e 1.3) |
| Programa da Radtel pela porta COM | Usado com um RT-950 real (versão 1.3) |
| Encerramento da gravação e aceite de ajustes da 1.4 | Testados só no simulador |
| Gravação do nome das zonas | Testada só no simulador |
| Outros modelos | Recusados: o programa só aceita rádio que se identifica como `RT-950` |

## Créditos

O protocolo foi entendido com a ajuda destes projetos:

- [bj9000-programmer](https://github.com/facenot/bj9000-programmer), de facenot (MIT)
- [Radtel-RT-950Pro-BLE-bridge-for-CHIRP-and-CPS](https://github.com/nivingoonesekera/Radtel-RT-950Pro-BLE-bridge-for-CHIRP-and-CPS), de Nivin Goonesekera, VK3NWG (MIT)
- [chirp_radtel_rt950pro](https://github.com/pe1hvh/chirp_radtel_rt950pro), de PE1HVH (GPL-3.0 ou posterior; consultada só a documentação do protocolo e da memória)

Bibliotecas no pacote: [Python](https://www.python.org/), [bleak](https://github.com/hbldh/bleak), [PyWinRT](https://github.com/pywinrt/pywinrt) e [pySerial](https://github.com/pyserial/pyserial).

Transmita só nas frequências e potências permitidas pela sua licença.

## Licença

A licença do código deste projeto ainda não foi definida. As bibliotecas do pacote mantêm as próprias licenças.
