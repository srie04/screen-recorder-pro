"""Download Windows FFmpeg into vendor/ffmpeg (ffmpeg, ffprobe, ffplay)."""

from __future__ import annotations

import json
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

GITHUB_RELEASES = "https://api.github.com/repos/GyanD/codexffmpeg/releases/latest"
FALLBACK_URLS = (
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-lgpl.zip",
)
NEEDED = ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe")


def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def dest_dir() -> Path:
    return project_root() / "vendor" / "ffmpeg"


def already_present(folder: Path) -> bool:
    return all((folder / name).is_file() for name in NEEDED)


_last_pct = -1


def _progress(block: int, block_size: int, total: int) -> None:
    global _last_pct
    if total <= 0:
        return
    done = min(block * block_size, total)
    pct = done * 100 // total
    if pct < 100 and pct // 5 == _last_pct // 5:
        return
    _last_pct = pct
    mb = done / (1024 * 1024)
    total_mb = total / (1024 * 1024)
    print(f"{pct:3d}%  {mb:.1f}/{total_mb:.1f} MB", flush=True)


def resolve_urls() -> list[str]:
    urls: list[str] = []
    try:
        req = urllib.request.Request(
            GITHUB_RELEASES,
            headers={"User-Agent": "ScreenRecorderPro"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
        for asset in data.get("assets", []):
            name = str(asset.get("name", "")).lower()
            if "essentials" in name and name.endswith(".zip"):
                urls.append(asset["browser_download_url"])
                break
    except Exception as exc:
        print(f"GitHub latest lookup skipped: {exc}", flush=True)
    urls.extend(FALLBACK_URLS)
    seen: set[str] = set()
    unique: list[str] = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            unique.append(url)
    return unique


def download(url: str, zip_path: Path) -> None:
    print(f"Downloading {url}", flush=True)
    urllib.request.urlretrieve(url, zip_path, reporthook=_progress)
    print(flush=True)


def extract_tools(zip_path: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        for needed in NEEDED:
            match = next((n for n in names if n.replace("\\", "/").endswith(f"/bin/{needed}")), None)
            if match is None:
                match = next((n for n in names if n.replace("\\", "/").endswith(needed)), None)
            if match is None:
                raise FileNotFoundError(f"{needed} missing from zip")
            (target / needed).write_bytes(zf.read(match))
            print(f"Wrote {target / needed}", flush=True)


def main() -> int:
    target = dest_dir()
    if already_present(target):
        print(f"Already present in {target}", flush=True)
        return 0
    last_error: Exception | None = None
    for url in resolve_urls():
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "ffmpeg.zip"
            try:
                download(url, zip_path)
                extract_tools(zip_path, target)
                print("Done.", flush=True)
                return 0
            except Exception as exc:
                last_error = exc
                print(f"Failed: {exc}", flush=True)
                for name in NEEDED:
                    leftover = target / name
                    if leftover.is_file():
                        leftover.unlink()
    print(f"Download failed: {last_error}", file=sys.stderr, flush=True)
    print("Get ffmpeg-release-essentials.zip from https://www.gyan.dev/ffmpeg/builds/", file=sys.stderr)
    print(f"Extract ffmpeg.exe, ffprobe.exe, ffplay.exe into {target}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
