import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app import scanner_monitor


@pytest.fixture()
def raiz_acentuada(tmp_path, monkeypatch):
    raiz = (tmp_path / "Digitalizações").resolve()
    raiz.mkdir()
    monkeypatch.setattr(scanner_monitor, "RAIZ_PERMITIDA", raiz)
    return raiz


def test_raiz_com_acento_aceita_raiz_e_subpasta(raiz_acentuada):
    assert scanner_monitor.validar_pasta_permitida(str(raiz_acentuada)) == raiz_acentuada
    assert scanner_monitor.validar_pasta_permitida(str(raiz_acentuada / "lote 1")) == raiz_acentuada / "lote 1"
    assert scanner_monitor.validar_pasta_permitida("lote2") == raiz_acentuada / "lote2"


@pytest.mark.parametrize("ruim", ["..", "..\\fora", "sub\\..\\..\\fora", "C:\\Windows", "\\\\srv\\share"])
def test_raiz_com_acento_bloqueia_traversal(raiz_acentuada, ruim):
    with pytest.raises(ValueError):
        scanner_monitor.validar_pasta_permitida(ruim)


def test_raiz_irma_com_mesmo_prefixo_e_recusada(raiz_acentuada):
    irma = raiz_acentuada.parent / "Digitalizações2"
    with pytest.raises(ValueError):
        scanner_monitor.validar_pasta_permitida(str(irma))


@pytest.mark.skipif(os.name != "nt", reason="junction do Windows")
def test_junction_que_escapa_da_raiz_e_recusada(raiz_acentuada, tmp_path):
    fora = tmp_path / "fora"
    fora.mkdir()
    link = raiz_acentuada / "atalho"
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(fora)], capture_output=True)
    if r.returncode != 0:
        pytest.skip("sem permissão para criar junction")
    with pytest.raises(ValueError):
        scanner_monitor.validar_pasta_permitida(str(link))


@pytest.mark.skipif(os.name != "nt", reason="padrão do Windows")
def test_padrao_no_windows_e_c_digitalizacoes(monkeypatch):
    monkeypatch.delenv("ARCA_SCANNER_ROOT", raising=False)
    codigo = "from app import scanner_monitor as s; print(s.RAIZ_PERMITIDA); print(s.DEFAULT_SCANNER_DIR)"
    env = {k: v for k, v in os.environ.items() if k != "ARCA_SCANNER_ROOT"}
    env["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", f"import sys; sys.path.insert(0, r'{Path(scanner_monitor.__file__).parents[1]}'); {codigo}"],
                       capture_output=True, env=env, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["C:\\Digitalizações", "C:\\Digitalizações"]
