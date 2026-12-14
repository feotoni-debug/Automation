"""Interface mínima de provedor de IA + implementação Anthropic. A chave nunca sai deste módulo."""
from __future__ import annotations

import base64
import os
from dataclasses import dataclass

MODELO_PADRAO = "claude-haiku-5-5"
MAX_TOKENS_SAIDA = 600


def modelo_configurado() -> str:
    return os.environ.get("ARCA_IA_MODELO", "").strip() or MODELO_PADRAO


class IAIndisponivel(Exception):
    """Falha do provedor (rede, timeout, chave, formato). Sem detalhes: nada de segredo na mensagem."""

    def __init__(self) -> None:
        super().__init__("IA indisponível")


@dataclass(frozen=True)
class RespostaProvedor:
    texto: str
    tokens_entrada: int
    tokens_saida: int


class ProvedorIA:
    """Contrato para trocar de provedor (e para testes usarem um provedor falso)."""

    modelo: str = MODELO_PADRAO

    def analisar(self, sistema: str, instrucao: str, imagens: list[tuple[str, bytes]]) -> RespostaProvedor:
        """Envia `imagens` [(rótulo, JPEG)] e devolve o texto bruto + tokens usados. Levanta IAIndisponivel."""
        raise NotImplementedError


class ProvedorAnthropic(ProvedorIA):
    def __init__(self, chave: str, modelo: str | None = None, cliente=None, timeout: float = 30.0):
        self.modelo = modelo or modelo_configurado()
        if cliente is None:
            import anthropic

            # max_retries=0: sem retentativa automática; timeout por chamada.
            cliente = anthropic.Anthropic(api_key=chave, timeout=timeout, max_retries=0)
        self._cliente = cliente

    def __repr__(self) -> str:  # nunca expor a chave em repr/log
        return f"ProvedorAnthropic(modelo={self.modelo!r})"

    def analisar(self, sistema, instrucao, imagens):
        conteudo: list[dict] = [{"type": "text", "text": instrucao}]
        for rotulo, jpeg in imagens:
            conteudo.append({"type": "text", "text": f"{rotulo}:"})
            conteudo.append({
                "type": "image",
                "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode("ascii")},
            })
        try:
            resp = self._cliente.messages.create(
                model=self.modelo,
                max_tokens=MAX_TOKENS_SAIDA,
                system=sistema,
                messages=[{"role": "user", "content": conteudo}],
            )
            texto = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
            return RespostaProvedor(texto, int(resp.usage.input_tokens), int(resp.usage.output_tokens))
        except Exception:  # noqa: BLE001 - o texto da exceção pode conter segredo: descartado
            raise IAIndisponivel() from None
