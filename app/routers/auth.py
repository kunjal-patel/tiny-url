from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_session
from app.schemas import RegisterRequest
from app.services.auth import register

router = APIRouter(prefix="/api/auth", tags=["auth"])


class UserOut(BaseModel):
    id: int
    email: str
    model_config = {"from_attributes": True}


@router.post("/register", response_model=UserOut, status_code=201)
async def register_endpoint(body: RegisterRequest, session: AsyncSession = Depends(get_session)):
    user = await register(session, body.email, body.password)
    return user
