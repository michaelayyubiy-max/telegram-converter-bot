import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Telegram Bot Token
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "6719046525"))

# Directories
TEMP_DIR = BASE_DIR / "temp"
TEMP_DIR.mkdir(parents=True, exist_ok=True)

# FFmpeg path
FFMPEG_PATH = os.getenv("FFMPEG_PATH", "")
if not FFMPEG_PATH or not os.path.exists(FFMPEG_PATH):
    local_ffmpeg = Path("/Users/macbook/.local/bin/ffmpeg")
    if local_ffmpeg.exists():
        FFMPEG_PATH = str(local_ffmpeg)
    else:
        import shutil
        FFMPEG_PATH = shutil.which("ffmpeg") or "ffmpeg"

# Limits
MAX_DOWNLOAD_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB Telegram bot API limit
MAX_UPLOAD_SIZE_BYTES = 50 * 1024 * 1024    # 50 MB Telegram bot API limit

# Optional yt-dlp cookies file or raw cookies text env var
COOKIES_FILE = os.getenv("COOKIES_FILE", "")
if not COOKIES_FILE:
    candidate_cookies = BASE_DIR / "cookies.txt"
    if candidate_cookies.exists():
        COOKIES_FILE = str(candidate_cookies)
    else:
        cookies_text = os.getenv("COOKIES_TEXT", "").strip()
        if cookies_text:
            cookies_tmp = TEMP_DIR / "cookies.txt"
            cookies_tmp.write_text(cookies_text, encoding="utf-8")
            COOKIES_FILE = str(cookies_tmp)
