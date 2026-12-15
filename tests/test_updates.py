"""Contrato entre a publicação no GitHub e o inicializador do Windows."""

import hashlib
import io
import json
from zipfile import ZipFile

import pytest

from icv_geo.dashboard import updates as u


def package():
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr(u.EXE, b"app")
        z.writestr("_internal/arquivo", b"files")
    return stream.getvalue()


def metadata(content):
    name = "ICV_desktop_v99.0.0_completo.zip"
    url = f"https://github.com/{u.REPO}/releases/download/v99.0.0/{name}"
    return dict(
        tag_name="v99.0.0",
        assets=[
            dict(
                name=name,
                browser_download_url=url,
                size=len(content),
                digest="sha256:" + hashlib.sha256(content).hexdigest(),
            )
        ],
    )


def test_installs_only_after_check(tmp_path, monkeypatch):
    content = package()
    info = metadata(content)
    monkeypatch.setattr(
        u, "fetch", lambda url: io.BytesIO(json.dumps(info).encode() if url == u.API else content)
    )
    original = tmp_path / "acervo.json"
    original.write_bytes(b"keep")

    def verify(folder, number, report):
        assert (folder / u.EXE).read_bytes() == b"app"
        assert u.active(tmp_path) == u.__version__

    monkeypatch.setattr(u, "verify", verify)
    u.install(tmp_path, u.latest(u.__version__), lambda _: None)
    assert u.active(tmp_path) == "99.0.0"
    assert u.latest("99.0.0") is None
    assert original.read_bytes() == b"keep"
    assert u.version("0.3.10") > u.version("0.3.9")


@pytest.mark.parametrize("problem", ["hash", "short", "smoke", "url", "draft", "prerelease"])
def test_failed_update_is_not_active(tmp_path, monkeypatch, problem):
    content = package()
    info = metadata(content)
    if problem in ("draft", "prerelease"):
        info[problem] = True
    if problem == "url":
        info["assets"][0]["browser_download_url"] = "https://example.org/fake"
    if problem == "hash":
        content = b"x" + content[1:]
    if problem == "short":
        content = content[:-1]

    def smoke(*args):
        assert problem == "smoke"
        raise ValueError()

    monkeypatch.setattr(u, "verify", smoke)
    monkeypatch.setattr(
        u, "fetch", lambda url: io.BytesIO(json.dumps(info).encode() if url == u.API else content)
    )
    with pytest.raises(ValueError):
        u.install(tmp_path, u.latest(u.__version__), lambda _: None)
    assert u.active(tmp_path) == u.__version__


@pytest.mark.parametrize("name", ["_internal/../acervo.json", "data/file", "C:/teste", "outro.exe"])
def test_refuses_unexpected_paths(tmp_path, name):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr(name, "test")
    with pytest.raises(ValueError):
        u.unpack(stream, tmp_path / "app")
    assert not (tmp_path / "app").exists()


def test_github_limit_message_uses_local_time(monkeypatch):
    now = int(u.datetime(2026, 12, 15, 18, 14).timestamp())
    monkeypatch.setattr(u, "time", lambda: now)
    headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(now + 2140)}
    message = u.http_message(u.HTTPError(u.API, 403, "", headers, None))
    assert "Limite" in message and "18:49:40" in message and "continuar" in message
    headers["Retry-After"] = "60"
    assert "18:15:00" in u.http_message(u.HTTPError(u.API, 429, "", headers, None))
    headers["Retry-After"] = "21600"
    assert "16/12" in u.http_message(u.HTTPError(u.API, 429, "", headers, None))


def test_github_access_denied_and_invalid_deadlines():
    denied = u.http_message(u.HTTPError(u.API, 403, "", {}, None))
    assert "403" in denied and "Limite" not in denied
    for headers in [
        {},
        {"Retry-After": "?"},
        {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1"},
    ]:
        assert "alguns minutos" in u.http_message(u.HTTPError(u.API, 429, "", headers, None))
