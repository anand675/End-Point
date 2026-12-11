"""Accept private keys as OpenSSH/PEM text or as a PuTTY .ppk file (unencrypted, v2 or v3).

PuTTY keys are converted to standard PEM/OpenSSH text so the rest of the app only ever stores one format.
"""
import base64
import struct

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa

PPK_MARKER = 'PuTTY-User-Key-File-'

_CURVES = {
    'ecdsa-sha2-nistp256': ec.SECP256R1(),
    'ecdsa-sha2-nistp384': ec.SECP384R1(),
    'ecdsa-sha2-nistp521': ec.SECP521R1(),
}


def is_ppk(text: str) -> bool:
    return text.lstrip().startswith(PPK_MARKER)


def _read_string(buf: bytes, pos: int) -> tuple[bytes, int]:
    (n,) = struct.unpack('>I', buf[pos:pos + 4])
    start = pos + 4
    if start + n > len(buf):
        raise ValueError('The .ppk file is corrupt.')
    return buf[start:start + n], start + n


def _read_mpint(buf: bytes, pos: int) -> tuple[int, int]:
    data, pos = _read_string(buf, pos)
    return int.from_bytes(data, 'big'), pos


def _parse_sections(text: str) -> dict:
    lines = [ln.rstrip('\r') for ln in text.strip().split('\n')]
    out: dict = {}
    i = 0
    while i < len(lines):
        if ':' not in lines[i]:
            i += 1
            continue
        key, _, value = lines[i].partition(':')
        key, value = key.strip(), value.strip()
        if key in ('Public-Lines', 'Private-Lines'):
            n = int(value)
            out[key] = ''.join(l.strip() for l in lines[i + 1:i + 1 + n])
            i += n + 1
        else:
            out[key] = value
            i += 1
    return out


def convert_ppk(text: str) -> str:
    """Return an OpenSSH/PEM private key converted from an unencrypted .ppk. Raises ValueError."""
    try:
        sec = _parse_sections(text)
        key_type = sec['PuTTY-User-Key-File-2'] if 'PuTTY-User-Key-File-2' in sec else sec.get('PuTTY-User-Key-File-3', '')
        if sec.get('Encryption', 'none') != 'none':
            raise ValueError(
                'This .ppk key is passphrase-protected. In PuTTYgen, load it, clear the passphrase, '
                'and save it again (or use Conversions > Export OpenSSH key).')
        pub = base64.b64decode(sec['Public-Lines'])
        priv = base64.b64decode(sec['Private-Lines'])

        if key_type == 'ssh-rsa':
            _, p = _read_string(pub, 0)
            e, p = _read_mpint(pub, p)
            n, _ = _read_mpint(pub, p)
            d, p = _read_mpint(priv, 0)
            pr, p = _read_mpint(priv, p)
            q, p = _read_mpint(priv, p)
            iqmp, _ = _read_mpint(priv, p)
            key = rsa.RSAPrivateNumbers(
                p=pr, q=q, d=d, dmp1=d % (pr - 1), dmq1=d % (q - 1), iqmp=iqmp,
                public_numbers=rsa.RSAPublicNumbers(e, n),
            ).private_key()
            return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                     serialization.NoEncryption()).decode()

        if key_type == 'ssh-ed25519':
            seed, _ = _read_string(priv, 0)
            key = ed25519.Ed25519PrivateKey.from_private_bytes(seed)
            return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                                     serialization.NoEncryption()).decode()

        if key_type in _CURVES:
            value, _ = _read_mpint(priv, 0)
            key = ec.derive_private_key(value, _CURVES[key_type])
            return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                     serialization.NoEncryption()).decode()
    except ValueError:
        raise
    except Exception as exc:  # malformed base64 / missing fields / bad numbers
        raise ValueError(f'Could not read the .ppk file ({exc.__class__.__name__}).') from exc
    raise ValueError(f'Unsupported .ppk key type "{key_type}". Supported: RSA, Ed25519 and ECDSA.')


def normalize_private_key(text: str) -> str:
    """PEM/OpenSSH text is returned unchanged, a .ppk is converted. Raises ValueError otherwise."""
    if not text:
        return ''
    if is_ppk(text):
        return convert_ppk(text)
    if 'PRIVATE KEY' not in text:
        raise ValueError('This does not look like a private key file (.pem or .ppk).')
    return text
