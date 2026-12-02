from pydantic import BaseModel, ConfigDict


class CurrentUserResponse(BaseModel):
    id: str
    email: str
    full_name: str | None = None
    image_url: str | None = None
    workspace_id: str
    workspace_name: str
    role: str

    model_config = ConfigDict(from_attributes=True)
