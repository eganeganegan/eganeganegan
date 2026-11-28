import hashlib
import json
import logging
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from time import time

LOG = logging.getLogger(__name__)


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


class Unavailable(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Http:
    def __init__(self, root, *, token=None, offline=False):
        self.root = root
        self.token = token
        self.offline = offline

    def fetch(self, url, *, ttl=3600, payload=None, limit=180_000_000, cache=True, anonymous=False):
        endpoint = urllib.parse.urlsplit(url)
        if endpoint.scheme != "https":
            raise ValueError("HTTPS endpoints are required")
        body = json.dumps(payload, sort_keys=True).encode() if payload is not None else None
        auth_context = (
            (self.token or "").encode() if body and endpoint.hostname == "api.github.com" else b""
        )
        key = hashlib.sha256(url.encode() + (body or b"") + auth_context).hexdigest()
        path = self.root / "http" / key
        if cache and path.exists() and (self.offline or time() - path.stat().st_mtime < ttl):
            return path.read_bytes()
        if self.offline:
            raise Unavailable(f"Offline cache miss for {endpoint.hostname}{endpoint.path}")
        headers = {
            "User-Agent": "eganeganegan-scientific-workstation",
            "Accept": "application/json",
        }
        if endpoint.hostname == "api.github.com":
            headers["Accept"] = "application/vnd.github+json"
            headers["X-GitHub-Api-Version"] = "2022-11-28"
            if self.token and not anonymous:
                headers["Authorization"] = f"Bearer {self.token}"
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers)
        # urllib normally forwards headers on redirect. Never forward credentials to archive hosts.
        if "Authorization" in headers:
            request.remove_header("Authorization")
            request.add_unredirected_header("Authorization", headers["Authorization"])
        try:
            with urllib.request.urlopen(request, timeout=18) as response:
                data = response.read(limit + 1)
            if len(data) > limit:
                raise Unavailable(f"Response exceeds size limit for {endpoint.path}")
            if cache:
                atomic_write(path, data)
            return data
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403} and body is None and "Authorization" in headers:
                return self.fetch(url, ttl=ttl, limit=limit, cache=cache, anonymous=True)
            raise Unavailable(f"HTTP {exc.code} for {endpoint.path}", exc.code) from exc
        except (OSError, ValueError) as exc:
            raise Unavailable(f"Connection failed for {endpoint.hostname}{endpoint.path}") from exc

    def json(self, url, **kwargs):
        try:
            return json.loads(self.fetch(url, **kwargs))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise Unavailable(f"Invalid JSON from {urllib.parse.urlsplit(url).path}") from exc


def token_from_env():
    return os.environ.get("WORKSTATION_GITHUB_READ_TOKEN") or os.environ.get("GITHUB_TOKEN")
