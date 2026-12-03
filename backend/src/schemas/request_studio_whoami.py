from pydantic import BaseModel, Field


class RequestStudioWhoami(BaseModel):
    code: str = Field(max_length=512)   # a login code is ~130 characters
