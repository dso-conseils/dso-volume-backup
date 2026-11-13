"""Client minimal de l'API OVH (OAuth2 client_credentials, identifiants lus dans OKMS)."""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, Optional

import requests

API_BASE = "https://eu.api.ovh.com/1.0"
TOKEN_URL = "https://www.ovh.com/auth/oauth2/token"
DEFAULT_CREDENTIALS_PATH = "infra-ovh/main/ovh/ops"


class OvhError(RuntimeError):
    def __init__(self, status: int, method: str, path: str):
        self.status = status
        super().__init__(f"L'API OVH a repondu HTTP {status} pour {method} {path}")


def credentials_from_okms(path: str = DEFAULT_CREDENTIALS_PATH) -> Dict[str, str]:
    from dso_secrets import open_store

    data = open_store().get(path)
    for key in ("client_id", "client_secret"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise RuntimeError(f"Le secret '{path}' doit contenir {key}.")
    return data


class OvhClient:
    def __init__(
        self,
        project_id: str,
        credentials: Callable[[], Dict[str, str]] = credentials_from_okms,
        session: Optional[requests.Session] = None,
    ):
        self.project_id = project_id
        self._credentials = credentials
        self._session = session or requests.Session()
        self._token = ""
        self._expires_at = 0.0

    def _access_token(self) -> str:
        if self._token and time.monotonic() < self._expires_at - 60:
            return self._token
        creds = self._credentials()
        response = self._session.post(
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": creds["client_id"],
                "client_secret": creds["client_secret"],
                "scope": "all",
            },
            timeout=30,
        )
        if response.status_code != 200:
            raise RuntimeError(f"Authentification OVH refusee (HTTP {response.status_code}).")
        payload = response.json()
        self._token = payload["access_token"]
        self._expires_at = time.monotonic() + float(payload["expires_in"])
        return self._token

    def request(self, method: str, path: str, body: Optional[dict] = None) -> Any:
        response = self._session.request(
            method,
            f"{API_BASE}/cloud/project/{self.project_id}{path}",
            headers={"Authorization": f"Bearer {self._access_token()}"},
            json=body,
            timeout=60,
        )
        if response.status_code >= 400:
            raise OvhError(response.status_code, method, path)
        return response.json() if response.content else {}
