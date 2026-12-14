"""Validação estrita das respostas da IA. Qualquer desvio => ErroEsquema (a resposta é descartada)."""
from __future__ import annotations

import json
import re
from datetime import date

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


# ---- Função 2: campos do documento físico ----
CHAVES_CAMPOS = ("protocolo", "nomes", "documentos", "datas")
MAX_ITENS = 20
_PROTOCOLO = re.compile(r"\d{4}-\d{6}")
_NOME = re.compile(r"[^\W\d_](?:[^\W\d_]|[ .'\-]){1,119}")  # letras, espaço, ponto, apóstrofo, hífen (2-120)
_DOCUMENTO = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11}|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{14}")
_DATA = re.compile(r"\d{4}-\d{2}-\d{2}")


def _data_valida(v: str) -> bool:
    try:
        date.fromisoformat(v)
    except ValueError:
        return False
    return True


def _campo_texto(v, padrao, extra=None):
    ok = isinstance(v, str) and padrao.fullmatch(v) is not None and (extra is None or extra(v))
    return v if ok else None


def _campo_lista(v, padrao, extra=None):
    """Lista inteira ou null: um item fora do formato (ou lista grande demais) invalida o campo."""
    if v is None or not isinstance(v, list) or len(v) > MAX_ITENS:
        return None
    if all(isinstance(i, str) and padrao.fullmatch(i) and (extra is None or extra(i)) for i in v):
        return list(v)
    return None


def normalizar_campos(d: dict) -> dict:
    """Campo fora do formato vira None. Entradas ausentes também."""
    return {
        "protocolo": _campo_texto(d.get("protocolo"), _PROTOCOLO),
        "nomes": _campo_lista(d.get("nomes"), _NOME),
        "documentos": _campo_lista(d.get("documentos"), _DOCUMENTO),
        "datas": _campo_lista(d.get("datas"), _DATA, _data_valida),
    }


def validar_campos(texto: str) -> dict:
    d = _json(texto)
    if not isinstance(d, dict) or set(d) != set(CHAVES_CAMPOS):
        raise ErroEsquema("chaves")
    return normalizar_campos(d)
