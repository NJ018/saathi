from fastapi import APIRouter

from app.personas.registry import PERSONAS

router = APIRouter(prefix="/personas", tags=["personas"])


@router.get("")
def list_personas():
    return [
        {"key": p.key, "label": p.label, "adults_only": p.adults_only}
        for p in PERSONAS.values()
    ]
