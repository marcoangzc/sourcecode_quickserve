from pydantic import BaseModel, Field

from app.schemas.common import Out


class LoginIn(BaseModel):
    login_id: str = Field(min_length=1, max_length=30)
    password: str = Field(min_length=1, max_length=100)


class StaffBrief(Out):
    staff_id: int
    name: str
    role: str


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    staff: StaffBrief
