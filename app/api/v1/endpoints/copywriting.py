"""
copywriting.py (endpoints)
--------------------------
Endpoint REST API untuk fitur Copywriting Library & AI Chatbot Generator:
- GET  /copywriting/library  — ambil seluruh kategori, template, formula, hook & panduan platform
- POST /copywriting/generate — generate copywriting via Gemini AI berbasis Master Library
"""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.models.copywriting import (
    CopywritingGenerateRequest,
    CopywritingGenerateResponse,
    CopywritingLibraryResponse,
)
from app.services.copywriting_service import copywriting_service

router = APIRouter(
    prefix="/copywriting",
    tags=["Copywriting"],
    dependencies=[Depends(get_current_user)],
)


@router.get(
    "/library",
    response_model=CopywritingLibraryResponse,
    summary="Ambil library kategori & template copywriting",
    description=(
        "Mengambil seluruh kategori dan template copywriting dari "
        "master-copywriting-template-library.md beserta formula, hook library, dan panduan platform."
    ),
)
async def get_copywriting_library() -> CopywritingLibraryResponse:
    try:
        return copywriting_service.get_library()
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.post(
    "/generate",
    response_model=CopywritingGenerateResponse,
    summary="Generate copywriting dengan AI Chatbot",
    description=(
        "Menghasilkan copywriting sesuai brief pengguna dengan memanfaatkan "
        "Gemini AI yang telah mempelajari Master Copywriting Template Library."
    ),
)
async def generate_copywriting(
    request: CopywritingGenerateRequest,
) -> CopywritingGenerateResponse:
    try:
        return await copywriting_service.generate_copywriting(request)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gagal menghasilkan copywriting: {str(e)}",
        )
