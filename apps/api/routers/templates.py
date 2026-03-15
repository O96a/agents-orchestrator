"""
routers/templates.py — Template registry REST endpoints.
Task 2.9
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from core.dependencies import get_current_user, require_admin
from models.user import User
from schemas.template import TemplateDetailResponse, TemplateResponse, TemplateValidateResponse
from services import template_registry

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=list[TemplateResponse])
async def list_templates(
    _: Annotated[User, Depends(get_current_user)],
    category: str | None = None,
) -> list[TemplateResponse]:
    """List all available agent templates, optionally filtered by category."""
    templates = template_registry.get_all()
    if category:
        templates = [t for t in templates if t.metadata.category == category]
    return [template_registry.to_response(t) for t in templates]


@router.get("/{name}", response_model=TemplateDetailResponse)
async def get_template(
    name: str,
    _: Annotated[User, Depends(get_current_user)],
) -> TemplateDetailResponse:
    """Return full template details including raw YAML-derived dict."""
    template = template_registry.get_by_name(name)
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template '{name}' not found",
        )
    return template_registry.to_detail_response(template)


@router.post("/{name}/validate", response_model=TemplateValidateResponse)
async def validate_template(
    name: str,
    _: Annotated[User, Depends(get_current_user)],
) -> TemplateValidateResponse:
    """Confirm that a named template passes Pydantic schema validation."""
    template = template_registry.get_by_name(name)
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template '{name}' not found",
        )
    return TemplateValidateResponse(
        valid=True,
        name=name,
        version=template.metadata.version,
    )


@router.post("/reload", status_code=status.HTTP_200_OK)
async def reload_templates(
    _: Annotated[User, Depends(require_admin)],
) -> dict:
    """Admin-only: force a hot-reload of all templates from disk."""
    template_registry.refresh_cache()
    return {
        "message": "Templates reloaded",
        "count": len(template_registry.get_all()),
    }
