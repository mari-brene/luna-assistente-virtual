"""
Web Push (notificações no celular/navegador, mesmo com o app fechado), sem SDK.

- Criptografia do conteúdo: RFC 8291 (aes128gcm), com ECDH P-256 + HKDF + AES-GCM.
- Identificação do servidor: VAPID (RFC 8292), um JWT ES256 assinado pela chave privada.

Configuração (só no backend):
    VAPID_PRIVATE_KEY  chave privada P-256 em base64url (32 bytes) — gere com
                       `python -m luna.push` e guarde como segredo
    VAPID_SUBJECT      contato do responsável, ex.: mailto:voce@exemplo.com

A chave pública é derivada da privada e vai para o navegador (GET /api/push/chave).
"""

import base64
import hashlib
import hmac
import json
import os
import struct
import time
from functools import lru_cache
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .armazenamento import Inscricao

TIMEOUT = 10
TTL = 24 * 3600  # o serviço de push guarda a mensagem por até 1 dia se o aparelho estiver offline
TAMANHO_REGISTRO = 4096

# só estes serviços recebem POST do servidor (evita usar a API como proxy para URLs arbitrárias)
SERVICOS_PUSH = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com",
                 ".push.apple.com", ".notify.windows.com")


class ErroPush(Exception):
    pass


def b64url(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def de_b64url(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _ponto(chave_publica: ec.EllipticCurvePublicKey) -> bytes:
    return chave_publica.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def endpoint_permitido(endpoint: str) -> bool:
    partes = urlsplit(endpoint)
    host = (partes.hostname or "").lower()
    return partes.scheme == "https" and any(
        host == s or (s.startswith(".") and host.endswith(s)) for s in SERVICOS_PUSH
    )


# ------------------------------------------------------------------ chaves VAPID
def gerar_chave_privada() -> str:
    privada = ec.generate_private_key(ec.SECP256R1())
    return b64url(privada.private_numbers().private_value.to_bytes(32, "big"))


@lru_cache(maxsize=4)
def _chave_privada(texto: str) -> ec.EllipticCurvePrivateKey:
    texto = texto.strip()
    if "BEGIN" in texto:  # também aceita PEM
        return serialization.load_pem_private_key(texto.encode(), password=None)
    return ec.derive_private_key(int.from_bytes(de_b64url(texto), "big"), ec.SECP256R1())


def chave_privada() -> ec.EllipticCurvePrivateKey | None:
    texto = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    if not texto:
        return None
    try:
        return _chave_privada(texto)
    except (ValueError, TypeError) as erro:
        raise ErroPush(f"VAPID_PRIVATE_KEY inválida: {erro}") from erro


def chave_publica() -> str | None:
    """Chave pública em base64url (applicationServerKey do navegador). None = push desligado."""
    privada = chave_privada()
    return b64url(_ponto(privada.public_key())) if privada else None


def _jwt_vapid(endpoint: str, privada: ec.EllipticCurvePrivateKey, agora: float | None = None) -> str:
    partes = urlsplit(endpoint)
    cabecalho = {"typ": "JWT", "alg": "ES256"}
    corpo = {
        "aud": f"{partes.scheme}://{partes.netloc}",
        "exp": int((agora or time.time()) + 12 * 3600),
        "sub": os.environ.get("VAPID_SUBJECT", "mailto:luna@example.com"),
    }
    assinado = ".".join(b64url(json.dumps(x, separators=(",", ":")).encode()) for x in (cabecalho, corpo))
    r, s = decode_dss_signature(privada.sign(assinado.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{assinado}.{b64url(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


# --------------------------------------------------------- criptografia (RFC 8291)
def _hkdf(sal: bytes, ikm: bytes, info: bytes, tamanho: int) -> bytes:
    prk = hmac.new(sal, ikm, hashlib.sha256).digest()  # extract
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:tamanho]  # expand (1 bloco basta)


def criptografar(conteudo: bytes, p256dh: str, auth: str, *, privada_servidor=None, sal: bytes | None = None) -> bytes:
    """Corpo aes128gcm pronto para enviar. privada_servidor/sal só são passados em testes."""
    ua_publica = de_b64url(p256dh)
    segredo_auth = de_b64url(auth)
    if len(ua_publica) != 65 or len(segredo_auth) != 16:
        raise ErroPush("chaves da inscrição inválidas")
    efemera = privada_servidor or ec.generate_private_key(ec.SECP256R1())
    as_publica = _ponto(efemera.public_key())
    ponto_ua = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_publica)
    segredo_ecdh = efemera.exchange(ec.ECDH(), ponto_ua)

    ikm = _hkdf(segredo_auth, segredo_ecdh, b"WebPush: info\x00" + ua_publica + as_publica, 32)
    sal = sal or os.urandom(16)
    cek = _hkdf(sal, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(sal, ikm, b"Content-Encoding: nonce\x00", 12)
    if len(conteudo) + 17 > TAMANHO_REGISTRO:
        raise ErroPush("conteúdo grande demais para uma notificação")
    cifrado = AESGCM(cek).encrypt(nonce, conteudo + b"\x02", None)  # \x02 = último registro, sem padding
    return sal + struct.pack("!IB", TAMANHO_REGISTRO, len(as_publica)) + as_publica + cifrado


# ------------------------------------------------------------------------ envio
def enviar(inscricao: Inscricao, dados: dict, *, urgencia: str = "high") -> int:
    """Envia a notificação. Devolve o status HTTP do serviço (201 = ok; 404/410 = inscrição morta)."""
    privada = chave_privada()
    if privada is None:
        raise ErroPush("push desligado: defina VAPID_PRIVATE_KEY")
    if not endpoint_permitido(inscricao.endpoint):
        raise ErroPush("serviço de push não permitido")
    corpo = criptografar(json.dumps(dados, ensure_ascii=False).encode(), inscricao.p256dh, inscricao.auth)
    try:
        resposta = requests.post(inscricao.endpoint, data=corpo, timeout=TIMEOUT, headers={
            "Authorization": f"vapid t={_jwt_vapid(inscricao.endpoint, privada)}, k={chave_publica()}",
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(TTL),
            "Urgency": urgencia,
        })
    except requests.RequestException as erro:
        raise ErroPush(f"serviço de push inacessível: {erro}") from erro
    return resposta.status_code


if __name__ == "__main__":  # python -m luna.push  ->  gera um par de chaves
    nova = gerar_chave_privada()
    os.environ["VAPID_PRIVATE_KEY"] = nova
    print("VAPID_PRIVATE_KEY =", nova)
    print("chave pública     =", chave_publica())
