import os

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings, save_gemini_api_key
from ..database import AnalysisRepository, get_db
from ..schemas import HealthResponse

router = APIRouter(prefix="/api", tags=["Health & Settings"])


class ApiKeyUpdateRequest(BaseModel):
    api_key: str = Field(..., min_length=1, max_length=300)


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    settings = get_settings()
    repo = AnalysisRepository(db)
    return HealthResponse(
        status="ok",
        gemini_configured=settings.is_gemini_configured,
        gemini_model=settings.gemini_model,
        database=repo.health_check(),
    )


@router.post("/settings/api-key", response_model=HealthResponse)
def configure_api_key(
    payload: ApiKeyUpdateRequest,
    db: Session = Depends(get_db),
) -> HealthResponse:
    if os.getenv("RENDER") or os.getenv("DISABLE_RUNTIME_KEY_UPDATE", "").lower() == "true":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "RUNTIME_KEY_UPDATE_DISABLED",
                "message": "Runtime API key updates are disabled on hosted deployments. Configure GEMINI_API_KEY in your hosting environment.",
            },
        )
    try:
        updated = save_gemini_api_key(payload.api_key)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_KEY_FORMAT", "message": str(exc)},
        ) from exc

    repo = AnalysisRepository(db)
    return HealthResponse(
        status="ok",
        gemini_configured=updated.is_gemini_configured,
        gemini_model=updated.gemini_model,
        database=repo.health_check(),
    )
