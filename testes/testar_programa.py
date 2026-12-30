"""Testes de ponta a ponta com o radio falso. Rodar no Linux ou macOS: python testes/testar_programa.py"""
import base64
import json
import os
import select
import tempfile
import time
import tty
from pathlib import Path

import radio_falso as falso
import main as M, canais, radio as rd, cps
from radio_falso import *
def P(**k):
    fk=liga(**k); p=M.Programa(tempfile.mkdtemp()); return fk,p
def espera(p,t=120):
    fim=time.time()+t
    while p.tarefa and time.time()<fim: time.sleep(.01)
    assert not p.tarefa; return p.aviso
def ok(p): a=espera(p); assert a['tipo']=='ok',(a,p.log[-6:]); return a
def teste(n,g):
    t=time.time(); r=g(); print(f'{n:44} OK {r or ""} [{time.time()-t:.0f}s]',flush=True)
UV=base64.b64encode((Path(__file__).resolve().parent.parent/'exemplos'/'lista_exemplo.csv').read_bytes()).decode()
def ler(**k):
    fk,p=P(**k); p.comando('ler',{}); ok(p); assert all(p.mem[a]==bytes(fk.mem[a:a+128]) for a in rd.CANAIS+rd.ZONAS); return f'{fk.con} conexões'
def csvw(semler=True,apagar=False,**k):
    fk,p=P(**k); antes=bytes(fk.mem)
    if not semler: p.comando('ler',{}); ok(p)
    p.comando('importar',dict(dados=UV,so_rx=True,apagar=apagar)); esp={q:p.novo.get(q) or p.base(q) for q in range(1,991)}
    p.comando('gravar',{}); a=ok(p); e=bytearray(antes)
    for q,r in esp.items():
        if r and not(canais.vazio(r) and canais.limpo(antes[q*32-32:q*32])): e[q*32-32:q*32]=r
    assert e==fk.mem; assert not p.novo; return f'{fk.esc} envios, {fk.con} conexões'
teste('ler inteiro',ler); teste('ler com travas a cada 60 blocos ',lambda:ler(trava=60)); teste('não conecta 3x, some 1x, lista vazia 1x',lambda:ler(noconn=3,ausente=1,semlista=1))
teste('perdas de 0,3%',lambda:ler(perde=.003)); 
teste('CSV direto, sem ler antes',csvw); teste('CSV após ler',lambda:csvw(False)); teste('CSV apagando o resto',lambda:csvw(apagar=True))
teste('gravar com travas a cada 25',lambda:csvw(trava=25)); teste('gravar: blocos pela metade + sem ACK',lambda:csvw(rasga=3,semack=1)); teste('gravar com quedas 1%',lambda:csvw(cai=.01,seed=5))
def nao():
    fk,p=P(noconn=99); p.comando('importar',dict(dados=UV)); n=len(p.novo); p.comando('gravar',{}); a=espera(p); assert a['tipo']=='erro' and len(p.novo)==n; return a['titulo'][:60]
teste('nunca conecta: erro claro, mudanças mantidas',nao)
def canc():
    fk,p=P(); p.comando('ler',{}); time.sleep(.6); p.comando('parar',{}); a=espera(p); assert 'cancel' in a['titulo']; return
teste('cancelar',canc)
def rest():
    fk,p=P(); antes=bytes(fk.mem); p.comando('importar',dict(dados=UV)); p.comando('nome_zona',dict(zona=2,nome='Talkabout')); p.comando('gravar',{}); ok(p); assert antes!=fk.mem and fk.mem[0xC010:0xC020]==b'Talkabout'+b'\xff'*7
    b=[x for x in (p.pasta/'Backups').iterdir()][0]; p.comando('backup',dict(dados=base64.b64encode(b.read_bytes()).decode())); p.comando('gravar',{}); ok(p); assert antes==fk.mem
teste('restaurar backup volta byte a byte',rest)
def velho():
    fk,p=P(); L={"0000":(0,256),"C000":(0xc000,2),"8000":(0x8000,1),"9000":(0x9000,1),"A000":(0xa000,3),"B000":(0xb000,2),"D000":(0xd000,6)}
    seg={k:bytes(fk.mem[a:a+n*256]).hex() for k,(a,n) in L.items()}; seg["T0000"]=(fk.aprs*2).hex()
    return p.comando('backup',dict(dados=base64.b64encode(json.dumps(dict(segments=seg)).encode()).decode()))
teste('abre backup do programa antigo',velho)
def antigofw():
    fk,p=P(); fk.mem[0x7800:0x7880]=bytes(range(1,129)); fk.mem[0x7C00]=5; p.comando('canal',dict(p=961,c=dict(rx='145.5'))); p.comando('gravar',{}); a=espera(p); assert a['tipo']=='erro' and fk.esc==0; return a['titulo'][:50]
