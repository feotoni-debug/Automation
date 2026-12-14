import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

# Raiz do scanner isolada ANTES de importar o app (o import inicia o monitoramento).
_RAIZ = Path(tempfile.mkdtemp(prefix="arca_raiz_"))
os.environ["ARCA_SCANNER_ROOT"] = str(_RAIZ)
os.environ["ARCA_SCANNER_TOKEN"] = "token-de-teste"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import main, scanner_monitor  # noqa: E402

TOKEN = "token-de-teste"


@pytest.fixture()
def raiz(monkeypatch):
    pasta = _RAIZ.resolve()
    for f in pasta.iterdir():
        shutil.rmtree(f) if f.is_dir() else f.unlink()
    monkeypatch.setattr(scanner_monitor, "_PASTA_ATUAL", pasta)
    monkeypatch.setattr(scanner_monitor, "_salvar_pasta_configurada", lambda p: None)
    monkeypatch.setattr(scanner_monitor, "iniciar_monitoramento", lambda p=None: p)
    return pasta


@pytest.fixture()
def client():
    return TestClient(main.app, base_url="http://127.0.0.1:8000")


@pytest.fixture()
def auth():
    return {"X-Scanner-Token": TOKEN}
