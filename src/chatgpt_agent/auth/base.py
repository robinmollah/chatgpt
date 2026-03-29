from abc import ABC, abstractmethod
from typing import Dict, Optional


class AuthProvider(ABC):
    @abstractmethod
    async def get_access_token(self) -> str:
        raise NotImplementedError

    async def get_headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {await self.get_access_token()}"}

    async def get_account_id(self) -> Optional[str]:
        return None