teste('área que não é canal fica protegida',antigofw)
def cpst():
    fk,p=P(); M_,S=os.openpty(); tty.setraw(M_); tty.setraw(S); nome=os.ttyname(S)
    p.comando('canal',dict(p=5,c=dict(rx='146.52',nome='PENDENTE'))); p.comando('cps',dict(porta=nome))
    fim=time.time()+60
    while 'Pronto' not in p.texto and time.time()<fim: time.sleep(.02)
    time.sleep(.3)
    def rx(n):
        b=b''; f_=time.time()+3
        while len(b)<n and time.time()<f_:
            if select.select([M_],[],[],.1)[0]: b+=os.read(M_,n-len(b))
        assert len(b)==n,(n,b); return b
    os.write(M_,b'\0AT\r\nP\1R\0'); time.sleep(.2)
    s=b'SEND'+bytes([0x24,10,17,7,4,2,4,0,10,3,4]+[0]*10); k=rd.chave(s)
    os.write(M_,b'PROGRAMBT9000U'); assert rx(1)==b'\6'; os.write(M_,b'F'); rx(16); os.write(M_,b'M'); rx(12); os.write(M_,s); assert rx(1)==b'\6'
    im={}
    for a in rd.TUDO: q=rd.cabeca(0x52,0x54,a); os.write(M_,q); r=rx(132); assert r[:4]==q; im[a]=bytearray(rd.cifra(r[4:],k))
    im[0][:32]=canais.registro(dict(rx='147',nome='DO CPS')); im[0x9000][0]^=3; im[0xC000][:12]=b'NOVA'.ljust(12,b'\xff'); im[0x7C00][5]=1; im[rd.APRS][3]=1
    for a in rd.TUDO: os.write(M_,rd.cabeca(0x57,0x58,a)+rd.cifra(bytes(im[a]),k)); assert rx(1)==b'\6'
    os.write(M_,b'E'); assert fk.esc==0; ok(p); assert set(p.novo)=={1,5} and set(p.extras)=={0x9000,rd.APRS} and set(p.nomes)=={1},(set(p.novo),p.extras.keys(),p.nomes)
    p.comando('gravar',{}); ok(p)
    assert fk.mem[:128]==im[0] and fk.mem[0x9000:0x9080]==im[0x9000] and fk.aprs==im[rd.APRS] and fk.mem[0x7C05]==255; return 'canais, zona, ajustes e APRS'
teste('programa da Radtel pela COM',cpst)
def some():
    fk,p=P(ausente=99); rd.Radio.procura.__defaults__=(.3,); p.comando('ler',{}); a=espera(p); assert a['tipo']=='erro'; return a['titulo'][:45]
teste('rádio desligado',some)

def reini():
    fk,p=P(reinicia=.12); p.comando('importar',dict(dados=UV)); p.comando('gravar',{}); ok(p); assert fk.cat==0,fk.cat; return f'{fk.con} conexões, {fk.cat} falhas catastróficas'
teste('rádio reinicia após gravar ',reini)
def cena(k=None,**x):
    fk,p=P(**x); 
    for q in range(480,560): fk.mem[q*32:q*32+32]=canais.registro(dict(rx=f'{156+q*.01-4.8:.3f}',nome=f'N{q+1}'))
    p.comando('ler',{}); ok(p); return fk,p,bytes(fk.mem)
def confere(p,fk,antes,muda):
    e=bytearray(antes)
    for q,x in muda.items(): e[q*32-32:q*32]=x
    d=[a for a in range(0,0x7c00,32) if e[a:a+32]!=fk.mem[a:a+32] and not (canais.limpo(bytes(e[a:a+32])) and canais.limpo(bytes(fk.mem[a:a+32])))]; assert not d,(len(d),d[:4]); assert e[0x8000:]==fk.mem[0x8000:]; assert not p.novo and not p.pendente.exists()
def edita28(**x):
    fk,p,a=cena(**x); r=canais.registro(dict(rx='157.4',nome='CANAL 28')); p.comando('canal',dict(p=523,c=dict(rx='157.4',nome='CANAL 28'))); n=p.novo[523]; p.comando('gravar',{}); ok(p); confere(p,fk,a,{523:n}); return f'{fk.esc} envios, {fk.con} conexões'
teste('corrigir canal 28 sem perder vizinhos',edita28); teste('  com travas a cada 20 comandos',lambda:edita28(trava=20)); teste('  com quedas e blocos cortados',lambda:edita28(cai=.008,rasga=2,seed=3,reinicia=.1))
def apaga28():
    fk,p,a=cena(); p.comando('apagar',dict(ps=[523])); p.comando('gravar',{}); ok(p); confere(p,fk,a,{523:canais.VAZIO})
teste('apagar canal 28',apaga28)
def primeiro():
    fk,p,a=cena(); p.comando('canal',dict(p=129,c=dict(rx='146.89',nome='TESTE18'))); n=p.novo[129]; p.comando('gravar',{}); ok(p); confere(p,fk,a,{129:n})
