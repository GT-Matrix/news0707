from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import requests

from modnews_pipeline.report_archive import archive_report_outputs


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT_PATH = PROJECT_ROOT / "data" / "output" / "daily_report.md"
DEFAULT_IMAGE_KEY_PATH = PROJECT_ROOT / "data" / "output" / "feishu_image_key.txt"
DEFAULT_NEWS_IMAGE_KEYS_PATH = PROJECT_ROOT / "data" / "output" / "feishu_news_image_keys.json"
DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_POST_LINES = 80
MAX_CARD_EVENTS = 13
CARD_BRIEF_LENGTH = 520


def build_sign(timestamp: str, secret: str) -> str:
    key = f"{timestamp}\n{secret}".encode("utf-8")
    digest = hmac.new(key, b"", hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def build_text_payload(text: str, secret: str | None = None, timestamp: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "msg_type": "text",
        "content": {"text": text},
    }
    return with_signature(payload, secret, timestamp)


def build_post_payload(markdown: str, secret: str | None = None, timestamp: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "msg_type": "post",
        "content": {
            "post": {
                "zh_cn": {
                    "title": _extract_title(markdown),
                    "content": markdown_to_post_content(markdown),
                }
            }
        },
    }
    return with_signature(payload, secret, timestamp)


def build_card_payload(markdown: str, secret: str | None = None, timestamp: str | None = None) -> dict[str, Any]:
    report = parse_report(markdown)
    payload: dict[str, Any] = {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "template": "blue",
                "title": {"tag": "plain_text", "content": report["title"]},
            },
            "elements": build_card_elements(report),
        },
    }
    return with_signature(payload, secret, timestamp)


def with_signature(payload: dict[str, Any], secret: str | None = None, timestamp: str | None = None) -> dict[str, Any]:
    if secret:
        signed_timestamp = timestamp or str(int(time.time()))
        payload["timestamp"] = signed_timestamp
        payload["sign"] = build_sign(signed_timestamp, secret)
    return payload


def markdown_to_post_content(markdown: str) -> list[list[dict[str, Any]]]:
    content: list[list[dict[str, Any]]] = []
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# "):
            content.append([{"tag": "text", "text": line[2:].strip()}])
            continue
        if line.startswith("## "):
            content.append([{"tag": "text", "text": f"\n{line[3:].strip()}"}])
            continue
        line = _strip_markdown_prefix(line)
        content.append(_inline_markdown_to_post(line))
        if len(content) >= MAX_POST_LINES:
            content.append([{"tag": "text", "text": "内容较长，已截断。请查看完整 daily_report.md。"}])
            break
    return content


def read_report(path: Path) -> str:
    report_path = path.expanduser().resolve()
    return report_path.read_text(encoding="utf-8")


def send_payload(webhook_url: str, payload: dict[str, Any], timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    response = requests.post(webhook_url, json=payload, timeout=timeout)
    response.raise_for_status()
    if not response.content:
        return {"status_code": response.status_code}
    try:
        return response.json()
    except ValueError:
        return {"status_code": response.status_code, "text": response.text}


def send_report(
    report_path: Path = DEFAULT_REPORT_PATH,
    webhook_url: str | None = None,
    secret: str | None = None,
    dry_run: bool = False,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    message_type: str = "card",
) -> dict[str, Any]:
    text = read_report(report_path)
    if message_type == "card":
        payload = build_card_payload(text, secret=secret)
    elif message_type == "post":
        payload = build_post_payload(text, secret=secret)
    else:
        payload = build_text_payload(text, secret=secret)
    if dry_run:
        return {"dry_run": True, "payload": payload}
    if not webhook_url:
        raise ValueError("FEISHU_WEBHOOK_URL is required when --dry-run is not set.")
    result = send_payload(webhook_url, payload, timeout=timeout)
    if _send_succeeded(result):
        _record_successful_push(report_path, text)
        try:
            archive_dir = archive_report_outputs(report_path.expanduser().resolve().parent, report_path=report_path)
            result["archive_path"] = str(archive_dir)
        except Exception as exc:
            result["archive_error"] = f"{type(exc).__name__}: {exc}"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Send data/output/daily_report.md to a Feishu custom bot webhook.")
    parser.add_argument(
        "--report-path",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Markdown report path to send.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the Feishu payload without sending it.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="Webhook request timeout in seconds.",
    )
    parser.add_argument(
        "--message-type",
        choices=["card", "post", "text"],
        default="card",
        help="Feishu message type. card is the most readable default.",
    )
    args = parser.parse_args()

    result = send_report(
        report_path=args.report_path,
        webhook_url=os.environ.get("FEISHU_WEBHOOK_URL"),
        secret=os.environ.get("FEISHU_WEBHOOK_SECRET"),
        dry_run=args.dry_run,
        timeout=args.timeout,
        message_type=args.message_type,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))

