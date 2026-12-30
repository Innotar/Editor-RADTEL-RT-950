"""Formato das memorias do RT-950 e do CSV do CHIRP. Sem Bluetooth nem interface."""
import csv
import io
import re
import unicodedata
from decimal import Decimal, InvalidOperation

TOTAL, POR_ZONA = 990, 99
VAZIO = b"\xff" * 32                                # flash apagada
NOVO = b"\xff" * 8 + bytes(8) + b"\xff" * 16          # base de um canal criado aqui
CTCSS = ("67.0 69.3 71.9 74.4 77.0 79.7 82.5 85.4 88.5 91.5 94.8 97.4 100.0 103.5 107.2 110.9 114.8 118.8 123.0 "
         "127.3 131.8 136.5 141.3 146.2 151.4 156.7 159.8 162.2 165.5 167.9 171.3 173.8 177.3 179.9 183.5 186.2 "
         "189.9 192.8 196.6 199.5 203.5 206.5 210.7 218.1 225.7 229.1 233.6 241.8 250.3 254.1").split()
DCS = ("023 025 026 031 032 036 043 047 051 053 054 065 071 072 073 074 114 115 116 122 125 "
       "131 132 134 143 145 152 155 156 162 165 172 174 205 212 223 225 226 243 244 245 246 "
       "251 252 255 261 263 265 266 271 274 306 311 315 325 331 332 343 346 351 356 364 365 "
       "371 411 412 413 423 431 432 445 446 452 454 455 462 464 465 466 503 506 516 523 526 "
       "532 546 565 606 612 624 627 631 632 645 654 662 664 703 712 723 731 732 734 743 754").split()
MODOS = {"FM": 0, "NFM": 0x40, "AM": 1}
POTENCIAS = ("Alta", "Média", "Baixa")
CAB_CHIRP = ("Location,Name,Frequency,Duplex,Offset,Tone,rToneFreq,cToneFreq,DtcsCode,DtcsPolarity,RxDtcsCode,"
             "CrossMode,Mode,TStep,Skip,Power,Comment,URCALL,RPT1CALL,RPT2CALL,DVCODE").split(",")


class Erro(ValueError):
    """Mensagem pronta para mostrar ao usuario."""


# ---------- numeros ----------
def numero(texto, campo):
    try:
        v = Decimal(str(texto).strip().replace(",", "."))
    except InvalidOperation:
        raise Erro(f"{campo}: número inválido ({texto})") from None
    if not v.is_finite():
        raise Erro(f"{campo}: número inválido ({texto})")
    return v


def grava_freq(mhz, campo):
    if not 18 <= mhz < 1000:
        raise Erro(f"{campo}: {mhz} MHz está fora da faixa do rádio")
    unidades = mhz * 100000
    if unidades != int(unidades):
        raise Erro(f"{campo}: {mhz} MHz tem casas decimais demais")
    return bytes.fromhex(f"{int(unidades):08d}")[::-1]


def le_freq(raw):
    """Decimal em MHz; None se vazio; Erro se nao for BCD."""
    if raw in (b"\xff" * 4, bytes(4)):
        return None
    dig = raw[::-1].hex()
    if not dig.isdigit():
        raise Erro("frequência ilegível")
    return Decimal(dig) / 100000


def fmt(v):
    """Ponto decimal, 5 casas: 146.94000."""
    return "" if v is None else f"{v:.5f}"


def grava_tom(texto, campo):
    t = str(texto or "").strip().upper()
    if t in ("", "-", "—"):
        return bytes(2)
    m = re.fullmatch(r"D?(\d{3})([NIR])", t)
    if m:
        if m[1] not in DCS:
            raise Erro(f"{campo}: código DCS {m[1]} não existe no rádio")
        return (DCS.index(m[1]) + 1 + (0 if m[2] == "N" else 105)).to_bytes(2, "little")
    v = numero(t, campo) * 10
    if v != int(v) or not 600 <= v <= 2600:
        raise Erro(f"{campo}: use um subtom como 88.5 ou um DCS como D023N")
    return int(v).to_bytes(2, "little")


def le_tom(raw):
    v = int.from_bytes(raw, "little")
    if v in (0, 0xFFFF):
        return ""
    if v <= 210:
        return f"D{DCS[(v - 1) % 105]}{'N' if v <= 105 else 'I'}"
    return f"{v / 10:.1f}"


def limpa_nome(texto):
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return "".join(c for c in t if c.isprintable()).strip()[:12].strip()


def le_nome(raw):
    raw = raw.split(b"\xff")[0].split(b"\0")[0]
    return "".join(c if c.isprintable() else "?" for c in raw.decode("gb2312", "replace")).strip()


def grava_nome(texto):
    return limpa_nome(texto).encode("ascii").ljust(12, b"\xff")


