"""Provedor NVIDIA (hospedado), chave por provedor, confirmação LGPD e ampliação de recortes. Sem rede real."""
import functools
import json
import logging

import cv2
import httpx
import keyring
import numpy as np
import pytest
from keyring.backend import KeyringBackend

from app import config_ia
from app.ia import limitador, servico
from app.ia.provedor import (
    URL_NVIDIA,
    IAIndisponivel,
    ProvedorAnthropic,
    ProvedorLocal,
    ProvedorNvidia,
    validar_url_nvidia,
)
from conftest import CHAVE_IA, png_bytes

ROTA = "/api/config/ia"
CH_NV = "nvapi-SEGREDO-NVIDIA-1234567890"
CH_AN = "sk-ant-SEGREDO-ANTHROPIC-1234567"
CH_LO = "chave-local-SEGREDO-123456"
OK = json.dumps({"semelhante": "sim", "motivo": "ok", "observacoes": "ok"})
IMGS = [("ARCA", b"\xff\xd8arca"), ("FISICO", b"\xff\xd8fis")]


class Cofre(KeyringBackend):
    priority = 1

    def __init__(self):
        self.dados = {}

    def get_password(self, service, username):
        return self.dados.get((service, username))

    def set_password(self, service, username, password):
        self.dados[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.dados:
            raise keyring.errors.PasswordDeleteError("ausente")
        del self.dados[(service, username)]


@pytest.fixture()
def cofre(monkeypatch, ia_env):
    antigo = keyring.get_keyring()
    falso = Cofre()
    keyring.set_keyring(falso)
    monkeypatch.delenv("ARCA_IA_API_KEY", raising=False)
    yield falso
    keyring.set_keyring(antigo)


def _resp(conteudo=OK, extra=None):
    msg = {"role": "assistant", "content": conteudo, **(extra or {})}
    return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 5, "completion_tokens": 9}})


def _nv(handler, chave=CH_NV, **kw):
    capt = []

    def h(req):
        capt.append(req)
        return handler(req)

    return ProvedorNvidia(chave, transporte=httpx.MockTransport(h), **kw), capt


# ---------- corpo e leitura ----------
def test_corpo_montado():
    prov, capt = _nv(lambda r: _resp())
    prov.analisar("SIS", "INS", IMGS)
    req = capt[0]
    assert str(req.url) == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert req.headers["authorization"] == f"Bearer {CH_NV}"
    c = json.loads(req.content)
    assert c["model"] == "moonshotai/kimi-k3.1-pro" and c["reasoning_effort"] == "low"
    assert c["seed"] == 0 and c["stream"] is False and c["temperature"] == 0 and c["max_tokens"] == 4096
    uris = [p["image_url"]["url"] for p in c["messages"][1]["content"] if p["type"] == "image_url"]
    assert len(uris) == 2 and all(u.startswith("data:image/jpeg;base64,") for u in uris)


def test_modelo_sobrescrito_por_ambiente(monkeypatch):
    monkeypatch.setenv("ARCA_IA_MODELO", "outro/modelo")
    prov, capt = _nv(lambda r: _resp())
    prov.analisar("s", "i", IMGS)
    assert json.loads(capt[0].content)["model"] == "outro/modelo"


def test_le_so_content_e_ignora_reasoning():
    prov, _ = _nv(lambda r: _resp(extra={"reasoning_content": "SEGREDO-RACIOCINIO", "reasoning": "x"}))
    assert prov.analisar("s", "i", IMGS).texto == OK


def test_so_reasoning_sem_content_e_indisponivel():
    prov, _ = _nv(lambda r: httpx.Response(200, json={"choices": [{"message": {"reasoning_content": OK}}]}))
    with pytest.raises(IAIndisponivel):
        prov.analisar("s", "i", IMGS)


@pytest.mark.parametrize("conteudo", ["", "   \n", None])
def test_content_vazio_e_indisponivel(conteudo):
    prov, _ = _nv(lambda r: _resp(conteudo, extra={"reasoning_content": OK}))
    with pytest.raises(IAIndisponivel):
        prov.analisar("s", "i", IMGS)


def test_tolera_uma_cerca_markdown():
    prov, _ = _nv(lambda r: _resp("```json\n" + OK + "\n```"))
    assert prov.analisar("s", "i", IMGS).texto == OK


