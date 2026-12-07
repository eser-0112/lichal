"""Rede: o mestre abre um servidor TCP, os jogadores entram com IP + código de 4 caracteres.
Só biblioteca padrão, e as mesmas mensagens servem em Linux, Windows e macOS.
Cada mensagem é um JSON com 4 bytes de tamanho na frente. Quem lê o socket são threads; elas só colocam as mensagens
numa fila e o programa principal consome com poll(), então nada da cena é mexido fora da thread principal."""
from __future__ import annotations

import hmac
import json
import queue
import random
import re
import socket
import struct
import subprocess
import sys
import threading
import time


CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem 0/O e 1/I pra não confundir
PORT = 47800
PORT_TRIES = 10            # se a porta estiver ocupada, tenta as seguintes
MAX_PLAYERS = 8
PROTO = 1
MAX_FRAME = 24 * 1024 * 1024
HELLO_TIMEOUT = 8.0
NAME_MAX = 20
BAN_AFTER, BAN_SECS = 5, 60.0   # 5 códigos errados seguidos bloqueiam aquele IP por 1 minuto


class NetError(Exception):
    pass


def make_code(rng=random):
    return "".join(rng.choice(CODE_ALPHABET) for _ in range(4))


def clean_name(name):
    name = re.sub(r"\s+", " ", "".join(c for c in str(name) if c.isprintable())).strip()
    return name[:NAME_MAX] or "Jogador"


def pack(msg):
    body = json.dumps(msg, separators=(",", ":")).encode("utf-8")
    return struct.pack(">I", len(body)) + body


def _recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(min(65536, n - len(buf)))
        if not chunk:
            raise ConnectionError("conexão fechada")
        buf += chunk
    return bytes(buf)


def read_msg(sock):
    (n,) = struct.unpack(">I", _recv_exact(sock, 4))
    if n > MAX_FRAME:
        raise ConnectionError("mensagem grande demais")
    msg = json.loads(_recv_exact(sock, n).decode("utf-8"))
    if not isinstance(msg, dict):
        raise ValueError("mensagem inválida")
    return msg


def split_address(text, default_port=PORT):
    """"192.168.0.5" ou "192.168.0.5:47801" -> (host, porta)."""
    text = text.strip()
    m = re.match(r"^(\[[0-9a-fA-F:]+\]|[^:]+):(\d{1,5})$", text)
    if m:
        return m.group(1).strip("[]"), int(m.group(2))
    return text, default_port


def local_addresses():
    """Endereços desta máquina que os outros jogadores podem usar: [(ip, descrição)]. Inclui VPNs (Tailscale, ZeroTier...)."""
    found = []

    def add(ip, label):
        if ip and not ip.startswith(("127.", "169.254.")) and all(ip != f[0] for f in found):
            found.append((ip, label))

    try:  # o IP da saída padrão (não manda nada pela rede)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        add(s.getsockname()[0], "rede local")
        s.close()
    except OSError:
        pass
    try:
        cmd = ["ip", "-4", "-o", "addr", "show"] if sys.platform.startswith("linux") else None
        if cmd:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout
            for line in out.splitlines():
                m = re.search(r"^\d+:\s+(\S+)\s+inet\s+(\d+\.\d+\.\d+\.\d+)", line)
                if m:
                    add(m.group(2), m.group(1))
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            add(ip, "")
    except OSError:
        pass
    vpn = [f for f in found if f[0].startswith("100.") or re.match(r"(tailscale|zt|radmin|wg|tun)", f[1] or "")]
    found = [(ip, ("VPN " + (lab or "")).strip() if (ip, lab) in vpn else lab) for ip, lab in found]
    return found


class Peer:
    """Uma conexão (do lado do mestre ou do jogador) com fila de envio própria, pra um cliente lento não travar o jogo."""

    def __init__(self, sock, addr=("", 0), pid=0):
        self.sock, self.addr, self.pid = sock, addr, pid
        self.name = ""
        self.locked = False
        self.ready = False
        self.alive = True
        self._q = queue.Queue(maxsize=512)
        threading.Thread(target=self._writer, daemon=True).start()

    def _writer(self):
        while True:
            frame = self._q.get()
            if frame is None or not self.alive:
                break
            try:
                self.sock.sendall(frame)
            except OSError:
                break
        self.close()

    def send(self, msg):
        self.send_frame(pack(msg))

    def send_frame(self, frame):
        if not self.alive:
            return
        try:
            self._q.put_nowait(frame)
        except queue.Full:
            self.close()

    def close(self):
        if not self.alive:
            return
        self.alive = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
        try:
            self._q.put_nowait(None)
        except queue.Full:
            pass


