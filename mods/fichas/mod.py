"""Mod Fichas.

- Importa o PDF da sua ficha e mostra como imagem (só lê: o PDF original nunca é alterado). Zoom, mover, páginas.
- "Descrição da alteração da ficha": escreva ou solte um .txt na janela; fica salvo junto da ficha.
- Fichas em branco que vêm no próprio mod (pasta modelos/): o botão abre o PDF no seu leitor pra preencher e salvar.
  No mod.json cada sistema tem "file" (arquivo dentro do mod), ou "url", ou "search" (abre uma busca na web).
- É pessoal: fica em mods_data/fichas/, não vai pra sala, não liga em token.
- Precisa do pypdfium2 pra ler PDF (uv run ... --with pypdfium2, ou pip install pypdfium2).
"""
import json
import os
import re
import shutil
import urllib.parse

import glfw

MAX_PAGES = 12
MAX_ITEMS = 60
NOTES_MAX = 4000
SCALE = 2.0
SYSTEM_HINTS = (
    ("Ordem Paranormal", ("ordem", "paranormal", " op ", "op-", "op_", "op ")),
    ("Tormenta20", ("tormenta", "t20")),
    ("D&D 5.5", ("5.5", "5,5", "2024", "5_5")),
    ("D&D 5E", ("d&d", "dnd", "5e", "dungeons")),
)


def guess_system(filename):
    n = " " + os.path.splitext(os.path.basename(filename))[0].lower() + " "
    n = n.replace("_", " ")
    for name, keys in SYSTEM_HINTS:
        if any(k in n for k in keys):
            return name
    return "Outro"


class Library:
    """Fichas importadas: mods_data/fichas/library.json + imagens das páginas em fichas/<id>/pN.png."""

    def __init__(self, folder):
        self.dir = folder
        self.items = []
        self.load()

    @property
    def path(self):
        return os.path.join(self.dir, "library.json")

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.items = [i for i in data.get("items", []) if isinstance(i, dict) and i.get("pages")][:MAX_ITEMS]
        except (OSError, ValueError):
            self.items = []

    def save(self):
        try:
            os.makedirs(self.dir, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"items": self.items}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def new_id(self):
        used = {i.get("id") for i in self.items}
        n = 1
        while f"f{n}" in used:
            n += 1
        return f"f{n}"


