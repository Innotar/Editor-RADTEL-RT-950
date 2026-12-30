"""Radio virtual em uma porta COM para o programa da Radtel. Nada aqui fala com o radio real."""
import time

import serial
from serial.tools import list_ports

from canais import Erro
from radio import APRS, chave, cifra

TAM = {0x50: 14, 0x46: 1, 0x4D: 1, 0x53: 25, 0x52: 4, 0x54: 4, 0x57: 132, 0x58: 132, 0x45: 1}
INICIO = {0x50: b"PROGRAM", 0x53: b"SEND"}
IDENT = bytes.fromhex("01360174040005200200026001033004")


def portas():
    return [{"nome": p.device, "desc": p.description or "", "virtual": "com0com" in f"{p.description} {p.hwid}".lower()}
            for p in sorted(list_ports.comports(), key=lambda p: (len(p.device), p.device))]


class RadioVirtual:
    def __init__(self, blocos, avisa, ident=None):
        self.ident = ident or IDENT
        self.blocos, self.avisa = dict(blocos), avisa
        self.escritos = {}
        self.buf = b""
        self.k = None
        self.lidos = 0

    def alimenta(self, dados):
        """Recebe bytes da COM e devolve as respostas. Byte estranho e descartado, nunca derruba a porta."""
        self.buf += dados
        i = self.buf.find(b"PROGRAMBT9000U")
        if i > 0:
            self.buf = self.buf[i:]            # nova sessao: esquece o comando pela metade
        saida = b""
        while self.buf:
            c = self.buf[0]
            if c not in TAM or not INICIO.get(c, b"")[:len(self.buf)] == self.buf[:len(INICIO.get(c, b""))]:
                self.buf = self.buf[1:]
                continue
            if len(self.buf) < TAM[c]:
                break
            q, self.buf = self.buf[:TAM[c]], self.buf[TAM[c]:]
            saida += self.responde(q)
        return saida

    def responde(self, q):
        c = q[0]
        if c == 0x50:
            self.k = None
            return b"\x06"
        if c == 0x46:
            return self.ident
        if c == 0x4D:
            return b"RT-950      "
        if c == 0x53:
            try:
                self.k = chave(q)
            except ValueError:
                return b""
            return b"\x06"
        if c == 0x45 or self.k is None:
            return b""
        end = APRS if c in (0x54, 0x58) else q[1] << 8 | q[2]
        if c in (0x57, 0x58):
            if q[3] != 128 or end % 128:
                return b""
            self.escritos[end] = self.blocos[end] = cifra(q[4:], self.k)
            return b"\x06"
        n = q[3]
        dados = b""
        for i in range(n):
            a = end + i
            b = self.blocos.get(end if end == APRS else a & ~127)
            if b is None:
                self.avisa(f"O programa da Radtel pediu um endereço desconhecido: 0x{end:04X}")
                return b""
            dados += b[i:i + 1] if end == APRS else b[a & 127:(a & 127) + 1]
        self.lidos += 1
        return q + cifra(dados, self.k)


def atende(porta, virtual, parar, mostra):
    """Atende a COM ate o CPS terminar de gravar ou o usuario parar. Devolve os blocos gravados pelo CPS."""
    try:
        com = serial.Serial(porta, 115200, timeout=0, write_timeout=1)
    except (serial.SerialException, OSError, ValueError) as e:
        raise Erro(f"Não consegui abrir a porta {porta}. Feche outros programas que a usam. ({e})") from e
    ultimo = time.monotonic()
    with com:
        com.reset_input_buffer()
        while not parar():
            dados = com.read(4096)
            if not dados:
                parado = time.monotonic() - ultimo
                if virtual.buf and parado > 0.8:
                    virtual.buf = b""                     # comando pela metade
                if virtual.escritos and parado > 4:
                    return virtual.escritos
                time.sleep(0.003)
                continue
            ultimo = time.monotonic()
            resp = virtual.alimenta(dados)
            try:
                for i in range(0, len(resp), 32):
                    com.write(resp[i:i + 32])
                    time.sleep(0.002)
            except serial.SerialTimeoutException:
                com.reset_output_buffer()
            mostra(f"O programa da Radtel gravou {len(virtual.escritos)} blocos nesta cópia" if virtual.escritos
                   else f"O programa da Radtel leu {virtual.lidos} blocos")
    return virtual.escritos
