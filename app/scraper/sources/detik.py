"""
detik.py
--------
Implementasi scraper untuk Detik.com.

URL pencarian berdasarkan tanggal:
  https://www.detik.com/search/searchall?query=&siteid=3&sortby=time&types=artikel&date=DD/MM/YYYY

Selector telah diverifikasi terhadap HTML aktual Detik.com (Mei 2025).

CATATAN: Detik.com memiliki banyak sub-portal (news, finance, sport, dsb.).
Scraper ini fokus pada kanal berita utama melalui endpoint search.
"""

from datetime import date
from typing import Optional

from app.scraper.base_scraper import BaseScraper, RawArticle
from app.scraper.utils import clean_text


class DetikScraper(BaseScraper):
    """
    Scraper untuk portal berita Detik.com.

    Strategi: Gunakan endpoint indeks Detik yang spesifik untuk sub-portal
    agar filter tanggal benar-benar akurat.
    """

    source_name = "detik"
    
    CATEGORY_MAP = {
        "nasional": "news",
        "teknologi": "inet",
        "olahraga": "sport",
        "otomotif": "oto",
        "ekonomi": "finance",
        "hiburan": "hot",
        "edukasi": "edukasi",
        "travel": "travel",
        "trending": "news",
        "semua": "news", # Gunakan news sebagai default untuk semua
    }

    async def get_article_urls_by_date(self, target_date: date, category: Optional[str] = None) -> list[str]:
        """
        Mengambil URL artikel dari halaman indeks Detik yang difilter berdasarkan tanggal.
        """
        # Format tanggal indeks Detik: MM/DD/YYYY
        date_str = target_date.strftime("%m/%d/%Y")
        all_urls: list[str] = []
        page = 1

        subdomain = "news"
        if category and category.lower() in self.CATEGORY_MAP:
            subdomain = self.CATEGORY_MAP[category.lower()]

        while True:
            # Contoh URL: https://news.detik.com/indeks?date=10/10/2026&page=1
            index_url = f"https://{subdomain}.detik.com/indeks?date={date_str}&page={page}"
            
            html = await self._fetch(index_url)

            if not html:
                break

            soup = self._parse_html(html)

            # Selector utama: kartu artikel di halaman indeks Detik
            # Struktur aktual: <article class="list-content__item"> > <div class="media__text"> > <a class="media__link">
            article_links = soup.select("article.list-content__item .media__link")

            # Fallback: coba selector alternatif jika struktur berubah
            if not article_links:
                article_links = soup.select(".list-content__item a[href*='detik.com']")

            if not article_links:
                # Coba selector yang lebih lebar
                article_links = soup.select("article a[href*='detik.com']")

            if not article_links:
                print(f"   [Info] Tidak ada hasil di halaman {page}, berhenti.")
                break

            found_count = 0
            for a_tag in article_links:
                href = a_tag.get("href", "")
                if href and href.startswith("http") and "detik.com" in href:
                    # Filter: hindari URL navigasi (kategori, tag, dsb.)
                    if any(skip in href for skip in ["/tag/", "/kategori/", "search"]):
                        continue
                    all_urls.append(href)
                    found_count += 1

            print(f"   [Page] Halaman {page}: ditemukan {found_count} URL.")
            page += 1

            if page > 50:
                break

        return list(dict.fromkeys(all_urls))

    async def scrape_article(self, url: str, target_date: date) -> Optional[RawArticle]:
        """
        Mengambil judul dan konten lengkap dari satu URL artikel Detik.
        """
        html = await self._fetch(url)
        if not html:
            return None

        soup = self._parse_html(html)

        # --- JUDUL ---
        # Detik menggunakan <h1 class="detail__title"> pada halaman artikel
        title_tag = (
            soup.select_one("h1.detail__title")
            or soup.select_one("h1.itp_title")
            or soup.select_one("h1")
        )
        if not title_tag:
            return None
        title = clean_text(title_tag.get_text())

        # --- KONTEN ---
        # Verifikasi tanggal mutlak via meta tags
        meta_date = soup.find("meta", property="article:published_time") or soup.find("meta", attrs={"name": "pubdate"})
        if meta_date and meta_date.get("content"):
            pub_time_str = meta_date.get("content")[:10]  # YYYY-MM-DD
            if pub_time_str != target_date.strftime("%Y-%m-%d") and pub_time_str.replace("/", "-") != target_date.strftime("%Y-%m-%d"):
                print(f"   [!] Tanggal artikel Detik ({pub_time_str}) tidak sesuai target ({target_date}). Dilewati.")
                return None
        # Detik menyimpan body artikel di <div class="detail__body-text itp_bodycontent">
        content_div = (
            soup.select_one("div.detail__body-text")
            or soup.select_one("div.itp_bodycontent")
            or soup.select_one("div[class*='detail__body']")
        )
        if not content_div:
            return None

        # Hapus elemen tidak relevan (iklan, related articles)
        for unwanted in content_div.select(
            "div.detail__body-tag, div.ads, .ads-placeholder, "
            ".inread, script, style, .googletag"
        ):
            unwanted.decompose()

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
