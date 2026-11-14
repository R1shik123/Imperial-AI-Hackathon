"""Read the ladder's replay credential from the environment or Windows DPAPI."""

from getpass import getpass
import os
from pathlib import Path


def credential_path():
    return Path(os.environ['LOCALAPPDATA']) / 'ImperialPoker' / 'replay.dpapi'


def windows_protect(data, encrypt):
    from ctypes import POINTER, Structure, WinDLL, addressof, byref, c_int, c_uint32, c_void_p, create_string_buffer, string_at

    class Blob(Structure):
        _fields_ = [('size', c_uint32), ('data', c_void_p)]

    buffer = create_string_buffer(data)
    content, output = Blob(len(data), addressof(buffer)), Blob()
    crypto = WinDLL('crypt32', use_last_error=True)
    transform = crypto.CryptProtectData if encrypt else crypto.CryptUnprotectData
    transform.argtypes = [POINTER(Blob), c_void_p, c_void_p, c_void_p, c_void_p, c_uint32, POINTER(Blob)]
    transform.restype = c_int
    if not transform(byref(content), None, None, None, None, 1, byref(output)):
        raise OSError('Could not access the Windows-encrypted replay credential')
    try:
        return string_at(output.data, output.size)
    finally:
        free = WinDLL('kernel32').LocalFree
        free.argtypes = [c_void_p]
        free.restype = c_void_p
        free(output.data)


def replay_token():
    token = os.getenv('IMPERIAL_POKER_DATA_TOKEN', '').strip()
    if not token and os.name == 'nt' and credential_path().is_file():
        token = windows_protect(credential_path().read_bytes(), encrypt=False).decode('utf-8')
    return token


def save_token():
    if os.name != 'nt':
        raise OSError('Set IMPERIAL_POKER_DATA_TOKEN in the environment')
    token = getpass('Imperial team data token: ').strip()
    if not token:
        raise ValueError('The replay credential is empty')
    dest = credential_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    encrypted = windows_protect(token.encode('utf-8'), encrypt=True)
    pending = dest.with_suffix('.tmp')
    pending.write_bytes(encrypted)
    pending.replace(dest)
