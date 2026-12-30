# Manual

## A tela

- **Alto:** sinal do Bluetooth, leitura, CSV, programa da Radtel e backups.
- **Esquerda:** as 10 zonas, com o número de canais. Número em amarelo indica mudança ainda não gravada.
- **Centro:** os 99 canais da zona escolhida.
- **Embaixo:** o que falta gravar, o andamento e o botão **Gravar no rádio**.

Nada muda no rádio até você clicar em **Gravar no rádio**.

## Ler o rádio

Escolha **inteiro** ou **só esta zona** ao lado de **Ler rádio**. A leitura inteira levou cerca de 1 a 1,5 minuto nos testes
e é salva como backup. Se a conexão cair, a leitura continua de onde parou.

## Editar canais

| Coluna | Como preencher |
|---|---|
| Nome | Até 12 caracteres. Os acentos são retirados |
| Recepção | MHz, com ponto ou vírgula: `146.94` |
| Transmissão | *mesma*, *offset −*, *offset +*, *outra* ou *não transmite* |
| Offset ou TX | O offset em MHz (`0.6`) ou, em *outra*, a frequência de transmissão |
| Tom TX, Tom RX | CTCSS, DCS normal (`D023N`) ou DCS invertido (`D023I`) |
| Modo | FM, NFM ou AM |
| Potência | Alta, Média ou Baixa |
| Scan | Inclui o canal na varredura |

- **apagar:** esvazia o canal.
- **inserir acima:** abre uma linha vazia e desce os canais até a primeira linha livre da zona. Exige que a zona tenha sido lida.
- **Renomear zona:** até 12 caracteres, sem acentos.
- **Apagar zona** e **Apagar todos os canais:** os nomes das zonas ficam.
- **Desfazer mudanças:** volta ao que foi lido do rádio.

> **Não transmite** grava o canal sem frequência de transmissão. Não foi confirmado que o rádio bloqueia o PTT nesse caso.
> Não aperte o PTT em canais de aviação ou de outros serviços.

## CSV do CHIRP

O campo `Location` define a zona:

| Location | Zona |
|---|---|
| 1 a 100 | 1 |
| 101 a 200 | 2 |
| 201 a 300 | 3 |
| … | … |
| 901 a 1000 | 10 |

Cada zona tem 99 canais. Por isso 100, 200, 300… não têm lugar próprio e vão para o primeiro canal livre da zona, com aviso.

![Importação](img/importar.png)

Ao abrir o arquivo você escolhe:

- **Canais do arquivo:** todos ou só uma centena.
- **Colocar em:** a zona do `Location` ou uma zona específica. Com várias centenas em uma zona só, os canais entram em sequência.
- **Aviação só para escuta:** retira a transmissão dos canais entre 108 e 137 MHz.
- **Apagar os outros canais:** só nas zonas que recebem canais.

Potência em watts: 4 W ou mais vira Alta, de 2 W até menos de 4 W vira Média, e menos de 2 W vira Baixa.
Linhas com modo ou tom que o rádio não tem são ignoradas, com aviso.

Evite salvar o CSV no Excel em português, que pode retirar o ponto decimal. O programa tenta recuperar esses arquivos e avisa.

## Gravar

O programa lê o trecho que vai mudar, salva o conteúdo anterior, grava, relê e compara. Depois espera o rádio e confere outra vez.

**Não desligue o rádio nem o afaste durante a gravação.** O rádio apaga trechos de 128 canais antes de regravá-los.
Se a gravação for interrompida, clique em **Gravar no rádio** de novo. Isso funciona mesmo depois de fechar e abrir o programa.

## Programa da Radtel (CPS)

O CPS só fala com portas COM. É preciso criar um par de portas virtuais, por exemplo com o [com0com](https://sourceforge.net/projects/com0com/).

1. Clique em **Usar programa da Radtel** e escolha uma porta do par.
2. O editor copia o rádio e avisa quando estiver pronto.
3. No CPS, use a **outra** porta do par e faça **Read Data**.
4. Edite e faça **Write Data**. O rádio ainda não muda.
5. Confira no editor e clique em **Gravar no rádio**.

Ajustes de APRS e de rádio FM/AM podem não ficar iguais ao enviado, porque o rádio altera parte deles. O programa avisa quando isso acontece.
Desligue e ligue o rádio para os ajustes valerem.

## Backups

Ficam em `Documentos\Editor RT-950\Backups`:

| Nome | Quando é criado |
|---|---|
| `leitura_…` | A cada leitura inteira |
| `antes_de_gravar_…` | Antes de cada gravação, com os trechos que vão mudar |
| `completo_…` | Quando o programa copia o rádio inteiro para o CPS |

Para voltar a um deles: **Backups e registro → Restaurar backup**, confira a lista e clique em **Gravar no rádio**.
A restauração cobre canais e nomes de zona, não os demais ajustes.
