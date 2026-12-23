#!/usr/bin/env python3
"""Сборка статического сайта Bizarre World: Stand Evolution (BW:SE).

Читает Markdown-файлы из content/, шаблоны из templates/ и складывает
готовый сайт в dist/. Запуск:  python build.py
"""
from __future__ import annotations

import html as html_lib
import json
import os
import re
import shutil
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import markdown
import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parent
CONTENT_DIR = ROOT / "content"
TEMPLATES_DIR = ROOT / "templates"
ASSETS_DIR = ROOT / "assets"
PUBLIC_DIR = ROOT / "public"
DIST_DIR = ROOT / "dist"

MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)

FRONT_MATTER_RE = re.compile(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n", re.S)
WORDS_RE = re.compile(r"[0-9A-Za-zА-Яа-яЁё]+")

VIDEO_EXTENSIONS = (".mp4", ".webm", ".mov", ".m4v", ".ogv")
IMG_TAG_RE = re.compile(r"<img\s+([^>]*?)/?>", re.I)
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
PARAGRAPH_LINK_RE = re.compile(
    r'<p>\s*<a href="(https?://[^"]+)"[^>]*>.*?</a>\s*</p>', re.S | re.I
)
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,}$")

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def make_slugify(used_ids: set[str]):
    """Якоря заголовков: транслит с русского + уникальность в пределах статьи."""
    def slugify(value: str, separator: str) -> str:
        text = "".join(TRANSLIT.get(ch, ch) for ch in str(value).strip().lower())
        slug = re.sub(r"[^a-z0-9]+", separator, text).strip(separator) or "section"
        candidate = slug
        counter = 2
        while candidate in used_ids:
            candidate = f"{slug}{separator}{counter}"
            counter += 1
        used_ids.add(candidate)
        return candidate

    return slugify


def detect_base() -> str:
    """Базовый путь сайта.

    На GitHub Pages проектный сайт живёт по адресу /<repo>/, а сайт
    <user>.github.io — в корне. Можно переопределить через SITE_BASE.
    """
    env = os.environ.get("SITE_BASE", "").strip()
    if env:
        return "/" if env == "/" else "/" + env.strip("/") + "/"
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        name = repo.split("/", 1)[1]
        if not name.lower().endswith(".github.io"):
            return f"/{name}/"
    return "/"


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def format_date(value) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        try:
            value = datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return value
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return f"{value.day} {MONTHS[value.month - 1]} {value.year}"
    return str(value)


def date_iso(value) -> str:
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")


def format_date_short(value) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        try:
            value = datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return value
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    return str(value)


def latest_date_text(pages: list[dict]) -> str:
    dated = [p for p in pages if p.get("date")]
    if not dated:
        return ""
    newest = max(dated, key=lambda p: sort_key_date(p["date"]))
    return newest["date_text"]


def sort_key_date(value) -> float:
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.toordinal()
    if isinstance(value, str):
        try:
            return datetime.strptime(value, "%Y-%m-%d").date().toordinal()
        except ValueError:
            return 0
    return 0


def plural(count: int, forms) -> str:
    n = abs(count)
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def reading_time(body: str) -> int:
    words = len(WORDS_RE.findall(body))
    return max(1, round(words / 180))


def is_video_url(url: str) -> bool:
    path = url.split("#", 1)[0].split("?", 1)[0].lower()
    return path.endswith(VIDEO_EXTENSIONS)


def convert_video_images(html_text: str) -> str:
    """Картинка со ссылкой на видеофайл (mp4/webm/...) превращается в плеер."""
    def replace(match: re.Match) -> str:
        attrs = dict(ATTR_RE.findall(match.group(1)))
        src = attrs.get("src", "")
        if not is_video_url(src):
            return match.group(0)
        alt = attrs.get("alt", "").strip()
        caption = f"<figcaption>{alt}</figcaption>" if alt else ""
        return (
            '<figure class="media-video">'
            f'<video controls playsinline preload="metadata" src="{src}"></video>'
            f"{caption}</figure>"
        )

    result = IMG_TAG_RE.sub(replace, html_text)
    # Убираем обёртку <p> вокруг плеера, чтобы не было <p><figure>…</figure></p>.
    result = re.sub(
        r'<p>\s*(<figure class="media-video">.*?</figure>)\s*</p>',
        r"\1",
        result,
        flags=re.S,
    )
    return result


