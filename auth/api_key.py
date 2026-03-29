from typing import Dict, Optional

from chatgpt_agent.auth.base import AuthProvider


class ApiKeyAuthProvider(AuthProvider):
    def __init__(
        self,
        *,
        api_key: str,
        account_id: Optional[str] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ):
        self.api_key = api_key.strip()
        self.account_id = account_id
        self.extra_headers = extra_headers or {}

    async def get_access_token(self) -> str:
        if not self.api_key:
            raise ValueError("API key is required for API-key authentication.")
        return self.api_key

    async def get_headers(self) -> Dict[str, str]:
        headers = {"Authorization": f"Bearer {await self.get_access_token()}"}
        headers.update(self.extra_headers)
        return headers

    async def get_account_id(self) -> Optional[str]:
        return self.account_id
