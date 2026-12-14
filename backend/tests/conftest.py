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


# ---------------- IA: fixtures compartilhadas (provedor falso, sem rede, sem chave real) ----------------
import cv2  # noqa: E402
import numpy as np  # noqa: E402

CHAVE_IA = "sk-ant-api03-SEGREDOFALSO1234567890"


def png_bytes(w=300, h=200, ruido=True) -> bytes:
    rng = np.random.default_rng(1)
    img = rng.integers(0, 255, (h, w, 3), dtype=np.uint8) if ruido else np.full((h, w, 3), 255, np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


class ProvedorFalso:
    """Substitui o provedor real: registra chamadas e devolve (ou levanta) o que o teste mandar."""

    def __new__(cls, *a, **k):
        from app.ia.provedor import ProvedorIA

        if not issubclass(cls, ProvedorIA):
            cls = type("ProvedorFalso", (cls, ProvedorIA), {})
        return object.__new__(cls)

    def __init__(self, resposta, tokens=(1000, 100), atraso=0.0):
        self.resposta, self.tokens, self.atraso = resposta, tokens, atraso
        self.chamadas: list[dict] = []

    def analisar(self, sistema, instrucao, imagens):
        import time

        from app.ia.provedor import RespostaProvedor

        self.chamadas.append({"sistema": sistema, "instrucao": instrucao, "imagens": imagens})
        if self.atraso:
            time.sleep(self.atraso)
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return RespostaProvedor(texto=self.resposta, tokens_entrada=self.tokens[0], tokens_saida=self.tokens[1])


@pytest.fixture()
def ia_env(monkeypatch, tmp_path):
    """IA isolada: config/log em tmp, contadores zerados, tetos padrão, chave só no ambiente."""
    from app import config_ia
    from app.ia import limitador, uso_log

    monkeypatch.setattr(config_ia, "ARQUIVO_CONFIG", tmp_path / "ia_config.json")
    monkeypatch.setattr(uso_log, "ARQUIVO_LOG", tmp_path / "ia_uso.log")
    for v in ("ARCA_IA_MAX_CHAMADAS_HORA", "ARCA_IA_MAX_CHAMADAS_DOC", "ARCA_IA_TETO_DIARIO_BRL", "ARCA_IA_MODELO"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("ARCA_IA_API_KEY", CHAVE_IA)
    limitador.resetar()
    return tmp_path


@pytest.fixture()
def ia_ligada(ia_env):
    from app import config_ia

    config_ia.definir_ativa(True)
    return ia_env


@pytest.fixture()
def usar_provedor(monkeypatch):
    from app.ia import servico

    def _usar(prov):
        monkeypatch.setattr(servico, "criar_provedor", lambda: prov)
        return prov

    return _usar
