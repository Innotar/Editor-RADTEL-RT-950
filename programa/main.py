"""Editor RT-950: servidor local, estado do programa e janela."""
import asyncio
import base64
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

import canais
import cps
import radio as rd
from canais import Erro, POR_ZONA, TOTAL, VAZIO

VERSAO = "1.4"
PORTA = 48950
AQUI = Path(__file__).resolve().parent


def documentos():
    if sys.platform == "win32":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(300)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Documents"


class Programa:
    def __init__(self, pasta=None):
        self.pasta = Path(pasta) if pasta else documentos() / "Editor RT-950"
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.trava = threading.RLock()
        self.mem = {}            # {endereco: bloco} como lido do radio
        self.vistos = set()      # posicoes que o usuario pediu para ler; o radio so entrega blocos de 4 canais
        self.nomes_vistos = set()
        self.novo = {}           # {posicao: registro} ainda nao gravado
        self.nomes = {}          # {zona: 16 bytes} ainda nao gravado
        self.extras = {}         # {endereco: bloco} de ajustes vindos do CPS
        self.versao = 1
        self.log = []
        self.tarefa = None       # nome da operacao em curso
        self.texto, self.feito, self.total = "", 0, 0
        self.aviso = None        # {tipo, titulo, linhas}
        self.radio = rd.Radio(self.anota, self.mostra)
        self.laco = self.asy = None
        self.inicio_parada = 0
        self.ping = time.monotonic()
        self.tchau = None
        self.pendente = self.pasta / "gravacao_interrompida.rt950"
        if self.pendente.is_file():
            try:
                self.assume(self.abre_blocos(self.pendente.read_bytes()))
                self.avisa("erro", "A última gravação foi interrompida no meio", ["Parte dos canais pode estar apagada no rádio.",
                           "Eles estão na lista: clique em Gravar no rádio para completar."])
            except Erro:
                pass
        try:
            self.radio.endereco = json.loads((self.pasta / "ajustes.json").read_text("utf8"))["radio"]
        except Exception:
            pass

    # ---------- registro de eventos ----------
    def anota(self, t):
        linha = f"{datetime.now():%Y-%m-%d %H:%M:%S} {t}"
        with self.trava:
            self.log = self.log[-400:] + [linha]
        try:
            with (self.pasta / "registro.txt").open("a", encoding="utf8") as f:
                f.write(linha + "\n")
        except OSError:
            pass

    def mostra(self, texto, feito=0, total=0):
        self.texto, self.feito, self.total = texto, feito, total

    # ---------- memoria ----------
    def base(self, pos):
        a = (pos - 1) * 32
        b = self.mem.get(a & ~127)
        return None if b is None else b[a % 128:a % 128 + 32]

    def atual(self, pos):
        return self.novo.get(pos, self.base(pos) if pos in self.vistos else None)

    def nome_zona(self, z, original=False):
        a = 0xC000 + (z - 1) * 16
        b = self.mem.get(a & ~127)
        cru = b[a % 128:a % 128 + 16] if b else None
        return cru if original else self.nomes.get(z, cru if z in self.nomes_vistos else None)

    def poe(self, pos, rec):
        if self.base(pos) is not None:
            self.vistos.add(pos)
        b = self.base(pos)
        if rec == b or (b is not None and canais.limpo(rec) and canais.limpo(b)):
            self.novo.pop(pos, None)
        else:
            self.novo[pos] = rec

    def assume(self, blocos):
        """O conteudo destes blocos no radio e incerto: tudo o que deveria estar la vira mudanca a gravar."""
        for a, b in blocos.items():
            self.mem.pop(a, None)
            if a in rd.CANAIS:
                for i in range(4):
                    if a // 32 + i + 1 <= TOTAL:
                        self.novo[a // 32 + i + 1] = b[i * 32:i * 32 + 32]
            elif a in rd.ZONAS:
                for i in range(8):
                    if (a - 0xC000) // 16 + i + 1 <= 10:
                        self.nomes[(a - 0xC000) // 16 + i + 1] = b[i * 16:i * 16 + 16]
            elif a not in rd.NUNCA and a != rd.ESTADO:
                self.extras[a] = b

    def linha(self, pos):
        r = self.atual(pos)
        c = canais.campos(r) if r else None
        return {"p": pos, "lido": pos in self.vistos, "mudou": pos in self.novo, "c": c}

    def zona(self, z):
        cru = self.nome_zona(z)
        return {"zona": z, "nome": canais.le_nome(cru[:12]) if cru else "", "mudou": z in self.nomes,
                "nomeLido": z in self.nomes_vistos,
                "linhas": [self.linha(p) for p in range((z - 1) * POR_ZONA + 1, z * POR_ZONA + 1)]}

    def resumo(self):
        with self.trava:
            zonas = []
            for z in range(1, 11):
                ps = range((z - 1) * POR_ZONA + 1, z * POR_ZONA + 1)
                cru = self.nome_zona(z)
                zonas.append({"nome": canais.le_nome(cru[:12]) if cru else "", "mudou": z in self.nomes or any(p in self.novo for p in ps), "lida": any(p in self.vistos for p in ps),
                              "n": sum(1 for p in ps if (r := self.atual(p)) and not canais.vazio(r))})
            apaga = sum(1 for r in self.novo.values() if canais.vazio(r))
            setores = {rd.setor(a) for a in self.enderecos()}
            return {"versao": self.versao, "tarefa": self.tarefa, "texto": self.texto, "feito": self.feito, "total": self.total,
                    "aviso": self.aviso, "sinal": self.radio.sinal, "radio": self.radio.nome, "zonas": zonas,
                    "canais": len(self.novo), "apaga": apaga, "nomes": len(self.nomes), "extras": len(self.extras),
                    "lidos": len(self.vistos), "blocos": sum(3 * len(g) for g in setores), "programa": VERSAO}

    @staticmethod
    def assunto(a):
        return "APRS" if a == rd.APRS else {8: "VFO", 9: "funções gerais", 0xA: "DTMF", 0xB: "rádio FM/AM", 0xD: "nomes do rádio FM/AM"}.get(a >> 12, f"0x{a:04X}")

    @staticmethod
    def descreve(rec):
        c = canais.campos(rec) if rec else None
        if not c:
            return "canal vazio"
        if "erro" in c:
            return c["erro"]
        return f"{c['nome'] or 'sem nome'} {c['rx']}" + (f" / TX {c['tx'] or 'nenhum'}" if c["desvio"] else "")

    def enderecos(self):
        return sorted({(p - 1) * 32 & ~127 for p in self.novo} | {0xC000 + (z - 1) * 16 & ~127 for z in self.nomes} | set(self.extras))

    # ---------- arquivos ----------
    def salva_blocos(self, prefixo, blocos, caminho=None):
        pasta = self.pasta / "Backups"
        pasta.mkdir(exist_ok=True)
        caminho = caminho or pasta / f"{prefixo}_{datetime.now():%Y-%m-%d_%H-%M-%S}.rt950"
        tmp = caminho.with_suffix(".tmp")
        with tmp.open("w", encoding="utf8") as f:
            json.dump({"programa": "Editor RT-950", "data": datetime.now().isoformat(timespec="seconds"),
                       "blocos": {f"{a:05X}": b.hex() for a, b in blocos.items()}}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, caminho)
        return caminho

    @staticmethod
    def abre_blocos(dados):
        try:
            d = json.loads(dados.decode("utf-8-sig"))
            if "segments" in d:        # backups do RT950 BLE Bridge
                blocos = {}
                for k, h in d["segments"].items():
                    ini, cru = rd.APRS if k == "T0000" else int(k, 16), bytes.fromhex(h)
                    if k == "T0000":
                        blocos[ini] = cru[:128]
                    else:
                        blocos.update({ini + i: cru[i:i + 128] for i in range(0, len(cru), 128)})
            else:
                blocos = {int(a, 16): bytes.fromhex(h) for a, h in d["blocos"].items()}
        except Exception:
            raise Erro("Este arquivo não é um backup do RT-950.") from None
        blocos = {a: b for a, b in blocos.items() if a in rd.TUDO}
        if not blocos or any(len(b) != 128 for b in blocos.values()):
            raise Erro("O backup está incompleto ou danificado.")
        return blocos

    # ---------- tarefas de fundo ----------
    def comeca(self, nome, corpo):
        with self.trava:
            if self.tarefa:
                raise Erro("Espere a operação atual terminar.")
            self.tarefa = nome
            self.aviso = None
            self.radio.parar = False
            self.inicio_parada = 0
            self.mostra("Começando…")

        def roda():
            async def tudo():
                self.asy = asyncio.ensure_future(corpo())
                while not (await asyncio.wait({self.asy}, timeout=0.25))[0]:
                    if self.inicio_parada and time.monotonic() - self.inicio_parada > 3 and not self.radio.critico:
                        self.asy.cancel()
                await self.asy
            try:
                asyncio.run(tudo())
            except (rd.Cancelado, asyncio.CancelledError):
                self.avisa("info", "Operação cancelada", [])
            except Erro as e:
                self.anota(f"ERRO {nome}: {e}")
                self.avisa("erro", str(e), [])
            except Exception as e:
                self.anota("ERRO inesperado: " + traceback.format_exc())
                self.avisa("erro", f"Erro inesperado: {e or type(e).__name__}", ["Os detalhes estão no registro."])
            finally:
                with self.trava:
                    self.tarefa = None
                    self.versao += 1
        threading.Thread(target=roda, daemon=True).start()

    def avisa(self, tipo, titulo, linhas):
        self.aviso = {"id": time.time_ns(), "tipo": tipo, "titulo": titulo, "linhas": linhas}

    def guarda_radio(self):
        try:
            (self.pasta / "ajustes.json").write_text(json.dumps({"radio": self.radio.endereco}), "utf8")
        except OSError:
            pass

    def guarda_bloco(self, a, b, zona=None, mostrar=True):
        """zona: mostra so os canais dela; os vizinhos que vieram no mesmo bloco ficam fora da tela."""
        with self.trava:
            self.mem[a] = b
            if mostrar and a in rd.CANAIS:
                self.vistos |= {p for p in range(a // 32 + 1, a // 32 + 5) if p <= TOTAL and zona in (None, (p - 1) // POR_ZONA + 1)}
            elif mostrar and a in rd.ZONAS:
                self.nomes_vistos |= {z for z in range((a - 0xC000) // 16 + 1, (a - 0xC000) // 16 + 9) if z <= 10 and zona in (None, z)}
            for p in [p for p in self.novo if (p - 1) * 32 & ~127 == a]:
                self.poe(p, self.novo[p])        # edicao que ja esta no radio deixa de ser mudanca
            for z in [z for z in self.nomes if 0xC000 + (z - 1) * 16 & ~127 == a]:
                self.nomes_vistos.add(z)
                if self.nomes[z][:12] == self.nome_zona(z, True)[:12]:
                    del self.nomes[z]
            if self.extras.get(a) == b:
                del self.extras[a]
            self.versao += 1

    def ler(self, zona):
        if zona and not 1 <= zona <= 10:
            raise Erro("Zona inválida")
        ends = rd.ZONAS + rd.CANAIS if not zona else (0xC000 + (zona - 1) * 16 & ~127,) + tuple(
            sorted({(p - 1) * 32 & ~127 for p in range((zona - 1) * 99 + 1, zona * 99 + 1)}))

        async def corpo():
            t = time.monotonic()
            self.anota(f"Leitura: {'rádio inteiro' if not zona else f'zona {zona}'}")
            await self.radio.le(ends, lambda a, b: self.guarda_bloco(a, b, zona or None), f"Lendo só a zona {zona}" if zona else "Lendo o rádio inteiro")
            self.guarda_radio()
            if not zona:
                self.salva_blocos("leitura", {a: self.mem[a] for a in ends})
            self.anota(f"Leitura concluída em {time.monotonic() - t:.0f} s, sinal {self.radio.sinal} dBm")
            self.avisa("ok", f"Zona {zona} lida" if zona else "Rádio lido por inteiro e guardado nos backups", [])
        self.comeca("ler", corpo)

    def gravar(self):
        with self.trava:
            novo, nomes, extras = dict(self.novo), dict(self.nomes), dict(self.extras)
            ends = self.enderecos()
        if not ends:
            raise Erro("Não há mudanças para gravar.")

        def monta(a, atual):
            b = bytearray(extras.get(a, atual))
            for p, r in novo.items():
                if (p - 1) * 32 & ~127 == a:
                    i = (p - 1) * 32 % 128
                    if not (canais.vazio(r) and canais.limpo(atual[i:i + 32])):
                        b[i:i + 32] = r
            for z, r in nomes.items():
                e = 0xC000 + (z - 1) * 16
                if e & ~127 == a:
                    b[e % 128:e % 128 + 12] = r[:12]
            return bytes(b)

        async def corpo():
            t = time.monotonic()
            self.anota(f"Gravação: {len(novo)} canais, {len(nomes)} nomes de zona, {len(extras)} blocos de ajustes")
            antigos, arq, alvos = {}, [None], {}

            def backup(originais, desejados):
                antigos.update(originais)
                arq[0] = self.salva_blocos("antes_de_gravar", antigos, arq[0])
                alvos.clear()
                alvos.update(desejados)
                self.salva_blocos("", desejados, self.pendente)      # se o programa morrer no meio, da para completar

            def feito(a, b):
                self.guarda_bloco(a, b, mostrar=False)
                alvos.pop(a, None)
                if not alvos:
                    self.pendente.unlink(missing_ok=True)
            for p, x in novo.items():
                self.anota(f"  zona {(p - 1) // 99 + 1} canal {(p - 1) % 99 + 1}: {self.descreve(x)}")
            try:
                recusado, desfeito, conferido, ajustados = await self.radio.grava(ends, monta, backup, feito)
                self.pendente.unlink(missing_ok=True)
            finally:
                if self.radio.incompleto and alvos:
                    with self.trava:
                        self.assume(alvos)
                        self.versao += 1
                    self.anota(f"INCOMPLETO: {len(alvos)} blocos a completar")
                else:
                    self.pendente.unlink(missing_ok=True)
                self.guarda_radio()
                if antigos:
                    self.anota(f"Conteúdo anterior guardado em {arq[0].name}")
            for a, b in {**recusado, **desfeito}.items():
                self.mem[a] = b
            for a in ajustados:                       # aceito pelo radio, com valores dele: nao fica pendente
                self.extras.pop(a, None)
            with self.trava:
                for a in desfeito:                   # volta a ser mudanca pendente
                    for p, x in novo.items():
                        if (p - 1) * 32 & ~127 == a:
                            self.poe(p, x)
                    for z, x in nomes.items():
                        if 0xC000 + (z - 1) * 16 & ~127 == a and x[:12] != self.nome_zona(z, True)[:12]:
                            self.nomes[z] = x
                    if a in extras:
                        self.extras[a] = extras[a]
                self.versao += 1
            self.anota(f"Gravação: {len(ends)} blocos em {time.monotonic() - t:.0f} s, {len(recusado)} recusados, {len(desfeito)} desfeitos, {len(ajustados)} ajustes com valores do rádio, "
                       f"segunda conferência {'feita' if conferido else 'não foi possível'}, sinal {self.radio.sinal} dBm")
            if recusado or desfeito:
                linhas = []
                for p, x in novo.items():
                    a = (p - 1) * 32 & ~127
                    if (a in recusado or a in desfeito) and self.base(p) != x:
                        linhas.append(f"Zona {(p - 1) // 99 + 1}, canal {(p - 1) % 99 + 1}: enviei {self.descreve(x)}; o rádio ficou com {self.descreve(self.base(p))}.")
                resto = len({(p - 1) * 32 & ~127 for p in novo} - set(recusado) - set(desfeito))
                for a in {**recusado, **desfeito}:
                    if a in extras:
                        linhas.append(f"Ajustes: {self.assunto(a)}.")
                    elif a in rd.ZONAS:
                        linhas.append("Nomes de zona.")
                self.avisa("erro", "O rádio " + ("não aceitou" if recusado else "desfez") + " parte da gravação",
                           linhas[:4] + (["Os demais canais foram gravados."] if resto else [])
                           + ["Coloque o rádio em outro canal, desligue-o e ligue-o, e grave de novo."])
                return
            partes = [f"canais: {len(novo)}" if novo else "", f"nomes de zona: {len(nomes)}" if nomes else "", "ajustes do rádio" if extras else ""]
            linhas = [", ".join(p for p in partes if p) + "."]
            if ajustados:
                linhas.append("O rádio manteve valores próprios em: " + ", ".join(sorted({self.assunto(a) for a in ajustados})) + ". Confira esses ajustes no menu dele.")
            if extras:
                linhas.append("Desligue e ligue o rádio para os ajustes valerem.")
            self.avisa("ok", "Gravado e conferido no rádio", linhas)
        self.comeca("gravar", corpo)

    def usar_cps(self, porta):
        async def corpo():
            falta = [a for a in rd.TUDO if a not in self.mem]
            if falta:
                await self.radio.le(falta, self.guarda_bloco, "Copiando o rádio para o programa da Radtel")
                self.guarda_radio()
                self.salva_blocos("completo", {a: self.mem[a] for a in rd.TUDO})
            with self.trava:
                self.vistos = set(range(1, TOTAL + 1))
                self.nomes_vistos = set(range(1, 11))
                copia = dict(self.mem)
                copia.update(self.extras)
                for p, r in self.novo.items():
                    a = (p - 1) * 32
                    b = bytearray(copia[a & ~127]); b[a % 128:a % 128 + 32] = r; copia[a & ~127] = bytes(b)
                for z, r in self.nomes.items():
                    a = 0xC000 + (z - 1) * 16
                    b = bytearray(copia[a & ~127]); b[a % 128:a % 128 + 12] = r[:12]; copia[a & ~127] = bytes(b)
            virt = cps.RadioVirtual(copia, self.anota, self.radio.ident)
            self.anota(f"Porta {porta} aberta para o programa da Radtel")
            self.mostra(f"Pronto em {porta}. No programa da Radtel, use a OUTRA porta do par e faça Read Data")
            escritos = await asyncio.to_thread(cps.atende, porta, virt, lambda: self.radio.parar, self.mostra)
            if not escritos:
                raise rd.Cancelado()
            self.recebe_cps(escritos)
        self.comeca("cps", corpo)

    def recebe_cps(self, escritos):
        antes = len(self.novo)
        ignorados = 0
        with self.trava:
            for a, b in escritos.items():
                if a in rd.CANAIS:
                    for i in range(4):
                        p = (a + i * 32) // 32 + 1
                        if p <= TOTAL:
                            r = b[i * 32:i * 32 + 32]
                            self.poe(p, VAZIO if canais.vazio(r) else r)
                elif a in rd.ZONAS:
                    for i in range(8):
                        z, r = (a - 0xC000) // 16 + i + 1, b[i * 16:i * 16 + 16]
                        if z <= 10:
                            self.nomes.pop(z, None)
                            if r[:12] != self.nome_zona(z, True)[:12]:
                                self.nomes[z] = r
                elif a in rd.NUNCA or a not in rd.TUDO:
                    ignorados += b != self.mem.get(a)
                elif a != rd.ESTADO:
                    self.extras.pop(a, None)
                    if b != self.mem.get(a):
                        self.extras[a] = b
            self.versao += 1
        self.anota(f"CPS gravou {len(escritos)} blocos: {len(self.novo)} canais, {len(self.nomes)} zonas, {len(self.extras)} ajustes diferentes, {ignorados} ignorados")
        self.avisa("ok", "Mudanças do programa da Radtel recebidas",
                   [f"{len(self.novo)} canais, {len(self.nomes)} nomes de zona e {len(self.extras)} blocos de ajustes a gravar.",
                    "O rádio ainda não mudou. Confira e clique em Gravar no rádio."])

    # ---------- comandos da tela ----------
    def comando(self, nome, d):
        if nome == "zona":
            with self.trava:
                return self.zona(int(d["zona"]))
        if nome == "ler":
            return self.ler(int(d.get("zona") or 0))
        if nome == "gravar":
            return self.gravar()
        if nome == "parar":
            self.radio.parar = True
            self.inicio_parada = self.inicio_parada or time.monotonic()
            return
        if nome == "portas":
            return cps.portas()
        if nome == "cps":
            if not d.get("porta"):
                raise Erro("Escolha a porta.")
            return self.usar_cps(d["porta"])
        if nome == "registro":
            return "\n".join(self.log)
        if nome == "pasta":
            if hasattr(os, "startfile"):
                os.startfile(self.pasta)
            return str(self.pasta)
        if nome == "exportar":
            with self.trava:
                regs = {p: r for p in range(1, TOTAL + 1) if (r := self.atual(p)) and not canais.vazio(r)}
            if not regs:
                raise Erro("Não há canais para salvar. Leia o rádio ou abra um CSV.")
            return canais.exporta_csv(regs)
        if nome == "esquecer":
            self.radio.endereco = self.radio.sinal = self.radio.nome = None
            self.guarda_radio()
            return
        if self.tarefa:
            raise Erro("Espere a operação atual terminar.")
        with self.trava:
            try:
                return self.edita(nome, d)
            finally:
                self.versao += 1

    def edita(self, nome, d):
        if nome == "canal":
            p = int(d["p"])
            if not 1 <= p <= TOTAL:
                raise Erro("Posição inválida")
            self.poe(p, canais.registro(d["c"], self.atual(p)))
            return self.linha(p)
        if nome in ("apagar", "desfazer"):
            for p in d["ps"]:
                if 1 <= int(p) <= TOTAL:
                    self.poe(int(p), VAZIO) if nome == "apagar" else self.novo.pop(int(p), None)
            return
        if nome == "apagar_zonas":
            zs = [int(z) for z in d["zonas"]]
            if not zs or any(not 1 <= z <= 10 for z in zs):
                raise Erro("Zona inválida")
            for z in zs:
                for p in range((z - 1) * POR_ZONA + 1, z * POR_ZONA + 1):
                    self.poe(p, VAZIO)
            return
        if nome == "inserir":
            p = int(d["p"])
            if not 1 <= p <= TOTAL:
                raise Erro("Posição inválida")
            fim = ((p - 1) // POR_ZONA + 1) * POR_ZONA
            livre = None
            for q in range(p, fim + 1):
                if self.atual(q) is None:
                    raise Erro("Leia esta zona do rádio antes de inserir uma linha, para não cobrir canais que ainda não aparecem aqui.")
                if canais.vazio(self.atual(q)):
                    livre = q
                    break
            if livre == p:
                raise Erro("Esta linha já está vazia. Preencha-a diretamente.")
            if livre is None:
                raise Erro("Não há linha livre abaixo nesta zona. Apague um canal para abrir espaço.")
            for q in range(livre, p, -1):
                self.poe(q, self.atual(q - 1))
            self.poe(p, VAZIO)
            return {"p": p, "movidos": livre - p}
        if nome == "desfazer_tudo":
            self.novo.clear(); self.nomes.clear(); self.extras.clear()
            return
        if nome == "nome_zona":
            z = int(d["zona"])
            if not 1 <= z <= 10:
                raise Erro("Zona inválida")
            cru = self.nome_zona(z, True)
            r = canais.grava_nome(d["nome"]) + (cru[12:] if cru else b"\xff" * 4)
            if cru and canais.le_nome(cru[:12]) == canais.limpa_nome(d["nome"]):
                self.nomes.pop(z, None)
            else:
                self.nomes[z] = r
            return
        if nome in ("ver_csv", "importar"):
            grupo, zona = (int(d.get(k) or 0) or None for k in ("grupo", "zona"))
            if zona and not 1 <= zona <= 10:
                raise Erro("Zona inválida")
            regs, avisos, grupos = canais.importa_csv(base64.b64decode(d["dados"]), grupo, zona)
            receber = sorted(p for p, r in regs.items() if 108 <= canais.le_freq(r[:4]) < 137 and canais.le_freq(r[4:8]) is not None)
            por_zona = {}
            for p in sorted(regs):
                por_zona.setdefault((p - 1) // POR_ZONA + 1, []).append(p)
            if nome == "ver_csv":
                return {"n": len(regs), "avisos": avisos, "grupos": grupos, "aviacao": len(receber),
                        "zonas": [{"z": z, "n": len(ps), "de": (ps[0] - 1) % POR_ZONA + 1, "ate": (ps[-1] - 1) % POR_ZONA + 1} for z, ps in por_zona.items()]}
            if d.get("so_rx"):
                for p in receber:
                    regs[p] = canais.registro({**canais.campos(regs[p]), "desvio": "off", "offset": ""})
            if d.get("apagar"):          # so nas zonas que recebem canais
                for z in por_zona:
                    for p in range((z - 1) * POR_ZONA + 1, z * POR_ZONA + 1):
                        if p not in regs:
                            self.poe(p, VAZIO)
            for p, r in regs.items():
                self.poe(p, r)
            self.anota(f"CSV importado: {len(regs)} canais em " + ", ".join(f"zona {z} ({len(ps)})" for z, ps in por_zona.items()) + f"; {len(avisos)} avisos")
            return {"n": len(regs), "primeira": (min(regs) - 1) // 99 + 1}
        if nome == "backup":
            blocos = self.abre_blocos(base64.b64decode(d["dados"]))
            n = 0
            for a, b in blocos.items():
                if a in rd.CANAIS:
                    for i in range(4):
                        p = a // 32 + i + 1
                        if p <= TOTAL and canais.legivel(b[i * 32:i * 32 + 32]):
                            self.poe(p, b[i * 32:i * 32 + 32]); n += 1
                elif a in rd.ZONAS:
                    for i in range(8):
                        z = (a - 0xC000) // 16 + i + 1
                        if z <= 10:
                            self.nomes.pop(z, None)
                            if self.nome_zona(z, True) != b[i * 16:i * 16 + 16]:
                                self.nomes[z] = b[i * 16:i * 16 + 16]
            if not n:
                raise Erro("O backup não tem canais.")
            self.anota(f"Backup aberto: {n} posições")
            return {"n": n}
        raise Erro("Comando desconhecido")


class Tela(BaseHTTPRequestHandler):
    prog = None
    chave = secrets.token_urlsafe(24)
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def manda(self, codigo, corpo, tipo="application/json"):
        if not isinstance(corpo, bytes):
            corpo = json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(corpo)

    def local(self):
        return self.headers.get("Host", "") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.local():
            return self.manda(403, b"")
        if self.path == "/quem":
            return self.manda(200, {"editor": "RT-950"})
        if self.path != "/":
            return self.manda(404, b"")
        self.prog.ping, self.prog.tchau = time.monotonic(), None
        pagina = (AQUI / "tela.html").read_text("utf8").replace("__CHAVE__", self.chave).replace("__TONS__", json.dumps([canais.CTCSS, canais.DCS]))
        self.manda(200, pagina.encode(), "text/html")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 8_000_000:
            self.close_connection = True
            return self.manda(413, {"erro": "Arquivo grande demais."})
        corpo = self.rfile.read(n)
        if self.path == "/tchau" and self.local() and corpo.decode("utf8", "ignore") == self.chave:
            self.prog.tchau = time.monotonic()
            return self.manda(200, {})
        if not self.local() or not secrets.compare_digest(self.headers.get("X-Chave", ""), self.chave):
            return self.manda(403, {"erro": "Feche esta janela e abra o programa de novo."})
        self.prog.ping, self.prog.tchau = time.monotonic(), None
        try:
            d = json.loads(corpo or b"{}")
            r = self.prog.resumo() if self.path == "/estado" else self.prog.comando(self.path[1:], d)
            self.manda(200, {"r": r})
        except Erro as e:
            self.manda(400, {"erro": str(e)})
        except Exception as e:
            self.prog.anota("ERRO na tela: " + traceback.format_exc())
            self.manda(500, {"erro": f"Erro inesperado: {e or type(e).__name__}"})


class Servidor(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


def abre_janela(url):
    if sys.platform == "win32":
        for v in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
            for exe in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                p = Path(os.environ.get(v, "C:\\")) / exe
                if p.is_file():
                    subprocess.Popen([str(p), f"--app={url}", "--window-size=1240,820"])
                    return
    webbrowser.open(url)


def main():
    for porta in range(PORTA, PORTA + 10):
        url = f"http://127.0.0.1:{porta}/"
        try:
            servidor = Servidor(("127.0.0.1", porta), Tela)
            break
        except OSError:
            try:
                if json.load(urlopen(url + "quem", timeout=1)).get("editor") == "RT-950":
                    return abre_janela(url)       # ja esta aberto
            except Exception:
                continue
    else:
        raise RuntimeError("Nenhuma porta local livre.")
    Tela.prog = prog = Programa()
    prog.anota(f"Editor RT-950 {VERSAO} aberto")
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    if "--sem-janela" not in sys.argv:
        abre_janela(url)
    # Fecha sozinho quando a janela some, mas nunca no meio de uma operacao.
    while True:
        time.sleep(1)
        agora = time.monotonic()
        if not prog.tarefa and (agora - prog.ping > 180 or prog.tchau and agora - prog.tchau > 6):
            return


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        texto = traceback.format_exc()
        try:
            (documentos() / "Editor RT-950 erro.txt").write_text(texto, "utf8")
        except OSError:
            pass
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"O programa não conseguiu abrir.\n\n{e}", "Editor RT-950", 0x10)
        sys.exit(1)
