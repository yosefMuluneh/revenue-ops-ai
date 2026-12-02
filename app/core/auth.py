import logging
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMembership

logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class WorkspaceContext:
    user: User
    workspace: Workspace
    role: str


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _verify_session_token(token: str, authorized_parties: list[str]) -> dict[str, Any]:
    if not settings.CLERK_JWT_KEY or not settings.CLERK_ISSUER:
        logger.error("Clerk JWT verification is not configured")
        raise HTTPException(status_code=503, detail="Authentication is not configured.")
    try:
        claims = jwt.decode(
            token,
            settings.CLERK_JWT_KEY.replace("\\n", "\n"),
            algorithms=["RS256"],
            issuer=settings.CLERK_ISSUER,
            options={"require": ["sub", "exp", "iat", "iss"]},
            leeway=5,
        )
    except jwt.PyJWTError as exc:
        raise _unauthorized() from exc

    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise _unauthorized()
    azp = claims.get("azp")
    if not authorized_parties or azp not in authorized_parties:
        raise _unauthorized()
    return claims


async def _clerk_profile(user_id: str) -> dict[str, Any]:
    if not settings.CLERK_SECRET_KEY:
        raise HTTPException(status_code=503, detail="Authentication profile lookup is not configured.")
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(
                f"https://api.clerk.com/v1/users/{user_id}",
                headers={"Authorization": f"Bearer {settings.CLERK_SECRET_KEY}"},
            )
    except httpx.HTTPError as exc:
        logger.warning("Clerk profile lookup unavailable; error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Account verification is temporarily unavailable.",
        ) from exc
    if response.status_code != 200:
        logger.warning("Clerk profile lookup failed; status=%s", response.status_code)
        raise HTTPException(status_code=401, detail="Unable to resolve the signed-in account.")
    payload = response.json()
    emails = payload.get("email_addresses") or []
    primary_id = payload.get("primary_email_address_id")
    primary = next((item for item in emails if item.get("id") == primary_id), None)
    if not primary or not primary.get("email_address") or primary.get("verification", {}).get("status") != "verified":
        raise HTTPException(status_code=403, detail="A verified Google email address is required.")
    first = payload.get("first_name") or ""
    last = payload.get("last_name") or ""
    return {
        "email": primary["email_address"].strip().lower(),
        "full_name": " ".join(part for part in (first, last) if part) or None,
        "image_url": payload.get("image_url"),
    }


async def get_current_workspace(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    allowed = [value.strip() for value in settings.CLERK_AUTHORIZED_PARTIES.split(",") if value.strip()]
    claims = _verify_session_token(credentials.credentials, allowed)
    user_id = claims["sub"]

    user = await db.get(User, user_id)
    if user is None:
        # Release the initial lookup transaction before calling Clerk over HTTP.
        await db.rollback()
        profile = await _clerk_profile(user_id)
        await db.execute(
            pg_insert(User)
            .values(id=user_id, **profile)
            .on_conflict_do_nothing(index_elements=["id"])
        )
    user = (
        await db.execute(
            select(User).where(User.id == user_id).with_for_update()
        )
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=503, detail="Unable to initialize the signed-in account.")

    membership = (
        await db.execute(
            select(WorkspaceMembership).where(WorkspaceMembership.user_id == user_id)
        )
    ).scalars().first()

    if membership is None:
        workspace = None
        legacy_email = (settings.LEGACY_WORKSPACE_OWNER_EMAIL or "").strip().lower()
        if legacy_email and user.email.lower() == legacy_email:
            workspace = (
                await db.execute(select(Workspace).where(Workspace.is_legacy.is_(True)))
            ).scalars().first()
        if workspace is None:
            workspace = Workspace(name=f"{user.full_name or user.email.split('@')[0]}'s workspace"[:120])
            db.add(workspace)
            await db.flush()
        membership = WorkspaceMembership(
            workspace_id=workspace.id,
            user_id=user_id,
            role="owner",
        )
        db.add(membership)
        await db.flush()
    else:
        workspace = await db.get(Workspace, membership.workspace_id)
        if workspace is None:
            raise HTTPException(status_code=403, detail="Workspace membership is invalid.")

    # RLS context is transaction-local and reapplied by the SQLAlchemy session hook.
    db.sync_session.info["workspace_id"] = workspace.id
    await db.execute(
        text("SELECT set_config('app.workspace_id', :workspace_id, true)"),
        {"workspace_id": workspace.id},
    )
    await db.commit()
    return WorkspaceContext(user=user, workspace=workspace, role=membership.role)
