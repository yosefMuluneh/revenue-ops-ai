from fastapi import APIRouter, Depends

from app.core.auth import WorkspaceContext, get_current_workspace
from app.schemas.auth import CurrentUserResponse

router = APIRouter()


@router.get("/me", response_model=CurrentUserResponse)
async def current_user(context: WorkspaceContext = Depends(get_current_workspace)):
    return CurrentUserResponse(
        id=context.user.id,
        email=context.user.email,
        full_name=context.user.full_name,
        image_url=context.user.image_url,
        workspace_id=context.workspace.id,
        workspace_name=context.workspace.name,
        role=context.role,
    )
