"""Log de uso: só protocolo, função, duração, resultado e tokens. Sem conteúdo nem dados pessoais."""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

ARQUIVO_LOG = Path(__file__).resolve().parents[2] / "ia_uso.log"  # ignorado no git
PADRAO_PROTOCOLO = re.compile(r"\d{4}-\d{6}")
log = logging.getLogger("arca.ia")


def protocolo_seguro(valor: str | None) -> str:
    """Protocolo só se estiver no formato AAAA-NNNNNN; caso contrário "-" (evita injeção de linha no log)."""
    return valor if isinstance(valor, str) and PADRAO_PROTOCOLO.fullmatch(valor) else "-"


def registrar(protocolo: str, funcao: str, duracao_ms: int, resultado: str, tokens_entrada: int = 0, tokens_saida: int = 0) -> None:
    linha = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "protocolo": protocolo,
        "funcao": funcao,
        "duracao_ms": int(duracao_ms),
        "resultado": resultado,
        "tokens_entrada": int(tokens_entrada),
        "tokens_saida": int(tokens_saida),
    }
    try:
        with ARQUIVO_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    except OSError:
        log.warning("não foi possível gravar o log de uso da IA")
