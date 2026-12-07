import os
import tempfile

# os testes nunca escrevem settings.json dentro do projeto
os.environ.setdefault("LICHAL_SETTINGS", os.path.join(tempfile.mkdtemp(), "settings.json"))
