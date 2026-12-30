"""Testes do formato dos canais e do CSV do CHIRP: python testes/testar_canais.py"""
import csv
import io
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "programa"))
import canais as c

dados = (RAIZ / "exemplos" / "lista_exemplo.csv").read_bytes()
linhas = {int(r["Location"]): r for r in csv.DictReader(io.StringIO(dados.decode()))}
regs, avisos, grupos = c.importa_csv(dados)

# Location 1-100 na zona 1, 101-200 na zona 2...
for loc, r in linhas.items():
    if loc % 100:
        pos = (loc - 1) // 100 * 99 + (loc - 1) % 100 + 1
        assert c.campos(regs[pos])["rx"] == f"{float(r['Frequency']):.5f}", loc
assert len(regs) == len(linhas) and len(avisos) == 2      # 300 e 500 nao tem canal proprio

# ida e volta
assert c.importa_csv(c.exporta_csv(regs).encode())[0] == regs
for r in regs.values():
    assert len(r) == 32 and c.registro(c.campos(r), r) == r
for t in list(c.CTCSS) + [f"D{x}{y}" for x in c.DCS for y in "NI"]:
    assert c.le_tom(c.grava_tom(t, "tom")) == t

# um grupo do arquivo em uma zona escolhida
so, _, _ = c.importa_csv(dados, 2, 7)
assert sorted(so) == list(range(6 * 99 + 1, 6 * 99 + 30))

# arquivo estragado pelo Excel em portugues (sem ponto decimal)
tab = list(csv.reader(io.StringIO(dados.decode())))
for r in tab[1:]:
    for i in (2, 4, 6, 7):
        r[i] = str(int(r[i].replace(".", "")))
s = io.StringIO()
csv.writer(s, delimiter=";").writerows(tab)
assert c.importa_csv(s.getvalue().encode())[0] == regs

# editar preserva o que a tela nao mostra (scramble, criptografia, PTT ID)
x = bytearray(regs[1]); x[13] = 1; x[14] |= 0x30; x[15] |= 0x28
d = c.campos(bytes(x)); d["nome"] = "OUTRO"
assert c.registro(d, bytes(x))[:20] == bytes(x[:20])
print("canais: tudo certo")