# ---------- URL fixa ----------
def test_url_fixa_nao_vem_de_ambiente(monkeypatch):
    for v in ("ARCA_IA_URL_LOCAL", "ARCA_IA_URL", "ARCA_IA_URL_NVIDIA", "OPENAI_BASE_URL"):
        monkeypatch.setenv(v, "https://evil.example.com/v1")
    prov, capt = _nv(lambda r: _resp())
    prov.analisar("s", "i", IMGS)
    assert capt[0].url.host == "integrate.api.nvidia.com"


@pytest.mark.parametrize("url", [
    "http://integrate.api.nvidia.com/v1", "https://evil.com/v1", "https://integrate.api.nvidia.com.evil.com/v1",
    "https://integrate.api.nvidia.com@evil.com/v1", "https://u:p@integrate.api.nvidia.com/v1",
    "https://integrate.api.nvidia.com/v1?x=1", "https://integrate.api.nvidia.com/v1#f",
    "https://integrate.api.nvidia.com:8443/v1", "https://api.nvidia.com/v1", "", None, "ftp://integrate.api.nvidia.com",
])
def test_host_diferente_recusado(url):
    with pytest.raises(IAIndisponivel):
        validar_url_nvidia(url)
    with pytest.raises(IAIndisponivel):
        ProvedorNvidia(CH_NV, _url=url)


def test_url_constante_e_valida():
    assert validar_url_nvidia(URL_NVIDIA)[1] == "integrate.api.nvidia.com"


def test_redirect_nao_e_seguido():
    visitados = []

    def h(req):
        visitados.append(req.url.host)
        return httpx.Response(307, headers={"location": "https://evil.example.com/x"})

    prov = ProvedorNvidia(CH_NV, transporte=httpx.MockTransport(h))
    with pytest.raises(IAIndisponivel):
        prov.analisar("s", "i", IMGS)
    assert visitados == ["integrate.api.nvidia.com"]


# ---------- chave obrigatória ----------
@pytest.mark.parametrize("chave", [None, ""])
def test_chave_obrigatoria(chave):
    with pytest.raises(IAIndisponivel):
        ProvedorNvidia(chave)


def test_criar_provedor_nvidia_sem_chave_indisponivel(cofre):
    config_ia._salvar_provedor("nvidia")
    with pytest.raises(IAIndisponivel):
        servico.criar_provedor()


def test_criar_provedor_nvidia_com_chave(cofre):
    config_ia._salvar_provedor("nvidia")
    keyring.set_password(config_ia.SERVICO_COFRE, "ia-api-key-nvidia", CH_NV)
    prov = servico.criar_provedor()
    assert isinstance(prov, ProvedorNvidia) and prov.local is False and prov.modelo == "moonshotai/kimi-k3.1-pro"


# ---------- chaves por provedor ----------
def _fabricas(monkeypatch, capt):
    def h(req):
        capt.append(req.headers.get("authorization"))
        return _resp()

    t = httpx.MockTransport(h)
    monkeypatch.setattr(servico, "ProvedorNvidia", functools.partial(ProvedorNvidia, transporte=t))
    monkeypatch.setattr(servico, "ProvedorLocal", functools.partial(ProvedorLocal, transporte=t))
    monkeypatch.setenv("ARCA_IA_URL_LOCAL", "http://127.0.0.1:8000/v1")
    monkeypatch.setenv("ARCA_IA_MODELO", "m")


def _guardar(cofre):
    for p, k in (("anthropic", CH_AN), ("nvidia", CH_NV), ("local", CH_LO)):
        cofre.dados[(config_ia.SERVICO_COFRE, f"ia-api-key-{p}")] = k


def test_chaves_isoladas_no_cabecalho_enviado(cofre, monkeypatch):
    capt = []
    _fabricas(monkeypatch, capt)
    _guardar(cofre)
    for escolhido, esperado in (("nvidia", CH_NV), ("local", CH_LO)):
        config_ia._salvar_provedor(escolhido)
        servico.criar_provedor().analisar("s", "i", IMGS)
        assert capt[-1] == f"Bearer {esperado}"
    config_ia._salvar_provedor("anthropic")
    assert servico.criar_provedor()._cliente.api_key == CH_AN
    # nenhum cabeçalho carregou a chave de outro provedor
    assert capt == [f"Bearer {CH_NV}", f"Bearer {CH_LO}"]