class Window:
    modal = False

    def __init__(self, api):
        self.api = api
        self.open = False
        self.lib = Library(api.data_dir)
        self.cur = 0
        self.page = 0
        self.zoom = 1.0
        self.cx, self.cy = 0.5, 0.5
        self.focus = None            # "notes" quando escrevendo a descrição
        self.msg = ""

    # ------------------------------------------------------------ estado
    def toggle(self):
        self.open = not self.open
        self.modal = self.open
        self.focus = None

    def wants_keys(self):
        return self.open and self.focus is not None

    def item(self):
        if 0 <= self.cur < len(self.lib.items):
            return self.lib.items[self.cur]
        return None

    def select(self, i):
        self._commit()
        self.cur = max(0, min(i, len(self.lib.items) - 1))
        self.page, self.zoom, self.cx, self.cy, self.focus = 0, 1.0, 0.5, 0.5, None

    # ------------------------------------------------------------ importar
    def import_path(self, path):
        """Lê o PDF (sem alterá-lo) e guarda uma imagem de cada página. False se não deu."""
        path = str(path)
        if not path.lower().endswith(".pdf") or not os.path.isfile(path) or len(self.lib.items) >= MAX_ITEMS:
            return False
        try:
            import pypdfium2 as pdfium
        except ImportError:
            self.api.say("Falta o pypdfium2 (veja o README do mod Fichas)", 6.0)
            return False
        fid = self.lib.new_id()
        out_dir = os.path.join(self.lib.dir, fid)
        pages = []
        try:
            os.makedirs(out_dir, exist_ok=True)
            pdf = pdfium.PdfDocument(path)
            for n in range(min(len(pdf), MAX_PAGES)):
                img = pdf[n].render(scale=SCALE).to_pil().convert("RGB")
                p = os.path.join(out_dir, f"p{n + 1}.png")
                img.save(p)
                pages.append(p)
            pdf.close()
        except Exception as e:
            shutil.rmtree(out_dir, ignore_errors=True)
            self.api.say(f"Não consegui ler o PDF: {e.__class__.__name__}", 5.0)
            return False
        if not pages:
            shutil.rmtree(out_dir, ignore_errors=True)
            return False
        name = os.path.splitext(os.path.basename(path))[0][:40]
        self.lib.items.append({"id": fid, "name": name, "system": guess_system(path), "pages": pages,
                               "notes": "", "src": path})
        self.lib.save()
        self.cur, self.page, self.zoom, self.cx, self.cy = len(self.lib.items) - 1, 0, 1.0, 0.5, 0.5
        self._big()
        return True

    def _big(self):
        it = self.item()
        try:
            if it is not None:
                self.api.images().big.update(it["pages"])
        except Exception:
            pass

    def delete_current(self):
        it = self.item()
        if it is None:
            return
        shutil.rmtree(os.path.join(self.lib.dir, str(it.get("id", ""))), ignore_errors=True)
        del self.lib.items[self.cur]
        self.cur = max(0, min(self.cur, len(self.lib.items) - 1))
        self.page, self.focus = 0, None
        self.lib.save()

    # ------------------------------------------------------------ fichas em branco
    def open_web(self, system):
        """Abre a ficha em branco do sistema: arquivo do mod ("file"), endereço ("url") ou busca ("search")."""
        f, url, search = system.get("file"), system.get("url"), system.get("search")
        if f:
            root = os.path.realpath(self.api.folder)
            target = os.path.realpath(os.path.join(root, f))
            if not target.startswith(root + os.sep) or not os.path.isfile(target):
                self.api.say("Arquivo da ficha não encontrado no mod", 4.0)
                return
            self.api.say(self.api.open_link(target), 3.0)
        elif url:
            self.api.say(self.api.open_link(url), 3.0)
        elif search:
            self.api.say(self.api.open_link("https://www.google.com/search?q=" + urllib.parse.quote_plus(search)), 3.0)

    # ------------------------------------------------------------ entrada
    def _commit(self):
        if self.focus == "notes":
            self.lib.save()

    def on_char(self, ch):
        it = self.item()
        if it is not None and self.focus == "notes" and ch.isprintable() and len(it["notes"]) < NOTES_MAX:
            it["notes"] += ch

    def on_key(self, key, mods, win):
        it = self.item()
        if key == glfw.KEY_ESCAPE:
            if self.focus is not None:
                self._commit()
                self.focus = None
            else:
                self.toggle()
            return
        if it is None or self.focus != "notes":
            return
        if key == glfw.KEY_BACKSPACE:
            it["notes"] = it["notes"][:-1]
        elif key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER) and len(it["notes"]) < NOTES_MAX:
            it["notes"] += "\n"
        elif key == glfw.KEY_V and mods & glfw.MOD_CONTROL:
            try:
                clip = glfw.get_clipboard_string(win) or b""
                clip = clip.decode("utf-8", "ignore") if isinstance(clip, bytes) else str(clip)
            except Exception:
                clip = ""
            it["notes"] = (it["notes"] + "".join(c for c in clip if c.isprintable() or c == "\n"))[:NOTES_MAX]
        self.lib.save()

    def on_drop(self, paths):
        for p in paths or []:
            p = str(p)
            if p.lower().endswith(".pdf"):
                self.import_path(p)
            elif p.lower().endswith(".txt") and self.item() is not None:
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        text = f.read(NOTES_MAX)
                except OSError:
                    continue
                it = self.item()
                it["notes"] = (it["notes"] + ("\n" if it["notes"] else "") + text.strip())[:NOTES_MAX]
                self.lib.save()
        return True

    def on_scroll(self, dy, ctrl):
        self.zoom = min(8.0, max(1.0, self.zoom * (1.15 if dy > 0 else 1 / 1.15)))
        return True

    def pan(self, dx, dy):
        step = 0.2 / self.zoom
        self.cx = min(1.0, max(0.0, self.cx + dx * step))
        self.cy = min(1.0, max(0.0, self.cy + dy * step))

    def go_page(self, d):
        it = self.item()
        if it is not None:
            self.page = max(0, min(len(it["pages"]) - 1, self.page + d))
            self.cx, self.cy = 0.5, 0.5

    def zoom_by(self, f):
        self.zoom = min(8.0, max(1.0, self.zoom * f))

    # ------------------------------------------------------------ desenho
    @staticmethod
    def _wrap(ui, text, width):
        lines = []
        for para in text.split("\n"):
            cur = ""
            for word in para.split(" "):
                t = (cur + " " + word).strip()
                if ui.text_width(t) <= width or not cur:
                    cur = t
                else:
                    lines.append(cur)
                    cur = word
            lines.append(cur)
        return lines

    def draw(self, ui, W, H):
        c = self.api.colors
        pw, ph = min(W - 40, 1280), min(H - 40, 820)
        x, y = (W - pw) / 2, (H - ph) / 2
        ui.panel(x, y, pw, ph)
        ui.rect(x, y, pw, 3, c.ACCENT)
        ui.text(x + 16, y + 12, "FICHAS", c.TEXT)
        ui.button("fi:close", x + pw - 90, y + 8, 76, 26, "Fechar", center=True, on_click=self.toggle)
        # coluna da esquerda: lista + importar + em branco
        lw = 250
        gx, gy = x + 14, y + 46
        ui.button("fi:import", gx, gy, lw, 28, "Importar PDF...", center=True, active=True,
                  on_click=lambda: self.api.pick_file("Escolha o PDF da ficha", "pdf", self.import_path))
        gy += 34
        ui.text(gx, gy, "Solte um PDF aqui também", c.DIM)
        gy += 24
        rows = max(1, int((ph - 330) // 30))
        top = max(0, min(self.cur - rows + 1, len(self.lib.items) - rows)) if self.cur >= rows else 0
        for r in range(rows):
            i = top + r
            if i >= len(self.lib.items):
                break
            it = self.lib.items[i]
            ui.button(f"fi:i{i}", gx, gy + r * 30, lw, 26, ui.fit_text(it["name"], lw - 16), active=i == self.cur,
                      on_click=lambda i=i: self.select(i))
        if not self.lib.items:
            ui.text(gx, gy, ui.fit_text("Nenhuma ficha importada.", lw), c.DIM)
        by = y + ph - 190
        ui.text(gx, by, "FICHAS EM BRANCO", c.DIM)
        for k, s in enumerate(self.api.meta.get("systems", [])[:6]):
            ui.button(f"fi:blank{k}", gx, by + 22 + k * 28, lw, 26, ui.fit_text(s.get("name", "?"), lw - 12), center=True,
                      on_click=lambda s=s: self.open_web(s))
        # centro: visor da página
        vx, vy = x + lw + 30, y + 46
        vw, vh = pw - lw - 44 - 280, ph - 100
        it = self.item()
        if it is None:
            ui.rect(vx, vy, vw, vh, (0.05, 0.055, 0.08, 1.0))
            ui.text(vx + 16, vy + 16, ui.fit_text("Importe um PDF pra ver a ficha aqui.", vw - 32), c.DIM)
        else:
            self.page = max(0, min(self.page, len(it["pages"]) - 1))
            ui.image_view(vx, vy, vw, vh, it["pages"][self.page], self.zoom, self.cx, self.cy)
            ny = vy + vh + 8
            ui.button("fi:prev", vx, ny, 34, 26, "<", center=True, on_click=lambda: self.go_page(-1))
            ui.text(vx + 44, ny + 4, f"Página {self.page + 1}/{len(it['pages'])}", c.TEXT)
            ui.button("fi:next", vx + 150, ny, 34, 26, ">", center=True, on_click=lambda: self.go_page(1))
            ui.button("fi:zm", vx + 200, ny, 30, 26, "-", center=True, on_click=lambda: self.zoom_by(1 / 1.25))
            ui.text(vx + 236, ny + 4, f"{int(self.zoom * 100)}%", c.TEXT)
            ui.button("fi:zp", vx + 290, ny, 30, 26, "+", center=True, on_click=lambda: self.zoom_by(1.25))
            for k, (lab, dx, dy) in enumerate((("<", -1, 0), ("^", 0, -1), ("v", 0, 1), (">", 1, 0))):
                ui.button(f"fi:pan{k}", vx + 340 + k * 32, ny, 28, 26, lab, center=True,
                          on_click=lambda dx=dx, dy=dy: self.pan(dx, dy))
        # direita: alterações + apagar
        rx = x + pw - 266
        ui.text(rx, y + 46, "DESCRIÇÃO DA ALTERAÇÃO", c.DIM)
        ui.text(rx, y + 68, "Escreva ou solte um .txt", c.DIM)
        if it is not None:
            box_h = ph - 190
            ui.rect(rx, y + 94, 252, box_h, (0.1, 0.11, 0.15, 1.0) if self.focus != "notes" else (0.14, 0.16, 0.24, 1.0))
            ui.hotspot("fi:notes", rx, y + 94, 252, box_h, lambda: setattr(self, "focus", "notes"))
            shown = it["notes"] + ("|" if self.focus == "notes" else "")
            ty = y + 100
            for ln in self._wrap(ui, shown, 236):
                if ty > y + 94 + box_h - ui.line_h:
                    break
                ui.text(rx + 8, ty, ln, c.TEXT)
                ty += ui.line_h + 2
            ui.button("fi:del", rx, y + ph - 76, 252, 28, "Apagar esta ficha", center=True, on_click=self.delete_current)


def register(api):
    w = Window(api)
    api.set_overlay(w)
    api.add_bar_button("Fichas", w.toggle)
