import subprocess
import sys
import tempfile
import shutil
from pathlib import Path
from urllib.parse import urlparse

SUPPORTED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv"}
MAX_VIDEO_SIZE_MB = 100


def validate_reel_url(reel_url: str) -> str:
    """Validate an Instagram Reel URL."""
    parsed = urlparse((reel_url or "").strip())

    if parsed.scheme != "https":
        raise ValueError("Only HTTPS URLs are supported.")

    if parsed.hostname not in {"instagram.com", "www.instagram.com"}:
        raise ValueError("The URL must belong to instagram.com.")

    if not parsed.path.startswith(("/reel/", "/reels/")):
        raise ValueError("The URL does not appear to be an Instagram Reel.")

    return reel_url.strip()


def _is_video_file(path: Path) -> bool:
    """Check extension, nonzero size, and common video container signatures."""
    if not path.is_file() or path.stat().st_size == 0:
        return False

    if path.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
        return False

    # MP4/MOV files commonly contain an ISO BMFF 'ftyp' box near the start.
    # WebM/Matroska files commonly begin with the EBML signature.
    try:
        with path.open("rb") as file:
            header = file.read(16)
    except OSError:
        return False

    is_iso_bmff = len(header) >= 8 and header[4:8] == b"ftyp"
    is_ebml = header.startswith(b"\x1a\x45\xdf\xa3")

    # Some valid formats may not expose one of these signatures in the first
    # 16 bytes; let ffprobe verify those later rather than rejecting blindly.
    return is_iso_bmff or is_ebml or path.suffix.lower() in {".webm", ".mkv"}


def validate_video_file(video_path: str) -> Path:
    """Validate that a downloaded file exists, is plausibly a video, and is small enough."""
    path = Path(video_path)

    if not path.exists():
        raise FileNotFoundError(f"Video file not found: {path}")
    if not path.is_file():
        raise ValueError("The supplied path is not a file.")
    if path.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
        raise ValueError(f"Unsupported video format: {path.suffix or '(no extension)'}")
    if path.stat().st_size == 0:
        raise ValueError("The downloaded video file is empty.")
    if path.stat().st_size > MAX_VIDEO_SIZE_MB * 1024 * 1024:
        raise ValueError("The video exceeds the maximum allowed size.")

    # Detect HTML/error pages saved with a video extension.
    with path.open("rb") as file:
        header = file.read(512).lstrip().lower()
    if header.startswith((b"<!doctype html", b"<html", b"<?xml")):
        raise ValueError(
            "The downloader saved an HTML/XML response instead of video data. "
            "Instagram may have blocked access or requested login."
        )

    return path


def download_reel(reel_url: str) -> Path:
    """
    Download an accessible Instagram Reel to a temporary directory.
    The caller owns cleanup of the returned file and its parent directory.
    """
    reel_url = validate_reel_url(reel_url)
    temp_dir = Path(tempfile.mkdtemp(prefix="instagram_reel_"))
    output_template = str(temp_dir / "reel.%(ext)s")

    command = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
        "--no-warnings",
        "--no-progress",
        "--max-filesize", f"{MAX_VIDEO_SIZE_MB}M",
        "--format", "best[ext=mp4]/best",
        "--merge-output-format", "mp4",
        "--socket-timeout", "20",
        "--retries", "2",
        "--fragment-retries", "2",
        "--output", output_template,
        "--print", "after_move:filepath",
        reel_url,
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

        if result.returncode != 0:
            details = (result.stderr or result.stdout or "").strip()
            raise RuntimeError(
                "yt-dlp could not download the Reel. It may be private, unavailable, "
                "login-restricted, or blocked by Instagram. "
                f"Downloader details: {details[-2000:]}"
            )

        # Prefer yt-dlp's reported final path, which remains correct if it merges
        # streams or chooses a non-MP4 container.
        reported_paths = []
        for line in (result.stdout or "").splitlines():
            candidate = Path(line.strip().strip('"'))
            if candidate.is_absolute() and candidate.exists() and candidate.is_file():
                reported_paths.append(candidate)

        candidates = []
        for path in reported_paths + list(temp_dir.iterdir()):
            if path.is_file() and path not in candidates:
                candidates.append(path)

        # First choose a valid supported video file; ignore .part, .json, .jpg,
        # and other sidecar files even if yt-dlp created them.
        downloaded_video = None
        for candidate in candidates:
            if candidate.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
                continue
            try:
                validated = validate_video_file(str(candidate))
                if _is_video_file(validated):
                    downloaded_video = validated
                    break
            except (OSError, ValueError):
                continue

        if downloaded_video is None:
            listing = [
                f"{item.name} ({item.stat().st_size} bytes)"
                for item in temp_dir.iterdir()
                if item.is_file()
            ]
            stdout_tail = (result.stdout or "")[-1000:]
            stderr_tail = (result.stderr or "")[-1500:]
            raise RuntimeError(
                "yt-dlp completed but did not produce a recognizable supported video. "
                f"Files found: {listing or 'none'}. "
                f"stdout: {stdout_tail}. stderr: {stderr_tail}"
            )

        print(
            f"[REEL DOWNLOAD] File: {downloaded_video.name}; "
            f"size: {downloaded_video.stat().st_size} bytes"
        )
        return downloaded_video

    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
