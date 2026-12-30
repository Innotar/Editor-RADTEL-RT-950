# Solução de problemas

## O rádio não aparece ou a conexão cai

O sinal aparece no alto da tela, em dBm. Quanto mais perto de zero, melhor.

| Sinal | Avaliação |
|---|---|
| -65 ou melhor | Bom |
| -66 a -78 | Funciona, com possíveis reconexões |
| Pior que -78 | Fraco: aproxime o rádio da antena |

1. Encoste o rádio na antena do Bluetooth, não no gabinete.
2. Em PC de mesa, confira se a antena do Wi-Fi está bem rosqueada. O Bluetooth costuma usar a mesma.
3. Desconecte o rádio do celular. Ele aceita uma conexão por vez.
4. Desligue e ligue o rádio e o Bluetooth do Windows.
5. Remova o rádio das configurações de Bluetooth do Windows. Não é preciso parear.
6. Afaste adaptadores Bluetooth de portas USB 3.0.

## Falha catastrófica logo após gravar

É uma mensagem do Windows ao reconectar cedo demais (`WinError -2147418113`). O programa espera e tenta de novo. Se a gravação já foi conferida, ela continua valendo.

## O rádio não aceitou parte da gravação

A mensagem diz qual canal ou ajuste. Coloque o rádio em outro canal, desligue-o, ligue-o e grave de novo.
Se continuar, copie o registro em **Backups e registro** e abra uma *issue*.

## A última gravação foi interrompida no meio

Parte dos canais pode estar apagada no rádio. Eles estão na lista do programa: clique em **Gravar no rádio** para completar.

## O antivírus acusou o programa

As primeiras versões usavam um `.exe` próprio, sem assinatura digital, e o Microsoft Defender o marcou como suspeito.
Desde a edição sem `.exe` da versão 1.3, o pacote só tem os executáveis oficiais do Python, assinados pela Python Software Foundation.

Se houver um alerta, **não crie exceção**. Confira se o arquivo veio da página de *Releases* deste projeto e abra uma *issue* com o nome do arquivo e da detecção.

## Não consegui abrir a porta COM

Use uma porta do par no editor e a outra no CPS. Feche qualquer programa que esteja usando a porta.

## Onde está o registro

Em `Documentos\Editor RT-950\registro.txt`. Ele contém nomes e frequências dos seus canais: revise antes de publicar.
