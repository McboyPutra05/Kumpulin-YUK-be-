"""
scraper.py (endpoints)
----------------------
Endpoint REST API untuk memicu proses scraping:
- POST /scrape — trigger scraping untuk tanggal dan sumber tertentu
"""

from fastapi import APIRouter, BackgroundTasks, Depends, status
from fastapi.responses import JSONResponse

from app.api.deps import get_article_service, get_current_user
from app.models.article import ScrapeRequest, ScrapeStatusResponse
from app.services.article_service import ArticleService

router = APIRouter(
    prefix="/scrape",
    tags=["Scraper"],
    dependencies=[Depends(get_current_user)],
)


@router.post(
    "/",
    response_model=ScrapeStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger scraping artikel",
    description=(
        "Memulai proses scraping artikel berita dari portal yang dipilih "
        "untuk tanggal tertentu. Proses dijalankan secara sinkron (tunggu hingga selesai)."
    ),
)
async def trigger_scrape(
    request: ScrapeRequest,
    background_tasks: BackgroundTasks,
    service: ArticleService = Depends(get_article_service),
) -> ScrapeStatusResponse:
    """
    Endpoint untuk memulai proses scraping.

    Menerima body JSON:
    ```json
    {
        "date": "2025-01-15",
        "sources": ["kompas", "detik"]
    }
    ```

    Proses scraping dijalankan di background (BackgroundTasks) agar tidak terjadi
    request timeout (Failed to fetch) di sisi frontend.
    """
    background_tasks.add_task(
        service.scrape_and_save,
        target_date=request.date,
        sources=request.sources,
        category=request.category,
    )
    
    return ScrapeStatusResponse(
        task_id=f"scrape_{request.date}",
        status="pending",
        message="Proses scraping sedang berjalan di latar belakang...",
        articles_scraped=0,
        articles_summarized=0
    )
