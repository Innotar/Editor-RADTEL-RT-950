# Memória do RT-950

## Mapa

| Endereço | Conteúdo | O programa grava? |
|---|---|---|
| `0000–7BBF` | 990 canais de 32 bytes: 10 zonas × 99 | Sim |
| `7C00–7FFF` | Sem uso conhecido | Só devolve o que leu; se não estiver em branco, bloqueia a gravação do setor |
| `8000–807F` | VFO | Só com mudanças vindas do CPS |
| `8080–80FF` | Estado mantido pelo próprio rádio | Só devolve o que leu |
| `9000–907F` | Funções gerais | Só com mudanças vindas do CPS |
| `9080–90FF` | Desconhecido | Só devolve o que leu |
| `A000–A2FF` | DTMF | Só com mudanças vindas do CPS |
| `B000–B1FF` | Rádio FM/AM/SSB | Só com mudanças vindas do CPS |
| `C000–C09F` | Nomes das zonas, 16 bytes cada (12 de nome) | Sim |
| `D000–D5FF` | Nomes das memórias FM/AM/SSB | Só com mudanças vindas do CPS |
| APRS `0000–007F` | Ajustes de APRS (comandos `T` e `X`) | Só com mudanças vindas do CPS |

O programa não lê nem grava outros endereços.

## Apagamento por setores

**Este é o ponto mais importante para quem for gravar neste rádio.** Medido em uma unidade:

- A memória é apagada em setores de **4 KB** (32 blocos, 128 canais).
- O apagamento acontece quando o **primeiro bloco** do setor é gravado (`0000`, `1000`, `2000`…).
- Gravar qualquer outro bloco **não apaga**. Só ficam gravados os trechos que já estavam em `FF`; o resto mantém o valor antigo.
- Nos dois casos o rádio responde `06`.

Consequências para quem grava um bloco isolado:

- no começo do setor, os outros 31 blocos são perdidos;
- no meio do setor, a mudança é ignorada sem aviso.

Uma versão antiga deste projeto apagou 57 canais assim. O procedimento correto:

1. Ler os 32 blocos do setor e salvar o backup.
2. Gravar o primeiro bloco e, em seguida, os demais que não estejam em branco, em ordem.
3. Reler e comparar os 32 blocos.

Se a mudança cabe em área já em branco, fora do primeiro bloco, dá para gravar só o bloco dela.

Parte dos blocos de ajustes (funções gerais, FM/AM e APRS) é alterada pelo próprio rádio, então uma diferença ali não indica falha.

## Canal (32 bytes)

Endereço: `32 × ((zona − 1) × 99 + canal − 1)`.

| Byte | Conteúdo |
|---|---|
| 0–3 | Recepção: BCD, menos significativo primeiro, unidades de 10 Hz |
| 4–7 | Transmissão, no mesmo formato |
| 8–9 | Tom de recepção |
| 10–11 | Tom de transmissão |
| 12 | Sinalização |
| 13 | PTT ID |
| 14 | Bits 7–4: scramble. Bits 3–0: potência (0 alta, 1 média, 2 baixa) |
| 15 | Bit 0: AM. Bit 1: indicado como TX habilitado por alguns projetos, não confirmado. Bit 2: varredura. Bit 6: NFM |
| 16–19 | FHSS |
| 20–31 | Nome, completado com `FF` |

Exemplo: 146.94000 MHz é `00 40 69 14`.

**Tom** (2 bytes, menos significativo primeiro): 0 desligado; 1 a 105 DCS normal; 106 a 210 DCS invertido; a partir de 600, CTCSS × 10.
A lista de 105 códigos DCS está em `programa/canais.py`.

**Canal vazio:** byte 0 em `FF`. O programa grava os 32 bytes em `FF`.
