"""Atualizações do desktop em pastas isoladas, sem sobrescrever o acervo."""

from datetime import datetime
from time import time
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZipFile

from .. import __version__

REPO = "ICVNIT/icv-geoprocessamento"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
EXE = "ICV_Gestao_de_Bases.exe"
STORE = ".icv-versoes"
MAX_ZIP = 512 * 1024**2


def version(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}", value, re.ASCII
    ):
        raise ValueError("Versão inválida.")
    return tuple(map(int, value.split(".")))


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.netloc not in {
            "github.com",
            "release-assets.githubusercontent.com",
            "objects.githubusercontent.com",
        }:
            raise ValueError("Destino de download inesperado.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    return build_opener(GitHubRedirect()).open(
        Request(url, headers={"User-Agent": "ICV-desktop/" + __version__}), timeout=25
    )


def latest(current):
    with fetch(API) as response:
        data = json.loads(response.read(2**20))
    tag = data["tag_name"]
    if data.get("draft") or data.get("prerelease") or not tag.startswith("v"):
        raise ValueError("Publicação inválida.")
    number = tag[1:]
    if version(number) <= version(current):
        return None
    name = f"ICV_desktop_{tag}_completo.zip"
    url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    for item in data["assets"]:
        if item["name"] == name and item["browser_download_url"] == url:
            digest = item.get("digest") or ""
            if re.fullmatch("sha256:[0-9a-f]{64}", digest) and 0 < item["size"] <= MAX_ZIP:
                return number, url, digest[7:], item["size"]
    raise ValueError("Pacote de atualização ausente ou sem verificação.")


def unpack(package, dest):
    with ZipFile(package) as archive:
        items = archive.infolist()
        if len(items) > 20000 or sum(i.file_size for i in items) > 1024**3:
            raise ValueError("Pacote acima do limite.")
        for item in items:
            name = item.filename
            parts = name.rstrip("/").split("/")
            if (
                not all(parts)
                or ":" in name
                or "\\" in name
                or any(p.endswith((" ", ".")) for p in parts)
                or stat.S_ISLNK(item.external_attr >> 16)
                or (name != EXE and not name.startswith("_internal/"))
            ):
                raise ValueError("Conteúdo inesperado.")
            path = dest.joinpath(*parts)
            if not path.resolve().is_relative_to(dest.resolve()):
                raise ValueError("Caminho inválido.")
            if not item.is_dir():
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as src, path.open("xb") as out:
                    shutil.copyfileobj(src, out)
    if not (dest / EXE).is_file() or not (dest / "_internal").is_dir():
        raise ValueError("Pacote incompleto.")


def run_binary(path, *args):
    return subprocess.Popen(
        [str(path), *map(str, args)],
        cwd=path.parent,
        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
    )


def verify(folder, number, report):
    process = run_binary(folder / EXE, "--smoke-test", report)
    try:
        code = process.wait(timeout=150)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise ValueError("Tempo de teste excedido.") from None
    result = json.loads(report.read_text(encoding="utf8"))
    if code or result.get("ok") is not True or result.get("version") != number:
        raise ValueError("A nova versão não passou no teste.")


def active(home):
    try:
        value = (home / STORE / "ativa").read_text(encoding="ascii").strip()
        if version(value) <= version(__version__):
            return __version__
        exe = home / STORE / value / EXE
        if (
            exe.is_file()
            and exe.resolve() == home.resolve() / STORE / value / EXE
            and (exe.parent / "_internal").is_dir()
        ):
            return value
    except (ValueError, OSError):
        pass
    return __version__