def test_local_sem_chave_propria_nao_usa_a_de_outro(cofre, monkeypatch):
    capt = []
    _fabricas(monkeypatch, capt)
    cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key-anthropic")] = CH_AN
    cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key-nvidia")] = CH_NV
    cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key")] = CH_AN
    config_ia._salvar_provedor("local")
    servico.criar_provedor().analisar("s", "i", IMGS)
    assert capt == [None]


def test_nvidia_sem_chave_propria_nao_usa_a_da_anthropic(cofre):
    cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key-anthropic")] = CH_AN
    cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key")] = CH_AN
    config_ia._salvar_provedor("nvidia")
    assert config_ia.obter_chave_ia() is None
    with pytest.raises(IAIndisponivel):
        servico.criar_provedor()


def test_anthropic_nao_usa_a_chave_da_nvidia(cofre):
    cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key-nvidia")] = CH_NV
    assert config_ia.obter_chave_ia("anthropic") is None


def test_slot_legado_conta_como_anthropic(cofre):
    cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key")] = CH_AN
    assert config_ia.obter_chave_ia("anthropic") == CH_AN
    assert config_ia.obter_chave_ia("nvidia") is None and config_ia.obter_chave_ia("local") is None
    assert isinstance(servico.criar_provedor(), ProvedorAnthropic)


def test_ambiente_vale_para_o_provedor_escolhido(cofre, monkeypatch):
    monkeypatch.setenv("ARCA_IA_API_KEY", CH_NV)
    config_ia._salvar_provedor("nvidia")
    assert config_ia.obter_chave_ia() == CH_NV and config_ia.obter_chave_ia("anthropic") is None


def test_rotas_salvam_por_provedor_e_get_delete_do_escolhido(client, auth, cofre):
    assert client.post(ROTA, json={"provedor": "anthropic", "chave": CH_AN}, headers=auth).status_code == 200
    j = client.post(ROTA, json={"provedor": "nvidia", "chave": CH_NV}, headers=auth).json()
    assert j["provedor"] == "nvidia" and j["final"] == CH_NV[-4:] and j["origem"] == "cofre"
    assert cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key-anthropic")] == CH_AN
    assert cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key-nvidia")] == CH_NV
    d = client.delete(ROTA, headers=auth).json()
    assert d["configurada"] is False
    assert (config_ia.SERVICO_COFRE, "ia-api-key-nvidia") not in cofre.dados
    assert cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key-anthropic")] == CH_AN  # a de outro provedor fica
    assert client.post(ROTA, json={"provedor": "anthropic"}, headers=auth) .status_code == 422
    j = client.post(ROTA, json={"provedor": "anthropic", "chave": CH_AN}, headers=auth).json()
    assert j["final"] == CH_AN[-4:]


def test_delete_anthropic_remove_tambem_o_slot_legado(client, auth, cofre):
    cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key")] = CH_AN
    assert client.get(ROTA, headers=auth).json()["configurada"] is True  # migração: padrão é anthropic
    assert client.delete(ROTA, headers=auth).json()["configurada"] is False
    assert cofre.dados == {}


@pytest.mark.parametrize("chave,ok", [
    ("a" * 19, False), ("a" * 20, True), ("a" * 256, True), ("a" * 257, False),
    ("nvapi-com espaco-1234567890", False), ("nvapi-acento-çã-1234567890", False), ("nvapi-1234567890\n12345", False),
    ("semprefixo1234567890abcd", True),
])
def test_post_nvidia_validacao_da_chave(client, auth, cofre, chave, ok):
    r = client.post(ROTA, json={"provedor": "nvidia", "chave": chave}, headers=auth)
    assert r.status_code == (200 if ok else 422)
    assert chave not in r.text


def test_post_nvidia_sem_chave_422(client, auth, cofre):
    assert client.post(ROTA, json={"provedor": "nvidia"}, headers=auth).status_code == 422


# ---------- imagens ----------
def _dim(jpeg):
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    return img.shape[1], img.shape[0]


@pytest.mark.parametrize("provedor", ["nvidia", "anthropic"])
def test_recorte_pequeno_e_ampliado_em_hospedado(ia_env, provedor):
    config_ia._salvar_provedor(provedor)
    img = np.random.default_rng(2).integers(0, 255, (100, 200, 3), dtype=np.uint8)
    w, h = _dim(servico.reduzir_jpeg(img))
    assert min(w, h) == 512 and max(w, h) == 1024


