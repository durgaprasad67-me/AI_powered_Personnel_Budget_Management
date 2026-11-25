from fastapi import APIRouter

from app.schemas.common import HealthResponse

router = APIRouter(tags=["Health"])


# Health endpoint
@router.get("/health", response_model=HealthResponse)
async def health_check():
    return {"status": "ok"}