teste('gravar canal 129 (o que apagou os 57)',primeiro)
def branco():
    fk,p,a=cena(); p.comando('canal',dict(p=700,c=dict(rx='146.89',nome='NOVO'))); n=p.novo[700]; p.comando('gravar',{}); ok(p); confere(p,fk,a,{700:n}); return f'{fk.esc} envio(s), setores apagados: {getattr(fk,"apagou",0)}'
teste('canal novo em área em branco',branco)
def zona():
    fk,p,a=cena(); p.comando('apagar_zonas',dict(zonas=[6])); p.comando('gravar',{}); ok(p); confere(p,fk,a,{q:canais.VAZIO for q in range(496,595) if not canais.limpo(a[q*32-32:q*32])})
teste('apagar zona 6',zona)
def tudo(ler=True):
    fk,p,a=cena(); 
    if not ler: p.mem.clear()
    p.comando('apagar_zonas',dict(zonas=list(range(1,11)))); p.comando('gravar',{}); ok(p); assert all(canais.limpo(bytes(fk.mem[q*32:q*32+32])) for q in range(990)) and fk.mem[0x8000:]==a[0x8000:]; return f'{fk.esc} envios'
teste('apagar todos os canais',tudo); teste('apagar todos sem ter lido',lambda:tudo(False))
def ins():
    fk,p,a=cena(); v=[p.atual(q) for q in range(496,595)]; x=p.comando('inserir',dict(p=500)); d=[p.atual(q) for q in range(496,595)]; assert d[:4]==v[:4] and canais.vazio(d[4]) and d[5:66]==v[4:65] and x['movidos']==61,x
    p.comando('canal',dict(p=500,c=dict(rx='145.5',nome='INSERIDO'))); m=dict(p.novo); p.comando('gravar',{}); ok(p); confere(p,fk,a,m)
    fk,p=P()
    try: p.comando('inserir',dict(p=5)); assert 0
    except canais.Erro as e: return str(e)[:40]
teste('inserir linha acima',ins)
def morre():
    """a conexao some de vez com o setor apagado; reabre o programa e completa"""
    fk,p,a=cena(); p.comando('canal',dict(p=523,c=dict(rx='157.4',nome='CANAL 28'))); n=p.novo[523]; o=Cli.write_gatt_char; k=[0]
    async def w(s,c,d,response):
        if d[:1]==b'W': k[0]+=1
        if k[0]>5: s.morre(); fk.noconn=99; raise OSError('sumiu')
        return await o(s,c,d,response)
    Cli.write_gatt_char=w; p.comando('gravar',{}); av=espera(p); Cli.write_gatt_char=o; assert av['tipo']=='erro' and p.pendente.exists() and len(p.novo)==128,(av,len(p.novo))
    fk.noconn=0; q=M.Programa(p.pasta); assert q.aviso['tipo']=='erro' and len(q.novo)==128; q.comando('gravar',{}); ok(q); confere(q,fk,a,{523:n}); return 'completou depois de reabrir'
teste('Bluetooth some com o setor apagado',morre)
def recusa():
    fk,p,a=cena(recusa=0x4100); p.comando('canal',dict(p=523,c=dict(rx='157.4',nome='CANAL 28'))); p.comando('gravar',{}); v=espera(p); assert v['tipo']=='erro'; return v['linhas'][0][:80]
teste('rádio recusa mesmo assim: avisa',recusa)
def rep(dono,ch=True):
    fk,p,a=cena(); fk.dono=dono; b=bytearray(fk.mem[0xB080:0xB100]); b[0x20]=0; b[0x21]=5; b[0x40]^=9; ap=bytearray(fk.aprs); ap[0x4d:0x51]=b'ABCD'; ap[2]^=7
    p.mem.update({x:(fk.aprs if x==rd.APRS else bytes(fk.mem[x:x+128])) for x in rd.TUDO}); p.extras={0xB080:bytes(b),rd.APRS:bytes(ap)}
    n=None
    if ch: p.comando('canal',dict(p=700,c=dict(rx='145.5',nome='NOVO'))); n=p.novo[700]
    p.comando('gravar',{}); v=ok(p); assert not p.extras and not p.novo and fk.mem[0xB080+0x40]==b[0x40] and fk.aprs[2]==ap[2]
    if ch: assert bytes(fk.mem[699*32:700*32])==n
    assert fk.mem[:0x7c00]==(a[:699*32]+(n or a[699*32:700*32])+a[700*32:0x7c00]); print('    ',v['linhas'],'| envios',fk.esc,'| reinícios',fk.reinicios); print('    ',*[l[20:170] for l in p.log if 'próprios' in l],sep='\n      ')
teste('ajustes que o rádio altera + canal novo',lambda:rep(True)); teste('ajustes sem alteração',lambda:rep(False,False))
def fim():
    fk,p,a=cena(); p.comando('canal',dict(p=523,c=dict(rx='157.4',nome='CANAL 28'))); n=p.novo[523]; p.comando('gravar',{}); ok(p); confere(p,fk,a,{523:n}); return f'reinícios pedidos: {fk.reinicios}'
teste('canal: encerra como o CPS',fim)
