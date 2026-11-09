"""Perfil persistente e senha protegida pelo Windows DPAPI CurrentUser."""
import json
from sqlalchemy.engine import URL, make_url
from .secrets_windows import protect, unprotect


class ConnectionSettings:
    def __init__(self, root, environment_url=None):
        self.path = root / "connection.json"
        self.active_url = environment_url
        self.password_saved = False
        self.warning = None
        self.profile = {"host": "localhost", "port": 5432, "database": "icv_test", "username": "icv_app", "sslmode": "prefer"}
        if environment_url:
            try:
                url = make_url(environment_url)
                self.profile = {"host": url.host or "localhost", "port": url.port or 5432,
                                "database": url.database or "", "username": url.username or "",
                                "sslmode": url.query.get("sslmode", "prefer")}
            except Exception:
                pass

        if self.path.exists():
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                _, self.profile = self.candidate({**saved, "password": ""}, reuse=False)
                # Perfil salvo tem precedência sobre o ambiente, sem conexões silenciosas a outro destino.
                self.active_url = None
                if saved.get("protected_secret"):
                    payload = json.loads(unprotect(saved["protected_secret"]))
                    if payload["profile"] != self.profile:
                        raise ValueError("Perfil alterado")
                    self.active_url, _ = self.candidate({**self.profile, "password": payload["secret"]}, reuse=False)
                    self.password_saved = True
            except (ValueError, TypeError, KeyError, OSError):
                self.active_url = None
                self.warning = "Não foi possível restaurar a conexão salva. Confira os dados e informe a senha novamente."

    def candidate(self, body, reuse=True):
        if not isinstance(body, dict):
            raise ValueError("Informe os dados da conexão.")
        profile = {}
        for key in ("host", "database", "username"):
            value = body.get(key)
            if not isinstance(value, str) or not value.strip() or len(value) > 255 or any(ord(c) < 32 for c in value):
                raise ValueError("Preencha servidor, banco e usuário com valores válidos.")
            profile[key] = value.strip()
        try:
            port = int(body.get("port", 5432))
        except (ValueError, TypeError):
            raise ValueError("Porta deve ser um número entre 1 e 65535.") from None
        if not 1 <= port <= 65535:
            raise ValueError("Porta deve ser um número entre 1 e 65535.")
        sslmode = body.get("sslmode", "prefer")
        if sslmode not in {"disable", "prefer", "require", "verify-full"}:
            raise ValueError("Opção SSL inválida.")
        profile.update(port=port, sslmode=sslmode)
        password = body.get("password", "")
        if reuse and password == "" and self.active_url:
            if profile != self.profile:
                raise ValueError("Ao mudar servidor, porta, banco, usuário ou SSL, informe a senha para o novo destino.")
            password = make_url(self.active_url).password or ""
        if not isinstance(password, str) or "\x00" in password or len(password) > 4096:
            raise ValueError("Senha inválida.")
        profile.update(port=port, sslmode=sslmode)
        # URL.create mantém caracteres especiais da senha como dados, não sintaxe.
        url = URL.create("postgresql+psycopg", host=profile["host"], port=port,
                         database=profile["database"], username=profile["username"],
                         password=password, query={"sslmode": sslmode})
        return url, profile

    def apply(self, url, profile):
        temporary = self.path.with_suffix(".tmp")
        payload = json.dumps({"profile": profile, "secret": url.password or ""}, ensure_ascii=False)
        encrypted = protect(payload)
        temporary.write_text(json.dumps({**profile, "protected_secret": encrypted}, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)
        self.profile = profile
        self.active_url = url
        self.password_saved = True
        self.warning = None

    def forget(self):
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.profile, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)
        self.active_url = None
        self.password_saved = False
        self.warning = None

    def public(self):
        return {"profile": self.profile, "configured": bool(self.active_url),
                "password_saved": self.password_saved, "warning": self.warning}
