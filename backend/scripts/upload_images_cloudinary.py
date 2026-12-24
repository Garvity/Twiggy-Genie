"""Upload all local restaurant and dish images to Cloudinary and record URLs in data/images.json.

Run from backend/:
    uv run python -m scripts.upload_images_cloudinary
    uv run python -m scripts.upload_images_cloudinary --force   # re-upload even if URL exists

Safe to re-run: skips entries that already have a Cloudinary URL and saves progress atomically.
Image credits are intentionally not written to the database by scripts/seed.py.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import cloudinary
import cloudinary.uploader

from app.core.config import settings

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = REPO_ROOT / "data" / "images.json"


def _configure_cloudinary() -> None:
    if not (
        settings.cloudinary_cloud_name
        and settings.cloudinary_api_key
        and settings.cloudinary_api_secret
    ):
        raise RuntimeError(
            "Cloudinary credentials missing. Set CLOUDINARY_CLOUD_NAME, "
            "CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET in backend/.env."
        )
    cloudinary.config(
        cloud_name=settings.cloudinary_cloud_name,
        api_key=settings.cloudinary_api_key,
        api_secret=settings.cloudinary_api_secret,
        secure=True,
    )


def _save_manifest_atomic(manifest: dict[str, Any], path: Path = MANIFEST_PATH) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _upload_one(
    section: str,
    key: str,
    file_rel: str,
    *,
    force: bool,
) -> tuple[str, str, str, str]:
    local_path = REPO_ROOT / file_rel
    if not local_path.exists():
        raise FileNotFoundError(f"Missing image file: {local_path}")

    folder = f"twiggy-genie/{section}"
    public_id = local_path.stem

    result = cloudinary.uploader.upload(
        str(local_path),
        folder=folder,
        public_id=public_id,
        resource_type="image",
        overwrite=force,
        unique_filename=False,
        transformation=[{"quality": "auto", "fetch_format": "auto"}],
    )
    secure_url = str(result["secure_url"])
    full_public_id = str(result["public_id"])
    return section, key, secure_url, full_public_id


def upload_all(
    *,
    manifest_path: Path = MANIFEST_PATH,
    force: bool = False,
    max_workers: int = 6,
) -> tuple[int, int, list[str]]:
    _configure_cloudinary()
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))

    tasks: list[tuple[str, str, str]] = []
    skipped = 0
    for section in ("dishes", "restaurants"):
        entries: dict[str, dict[str, Any]] = manifest.get(section) or {}
        for key, entry in entries.items():
            existing = str(entry.get("cloudinary_url") or "")
            if not force and existing.startswith("https://res.cloudinary.com/"):
                skipped += 1
                continue
            file_rel = str(entry.get("file") or "")
            tasks.append((section, key, file_rel))

    print(
        f"Cloudinary upload: {len(tasks)} to upload, {skipped} already uploaded "
        f"(workers={max_workers})."
    )
    if not tasks:
        return 0, skipped, []

    lock = threading.Lock()
    uploaded = 0
    failures: list[str] = []

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {
            pool.submit(_upload_one, section, key, file_rel, force=force): (section, key)
            for section, key, file_rel in tasks
        }
        for future in as_completed(future_map):
            section, key = future_map[future]
            try:
                sec, k, secure_url, public_id = future.result()
            except Exception as exc:
                msg = f"{section}/{key}: {exc}"
                failures.append(msg)
                print(f"  [FAIL] {msg}")
                continue

            with lock:
                manifest[sec][k]["cloudinary_url"] = secure_url
                manifest[sec][k]["cloudinary_public_id"] = public_id
                uploaded += 1
                if uploaded % 20 == 0 or uploaded + len(failures) == len(tasks):
                    _save_manifest_atomic(manifest, manifest_path)
                    print(
                        f"  ...progress: {uploaded}/{len(tasks)} uploaded, "
                        f"{len(failures)} failed"
                    )

    _save_manifest_atomic(manifest, manifest_path)
    return uploaded, skipped, failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload catalog images to Cloudinary")
    parser.add_argument("--force", action="store_true", help="Re-upload even if URL exists")
    parser.add_argument("--workers", type=int, default=6, help="Concurrent upload workers")
    args = parser.parse_args()

    uploaded, skipped, failures = upload_all(force=args.force, max_workers=max(1, args.workers))
    print(f"Done: uploaded={uploaded}, skipped={skipped}, failed={len(failures)}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
