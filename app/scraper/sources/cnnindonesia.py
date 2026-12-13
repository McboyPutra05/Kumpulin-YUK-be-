from datetime import date
from typing import Optional

from app.scraper.base_scraper import BaseScraper, RawArticle
from app.scraper.utils import clean_text


class CNNIndonesiaScraper(BaseScraper):
    """
    Scraper untuk portal berita CNN Indonesia.
    """

    source_name = "cnnindonesia"
    BASE_URL = "https://www.cnnindonesia.com"

    CATEGORY_MAP = {
        "nasional": "nasional",
        "teknologi": "teknologi",
        "olahraga": "olahraga",
        "otomotif": "otomotif",
        "ekonomi": "ekonomi",
        "hiburan": "hiburan",
        "edukasi": "edukasi",
        "travel": "gaya-hidup",
        "trending": "nasional",
        "semua": "semua",
    }

    async def get_article_urls_by_date(self, target_date: date, category: Optional[str] = None) -> list[str]:
        date_str = target_date.strftime("%Y/%m/%d")
        date_pattern = target_date.strftime("%Y%m%d")
        all_urls: list[str] = []
        page = 1

        channel = ""
        if category and category.lower() in self.CATEGORY_MAP and self.CATEGORY_MAP[category.lower()] != "semua":
            channel = f"/{self.CATEGORY_MAP[category.lower()]}"

        while True:
            # Contoh URL: https://www.cnnindonesia.com/indeks/2?date=2026/06/18&page=1
            index_url = f"{self.BASE_URL}{channel}/indeks/2?date={date_str}&page={page}"
            html = await self._fetch(index_url)

            if not html:
                break

            soup = self._parse_html(html)
            
            # Cari link artikel
            article_links = soup.select("a[href*='cnnindonesia.com']")
            
            new_found = 0
            for a_tag in article_links:
                href = a_tag.get("href", "")
                if href and len(href) > 40 and not href.startswith("https://www.cnnindonesia.com/indeks"):
                    if date_pattern in href and "-" in href:
                        if href not in all_urls:
                            all_urls.append(href)
                            new_found += 1

            print(f"   [Page] Halaman {page}: ditemukan {new_found} URL baru.")
            
            if new_found == 0:
                break
                
            page += 1
            if page > 50:  # Batas maksimal untuk menghindari loop tak terbatas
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
        # Verifikasi tanggal mutlak
        meta_date = soup.find("meta", property="article:published_time") or soup.find("meta", attrs={"name": "pubdate"})
        if meta_date and meta_date.get("content"):
            pub_time_str = meta_date.get("content")[:10]  # YYYY-MM-DD
            if pub_time_str != target_date.strftime("%Y-%m-%d") and pub_time_str.replace("/", "-") != target_date.strftime("%Y-%m-%d"):
                print(f"   [!] Tanggal artikel CNN ({pub_time_str}) tidak sesuai target ({target_date}). Dilewati.")
                return None
        content_div = (
            soup.select_one("div.detail-text")
            or soup.select_one("div.content-detail")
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
