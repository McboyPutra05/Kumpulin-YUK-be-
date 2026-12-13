from datetime import date
from typing import Optional

from app.scraper.base_scraper import BaseScraper, RawArticle
from app.scraper.utils import clean_text


class Liputan6Scraper(BaseScraper):
    """
    Scraper untuk portal berita Liputan6.
    """

    source_name = "liputan6"
    BASE_URL = "https://www.liputan6.com"

    CATEGORY_MAP = {
        "nasional": "news",
        "teknologi": "tekno",
        "olahraga": "bola",
        "otomotif": "otomotif",
        "ekonomi": "bisnis",
        "hiburan": "showbiz",
        "edukasi": "news", # Liputan6 doesn't have a dedicated edu channel in top level usually
        "travel": "lifestyle",
        "trending": "hot",
        "semua": "semua",
    }

    async def get_article_urls_by_date(self, target_date: date, category: Optional[str] = None) -> list[str]:
        date_str = target_date.strftime("%Y/%m/%d")
        all_urls: list[str] = []
        page = 1

        channel = ""
        if category and category.lower() in self.CATEGORY_MAP and self.CATEGORY_MAP[category.lower()] != "semua":
            channel = f"/{self.CATEGORY_MAP[category.lower()]}"

        while True:
            # Contoh URL: https://www.liputan6.com/indeks/2026/06/18?page=1 atau https://www.liputan6.com/tekno/indeks/2026/06/18?page=1
            index_url = f"{self.BASE_URL}{channel}/indeks/{date_str}?page={page}"
            html = await self._fetch(index_url)

            if not html:
                break

            soup = self._parse_html(html)
            
            # Cari link artikel di indeks
            article_links = soup.select("a[href*='liputan6.com']")
            
            new_found = 0
            for a_tag in article_links:
                href = a_tag.get("href", "")
                if href and len(href) > 40 and "/read/" in href:
                    if href not in all_urls:
                        all_urls.append(href)
                        new_found += 1

            print(f"   [Page] Halaman {page}: ditemukan {new_found} URL baru.")
            
            if new_found == 0:
                break
                
            page += 1
            if page > 50:
                break

        return all_urls

    async def scrape_article(self, url: str, target_date: date) -> Optional[RawArticle]:
        html = await self._fetch(url)
        if not html:
            return None

        soup = self._parse_html(html)

        # --- JUDUL ---
        title_tag = soup.select_one("h1")
        if not title_tag:
            return None
        title = clean_text(title_tag.get_text())

        # --- KONTEN ---
        # Verifikasi tanggal melalui meta property
        meta_date = soup.find("meta", property="article:published_time")
        if meta_date and meta_date.get("content"):
            pub_time_str = meta_date.get("content")[:10]  # YYYY-MM-DD
            if pub_time_str != target_date.strftime("%Y-%m-%d"):
                print(f"   [!] Tanggal artikel Liputan6 ({pub_time_str}) tidak sesuai target ({target_date}). Dilewati.")
                return None
        content_div = (
            soup.select_one("div.article-content-body__item-content")
            or soup.select_one("div[class*='article-content-body']")
        )
        
        if not content_div:
            return None

        paragraphs = content_div.find_all("p")
        content = clean_text(" ".join(p.get_text() for p in paragraphs))

        if not content or len(content) < 50:
            return None

        return RawArticle(
            title=title,
            url=url,
            source=self.source_name,
            published_date=target_date,
            content=content,
        )
