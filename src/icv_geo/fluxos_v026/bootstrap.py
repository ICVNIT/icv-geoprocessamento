from . import dependencias


def main():
    if not dependencias.verificar():
        return 1
    from .cli import main as run
    return run()
