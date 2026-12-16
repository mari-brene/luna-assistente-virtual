"""Web Push sem SDK: criptografia RFC 8291, JWT VAPID e disparo dos lembretes vencidos."""

import json
import struct
from datetime import datetime, timedelta

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from luna import push
from luna.armazenamento import Inscricao, repositorio_inscricoes, repositorio_lembretes
from luna.avisos import disparar_vencidos
from luna.core.relogio import fuso
from luna.push import _hkdf, _ponto, b64url, de_b64url


class Navegador:
    """Faz o papel do navegador: tem as chaves da inscrição e decifra o que chega."""

    def __init__(self, endpoint="https://fcm.googleapis.com/fcm/send/abc123", usuario="ana"):
        self.privada = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"0123456789abcdef"
        self.inscricao = Inscricao(endpoint, b64url(_ponto(self.privada.public_key())), b64url(self.auth), usuario)

    def decifrar(self, corpo: bytes) -> bytes:
        sal, rs, idlen = corpo[:16], *struct.unpack("!IB", corpo[16:21])
        as_publica = corpo[21:21 + idlen]
        assert rs == 4096 and idlen == 65
        segredo = self.privada.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_publica))
        ua = _ponto(self.privada.public_key())
        ikm = _hkdf(self.auth, segredo, b"WebPush: info\x00" + ua + as_publica, 32)
        cek = _hkdf(sal, ikm, b"Content-Encoding: aes128gcm\x00", 16)
        nonce = _hkdf(sal, ikm, b"Content-Encoding: nonce\x00", 12)
        claro = AESGCM(cek).decrypt(nonce, corpo[21 + idlen:], None)
        assert claro.endswith(b"\x02")
        return claro[:-1]


@pytest.fixture
def vapid(monkeypatch):
    chave = push.gerar_chave_privada()
    monkeypatch.setenv("VAPID_PRIVATE_KEY", chave)
    monkeypatch.setenv("VAPID_SUBJECT", "mailto:teste@luna.dev")
    return chave


def test_sem_chave_push_fica_desligado(monkeypatch):
    monkeypatch.delenv("VAPID_PRIVATE_KEY", raising=False)
    assert push.chave_publica() is None
    assert disparar_vencidos() == 0


def test_chave_publica_derivada_da_privada(vapid):
    publica = de_b64url(push.chave_publica())
    assert len(publica) == 65 and publica[0] == 4


def test_criptografia_ida_e_volta():
    nav = Navegador()
    corpo = push.criptografar('{"corpo": "pagar o boleto ✅"}'.encode(), nav.inscricao.p256dh, nav.inscricao.auth)
    assert json.loads(nav.decifrar(corpo)) == {"corpo": "pagar o boleto ✅"}
    # cada envio usa chave efêmera e sal novos
    assert corpo[:16] != push.criptografar(b"x", nav.inscricao.p256dh, nav.inscricao.auth)[:16]


def test_criptografia_rejeita_chaves_invalidas():
    with pytest.raises(push.ErroPush):
        push.criptografar(b"x", b64url(b"curta"), b64url(b"0" * 16))


def test_jwt_vapid_assinado_e_valido(vapid):
    endpoint = "https://fcm.googleapis.com/fcm/send/abc"
    jwt = push._jwt_vapid(endpoint, push.chave_privada(), agora=1_000_000)
    cab, corpo, assinatura = jwt.split(".")
    dados = json.loads(de_b64url(corpo))
    assert json.loads(de_b64url(cab)) == {"typ": "JWT", "alg": "ES256"}
    assert dados == {"aud": "https://fcm.googleapis.com", "exp": 1_000_000 + 12 * 3600, "sub": "mailto:teste@luna.dev"}
    bruto = de_b64url(assinatura)
    der = encode_dss_signature(int.from_bytes(bruto[:32], "big"), int.from_bytes(bruto[32:], "big"))
    push.chave_privada().public_key().verify(der, f"{cab}.{corpo}".encode(), ec.ECDSA(hashes.SHA256()))
    with pytest.raises(InvalidSignature):
        push.chave_privada().public_key().verify(der, b"adulterado", ec.ECDSA(hashes.SHA256()))