def video_embed_url(url: str) -> str | None:
    """Ссылка на YouTube или Rutube -> адрес для встроенного плеера."""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]

    if host == "youtu.be":
        vid = parsed.path.lstrip("/").split("/")[0]
        if vid and VIDEO_ID_RE.fullmatch(vid):
            return f"https://www.youtube-nocookie.com/embed/{vid}"
        return None

    if host in ("youtube.com", "m.youtube.com", "music.youtube.com"):
        vid = ""
        if parsed.path == "/watch":
            vid = parse_qs(parsed.query).get("v", [""])[0]
        elif parsed.path.startswith(("/shorts/", "/embed/", "/live/")):
            parts = parsed.path.split("/")
            vid = parts[2] if len(parts) > 2 else ""
        if vid and VIDEO_ID_RE.fullmatch(vid):
            return f"https://www.youtube-nocookie.com/embed/{vid}"
        return None

    if host == "rutube.ru":
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] == "video":
            vid = parts[1]
        elif len(parts) >= 3 and parts[0] == "play" and parts[1] == "embed":
            vid = parts[2]
        else:
            vid = ""
        if vid and VIDEO_ID_RE.fullmatch(vid):
            return f"https://rutube.ru/play/embed/{vid}"
        return None

    return None


def embed_video_links(html_text: str) -> str:
    """Абзац, состоящий из одной ссылки на YouTube/Rutube, становится плеером."""
    def replace(match: re.Match) -> str:
        embed = video_embed_url(html_lib.unescape(match.group(1)))
        if not embed:
            return match.group(0)
        return (
            '<figure class="media-video"><div class="video-frame">'
            f'<iframe src="{embed}" title="Видео" loading="lazy" '
            'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" '
            "allowfullscreen></iframe></div></figure>"
        )

    return PARAGRAPH_LINK_RE.sub(replace, html_text)


def link_video_lines(body: str) -> str:
    """Голые ссылки на YouTube/Rutube отдельной строкой делаем Markdown-ссылками."""
    lines = []
    for line in body.splitlines():
        stripped = line.strip()
        if stripped and " " not in stripped and video_embed_url(stripped):
            lines.append(f"[{stripped}]({stripped})")
        else:
            lines.append(line)
    return "\n".join(lines)


def asset_url(value: str, base: str) -> str:
    """Локальный путь из CMS (/images/uploads/...) с учётом базового пути сайта."""
    value = value.strip()
    if not value:
        return ""
    if value.startswith("/") and not value.startswith("//"):
        return base + value.lstrip("/")
    return value


def render_blocks(blocks: list, base: str) -> tuple[str, str]:
    """Содержимое статьи из блоков Pages CMS: текст, картинка/гифка, видео, YouTube/Rutube."""
    parts: list[str] = []
    tocs: list[str] = []
    used_ids: set[str] = set()

    for block in blocks:
        if not isinstance(block, dict):
            continue
        kind = str(block.get("_block") or block.get("type") or "text")
        caption = str(block.get("caption") or "").strip()
        cap_html = (
            f"<figcaption>{html_lib.escape(caption)}</figcaption>" if caption else ""
        )

        if kind == "text":
            text = str(block.get("text") or "")
            if not text.strip():
                continue
            html_i, toc_i = render_markdown(text, base, used_ids)
            parts.append(html_i)
            if toc_i:
                tocs.append(toc_i)

        elif kind == "image":
            src = asset_url(str(block.get("file") or ""), base)
            if not src:
                continue
            alt = html_lib.escape(caption, quote=True)
            parts.append(
                '<figure class="media-image">'
                f'<img src="{html_lib.escape(src, quote=True)}" alt="{alt}" loading="lazy">'
                f"{cap_html}</figure>"
            )

        elif kind == "video":
            src = asset_url(str(block.get("file") or ""), base)
            if not src:
                continue
            parts.append(
                '<figure class="media-video">'
                f'<video controls playsinline preload="metadata" src="{html_lib.escape(src, quote=True)}"></video>'
                f"{cap_html}</figure>"
            )

        elif kind == "embed":
            url = str(block.get("url") or "").strip()
            embed = video_embed_url(url) if url else None
            if embed:
                parts.append(
                    '<figure class="media-video"><div class="video-frame">'
                    f'<iframe src="{embed}" title="Видео" loading="lazy" '
                    'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" '
                    "allowfullscreen></iframe></div>"
                    f"{cap_html}</figure>"
                )
            elif url:
                safe_url = html_lib.escape(url, quote=True)
                parts.append(
                    f'<p><a href="{safe_url}" target="_blank" rel="noopener">{html_lib.escape(url)}</a></p>'
                )

    return "\n".join(parts), "\n".join(tocs)