def test_ampliacao_mantem_teto_de_1024_em_recorte_muito_alongado(ia_env):
    config_ia._salvar_provedor("nvidia")
    img = np.random.default_rng(2).integers(0, 255, (40, 1500, 3), dtype=np.uint8)
    w, h = _dim(servico.reduzir_jpeg(img))
    assert w == 1024 and h < 512  # teto de 1024 prevalece ("quando possível")


def test_imagem_grande_so_reduz_em_hospedado(ia_env):
    config_ia._salvar_provedor("nvidia")
    w, h = _dim(servico.reduzir_jpeg(np.zeros((2000, 3000, 3), np.uint8)))
    assert (w, h) == (1024, 683)


def test_local_nao_amplia(ia_env):
    config_ia._salvar_provedor("local")
    img = np.random.default_rng(2).integers(0, 255, (100, 200, 3), dtype=np.uint8)
    assert _dim(servico.reduzir_jpeg(img)) == (200, 100)


def test_ampliacao_via_rota_so_em_hospedado(client, auth, ia_ligada, usar_provedor):
    from conftest import ProvedorFalso

    prov = usar_provedor(ProvedorFalso(OK))
    config_ia._salvar_provedor("nvidia")
    config_ia.definir_ativa(True)  # trocar de provedor desligou a IA
    dados = {"protocolo": "2026-000001", "tipo": "carimbo", "status": "Não localizado", "confianca": "10"}
    arq = {"recorte_arca": ("a.png", png_bytes(150, 80), "image/png"), "recorte_fisico": ("b.png", png_bytes(150, 80), "image/png")}
    assert client.post("/api/ia/opiniao", data=dados, files=arq, headers=auth).status_code == 200
    assert all(min(_dim(j)) == 512 for _, j in prov.chamadas[0]["imagens"])


# ---------- LGPD / consentimento ----------
ATIVA = ROTA + "/ativa"


@pytest.mark.parametrize("provedor", ["anthropic", "nvidia"])
def test_ligar_hospedado_exige_confirmacao(client, auth, cofre, provedor):
    config_ia._salvar_provedor(provedor)
    for corpo in ({"ativa": True}, {"ativa": True, "confirmo_envio_externo": False}, {"ativa": True, "confirmo_envio_externo": "sim"}):
        assert client.put(ATIVA, json=corpo, headers=auth).status_code == 422
    assert config_ia.ia_ativa() is False
    r = client.put(ATIVA, json={"ativa": True, "confirmo_envio_externo": True}, headers=auth)
    assert r.status_code == 200 and r.json()["ativa"] is True
    assert json.loads(config_ia.ARQUIVO_CONFIG.read_text())["confirmo_envio_externo"] == provedor


def test_desligar_nao_exige_confirmacao(client, auth, cofre):
    config_ia._salvar_provedor("nvidia")
    assert client.put(ATIVA, json={"ativa": False}, headers=auth).status_code == 200


def test_local_liga_sem_confirmacao(client, auth, cofre):
    config_ia._salvar_provedor("local")
    assert client.put(ATIVA, json={"ativa": True}, headers=auth).json()["ativa"] is True
    assert "confirmo_envio_externo" not in json.loads(config_ia.ARQUIVO_CONFIG.read_text())


def test_trocar_provedor_apaga_confirmacao_e_desliga(client, auth, cofre):
    config_ia._salvar_provedor("nvidia")
    client.put(ATIVA, json={"ativa": True, "confirmo_envio_externo": True}, headers=auth)
    r = client.post(ROTA, json={"provedor": "anthropic", "chave": CH_AN}, headers=auth)
    cfg = json.loads(config_ia.ARQUIVO_CONFIG.read_text())
    assert "confirmo_envio_externo" not in cfg and r.json()["ativa"] is False
    # mesmo provedor: não mexe no interruptor
    client.put(ATIVA, json={"ativa": True, "confirmo_envio_externo": True}, headers=auth)
    client.post(ROTA, json={"provedor": "anthropic", "chave": CH_AN}, headers=auth)
    assert config_ia.ia_ativa() is True


