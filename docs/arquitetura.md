# Arquitetura

## Visão geral

O programa é um servidor local em Python com a tela em HTML, aberta em uma janela do Edge ou do Chrome.

| Arquivo | Função |
|---|---|
| `programa/canais.py` | Formato do canal e CSV do CHIRP. Sem Bluetooth nem tela |
| `programa/radio.py` | Bluetooth, protocolo, reconexão e gravação por setores |
| `programa/cps.py` | Rádio virtual na porta COM para o programa da Radtel |
| `programa/main.py` | Estado, backups, tarefas de fundo e servidor local |
| `programa/tela.html` | Interface |

## Estado

- `mem`: blocos como lidos do rádio.
- `novo`, `nomes`, `extras`: canais, nomes de zona e ajustes ainda não gravados.
- `vistos`: canais que o usuário pediu para ler. O rádio entrega blocos de 4 canais, e os vizinhos de outra zona ficam fora da tela.

## Gravação

`Radio.grava` trabalha um setor por vez: lê, salva o backup, grava, relê e compara. A leitura parcial é guardada entre conexões.

- Depois de apagado, o setor fica marcado como aberto. Nesse período o cancelamento espera e o número de tentativas aumenta.
- O conteúdo desejado fica em `gravacao_interrompida.rt950` até o setor ser conferido. Se o programa fechar no meio, ele oferece completar ao abrir.
- Diferenças em blocos de ajustes são aceitas depois de uma regravação completa, porque o rádio altera parte deles.

## Segurança

- O servidor só atende em `127.0.0.1` e confere o cabeçalho `Host`.
- Todo comando exige uma chave aleatória, criada a cada abertura.
- O programa não usa a internet. A mudança do rádio exige um clique em **Gravar no rádio**.

## Testes

```
pip install bleak pyserial
python testes/testar_canais.py
python testes/testar_programa.py
```

`testar_programa.py` usa um rádio falso com memória flash por setores e com as falhas vistas em um rádio real: travas, perdas, quedas,
blocos pela metade e confirmações perdidas. Roda no Linux ou no macOS, porque usa um pseudoterminal no lugar da porta COM, e leva alguns minutos.

## Rodar sem o pacote

No Windows, com Python 3.12:

```
pip install bleak pyserial
python programa/main.py
```

## Montar o pacote

```
python ferramentas/montar.py
```

Baixa o Python embutido oficial, confere o SHA-256, junta as bibliotecas em versões fixas e gera o `.zip` em `saida/`.