def _extract_title(markdown: str) -> str:
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line.startswith("# "):
            return line[2:].strip()
        if line and not line.startswith(("##", ">", "-", "1.")):
            return line
    return "AI 情报早报"


def _strip_markdown_prefix(line: str) -> str:
    line = re.sub(r"^\d+\.\s+", "", line)
    line = re.sub(r"^[-*]\s+", "", line)
    line = re.sub(r"^>\s*", "", line)
    return line.replace("**", "").strip()


def _inline_markdown_to_post(line: str) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    position = 0
    for match in re.finditer(r"\[([^\]]+)\]\((https?://[^)]+)\)", line):
        if match.start() > position:
            nodes.append({"tag": "text", "text": line[position:match.start()]})
        nodes.append({"tag": "a", "text": match.group(1), "href": match.group(2)})
        position = match.end()
    if position < len(line):
        nodes.append({"tag": "text", "text": line[position:]})
    return nodes or [{"tag": "text", "text": line}]


def parse_report(markdown: str) -> dict[str, Any]:
    title = _extract_title(markdown)
    sections: dict[str, list[dict[str, Any]] | list[str]] = {}
    current_section = ""
    current_event: dict[str, Any] | None = None

    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# "):
            continue
        if line.startswith(("> 说明：", "说明：")):
            continue
        section_title = _parse_section_title(line)
        if section_title:
            if current_section and current_event is not None:
                sections.setdefault(current_section, []).append(current_event)
                current_event = None
            current_section = section_title
            sections.setdefault(current_section, [])
            continue
        if not current_section:
            continue
        match = re.match(r"^\d+\.\s+(?:\*\*)?(.+?)(?:\*\*)?$", line)
        if match:
            if current_event is not None:
                sections.setdefault(current_section, []).append(current_event)
            current_event = {
                "title": match.group(1).strip(),
                "brief": "",
                "why": "",
                "follow_up": "",
                "published_at": "",
                "byline": "",
                "sources": [],
                "index": len(sections.setdefault(current_section, [])) + 1,
            }
            continue
        if current_event is not None:
            normalized = line.removeprefix("- ").strip()
            if normalized.startswith("简报："):
                current_event["brief"] = normalized.removeprefix("简报：").strip()
            elif normalized.startswith("为什么重要："):
                current_event["why"] = normalized.removeprefix("为什么重要：").strip()
            elif normalized.startswith("后续关注："):
                current_event["follow_up"] = normalized.removeprefix("后续关注：").strip()
            elif normalized.startswith("发布时间："):
                current_event["published_at"] = normalized.removeprefix("发布时间：").strip()
            elif normalized.startswith("作者/机构："):
                current_event["byline"] = normalized.removeprefix("作者/机构：").strip()
            elif normalized.startswith("来源："):
                current_event["sources"] = _extract_links(line)
            continue
        sections.setdefault(current_section, []).append(_strip_markdown_prefix(line))

    if current_section and current_event is not None:
        sections.setdefault(current_section, []).append(current_event)
    return {"title": title, "sections": sections}