# ---------- custo e limites ----------
def test_custo_zero_para_nvidia_mas_limites_valem(monkeypatch, ia_env):
    assert limitador.estimar_custo_brl("moonshotai/kimi-k3.1-pro", 10**6, 10**6, provedor="nvidia") == 0
    assert limitador.estimar_custo_brl("moonshotai/kimi-k3.1-pro", 10**6, 10**6) > 0
    prov, _ = _nv(lambda r: _resp())
    monkeypatch.setattr(servico, "criar_provedor", lambda: prov)
    monkeypatch.setenv("ARCA_IA_MAX_CHAMADAS_DOC", "1")
    from app.ia.limitador import LimiteIA

    esquema_ok = lambda t: json.loads(t)  # noqa: E731
    servico.executar("opiniao", "2026-1", "s", "i", IMGS, esquema_ok)
    with pytest.raises(LimiteIA):
        servico.executar("opiniao", "2026-1", "s", "i", IMGS, esquema_ok)


# ---------- falhas sem vazar ----------
@pytest.mark.parametrize("status", [429, 500, 503, 401])
def test_status_de_erro_vira_indisponivel_sem_vazar_corpo(status):
    prov, _ = _nv(lambda r: httpx.Response(status, text=f"CORPO-SECRETO {CH_NV}", headers={"x-secret": CH_NV}))
    with pytest.raises(IAIndisponivel) as e:
        prov.analisar("s", "i", IMGS)
    assert str(e.value) == "IA indisponível" and e.value.__cause__ is None and e.value.__suppress_context__
    assert "SECRETO" not in str(e.value) and CH_NV not in repr(e.value)


def test_timeout_e_sem_retentativa():
    chamadas = []

    def h(req):
        chamadas.append(1)
        raise httpx.ReadTimeout(f"lento {CH_NV}")

    prov = ProvedorNvidia(CH_NV, timeout=5, transporte=httpx.MockTransport(h))
    with pytest.raises(IAIndisponivel) as e:
        prov.analisar("s", "i", IMGS)
    assert len(chamadas) == 1 and CH_NV not in str(e.value)


def test_timeout_padrao_60(monkeypatch):
    monkeypatch.delenv("ARCA_IA_TIMEOUT_S", raising=False)
    assert ProvedorNvidia(CH_NV).timeout_s == 60.0
    monkeypatch.setenv("ARCA_IA_TIMEOUT_S", "120")
    assert ProvedorNvidia(CH_NV).timeout_s == 120.0


def test_429_na_rota_e_mensagem_generica(client, auth, ia_ligada, cofre, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    config_ia._salvar_provedor("nvidia")
    cofre.dados[(config_ia.SERVICO_COFRE, "ia-api-key-nvidia")] = CH_NV
    config_ia.definir_ativa(True)
    t = httpx.MockTransport(lambda r: httpx.Response(429, text=f"rate limit CORPO-SECRETO {CH_NV}"))
    monkeypatch.setattr(servico, "ProvedorNvidia", functools.partial(ProvedorNvidia, transporte=t))
    monkeypatch.delenv("ARCA_IA_API_KEY", raising=False)
    dados = {"protocolo": "2026-000001", "tipo": "carimbo", "status": "Não localizado", "confianca": "10"}
    arq = {"recorte_arca": ("a.png", png_bytes(), "image/png"), "recorte_fisico": ("b.png", png_bytes(), "image/png")}
    r = client.post("/api/ia/opiniao", data=dados, files=arq, headers=auth)
    assert r.status_code == 503 and r.json() == {"detail": "IA indisponível"}
    assert "SECRETO" not in r.text and CH_NV not in r.text and "retry" not in str(dict(r.headers)).lower()
    assert CH_NV not in caplog.text and "SECRETO" not in caplog.text


# ---------- segredo ----------
def test_chave_nao_aparece_em_repr_resposta_nem_get(client, auth, cofre):
    prov = ProvedorNvidia(CH_NV)
    assert CH_NV not in repr(prov) and CH_NV not in str(prov.__dict__.get("endereco"))
    r = client.post(ROTA, json={"provedor": "nvidia", "chave": CH_NV}, headers=auth)
    assert CH_NV not in r.text and CH_NV not in client.get(ROTA, headers=auth).text
    assert CH_NV not in config_ia.ARQUIVO_CONFIG.read_text()
    r = client.post(ROTA, json={"provedor": "nvidia", "chave": CH_NV + " x"}, headers=auth)
    assert r.status_code == 422 and "SEGREDO" not in r.text
