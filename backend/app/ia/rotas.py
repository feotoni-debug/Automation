"""Rotas /api/ia/*: token obrigatório, interruptor ligado, nada automático."""
from __future__ import annotations

import json

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from .. import config_ia, limites
from ..adapters import texto_fuzz
from . import esquema, servico
from .limitador import LimiteIA
from .provedor import IAIndisponivel

STATUS_CONHECIDOS = {"Correspondente", "Possível divergência", "Não localizado"}
ELEGIVEL_STATUS = {"Possível divergência", "Não localizado"}
CONF_MIN, CONF_MAX = 60, 89
MSG_INDISPONIVEL = "IA indisponível"

SISTEMA_OPINIAO = servico.PROMPT_BASE + (
    "Receberá duas imagens recortadas do mesmo carimbo ou assinatura: a da ARCA (referência) e a do documento físico. "
    "Diga se são visualmente semelhantes. Responda SOMENTE com um objeto JSON, sem texto fora dele e sem markdown, "
    'exatamente neste formato: {"semelhante": "sim"|"nao"|"incerto", "motivo": "até 200 caracteres", '
    '"observacoes": "até 300 caracteres"}.'
)

MAX_PAGINAS_CAMPOS = 3
MAX_ARCA_JSON = 4000

SISTEMA_CAMPOS = servico.PROMPT_BASE + (
    "Receberá imagens de página(s) de um documento físico. Extraia SOMENTE os campos pedidos, exatamente como estão "
    "escritos, sem interpretar nem completar. Use null para o que não estiver legível. Responda SOMENTE com um objeto JSON, "
    "sem texto fora dele e sem markdown, exatamente neste formato: "
    '{"protocolo": "AAAA-NNNNNN" ou null, "nomes": ["nome completo", ...], "documentos": ["CPF ou CNPJ", ...], '
    '"datas": ["AAAA-MM-DD", ...]}.'
)


def _ia_ligada() -> None:
    if not config_ia.ia_ativa():
        raise HTTPException(status_code=403, detail="IA desligada nas Configurações.")


async def _ler_imagem(f: UploadFile) -> np.ndarray:
    dados = await f.read(limites.MAX_BYTES + 1)
    if len(dados) > limites.MAX_BYTES:
        raise HTTPException(status_code=413, detail=limites.MSG_LIMITE)
    img = cv2.imdecode(np.frombuffer(dados, np.uint8), cv2.IMREAD_COLOR) if dados else None
    if img is None or img.shape[0] * img.shape[1] > limites.MAX_PIXELS_IMAGEM:
        raise HTTPException(status_code=422, detail=limites.MSG_ARQUIVO_INVALIDO)
    return img


def _chamar(*args):
    try:
        return servico.executar(*args)
    except LimiteIA as e:
        raise HTTPException(status_code=429, detail=e.mensagem) from None
    except IAIndisponivel:
        raise HTTPException(status_code=503, detail=MSG_INDISPONIVEL) from None


def criar_router(exigir_token) -> APIRouter:
    router = APIRouter(prefix="/api/ia", dependencies=[Depends(exigir_token), Depends(_ia_ligada)])

    @router.post("/opiniao")
    async def opiniao(
        protocolo: str = Form(""),
        tipo: str = Form(...),
        status: str = Form(...),
        confianca: int = Form(..., ge=0, le=100),
        recorte_arca: UploadFile = File(...),
        recorte_fisico: UploadFile = File(...),
    ):
        # Só marcas duvidosas (custo/uso): status duvidoso ou confiança entre 60 e 89.
        if tipo not in ("assinatura", "carimbo") or status not in STATUS_CONHECIDOS or not (status in ELEGIVEL_STATUS or CONF_MIN <= confianca <= CONF_MAX):
            raise HTTPException(status_code=422, detail="Marca não elegível para opinião da IA.")
        arca, fisico = await _ler_imagem(recorte_arca), await _ler_imagem(recorte_fisico)
        try:
            imagens = [("ARCA", servico.reduzir_jpeg(arca)), ("Físico", servico.reduzir_jpeg(fisico))]
        except ValueError:
            raise HTTPException(status_code=422, detail=limites.MSG_ARQUIVO_INVALIDO) from None
        instrucao = f"Compare os recortes de {tipo} (imagem da ARCA e imagem do documento físico)."
        dados = _chamar("opiniao", protocolo, SISTEMA_OPINIAO, instrucao, imagens, esquema.validar_opiniao)
        return {"opiniao": dados}

    @router.post("/campos")
    async def campos(
        protocolo: str = Form(""),
        arca: str = Form(""),
        paginas: list[UploadFile] = File(default=[]),
    ):
        if not 1 <= len(paginas) <= MAX_PAGINAS_CAMPOS:
            raise HTTPException(status_code=422, detail=f"Envie de 1 a {MAX_PAGINAS_CAMPOS} páginas.")
        ref = _ler_campos_arca(arca)
        imagens = []
        for i, f in enumerate(paginas, 1):
            try:
                imagens.append((f"Página {i}", servico.reduzir_jpeg(await _ler_imagem(f))))
            except ValueError:
                raise HTTPException(status_code=422, detail=limites.MSG_ARQUIVO_INVALIDO) from None
        instrucao = "Extraia os campos do documento físico conforme o formato definido."
        lidos = _chamar("campos", protocolo, SISTEMA_CAMPOS, instrucao, imagens, esquema.validar_campos)
        # A comparação com a ARCA é feita em código (RapidFuzz); a IA nunca vê os dados da ARCA.
        return {"campos": lidos, "comparacao": texto_fuzz.comparar_campos(lidos, ref) if ref is not None else None}

    return router


def _ler_campos_arca(texto: str) -> dict | None:
    if not texto:
        return None
    try:
        d = json.loads(texto) if len(texto) <= MAX_ARCA_JSON else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or not set(d) <= set(esquema.CHAVES_CAMPOS):
        raise HTTPException(status_code=422, detail="Campos da ARCA inválidos.")
    return esquema.normalizar_campos(d)
