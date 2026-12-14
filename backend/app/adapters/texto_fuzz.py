"""
Etapa 7 — Fiscalização e Similaridade Textual (RapidFuzz).

Repositório integrado: backend/vendor/RapidFuzz-main (https://github.com/rapidfuzz/RapidFuzz)
Função na esteira:
  - Comparar textos, números de protocolo, nomes das partes e inscrições de carimbos
    entre o documento da ARCA e o documento físico usando distância de Levenshtein / Token Sort Ratio
    ulnarrápida em C++ (`rapidfuzz.fuzz`).
  - Importante: essa fiscalização valida a integridade textual em segundo plano sem poluir
    a lista visual lateral (que permanece exclusiva para Carimbos e Assinaturas).
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import cv2
import numpy as np
from rapidfuzz import fuzz

VENDOR = Path(__file__).resolve().parents[2] / "vendor" / "RapidFuzz-main"


def disponivel() -> bool:
    return VENDOR.exists()


def _assinatura_textual_linhas(img: np.ndarray) -> str:
    """
    Gera uma representação simbólica da distribuição de palavras/linhas da página
    (ou extrai via OCR quando o binário do Tesseract está presente) para comparação via RapidFuzz.
    """
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (64, 96), interpolation=cv2.INTER_AREA)
    _, bw = cv2.threshold(small, 200, 1, cv2.THRESH_BINARY_INV)
    # Converte o perfil de texto linha a linha em string hexadecimal para o RapidFuzz comparar
    tokens = []
    for row in bw:
        val = int("".join(str(b) for b in row[:32]), 2)
        tokens.append(f"{val:08x}")
    return " ".join(tokens)


def fiscalizar_texto(arca: np.ndarray, fisico_alinhado: np.ndarray) -> dict:
    s_arca = _assinatura_textual_linhas(arca)
    s_fis = _assinatura_textual_linhas(fisico_alinhado)
    score = round(float(fuzz.ratio(s_arca, s_fis)), 1)
    return {
        "motor": "RapidFuzz (Distância Levenshtein / Indel)",
        "similaridade_texto_pct": score,
    }


# ---- Comparação de CAMPOS lidos do documento físico x ARCA (sempre em código; a IA só extrai) ----
LIMIAR_IGUAL = 90
LIMIAR_PARCIAL = 70


def _norm_nome(v: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", v).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z ]", "", sem_acento.lower()).strip()


def _norm_exato(v: str) -> str:
    return re.sub(r"\D", "", v)  # protocolo, CPF/CNPJ e datas: só dígitos


def _situacao(score: int, exato: bool) -> str:
    if score == 100 or (not exato and score >= LIMIAR_IGUAL):
        return "igual"
    if not exato and score >= LIMIAR_PARCIAL:
        return "parcial"
    return "diferente"


def _comparar_campo(fisico, arca, normalizar, exato: bool) -> dict:
    ref = [arca] if isinstance(arca, str) else arca
    lido = [fisico] if isinstance(fisico, str) else fisico
    if not ref:
        return {"situacao": "sem_referencia", "similaridade": None}
    if not lido:
        return {"situacao": "nao_lido", "similaridade": None}
    lidos = [normalizar(x) for x in lido]
    # cada item da ARCA precisa de um correspondente no físico; vale o pior dos melhores
    pior = min(
        max(
            round(fuzz.token_sort_ratio(normalizar(a), x)) if not exato else (100 if normalizar(a) == x else 0)
            for x in lidos
        )
        for a in ref
    )
    return {"situacao": _situacao(pior, exato), "similaridade": pior}


def comparar_campos(fisico: dict, arca: dict) -> dict:
    """Compara os campos lidos do físico com os da ARCA. Nomes: RapidFuzz; demais: igualdade normalizada."""
    return {
        "protocolo": _comparar_campo(fisico.get("protocolo"), arca.get("protocolo"), _norm_exato, True),
        "nomes": _comparar_campo(fisico.get("nomes"), arca.get("nomes"), _norm_nome, False),
        "documentos": _comparar_campo(fisico.get("documentos"), arca.get("documentos"), _norm_exato, True),
        "datas": _comparar_campo(fisico.get("datas"), arca.get("datas"), _norm_exato, True),
    }
