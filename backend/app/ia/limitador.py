"""Tetos de uso da IA: por hora, por documento e diário (R$). Só em memória; nunca guarda conteúdo."""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from datetime import date

# Preço em USD por 1 milhão de tokens: (entrada, saída). AJUSTE AQUI conforme a tabela do provedor.
PRECO_USD_POR_MTOK: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (1.0, 5.0),
    "claude-sonnet-5-5": (3.0, 15.0),
    "claude-opus-5-5": (5.0, 25.0),
}
USD_BRL = 6.0  # cotação de referência para a estimativa; ajuste quando necessário


class LimiteIA(Exception):
    def __init__(self, tipo: str):
        super().__init__(tipo)
        self.tipo = tipo  # "por hora" | "por documento" | "diário"

    @property
    def mensagem(self) -> str:
        return f"Limite de uso da IA atingido ({self.tipo}). O sistema segue funcionando normalmente sem a IA."


def _num(nome: str, padrao, tipo):
    try:
        v = tipo(os.environ.get(nome, ""))
        return v if v >= 0 else padrao
    except ValueError:
        return padrao


def max_chamadas_hora() -> int:
    return _num("ARCA_IA_MAX_CHAMADAS_HORA", 60, int)


def max_chamadas_doc() -> int:
    return _num("ARCA_IA_MAX_CHAMADAS_DOC", 20, int)


def teto_diario_brl() -> float:
    return _num("ARCA_IA_TETO_DIARIO_BRL", 20.0, float)


PROVEDORES_CUSTO_ZERO = {"nvidia"}  # serviço de teste (API Trial): custo estimado zero


def estimar_custo_brl(modelo: str, tokens_entrada: int, tokens_saida: int, local: bool = False, provedor: str | None = None) -> float:
    if local or provedor in PROVEDORES_CUSTO_ZERO:
        return 0.0  # modelo na própria máquina (ou serviço de teste gratuito): custo zero
    p_in, p_out = PRECO_USD_POR_MTOK.get(modelo) or max(PRECO_USD_POR_MTOK.values())  # desconhecido: o mais caro
    return (tokens_entrada * p_in + tokens_saida * p_out) / 1_000_000 * USD_BRL


_lock = threading.Lock()
_horas: deque[float] = deque()
_por_doc: dict[str, int] = defaultdict(int)
_gasto: dict[date, float] = defaultdict(float)


def resetar() -> None:
    with _lock:
        _horas.clear()
        _por_doc.clear()
        _gasto.clear()


def reservar(documento: str) -> None:
    """Confere os tetos e, se couber, conta a chamada. Levanta LimiteIA ao estourar."""
    agora = time.time()
    hoje = date.today()
    with _lock:
        while _horas and agora - _horas[0] > 3600:
            _horas.popleft()
        if len(_horas) >= max_chamadas_hora():
            raise LimiteIA("por hora")
        if _por_doc[documento] >= max_chamadas_doc():
            raise LimiteIA("por documento")
        if _gasto[hoje] >= teto_diario_brl():
            raise LimiteIA("diário")
        _horas.append(agora)
        _por_doc[documento] += 1


def registrar_custo(brl: float) -> None:
    with _lock:
        _gasto[date.today()] += brl