class Host:
    """Servidor do mestre. Eventos (poll): ("join", peer) | ("msg", peer, dict) | ("leave", peer)."""

    def __init__(self, code, port=PORT, max_players=MAX_PLAYERS):
        self.code = code.upper()
        self.port = port
        self.max_players = max_players
        self.events = queue.Queue()
        self.peers: dict[int, Peer] = {}
        self._lock = threading.Lock()
        self._next_id = 1
        self._fails: dict[str, list] = {}
        self._srv = None
        self.running = False

    def start(self):
        last = None
        for p in range(self.port, self.port + PORT_TRIES):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", p))
            except OSError as e:
                s.close()
                last = e
                continue
            s.listen(16)
            self._srv, self.port, self.running = s, p, True
            threading.Thread(target=self._accept, daemon=True).start()
            return p
        raise NetError(f"Não consegui abrir a porta {self.port}: {last}")

    def stop(self):
        self.running = False
        try:
            if self._srv:
                self._srv.close()
        except OSError:
            pass
        with self._lock:
            peers = list(self.peers.values())
        for p in peers:
            p.close()

    # --- thread de aceitar
    def _accept(self):
        while self.running:
            try:
                conn, addr = self._srv.accept()
            except OSError:
                break
            threading.Thread(target=self._serve, args=(conn, addr), daemon=True).start()

    def _banned(self, ip):
        rec = self._fails.get(ip)
        return bool(rec and rec[0] >= BAN_AFTER and time.time() < rec[1])

    def _fail(self, ip):
        rec = self._fails.setdefault(ip, [0, 0.0])
        if rec[1] and time.time() > rec[1]:
            rec[0] = 0
        rec[0] += 1
        rec[1] = time.time() + BAN_SECS

    def _deny(self, conn, why):
        try:
            conn.sendall(pack({"t": "deny", "why": why}))
        except OSError:
            pass
        try:
            conn.close()
        except OSError:
            pass

    def _serve(self, conn, addr):
        ip = addr[0]
        try:
            conn.settimeout(HELLO_TIMEOUT)
            if self._banned(ip):
                return self._deny(conn, "Muitas tentativas com código errado. Espere um minuto.")
            hello = read_msg(conn)
            if hello.get("t") != "hello" or hello.get("v") != PROTO:
                return self._deny(conn, "Versão do programa diferente da do mestre.")
            guess = str(hello.get("code", "")).upper().encode()
            if not hmac.compare_digest(guess, self.code.encode()):
                self._fail(ip)
                return self._deny(conn, "Código errado.")
            self._fails.pop(ip, None)
            with self._lock:
                if len(self.peers) >= self.max_players:
                    return self._deny(conn, f"Sala cheia ({self.max_players} jogadores).")
                pid = self._next_id
                self._next_id += 1
                peer = Peer(conn, addr, pid)
                peer.name = clean_name(hello.get("name", ""))
                self.peers[pid] = peer
            conn.settimeout(None)
        except (OSError, ValueError, ConnectionError):
            try:
                conn.close()
            except OSError:
                pass
            return
        self.events.put(("join", peer))
        try:
            while peer.alive and self.running:
                self.events.put(("msg", peer, read_msg(conn)))
        except (OSError, ValueError, ConnectionError):
            pass
        peer.close()
        with self._lock:
            self.peers.pop(peer.pid, None)
        self.events.put(("leave", peer))

    # --- thread principal
    def poll(self):
        out = []
        while True:
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                return out

    def players(self):
        with self._lock:
            return sorted(self.peers.values(), key=lambda p: p.pid)

    def broadcast(self, msg_or_frame):
        frame = msg_or_frame if isinstance(msg_or_frame, (bytes, bytearray)) else pack(msg_or_frame)
        for p in self.players():
            if p.ready:
                p.send_frame(frame)

    def kick(self, peer, why="O mestre removeu você da sala."):
        peer.send({"t": "bye", "why": why})
        threading.Timer(0.3, peer.close).start()