def install(home, release, notify):
    number, url, digest, size = release
    if version(number) <= version(active(home)):
        return
    store = home / STORE
    store.mkdir(exist_ok=True)
    if store.resolve() != home.resolve() / STORE:
        raise ValueError("Pasta de atualização inválida.")
    with tempfile.TemporaryDirectory(dir=store, prefix="preparo-") as work:
        folder = Path(work)
        package = folder / "desktop.zip"
        checksum = hashlib.sha256()
        with fetch(url) as response, package.open("xb") as out:
            while chunk := response.read(1024**2):
                if out.tell() + len(chunk) > size:
                    raise ValueError("Tamanho inválido.")
                out.write(chunk)
                checksum.update(chunk)
                notify(f"Baixando v{number} · {out.tell() * 100 // size}%")
            if out.tell() != size or checksum.hexdigest() != digest:
                raise ValueError("Falha na verificação do arquivo.")
        notify(f"Testando v{number} antes de ativar…")
        staged = folder / number
        unpack(package, staged)
        verify(staged, number, folder / "teste.json")
        if version(number) <= version(active(home)):
            return
        marker = folder / "nova"
        marker.write_text(number, encoding="ascii")
        staged.rename(store / number)
        try:
            marker.replace(store / "ativa")
        except OSError:
            (store / number).rename(staged)
            raise


def http_message(error):
    headers = error.headers or {}
    retry = headers.get("Retry-After")
    exhausted = headers.get("X-RateLimit-Remaining") == "0"
    if error.code == 429 or (error.code == 403 and (exhausted or retry)):
        now = int(time())
        try:
            deadline = (
                now + int(retry)
                if retry
                else int(headers.get("X-RateLimit-Reset") or 0)
                if exhausted
                else 0
            )
            when = datetime.fromtimestamp(deadline)
            pattern = (
                "%H:%M:%S"
                if when.date() == datetime.fromtimestamp(now).date()
                else "%d/%m às %H:%M:%S"
            )
            advice = (
                "Tente novamente após " + when.strftime(pattern) + " (hora local)."
                if deadline > now
                else "Tente novamente em alguns minutos."
            )
        except (OSError, ValueError, OverflowError):
            advice = "Tente novamente em alguns minutos."
        return (
            "Limite de consultas ao GitHub atingido. "
            + advice
            + " Você pode continuar usando o aplicativo."
        )
    if error.code == 403:
        return "O GitHub recusou o acesso às atualizações (403). Confira a permissão de acesso pela rede."
    if error.code == 404:
        return (
            "Nenhuma versão publicada disponível."
            if error.url == API
            else "Pacote de atualização não encontrado no GitHub."
        )
    return f"Falha ao consultar o GitHub (HTTP {error.code}). Tente novamente mais tarde."


class Updates:
    def __init__(self, home):
        self.home = home
        self.lock = threading.Lock()
        self.message = "Verificação automática ao iniciar."

    def status(self):
        return dict(version=__version__, running=self.lock.locked(), message=self.message)

    def check(self):
        if self.lock.acquire(blocking=False):
            self.message = "Consultando o GitHub…"
            threading.Thread(target=self._check, name="icv-update", daemon=False).start()

    def _check(self):
        try:
            release = latest(active(self.home))
            if release:
                install(self.home, release, lambda text: setattr(self, "message", text))
            ready = active(self.home)
            self.message = (
                f"v{ready} pronta. Encerre e abra o programa para usar."
                if ready != __version__
                else "Nenhuma versão mais recente."
            )
        except HTTPError as error:
            self.message = http_message(error)
            error.close()
        except OSError as error:
            self.message = (
                "Verifique a internet e tente novamente."
                if getattr(error, "reason", None)
                else "Atualização indisponível. Confira a conexão, o espaço e as permissões."
            )
        except Exception:
            self.message = "Não foi possível validar a atualização. Versão atual preservada."
        finally:
            self.lock.release()


def desktop_home():
    """O atalho original continua a abrir o mesmo acervo após a atualização."""
    if not getattr(sys, "frozen", False):
        return Path.cwd()
    folder = Path(sys.executable).resolve().parent
    if folder.parent.name == STORE and folder.name == __version__:
        return folder.parent.parent
    number = active(folder)
    if number != __version__ and "--versao-original" not in sys.argv:
        try:
            run_binary(folder / STORE / number / EXE)
        except OSError:
            return folder
        return None
    return folder
