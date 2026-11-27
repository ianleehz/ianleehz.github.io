from pydantic import BaseModel
from datetime import datetime
from typing import Optional


class UserCreate(BaseModel):
    student_id: str
    name: str


class UserOut(BaseModel):
    id: int
    student_id: str
    name: str

    class Config:
        from_attributes = True


class MachineOut(BaseModel):
    id: int
    name: str
    location: Optional[str]
    status: str
    current_user_id: Optional[int]
    current_user_name: Optional[str] = None
    start_time: Optional[datetime]
    estimated_end: Optional[datetime]
    is_locked: bool

    class Config:
        from_attributes = True


class StartWashRequest(BaseModel):
    student_id: str
    duration_minutes: int = 40  # 默认洗衣时间


class UnlockRequest(BaseModel):
    student_id: str


class MessageResponse(BaseModel):
    success: bool
    message: str

