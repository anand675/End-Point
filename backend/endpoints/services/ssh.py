import io
import socket
import time

import paramiko

from .ppk import normalize_private_key


def _load_pkey(pem: str):
    """Try the common private-key types. Raises ValueError with a user-friendly message."""
    pem = normalize_private_key(pem)
    last = None
    for name in ('RSAKey', 'Ed25519Key', 'ECDSAKey', 'DSSKey'):
        cls = getattr(paramiko, name, None)
        if cls is None:
            continue
        try:
            return cls.from_private_key(io.StringIO(pem))
        except paramiko.PasswordRequiredException:
            raise ValueError('This key is passphrase-protected, which is not supported. Use a key without a passphrase.')
        except Exception as exc:  # wrong type for this loader; try the next one
            last = exc
    raise ValueError(f'Could not read the private key ({last}).')


def test_ssh_connection(host: str, port: int, username: str, password: str = '', pem: str = '',
                        timeout: int = 10) -> tuple[bool, str, int | None]:
    """Open an SSH session and close it. Returns (ok, message, latency_ms). Never raises."""
    pkey = None
    if pem:
        try:
            pkey = _load_pkey(pem)
        except ValueError as exc:
            return False, str(exc), None
    elif not password:
        return False, 'No password or key provided.', None

    client = paramiko.SSHClient()
    # We only verify that we can log in; host keys are not pinned.
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    start = time.monotonic()
    try:
        client.connect(
            hostname=host, port=port, username=username,
            password=None if pkey else password, pkey=pkey,
            timeout=timeout, banner_timeout=timeout, auth_timeout=timeout,
            look_for_keys=False, allow_agent=False,
        )
        ms = int((time.monotonic() - start) * 1000)
        return True, f'Connected successfully as {username}@{host} ({ms} ms).', ms
    except paramiko.AuthenticationException:
        return False, 'Authentication failed: wrong username, password or key.', None
    except paramiko.BadHostKeyException:
        return False, 'Host key mismatch.', None
    except (socket.timeout, TimeoutError):
        return False, f'Timed out connecting to {host}:{port}. Check the IP, port and firewall.', None
    except socket.gaierror:
        return False, f'Could not resolve host "{host}".', None
    except ConnectionRefusedError:
        return False, f'Connection refused on {host}:{port}. Is SSH running on that port?', None
    except paramiko.SSHException as exc:
        return False, f'SSH error: {exc}', None
    except OSError as exc:
        return False, f'Network error: {exc}', None
    finally:
        client.close()
