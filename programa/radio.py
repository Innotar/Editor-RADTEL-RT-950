"""Conversa com o RT-950 por Bluetooth LE. Tudo aqui supoe que a conexao VAI cair:
cada operacao guarda o que ja fez e continua de onde parou."""
import asyncio
import time

from bleak import BleakClient, BleakScanner

from canais import Erro, VAZIO, legivel, limpo

FFE1 = "0000ffe1-0000-1000-8000-00805f9b34fb"
FF31 = "0000ff31-0000-1000-8000-00805f9b34fb"
LIBERA = bytes.fromhex("3F3F3F3F022E171D5E57252F57136256044B2342")
PEDACO, PAUSA = 20, 0.03          # o modulo do radio fixa o MTU em 23
BLOCO = 128
APRS = 0x10000                    # espaco proprio: comandos T e X
CHAVES = ("BHT ", "CO 7", "A ES", " EIY", "M PQ", "XN Y", "RVB ", " HQP", "W RC", "MS N",
          " SAT", "K DH", "ZO R", "C SL", "6RB ", " JCG", "PN V", "J PK", "EK L", "I LZ")
SEND = b"SEND" + bytes([0x20, 1, 1]) + bytes(18)

faixa = lambda a, b: tuple(range(a, b, BLOCO))
CANAIS = faixa(0, 0x7C00)
ZONAS = faixa(0xC000, 0xC100)
AJUSTES = faixa(0x8000, 0x8100) + faixa(0x9000, 0x9100) + faixa(0xA000, 0xA300) + faixa(0xB000, 0xB200) + faixa(0xD000, 0xD600)
TUDO = ZONAS + CANAIS + faixa(0x7C00, 0x8000) + AJUSTES + (APRS,)
NUNCA = set(faixa(0x7C00, 0x8000)) | {0x9080}   # sem uso conhecido; so voltam como estavam
ESTADO = 0x8080                                 # o proprio radio altera este bloco


PROPRIOS = set(AJUSTES) | {APRS}                # o radio reescreve parte destes blocos sozinho


def setor(end):
    """Blocos que o radio apaga juntos. Medido neste radio: gravar o primeiro bloco de cada 4 KB apaga os 4 KB;
    gravar qualquer outro bloco NAO apaga, e so pega onde a memoria esta em branco (FF)."""
    if end == APRS:
        return (APRS,)
    return tuple(a for a in sorted(TUDO) if a != APRS and a & 0xF000 == end & 0xF000)


def cabe_sem_apagar(velho, novo):
    return all(velho[i:i + 4] == novo[i:i + 4] or velho[i:i + 4] == b"\xff" * 4 for i in range(0, BLOCO, 4))


class Cancelado(Exception):
    pass


class Queda(Exception):
    """Falha passageira: reconectar resolve."""


def chave(send):
    if len(send) != 25 or send[:4] != b"SEND":
        raise ValueError("SEND inválido")
    c = send[4]
    if c not in (*range(0x10, 0x15), *range(0x20, 0x25)):
        raise ValueError("código SEND desconhecido")
    i = send[5 + 2 * (c & 15) + (c >= 0x20)]
    if i >= len(CHAVES):
        raise ValueError("índice SEND desconhecido")
    return CHAVES[i].encode()


def cifra(dados, k):
    s = bytearray(dados)
    for i, v in enumerate(dados):
        x = k[i % 4]
        if x != 32 and v not in (0, 255, x, x ^ 255):
            s[i] = v ^ x
    return bytes(s)


def cabeca(cmd_normal, cmd_aprs, end):
    return bytes([cmd_aprs, 0, 0, 128]) if end == APRS else bytes([cmd_normal, end >> 8, end & 255, 128])


def nome_do_radio(nome):
    n = (nome or "").lower()
    return any(p in n for p in ("walkie", "rt-950", "rt950", "radtel", "bj-9000", "bj9000"))