def build_card_elements(report: dict[str, Any]) -> list[dict[str, Any]]:
    sections: dict[str, Any] = report["sections"]
    elements: list[dict[str, Any]] = []
    news_image_keys = _load_news_image_keys()
    counts = {
        "浅层": _section_count(sections, "浅层"),
        "中层": _section_count(sections, "中层"),
        "深层": _section_count(sections, "深层"),
    }
    elements.append(_markdown_element("**AI 情报早报**  |  " + " / ".join(f"{key} {value}" for key, value in counts.items())))
    image_key = _load_image_key()
    if image_key:
        elements.append({"tag": "img", "img_key": image_key, "alt": {"tag": "plain_text", "content": "AI news cover"}})
    section_titles = (
        ("浅层", "浅层｜新闻"),
        ("中层", "中层｜行业 know-how / 优秀论文"),
        ("深层", "深层｜值得实践的工程 / 奠基性论文 / 书籍"),
    )
    for source_name, display_name in section_titles:
        events = [item for item in _find_section_items(sections, source_name) if isinstance(item, dict)]
        if not events:
            continue
        elements.append({"tag": "hr"})
        elements.append(_markdown_element(f"**{display_name}**"))
        for item in events:
            elements.extend(
                _event_card_elements(
                    item,
                    section_name=source_name,
                    image_keys=news_image_keys,
                    compact=False,
                )
            )
            if len(elements) >= MAX_CARD_EVENTS * 4:
                elements.append(_markdown_element("_内容较长，后续条目请查看 daily_report.md。_"))
                return elements
    return elements


def _event_card_elements(
    item: dict[str, Any],
    *,
    section_name: str,
    image_keys: dict[str, str],
    compact: bool = False,
) -> list[dict[str, Any]]:
    title = str(item.get("title") or "Untitled")
    brief = _clean_card_text(str(item.get("brief") or ""), limit=300 if compact else CARD_BRIEF_LENGTH)
    why = _clean_card_text(str(item.get("why") or ""), limit=140)
    follow_up = _clean_card_text(str(item.get("follow_up") or ""), limit=150)
    published_at = _clean_card_text(str(item.get("published_at") or ""), limit=80)
    byline = _clean_card_text(str(item.get("byline") or ""), limit=120)
    index = int(item.get("index") or 0)
    title_prefix = f"{index}. " if index else ""
    lines = [f"**{title_prefix}{title}**"]
    if brief:
        lines.append(brief)
    meta_parts = []
    if published_at:
        meta_parts.append(f"发布时间：{published_at}")
    if byline:
        meta_parts.append(f"作者/机构：{byline}")
    if meta_parts:
        lines.append(" ｜ ".join(meta_parts))
    if why and not compact:
        lines.append(f"价值：{why}")
    if follow_up and not compact:
        lines.append(f"后续关注：{follow_up}")
    elements: list[dict[str, Any]] = []
    news_image_key = _find_news_image_key(image_keys, section_name=section_name, index=index, title=title)
    if news_image_key:
        elements.append({"tag": "img", "img_key": news_image_key, "alt": {"tag": "plain_text", "content": title}})
    elements.append(_markdown_element("\n".join(lines)))
    links = item.get("sources") or []
    if links:
        elements.append(_source_note(links[:3]))
    return elements


def _source_note(links: list[tuple[str, str]]) -> dict[str, Any]:
    source_links: list[str] = []
    for text, url in links:
        clean_text = text.strip()
        clean_url = url.strip()
        if clean_text and clean_url:
            source_links.append(f"[{clean_text}]({clean_url})")
        elif clean_text:
            source_links.append(clean_text)
    source_text = " ｜ ".join(source_links)
    return _markdown_element(f"原文链接：{source_text}。")


def _markdown_element(content: str) -> dict[str, Any]:
    return {"tag": "markdown", "content": content}


def _send_succeeded(result: dict[str, Any]) -> bool:
    return result.get("code") in (0, "0", None) and not result.get("error")


def _record_successful_push(report_path: Path, markdown: str) -> None:
    report = parse_report(markdown)
    report_date = _extract_report_date(str(report.get("title") or ""))
    fingerprints = _report_fingerprints(report)
    if not fingerprints:
        return
    history_path = report_path.expanduser().resolve().parent / "pushed_news_history.json"
    try:
        payload = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else {}
    except (OSError, json.JSONDecodeError):
        payload = {}
    entries = payload.get("entries") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        entries = []
    entries = [entry for entry in entries if not (isinstance(entry, dict) and entry.get("report_date") == report_date)]
    entries.append(
        {
            "report_date": report_date,
            "sent_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "title": report.get("title") or "",
            "fingerprints": sorted(fingerprints),
        }
    )
    history_path.write_text(json.dumps({"entries": entries[-45:]}, ensure_ascii=False, indent=2), encoding="utf-8")