# ---------- registro <-> campos da tela ----------
def vazio(rec):
    return rec[:4] in (b"\xff" * 4, bytes(4))


def limpo(rec):
    """Vazio de verdade. Um registro zerado conta como vazio na tela, mas ainda e sujeira no radio."""
    return rec[:4] == b"\xff" * 4


def legivel(rec):
    """O registro parece um canal (ou um canal vazio) do RT-950?"""
    try:
        if vazio(rec):
            return True
        le_freq(rec[4:8])
        return 18 <= le_freq(rec[:4]) < 1000 and rec[14] & 15 <= 2
    except Erro:
        return False


def campos(rec):
    if vazio(rec):
        return None
    if not legivel(rec):
        return {"erro": "registro ilegível: " + rec.hex()}
    rx, tx = le_freq(rec[:4]), le_freq(rec[4:8])
    d = {"nome": le_nome(rec[20:]), "rx": fmt(rx), "desvio": "", "offset": "",
         "tomtx": le_tom(rec[10:12]), "tomrx": le_tom(rec[8:10]),
         "modo": "AM" if rec[15] & 1 else "NFM" if rec[15] & 0x40 else "FM",
         "pot": POTENCIAS[rec[14] & 15], "scan": bool(rec[15] & 4), "tx": fmt(tx)}
    if tx is None:
        d["desvio"] = "off"
    elif abs(tx - rx) >= 70:
        d.update(desvio="split", offset=fmt(tx))
    elif tx != rx:
        d.update(desvio="+" if tx > rx else "-", offset=fmt(abs(tx - rx)))
    return d


def registro(d, base=None):
    """Campos da tela -> 32 bytes. Mantem do canal original o que a tela nao mostra."""
    if not str(d.get("rx") or "").strip():
        return VAZIO
    novo = base is None or vazio(base) or not legivel(base)
    rec = bytearray(NOVO if novo else base)
    rx = numero(d["rx"], "RX")
    desvio = d.get("desvio") or ""
    if desvio not in ("", "+", "-", "split", "off"):
        raise Erro(f"Desvio {desvio} não suportado")
    off = numero(d.get("offset") or 0, "Offset") if desvio in ("+", "-", "split") else Decimal(0)
    if desvio in ("+", "-") and off <= 0:
        raise Erro("Offset: informe o valor em MHz, por exemplo 0.6")
    tx = {"": rx, "+": rx + off, "-": rx - off, "split": off, "off": None}[desvio]
    modo = d.get("modo") or "FM"
    if modo not in MODOS:
        raise Erro(f"Modo {modo} não suportado")
    pot = d.get("pot") or "Alta"
    if pot not in POTENCIAS:
        raise Erro(f"Potência {pot} não reconhecida")
    rec[:4] = grava_freq(rx, "RX")
    rec[4:8] = b"\xff" * 4 if tx is None else grava_freq(tx, "TX")
    rec[8:10] = grava_tom(d.get("tomrx"), "Tom RX")
    rec[10:12] = grava_tom(d.get("tomtx"), "Tom TX")
    rec[14] = (rec[14] & 0xF0) | POTENCIAS.index(pot)
    flags = rec[15] & ~(0x41 | 4)
    if tx is None:
        flags &= ~2
    elif novo or le_freq(base[4:8]) is None:
        flags |= 2
    rec[15] = flags | MODOS[modo] | (4 if d.get("scan", True) else 0)
    if novo:
        rec[16:20] = b"\xff" * 4
    if novo or limpa_nome(d.get("nome")) != le_nome(rec[20:]):
        rec[20:] = grava_nome(d.get("nome"))
    return bytes(rec)


# ---------- CSV ----------
def abre_csv(dados):
    if len(dados) > 4_000_000:
        raise Erro("Arquivo grande demais para uma lista de canais.")
    if dados[:2] in (b"\xff\xfe", b"\xfe\xff"):
        texto = dados.decode("utf-16", "replace")
    else:
        try:
            texto = dados.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = dados.decode("cp1252", "replace")
    texto = texto.lstrip("\r\n")
    primeira = texto.split("\n", 1)[0]
    sep = max(",;\t", key=primeira.count)
    linhas = [r for r in csv.reader(io.StringIO(texto, newline=""), delimiter=sep) if any(c.strip() for c in r)]
    if linhas and len(linhas[0]) == 1 and linhas[0][0].count(",") > 3:   # Excel pos tudo em uma celula
        linhas = [next(csv.reader([r[0]])) for r in linhas]
    if len(linhas) < 2:
        raise Erro("O arquivo não tem canais.")
    cab = [c.strip() for c in linhas[0]]
    if not {"Location", "Frequency"} <= set(cab):
        raise Erro("Este não é um CSV do CHIRP: faltam as colunas Location e Frequency.")
    return [(n, dict(zip(cab, r + [""] * (len(cab) - len(r))))) for n, r in enumerate(linhas[1:], 2)]


