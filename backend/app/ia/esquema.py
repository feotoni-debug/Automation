"""Validação estrita das respostas da IA. Qualquer desvio => ErroEsquema (a resposta é descartada)."""
from __future__ import annotations

import json
import re

MAX_RESPOSTA_BRUTA = 20_000  # caracteres; resposta maior que isso nem é analisada
_CONTROLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class ErroEsquema(ValueError):
    pass


def _json(texto: str):
    if not isinstance(texto, str) or len(texto) > MAX_RESPOSTA_BRUTA:
        raise ErroEsquema("tamanho")
    try:
        return json.loads(texto)
    except ValueError:
        raise ErroEsquema("json") from None


def _texto(v, maximo: int) -> str:
    if not isinstance(v, str) or len(v) > maximo or _CONTROLE.search(v):
        raise ErroEsquema("texto")
    return v


def validar_opiniao(texto: str) -> dict:
    d = _json(texto)
    if not isinstance(d, dict) or set(d) != {"semelhante", "motivo", "observacoes"}:
        raise ErroEsquema("chaves")
    if not isinstance(d["semelhante"], str) or d["semelhante"] not in ("sim", "nao", "incerto"):
        raise ErroEsquema("semelhante")
    return {
        "semelhante": d["semelhante"],
        "motivo": _texto(d["motivo"], 200),
        "observacoes": _texto(d["observacoes"], 300),
    }
