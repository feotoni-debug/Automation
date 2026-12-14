"""
Chave da API de IA do dono — guardada fora do repositório.

- A chave vai para o cofre do sistema (keyring; Credential Manager no Windows).
- Só o provedor escolhido fica num JSON pequeno (backend/ia_config.json, ignorado no git).
- ARCA_IA_API_KEY, se definida, tem prioridade sobre o cofre.
- A chave nunca é logada nem devolvida: as rotas só informam provedor, final (4 últimos) e origem.
"""
import json
import os
import re
from pathlib import Path

import keyring
from fastapi import APIRouter, Body, Depends, HTTPException

PROVEDORES = {"anthropic": "Anthropic", "local": "Local (compatível com OpenAI)"}  # fácil de estender: chave interna -> rótulo
PROVEDOR_PADRAO = "anthropic"
ARQUIVO_CONFIG = Path(__file__).resolve().parents[1] / "ia_config.json"
SERVICO_COFRE = "ARCA-Automation"
USUARIO_COFRE = "ia-api-key"
VAR_AMBIENTE = "ARCA_IA_API_KEY"
TAM_MIN, TAM_MAX = 20, 256
_ASCII_IMPRIMIVEL = re.compile(r"[\x21-\x7e]+")  # sem espaços, quebras ou controle


def _erro_validacao() -> HTTPException:
    return HTTPException(status_code=422, detail="Dados inválidos.")


def _erro_cofre() -> HTTPException:
    return HTTPException(status_code=500, detail="Não foi possível acessar o cofre de credenciais.")


def _ler_config() -> dict:
    try:
        dados = json.loads(ARQUIVO_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def _provedor_salvo() -> str:
    p = _ler_config().get("provedor")
    return p if p in PROVEDORES else PROVEDOR_PADRAO


def provedor_escolhido() -> str:
    return _provedor_salvo()


def _salvar_provedor(provedor: str) -> None:
    ARQUIVO_CONFIG.write_text(json.dumps({**_ler_config(), "provedor": provedor}), encoding="utf-8")


def ia_ativa() -> bool:
    """Interruptor geral da IA (Configurações). DESLIGADO por padrão."""
    return _ler_config().get("ativa") is True


def definir_ativa(ativa: bool) -> None:
    ARQUIVO_CONFIG.write_text(json.dumps({**_ler_config(), "ativa": bool(ativa)}), encoding="utf-8")


def _chave_ambiente() -> str | None:
    return os.environ.get(VAR_AMBIENTE) or None


def _chave_cofre() -> str | None:
    try:
        return keyring.get_password(SERVICO_COFRE, USUARIO_COFRE)
    except Exception:  # noqa: BLE001 - nunca propagar texto que possa conter segredo
        return None


def obter_chave_ia() -> str | None:
    """Uso interno (futura integração). Nunca expor o retorno em rota, log ou exceção."""
    return _chave_ambiente() or _chave_cofre()


def _validar(dados) -> tuple[str, str | None]:
    if not isinstance(dados, dict):
        raise _erro_validacao()
    provedor, chave = dados.get("provedor"), dados.get("chave")
    if not isinstance(provedor, str) or provedor not in PROVEDORES:
        raise _erro_validacao()
    if provedor == "local" and chave in (None, ""):
        return provedor, None  # chave é opcional no provedor local
    minimo = TAM_MIN if provedor == "anthropic" else 1
    if not isinstance(chave, str) or not (minimo <= len(chave) <= TAM_MAX):
        raise _erro_validacao()
    if not _ASCII_IMPRIMIVEL.fullmatch(chave):
        raise _erro_validacao()
    return provedor, chave


def _estado() -> dict:
    if (chave := _chave_ambiente()) is not None:
        origem = "ambiente"
    elif (chave := _chave_cofre()) is not None:
        origem = "cofre"
    else:
        chave, origem = None, None
    estado = {
        "provedor": _provedor_salvo(),
        "configurada": chave is not None,
        "final": chave[-4:] if chave else None,
        "origem": origem,
        "ativa": ia_ativa(),
    }
    if estado["provedor"] == "local":
        from .ia.provedor import validar_url_local
        from .ia.provedor import IAIndisponivel

        try:  # só host:porta; a URL completa nunca sai
            endereco = validar_url_local(os.environ.get("ARCA_IA_URL_LOCAL", ""))[1]
        except IAIndisponivel:
            endereco = None
        estado["pronto"] = endereco is not None
        estado["endereco"] = endereco
    return estado


def criar_router(exigir_token) -> APIRouter:
    router = APIRouter(prefix="/api/config/ia", dependencies=[Depends(exigir_token)])

    @router.get("")
    def obter():
        return _estado()

    @router.post("")
    def salvar(dados=Body(default=None)):
        provedor, chave = _validar(dados)
        try:
            if chave is not None:
                keyring.set_password(SERVICO_COFRE, USUARIO_COFRE, chave)
            _salvar_provedor(provedor)
        except Exception:  # noqa: BLE001 - mensagem genérica, sem eco da chave
            raise _erro_cofre() from None
        return _estado()

    @router.put("/ativa")
    def alternar(dados=Body(default=None)):
        if not isinstance(dados, dict) or not isinstance(dados.get("ativa"), bool):
            raise _erro_validacao()
        try:
            definir_ativa(dados["ativa"])
        except OSError:
            raise _erro_cofre() from None
        return _estado()

    @router.delete("")
    def remover():
        try:
            if _chave_cofre() is not None:
                keyring.delete_password(SERVICO_COFRE, USUARIO_COFRE)
        except Exception:  # noqa: BLE001
            raise _erro_cofre() from None
        return _estado()

    return router