class Radio:
    """avisa(texto): log. mostra(texto, feito, total): progresso na tela."""

    def __init__(self, avisa, mostra):
        self.avisa, self.mostra = avisa, mostra
        self.parar = False
        self.endereco = None
        self.sinal = None
        self.nome = None
        self.fase = ""
        self.achados = {}
        self.critico = False      # um bloco esta no meio do envio
        self.aberto = False       # um setor foi apagado e ainda nao foi todo regravado
        self.incompleto = []
        self.ident = None         # resposta F do radio, repetida ao CPS

    def confere(self):
        if self.parar and not self.aberto:
            raise Cancelado()

    # ---------- achar ----------
    async def procura(self, tempo=12):
        """Busca o radio agora mesmo. Um anuncio recente evita conectar em registro velho do Windows."""
        achados, achou = {}, asyncio.Event()

        def visto(dev, adv):
            nome = adv.local_name or dev.name or ""
            serve = dev.address == self.endereco if self.endereco else nome_do_radio(nome)
            if serve or nome_do_radio(nome):
                achados[dev.address] = (adv.rssi, nome or "RT-950", dev)
            if serve:
                achou.set()

        async with BleakScanner(detection_callback=visto):
            fim = time.monotonic() + tempo
            while time.monotonic() < fim and not achou.is_set():
                self.confere()
                await asyncio.sleep(0.1)
            await asyncio.sleep(1.0)       # junta mais leituras de sinal
        self.achados = achados
        if self.endereco in achados:
            escolhido = self.endereco
        elif achados:
            escolhido = max(achados, key=lambda a: achados[a][0])
        else:
            return None
        self.sinal, self.nome, dev = achados[escolhido]
        self.endereco = escolhido
        return dev

    # ---------- uma conexao ----------
    async def sessao(self, trabalho, tentativa):
        self.fase = "procurando"
        self.mostra("Procurando o rádio…")
        dev = await self.procura()
        if dev is None:
            raise Queda("o rádio não apareceu na busca")
        self.mostra(f"Conectando ao rádio (sinal {self.sinal} dBm)…")
        self.fase = "conectando"
        caiu = asyncio.Event()
        fila = asyncio.Queue()
        ligado = False

        def chegou(_, dados):
            if ligado:
                fila.put_nowait(bytes(dados))

        # Alterna a lista de servicos nova e a guardada: cada uma falha em casos diferentes.
        async with BleakClient(dev, disconnected_callback=lambda _: caiu.set(), timeout=30,
                               winrt={"use_cached_services": tentativa % 2 == 1}) as cli:
            self.fase = "preparando"
            await asyncio.sleep(0.6)
            dados, libera = cli.services.get_characteristic(FFE1), cli.services.get_characteristic(FF31)
            if dados is None or libera is None:
                raise Queda("lista de serviços incompleta")
            await asyncio.wait_for(cli.start_notify(dados, chegou), 12)
            await asyncio.wait_for(cli.write_gatt_char(libera, LIBERA, response=True), 8)
            await asyncio.sleep(0.4)
            ligado = True
            sem_resposta = "write-without-response" in dados.properties
            ses = Sessao(self, cli, dados, fila, caiu, not sem_resposta)
            self.fase = "identificando"
            await ses.abre()
            self.fase = "trocando dados"
            await trabalho(ses)
            await ses.fecha()

    async def insiste(self, trabalho, avanco):
        """Repete sessoes ate o trabalho terminar. avanco() cresce a cada bloco pronto."""
        falhas = tentativa = 0
        while True:
            self.confere()
            antes = avanco()
            try:
                await self.sessao(trabalho, tentativa)
                return
            except (Cancelado, Erro):
                raise
            except Exception as e:      # Bluetooth do Windows lanca de tudo
                self.confere()
                if type(e).__name__ == "BleakBluetoothNotAvailableError" or "turned off" in str(e).lower():
                    raise Erro("O Bluetooth do computador está desligado ou indisponível. Ligue-o no Windows e tente de novo.") from e
                motivo = str(e) or ("tempo esgotado" if isinstance(e, TimeoutError) else type(e).__name__)
                falhas = 1 if avanco() > antes else falhas + 1
                tentativa += 1
                self.avisa(f"Conexão interrompida ({self.fase}): {motivo} (sinal {self.sinal} dBm). Tentativa {falhas}.")
                if falhas >= (15 if self.aberto else 6):
                    if "não apareceu" in motivo:
                        raise Erro("O rádio não apareceu na busca. Confira se ele está ligado, com o Bluetooth ativo, "
                                   "perto da antena e sem conexão com o celular.") from e
                    raise Erro(f"Não consegui manter a conexão com o rádio ({motivo}). Desligue e ligue o rádio, "
                               "encoste-o na antena do computador e tente de novo. O que já foi feito está guardado.") from e
                self.mostra(f"A conexão caiu. Reconectando ({falhas})…")
                espera = 60 if self.fase == "conectando" else 10 * min(falhas + 1, 5)
                for _ in range(espera):
                    self.confere()
                    await asyncio.sleep(0.1)

    # ---------- operacoes ----------
    async def le(self, enderecos, guarda, texto="Lendo o rádio"):
        falta = list(dict.fromkeys(enderecos))
        total = len(falta)

        async def trabalho(s):
            while falta:
                guarda(falta[0], await s.le(falta[0]))
                falta.pop(0)
                self.mostra(texto, total - len(falta), total)
        await self.insiste(trabalho, lambda: total - len(falta))

    async def grava(self, enderecos, monta, antes_de_gravar, feito):
        """monta(end, atual) -> bloco desejado.
        antes_de_gravar(originais, desejados): chamado com o setor inteiro antes de mexer nele.
        feito(end, bloco): chamado a cada bloco do setor relido e igual ao desejado.
        Devolve (recusados, desfeitos, conferido_depois, ajustados).
        ajustados: {end: (desejado, lido)} nos blocos de ajustes em que o radio manteve valores dele."""
        grupos = []
        for a in sorted(set(enderecos), key=lambda a: (a == APRS, 0xC000 <= a < 0xC100, a)):
            if setor(a) not in grupos:
                grupos.append(setor(a))
        total = sum(3 * len(g) for g in grupos)
        original, alvo, recusado, tocado = {}, {}, {}, set()
        prontos, passos, tentativas = [], [0], {}
        visto = {g: {} for g in grupos}      # leituras validas, guardadas entre conexoes
        voltas = dict.fromkeys(grupos, 0)
        inteiro, ajustados = set(), {}       # setores ja regravados por completo

        def anda(texto, n=1):
            passos[0] += n
            base = sum(3 * len(g) for g in prontos)
            self.mostra(texto, min(base + anda.no_setor, total), total)
            anda.no_setor += n
        anda.no_setor = 0

        async def trabalho(s):
            for g in grupos:
                if g in prontos:
                    continue
                while True:
                    atual = visto[g]
                    anda.no_setor = len(atual)
                    for a in g:
                        if a in atual:
                            continue
                        atual[a] = await s.le(a)
                        anda("Lendo o trecho que vai mudar" if g[0] not in original else "Conferindo a gravação")
                    if g[0] not in original:
                        prepara(g, dict(atual))
                    difere = [a for a in g if atual[a] != alvo[a] and a != ESTADO]
                    if not difere:
                        break
                    # Ajustes: depois de regravar tudo, diferenca que sobra e escolha do radio, nao falha.
                    if g in inteiro and all(a in PROPRIOS and not (atual[a] == b"\xff" * BLOCO != alvo[a]) for a in difere):
                        for a in difere:
                            ajustados[a] = (alvo[a], atual[a])
                            self.avisa(f"Ajuste 0x{a:05X}: o rádio manteve valores próprios em " + ", ".join(
                                f"{i:02X} (enviado {x:02x}, ficou {y:02x})" for i, (x, y) in enumerate(zip(alvo[a], atual[a])) if x != y))
                        break
                    voltas[g] += 1
                    if tentativas.get(g, 0) >= 4 or voltas[g] > 30:
                        recusado.update({a: atual[a] for a in difere})
                        break
                    if tentativas.get(g, 0) and not self.aberto:
                        self.avisa(f"Setor 0x{g[0]:05X}: {len(difere)} bloco(s) diferentes depois de gravar. Regravando.")
                        for a in difere[:2]:
                            self.avisa(f"  0x{a:04X} esperado {alvo[a].hex()}, lido {atual[a].hex()}")
                    # Atalho so na primeira vez: escreve onde ja esta em branco, sem apagar nada.
                    direto = tentativas.get(g, 0) < 2 and g[0] not in difere and all(cabe_sem_apagar(atual[a], alvo[a]) for a in difere)
                    # O setor pode ter sido apagado por uma tentativa anterior: basta completar o que falta.
                    completa = self.aberto and g[0] not in difere and all(atual[a] == b"\xff" * BLOCO for a in difere)
                    if direto or completa:
                        lista = difere
                    else:
                        lista = [g[0]] + [a for a in g[1:] if alvo[a] != b"\xff" * BLOCO]
                        self.aberto = True
                        inteiro.add(g)
                        atual.clear()                 # o apagamento invalida tudo o que foi lido
                    tentativas[g] = tentativas.get(g, 0) + (not completa)
                    for a in lista:
                        tocado.add(a)
                        atual.pop(a, None)
                        await s.grava(a, alvo[a])
                        anda("Gravando no rádio. Não o desligue")
                self.aberto = False
                for a in g:
                    if a not in recusado:
                        feito(a, atual[a])
                prontos.append(g)
                self.confere()
            # O programa da Radtel encerra logo apos uma gravacao, e nao apos uma leitura. Repetir um bloco
            # identico, que nao seja o primeiro do setor, nao apaga nem muda nada e deixa o fim igual ao dele.
            iguais = [a for a in sorted(tocado) if a not in recusado and a not in ajustados and a != ESTADO and a & 0xFFF and a != APRS]
            if iguais:
                s.repete = (iguais[-1], alvo[iguais[-1]])

        def prepara(g, atual):
            if g[0] == 0x7000:
                if any(atual[a] != b"\xff" * BLOCO for a in g if a >= 0x7C00) or not all(
                        legivel(atual[a][i:i + 32]) for a in g if 0x7800 <= a < 0x7C00 for i in range(0, 128, 32) if a + i < 0x7BC0):
                    raise Erro("As posições 897 a 990 deste rádio dividem a memória com dados desconhecidos. Gravação bloqueada.")
            novo = {a: atual[a] if a in NUNCA else monta(a, atual[a]) for a in g}
            if any(novo[a] != atual[a] for a in g):
                antes_de_gravar(atual, novo)
            original.update(atual)
            alvo.update(novo)

        try:
            await self.insiste(trabalho, lambda: passos[0])
        finally:
            self.incompleto = [g for g in grupos if g not in prontos] if self.aberto else []
            self.aberto = False

        # Segunda conferencia, com o radio ja fora do modo de programacao. Falhar aqui nao desfaz o que foi conferido.
        desfeito, olhar = {}, [a for a in sorted(tocado) if a not in recusado and a not in PROPRIOS][:12]
        if not olhar:
            return recusado, desfeito, True, ajustados

        async def confere(s):
            while olhar:
                self.mostra("Conferindo de novo")
                a = olhar[0]
                lido = await s.le(a)
                olhar.pop(0)
                if lido != alvo[a]:
                    desfeito[a] = lido
                    self.avisa(f"Bloco 0x{a:04X} mudou depois de gravado: enviado {alvo[a].hex()}, agora {lido.hex()}")
        for vez in range(3):
            self.mostra("Gravado. Esperando o rádio reiniciar para conferir de novo")
            for _ in range(120 if not vez else 50):
                self.confere()
                await asyncio.sleep(0.1)
            try:
                await self.sessao(confere, vez + 1)
                break
            except (Cancelado, Erro):
                raise
            except Exception as e:
                self.confere()
                self.avisa(f"Segunda conferência interrompida ({self.fase}): {e or type(e).__name__} (sinal {self.sinal} dBm)")
        return recusado, desfeito, not olhar, ajustados


