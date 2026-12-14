"""Limites de entrada (A3): tamanho, páginas e pixels. Mensagens genéricas, sem eco de exceções."""
from __future__ import annotations

import logging

MAX_BYTES = 25 * 1024 * 1024
MAX_PAGINAS = 50
MAX_PIXELS_PAGINA = 40_000_000  # A4 a 150 dpi tem ~2,2 Mpx
MAX_PIXELS_IMAGEM = 100_000_000
# Teto do decodificador do cv2 (OPENCV_IO_MAX_IMAGE_PIXELS, definido em app/__init__ antes do import).
PIXELS_OPENCV = 50_000_000

MSG_LIMITE = "Arquivo acima dos limites permitidos (25 MB, 50 páginas, resolução máxima)."
MSG_ARQUIVO_INVALIDO = "Não foi possível processar o arquivo enviado."

log = logging.getLogger("arca.entrada")


class ErroEntrada(ValueError):
    """Erro de entrada com mensagem segura para o cliente."""

    status = 422

    def __init__(self, mensagem: str = MSG_ARQUIVO_INVALIDO):
        super().__init__(mensagem)
        self.mensagem = mensagem


class LimiteExcedido(ErroEntrada):
    def __init__(self, status: int = 422):
        super().__init__(MSG_LIMITE)
        self.status = status


def checar_pixels(largura: float, altura: float) -> None:
    if largura * altura > MAX_PIXELS_PAGINA:
        raise LimiteExcedido(422)
