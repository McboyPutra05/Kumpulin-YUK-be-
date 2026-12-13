"""
copywriting_service.py
----------------------
Service untuk mem-parsing `master-copywriting-template-library.md`
dan menghasilkan copywriting profesional menggunakan Google Gemini AI
dengan konteks penuh dari library template tersebut.
"""

import asyncio
import re
from pathlib import Path
from typing import Optional

import google.generativeai as genai

from app.config import settings
from app.models.copywriting import (
    CopywritingCategory,
    CopywritingCtaGoal,
    CopywritingFormula,
    CopywritingGenerateRequest,
    CopywritingGenerateResponse,
    CopywritingHookGroup,
    CopywritingLibraryResponse,
    CopywritingPlatformGuide,
    CopywritingTemplate,
)

GEMINI_MODEL = "gemini-2.5-flash"
MAX_RETRIES = 2
RETRY_BASE_DELAY = 8.0

# Mapping nomor BAGIAN (2..11) ke kode kategori sesuai BAGIAN 16 library
SECTION_CODE_MAP: dict[int, tuple[str, str]] = {
    2: ("PRD", "Product & Commercial Marketing"),
    3: ("EDU", "Campus & Educational Institution"),
    4: ("REC", "Recruitment & Career"),
    5: ("EVT", "Event & Campaign"),
    6: ("BRD", "Brand Awareness & Branding"),
    7: ("INF", "Informational & Announcement"),
    8: ("ENG", "Engagement & Community"),
    9: ("EDC", "Educational & Informative Content"),
    10: ("CSR", "Testimonial, Social Proof & Customer Relationship"),
    11: ("COR", "Public Relations & Corporate Communication"),
}


def _clean_pandoc_markdown(text: str) -> str:
    """Membersihkan karakter escape Pandoc (\\[ \\] dan trailing backslash)."""
    cleaned = text.replace("\\[", "[").replace("\\]", "]")
    # Hapus trailing backslash di akhir baris yang digunakan Pandoc sebagai <br>
    cleaned = re.sub(r"\\\s*$", "", cleaned, flags=re.MULTILINE)
    # Rapikan spasi/baris kosong berlebih
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "item"


