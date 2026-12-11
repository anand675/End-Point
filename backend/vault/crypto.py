import base64
import hashlib
import os
import warnings
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings


def _get_encryption_key() -> bytes:
    """
    Load the 256-bit AES-GCM key from the VAULT_ENCRYPTION_KEY environment variable.
    In production (DEBUG=False), VAULT_ENCRYPTION_KEY MUST be set externally.
    """
    raw_key = getattr(settings, 'VAULT_ENCRYPTION_KEY', '') or os.environ.get('VAULT_ENCRYPTION_KEY', '')
    if raw_key:
        try:
            decoded = base64.urlsafe_b64decode(raw_key.encode('utf-8'))
            if len(decoded) == 32:
                return decoded
        except Exception:
            pass
        # Fallback: derive 32-byte key from provided passphrase/hex
        return hashlib.sha256(raw_key.encode('utf-8')).digest()

    if not settings.DEBUG:
        raise RuntimeError(
            'VAULT_ENCRYPTION_KEY environment variable must be set when DEBUG is False.'
        )

    warnings.warn(
        'VAULT_ENCRYPTION_KEY is not set; using ephemeral development-only derived key.',
        RuntimeWarning,
    )
    return hashlib.sha256(f'dev-vault::{settings.SECRET_KEY}'.encode('utf-8')).digest()


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a plaintext secret using AES-256-GCM (authenticated encryption)."""
    if not plaintext:
        return ''
    key = _get_encryption_key()
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode('utf-8'), None)
    return base64.urlsafe_b64encode(nonce + ciphertext).decode('utf-8')


def decrypt_secret(token: str) -> str:
    """Decrypt an AES-256-GCM encrypted token back to plaintext."""
    if not token:
        return ''
    key = _get_encryption_key()
    raw = base64.urlsafe_b64decode(token.encode('utf-8'))
    nonce, ciphertext = raw[:12], raw[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ciphertext, None).decode('utf-8')
