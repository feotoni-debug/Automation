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

PROVEDORES = {
    "anthropic": "Anthropic",
    "nvidia": "NVIDIA (hospedado)",
    "local": "Local (compatível com OpenAI)",
}  # fácil de estender: chave interna -> rótulo
HOSPEDADOS = frozenset({"anthropic", "nvidia"})  # a imagem sai desta máquina: exige confirmação do dono
PROVEDOR_PADRAO = "anthropic"
ARQUIVO_CONFIG = Path(__file__).resolve().parents[1] / "ia_config.json"
SERVICO_COFRE = "ARCA-Automation"
USUARIO_COFRE_LEGADO = "ia-api-key"  # slot único antigo: conta como chave da Anthropic
PREFIXO_USUARIO_COFRE = "ia-api-key-"  # + provedor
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


def _gravar(dados: dict) -> None:
    ARQUIVO_CONFIG.write_text(json.dumps(dados), encoding="utf-8")


def _salvar_provedor(provedor: str) -> None:
    dados = _ler_config()
    if provedor != _provedor_salvo():
        # Trocar de provedor apaga a confirmação de envio externo; num hospedado, a IA volta desligada.
        dados.pop("confirmo_envio_externo", None)
        if provedor in HOSPEDADOS:
            dados["ativa"] = False
    _gravar({**dados, "provedor": provedor})


def ia_ativa() -> bool:
    """Interruptor geral da IA (Configurações). DESLIGADO por padrão."""
    return _ler_config().get("ativa") is True


def definir_ativa(ativa: bool, confirmo_envio_externo: bool = False) -> None:
    dados = {**_ler_config(), "ativa": bool(ativa)}
    if ativa and confirmo_envio_externo:
        dados["confirmo_envio_externo"] = _provedor_salvo()
    _gravar(dados)


def _chave_ambiente() -> str | None:
    return os.environ.get(VAR_AMBIENTE) or None


def _usuario_cofre(provedor: str) -> str:
    return PREFIXO_USUARIO_COFRE + provedor


def _ler_cofre(usuario: str) -> str | None:
    try:
        return keyring.get_password(SERVICO_COFRE, usuario) or None
    except Exception:  # noqa: BLE001 - nunca propagar texto que possa conter segredo
        return None


def _chave_cofre(provedor: str | None = None) -> str | None:
    """Chave do provedor no cofre (uma por provedor). O slot legado conta como Anthropic."""
    provedor = provedor or _provedor_salvo()
    chave = _ler_cofre(_usuario_cofre(provedor))
    if chave is None and provedor == "anthropic":
        chave = _ler_cofre(USUARIO_COFRE_LEGADO)
    return chave


def obter_chave_ia(provedor: str | None = None) -> str | None:
    """Uso interno. Cada provedor só enxerga a PRÓPRIA chave; a variável de ambiente vale para o escolhido.
    Nunca expor o retorno em rota, log ou exceção."""
    escolhido = _provedor_salvo()
    provedor = provedor or escolhido
    return (_chave_ambiente() if provedor == escolhido else None) or _chave_cofre(provedor)


def _validar(dados) -> tuple[str, str | None]:
    if not isinstance(dados, dict):
        raise _erro_validacao()
    provedor, chave = dados.get("provedor"), dados.get("chave")
    if not isinstance(provedor, str) or provedor not in PROVEDORES:
        raise _erro_validacao()
    if provedor == "local" and chave in (None, ""):
        return provedor, None  # chave é opcional no provedor local
    minimo = 1 if provedor == "local" else TAM_MIN  # sem exigir prefixo (ex.: nvapi-)
    if not isinstance(chave, str) or not (minimo <= len(chave) <= TAM_MAX):
        raise _erro_validacao()
    if not _ASCII_IMPRIMIVEL.fullmatch(chave):
        raise _erro_validacao()
    return provedor, chave


def _estado() -> dict:
    if (chave := _chave_ambiente()) is not None:
        origem = "ambiente"
    elif (chave := _chave_cofre(_provedor_salvo())) is not None:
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
                keyring.set_password(SERVICO_COFRE, _usuario_cofre(provedor), chave)
            _salvar_provedor(provedor)
        except Exception:  # noqa: BLE001 - mensagem genérica, sem eco da chave
            raise _erro_cofre() from None
        return _estado()

    @router.put("/ativa")
    def alternar(dados=Body(default=None)):
        if not isinstance(dados, dict) or not isinstance(dados.get("ativa"), bool):
            raise _erro_validacao()
        confirmo = dados.get("confirmo_envio_externo", False)
        if not isinstance(confirmo, bool):
            raise _erro_validacao()
        if dados["ativa"] and _provedor_salvo() in HOSPEDADOS and confirmo is not True:
            raise _erro_validacao()  # LGPD: ligar um provedor hospedado exige confirmação explícita
        try:
            definir_ativa(dados["ativa"], confirmo and _provedor_salvo() in HOSPEDADOS)
        except OSError:
            raise _erro_cofre() from None
        return _estado()

    @router.delete("")
    def remover():
        provedor = _provedor_salvo()
        usuarios = [_usuario_cofre(provedor)] + ([USUARIO_COFRE_LEGADO] if provedor == "anthropic" else [])
        try:
            for usuario in usuarios:
                if _ler_cofre(usuario) is not None:
                    keyring.delete_password(SERVICO_COFRE, usuario)
        except Exception:  # noqa: BLE001
            raise _erro_cofre() from None
        return _estado()

    return router
