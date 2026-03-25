from pydantic import BaseModel


class Balance(BaseModel):
    asset: str
    free: float
    used: float
    total: float
