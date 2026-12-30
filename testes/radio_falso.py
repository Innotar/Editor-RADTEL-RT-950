"""RT-950 de mentira no lugar do Bluetooth.

Imita a memoria flash (setores de 4 KB apagados pelo primeiro bloco) e as falhas vistas em um radio real:
travas, perdas, quedas, conexao recusada, bloco pela metade, confirmacao perdida e bytes que o radio altera.
"""
import asyncio
import random
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'programa'))
import canais
import radio as rd
class F:
    def __init__(s,seed=1,trava=0,perde=0,cai=0,noconn=0,semlista=0,rasga=0,semack=0,rssi=-70,lat=.0005,ausente=0,reinicia=0,desfaz=None,recusa=None):
        import time; s.agora=time.monotonic; s.ate=0; s.reinicia=reinicia; s.desfaz=desfaz; s.recusa=recusa; s.sujo=False; s.cat=0; s.volta={}; s.dono=False; s.ult=0; s.reinicios=0
        s.r=random.Random(seed); s.__dict__.update(trava=trava,perde=perde,cai=cai,noconn=noconn,semlista=semlista,rasga=rasga,semack=semack,rssi=rssi,lat=lat,ausente=ausente)
        s.mem=bytearray(b'\xff'*65536); s.aprs=bytes(range(128)); s.con=s.esc=s.lei=0; s.maior=0
        for p in range(990): s.mem[p*32:p*32+32]=canais.VAZIO if p%7 else b'\xff'*8+bytes(12)+b'\xff'*12
        for p in range(150): s.mem[p*32:p*32+32]=canais.registro(dict(nome=f'CH{p+1}',rx=f'{144+p*.0125:.4f}'))
        for a in range(0x8000,0xC000): s.mem[a]=(a*7)&255
        for z in range(10): s.mem[0xC000+z*16:0xC010+z*16]=f'ZONA {z+1}'.encode().ljust(16,b'\xff')
        for a in range(0xD000,0xD600): s.mem[a]=(a*3)&255
    def flash(s,a,v):
        if a%4096==0: s.mem[a:a+4096]=b'\xff'*4096; s.apagou=getattr(s,'apagou',0)+1
        for i in range(0,len(v),4):
            if s.mem[a+i:a+i+4]==b'\xff'*4: s.mem[a+i:a+i+4]=v[i:i+4]
f=None
class Dev: address='DC:04'; name='walkie-talkie'
class Scan:
    def __init__(s,detection_callback): s.cb=detection_callback
    async def __aenter__(s):
        if f.ausente: f.ausente-=1; return s
        asyncio.get_event_loop().call_later(.02,lambda:s.cb(Dev(),types.SimpleNamespace(local_name='walkie-talkie',rssi=f.rssi))); return s
    async def __aexit__(s,*a): pass
class Ch:
    def __init__(s,p): s.properties=p
class Cli:
    def __init__(s,dev,disconnected_callback,**k): s.cb=disconnected_callback; s.vivo=False
    async def __aenter__(s):
        f.con+=1
        if f.agora()<f.ate: f.cat+=1; raise OSError('[WinError -2147418113] Falha catastrófica')
        for a,v in f.volta.items(): f.mem[a:a+128]=v
        f.volta={}
        if f.noconn: f.noconn-=1; raise TimeoutError()
        s.vivo=True; s.b=bytearray(); s.k=None; s.mudo=False; t={rd.FFE1:Ch(['notify','write-without-response']),rd.FF31:Ch(['write'])}
        if f.semlista: f.semlista-=1; t={}
        s.services=types.SimpleNamespace(get_characteristic=t.get); return s
    async def __aexit__(s,*a):
        s.vivo=False
        if f.sujo and f.reinicia: f.ate=f.agora()+f.reinicia; f.sujo=False
    async def start_notify(s,c,cb): s.n=cb
    def morre(s): s.vivo=False; s.cb(s)
    def diz(s,d):
        async def go():
            for i in range(0,len(d),20):
                await asyncio.sleep(f.lat)
                if s.vivo and f.r.random()>=f.perde: s.n(0,bytearray(d[i:i+20]))
        s.t=asyncio.ensure_future(go())
    async def write_gatt_char(s,c,d,response):
        if not s.vivo: raise OSError('Unreachable')
        assert len(d)<=20; f.maior=max(f.maior,len(d))
        if response: s.n(0,b'!'); return
        if f.r.random()<f.cai: s.morre(); raise OSError('Unreachable')
        if s.mudo: return
        b=s.b; b+=d
        T={0x50:14,0x46:1,0x4d:1,0x53:25,0x52:4,0x54:4,0x57:132,0x58:132,0x45:1}
        while b:
            if b[0] not in T: del b[:1]; continue
            if len(b)<T[b[0]]: return
            q=bytes(b[:T[b[0]]]); del b[:len(q)]; x=q[0]
            if x==0x45 and f.ult==0x57: f.reinicios+=1
            f.ult=x
            if x==0x50: s.diz(b'\6')
            elif x==0x46: s.diz(bytes.fromhex('01360174040005200200026001033004'))
            elif x==0x4d: s.diz(b'RT-950      ')
            elif x==0x53: s.k=rd.chave(q); s.diz(b'\6')
            elif x in(0x52,0x54):
                f.lei+=1
                if f.trava and f.lei%f.trava==0: s.mudo=True; return
                a=q[1]<<8|q[2]; s.diz(q+rd.cifra(f.aprs if x==0x54 else bytes(f.mem[a:a+128]),s.k))
            elif x in(0x57,0x58):
                a=q[1]<<8|q[2]; v=rd.cifra(q[4:],s.k); f.esc+=1
                if x==0x58: f.aprs=(v[:0x4d]+bytes(4)+v[0x51:]) if f.dono else v
                elif f.rasga and a&0xFFF: f.rasga-=1; f.flash(a,v[:60]); s.morre(); return
                elif a==f.recusa: pass
                else:
                    if a==f.desfaz: f.volta[a]=bytes(f.mem[a:a+128])
                    f.flash(a,v)
                    if f.dono and a==0xB080: f.mem[0xB0A0]=1; f.mem[0xB0A1]=0x77
                f.sujo=True
                if f.semack: f.semack-=1; continue
                s.diz(b'\6')
def liga(rapido=True,**k):
    global f; f=F(**k); rd.BleakClient,rd.BleakScanner=Cli,Scan
    if rapido:
        real=asyncio.sleep
        async def curto(t,*a): await real(t if t<.004 else t/40)
        n=types.SimpleNamespace(**{x:getattr(asyncio,x) for x in dir(asyncio)}); n.sleep=curto
        async def wf(a,t): return await asyncio.wait_for(a,min(t,.05) if t==.2 else t)
        n.wait_for=wf; rd.asyncio=n
    return f
