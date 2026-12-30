# Protocolo Bluetooth

Resumo do que o programa usa. A maior parte veio dos projetos citados no [README](../README.md#créditos) e foi conferida em um RT-950.

## Conexão

| Característica | Uso |
|---|---|
| `0000ffe1-0000-1000-8000-00805f9b34fb` | Dados: escrita sem resposta e notificações |
| `0000ff31-0000-1000-8000-00805f9b34fb` | Liberação, uma vez por conexão |

1. Conectar e ativar as notificações em FFE1.
2. Escrever em FF31, com resposta: `3F3F3F3F022E171D5E57252F57136256044B2342`.
3. O rádio envia uma notificação que começa com `21`; ela é descartada.

O módulo fixa o MTU em 23, então **cada escrita leva no máximo 20 bytes**. O programa espera 30 ms entre pacotes. Uma resposta chega em várias notificações.

## Sessão

| Envio | Resposta |
|---|---|
| `PROGRAMBT9000U` | `06` |
| `F` | 16 bytes de identificação |
| `M` | 12 bytes, `RT-950` com espaços |
| `SEND` + 21 bytes | `06` |
| leituras e gravações | ver abaixo |
| `E` | nenhuma; encerra |

## Comandos

Cabeçalho de 4 bytes: comando, endereço alto, endereço baixo, `80`. Os dados são sempre 128 bytes.

| Comando | Função | Resposta |
|---|---|---|
| `52` (`R`) | Ler bloco | Cabeçalho + 128 bytes |
| `57` (`W`) | Gravar bloco: cabeçalho + 128 bytes | `06` |
| `54` (`T`) | Ler APRS, espaço próprio, endereço 0 | Cabeçalho + 128 bytes |
| `58` (`X`) | Gravar APRS | `06` |

O `06` confirma o recebimento. **Não garante que o conteúdo ficou gravado**: veja [setores](memoria.md#apagamento-por-setores).

## Codificação dos dados

O quadro `SEND` escolhe uma de 20 chaves de 4 bytes. O byte 4 é um código de `10` a `14` ou de `20` a `24`, e o índice da chave está em
`5 + 2 × (código & 15) + (1 se código ≥ 20)`, em hexadecimal. O programa usa `SEND 20 01 01` seguido de zeros, que dá a chave `CO 7`.

Cada byte recebe XOR com o byte da chave na posição `i mod 4`, exceto quando:

- o byte da chave é espaço (`20`);
- o dado é `00`, `FF`, igual ao byte da chave ou ao complemento dele.

A mesma função codifica e decodifica.

## Falhas observadas

- O rádio às vezes para de responder no meio da leitura. Repetir o comando não resolveu em nenhum dos casos registrados; reconectar, sim.
- Logo após uma gravação, novas conexões podem falhar por alguns segundos.
- A lista de serviços pode vir incompleta; o programa reconecta.
