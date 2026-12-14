"""Pré-requisitos de segurança (A3): token, limites de arquivo/páginas/pixels, erros genéricos, cache LRU."""
import cv2
import numpy as np
import pymupdf as fitz
import pytest

from app import limites, scanner_monitor

MSG_GENERICA = limites.MSG_ARQUIVO_INVALIDO


def _pdf(paginas=1, largura=595, altura=842) -> bytes:
    doc = fitz.open()
    for _ in range(paginas):
        doc.new_page(width=largura, height=altura)
    dados = doc.tobytes()
    doc.close()
    return dados


def _png(w, h) -> bytes:
    ok, buf = cv2.imencode(".png", np.full((h, w, 3), 255, np.uint8))
    assert ok
    return buf.tobytes()


def _form_comparar(arca, fisico):
    return {"arquivo_arca": ("a.pdf", arca, "application/pdf"), "arquivo_fisico": ("f.pdf", fisico, "application/pdf")}


# ---- token ----
def test_previa_sem_token_401(client):
    assert client.post("/api/previa", files={"arquivo": ("a.pdf", _pdf())}).status_code == 401


def test_comparar_sem_token_401(client):
    assert client.post("/api/comparar", files=_form_comparar(_pdf(), _pdf())).status_code == 401


def test_previa_com_token_funciona(client, auth):
    r = client.post("/api/previa", files={"arquivo": ("a.pdf", _pdf())}, headers=auth)
    assert r.status_code == 200 and len(r.json()["paginas"]) == 1


# ---- limites ----
def test_arquivo_acima_de_25mb_recusado_413(client, auth, monkeypatch):
    assert limites.MAX_BYTES == 25 * 1024 * 1024
    monkeypatch.setattr(limites, "MAX_BYTES", 10)
    r = client.post("/api/previa", files={"arquivo": ("a.pdf", _pdf())}, headers=auth)
    assert r.status_code == 413
    assert r.json()["detail"] == limites.MSG_LIMITE


def test_comparar_arquivo_grande_413(client, auth, monkeypatch):
    monkeypatch.setattr(limites, "MAX_BYTES", 10)
    r = client.post("/api/comparar", files=_form_comparar(_pdf(), _pdf()), headers=auth)
    assert r.status_code == 413


def test_mais_de_50_paginas_recusado(client, auth):
    assert limites.MAX_PAGINAS == 50
    r = client.post("/api/previa", files={"arquivo": ("a.pdf", _pdf(51))}, headers=auth)
    assert r.status_code == 422
    assert r.json()["detail"] == limites.MSG_LIMITE


def test_50_paginas_ainda_aceito(client, auth):
    r = client.post("/api/previa", files={"arquivo": ("a.pdf", _pdf(50, 100, 100))}, headers=auth)
    assert r.status_code == 200


def test_comparar_soma_de_paginas_acima_do_limite(client, auth, monkeypatch):
    monkeypatch.setattr(limites, "MAX_PAGINAS", 3)
    r = client.post("/api/comparar", files=[
        ("arquivos_arca", ("a1.pdf", _pdf(2), "application/pdf")),
        ("arquivos_arca", ("a2.pdf", _pdf(2), "application/pdf")),
        ("arquivo_fisico", ("f.pdf", _pdf(1), "application/pdf")),
    ], headers=auth)
    assert r.status_code == 422 and r.json()["detail"] == limites.MSG_LIMITE


def test_pdf_com_pagina_gigante_recusado_antes_de_renderizar(client, auth, monkeypatch):
    chamado = []
    real = fitz.Page.get_pixmap
    monkeypatch.setattr(fitz.Page, "get_pixmap", lambda self, *a, **k: chamado.append(1) or real(self, *a, **k))
    r = client.post("/api/previa", files={"arquivo": ("a.pdf", _pdf(1, 14400, 14400))}, headers=auth)
    assert r.status_code == 422 and r.json()["detail"] == limites.MSG_LIMITE
    assert chamado == []


def test_imagem_com_pixels_demais_recusada(client, auth):
    r = client.post("/api/previa", files={"arquivo": ("a.png", _png(9000, 9000))}, headers=auth)
    assert r.status_code == 422
    assert r.json()["detail"] in (limites.MSG_LIMITE, MSG_GENERICA)


def test_limite_de_pixels_do_opencv_e_menor_que_o_padrao():
    import os
    assert int(os.environ["OPENCV_IO_MAX_IMAGE_PIXELS"]) <= limites.MAX_PIXELS_IMAGEM


# ---- erros genéricos ----
@pytest.mark.parametrize("nome", ["lixo.pdf", "lixo.png", "lixo.tif"])
def test_arquivo_corrompido_devolve_mensagem_generica(client, auth, nome):
    r = client.post("/api/previa", files={"arquivo": (nome, b"nao sou um arquivo valido")}, headers=auth)
    assert r.status_code == 422
    assert r.json()["detail"] == MSG_GENERICA


def test_comparar_corrompido_nao_vaza_excecao(client, auth):
    r = client.post("/api/comparar", files=_form_comparar(b"lixo", _pdf()), headers=auth)
    assert r.status_code == 422
    assert r.json()["detail"] == MSG_GENERICA


# ---- cache LRU ----
def test_cache_previa_tem_tamanho_fixo_e_descarta_o_menos_recente(monkeypatch):
    monkeypatch.setattr(scanner_monitor, "_CACHE_MAX", 3)
    monkeypatch.setattr(scanner_monitor, "_CACHE_PREVIA", type(scanner_monitor._CACHE_PREVIA)())
    for i in range(3):
        scanner_monitor._cache_guardar(("a", i, i), {"i": i})
    assert scanner_monitor._cache_obter(("a", 0, 0)) == {"i": 0}  # 0 vira o mais recente
    scanner_monitor._cache_guardar(("a", 9, 9), {"i": 9})
    assert len(scanner_monitor._CACHE_PREVIA) == 3
    assert scanner_monitor._cache_obter(("a", 1, 1)) is None  # o menos recente saiu
    assert scanner_monitor._cache_obter(("a", 0, 0)) == {"i": 0}
