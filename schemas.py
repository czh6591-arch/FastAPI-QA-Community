from pydantic import BaseModel, EmailStr, field_validator
from typing import Optional, List
from datetime import datetime


class UserBase(BaseModel):
    email: EmailStr


class UserCreate(UserBase):
    password: str

    @field_validator('password')
    @classmethod
    def password_length(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError('密码长度不能少于8位')
        if len(v) > 64:
            raise ValueError('密码长度不能超过64位')
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserResponse(UserBase):
    id: int
    reputation: int
    created_at: datetime

    class Config:
        from_attributes = True

    @property
    def level(self) -> str:
        if self.reputation < 10:
            return "新人用户"
        elif self.reputation < 50:
            return "活跃用户"
        elif self.reputation < 100:
            return "高质量贡献者"
        else:
            return "社区专家"


class QuestionBase(BaseModel):
    title: str
    description: str

    @field_validator('title', 'description')
    @classmethod
    def not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError('字段不能为空')
        return v.strip()


class QuestionCreate(QuestionBase):
    pass


class QuestionResponse(BaseModel):
    id: int
    title: str
    description: str
    author_id: int
    author_email: str
    created_at: datetime
    view_count: int
    answer_count: int
    like_count: int
    is_solved: bool

    class Config:
        from_attributes = True


class AnswerBase(BaseModel):
    content: str

    @field_validator('content')
    @classmethod
    def not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError('回答内容不能为空')
        return v.strip()


class AnswerCreate(AnswerBase):
    pass


class AnswerResponse(BaseModel):
    id: int
    content: str
    author_id: int
    author_email: str
    question_id: int
    created_at: datetime
    like_count: int
    is_accepted: bool

    class Config:
        from_attributes = True


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    user_id: Optional[int] = None
