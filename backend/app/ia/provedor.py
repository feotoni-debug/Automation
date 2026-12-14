"""Interface mínima de provedor de IA + implementação Anthropic. A chave nunca sai deste módulo."""
from __future__ import annotations

import base64
import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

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
    local: bool = False  # provedor na própria máquina
    custo_zero: bool = False  # custo estimado zero (local ou serviço de teste gratuito)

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


# ---------------- Provedor local (API compatível com OpenAI: vLLM, Ollama, NIM, llama.cpp) ----------------
HOSTS_LOCAIS = {"127.0.0.1", "localhost", "::1"}
TIMEOUT_PADRAO_S, TIMEOUT_MIN_S, TIMEOUT_MAX_S = 60.0, 5.0, 300.0
_CERCA = re.compile(r"\A\s*```[A-Za-z]*[ \t]*\r?\n(.*?)\r?\n?```\s*\Z", re.DOTALL)


def timeout_configurado() -> float:
    """ARCA_IA_TIMEOUT_S: padrão 60, mínimo 5, máximo 300 (valor inválido volta ao padrão)."""
    try:
        v = float(os.environ.get("ARCA_IA_TIMEOUT_S", ""))
    except ValueError:
        return TIMEOUT_PADRAO_S
    if v != v:  # NaN
        return TIMEOUT_PADRAO_S
    return min(max(v, TIMEOUT_MIN_S), TIMEOUT_MAX_S)


def validar_url_local(url) -> tuple[str, str]:
    """Aceita só http/https em 127.0.0.1, localhost ou ::1, sem credenciais. Devolve (base, 'host:porta').
    Qualquer outra coisa => IAIndisponivel (anti-SSRF: nenhum dado sai desta máquina)."""
    try:
        if not isinstance(url, str) or not url.strip():
            raise ValueError
        u = urlsplit(url.strip())
        host, porta = u.hostname, u.port  # .port levanta ValueError se inválida
        if u.scheme not in ("http", "https") or host not in HOSTS_LOCAIS:
            raise ValueError
        if "@" in u.netloc or u.username is not None or u.password is not None or u.query or u.fragment:
            raise ValueError
    except ValueError:
        raise IAIndisponivel() from None
    h = f"[{host}]" if ":" in host else host
    endereco = f"{h}:{porta}" if porta else h
    return f"{u.scheme}://{endereco}{u.path.rstrip('/')}", endereco


def _sem_cerca(texto: str) -> str:
    """Remove UMA cerca markdown envolvendo todo o texto; qualquer outra coisa fica para o esquema estrito."""
    m = _CERCA.match(texto)
    if m and "```" not in m.group(1):
        return m.group(1)
    return texto


class ProvedorOpenAICompat(ProvedorIA):
    """Base comum para APIs compatíveis com OpenAI (/chat/completions). Subclasses definem URL, chave e extras."""

    max_tokens = MAX_TOKENS_SAIDA
    extras: dict = {}

    def __init__(self, base: str, endereco: str, modelo, chave: str | None, timeout: float | None, transporte):
        if not isinstance(modelo, str) or not modelo.strip():
            raise IAIndisponivel()
        self._base, self.endereco = base, endereco
        self.modelo = modelo.strip()
        self._chave = chave or None
        self.timeout_s = timeout if timeout is not None else timeout_configurado()
        self._transporte = transporte

    def __repr__(self) -> str:  # nunca expor chave nem URL completa
        return f"{type(self).__name__}(modelo={self.modelo!r}, endereco={self.endereco!r})"

    def analisar(self, sistema, instrucao, imagens):
        import httpx

        conteudo: list[dict] = [{"type": "text", "text": instrucao}]
        for rotulo, jpeg in imagens:
            conteudo.append({"type": "text", "text": f"{rotulo}:"})
            uri = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
            conteudo.append({"type": "image_url", "image_url": {"url": uri}})
        corpo = {
            "model": self.modelo,
            "max_tokens": self.max_tokens,
            "temperature": 0,
            **self.extras,
            "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": conteudo}],
        }
        cab = {"Authorization": f"Bearer {self._chave}"} if self._chave else {}
        try:
            with httpx.Client(timeout=self.timeout_s, follow_redirects=False, transport=self._transporte) as c:
                r = c.post(self._base + "/chat/completions", json=corpo, headers=cab)
            if r.status_code != 200:
                raise ValueError
            dados = r.json()
            # Só message.content: reasoning/reasoning_content (raciocínio do modelo) nunca é lido.
            texto = dados["choices"][0]["message"]["content"]
            if not isinstance(texto, str) or not texto.strip():
                raise ValueError
            uso = dados.get("usage") if isinstance(dados.get("usage"), dict) else {}
            ent, sai = uso.get("prompt_tokens", 0), uso.get("completion_tokens", 0)
            ent = ent if isinstance(ent, int) and not isinstance(ent, bool) and ent >= 0 else 0
            sai = sai if isinstance(sai, int) and not isinstance(sai, bool) and sai >= 0 else 0
            return RespostaProvedor(_sem_cerca(texto), ent, sai)
        except Exception:  # noqa: BLE001 - mensagens podem conter segredo: descartadas
            raise IAIndisponivel() from None


class ProvedorLocal(ProvedorOpenAICompat):
    local = True
    custo_zero = True

    def __init__(self, url, modelo: str, chave: str | None = None, timeout: float | None = None, transporte=None):
        base, endereco = validar_url_local(url)
        super().__init__(base, endereco, modelo, chave, timeout, transporte)


# ---------------- Provedor NVIDIA (hospedado, API compatível com OpenAI) ----------------
URL_NVIDIA = "https://integrate.api.nvidia.com/v1"  # FIXA: não vem de ambiente nem da tela
HOST_NVIDIA = "integrate.api.nvidia.com"
MODELO_PADRAO_NVIDIA = "moonshotai/kimi-k3.1-pro"
MAX_TOKENS_NVIDIA = 4096  # o raciocínio do modelo também consome tokens


def validar_url_nvidia(url) -> tuple[str, str]:
    """Allowlist exata: https, host integrate.api.nvidia.com (porta padrão), sem credenciais/query/fragmento."""
    try:
        if not isinstance(url, str) or not url.strip() or url != url.strip():
            raise ValueError
        u = urlsplit(url)
        host, porta = u.hostname, u.port
        if u.scheme != "https" or host != HOST_NVIDIA or porta not in (None, 443):
            raise ValueError
        if "@" in u.netloc or u.username is not None or u.password is not None or u.query or u.fragment:
            raise ValueError
    except ValueError:
        raise IAIndisponivel() from None
    return f"https://{HOST_NVIDIA}{u.path.rstrip('/')}", HOST_NVIDIA


def modelo_nvidia_configurado() -> str:
    return os.environ.get("ARCA_IA_MODELO", "").strip() or MODELO_PADRAO_NVIDIA


class ProvedorNvidia(ProvedorOpenAICompat):
    custo_zero = True  # uso de teste (API Trial): custo estimado zero; limites por hora/documento continuam
    max_tokens = MAX_TOKENS_NVIDIA
    extras = {"reasoning_effort": "low", "seed": 0, "stream": False}

    def __init__(self, chave, modelo: str | None = None, timeout: float | None = None, transporte=None, _url: str = URL_NVIDIA):
        if not isinstance(chave, str) or not chave:  # chave obrigatória
            raise IAIndisponivel()
        base, endereco = validar_url_nvidia(_url)
        super().__init__(base, endereco, modelo or modelo_nvidia_configurado(), chave, timeout, transporte)
