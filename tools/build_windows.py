#!/usr/bin/env python3
"""Monta o pacote Windows (Lichal-windows.zip) a partir de qualquer sistema (Linux, macOS ou Windows).

O que entra no zip:
  Lichal.exe            lançador compilado com Zig (tools/launcher.c)
  python/            Python 3.12 para Windows (python-build-standalone) com as bibliotecas já instaladas
  app/               o programa (main.py, vtt/, tokens/, fonts/)
Quem recebe só descompacta e abre Lichal.exe: não precisa instalar Python.

Precisa de: pip install ziglang  (o Zig vem como pacote do pip) e acesso à internet.
Uso:  python3 tools/build_windows.py [pasta_de_saida]
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_TAG = "20261021"
PY_FILE = "cpython-3.12.15+20261021-x86_64-pc-windows-msvc-install_only.tar.gz"
PY_SHA256 = "be7f14464d1d66f84429ad27e01f6d1482963afff64a2fb5256b2a51c7b5d398"
PY_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/"
          f"{PY_TAG}/{PY_FILE.replace('+', '%2B')}")
PACKAGES = ["moderngl", "glfw", "numpy", "pillow", "pypdfium2"]
APP_ITEMS = ["main.py", "vtt", "tokens", "fonts", "README.md", "requirements.txt"]


def run(cmd, **kw):
    print("$", " ".join(str(c) for c in cmd))
    subprocess.run(cmd, check=True, **kw)


def download(url, dest, sha256):
    if os.path.exists(dest) and hashlib.sha256(open(dest, "rb").read()).hexdigest() == sha256:
        print("python já baixado:", dest)
        return
    print("baixando", url)
    urllib.request.urlretrieve(url, dest)
    got = hashlib.sha256(open(dest, "rb").read()).hexdigest()
    if got != sha256:
        os.remove(dest)
        sys.exit(f"SHA256 não confere ({got}); não vou usar esse arquivo")


def main():
    out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "dist"))
    work = os.path.join(out, "Lichal")
    cache = os.path.join(out, "cache")
    os.makedirs(cache, exist_ok=True)
    if os.path.exists(work):
        shutil.rmtree(work)
    os.makedirs(work)

    # 1) Python para Windows
    tgz = os.path.join(cache, PY_FILE)
    download(PY_URL, tgz, PY_SHA256)
    with tarfile.open(tgz) as t:
        t.extractall(work)  # cria work/python
    py_dir = os.path.join(work, "python")
    assert os.path.exists(os.path.join(py_dir, "pythonw.exe")), "pacote do Python veio diferente do esperado"

    # 2) bibliotecas já para Windows (rodas win_amd64, sem compilar nada)
    site = os.path.join(py_dir, "Lib", "site-packages")
    run([sys.executable, "-m", "pip", "install", "--no-input", "--disable-pip-version-check", "--target", site,
         "--platform", "win_amd64", "--python-version", "3.12", "--implementation", "cp", "--only-binary=:all:",
         *PACKAGES])

    # limpeza: símbolos de depuração e caches do Python do computador que está montando o pacote
    for base, dirs, files in os.walk(work):
        for d in list(dirs):
            if d == "__pycache__":
                shutil.rmtree(os.path.join(base, d))
                dirs.remove(d)
        for fn in files:
            if fn.endswith(".pdb"):
                os.remove(os.path.join(base, fn))

    # tira o que o programa não usa (testes, docs, cabeçalhos, instalador do pip) pra o zip ficar menor
    site_rel = os.path.join("Lib", "site-packages")
    trim = ["include", "libs", "Scripts", os.path.join("Lib", "test"), os.path.join("Lib", "idlelib"),
            os.path.join("Lib", "turtledemo"), os.path.join("Lib", "ensurepip"), os.path.join("tcl", "tk8.6", "demos"),
            os.path.join(site_rel, "pip"), os.path.join(site_rel, "numpy", "f2py"),
            os.path.join(site_rel, "numpy", "_pyinstaller"), os.path.join(site_rel, "numpy", "_core", "include"),
            os.path.join(site_rel, "numpy", "typing"), os.path.join("Lib", "lib2to3"),
            os.path.join("Lib", "pydoc_data"), os.path.join("Lib", "venv"), os.path.join("Lib", "sqlite3"),
            os.path.join(site_rel, "PIL", "_avif.cp312-win_amd64.pyd"),  # AVIF: não usamos; o Pillow ignora
            os.path.join("DLLs", "sqlite3.dll"), os.path.join("DLLs", "_sqlite3.pyd")]
    for rel in trim:
        target = os.path.join(py_dir, rel)
        if os.path.isdir(target):
            shutil.rmtree(target, ignore_errors=True)
        elif os.path.exists(target):
            os.remove(target)
    for base, dirs, files in os.walk(os.path.join(py_dir, site_rel)):
        for d in list(dirs):
            if d in ("tests", "test") and "numpy" in base or d == "tests" and "PIL" in base:
                shutil.rmtree(os.path.join(base, d))
                dirs.remove(d)

    # 3) o programa
    app = os.path.join(work, "app")
    os.makedirs(app)
    for item in APP_ITEMS:
        src = os.path.join(ROOT, item)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(app, item),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "rooms", "importados", "characters.json", "settings.json"))
        elif os.path.exists(src):
            shutil.copy2(src, app)

    # 4) lançador com Zig
    run([sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu", "-O2", "-municode",
         "-Wl,--subsystem,windows", os.path.join(ROOT, "tools", "launcher.c"), "-o", os.path.join(work, "Lichal.exe")])
    for junk in ("Lichal.pdb",):
        p = os.path.join(work, junk)
        if os.path.exists(p):
            os.remove(p)
    with open(os.path.join(work, "LEIA-ME.txt"), "w", encoding="utf-8") as f:
        f.write("Lichal para Windows\r\n\r\n"
                "1. Descompacte a pasta inteira (não rode de dentro do zip).\r\n"
                "2. Abra Lichal.exe.\r\n"
                "3. Se fechar com erro, o motivo fica em lichal.log (ao lado do Lichal.exe).\r\n\r\n"
                "As salas ficam em app\\rooms. Se aparecer erro de VCRUNTIME140.dll, instale o\r\n"
                "\"Microsoft Visual C++ Redistributable\" (x64) do site da Microsoft.\r\n"
                "Placa de vídeo precisa suportar OpenGL 3.3 (qualquer coisa dos últimos ~12 anos).\r\n")

    # 5) zip
    zpath = os.path.join(out, "Lichal-windows.zip")
    if os.path.exists(zpath):
        os.remove(zpath)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for base, dirs, files in os.walk(work):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in files:
                full = os.path.join(base, fn)
                z.write(full, os.path.join("Lichal", os.path.relpath(full, work)))
    print(f"\npronto: {zpath}  ({os.path.getsize(zpath) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
