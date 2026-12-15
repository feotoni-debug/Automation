"""
Servidor Unificado — Conferência de Títulos (Frontend React + Esteira de 9 Repositórios).
Entrega tanto a API (/api/*) quanto a interface web compilada (/dist) em um único endereço.
"""
import base64
from datetime import date
import html
import os
from pathlib import Path
import re
import secrets

import cv2
from fastapi import APIRouter, Body, Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config_ia, limites, pipeline, scanner_monitor
from .ia import rotas as rotas_ia

app = FastAPI(title="Conferência de Títulos — Aplicação Unificada")
scanner_monitor.iniciar_monitoramento()

# Token local: gerado a cada boot (ou fixado via ARCA_SCANNER_TOKEN, útil no `vite dev`) e
# entregue ao front servido na mesma origem por meio de <meta name="arca-token"> no index.html.
TOKEN_LOCAL = os.environ.get("ARCA_SCANNER_TOKEN") or secrets.token_urlsafe(32)
HEADER_TOKEN = "X-Scanner-Token"

HOSTS_PERMITIDOS = ["127.0.0.1", "localhost"]  # contra DNS rebinding (a porta é ignorada na comparação)
ORIGENS_PERMITIDAS = [
    f"http://{host}:{porta}" for host in ("127.0.0.1", "localhost") for porta in (5173, 8000)
]

# Ordem: o último adicionado é o mais externo. CORS fica por fora para que respostas de erro
# do TrustedHost também carreguem os headers CORS apenas das origens permitidas.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS_PERMITIDOS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENS_PERMITIDAS,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", HEADER_TOKEN],
)


def exigir_token(x_scanner_token: str | None = Header(default=None)) -> None:
    if not x_scanner_token or not secrets.compare_digest(x_scanner_token.encode(), TOKEN_LOCAL.encode()):
        raise HTTPException(status_code=401, detail="Token local ausente ou inválido.")