def sem_internet():
    """True se ESTE computador está sem rede: não há rota para fora (não envia nenhum pacote)."""
    for alvo in ("8.8.8.8", "1.1.1.1"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((alvo, 53))
            return False
        except OSError:
            continue
        finally:
            s.close()
    return True


def connect_hint(host, port, e):
    """Mensagem clara pro erro de conexão: sem internet, sem rota (VPN), porta fechada/firewall ou IP errado."""
    import errno
    code = getattr(e, "errno", None)
    if code != getattr(errno, "ECONNREFUSED", -1) and sem_internet() and not _local(host):
        return ("Sem conexão com a Internet: seu computador está sem rede. Conecte no Wi-Fi/cabo e tente de novo "
                "(a VPN ZeroTier também precisa de Internet).")
    if isinstance(e, socket.timeout) or code in (errno.ETIMEDOUT, getattr(errno, "WSAETIMEDOUT", -1)):
        why = ("Sem resposta do mestre: ou o firewall dele bloqueia a porta, ou a VPN (ZeroTier) não está ligada "
               "dos dois lados. Peça pra ele liberar a porta {p} no firewall.")
    elif code in (errno.EHOSTUNREACH, errno.ENETUNREACH, getattr(errno, "WSAEHOSTUNREACH", -1),
                  getattr(errno, "WSAENETUNREACH", -1)):
        why = "Sem rota até o mestre: a VPN (ZeroTier) está ligada nos dois lados? Teste um ping nele primeiro."
    elif code in (errno.ECONNREFUSED, getattr(errno, "WSAECONNREFUSED", -1)):
        why = "O computador do mestre respondeu, mas a sala não está aberta nessa porta. Confira o IP, a porta {p} e se ele abriu a sala."
    elif isinstance(e, socket.gaierror):
        why = "Endereço inválido. Use o IP do mestre (ex.: 10.70.45.134)."
    else:
        why = "Confira o IP, se o mestre abriu a sala e se a VPN está ligada."
    return f"Não consegui conectar em {host}:{port}. " + why.format(p=port)


def _local(host):
    """IP da própria máquina ou da rede local (funciona sem Internet)."""
    return host in ("localhost", "::1") or host.startswith(("127.", "192.168.", "10.0.", "172.16."))


class Client:
    """Conexão do jogador. connect() bloqueia (rode numa thread); depois poll() entrega ("msg", dict) / ("closed", motivo)."""

    def __init__(self):
        self.peer = None
        self.events = queue.Queue()
        self.welcome = None
        self.closed = False

    def connect(self, address, code, name, timeout=6.0):
        host, port = split_address(address)
        if not host:
            raise NetError("Digite o IP do mestre")
        try:
            sock = socket.create_connection((host, port), timeout=timeout)
        except (OSError, ValueError) as e:
            raise NetError(connect_hint(host, port, e))
        try:
            sock.sendall(pack({"t": "hello", "v": PROTO, "code": code.upper(), "name": clean_name(name)}))
            sock.settimeout(timeout + 4)
            reply = read_msg(sock)
        except (OSError, ValueError, ConnectionError) as e:
            sock.close()
            raise NetError(f"O mestre não respondeu direito ({e.__class__.__name__}).")
        if reply.get("t") == "deny":
            sock.close()
            raise NetError(str(reply.get("why", "Entrada recusada.")))
        if reply.get("t") != "welcome":
            sock.close()
            raise NetError("Resposta estranha do servidor.")
        sock.settimeout(None)
        self.peer = Peer(sock, (host, port))
        self.welcome = reply
        threading.Thread(target=self._read, daemon=True).start()
        return reply

    def _read(self):
        why = "O mestre fechou a sala."
        try:
            while self.peer.alive:
                msg = read_msg(self.peer.sock)
                if msg.get("t") == "bye":
                    why = str(msg.get("why", why))
                    break
                self.events.put(("msg", msg))
        except (OSError, ValueError, ConnectionError):
            if self.closed:
                return
            why = "A conexão com o mestre caiu."
        self.events.put(("closed", why))

    def send(self, msg):
        if self.peer is not None:
            self.peer.send(msg)

    def poll(self):
        out = []
        while True:
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                return out

    def close(self):
        self.closed = True
        if self.peer is not None:
            self.peer.close()
