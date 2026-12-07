"""Links em objetos: só abre http(s) e arquivos/pastas que existem de verdade (nada de comando de shell)."""
import os
import re
import subprocess
import sys
import webbrowser

_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def normalize_link(text):
    """Devolve ("url", endereço) | ("path", caminho) | None se não for algo seguro de abrir."""
    s = (text or "").strip()
    if not s or any(c in s for c in "\r\n\t"):
        return None
    if re.match(r"^https?://\S+$", s, re.I):
        return ("url", s)
    if _SCHEME.match(s) and not re.match(r"^[a-zA-Z]:[\\/]", s):
        return None  # javascript:, file:, ssh: ... não abrimos
    path = os.path.expanduser(s)
    if os.path.exists(path):
        return ("path", os.path.abspath(path))
    if " " not in s and re.match(r"^(www\.)?[\w-]+(\.[\w-]+)+(/\S*)?$", s):
        return ("url", "https://" + s)  # "youtube.com/algo"
    return None


def open_link(text):
    """Abre o link. Devolve uma mensagem pra mostrar na barra."""
    kind = normalize_link(text)
    if kind is None:
        return "Link inválido (use http://... ou um arquivo/pasta que exista)"
    what, target = kind
    try:
        if what == "url":
            webbrowser.open(target)
        elif sys.platform.startswith("linux"):
            subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            os.startfile(target)  # type: ignore[attr-defined]
    except Exception as e:
        return f"Não consegui abrir: {e}"
    return f"Abrindo {target}"
