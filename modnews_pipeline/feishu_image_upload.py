from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "data" / "output" / "news_images" / "manifest.json"
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "data" / "output" / "feishu_news_image_keys.json"
TOKEN_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
IMAGE_UPLOAD_URL = "https://open.feishu.cn/open-apis/im/v1/images"
REQUEST_TIMEOUT_SECONDS = 30


def upload_manifest_images(
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    app_id: str | None = None,
    app_secret: str | None = None,
) -> list[dict[str, Any]]:
    app_id = app_id or os.environ.get("FEISHU_APP_ID", "").strip()
    app_secret = app_secret or os.environ.get("FEISHU_APP_SECRET", "").strip()
    if not app_id or not app_secret:
        raise ValueError("FEISHU_APP_ID and FEISHU_APP_SECRET are required.")

    manifest = json.loads(manifest_path.expanduser().resolve().read_text(encoding="utf-8"))
    if not isinstance(manifest, list):
        raise ValueError("manifest must be a list.")

    session = requests.Session()
    token = _tenant_access_token(session, app_id, app_secret)
    results: list[dict[str, Any]] = []
    for item in manifest:
        if not isinstance(item, dict):
            continue
        png_path = _resolve_project_path(str(item.get("png_path") or ""))
        if not png_path.exists():
            raise FileNotFoundError(str(png_path))
        image_key = _upload_image(session, token, png_path)
        results.append(
            {
                "section": item.get("section"),
                "index": item.get("index"),
                "title": item.get("title"),
                "stable_key": item.get("stable_key"),
                "png_path": str(png_path.relative_to(PROJECT_ROOT)),
                "image_key": image_key,
            }
        )

    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return results


def _tenant_access_token(session: requests.Session, app_id: str, app_secret: str) -> str:
    response = session.post(
        TOKEN_URL,
        json={"app_id": app_id, "app_secret": app_secret},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != 0:
        raise RuntimeError(f"Feishu token error: code={payload.get('code')} msg={payload.get('msg')}")
    token = str(payload.get("tenant_access_token") or "")
    if not token:
        raise RuntimeError("Feishu token response did not include tenant_access_token.")
    return token


def _upload_image(session: requests.Session, token: str, png_path: Path) -> str:
    with png_path.open("rb") as image_file:
        response = session.post(
            IMAGE_UPLOAD_URL,
            headers={"Authorization": f"Bearer {token}"},
            data={"image_type": "message"},
            files={"image": (png_path.name, image_file, "image/png")},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != 0:
        raise RuntimeError(f"Feishu image upload error: code={payload.get('code')} msg={payload.get('msg')}")
    image_key = str((payload.get("data") or {}).get("image_key") or "")
    if not image_key:
        raise RuntimeError("Feishu image upload response did not include image_key.")
    return image_key


def _resolve_project_path(value: str) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload generated news images to Feishu and save image keys.")
    parser.add_argument("--manifest-path", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--output-path", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()
    results = upload_manifest_images(args.manifest_path, args.output_path)
    print(json.dumps({"count": len(results), "output_path": str(args.output_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