def conserta_excel(itens):
    """Excel em portugues le 144.925000 como 144925000. So age se TODAS as linhas provarem isso."""
    junta = lambda t: t.replace(".", "") if t.count(".") > 1 else t.strip()
    freqs = [junta(d["Frequency"]) for _, d in itens]
    if not all(f.isdigit() and 18_000_000 <= int(f) < 1_000_000_000 for f in freqs):
        return False
    for _, d in itens:
        d["Frequency"] = str(Decimal(junta(d["Frequency"])) / 1_000_000)
        o = (d.get("Offset") or "0").replace(".", "").strip()
        if o.isdigit():
            d["Offset"] = str(Decimal(o) / 1_000_000)
        for k in ("rToneFreq", "cToneFreq"):
            t = (d.get(k) or "").strip()
            if t.isdigit() and int(t) >= 600:
                d[k] = str(Decimal(t) / 10)
    return True


def campos_chirp(d):
    g = lambda k, p="": (d.get(k) or "").strip() or p
    modo = g("Mode", "FM").upper()
    rx = numero(g("Frequency"), "Frequency")
    modo = {"AUTO": "AM" if 108 <= rx < 137 else "FM", "NAM": "AM"}.get(modo, modo)
    if modo not in MODOS:
        raise Erro(f"modo {modo} não existe no RT-950")
    pol = g("DtcsPolarity", "NN").upper()
    if not re.fullmatch("[NR]{2}", pol):
        raise Erro(f"polaridade DCS {pol} inválida")
    sub = lambda k: g(k, "88.5")
    dcs = lambda k, p: f"D{g(k, '023').zfill(3)}{p}"
    tipo = g("Tone").upper()
    if tipo == "":
        ttx = trx = ""
    elif tipo == "TONE":
        ttx, trx = sub("rToneFreq"), ""
    elif tipo == "TSQL":
        ttx = trx = sub("cToneFreq")
    elif tipo == "DTCS":
        ttx, trx = dcs("DtcsCode", pol[0]), dcs("DtcsCode", pol[1])
    elif tipo == "CROSS":
        a, seta, b = g("CrossMode").upper().partition("->")
        if not seta or {a, b} - {"", "TONE", "DTCS"}:
            raise Erro("CrossMode inválido")
        ttx = sub("rToneFreq") if a == "TONE" else dcs("DtcsCode", pol[0]) if a else ""
        trx = sub("cToneFreq") if b == "TONE" else dcs("RxDtcsCode", pol[1]) if b else ""
    else:
        raise Erro(f"tipo de tom {tipo} não existe no RT-950")
    p = g("Power", "High").upper()
    w = re.fullmatch(r"([\d.,]+) ?W", p)
    if w:
        w = numero(w[1], "Power")
        pot = "Alta" if w >= 4 else "Média" if w >= 2 else "Baixa"
    else:
        pot = {"H": "Alta", "M": "Média", "L": "Baixa"}.get(p[0])
        if not pot:
            raise Erro(f"potência {p} não reconhecida")
    desvio = g("Duplex").lower()
    off = numero(g("Offset", "0"), "Offset")
    if desvio in ("+", "-") and off == 0:
        desvio = ""
    return {"nome": g("Name"), "rx": rx, "desvio": desvio, "offset": off, "tomtx": ttx, "tomrx": trx,
            "modo": modo, "pot": pot, "scan": g("Skip").upper() != "S"}