@app.exception_handler(RequestValidationError)
async def _validacao_sem_eco(_request, exc: RequestValidationError):
    """422 padrão do FastAPI ecoa o `input` (pode ser uma chave de API): devolve só local, tipo e msg."""
    erros = [{"loc": list(e.get("loc", ())), "type": e.get("type"), "msg": e.get("msg")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": erros})


scanner = APIRouter(prefix="/api/scanner", dependencies=[Depends(exigir_token)])

DIST_DIR = Path(__file__).resolve().parents[2] / "dist"
VENDOR_DIR = Path(__file__).resolve().parents[1] / "vendor"


def _ordenacao_natural(nome: str):
    """Ordenação alfanumérica natural para páginas (ex: pag1, pag2, pag10)."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", nome)]


async def _ler_upload(f: UploadFile) -> bytes:
    """Lê no máximo MAX_BYTES+1 bytes: arquivo maior que o limite é recusado sem carregar tudo."""
    dados = await f.read(limites.MAX_BYTES + 1)
    if len(dados) > limites.MAX_BYTES:
        raise limites.LimiteExcedido(413)
    return dados


def _erro_http(e: limites.ErroEntrada) -> HTTPException:
    return HTTPException(status_code=e.status, detail=e.mensagem)


def _para_data_url(img) -> str:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("Não foi possível converter a imagem.")
    b64 = base64.b64encode(buf.tobytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


@app.get("/api/saude")
def saude():
    from .adapters import (
        adulteracao,
        alinhamento,
        diff_visual,
        layout_doc,
        ocr,
        segregacao,
        texto_fuzz,
    )

    return {
        "repositorios_na_esteira": {
            "1_ocrmypdf": ocr.disponivel(),
            "2_dird": (VENDOR_DIR / "DIRD-master").exists(),
            "3_opencv_5x": (VENDOR_DIR / "opencv-5.x").exists(),
            "4_diff_pdf": diff_visual.disponivel(),
            "5_docling": layout_doc.disponivel()["docling"],
            "6_deepdoctection": layout_doc.disponivel()["deepdoctection"],
            "7_stamp_signature_segregate": segregacao._repo_disponivel(),
            "8_doctamper": (VENDOR_DIR / "DocTamper-main").exists(),
            "9_rapidfuzz": texto_fuzz.disponivel(),
        },
        "modelos_ativos": {
            "yolo_best_pt": segregacao._repo_disponivel(),
            "doctamper_pesos_gpu": adulteracao.disponivel(),
            "dird_inferencia": alinhamento._dird_disponivel(),
        },
    }


@app.post("/api/previa", dependencies=[Depends(exigir_token)])
async def previa(
    arquivo: UploadFile | None = File(default=None),
    arquivos: list[UploadFile] = File(default=[]),
):
    todos = [f for f in ([arquivo] if arquivo else []) + arquivos if f and f.filename]
    if not todos:
        raise HTTPException(status_code=422, detail="Nenhum arquivo enviado para prévia.")
    todos.sort(key=lambda f: _ordenacao_natural(f.filename or ""))
    primeiro = todos[0]
    try:
        paginas = pipeline.carregar_paginas(await _ler_upload(primeiro), primeiro.filename or "doc.png", dpi=110)
        return {
            "paginas": [_para_data_url(p) for p in paginas],
            "totalArquivos": len(todos),
            "primeiroNome": primeiro.filename,
        }
    except limites.ErroEntrada as e:
        raise _erro_http(e) from None
    except Exception:  # noqa: BLE001 - detalhe só no log do servidor
        limites.log.warning("falha na prévia", exc_info=True)
        raise HTTPException(status_code=422, detail=limites.MSG_ARQUIVO_INVALIDO) from None


@app.post("/api/comparar", dependencies=[Depends(exigir_token)])
async def comparar(
    protocolo: str = Form(""),
    arquivo_arca: UploadFile | None = File(default=None),
    arquivo_fisico: UploadFile | None = File(default=None),
    arquivos_arca: list[UploadFile] = File(default=[]),
    arquivos_fisico: list[UploadFile] = File(default=[]),
):
    try:
        # Coletar e ordenar naturalmente arquivos da ARCA
        lista_arca: list[UploadFile] = [f for f in arquivos_arca if f and f.filename]
        if arquivo_arca and arquivo_arca.filename and arquivo_arca not in lista_arca:
            lista_arca.append(arquivo_arca)

        # Coletar e ordenar naturalmente arquivos do Físico
        lista_fisico: list[UploadFile] = [f for f in arquivos_fisico if f and f.filename]
        if arquivo_fisico and arquivo_fisico.filename and arquivo_fisico not in lista_fisico:
            lista_fisico.append(arquivo_fisico)

        if not lista_arca:
            raise ValueError("Nenhum arquivo fornecido para o documento ARCA.")
        if not lista_fisico:
            raise ValueError("Nenhum arquivo fornecido para o documento Físico.")

        lista_arca.sort(key=lambda f: _ordenacao_natural(f.filename or ""))
        lista_fisico.sort(key=lambda f: _ordenacao_natural(f.filename or ""))

        arca: list = []
        nomes_arca: list[str] = []
        for f in lista_arca:
            conteudo = await _ler_upload(f)
            pags = pipeline.carregar_paginas(
                conteudo, f.filename or "arca.png", max_paginas=limites.MAX_PAGINAS - len(arca)
            )
            arca.extend(pags)
            nomes_arca.extend(
                [f.filename or "arca" if len(pags) == 1 else f"{f.filename} (pág. {k + 1})" for k in range(len(pags))]
            )

        fisico: list = []
        nomes_fisico: list[str] = []
        for f in lista_fisico:
            conteudo = await _ler_upload(f)
            pags = pipeline.carregar_paginas(
                conteudo, f.filename or "fisico.png", max_paginas=limites.MAX_PAGINAS - len(fisico)
            )
            fisico.extend(pags)
            nomes_fisico.extend(
                [f.filename or "fisico" if len(pags) == 1 else f"{f.filename} (pág. {k + 1})" for k in range(len(pags))]
            )

        if not arca:
            raise ValueError("Não foi possível extrair páginas do documento ARCA.")
        if not fisico:
            raise ValueError("Não foi possível extrair páginas do documento Físico.")

        r = pipeline.processar_em_massa(arca, fisico, nomes_arca, nomes_fisico)
    except limites.ErroEntrada as e:
        raise _erro_http(e) from None
    except ValueError as e:  # mensagens fixas levantadas acima (arquivo ausente)
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception:  # noqa: BLE001 - detalhe só no log do servidor
        limites.log.warning("falha na comparação", exc_info=True)
        raise HTTPException(status_code=422, detail=limites.MSG_ARQUIVO_INVALIDO) from None
    return {
        "titulo": {
            "protocolo": protocolo or "(não informado)",
            "tipoTitulo": "Documento enviado para análise",
            "dataApresentacao": date.today().isoformat(),
            "apresentante": "Não informado",
            "paginas": r["paginas"],
            "marcas": r["marcas"],
        },
        "paginasArca": [_para_data_url(p) for p in r["paginas_arca"]],
        "paginasFisico": [_para_data_url(p) for p in r["paginas_fisico"]],
        "pareamento": r["pareamento"],
        "relatorioEsteira": r["relatorio_esteira"],
        "metodos": r["metodos"],
    }


# --- MONITORAMENTO EM TEMPO REAL DA DIGITALIZADORA (scanner EPSON / SMB) ---
@scanner.get("/arquivos")
def scanner_listar():
    return scanner_monitor.listar_arquivos()


@scanner.get("/config")
def scanner_obter_config():
    return scanner_monitor.obter_config()


@scanner.post("/config")
def scanner_alterar_config(dados: dict = Body(...)):
    pasta = str(dados.get("pastaScanner", "")).strip()
    try:
        return scanner_monitor.alterar_pasta(pasta)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Não foi possível acessar ou criar a pasta: {e}") from e


@scanner.get("/arquivos/{nome}/paginas")
def scanner_paginas_arquivo(nome: str):
    try:
        paginas = scanner_monitor.obter_paginas_arquivo(nome)
        return {"nome": nome, "paginas": paginas}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=str(e)) from e


@scanner.get("/arquivos/{nome}/download")
def scanner_download_arquivo(nome: str):
    try:
        caminho = scanner_monitor.obter_caminho_seguro(nome)
        return FileResponse(str(caminho), filename=caminho.name)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@scanner.delete("/arquivos/{nome}")
def scanner_excluir_arquivo(nome: str):
    try:
        scanner_monitor.remover_arquivo(nome)
        return {"ok": True}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@scanner.delete("/limpar")
def scanner_limpar():
    removidos = scanner_monitor.limpar_todos_arquivos()
    return {"ok": True, "removidos": removidos}


@scanner.post("/simular")
def scanner_simular(dados: dict = Body(default={})):
    protocolo = str(dados.get("protocolo", "2026-000123")).strip() or "2026-000123"
    try:
        criado = scanner_monitor.simular_digitalizacao(protocolo)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"ok": True, "arquivo": criado}


app.include_router(scanner)
app.include_router(config_ia.criar_router(exigir_token))
app.include_router(rotas_ia.criar_router(exigir_token))


# --- ENTREGA DO FRONTEND COMPILADO (dist/) ---
def _servir_index() -> HTMLResponse:
    index = DIST_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=404, detail="Frontend não compilado.")
    meta = f'<meta name="arca-token" content="{html.escape(TOKEN_LOCAL, quote=True)}" />'
    texto = index.read_text(encoding="utf-8")
    texto = texto.replace("<head>", f"<head>\n    {meta}", 1) if "<head>" in texto else meta + texto
    return HTMLResponse(texto, headers={"Cache-Control": "no-store"})


if DIST_DIR.exists():
    assets_dir = DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
    fotos_dir = DIST_DIR / "fotos"
    if fotos_dir.exists():
        app.mount("/fotos", StaticFiles(directory=str(fotos_dir)), name="fotos")


@app.get("/{caminho:path}")
async def servir_frontend(caminho: str):
    alvo = (DIST_DIR / caminho).resolve()
    if caminho and alvo.is_file() and alvo.is_relative_to(DIST_DIR.resolve()) and alvo.name != "index.html":
        return FileResponse(str(alvo))
    return _servir_index()