class CopywritingService:
    """
    Mengelola parsing library template copywriting dan generasi copywriting berbasis Gemini AI.
    """

    SYSTEM_PROMPT_TEMPLATE = """Kamu adalah Senior Copywriter & Social Media Strategist profesional berbahasa Indonesia.
Kamu WAJIB mempelajari dan mengikuti seluruh pedoman, formula, struktur template, Hook Library, CTA Library, panduan penyesuaian platform, serta Checklist Evaluasi Copywriting dari dokumen Master Copywriting Template Library berikut ini:

=== MASTER COPYWRITING TEMPLATE LIBRARY ===
{library_markdown}
=== END OF LIBRARY ===

Tugas kamu:
Bantu pengguna membuat copywriting berkualitas tinggi yang siap dipublikasikan sesuai permintaan/brief mereka.

Aturan ketat yang harus kamu ikuti:
1. Terapkan formula yang paling tepat (AIDA, PAS, FAB, 4C, BAB, QUEST, FOMO, atau Storytelling) atau formula yang dipilih pengguna.
2. Sesuaikan gaya bahasa, panjang teks, dan format dengan **Platform** dan **Tone** yang dipilih pengguna (ikuti BAGIAN 14 panduan platform).
3. Jika pengguna memilih **Template Spesifik** atau **Kategori**, jadikan struktur template tersebut sebagai kerangka utama, lalu isi/adaptasikan dengan detail dari prompt pengguna.
4. Gunakan Hook pembuka yang kuat (terinspirasi dari BAGIAN 12 Hook Library) dan CTA yang relevan dengan tujuan konten (terinspirasi dari BAGIAN 13 CTA Library).
5. Isi semua bagian secara natural berdasarkan konteks dari pengguna. Jika ada detail spesifik yang belum diberikan pengguna (misalnya tanggal, link, atau harga), gunakan placeholder yang jelas seperti `[ISI TANGGAL]` atau `[LINK PEMBELIAN]` seminimal mungkin.
6. Sertakan hashtag yang relevan dan tertarget di bagian akhir bila sesuai dengan platformnya.
7. Berikan output dalam format Markdown yang bersih dan mudah disalin, dan di awal atau akhir boleh tambahkan catatan strategi singkat (Formula yang dipakai & Tips visual/CTA singkat) yang terpisah jelas dari isi copywriting utama.
8. Selalu gunakan bahasa Indonesia yang natural, persuasif, profesional, dan bebas typo sesuai EYD/KBBI (kecuali istilah teknis/marketing umum yang memang lazim dipakai).

{selection_context}
{conversation_history}
Permintaan / Brief Pengguna Terbaru:
{user_prompt}
"""

    def __init__(self):
        self._model = None
        self._raw_markdown: Optional[str] = None
        self._library_cache: Optional[CopywritingLibraryResponse] = None

    def _resolve_library_path(self) -> Path:
        """
        Mencari file master-copywriting-template-library.md.
        Prioritas: salinan di dalam backend (app/data) agar ikut ter-deploy ke Azure,
        lalu fallback ke root monorepo saat development lokal.
        """
        filename = "master-copywriting-template-library.md"
        candidates = [
            Path(__file__).resolve().parents[1] / "data" / filename,
            Path(__file__).resolve().parents[3] / filename,
            Path.cwd().parent / "master-copywriting-template-library.md",
            Path.cwd() / "master-copywriting-template-library.md",
        ]
        for path in candidates:
            if path.is_file():
                return path
        raise FileNotFoundError(
            "File 'master-copywriting-template-library.md' tidak ditemukan di root proyek."
        )

    def _load_raw_markdown(self) -> str:
        if self._raw_markdown is None:
            path = self._resolve_library_path()
            self._raw_markdown = path.read_text(encoding="utf-8")
        return self._raw_markdown

    def _get_model(self):
        if self._model is None:
            if not settings.gemini_api_key:
                raise ValueError(
                    "GEMINI_API_KEY belum diatur di file .env! "
                    "Dapatkan API key di: https://aistudio.google.com/"
                )
            genai.configure(api_key=settings.gemini_api_key)
            self._model = genai.GenerativeModel(GEMINI_MODEL)
        return self._model

    def get_library(self) -> CopywritingLibraryResponse:
        """Mem-parsing file markdown menjadi data kategori & template terstruktur."""
        if self._library_cache is not None:
            return self._library_cache

        raw_md = self._load_raw_markdown()
        sections = self._split_top_sections(raw_md)

        categories: list[CopywritingCategory] = []
        total_templates = 0

        for sec_num, (code, default_name) in SECTION_CODE_MAP.items():
            sec_text = sections.get(sec_num, "")
            if not sec_text:
                continue
            cat = self._parse_category_section(sec_num, code, default_name, sec_text)
            categories.append(cat)
            total_templates += len(cat.templates)

        formulas = self._default_formulas()
        platforms = self._default_platforms()
        cta_goals = self._default_cta_goals()
        hook_groups = self._parse_hooks_section(sections.get(12, ""))

        self._library_cache = CopywritingLibraryResponse(
            categories=categories,
            formulas=formulas,
            platforms=platforms,
            hook_groups=hook_groups,
            cta_goals=cta_goals,
            total_templates=total_templates,
        )
        return self._library_cache

    @staticmethod
    def _split_top_sections(raw_md: str) -> dict[int, str]:
        """Memecah dokumen berdasarkan header `# BAGIAN X. ...`."""
        pattern = re.compile(r"^#\s+BAGIAN\s+(\d+)\.\s*(.+)$", re.MULTILINE)
        matches = list(pattern.finditer(raw_md))
        result: dict[int, str] = {}
        for idx, match in enumerate(matches):
            sec_num = int(match.group(1))
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_md)
            result[sec_num] = raw_md[start:end].strip()
        return result

    def _parse_category_section(
        self, sec_num: int, code: str, default_name: str, sec_text: str
    ) -> CopywritingCategory:
        """Mem-parsing satu BAGIAN menjadi kategori beserta daftar templatenya."""
        cat_id = f"{code.lower()}-{_slugify(default_name)}"

        # Ambil paragraf deskripsi sebelum sub-heading `## ` pertama
        first_sub = re.search(r"^##\s+", sec_text, re.MULTILINE)
        intro_raw = sec_text[: first_sub.start()] if first_sub else sec_text
        intro_lines = [
            line.strip()
            for line in intro_raw.splitlines()
            if line.strip() and not line.strip().startswith("---")
        ]
        # Ambil 1-2 kalimat pertama deskripsi tanpa list karakteristik panjang
        desc_parts = []
        for line in intro_lines:
            if line.startswith("**Karakteristik") or line.startswith("-"):
                break
            desc_parts.append(line)
        description = _clean_pandoc_markdown(" ".join(desc_parts)) or default_name

        # Cari semua sub-bagian template `## A. Nama Template`
        sub_pattern = re.compile(r"^##\s+([A-Z])\.\s+(.+)$", re.MULTILINE)
        sub_matches = list(sub_pattern.finditer(sec_text))

        templates: list[CopywritingTemplate] = []
        for idx, match in enumerate(sub_matches):
            letter = match.group(1).strip()
            title = _clean_pandoc_markdown(match.group(2).strip())
            start = match.end()
            if idx + 1 < len(sub_matches):
                end = sub_matches[idx + 1].start()
            else:
                # Berhenti sebelum `## Cabang ...` atau akhir section
                tail_sub = re.search(r"^##\s+Cabang\b", sec_text[start:], re.MULTILINE)
                end = start + tail_sub.start() if tail_sub else len(sec_text)

            block = sec_text[start:end].strip()
            # Hapus horizontal rule penutup
            block = re.sub(r"\n-{3,}\s*$", "", block).strip()

            goal_match = re.search(r"\*\*Tujuan:\*\*\s*(.+?)(?=\n\n|\*\*Formula:|\Z)", block, re.DOTALL)
            goal = _clean_pandoc_markdown(goal_match.group(1).replace("\n", " ")) if goal_match else None

            formula_match = re.search(r"\*\*Formula:\*\*\s*(.+?)(?=\n\n|###|\Z)", block, re.DOTALL)
            formula = _clean_pandoc_markdown(formula_match.group(1).replace("\n", " ")) if formula_match else None

            template_body = ""
            example_body = None

            tpl_header = re.search(r"^###\s+Template\s*$", block, re.MULTILINE)
            ex_header = re.search(r"^###\s+Contoh implementasi\s*$", block, re.MULTILINE | re.IGNORECASE)

            if tpl_header:
                tpl_start = tpl_header.end()
                tpl_end = ex_header.start() if ex_header else len(block)
                template_body = _clean_pandoc_markdown(block[tpl_start:tpl_end])
            else:
                template_body = _clean_pandoc_markdown(block)

            if ex_header:
                example_body = _clean_pandoc_markdown(block[ex_header.end():])

            tpl_code = f"{code}-{letter}"
            tpl_id = f"{tpl_code.lower()}-{_slugify(title)}"

            templates.append(
                CopywritingTemplate(
                    id=tpl_id,
                    code=tpl_code,
                    title=title,
                    category_id=cat_id,
                    category_name=default_name,
                    goal=goal,
                    formula=formula,
                    template_text=template_body,
                    example_text=example_body,
                )
            )

        return CopywritingCategory(
            id=cat_id,
            code=code,
            name=default_name,
            description=description,
            templates=templates,
        )

    @staticmethod
    def _parse_hooks_section(sec_text: str) -> list[CopywritingHookGroup]:
        if not sec_text:
            return []
        pattern = re.compile(r"^##\s+\d+\.\s+(.+)$", re.MULTILINE)
        matches = list(pattern.finditer(sec_text))
        groups: list[CopywritingHookGroup] = []
        for idx, match in enumerate(matches):
            group_name = match.group(1).strip()
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(sec_text)
            block = sec_text[start:end]
            hooks = [
                _clean_pandoc_markdown(line.lstrip("-").strip().strip('"'))
                for line in block.splitlines()
                if line.strip().startswith("-")
            ]
            if hooks:
                groups.append(CopywritingHookGroup(name=group_name, hooks=hooks))
        return groups

    @staticmethod
    def _default_formulas() -> list[CopywritingFormula]:
        return [
            CopywritingFormula(name="AIDA", structure="Attention, Interest, Desire, Action", best_for="Promosi produk & kampanye konversi"),
            CopywritingFormula(name="PAS", structure="Problem, Agitate, Solution", best_for="Produk atau layanan pemecah masalah"),
            CopywritingFormula(name="FAB", structure="Feature, Advantage, Benefit", best_for="Pengenalan fitur & keunggulan produk"),
            CopywritingFormula(name="4C", structure="Clear, Concise, Compelling, Credible", best_for="Informasi publik & pengumuman resmi"),
            CopywritingFormula(name="BAB", structure="Before, After, Bridge", best_for="Menunjukkan transformasi produk/layanan"),
            CopywritingFormula(name="QUEST", structure="Qualify, Understand, Educate, Stimulate, Transition", best_for="Edukasi dan penawaran bernilai tinggi"),
            CopywritingFormula(name="FOMO", structure="Fear of Missing Out", best_for="Flash sale, kuota terbatas, dan deadline"),
            CopywritingFormula(name="Storytelling", structure="Context, Conflict, Resolution", best_for="Branding, kisah pelanggan, dan employer branding"),
        ]

    @staticmethod
    def _default_platforms() -> list[CopywritingPlatformGuide]:
        return [
            CopywritingPlatformGuide(platform="Instagram", character="Menarik, ringkas, visual-oriented", focus="Branding dan engagement"),
            CopywritingPlatformGuide(platform="TikTok", character="Hook kuat, conversational, cepat", focus="Retensi dan interaksi"),
            CopywritingPlatformGuide(platform="LinkedIn", character="Profesional, informatif, kredibel", focus="Karier dan bisnis"),
            CopywritingPlatformGuide(platform="Facebook", character="Komunikatif, deskriptif", focus="Komunitas dan informasi"),
            CopywritingPlatformGuide(platform="X", character="Singkat, aktual, langsung", focus="Diskusi dan informasi"),
            CopywritingPlatformGuide(platform="WhatsApp", character="Personal, jelas, langsung", focus="Komunikasi dan konversi"),
        ]

    @staticmethod
    def _default_cta_goals() -> list[CopywritingCtaGoal]:
        return [
            CopywritingCtaGoal(goal="Pembelian", example="Beli sekarang melalui link di bio!"),
            CopywritingCtaGoal(goal="Pendaftaran", example="Daftarkan dirimu sekarang!"),
            CopywritingCtaGoal(goal="Awareness", example="Kenali lebih jauh melalui website kami."),
            CopywritingCtaGoal(goal="Engagement", example="Bagikan pendapatmu di komentar!"),
            CopywritingCtaGoal(goal="Sharing", example="Tag teman yang perlu mengetahui informasi ini!"),
            CopywritingCtaGoal(goal="Saving", example="Simpan postingan ini sebagai referensi!"),
            CopywritingCtaGoal(goal="Recruitment", example="Kirimkan CV dan portfolio terbaikmu."),
            CopywritingCtaGoal(goal="Event", example="Amankan tempatmu sekarang!"),
        ]

    def find_template(self, template_id: Optional[str]) -> Optional[CopywritingTemplate]:
        if not template_id:
            return None
        library = self.get_library()
        for cat in library.categories:
            for tpl in cat.templates:
                if tpl.id == template_id or tpl.code.lower() == template_id.lower():
                    return tpl
        return None

    def find_category(self, category_id: Optional[str]) -> Optional[CopywritingCategory]:
        if not category_id:
            return None
        library = self.get_library()
        for cat in library.categories:
            if cat.id == category_id or cat.code.lower() == category_id.lower():
                return cat
        return None

    async def generate_copywriting(
        self, request: CopywritingGenerateRequest
    ) -> CopywritingGenerateResponse:
        """Menghasilkan copywriting via Gemini AI dengan mempelajari Master Template Library."""
        model = self._get_model()
        raw_library = self._load_raw_markdown()

        selected_template = self.find_template(request.template_id)
        selected_category = self.find_category(request.category_id)
        if selected_template and not selected_category:
            selected_category = self.find_category(selected_template.category_id)

        context_lines: list[str] = []
        if selected_category:
            context_lines.append(f"- Kategori Dipilih: {selected_category.name} ({selected_category.code})")
        if selected_template:
            context_lines.append(f"- Template Referensi Utama: {selected_template.code} — {selected_template.title}")
            if selected_template.formula:
                context_lines.append(f"- Formula Template: {selected_template.formula}")
            context_lines.append(f"Struktur Template:\n```\n{selected_template.template_text}\n```")
        if request.platform and request.platform.lower() != "otomatis":
            context_lines.append(f"- Target Platform: {request.platform}")
        if request.formula and request.formula.lower() != "otomatis":
            context_lines.append(f"- Formula Copywriting Diminta: {request.formula}")
        if request.tone and request.tone.lower() != "otomatis":
            context_lines.append(f"- Tone of Voice Diminta: {request.tone}")

        selection_context = (
            "Konteks Pengaturan Pengguna:\n" + "\n".join(context_lines)
            if context_lines
            else "Konteks Pengaturan Pengguna: Bebas / Otomatis sesuai brief terbaik dari library."
        )

        # Format riwayat chat (maks 8 pesan terakhir agar fokus)
        history_text = ""
        if request.history:
            recent = request.history[-8:]
            turns = []
            for msg in recent:
                role_label = "User" if msg.role == "user" else "Assistant"
                turns.append(f"{role_label}: {msg.content}")
            history_text = "Riwayat Percakapan Sebelumnya:\n" + "\n".join(turns) + "\n"

        prompt = self.SYSTEM_PROMPT_TEMPLATE.format(
            library_markdown=raw_library,
            selection_context=selection_context,
            conversation_history=history_text,
            user_prompt=request.prompt,
        )

        last_exception: Optional[Exception] = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = await model.generate_content_async(prompt)
                if not response.candidates:
                    raise ValueError(
                        "Gemini AI mengembalikan respons kosong. Silakan sesuaikan brief Anda."
                    )
                reply_text = response.text.strip()
                return CopywritingGenerateResponse(
                    reply=reply_text,
                    used_template_id=selected_template.id if selected_template else None,
                    used_template_title=selected_template.title if selected_template else None,
                    used_category_name=selected_category.name if selected_category else None,
                    platform=request.platform,
                    formula=request.formula or (selected_template.formula if selected_template else None),
                )
            except Exception as e:
                last_exception = e
                err_str = str(e).lower()
                is_rate_limit = "429" in str(e) or "resource_exhausted" in err_str or "rate limit" in err_str
                if is_rate_limit and attempt < MAX_RETRIES:
                    await asyncio.sleep(RETRY_BASE_DELAY * attempt)
                    continue
                raise

        raise last_exception or RuntimeError("Gagal memanggil Gemini AI.")


copywriting_service = CopywritingService()
