"""
copywriting.py (models)
-----------------------
Schema Pydantic untuk fitur Copywriting Library & AI Chatbot Generator.
"""

from typing import Literal, Optional
from pydantic import BaseModel, Field


class CopywritingTemplate(BaseModel):
    """Satu template copywriting di dalam kategori tertentu."""

    id: str
    code: str
    title: str
    category_id: str
    category_name: str
    goal: Optional[str] = None
    formula: Optional[str] = None
    template_text: str
    example_text: Optional[str] = None


class CopywritingCategory(BaseModel):
    """Kategori utama copywriting (mis. Product Marketing, Recruitment, dll.)."""

    id: str
    code: str
    name: str
    description: str
    templates: list[CopywritingTemplate] = Field(default_factory=list)


class CopywritingFormula(BaseModel):
    """Formula dasar copywriting (AIDA, PAS, FAB, dll.)."""

    name: str
    structure: str
    best_for: str


class CopywritingHookGroup(BaseModel):
    """Grup hook pembuka berdasarkan kategori."""

    name: str
    hooks: list[str] = Field(default_factory=list)


class CopywritingPlatformGuide(BaseModel):
    """Panduan penyesuaian copywriting berdasarkan platform."""

    platform: str
    character: str
    focus: str


class CopywritingCtaGoal(BaseModel):
    """Contoh CTA berdasarkan tujuan publikasi."""

    goal: str
    example: str


class CopywritingLibraryResponse(BaseModel):
    """Respons lengkap berisi semua kategori, template, formula, hook, dan CTA."""

    categories: list[CopywritingCategory]
    formulas: list[CopywritingFormula]
    platforms: list[CopywritingPlatformGuide]
    hook_groups: list[CopywritingHookGroup]
    cta_goals: list[CopywritingCtaGoal]
    total_templates: int


class ChatMessage(BaseModel):
    """Satu pesan dalam riwayat percakapan chatbot copywriting."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=8000)


class CopywritingGenerateRequest(BaseModel):
    """Request untuk menghasilkan copywriting melalui chatbot Gemini AI."""

    prompt: str = Field(..., min_length=2, max_length=4000)
    category_id: Optional[str] = None
    template_id: Optional[str] = None
    platform: Optional[str] = None
    formula: Optional[str] = None
    tone: Optional[str] = None
    history: list[ChatMessage] = Field(default_factory=list)


class CopywritingGenerateResponse(BaseModel):
    """Respons hasil generate copywriting dari Gemini AI."""

    reply: str
    used_template_id: Optional[str] = None
    used_template_title: Optional[str] = None
    used_category_name: Optional[str] = None
    platform: Optional[str] = None
    formula: Optional[str] = None
