from pydantic import BaseModel, ConfigDict, Field, field_validator

class PredictRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    title: str = Field(min_length=1, max_length=300)

    @field_validator('title')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('title must not be blank')
        return value.strip()

class PredictResponse(BaseModel):
    category: str
    confidence: float
    model_version: str
    request_id: str
