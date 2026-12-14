"""Rotas /api/ia/*: token obrigatório, interruptor ligado, nada automático."""
from __future__ import annotations

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from .. import config_ia, limites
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

    return router
