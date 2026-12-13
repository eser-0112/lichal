"""Uma janela só: o segundo Tifão que o usuário abrir avisa o primeiro (que vem pra frente) e fecha.

A trava é uma porta TCP só do próprio computador (127.0.0.1): quem consegue abrir a porta é o primeiro.
Se o programa fechar ou cair, o sistema libera a porta sozinho (não sobra arquivo de trava).
Pra abrir duas janelas de propósito (testar mestre e jogador no mesmo PC): `python main.py --multi`
ou a variável de ambiente TIFAO_MULTI=1.
"""
from __future__ import annotations

import os
import socket
import sys

LOCK_PORT = int(os.environ.get("TIFAO_LOCK_PORT", "47790"))
MAGIC = b"tifao-focus"


class Guard:
    def __init__(self, sock):
        self.sock = sock

    def poll(self):
        """True se outra janela tentou abrir desde a última chamada (aí a gente se mostra)."""
        woke = False
        while True:
            try:
                conn, _ = self.sock.accept()
            except (BlockingIOError, InterruptedError):
                return woke
            except OSError:
                return woke
            try:
                conn.settimeout(0.2)
                if conn.recv(32).startswith(MAGIC):
                    woke = True
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def wanted_multi(argv=None, environ=None):
    argv = sys.argv if argv is None else argv
    environ = os.environ if environ is None else environ
    return "--multi" in argv or (environ.get("TIFAO_MULTI") or environ.get("LICHAL_MULTI") or "") not in ("", "0")


def acquire(port=None):
    """Guard se esta é a primeira janela; None se já existe outra aberta."""
    port = LOCK_PORT if port is None else port
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        s.listen(4)
        s.setblocking(False)
    except OSError:
        s.close()
        return None
    return Guard(s)


def wake_existing(port=None):
    """Pede pra janela que já está aberta aparecer. Devolve True se alguém respondeu."""
    port = LOCK_PORT if port is None else port
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0) as c:
            c.sendall(MAGIC)
        return True
    except OSError:
        return False