def zona_canal(loc):
    """Location do CHIRP: 1 a 100 e a zona 1, 101 a 200 a zona 2... O radio tem 99 canais por zona,
    entao o centesimo (100, 200, 300...) nao tem lugar proprio."""
    return ((loc - 1) // 100 + 1, (loc - 1) % 100 + 1) if loc > 0 else (1, 100)


def location(pos):
    return (pos - 1) // POR_ZONA * 100 + (pos - 1) % POR_ZONA + 1


def importa_csv(dados, grupo=None, zona=None):
    """grupo: so as linhas de uma centena do arquivo (1 = Location 1 a 100). zona: poe tudo nesta zona.
    Sem zona, cada linha vai para a zona do seu Location. Devolve registros, avisos e {grupo: linhas}."""
    itens = [(n, d) for n, d in abre_csv(dados) if d["Frequency"].strip()]
    if not itens:
        raise Erro("O arquivo não tem canais com frequência.")
    avisos = []
    if conserta_excel(itens):
        avisos.append("O Excel tirou o ponto decimal deste arquivo. Os valores foram recuperados; confira.")
    lidos, grupos = [], {}
    for n, d in itens:
        try:
            g, c = zona_canal(int(d["Location"]))
        except ValueError:
            avisos.append(f"Linha {n} ignorada: Location inválido")
            continue
        grupos[g] = grupos.get(g, 0) + 1
        if grupo in (None, g):
            lidos.append((n, g, c, d))
    if not lidos:
        raise Erro("O arquivo não tem canais nessa faixa de Location.")
    # Varias centenas em uma zona so: nao da para manter o numero do canal, entao vao em sequencia.
    em_fila = zona and len({g for _, g, _, _ in lidos}) > 1
    if em_fila:
        lidos.sort(key=lambda x: (x[1], x[2]))
    saida, sobra = {}, []

    def poe(pos, n, d):
        nome = (d.get("Name") or "").strip()
        try:
            c = campos_chirp(d)
            saida[pos] = registro(c)
        except Erro as e:
            avisos.append(f"Linha {n} ({nome}) ignorada: {e}")
            return False
        if limpa_nome(nome) != nome:
            avisos.append(f"Linha {n}: nome “{nome}” ficou “{limpa_nome(nome)}”")
        if c["desvio"] in ("+", "-") and 144 <= c["rx"] < 148 and c["offset"] >= 2:
            avisos.append(f"Linha {n} ({nome}): confira o offset de {c['offset']} MHz")
        return True

    fila = 0
    for n, g, c, d in lidos:
        z = zona or g
        if not 1 <= z <= TOTAL // POR_ZONA:
            avisos.append(f"Linha {n} ignorada: Location {d['Location']} passa da zona 10")
        elif em_fila:
            if fila >= POR_ZONA:
                avisos.append(f"Linha {n} ignorada: a zona {z} já tem {POR_ZONA} canais")
            else:
                fila += poe((z - 1) * POR_ZONA + fila + 1, n, d)
        elif c > POR_ZONA:
            sobra.append((n, z, d))
        elif (z - 1) * POR_ZONA + c in saida:
            avisos.append(f"Linha {n} ignorada: Location {d['Location']} repetido")
        else:
            poe((z - 1) * POR_ZONA + c, n, d)
    for n, z, d in sobra:
        livre = next((p for p in range((z - 1) * POR_ZONA + 1, z * POR_ZONA + 1) if p not in saida), None)
        if livre is None:
            avisos.append(f"Linha {n} ignorada: a zona {z} já tem {POR_ZONA} canais")
        elif poe(livre, n, d):
            avisos.append(f"Location {d['Location']} ({d.get('Name') or d['Frequency']}): a zona {z} só vai até o canal {POR_ZONA}, "
                          f"então ficou no canal {(livre - 1) % POR_ZONA + 1}")
    if not saida:
        raise Erro("Nenhum canal pôde ser lido. " + "; ".join(avisos[:3]))
    return saida, avisos, dict(sorted(grupos.items()))


def exporta_csv(registros):
    f = io.StringIO(newline="")
    w = csv.writer(f)
    w.writerow(CAB_CHIRP)
    for pos, rec in sorted(registros.items()):
        c = campos(rec)
        if not c or "erro" in c:
            continue
        d = dict.fromkeys(CAB_CHIRP, "")
        d.update(Location=location(pos), Name=c["nome"], Frequency=f"{Decimal(c['rx']):.6f}", Duplex=c["desvio"],
                 Offset=f"{Decimal(c['offset'] or 0):.6f}", rToneFreq="88.5", cToneFreq="88.5", DtcsCode="023",
                 RxDtcsCode="023", CrossMode="Tone->Tone", TStep="5.00", Mode=c["modo"],
                 Skip="" if c["scan"] else "S", Power={"Alta": "High", "Média": "Medium", "Baixa": "Low"}[c["pot"]])
        tipo = lambda t: "" if not t else "DTCS" if t[0] == "D" else "Tone"
        a, b = c["tomtx"], c["tomrx"]
        pol = lambda t: "R" if t.endswith("I") else "N"
        d["DtcsPolarity"] = pol(a) + pol(b)
        if tipo(a) == "Tone": d["rToneFreq"] = a
        if tipo(b) == "Tone": d["cToneFreq"] = b
        if tipo(a) == "DTCS": d["DtcsCode"] = a[1:4]
        if tipo(b) == "DTCS": d["RxDtcsCode"] = b[1:4]
        if a and not b and tipo(a) == "Tone": d["Tone"] = "Tone"
        elif a and a == b and tipo(a) == "Tone": d["Tone"] = "TSQL"
        elif a and b and tipo(a) == tipo(b) == "DTCS" and a[1:4] == b[1:4]: d["Tone"] = "DTCS"
        elif a or b: d.update(Tone="Cross", CrossMode=f"{tipo(a)}->{tipo(b)}")
        w.writerow([d[k] for k in CAB_CHIRP])
    return f.getvalue()