def render_markdown(
    body: str, base: str, used_ids: set[str] | None = None
) -> tuple[str, str]:
    if used_ids is None:
        used_ids = set()
    md = markdown.Markdown(
        extensions=["extra", "sane_lists", "toc"],
        extension_configs={
            "toc": {
                "toc_depth": "2-3",
                "permalink": False,
                "slugify": make_slugify(used_ids),
            }
        },
    )
    html_text = md.convert(link_video_lines(body))
    toc = md.toc if getattr(md, "toc_tokens", None) else ""

    # Видео: вставленное как картинка видеофайл или ссылка на YouTube/Rutube.
    html_text = convert_video_images(html_text)
    html_text = embed_video_links(html_text)

    # Корневые ссылки и картинки (например, /images/uploads/... из CMS)
    # должны учитывать базовый путь сайта на GitHub Pages.
    if base != "/":
        html_text = re.sub(
            r'(src|href)="/(?!/)',
            lambda m: f'{m.group(1)}="{base}',
            html_text,
        )

    # Внешние ссылки открываем в новой вкладке.
    html_text = re.sub(
        r'<a href="(https?://[^"]+)"',
        r'<a href="\1" target="_blank" rel="noopener"',
        html_text,
    )
    return html_text, toc


def parse_page(path: Path, section_meta: dict, base: str) -> dict | None:
    text = path.read_text(encoding="utf-8")
    match = FRONT_MATTER_RE.match(text)
    meta = {}
    body = text
    if match:
        meta = yaml.safe_load(match.group(1)) or {}
        body = text[match.end():]

    if meta.get("draft") is True:
        return None

    blocks = meta.get("blocks") or []
    if isinstance(blocks, list) and blocks:
        html, toc = render_blocks(blocks, base)
        reading_source = " ".join(
            str(b.get("text") or "") + " " + str(b.get("caption") or "")
            for b in blocks
            if isinstance(b, dict)
        )
    else:
        html, toc = render_markdown(body, base)
        reading_source = body

    raw_date = meta.get("date")
    slug = path.stem
    raw_order = meta.get("order")
    try:
        order = int(raw_order) if raw_order not in (None, "") else 9999
    except (TypeError, ValueError):
        order = 9999

    video = str(meta.get("video") or "").strip()
    if video.startswith("/") and not video.startswith("//"):
        video_src = base + video.lstrip("/")
    else:
        video_src = video

    return {
        "slug": slug,
        "title": meta.get("title") or slug.replace("-", " ").capitalize(),
        "description": meta.get("description") or "",
        "date": raw_date,
        "date_text": format_date(raw_date),
        "date_short": format_date_short(raw_date),
        "date_iso": date_iso(raw_date),
        "author": meta.get("author") or "",
        "tags": meta.get("tags") or [],
        "order": order,
        "reading_time": reading_time(reading_source),
        "html": html,
        "toc": toc,
        "video_src": video_src,
        "section": section_meta["slug"],
        "section_meta": section_meta,
        "url": f"{base}{section_meta['slug']}/{slug}/",
    }


def sort_items(items: list[dict], mode: str) -> list[dict]:
    if mode == "date":
        return sorted(items, key=lambda p: sort_key_date(p["date"]), reverse=True)
    return sorted(
        items,
        key=lambda p: (p["order"], -sort_key_date(p["date"])),
    )


