"""Confere, antes de tudo, se as bibliotecas do programa estão instaladas no ambiente.

Se faltar alguma, mostra quais são e oferece instalar na hora (pip do próprio ambiente).
Este módulo não pode importar nenhuma delas, porque roda antes.
"""
import importlib.util
import subprocess
import sys

# (nome usado no import, nome do pacote para instalar, para que serve)
NECESSARIAS = [
    ("geopandas", "geopandas", "camadas geográficas"),
    ("pyogrio", "pyogrio", "leitura e gravação de shapefile/GeoPackage"),
    ("shapely", "shapely", "operações de geometria"),
    ("pyproj", "pyproj", "sistemas de coordenadas"),
    ("pandas", "pandas", "tabelas"),
    ("dateutil", "python-dateutil", "datas"),
    ("openpyxl", "openpyxl", "planilhas .xlsx"),
    ("xlrd", "xlrd", "planilhas .xls antigas"),
]


def faltando():
    return [(mod, pacote, uso) for mod, pacote, uso in NECESSARIAS if importlib.util.find_spec(mod) is None]


def verificar(perguntar=True):
    """Devolve True se está tudo instalado (instalando o que faltar, se o usuário aceitar)."""
    falta = faltando()
    if not falta:
        return True
    print("Faltam bibliotecas no ambiente Python:")
    for _, pacote, uso in falta:
        print(f"  - {pacote} ({uso})")
    comando = [sys.executable, "-m", "pip", "install", *[p for _, p, _ in falta]]
    resposta = "n"
    if perguntar and sys.stdin and sys.stdin.isatty() and not getattr(sys, "frozen", False):
        resposta = input("Instalar agora? [s/N] ").strip().lower()
    if not resposta.startswith("s"):
        print("Para instalar depois, rode:\n  " + " ".join(comando[1:]).replace(sys.executable, "python"))
        return False
    print("Instalando...")
    if subprocess.call(comando) != 0:
        print("A instalação não terminou. Rode o instalar.bat ou peça ajuda ao suporte.")
        return False
    importlib.invalidate_caches()
    return not faltando()
