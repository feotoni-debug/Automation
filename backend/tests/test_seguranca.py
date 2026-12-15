import pytest

ROTAS_SCANNER = [
    ("get", "/api/scanner/arquivos"),
    ("get", "/api/scanner/config"),
    ("post", "/api/scanner/config"),
    ("get", "/api/scanner/arquivos/a.pdf/paginas"),
    ("get", "/api/scanner/arquivos/a.pdf/download"),
    ("delete", "/api/scanner/arquivos/a.pdf"),
    ("delete", "/api/scanner/limpar"),
    ("post", "/api/scanner/simular"),
]


@pytest.mark.parametrize("metodo,rota", ROTAS_SCANNER)
def test_scanner_sem_token_retorna_401(client, metodo, rota):
    assert getattr(client, metodo)(rota).status_code == 401


def test_scanner_token_errado_retorna_401(client):
    r = client.get("/api/scanner/config", headers={"X-Scanner-Token": "errado"})
    assert r.status_code == 401


def test_scanner_com_token_funciona(client, auth, raiz):
    assert client.get("/api/scanner/config", headers=auth).status_code == 200


def test_cors_origem_estranha_nao_recebe_permissao(client):
    r = client.options(
        "/api/scanner/config",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "DELETE"},
    )
    assert "access-control-allow-origin" not in r.headers
    assert r.status_code == 400


def test_cors_origem_do_app_e_permitida_sem_curinga(client):
    r = client.options(
        "/api/scanner/config",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-scanner-token,content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    assert "*" not in r.headers.get("access-control-allow-methods", "")
    assert "*" not in r.headers.get("access-control-allow-headers", "")


def test_host_invalido_e_negado_dns_rebinding(client, auth):
    r = client.get("/api/scanner/config", headers={**auth, "Host": "evil.example:8000"})
    assert r.status_code == 400


def test_host_localhost_com_porta_e_aceito(client, auth, raiz):
    r = client.get("/api/scanner/config", headers={**auth, "Host": "localhost:5173"})
    assert r.status_code == 200


@pytest.mark.parametrize(
    "pasta",
    ["\\\\servidor\\share", "//servidor/share", "~", "~/.ssh", "C:\\Windows", "C:\\", "/etc", "..\\..\\fora"],
)
def test_config_recusa_pastas_fora_da_lista(client, auth, raiz, pasta):
    r = client.post("/api/scanner/config", json={"pastaScanner": pasta}, headers=auth)
    assert r.status_code == 422, r.text


def test_config_recusa_unc_sem_criar_diretorio(client, auth, raiz, monkeypatch):
    from pathlib import Path

    chamadas = []
    original = Path.mkdir
    monkeypatch.setattr(Path, "mkdir", lambda self, *a, **k: (chamadas.append(str(self)), original(self, *a, **k))[1])
    client.post("/api/scanner/config", json={"pastaScanner": "\\\\host-externo\\share"}, headers=auth)
    assert not any("host-externo" in c for c in chamadas)


def test_config_aceita_subpasta_da_raiz(client, auth, raiz):
    r = client.post("/api/scanner/config", json={"pastaScanner": str(raiz / "lote1")}, headers=auth)
    assert r.status_code == 200, r.text
    assert (raiz / "lote1").is_dir()


def test_download_de_extensao_nao_aceita_e_recusado(client, auth, raiz):
    (raiz / "id_rsa").write_text("segredo")
    (raiz / "notas.txt").write_text("x")
    assert client.get("/api/scanner/arquivos/id_rsa/download", headers=auth).status_code == 404
    assert client.get("/api/scanner/arquivos/notas.txt/download", headers=auth).status_code == 404


def test_download_de_extensao_aceita_funciona(client, auth, raiz):
    (raiz / "ok.pdf").write_bytes(b"%PDF-1.4")
    assert client.get("/api/scanner/arquivos/ok.pdf/download", headers=auth).status_code == 200


def test_delete_de_extensao_nao_aceita_e_recusado(client, auth, raiz):
    alvo = raiz / "id_rsa"
    alvo.write_text("segredo")
    assert client.delete("/api/scanner/arquivos/id_rsa", headers=auth).status_code == 404
    assert alvo.exists()


def test_limpar_preserva_extensoes_nao_aceitas(client, auth, raiz):
    (raiz / "id_rsa").write_text("segredo")
    (raiz / "a.pdf").write_bytes(b"%PDF")
    r = client.delete("/api/scanner/limpar", headers=auth)
    assert r.status_code == 200
    assert (raiz / "id_rsa").exists()
    assert not (raiz / "a.pdf").exists()


@pytest.mark.parametrize(
    "protocolo",
    ["..\\..\\x", "../x", "2026-12345", "2026-000123.pdf", "abc", "2026-000123\\..\\x", "2026-0001234"],
)
def test_simular_recusa_protocolo_invalido(client, auth, raiz, protocolo):
    r = client.post("/api/scanner/simular", json={"protocolo": protocolo}, headers=auth)
    assert r.status_code == 422, r.text
    assert list(raiz.iterdir()) == []


def test_simular_aceita_protocolo_valido(client, auth, raiz):
    r = client.post("/api/scanner/simular", json={"protocolo": "2026-000123"}, headers=auth)
    assert r.status_code == 200, r.text
    assert len(list(raiz.glob("Scan_PaperStream_2026-000123_*.pdf"))) == 1


def test_destino_fora_da_pasta_e_recusado(raiz, monkeypatch):
    from app import scanner_monitor

    with pytest.raises(ValueError):
        scanner_monitor.simular_digitalizacao("..\\..\\x")


def test_index_recebe_token_injetado(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main

    (tmp_path / "index.html").write_text("<html><head></head><body></body></html>")
    monkeypatch.setattr(main, "DIST_DIR", tmp_path)
    app = main.app
    c = TestClient(app, base_url="http://127.0.0.1:8000")
    r = c.get("/")
    assert r.status_code == 200
    assert 'name="arca-token" content="token-de-teste"' in r.text


def test_cors_permite_put_do_interruptor_de_ia(client):
    # O interruptor da IA usa PUT /api/config/ia/ativa; sem PUT no CORS ele falha entre origens (ex.: vite dev).
    r = client.options(
        "/api/config/ia/ativa",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "x-scanner-token,content-type",
        },
    )
    assert r.status_code == 200
    assert "PUT" in r.headers["access-control-allow-methods"]
