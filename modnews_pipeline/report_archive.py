from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "output"
DEFAULT_ARCHIVE_ROOT = PROJECT_ROOT / "data" / "archive"

ARCHIVE_FILES = (
    "daily_report.md",
    "daily_report_debug.md",
    "feishu_card_dry_run.json",
    "feishu_news_image_keys.json",
    "feishu_image_key.txt",
    "enriched_events.json",
    "evidence_events.json",
    "report_candidates.json",
    "review_candidates.json",
    "pushed_news_history.json",
    "daily_report_cover.html",
    "daily_report_cover.png",
)

def archive_report_outputs(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    *,
    report_path: Path | None = None,
    archive_root: Path = DEFAULT_ARCHIVE_ROOT,
) -> Path:
    output_dir = output_dir.expanduser().resolve()
    report_path = (report_path or output_dir / "daily_report.md").expanduser().resolve()
    report_date = _extract_report_date(report_path)
    archive_dir = archive_root.expanduser().resolve() / report_date
    if archive_dir.exists():
        if archive_root.expanduser().resolve() not in archive_dir.parents:
            raise ValueError(f"Refusing to replace archive outside archive root: {archive_dir}")
        shutil.rmtree(archive_dir)
    archive_dir.mkdir(parents=True, exist_ok=True)

    copied: list[dict[str, Any]] = []
    for filename in ARCHIVE_FILES:
        source = output_dir / filename
        if source.exists() and source.is_file():
            target = archive_dir / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied.append(_file_record(target, archive_dir))

    copied.extend(_copy_current_news_images(output_dir, archive_dir))

    manifest = {
        "report_date": report_date,
        "archived_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source_output_dir": str(output_dir),
        "archive_dir": str(archive_dir),
        "file_count": len(copied),
        "files": copied,
    }
    (archive_dir / "archive_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return archive_dir


def _copy_current_news_images(output_dir: Path, archive_dir: Path) -> list[dict[str, Any]]:
    copied: list[dict[str, Any]] = []
    image_dir = output_dir / "news_images"
    manifest_path = image_dir / "manifest.json"
    if not manifest_path.exists():
        return copied
    targets = {manifest_path}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        manifest = []
    if isinstance(manifest, list):
        for item in manifest:
            if not isinstance(item, dict):
                continue
            for key in ("html_path", "png_path", "source_image_path"):
                value = str(item.get(key) or "").strip()
                if value:
                    targets.add(_resolve_output_path(output_dir, value))
    for source in sorted(targets):
        if not source.exists() or not source.is_file():
            continue
        try:
            relative = source.relative_to(output_dir)
        except ValueError:
            continue
        target = archive_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied.append(_file_record(target, archive_dir))
    return copied


def _resolve_output_path(output_dir: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    return output_dir.parent.parent / path if value.startswith("data/output/") else output_dir / path


def _extract_report_date(report_path: Path) -> str:
    try:
        text = report_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        text = ""
    match = re.search(r"\d{4}-\d{2}-\d{2}", text)
    if match:
        return match.group(0)
    return time.strftime("%Y-%m-%d")


def _file_record(path: Path, archive_dir: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path.relative_to(archive_dir)),
        "bytes": stat.st_size,
        "mtime": int(stat.st_mtime),
    }


def main() -> None:
    archive_dir = archive_report_outputs()
    print(json.dumps({"archive_dir": str(archive_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