class Sessao:
    def __init__(self, radio, cli, car, fila, caiu, com_resposta):
        self.r, self.cli, self.car, self.fila, self.caiu, self.com_resposta = radio, cli, car, fila, caiu, com_resposta
        self.k = chave(SEND)
        self.repete = None

    async def manda(self, quadro):
        for i in range(0, len(quadro), PEDACO):
            if self.caiu.is_set():
                raise Queda("o rádio desconectou")
            await asyncio.wait_for(self.cli.write_gatt_char(self.car, quadro[i:i + PEDACO], response=self.com_resposta), 10)
            await asyncio.sleep(PAUSA)

    async def recebe(self, n, prazo, pode_parar=True):
        buf, fim = b"", time.monotonic() + prazo
        while len(buf) < n:
            if pode_parar:
                self.r.confere()
            if self.caiu.is_set() and self.fila.empty():
                raise Queda("o rádio desconectou")
            if time.monotonic() > fim:
                raise Queda(f"o rádio parou de responder ({len(buf)} de {n} bytes)")
            try:
                parte = await asyncio.wait_for(self.fila.get(), 0.2)
            except asyncio.TimeoutError:
                continue
            if not buf and n > 1:
                parte = parte.lstrip(b"\x06")       # confirmacao atrasada
            buf += parte
        return buf

    async def limpa(self):
        await asyncio.sleep(0.4)
        while not self.fila.empty():
            self.fila.get_nowait()

    async def pede(self, quadro, n, prazo):
        while not self.fila.empty():
            self.fila.get_nowait()
        await self.manda(quadro)
        return await self.recebe(n, prazo)

    async def abre(self):
        for vez in (1, 2):
            try:
                if (await self.pede(b"PROGRAMBT9000U", 1, 3))[:1] != b"\x06":
                    raise Queda("resposta inesperada ao iniciar")
                ident = (await self.pede(b"F", 16, 3))[:16]
                modelo = (await self.pede(b"M", 12, 3))[:12].rstrip(b" \0")
                if modelo[:1] == b"R" and modelo != b"RT-950":
                    raise Erro(f"Este rádio se identifica como {modelo.decode('ascii', 'replace')}, não RT-950.")
                if modelo != b"RT-950":
                    raise Queda("identificação ilegível")
                if (await self.pede(SEND, 1, 3))[:1] != b"\x06":
                    raise Queda("resposta inesperada à chave")
                self.r.ident = ident
                return
            except Queda:
                if vez == 2 or self.caiu.is_set():
                    raise
                await self.limpa()

    async def le(self, end):
        pedido = cabeca(0x52, 0x54, end)
        for vez in (1, 2):
            try:
                resp = await self.pede(pedido, 132, 4)
                if len(resp) != 132 or resp[:4] != pedido:
                    raise Queda(f"resposta embaralhada em 0x{end:04X}")
                return cifra(resp[4:], self.k)
            except Queda as e:
                # Sem nenhum byte o enlace travou; so reconectar resolve.
                if vez == 2 or self.caiu.is_set() or "(0 de" in str(e):
                    raise
                await self.limpa()

    async def grava(self, end, bloco):
        self.r.confere()
        self.r.critico = True
        try:
            await self.manda(cabeca(0x57, 0x58, end) + cifra(bloco, self.k))
            if (await self.recebe(1, 30 if end == APRS else 10, pode_parar=False))[:1] != b"\x06":
                raise Queda(f"o rádio recusou o bloco 0x{end:04X}")
        finally:
            self.r.critico = False
        await asyncio.sleep(0.05)

    async def fecha(self):
        try:
            if self.repete:
                await self.grava(*self.repete)
            await self.manda(b"E")         # o radio nao responde
            await asyncio.sleep(1.0)
        except Exception:
            pass
