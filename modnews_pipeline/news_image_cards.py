from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

from modnews_pipeline.feishu_webhook import DEFAULT_REPORT_PATH, parse_report


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "output" / "news_images"
CARD_WIDTH = 1200
CARD_HEIGHT = 675
IMAGE_REQUEST_TIMEOUT_SECONDS = 12
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
SECTION_STYLES = {
    "浅层": {
        "edition": "浅层",
        "label": "新闻",
        "accent": "#c1121f",
        "accent_dark": "#780000",
        "tint": "#fff7ed",
        "ink": "#111827",
    },
    "中层": {
        "edition": "中层",
        "label": "行业 know-how / 优秀论文",
        "accent": "#1d4ed8",
        "accent_dark": "#172554",
        "tint": "#eff6ff",
        "ink": "#0f172a",
    },
    "深层": {
        "edition": "深层",
        "label": "工程实践 / 奠基论文 / 书籍",
        "accent": "#047857",
        "accent_dark": "#064e3b",
        "tint": "#ecfdf5",
        "ink": "#102a1f",
    },
}
SECTION_ORDER = ("浅层", "中层", "深层")


def build_image_manifest(report_path: Path = DEFAULT_REPORT_PATH, output_dir: Path = DEFAULT_OUTPUT_DIR) -> list[dict[str, Any]]:
    report_path = report_path.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    report = parse_report(report_path.read_text(encoding="utf-8"))
    html_dir = output_dir / "html"
    png_dir = output_dir / "png"
    source_image_dir = output_dir / "source_images"
    html_dir.mkdir(parents=True, exist_ok=True)
    png_dir.mkdir(parents=True, exist_ok=True)
    source_image_dir.mkdir(parents=True, exist_ok=True)

    manifest: list[dict[str, Any]] = []
    for section_name in SECTION_ORDER:
        events = [item for item in _find_section_items(report["sections"], section_name) if isinstance(item, dict)]
        for item in events:
            index = int(item.get("index") or 0)
            title = str(item.get("title") or "")
            filename = f"{_slug(section_name)}-{index:02d}.html"
            html_path = html_dir / filename
            png_path = png_dir / filename.replace(".html", ".png")
            source_image_path = _source_image_for_item(item, source_image_dir)
            html_path.write_text(_render_card_html(report["title"], section_name, item, source_image_path), encoding="utf-8")
            manifest.append(
                {
                    "section": section_name,
                    "index": index,
                    "title": title,
                    "stable_key": _stable_key(section_name, index, title),
                    "html_path": _project_relative(html_path),
                    "png_path": _project_relative(png_path),
                    "source_image_path": _project_relative(source_image_path) if source_image_path else "",
                }
            )
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def _render_card_html(report_title: str, section_name: str, item: dict[str, Any], source_image_path: Path | None = None) -> str:
    style = SECTION_STYLES.get(section_name, SECTION_STYLES["浅层"])
    index = int(item.get("index") or 0)
    title = str(item.get("title") or "")
    brief = _clean_sentence(str(item.get("brief") or ""), limit=130)
    why = _clean_sentence(str(item.get("why") or ""), limit=74)
    source_text = "、".join(text for text, _ in item.get("sources", [])[:3]) or "NewsAgent"
    signal = _signal_label(title + " " + brief)
    visual = _visual_spec(title + " " + brief)
    photo_class = " photo" if source_image_path else ""
    photo_layer = _photo_layer(source_image_path)
    visual_shape = "" if source_image_path else visual["shape"]
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width={CARD_WIDTH}, initial-scale=1">
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      width: {CARD_WIDTH}px;
      height: {CARD_HEIGHT}px;
      font-family: "Hiragino Sans GB", "STHeiti", "PingFang SC", Arial, sans-serif;
      color: #111827;
      background: #f8fafc;
    }}
    .page {{
      width: {CARD_WIDTH}px;
      height: {CARD_HEIGHT}px;
      padding: 34px 42px 32px;
      background: #f8fafc;
      position: relative;
      overflow: hidden;
    }}
    .paper {{
      width: 100%;
      height: 100%;
      background:
        linear-gradient(90deg, rgba(17,24,39,.045) 1px, transparent 1px) 0 0 / 34px 34px,
        linear-gradient(180deg, #fffef9 0%, {style["tint"]} 100%);
      border: 4px solid #111827;
      box-shadow: 12px 12px 0 rgba(17,24,39,.16);
      padding: 28px 34px 26px;
      position: relative;
      overflow: hidden;
    }}
    .topline {{
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
      border-bottom: 5px solid #111827;
      padding-bottom: 15px;
    }}
    .brand {{
      font-size: 35px;
      line-height: 1;
      font-weight: 900;
      letter-spacing: 0;
    }}
    .brand small {{
      display: block;
      margin-top: 8px;
      color: #4b5563;
      font-size: 16px;
      font-weight: 850;
    }}
    .edition {{
      color: {style["accent"]};
      font-size: 25px;
      font-weight: 900;
      text-align: right;
    }}
    .content {{
      display: grid;
      grid-template-columns: 575px 1fr;
      gap: 34px;
      padding-top: 28px;
    }}
    .visual {{
      height: 405px;
      border: 4px solid #111827;
      background:
        radial-gradient(circle at 25% 20%, rgba(255,255,255,.34), transparent 24%),
        linear-gradient(135deg, {style["accent_dark"]} 0%, {visual["secondary"]} 54%, {style["accent"]} 100%);
      position: relative;
      overflow: hidden;
      color: #fff;
    }}
    .visual.photo {{
      background: #111827;
    }}
    .source-photo {{
      position: absolute;
      inset: 0;
      z-index: 0;
      width: 100%;
      height: 100%;
      object-fit: cover;
      filter: saturate(1.05) contrast(1.02);
      transform: scale(1.01);
    }}
    .photo-scrim {{
      position: absolute;
      inset: 0;
      z-index: 1;
      background:
        linear-gradient(90deg, rgba(17,24,39,.82) 0%, rgba(17,24,39,.42) 42%, rgba(17,24,39,.18) 100%),
        linear-gradient(0deg, rgba(17,24,39,.58) 0%, transparent 46%);
    }}
    .visual::before {{
      content: "";
      position: absolute;
      inset: 0;
      background:
        linear-gradient(90deg, rgba(255,255,255,.11) 1px, transparent 1px) 0 0 / 26px 26px,
        linear-gradient(180deg, rgba(255,255,255,.10) 1px, transparent 1px) 0 0 / 26px 26px;
      opacity: .55;
      z-index: 1;
    }}
    .visual-title {{
      position: absolute;
      left: 28px;
      top: 26px;
      z-index: 2;
      max-width: 270px;
      font-size: 30px;
      line-height: 1.05;
      font-weight: 950;
      text-shadow: 0 3px 12px rgba(0,0,0,.35);
    }}
    .visual-mark {{
      position: absolute;
      right: 28px;
      bottom: 28px;
      z-index: 2;
      font-size: 116px;
      line-height: .9;
      font-weight: 950;
      letter-spacing: 0;
      opacity: .94;
      text-shadow: 0 3px 14px rgba(0,0,0,.35);
    }}
    .visual-shape {{
      position: absolute;
      inset: 0;
      z-index: 1;
    }}
    .panel {{
      min-width: 0;
      position: relative;
      height: 405px;
      border-left: 4px solid #111827;
      padding-left: 28px;
      display: flex;
      flex-direction: column;
    }}
    .kicker {{
      display: inline-block;
      color: #fff;
      background: {style["accent"]};
      font-size: 22px;
      line-height: 1;
      font-weight: 900;
      padding: 11px 16px;
      margin-bottom: 17px;
    }}
    .headline {{
      margin: 0;
      max-width: 420px;
      font-size: {_headline_size(title)}px;
      line-height: 1.02;
      font-weight: 950;
      letter-spacing: 0;
      color: {style["ink"]};
      display: -webkit-box;
      -webkit-line-clamp: 4;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}
    .summary {{
      margin: 16px 0 0;
      max-width: 420px;
      font-size: 20px;
      line-height: 1.32;
      color: #1f2937;
      font-weight: 650;
      display: -webkit-box;
      -webkit-line-clamp: 3;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}
    .sidebar {{
      margin-top: auto;
      display: grid;
      grid-template-columns: 96px 1fr;
      gap: 16px;
      align-items: start;
      border-top: 3px solid rgba(17,24,39,.55);
      padding-top: 15px;
    }}
    .number {{
      color: {style["accent_dark"]};
      font-size: 54px;
      line-height: .85;
      font-weight: 950;
      margin: 0;
    }}
    .side-block {{
      padding: 0;
    }}
    .side-label {{
      color: {style["accent"]};
      font-size: 16px;
      font-weight: 900;
      margin-bottom: 6px;
    }}
    .side-text {{
      font-size: 17px;
      line-height: 1.22;
      font-weight: 850;
      color: #111827;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}
    .source-row {{
      position: absolute;
      left: 34px;
      right: 34px;
      bottom: 66px;
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      z-index: 4;
    }}
    .source-pill {{
      border: 2px solid #111827;
      background: rgba(255,255,255,.96);
      color: #111827;
      padding: 7px 12px;
      font-size: 18px;
      line-height: 1;
      font-weight: 900;
      box-shadow: 2px 2px 0 rgba(17,24,39,.16);
    }}
    .footer {{
      position: absolute;
      left: 34px;
      right: 34px;
      bottom: 24px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-top: 2px solid rgba(17,24,39,.55);
      padding-top: 12px;
      color: #374151;
      font-size: 19px;
      font-weight: 850;
    }}
  </style>
</head>
<body>
  <main class="page">
    <section class="paper">
      <section class="topline">
        <div class="brand">AI NEWS DAILY<small>{html.escape(report_title)}</small></div>
        <div class="edition">{html.escape(style["edition"])} · {html.escape(style["label"])}</div>
      </section>
      <section class="content">
        <section class="visual{photo_class}">
          {photo_layer}
          <div class="visual-title">{html.escape(visual["title"])}</div>
          <div class="visual-shape">{visual_shape}</div>
          <div class="visual-mark">{html.escape(visual["mark"])}</div>
        </section>
        <section class="panel">
          <article>
            <div class="kicker">{html.escape(signal)}</div>
            <h1 class="headline">{html.escape(title)}</h1>
            <p class="summary">{html.escape(brief)}</p>
          </article>
          <aside class="sidebar">
            <div class="number">{index:02d}</div>
            <div class="side-block">
              <div class="side-label">为什么重要</div>
              <div class="side-text">{html.escape(why or "适合作为团队今日情报线索继续观察。")}</div>
            </div>
          </aside>
        </section>
      </section>
      <section class="source-row">
        {_source_pills(source_text)}
      </section>
      <section class="footer">
        <span>NewsAgent 自动生成</span>
        <span>{html.escape(style["edition"])}</span>
      </section>
    </section>
  </main>
</body>
</html>
"""


def _photo_layer(source_image_path: Path | None) -> str:
    if not source_image_path:
        return ""
    return (
        f'<img class="source-photo" src="{html.escape(source_image_path.resolve().as_uri())}" alt="">'
        '<div class="photo-scrim"></div>'
    )


def _source_image_for_item(item: dict[str, Any], image_dir: Path) -> Path | None:
    for _, source_url in item.get("sources", [])[:3]:
        url = str(source_url or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        image_url = _discover_source_image_url(url)
        if not image_url:
            continue
        downloaded = _download_source_image(image_url, image_dir)
        if downloaded:
            return downloaded
    return None


def _discover_source_image_url(page_url: str) -> str:
    try:
        response = requests.get(page_url, headers={"User-Agent": USER_AGENT}, timeout=IMAGE_REQUEST_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException:
        return ""
    content_type = response.headers.get("content-type", "")
    if "html" not in content_type.lower() and "<html" not in response.text[:500].lower():
        return ""
    for image_url in _meta_image_urls(response.text):
        absolute_url = urljoin(response.url, html.unescape(image_url.strip()))
        if absolute_url.startswith(("http://", "https://")):
            return absolute_url
    return ""


def _meta_image_urls(raw_html: str) -> list[str]:
    urls: list[str] = []
    for tag in re.findall(r"<meta\b[^>]*>", raw_html, flags=re.IGNORECASE):
        key = _attr_value(tag, "property") or _attr_value(tag, "name")
        if not key:
            continue
        normalized = key.strip().lower()
        if normalized not in {"og:image", "og:image:url", "twitter:image", "twitter:image:src"}:
            continue
        content = _attr_value(tag, "content")
        if content:
            urls.append(content)
    return urls


def _attr_value(tag: str, attr_name: str) -> str:
    pattern = rf"""{attr_name}\s*=\s*(['"])(.*?)\1"""
    match = re.search(pattern, tag, flags=re.IGNORECASE | re.DOTALL)
    return match.group(2).strip() if match else ""


def _download_source_image(image_url: str, image_dir: Path) -> Path | None:
    suffix = _image_suffix(image_url)
    output_path = image_dir / f"{hashlib.sha1(image_url.encode('utf-8')).hexdigest()[:16]}{suffix}"
    if output_path.exists() and output_path.stat().st_size > 2048:
        return output_path
    try:
        response = requests.get(image_url, headers={"User-Agent": USER_AGENT}, timeout=IMAGE_REQUEST_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException:
        return None
    content_type = response.headers.get("content-type", "").lower()
    if "image" not in content_type or len(response.content) < 2048:
        return None
    suffix = _suffix_from_content_type(content_type) or suffix
    output_path = output_path.with_suffix(suffix)
    output_path.write_bytes(response.content)
    return output_path


def _image_suffix(image_url: str) -> str:
    suffix = Path(urlparse(image_url).path).suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        return suffix
    return ".jpg"


def _suffix_from_content_type(content_type: str) -> str:
    if "png" in content_type:
        return ".png"
    if "webp" in content_type:
        return ".webp"
    if "jpeg" in content_type or "jpg" in content_type:
        return ".jpg"
    return ""


def _find_section_items(sections: dict[str, Any], keyword: str) -> list[Any]:
    for name, items in sections.items():
        if keyword in name and isinstance(items, list):
            return items
    return []


def _clean_sentence(value: str, *, limit: int) -> str:
    clean = re.sub(r"\s+", " ", value).strip()
    clean = clean.replace("已根据来源标题和发布信息整理要点，", "")
    clean = clean.replace("这条信息可作为今日 AI 行业动态的有效线索，适合进入团队情报池。", "适合进入团队情报池继续观察。")
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def _headline_size(title: str) -> int:
    length = len(title)
    if length > 92:
        return 31
    if length > 72:
        return 34
    if length > 54:
        return 38
    return 43


def _signal_label(text: str) -> str:
    lowered = text.lower()
    if any(word in lowered for word in ("chip", "inference", "cuda", "infrastructure")):
        return "算力与基础设施"
    if any(word in lowered for word in ("chemist", "science", "research", "astronomy")):
        return "AI 科学"
    if any(word in lowered for word in ("agent", "computer use", "benchmark")):
        return "智能体与评测"
    if any(word in lowered for word in ("open source", "openenv", "maintainers")):
        return "开源生态"
    if any(word in lowered for word in ("safety", "secret", "leak")):
        return "安全与治理"
    return "今日重点"


def _visual_spec(text: str) -> dict[str, str]:
    lowered = text.lower()
    if any(word in lowered for word in ("chip", "inference", "broadcom")):
        return {
            "title": "INFERENCE CHIP",
            "mark": "01",
            "secondary": "#2563eb",
            "shape": _chip_visual(),
        }
    if any(word in lowered for word in ("cuda", "infrastructure", "nvidia")):
        return {
            "title": "AI INFRASTRUCTURE",
            "mark": "GPU",
            "secondary": "#15803d",
            "shape": _grid_visual("gpu"),
        }
    if any(word in lowered for word in ("chemist", "chemistry", "science", "astronomy", "scientific")):
        return {
            "title": "AI SCIENCE",
            "mark": "LAB",
            "secondary": "#7c3aed",
            "shape": _science_visual(),
        }
    if any(word in lowered for word in ("agent", "computer use", "benchmark", "tooling")):
        return {
            "title": "AGENT SYSTEMS",
            "mark": "AI",
            "secondary": "#0891b2",
            "shape": _network_visual(),
        }
    if any(word in lowered for word in ("safety", "secret", "leak")):
        return {
            "title": "AI SAFETY",
            "mark": "SEC",
            "secondary": "#9333ea",
            "shape": _security_visual(),
        }
    if any(word in lowered for word in ("open source", "openenv", "maintainers", "community")):
        return {
            "title": "OPEN SOURCE",
            "mark": "OSS",
            "secondary": "#0f766e",
            "shape": _open_source_visual(),
        }
    if any(word in lowered for word in ("samsung", "employees", "deployment")):
        return {
            "title": "ENTERPRISE AI",
            "mark": "BIZ",
            "secondary": "#334155",
            "shape": _enterprise_visual(),
        }
    return {
        "title": "AI NEWS",
        "mark": "AI",
        "secondary": "#475569",
        "shape": _grid_visual("ai"),
    }


def _chip_visual() -> str:
    return """
          <svg viewBox="0 0 575 405" width="575" height="405" aria-hidden="true">
            <g fill="none" stroke="rgba(255,255,255,.55)" stroke-width="4">
              <path d="M95 88h110v65H95zM370 72h94v78h-94zM118 270h120v70H118zM350 255h120v88H350z"/>
              <path d="M205 121h78M316 111h54M238 305h112M292 143v78M410 150v105"/>
            </g>
            <rect x="205" y="130" width="170" height="150" rx="22" fill="rgba(255,255,255,.18)" stroke="#fff" stroke-width="7"/>
            <rect x="235" y="160" width="110" height="90" rx="14" fill="rgba(17,24,39,.45)" stroke="rgba(255,255,255,.72)" stroke-width="4"/>
            <g stroke="#fff" stroke-width="5" stroke-linecap="round">
              <path d="M205 160h-38M205 194h-52M205 229h-35M375 160h44M375 194h62M375 229h38M248 130V92M290 130V70M334 130V94M248 280v39M290 280v58M334 280v42"/>
            </g>
          </svg>
    """


def _science_visual() -> str:
    return """
          <svg viewBox="0 0 575 405" width="575" height="405" aria-hidden="true">
            <g fill="none" stroke="rgba(255,255,255,.52)" stroke-width="4">
              <circle cx="162" cy="132" r="62"/>
              <circle cx="390" cy="260" r="86"/>
              <path d="M220 185c72-48 133-44 206 6M132 278c72 30 166 30 256-22"/>
            </g>
            <g fill="#fff">
              <circle cx="162" cy="132" r="13"/>
              <circle cx="252" cy="188" r="17"/>
              <circle cx="390" cy="260" r="18"/>
              <circle cx="462" cy="185" r="12"/>
              <circle cx="110" cy="280" r="10"/>
            </g>
            <path d="M280 82h46v116l68 122c17 31-5 65-41 65H252c-36 0-58-34-41-65l69-122V82z" fill="rgba(255,255,255,.18)" stroke="#fff" stroke-width="6"/>
            <path d="M246 295h116" stroke="#fff" stroke-width="8" stroke-linecap="round"/>
          </svg>
    """


def _network_visual() -> str:
    return """
          <svg viewBox="0 0 575 405" width="575" height="405" aria-hidden="true">
            <g stroke="rgba(255,255,255,.55)" stroke-width="4" fill="none">
              <path d="M142 112l150 92 142-82M142 112l38 166 112-74 106 92 36-174M180 278l218 18"/>
            </g>
            <g fill="rgba(255,255,255,.20)" stroke="#fff" stroke-width="6">
              <circle cx="142" cy="112" r="34"/>
              <circle cx="292" cy="204" r="48"/>
              <circle cx="434" cy="122" r="36"/>
              <circle cx="180" cy="278" r="32"/>
              <circle cx="398" cy="296" r="34"/>
            </g>
            <g fill="#fff">
              <circle cx="142" cy="112" r="8"/>
              <circle cx="292" cy="204" r="12"/>
              <circle cx="434" cy="122" r="8"/>
              <circle cx="180" cy="278" r="8"/>
              <circle cx="398" cy="296" r="8"/>
            </g>
          </svg>
    """


def _security_visual() -> str:
    return """
          <svg viewBox="0 0 575 405" width="575" height="405" aria-hidden="true">
            <path d="M288 64l150 56v92c0 88-54 144-150 180-96-36-150-92-150-180v-92l150-56z" fill="rgba(255,255,255,.18)" stroke="#fff" stroke-width="7"/>
            <path d="M220 210h136v96H220z" fill="rgba(17,24,39,.38)" stroke="#fff" stroke-width="6"/>
            <path d="M246 210v-38c0-28 18-48 42-48s42 20 42 48v38" fill="none" stroke="#fff" stroke-width="8" stroke-linecap="round"/>
            <g stroke="rgba(255,255,255,.52)" stroke-width="4">
              <path d="M86 98h80M408 102h90M82 302h104M392 306h96"/>
            </g>
          </svg>
    """


def _open_source_visual() -> str:
    return """
          <svg viewBox="0 0 575 405" width="575" height="405" aria-hidden="true">
            <g fill="rgba(255,255,255,.18)" stroke="#fff" stroke-width="6">
              <path d="M156 136h264v54H156zM120 190h335v160H120z"/>
              <path d="M185 105h90l28 31H185z"/>
            </g>
            <g stroke="rgba(255,255,255,.72)" stroke-width="6" stroke-linecap="round">
              <path d="M190 246h170M190 286h230M190 326h132"/>
            </g>
            <g fill="#fff">
              <circle cx="438" cy="98" r="25"/>
              <circle cx="102" cy="142" r="16"/>
              <circle cx="468" cy="284" r="18"/>
            </g>
          </svg>
    """


def _enterprise_visual() -> str:
    return """
          <svg viewBox="0 0 575 405" width="575" height="405" aria-hidden="true">
            <g fill="rgba(255,255,255,.18)" stroke="#fff" stroke-width="6">
              <rect x="120" y="92" width="145" height="248" rx="8"/>
              <rect x="305" y="142" width="150" height="198" rx="8"/>
            </g>
            <g fill="#fff" opacity=".9">
              <rect x="148" y="128" width="28" height="28"/><rect x="204" y="128" width="28" height="28"/>
              <rect x="148" y="184" width="28" height="28"/><rect x="204" y="184" width="28" height="28"/>
              <rect x="148" y="240" width="28" height="28"/><rect x="204" y="240" width="28" height="28"/>
              <rect x="332" y="176" width="30" height="28"/><rect x="390" y="176" width="30" height="28"/>
              <rect x="332" y="232" width="30" height="28"/><rect x="390" y="232" width="30" height="28"/>
              <rect x="332" y="288" width="30" height="28"/><rect x="390" y="288" width="30" height="28"/>
            </g>
            <path d="M250 246h88" stroke="#fff" stroke-width="8" stroke-linecap="round"/>
          </svg>
    """


def _grid_visual(label: str) -> str:
    escaped = html.escape(label.upper())
    return f"""
          <svg viewBox="0 0 575 405" width="575" height="405" aria-hidden="true">
            <g fill="rgba(255,255,255,.18)" stroke="#fff" stroke-width="5">
              <rect x="96" y="92" width="150" height="104"/>
              <rect x="286" y="92" width="190" height="104"/>
              <rect x="96" y="236" width="190" height="90"/>
              <rect x="326" y="236" width="150" height="90"/>
            </g>
            <text x="286" y="228" fill="#fff" font-size="88" font-weight="950" text-anchor="middle">{escaped}</text>
          </svg>
    """


def _source_pills(source_text: str) -> str:
    sources = [source.strip() for source in source_text.split("、") if source.strip()]
    return "\n        ".join(f'<span class="source-pill">{html.escape(source)}</span>' for source in sources[:3])


def _stable_key(section_name: str, index: int, title: str) -> str:
    return f"{section_name}|{index}|{title}"


def _slug(value: str) -> str:
    mapping = {"浅层": "shallow", "中层": "middle", "深层": "deep"}
    return mapping.get(value, re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "news")


def _project_relative(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render local HTML cards for report news images.")
    parser.add_argument("--report-path", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    manifest = build_image_manifest(args.report_path, args.output_dir)
    print(json.dumps({"count": len(manifest), "output_dir": str(args.output_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
