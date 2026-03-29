import asyncio
import base64
import hashlib
import json
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from chatgpt_agent.auth.base import AuthProvider
from chatgpt_agent.storage.base import AuthStore


class OAuthCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urlparse(self.path).query
        params = parse_qs(query)
        if "code" in params:
            self.server.auth_code = params["code"][0]
            self.server.received_state = params.get("state", [None])[0]
            self.send_response(200)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h1>Authentication successful!</h1><p>You can close this window now.</p>")
        else:
            self.send_response(400)
            self.end_headers()

    def log_message(self, _format, *_args):
        pass


class OAuthBrowserAuthProvider(AuthProvider):
    def __init__(
        self,
        *,
        client_id: str,
        auth_url: str,
        token_url: str,
        redirect_uri: str,
        callback_host: str,
        callback_port: int,
        auth_store: AuthStore,
    ):
        self.client_id = client_id
        self.auth_url = auth_url
        self.token_url = token_url
        self.redirect_uri = redirect_uri
        self.callback_host = callback_host
        self.callback_port = callback_port
        self.auth_store = auth_store

    def _generate_pkce(self) -> tuple[str, str]:
        code_verifier = secrets.token_urlsafe(64)
        code_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).decode().rstrip("=")
        return code_verifier, code_challenge

    def _is_access_token_valid(self, access_token: Optional[str], skew_seconds: int = 60) -> bool:
        if not access_token:
            return False
        try:
            payload_b64 = access_token.split(".")[1]
            padding = "=" * (-len(payload_b64) % 4)
            payload_json = base64.urlsafe_b64decode(payload_b64 + padding).decode()
            payload = json.loads(payload_json)
            exp = payload.get("exp")
            if exp is None:
                return True
            return int(exp) > int(time.time()) + skew_seconds
        except Exception:
            return True

    async def _login(self) -> Dict[str, Any]:
        code_verifier, code_challenge = self._generate_pkce()
        state = secrets.token_urlsafe(16)

        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "scope": "openid profile email offline_access",
            "redirect_uri": self.redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "codex_cli_simplified_flow": "true",
            "id_token_add_organizations": "true",
            "state": state,
        }

        webbrowser.open(f"{self.auth_url}?{urlencode(params)}")

        callback_address = (self.callback_host, self.callback_port)
        server = HTTPServer(callback_address, OAuthCallbackHandler)
        server.auth_code = None
        server.received_state = None

        while not server.auth_code:
            await asyncio.to_thread(server.handle_request)

        if server.received_state != state:
            raise ValueError("Invalid OAuth state: CSRF protection triggered.")

        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "grant_type": "authorization_code",
                    "code": server.auth_code,
                    "redirect_uri": self.redirect_uri,
                    "code_verifier": code_verifier,
                },
            )
            response.raise_for_status()
            return response.json()

    async def _refresh_token(self, refresh_token: str) -> Dict[str, Any]:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
            )
            response.raise_for_status()
            return response.json()

    async def _get_oauth_state(self) -> Dict[str, Any]:
        auth = await self.auth_store.load()
        return auth.get("openai-codex", {})

    async def get_access_token(self) -> str:
        auth = await self.auth_store.load()
        oauth_data = auth.get("openai-codex")

        if not oauth_data:
            creds = await self._login()
            auth["openai-codex"] = {"type": "oauth", **creds}
            await self.auth_store.save(auth)
            return creds["access_token"]

        access_token = oauth_data.get("access_token")
        if self._is_access_token_valid(access_token):
            return access_token

        refresh_token = oauth_data.get("refresh_token")
        if refresh_token:
            try:
                refreshed = await self._refresh_token(refresh_token)
                auth["openai-codex"] = {"type": "oauth", **refreshed}
                await self.auth_store.save(auth)
                return refreshed["access_token"]
            except Exception:
                pass

        creds = await self._login()
        auth["openai-codex"] = {"type": "oauth", **creds}
        await self.auth_store.save(auth)
        return creds["access_token"]

    async def get_account_id(self) -> Optional[str]:
        token = await self.get_access_token()
        try:
            payload_b64 = token.split(".")[1]
            padding = "=" * (4 - len(payload_b64) % 4)
            payload_json = base64.b64decode(payload_b64 + padding).decode()
            payload = json.loads(payload_json)
            return payload.get("account_id")
        except Exception:
            return None
