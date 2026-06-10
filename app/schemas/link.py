from datetime import datetime
from pydantic import BaseModel, Field
from app.models.link import LinkStatus


class ShortenRequest(BaseModel):
    url: str
    alias: str | None = Field(default=None, min_length=3, max_length=30)
    new_code: bool = False  # authenticated: force a new code instead of dedup


class LinkOut(BaseModel):
    id: int
    code: str
    short_url: str
    destination: str
    status: LinkStatus
    click_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class LinkListOut(BaseModel):
    items: list[LinkOut]
    total: int
    page: int
    page_size: int