@pytest.mark.parametrize("endpoint, ok", [
    ("https://fcm.googleapis.com/fcm/send/x", True),
    ("https://updates.push.services.mozilla.com/wpush/v2/x", True),
    ("https://web.push.apple.com/QGk", True),
    ("https://wns2-bl2p.notify.windows.com/w/?token=x", True),
    ("http://fcm.googleapis.com/fcm/send/x", False),
    ("https://evil.com/fcm.googleapis.com", False),
    ("https://fcm.googleapis.com.evil.com/x", False),
    ("https://169.254.169.254/latest", False),
])
def test_so_servicos_de_push_conhecidos(endpoint, ok):
    assert push.endpoint_permitido(endpoint) is ok


class ServicoPushFalso:
    def __init__(self, navegadores, status=201):
        self.navegadores = {n.inscricao.endpoint: n for n in navegadores}
        self.status = status
        self.recebidas: list[tuple[str, dict, dict]] = []

    def __call__(self, url, data=None, headers=None, timeout=None):
        assert timeout and headers["Content-Encoding"] == "aes128gcm" and headers["TTL"]
        assert headers["Authorization"].startswith("vapid t=") and f"k={push.chave_publica()}" in headers["Authorization"]
        self.recebidas.append((url, json.loads(self.navegadores[url].decifrar(data)), headers))
        return type("R", (), {"status_code": self.status(url) if callable(self.status) else self.status})()


def _lembrete_vencido(usuario="ana", texto="pagar o boleto"):
    base = datetime.now(fuso()) - timedelta(minutes=1)
    repositorio_lembretes().adicionar(usuario, texto, base)


def test_dispara_vencidos_para_todos_os_aparelhos(vapid, monkeypatch):
    celular, pc = Navegador(), Navegador("https://updates.push.services.mozilla.com/wpush/v2/pc")
    outra = Navegador("https://fcm.googleapis.com/fcm/send/bia", usuario="bia")
    for n in (celular, pc, outra):
        repositorio_inscricoes().salvar(n.inscricao)
    servico = ServicoPushFalso([celular, pc, outra])
    monkeypatch.setattr("requests.post", servico)
    _lembrete_vencido()
    repositorio_lembretes().adicionar("ana", "futuro", datetime.now(fuso()) + timedelta(hours=1))

    assert disparar_vencidos() == 2
    assert sorted(u for u, _, _ in servico.recebidas) == sorted([celular.inscricao.endpoint, pc.inscricao.endpoint])
    assert servico.recebidas[0][1]["corpo"] == "pagar o boleto"
    assert servico.recebidas[0][1]["url"] == "/?comando=ver%20lembretes"
    assert disparar_vencidos() == 0  # já avisado: não repete
    assert [l.avisado for l in repositorio_lembretes().listar("ana")] == [True, False]


def test_inscricao_morta_e_apagada(vapid, monkeypatch):
    viva, morta = Navegador(), Navegador("https://fcm.googleapis.com/fcm/send/morta")
    for n in (viva, morta):
        repositorio_inscricoes().salvar(n.inscricao)
    monkeypatch.setattr("requests.post", ServicoPushFalso([viva, morta], status=lambda u: 410 if "morta" in u else 201))
    _lembrete_vencido()
    assert disparar_vencidos() == 1
    assert [i.endpoint for i in repositorio_inscricoes().listar("ana")] == [viva.inscricao.endpoint]


def test_falha_no_servico_nao_trava_os_outros(vapid, monkeypatch):
    nav = Navegador()
    repositorio_inscricoes().salvar(nav.inscricao)

    def sem_rede(*a, **k):
        import requests
        raise requests.ConnectionError("caiu")
    monkeypatch.setattr("requests.post", sem_rede)
    _lembrete_vencido()
    assert disparar_vencidos() == 0
    assert repositorio_lembretes().listar("ana")[0].avisado  # não fica tentando para sempre
