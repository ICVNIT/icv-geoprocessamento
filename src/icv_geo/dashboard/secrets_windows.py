"""DPAPI CurrentUser: sem chave embutida e sem senha em texto no disco."""
import base64
import ctypes
from ctypes import wintypes
import sys


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def transform(data, decrypt=False):
    if sys.platform != "win32":
        raise ValueError("Salvar senha criptografada requer Windows nesta versão.")
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    # UI_FORBIDDEN; NÃO usa LOCAL_MACHINE: proteção vinculada ao usuário.
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ValueError("Windows não conseguiu proteger ou recuperar a credencial.")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        kernel.LocalFree(target.data)


def protect(value):
    return base64.b64encode(transform(value.encode("utf-8"))).decode("ascii")


def unprotect(value):
    try:
        return transform(base64.b64decode(value, validate=True), decrypt=True).decode("utf-8")
    except Exception:
        raise ValueError("Não foi possível recuperar a senha salva. Informe novamente neste usuário do Windows.") from None
