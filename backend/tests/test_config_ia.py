import json

import keyring
import pytest
from keyring.backend import KeyringBackend

from app import config_ia

CHAVE = "sk-ant-api03-SEGREDO1234567890abcd"
ROTA = "/api/config/ia"


class CofreFalso(KeyringBackend):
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


@pytest.fixture(autouse=True)
def cofre(monkeypatch, tmp_path):
    """Nunca toca o cofre real nem o JSON real do backend."""
    antigo = keyring.get_keyring()
    falso = CofreFalso()
    keyring.set_keyring(falso)
    monkeypatch.setattr(config_ia, "ARQUIVO_CONFIG", tmp_path / "ia_config.json")
    monkeypatch.delenv("ARCA_IA_API_KEY", raising=False)
    yield falso
    keyring.set_keyring(antigo)


def _sem_chave(resp):
    assert CHAVE not in resp.text
    assert "SEGREDO" not in resp.text


@pytest.mark.parametrize("metodo", ["get", "post", "delete"])
def test_sem_token_401(client, metodo):
    r = getattr(client, metodo)(ROTA)
    assert r.status_code == 401


def test_get_sem_chave(client, auth):
    r = client.get(ROTA, headers=auth)
    assert r.status_code == 200
    assert r.json() == {"provedor": "anthropic", "configurada": False, "final": None, "origem": None, "ativa": False}


def test_salvar_e_get_so_mostra_final(client, auth, cofre):
    r = client.post(ROTA, headers=auth, json={"provedor": "anthropic", "chave": CHAVE})
    assert r.status_code == 200
    _sem_chave(r)
    g = client.get(ROTA, headers=auth)
    assert g.json() == {"provedor": "anthropic", "configurada": True, "final": "abcd", "origem": "cofre", "ativa": False}
    _sem_chave(g)
    assert config_ia.obter_chave_ia() == CHAVE
    assert CHAVE not in config_ia.ARQUIVO_CONFIG.read_text()
    assert json.loads(config_ia.ARQUIVO_CONFIG.read_text()) == {"provedor": "anthropic"}


def test_delete_remove(client, auth):
    client.post(ROTA, headers=auth, json={"provedor": "anthropic", "chave": CHAVE})
    d = client.delete(ROTA, headers=auth)
    assert d.status_code == 200
    _sem_chave(d)
    assert client.get(ROTA, headers=auth).json()["configurada"] is False
    assert config_ia.obter_chave_ia() is None
    # idempotente
    assert client.delete(ROTA, headers=auth).status_code == 200


def test_ambiente_tem_prioridade(client, auth, monkeypatch):
    client.post(ROTA, headers=auth, json={"provedor": "anthropic", "chave": CHAVE})
    monkeypatch.setenv("ARCA_IA_API_KEY", "x" * 30 + "wxyz")
    g = client.get(ROTA, headers=auth).json()
    assert g["origem"] == "ambiente" and g["final"] == "wxyz" and g["configurada"] is True
    assert config_ia.obter_chave_ia() == "x" * 30 + "wxyz"


@pytest.mark.parametrize(
    "corpo",
    [
        {"provedor": "inexistente", "chave": CHAVE},
        {"provedor": "anthropic", "chave": "curta-SEGREDO"},
        {"provedor": "anthropic", "chave": "a" * 257},
        {"provedor": "anthropic", "chave": CHAVE + "\nextra"},
        {"provedor": "anthropic", "chave": CHAVE + "\r\n"},
        {"provedor": "anthropic", "chave": "sk-ant-SEGREDO com espaco 123456"},
        {"provedor": "anthropic", "chave": "sk-ant-SEGREDO-çãoé-1234567890"},
        {"provedor": "anthropic", "chave": 12345678901234567890},
        {"provedor": "anthropic"},
        {"chave": CHAVE},
        ["sk-ant-api03-SEGREDO1234567890abcd"],
    ],
)
def test_422_sem_eco_da_chave(client, auth, corpo):
    r = client.post(ROTA, headers=auth, json=corpo)
    assert r.status_code == 422
    assert "SEGREDO" not in r.text
    assert "input" not in r.text
    assert config_ia.obter_chave_ia() is None


def test_422_json_malformado_sem_eco(client, auth):
    r = client.post(
        ROTA,
        headers={**auth, "Content-Type": "application/json"},
        content='{"provedor": "anthropic", "chave": "SEGREDO1234567890abcd1234" ',
    )
    assert r.status_code == 422
    assert "SEGREDO" not in r.text


def test_falha_do_cofre_nao_vaza(client, auth, monkeypatch):
    def quebra(*a, **k):
        raise RuntimeError(f"falhou com {CHAVE}")

    monkeypatch.setattr(keyring, "set_password", quebra)
    r = client.post(ROTA, headers=auth, json={"provedor": "anthropic", "chave": CHAVE})
    assert r.status_code == 500
    _sem_chave(r)