def _extract_report_date(title: str) -> str:
    match = re.search(r"\d{4}-\d{2}-\d{2}", title)
    return match.group(0) if match else time.strftime("%Y-%m-%d")


def _report_fingerprints(report: dict[str, Any]) -> set[str]:
    fingerprints: set[str] = set()
    sections = report.get("sections") or {}
    if not isinstance(sections, dict):
        return fingerprints
    for items in sections.values():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "")
            if title:
                fingerprints.add(_fingerprint_text(title))
            for text, url in item.get("sources") or []:
                if text:
                    fingerprints.add(_fingerprint_text(str(text)))
                if url:
                    fingerprints.add(_fingerprint_text(str(url)))
    return {fingerprint for fingerprint in fingerprints if fingerprint}


def _fingerprint_text(value: str) -> str:
    clean = re.sub(r"\s+", " ", value.strip().lower())
    clean = clean.split("?")[0].rstrip("/")
    return clean[:240]


def _find_section_items(sections: dict[str, Any], keyword: str) -> list[Any]:
    for name, items in sections.items():
        if keyword in name and isinstance(items, list):
            return items
    return []


def _section_count(sections: dict[str, Any], keyword: str) -> int:
    return sum(1 for item in _find_section_items(sections, keyword) if isinstance(item, dict))


def _extract_links(line: str) -> list[tuple[str, str]]:
    return [(match.group(1), match.group(2)) for match in re.finditer(r"\[([^\]]+)\]\((https?://[^)]+)\)", line)]


def _clean_card_text(text: str, *, limit: int = CARD_BRIEF_LENGTH) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _parse_section_title(line: str) -> str | None:
    cleaned = line[3:].strip() if line.startswith("## ") else line.strip()
    if re.match(r"^[一二三四五六七八九十]+、", cleaned):
        return cleaned
    return None


def _load_image_key() -> str:
    explicit = os.environ.get("FEISHU_CARD_IMAGE_KEY", "").strip()
    if explicit:
        return explicit
    if DEFAULT_IMAGE_KEY_PATH.exists():
        return DEFAULT_IMAGE_KEY_PATH.read_text(encoding="utf-8").strip()
    return ""


def _load_news_image_keys() -> dict[str, str]:
    if not DEFAULT_NEWS_IMAGE_KEYS_PATH.exists():
        return {}
    try:
        raw = json.loads(DEFAULT_NEWS_IMAGE_KEYS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    keys: dict[str, str] = {}
    _collect_news_image_keys(raw, keys)
    return keys


def _collect_news_image_keys(raw: Any, keys: dict[str, str]) -> None:
    if isinstance(raw, dict):
        image_key = raw.get("image_key") or raw.get("img_key")
        if isinstance(image_key, str) and image_key.strip():
            for key_name in ("key", "stable_key", "stableKey"):
                raw_key = raw.get(key_name)
                if isinstance(raw_key, str) and raw_key.strip():
                    keys[_normalize_image_lookup_key(raw_key)] = image_key.strip()
            section = raw.get("section") or raw.get("section_name") or raw.get("sectionName")
            index = raw.get("index")
            title = raw.get("title")
            if isinstance(section, str) and isinstance(title, str):
                stable_key = _news_image_stable_key(section, index, title)
                keys[stable_key] = image_key.strip()
        else:
            for raw_key, raw_value in raw.items():
                if isinstance(raw_value, str) and raw_value.strip():
                    keys[_normalize_image_lookup_key(str(raw_key))] = raw_value.strip()
                else:
                    _collect_news_image_keys(raw_value, keys)
        return
    if isinstance(raw, list):
        for item in raw:
            _collect_news_image_keys(item, keys)


def _find_news_image_key(image_keys: dict[str, str], *, section_name: str, index: int, title: str) -> str:
    stable_key = _news_image_stable_key(section_name, index, title)
    return image_keys.get(stable_key, "")


def _news_image_stable_key(section_name: str, index: Any, title: str) -> str:
    try:
        normalized_index = int(index or 0)
    except (TypeError, ValueError):
        normalized_index = 0
    return _normalize_image_lookup_key(f"{section_name}|{normalized_index}|{title}")


def _normalize_image_lookup_key(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


if __name__ == "__main__":
    main()
