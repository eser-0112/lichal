"""Pastas pras bibliotecas (personagens e objetos 3D): cada item tem `.folder` ("" = sem pasta)."""
from __future__ import annotations

MAX_FOLDERS = 40


def clean_folder(name):
    return " ".join(str(name or "").split())[:24]


class FolderMixin:
    """Precisa de: self.items (itens com .folder), self.folders (lista de nomes) e self.save()."""

    def add_folder(self, name):
        name = clean_folder(name)
        if not name or name in self.folders or len(self.folders) >= MAX_FOLDERS:
            return None
        self.folders.append(name)
        self.save()
        return name

    def rename_folder(self, old, new):
        new = clean_folder(new)
        if old not in self.folders or not new or (new != old and new in self.folders):
            return None
        self.folders[self.folders.index(old)] = new
        for it in self.items:
            if it.folder == old:
                it.folder = new
        self.save()
        return new

    def remove_folder(self, name):
        """Apaga a pasta; o que estava dentro volta pra "sem pasta" (nada é perdido)."""
        if name not in self.folders:
            return False
        self.folders.remove(name)
        for it in self.items:
            if it.folder == name:
                it.folder = ""
        self.save()
        return True

    def cycle_folder(self, index, step=1):
        """Move o item pra próxima pasta (sem pasta -> pasta 1 -> pasta 2 ... -> sem pasta). Devolve o nome novo."""
        if not (0 <= index < len(self.items)):
            return None
        order = [""] + list(self.folders)
        cur = self.items[index].folder
        i = order.index(cur) if cur in order else 0
        self.items[index].folder = order[(i + step) % len(order)]
        self.save()
        return self.items[index].folder

    def in_folder(self, folder):
        """[(índice, item)] da pasta: None = todos, "" = sem pasta, nome = aquela pasta."""
        return [(i, it) for i, it in enumerate(self.items) if folder is None or it.folder == folder]