def write_html(path: Path, html: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8", newline="\n")


def main() -> None:
    site = load_yaml(ROOT / "site.config.yml")
    base = detect_base()
    sections_cfg = site.get("sections") or {}

    # Каждая сборка начинается с чистого dist/, чтобы не оставалось старых файлов.
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)

    def rel(path: str = "") -> str:
        return base + str(path).lstrip("/")

    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.globals.update(
        rel=rel,
        base=base,
        year=datetime.now().year,
    )

    # Собираем все разделы и материалы.
    sections: list[dict] = []
    for slug, cfg in sections_cfg.items():
        section_meta = {
            "slug": slug,
            "label": cfg.get("label", slug),
            "description": cfg.get("description", ""),
            "accent": cfg.get("accent", "wisteria"),
            "sort": cfg.get("sort", "manual"),
            "unit": cfg.get("unit") or ["материал", "материала", "материалов"],
            "url": f"{base}{slug}/",
        }
        folder = CONTENT_DIR / slug
        pages: list[dict] = []
        if folder.is_dir():
            for path in sorted(folder.glob("*.md")):
                page = parse_page(path, section_meta, base)
                if page is not None:
                    pages.append(page)
        pages = sort_items(pages, section_meta["sort"])
        section_meta["pages"] = pages
        section_meta["count"] = len(pages)
        section_meta["count_text"] = f"{len(pages)} {plural(len(pages), section_meta['unit'])}"
        section_meta["last_modified"] = latest_date_text(pages)
        sections.append(section_meta)

    all_pages = [p for s in sections for p in s["pages"]]
    site_last_modified = latest_date_text(all_pages)

    def common(active: str, active_page: str | None = None) -> dict:
        return {
            "site": site,
            "sections": sections,
            "active": active,
            "active_page": active_page,
            "last_modified": site_last_modified,
        }

    # Главная страница.
    write_html(
        DIST_DIR / "index.html",
        env.get_template("home.html").render(**common("home")),
    )

    # Разделы и страницы.
    for section in sections:
        section_ctx = common(section["slug"])
        section_ctx.update(section=section, items=section["pages"])
        section_html = env.get_template("section.html").render(**section_ctx)
        write_html(DIST_DIR / section["slug"] / "index.html", section_html)

        for page in section["pages"]:
            page_ctx = common(section["slug"], active_page=page["slug"])
            page_ctx.update(page=page, section=section)
            page_html = env.get_template("page.html").render(**page_ctx)
            write_html(DIST_DIR / section["slug"] / page["slug"] / "index.html", page_html)

    # 404.
    write_html(
        DIST_DIR / "404.html",
        env.get_template("404.html").render(**common("404")),
    )

    # Статика.
    if ASSETS_DIR.is_dir():
        shutil.copytree(ASSETS_DIR, DIST_DIR / "assets", dirs_exist_ok=True)
    if PUBLIC_DIR.is_dir():
        shutil.copytree(PUBLIC_DIR, DIST_DIR, dirs_exist_ok=True)

    # Поисковый индекс для клиентского поиска.
    search_index = [
        {
            "title": p["title"],
            "description": p["description"],
            "section": p["section_meta"]["label"],
            "tags": p["tags"],
            "date": p["date_text"],
            "readingTime": p["reading_time"],
            "url": p["url"],
        }
        for p in all_pages
    ]
    search_js = "window.BWSE_SEARCH = " + json.dumps(
        search_index, ensure_ascii=False
    ).replace("</", "<\\/") + ";\n"
    assets_out = DIST_DIR / "assets"
    assets_out.mkdir(parents=True, exist_ok=True)
    (assets_out / "search-data.js").write_text(search_js, encoding="utf-8", newline="\n")

    (DIST_DIR / ".nojekyll").write_text("", encoding="utf-8")

    pages_total = sum(s["count"] for s in sections)
    print(f"Готово: {pages_total} материалов в {len(sections)} разделах -> {DIST_DIR}")
    print(f"Базовый путь: {base}")


if __name__ == "__main__":
    main()
