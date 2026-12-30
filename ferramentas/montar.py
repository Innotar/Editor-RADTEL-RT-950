"""Monta o pacote do Windows: python ferramentas/montar.py

Baixa o Python embutido oficial e as bibliotecas, junta com a pasta "programa" e gera saida/Editor_RT-950_<versao>.zip.
Roda em qualquer sistema com Python 3.10+ e pip. Nao gera nenhum .exe proprio: antivirus costumam marcar
executaveis novos e sem assinatura como suspeitos.
"""
import hashlib
import io
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PYTHON = "3.12.10"
PYTHON_SHA256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
WINRT = "4!10.0.28000.3231"
# Listadas uma a uma: fora do Windows o pip nao resolveria as dependencias so do Windows.
BIBLIOTECAS = ["bleak==3.1.0", "pyserial==3.5", "typing-extensions==4.16.0", "winrt-runtime==4.2.1"] + [
    f"winrt-Windows.{n}=={WINRT}" for n in (
        "Devices.Bluetooth", "Devices.Bluetooth.Advertisement", "Devices.Bluetooth.GenericAttributeProfile",
        "Devices.Enumeration", "Devices.Radios", "Foundation", "Foundation.Collections", "Storage.Streams")]
PASTA = "Editor RT-950/"


def main():
    versao = re.search(r'^VERSAO = "(.+)"', (RAIZ / "programa" / "main.py").read_text("utf8"), re.M)[1]
    url = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
    print("Baixando", url)
    py = urllib.request.urlopen(url).read()
    if hashlib.sha256(py).hexdigest() != PYTHON_SHA256:
        raise SystemExit("O Python baixado não confere com o SHA-256 esperado.")
    destino = RAIZ / "saida" / f"Editor_RT-950_{versao}.zip"
    destino.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-deps", "--no-compile", "--target", tmp,
                        "--platform", "win_amd64", "--python-version", "3.12", "--only-binary", ":all:", *BIBLIOTECAS], check=True)
        for nome in ("Abrir Editor RT-950.bat", "LEIA-ME.txt"):
            z.write(RAIZ / "ferramentas" / nome, PASTA + nome)
        with zipfile.ZipFile(io.BytesIO(py)) as p:
            for i in p.namelist():
                if not i.endswith("._pth"):
                    z.writestr(PASTA + "python/" + i, p.read(i))
        z.writestr(PASTA + "python/python312._pth", "python312.zip\r\n.\r\nbibliotecas\r\n..\\programa\r\n")
        for a in sorted(Path(tmp).rglob("*")):
            r = a.relative_to(tmp)
            if a.is_file() and r.parts[0] != "bin" and "__pycache__" not in r.parts:
                z.write(a, f"{PASTA}python/bibliotecas/{r.as_posix()}")
        for a in sorted((RAIZ / "programa").iterdir()):
            if a.is_file():
                z.write(a, PASTA + "programa/" + a.name)
    print("Pronto:", destino, hashlib.sha256(destino.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
