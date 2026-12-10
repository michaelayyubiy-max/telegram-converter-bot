import os
import re
import html
import shutil
import urllib.request
import urllib.parse
from pathlib import Path
import yt_dlp
from curl_cffi import requests as cffi_requests
import requests
import json
import time

from config import FFMPEG_PATH, TEMP_DIR, MAX_UPLOAD_SIZE_BYTES, COOKIES_FILE
from converters.video_converter import video_to_mp3, video_to_voice, video_to_gif, video_to_round_note, compress_video

NODE_PATH = shutil.which("node") or ("/Users/macbook/.nvm/versions/node/v26.5.0/bin/node" if os.path.exists("/Users/macbook/.nvm/versions/node/v26.5.0/bin/node") else None)

def extract_platform(url: str) -> tuple[str, str]:
    """Detects platform name and icon from URL"""
    u = url.lower()
    if "instagram.com" in u or "instagr.am" in u:
        return "Instagram", "📸"
    elif "tiktok.com" in u:
        return "TikTok", "🎵"
    elif "youtube.com" in u or "youtu.be" in u:
        return "YouTube", "🔴"
    elif "twitter.com" in u or "x.com" in u:
        return "Twitter / X", "🐦"
    elif "facebook.com" in u or "fb.watch" in u or "fb.com" in u:
        return "Facebook", "📘"
    elif "pinterest.com" in u or "pin.it" in u:
        return "Pinterest", "📌"
    elif "threads.net" in u:
        return "Threads", "🧵"
    elif "reddit.com" in u or "redd.it" in u:
        return "Reddit", "👽"
    elif "vk.com" in u:
        return "VKontakte", "🔷"
    elif "soundcloud.com" in u:
        return "SoundCloud", "🎧"
    else:
        return "Veb-havola", "🌐"

def is_direct_file_url(url: str) -> tuple[bool, str]:
    """Checks if URL directly points to a media/document file"""
    try:
        parsed = urllib.parse.urlparse(url)
        path = parsed.path
        ext = Path(path).suffix.lower()
        known_exts = [
            ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".pptx", ".ppt",
            ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".ico", ".heic",
            ".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac",
            ".mp4", ".mkv", ".avi", ".mov", ".webm",
            ".zip", ".tar", ".gz", ".7z",
            ".txt", ".json", ".yaml", ".yml"
        ]
        if ext in known_exts:
            return True, ext.lstrip(".")
    except Exception:
        pass
    return False, ""

def get_yt_dlp_opts(outtmpl: str, target: str = "video") -> dict:
    """Builds optimized yt-dlp options bypassing bot checks and selecting fast pre-merged formats"""
    opts = {
        'quiet': True,
        'no_warnings': True,
        'noplaylist': True,
        'outtmpl': outtmpl,
        'ffmpeg_location': FFMPEG_PATH,
        'socket_timeout': 15,
        'http_headers': {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        }
    }
    if COOKIES_FILE and os.path.exists(COOKIES_FILE):
        opts['cookiefile'] = COOKIES_FILE
    if NODE_PATH and os.path.exists(NODE_PATH):
        opts['js_runtimes'] = {'node': {'path': NODE_PATH}}

    if target == "mp3":
        opts['format'] = 'ba/b'
        opts['postprocessors'] = [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }]
    elif target == "thumb":
        opts['skip_download'] = True
        opts['writethumbnail'] = True
    else:
        # Prioritize single pre-merged 720p or 480p streams, fallback to mp4 video+audio merge
        opts['format'] = '18/b[filesize<48M]/bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]/best'
        opts['merge_output_format'] = 'mp4'

    return opts

def _get_instagram_metadata(url: str) -> dict | None:
    """Fast Instagram metadata extraction via embed page and curl_cffi"""
    try:
        m_code = re.search(r'/(?:reel|p|tv)/([A-Za-z0-9_-]+)', url)
        if not m_code:
            return None
        code = m_code.group(1)
        embed_url = f"https://www.instagram.com/p/{code}/embed/captioned/"
        res = cffi_requests.get(embed_url, impersonate="chrome124", timeout=6)
        if res.status_code == 200:
            caption_m = re.search(r'class=\"Caption\"[^>]*>(.*?)</div>', res.text, re.DOTALL)
            title = f"Instagram Post ({code})"
            if caption_m:
                raw_cap = re.sub(r'<[^>]+>', ' ', caption_m.group(1))
                title = re.sub(r'[\r\n\t]+', ' ', raw_cap).strip()[:70] or title

            return {
                "platform": "Instagram",
                "icon": "📸",
                "title": title,
                "duration": None,
                "thumbnail": None,
                "is_direct_file": False,
                "direct_ext": ""
            }
    except Exception as e:
        pass
    return None

def _get_tiktok_metadata(url: str) -> dict | None:
    """Fast TikTok metadata extraction via TikWM API"""
    try:
        api_url = f"https://www.tikwm.com/api/?url={urllib.parse.quote(url)}"
        resp = cffi_requests.get(api_url, impersonate="chrome124", timeout=5)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("code") == 0 and "data" in data:
                tdata = data["data"]
                title = tdata.get("title") or "TikTok video"
                return {
                    "platform": "TikTok",
                    "icon": "🎵",
                    "title": title[:75],
                    "duration": tdata.get("duration"),
                    "thumbnail": tdata.get("cover"),
                    "is_direct_file": False,
                    "direct_ext": ""
                }
    except Exception:
        pass
    return None

def _get_youtube_metadata(url: str) -> dict | None:
    """Fast YouTube metadata extraction via oEmbed API in <0.2s"""
    try:
        clean_url = url.split("&")[0].split("?si=")[0]
        m_short = re.search(r'/shorts/([A-Za-z0-9_-]+)', clean_url)
        if m_short:
            clean_url = f"https://www.youtube.com/watch?v={m_short.group(1)}"
            
        oembed_url = f"https://www.youtube.com/oembed?url={urllib.parse.quote(clean_url)}&format=json"
        req = urllib.request.Request(oembed_url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            title = data.get("title", "YouTube video")
            author = data.get("author_name")
            display_title = f"{title} ({author})" if author and author not in title else title
            return {
                "platform": "YouTube",
                "icon": "🔴",
                "title": display_title[:75],
                "duration": None,
                "thumbnail": data.get("thumbnail_url"),
                "is_direct_file": False,
                "direct_ext": ""
            }
    except Exception:
        pass
    return None

def get_url_metadata(url: str) -> dict:
    """Fetches title, platform, and basic info for URL"""
    platform, icon = extract_platform(url)
    is_direct, direct_ext = is_direct_file_url(url)
    
    if is_direct:
        stem = Path(urllib.parse.urlparse(url).path).name or "fayl"
        return {
            "platform": platform,
            "icon": icon,
            "title": stem,
            "duration": None,
            "is_direct_file": True,
            "direct_ext": direct_ext
        }

    if platform == "Instagram":
        ig_meta = _get_instagram_metadata(url)
        if ig_meta:
            return ig_meta

    if platform == "TikTok":
        tik_meta = _get_tiktok_metadata(url)
        if tik_meta:
            return tik_meta

    if platform == "YouTube":
        yt_meta = _get_youtube_metadata(url)
        if yt_meta:
            return yt_meta

    title = f"{platform} fayli"
    duration = None
    thumbnail = None

    ydl_opts = get_yt_dlp_opts("%(id)s.%(ext)s")
    ydl_opts['skip_download'] = True

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info:
                title = info.get("title") or title
                duration = info.get("duration")
                thumbnail = info.get("thumbnail")
    except Exception:
        pass

    title = re.sub(r'[\r\n\t]+', ' ', title).strip()
    if len(title) > 80:
        title = title[:77] + "..."

    return {
        "platform": platform,
        "icon": icon,
        "title": title,
        "duration": duration,
        "thumbnail": thumbnail,
        "is_direct_file": False,
        "direct_ext": ""
    }

def _download_instagram_curl_cffi(url: str, target: str, out_dir_path: Path) -> tuple[str, str, str] | None:
    """Downloads Instagram video or photo using Chrome impersonation"""
    try:
        m_code = re.search(r'/(?:reel|p|tv)/([A-Za-z0-9_-]+)', url)
        if not m_code:
            return None
        code = m_code.group(1)
        embed_url = f"https://www.instagram.com/p/{code}/embed/captioned/"
        res = cffi_requests.get(embed_url, impersonate="chrome124", timeout=10)
        if res.status_code != 200:
            return None

        video_m = re.search(r'video_url\\?\":\\?\"([^\"]+)', res.text)
        display_m = re.search(r'display_url\\?\":\\?\"([^\"]+)', res.text)
        
        caption_m = re.search(r'class=\"Caption\"[^>]*>(.*?)</div>', res.text, re.DOTALL)
        caption_text = ""
        if caption_m:
            raw_cap = re.sub(r'<[^>]+>', ' ', caption_m.group(1))
            caption_text = re.sub(r'[\r\n\t]+', ' ', raw_cap).strip()
        title = (caption_text[:40] if caption_text else f"instagram_{code}").strip()
        title = re.sub(r'[\\/*?:"<>|]', "", title) or f"instagram_{code}"

        if video_m and target != "thumb":
            raw_v_url = video_m.group(1).rstrip('\\\"')
            clean_v_url = raw_v_url.replace(chr(92) + "/", "/").replace(chr(92), "")
            v_res = cffi_requests.get(clean_v_url, impersonate="chrome124", timeout=30)
            if v_res.status_code == 200 and len(v_res.content) > 1000:
                raw_video = str(out_dir_path / f"{title}.mp4")
                with open(raw_video, "wb") as f:
                    f.write(v_res.content)

                if target == "mp3":
                    out_mp3 = str(out_dir_path / f"{title}.mp3")
                    video_to_mp3(raw_video, out_mp3)
                    return out_mp3, "audio", f"{title}.mp3"
                elif target == "voice":
                    out_voice = str(out_dir_path / f"{title}.ogg")
                    video_to_voice(raw_video, out_voice)
                    return out_voice, "voice", f"{title}.ogg"
                elif target == "note":
                    out_note = str(out_dir_path / f"{title}_note.mp4")
                    video_to_round_note(raw_video, out_note)
                    return out_note, "video_note", f"{title}_note.mp4"
                elif target == "gif":
                    out_gif = str(out_dir_path / f"{title}.gif")
                    video_to_gif(raw_video, out_gif)
                    return out_gif, "animation", f"{title}.gif"
                else:
                    return raw_video, "video", f"{title}.mp4"

        elif display_m:
            raw_i_url = display_m.group(1).rstrip('\\\"')
            clean_i_url = raw_i_url.replace(chr(92) + "/", "/").replace(chr(92), "")
            i_res = cffi_requests.get(clean_i_url, impersonate="chrome124", timeout=20)
            if i_res.status_code == 200:
                raw_img = str(out_dir_path / f"{title}.jpg")
                with open(raw_img, "wb") as f:
                    f.write(i_res.content)
                return raw_img, "photo", f"{title}.jpg"
    except Exception as e:
        pass
    return None

def _download_youtube_fast(url: str, target: str, out_dir_path: Path) -> tuple[str, str, str] | None:
    """Fast YouTube downloader via streaming proxy bypassing bot detection"""
    out_dir_path = Path(out_dir_path)
    fmt = "mp3" if target == "mp3" else "720"
    api_url = f"https://loader.to/ajax/download.php?button=1&start=1&end=1&format={fmt}&url={urllib.parse.quote(url)}"
    try:
        r = requests.get(api_url, timeout=6)
        if r.status_code != 200:
            return None
        data = r.json()
        if not data.get("success"):
            return None
            
        title = data.get("title") or "youtube_video"
        title = re.sub(r'[\\/*?:"<>|]', "", title).strip() or "video"
        
        prog_url = data.get("progress_url") or f"https://lto2.affadaffa.com/api/progress?id={data.get('id')}"
        
        download_url = None
        for _ in range(8):
            time.sleep(1)
            pr = requests.get(prog_url, timeout=6)
            if pr.status_code == 200:
                pdata = pr.json()
                if pdata.get("download_url"):
                    download_url = pdata["download_url"]
                    if pdata.get("title"):
                        title = re.sub(r'[\\/*?:"<>|]', "", pdata["title"]).strip() or title
                    break
                if pdata.get("progress") == 1000 and pdata.get("download_url"):
                    download_url = pdata["download_url"]
                    break
                    
        if download_url:
            ext = "mp3" if target == "mp3" else "mp4"
            out_file = str(out_dir_path / f"{title[:40]}.{ext}")
            with requests.get(download_url, stream=True, timeout=40) as dl_resp:
                if dl_resp.status_code == 200:
                    with open(out_file, "wb") as f:
                        for chunk in dl_resp.iter_content(chunk_size=65536):
                            f.write(chunk)
                    
                    if target == "mp3":
                        return out_file, "audio", f"{title[:40]}.mp3"
                    elif target == "voice":
                        out_voice = str(out_dir_path / f"{title[:40]}.ogg")
                        video_to_voice(out_file, out_voice)
                        return out_voice, "voice", f"{title[:40]}.ogg"
                    elif target == "note":
                        out_note = str(out_dir_path / f"{title[:40]}_note.mp4")
                        video_to_round_note(out_file, out_note)
                        return out_note, "video_note", f"{title[:40]}_note.mp4"
                    elif target == "gif":
                        out_gif = str(out_dir_path / f"{title[:40]}.gif")
                        video_to_gif(out_file, out_gif)
                        return out_gif, "animation", f"{title[:40]}.gif"
                    else:
                        return out_file, "video", f"{title[:40]}.mp4"
    except Exception as e:
        pass
    return None

def _download_tiktok_tikwm(url: str, target: str, out_dir_path: Path) -> tuple[str, str, str] | None:
    """Helper for downloading TikTok without watermark via TikWM API"""
    api_url = f"https://www.tikwm.com/api/?url={urllib.parse.quote(url)}"
    resp = cffi_requests.get(api_url, impersonate="chrome124", timeout=10)
    if resp.status_code != 200:
        return None
    data = resp.json()
    
    if data.get("code") == 0 and "data" in data:
        tdata = data["data"]
        title = re.sub(r'[\\/*?:"<>|]', "", tdata.get("title", "tiktok")).strip() or "tiktok"
        if len(title) > 50:
            title = title[:50]

        if target == "mp3":
            music_url = tdata.get("music") or tdata.get("play")
            if music_url:
                out_file = str(out_dir_path / f"{title}.mp3")
                m_resp = cffi_requests.get(music_url, impersonate="chrome124", timeout=20)
                if m_resp.status_code == 200:
                    with open(out_file, "wb") as f:
                        f.write(m_resp.content)
                    return out_file, "audio", f"{title}.mp3"
        elif target == "thumb":
            cover_url = tdata.get("cover") or tdata.get("origin_cover")
            if cover_url:
                out_file = str(out_dir_path / f"{title}.jpg")
                c_resp = cffi_requests.get(cover_url, impersonate="chrome124", timeout=15)
                if c_resp.status_code == 200:
                    with open(out_file, "wb") as f:
                        f.write(c_resp.content)
                    return out_file, "photo", f"{title}.jpg"
        else:
            # Download watermark-free video
            video_url = tdata.get("play") or tdata.get("wmplay")
            if video_url:
                raw_video = str(out_dir_path / f"{title}.mp4")
                v_resp = cffi_requests.get(video_url, impersonate="chrome124", timeout=30)
                if v_resp.status_code == 200:
                    with open(raw_video, "wb") as f:
                        f.write(v_resp.content)

                    if target == "voice":
                        out_voice = str(out_dir_path / f"{title}.ogg")
                        video_to_voice(raw_video, out_voice)
                        return out_voice, "voice", f"{title}.ogg"
                    elif target == "note":
                        out_note = str(out_dir_path / f"{title}_note.mp4")
                        video_to_round_note(raw_video, out_note)
                        return out_note, "video_note", f"{title}_note.mp4"
                    elif target == "gif":
                        out_gif = str(out_dir_path / f"{title}.gif")
                        video_to_gif(raw_video, out_gif)
                        return out_gif, "animation", f"{title}.gif"
                    else:
                        return raw_video, "video", f"{title}.mp4"
            elif tdata.get("images"):
                # Photo slides mode in TikTok
                img_urls = tdata["images"]
                first_img = img_urls[0]
                out_file = str(out_dir_path / f"{title}_1.jpg")
                c_resp = cffi_requests.get(first_img, impersonate="chrome124", timeout=15)
                if c_resp.status_code == 200:
                    with open(out_file, "wb") as f:
                        f.write(c_resp.content)
                    return out_file, "photo", f"{title}.jpg"
    return None

def _download_pinterest(url: str, target: str, out_dir_path: Path) -> tuple[str, str, str] | None:
    """Downloads Pinterest video or photo gracefully, preventing 'No video formats found' crash"""
    ydl_opts = get_yt_dlp_opts(str(out_dir_path / "%(id)s.%(ext)s"), target=target)
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        try:
            info = ydl.extract_info(url, download=True)
            if info:
                title = info.get("title") or "pinterest_media"
                title = re.sub(r'[\\/*?:"<>|]', "", title).strip() or "pinterest"
                for f in out_dir_path.glob("*"):
                    if f.suffix.lower() in [".mp4", ".mkv", ".webm", ".jpg", ".png"]:
                        m_type = "photo" if f.suffix.lower() in [".jpg", ".png"] else "video"
                        return str(f), m_type, f"{title[:40]}{f.suffix.lower()}"
        except Exception as e:
            err = str(e)
            m = re.search(r'\[Pinterest\]\s*(\d+)', err) or re.search(r'/pin/(\d+)', url)
            if m:
                pin_id = m.group(1)
                try:
                    ie = ydl.get_info_extractor('Pinterest')
                    data = ie._call_api('Pin', pin_id, {'field_set_key': 'unauth_react_main_pin', 'id': pin_id})['data']
                    title = data.get('grid_title') or data.get('title') or f"Pinterest_{pin_id}"
                    title = re.sub(r'[\\/*?:"<>|]', "", title).strip() or f"pin_{pin_id}"
                    
                    # Video check
                    video_list = data.get('videos', {}).get('video_list', {}) if data.get('videos') else {}
                    if video_list and target != "thumb":
                        best_v = None
                        for k in ['V_720P', 'V_EXP7', 'V_480P', 'V_HLSV4', 'V_HLSV3']:
                            if k in video_list and video_list[k].get('url'):
                                best_v = video_list[k]['url']
                                break
                        if not best_v:
                            for v in video_list.values():
                                if v.get('url'):
                                    best_v = v['url']
                                    break
                        if best_v:
                            out_file = str(out_dir_path / f"{title[:40]}.mp4")
                            r_v = requests.get(best_v, stream=True, timeout=25)
                            with open(out_file, "wb") as f:
                                for chunk in r_v.iter_content(65536):
                                    f.write(chunk)
                            return out_file, "video", f"{title[:40]}.mp4"
                    
                    # Image check (Photo pin)
                    images = data.get('images', {})
                    orig = images.get('orig') or images.get('originals') or images.get('736x')
                    if orig and orig.get('url'):
                        img_url = orig['url']
                        ext = Path(img_url).suffix.lstrip('.') or 'jpg'
                        out_file = str(out_dir_path / f"{title[:40]}.{ext}")
                        r_img = requests.get(img_url, timeout=20)
                        with open(out_file, "wb") as f:
                            f.write(r_img.content)
                        return out_file, "photo", f"{title[:40]}.{ext}"
                except Exception:
                    pass
            raise
    return None

def download_social_media(url: str, target: str, out_dir: str) -> tuple[str, str, str]:
    """
    Downloads media from social media or web url and converts to target format.
    Targets: 'video' (MP4), 'mp3' (Audio), 'voice' (Voice note), 'note' (Round video), 'gif' (GIF), 'thumb' (Image)
    Returns: (output_file_path, send_type, display_title)
    """
    platform, icon = extract_platform(url)
    out_dir_path = Path(out_dir)
    out_dir_path.mkdir(parents=True, exist_ok=True)

    # 1. Direct file download
    is_direct, direct_ext = is_direct_file_url(url)
    if is_direct:
        parsed_name = Path(urllib.parse.urlparse(url).path).name or f"download.{direct_ext}"
        out_file = str(out_dir_path / parsed_name)
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=30) as resp, open(out_file, 'wb') as f:
            shutil.copyfileobj(resp, f)
        return out_file, "document", parsed_name

    # 2. Instagram bypass via Chrome impersonation
    if platform == "Instagram":
        ig_res = _download_instagram_curl_cffi(url, target, out_dir_path)
        if ig_res:
            return ig_res

    # 3. TikTok special handling
    if platform == "TikTok":
        try:
            tik_res = _download_tiktok_tikwm(url, target, out_dir_path)
            if tik_res:
                return tik_res
        except Exception:
            pass

    # 4. Pinterest special handling (video or image pin)
    if platform == "Pinterest":
        try:
            pin_res = _download_pinterest(url, target, out_dir_path)
            if pin_res:
                return pin_res
        except Exception:
            pass

    # 5. Universal yt-dlp download
    base_template = str(out_dir_path / "%(id)s.%(ext)s")
    ydl_opts = get_yt_dlp_opts(base_template, target=target)

    title = f"{platform}_media"
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info:
                title = info.get("title") or title
    except Exception as e:
        if platform == "YouTube":
            try:
                yt_res = _download_youtube_fast(url, target, out_dir_path)
                if yt_res:
                    return yt_res
            except Exception:
                pass
        err_str = str(e)
        if "private video" in err_str.lower() or "this video has been removed" in err_str.lower() or "video unavailable" in err_str.lower():
            raise RuntimeError("Ushbu video YouTube tomonidan cheklangan, yopiq (private) yoki o'chirib tashlangan.")
        raise

    title = re.sub(r'[\\/*?:"<>|]', "", title).strip() or "media"
    if len(title) > 60:
        title = title[:60]

    # Find the downloaded file in out_dir_path
    downloaded_files = list(out_dir_path.glob("*"))
    if not downloaded_files:
        raise RuntimeError("Fayl yuklab olinmadi yoki havola mavjud emas.")

    primary_file = None
    for f in downloaded_files:
        if f.suffix.lower() in [".mp4", ".mp3", ".webm", ".mkv", ".m4a", ".jpg", ".png", ".webp"]:
            primary_file = f
            break
    if not primary_file:
        primary_file = downloaded_files[0]

    input_file_str = str(primary_file)

    if target == "mp3":
        if primary_file.suffix.lower() == ".mp3":
            out_mp3 = input_file_str
        else:
            out_mp3 = str(out_dir_path / f"{title}.mp3")
            video_to_mp3(input_file_str, out_mp3)
        if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > (48 * 1024 * 1024):
            compressed_mp3 = str(out_dir_path / f"{title}_compressed.mp3")
            video_to_mp3(input_file_str, compressed_mp3, bitrate="64k")
            if os.path.exists(compressed_mp3):
                out_mp3 = compressed_mp3
        return out_mp3, "audio", f"{title}.mp3"

    elif target == "voice":
        out_voice = str(out_dir_path / f"{title}.ogg")
        video_to_voice(input_file_str, out_voice)
        return out_voice, "voice", f"{title}.ogg"

    elif target == "note":
        out_note = str(out_dir_path / f"{title}_note.mp4")
        video_to_round_note(input_file_str, out_note)
        return out_note, "video_note", f"{title}_note.mp4"

    elif target == "gif":
        out_gif = str(out_dir_path / f"{title}.gif")
        video_to_gif(input_file_str, out_gif)
        return out_gif, "animation", f"{title}.gif"

    elif target == "thumb":
        out_thumb = str(out_dir_path / f"{title}.jpg")
        if primary_file.suffix.lower() in [".jpg", ".png", ".webp"]:
            return input_file_str, "photo", f"{title}.jpg"
        cmd = [
            FFMPEG_PATH, "-y", "-i", input_file_str,
            "-ss", "00:00:01",
            "-vframes", "1",
            out_thumb
        ]
        import subprocess
        subprocess.run(cmd, capture_output=True)
        if os.path.exists(out_thumb):
            return out_thumb, "photo", f"{title}.jpg"
        return input_file_str, "document", f"{title}.jpg"

    else:
        out_mp4 = input_file_str
        if primary_file.suffix.lower() != ".mp4":
            out_mp4 = str(out_dir_path / f"{title}.mp4")
            from converters.video_converter import convert_video_format
            convert_video_format(input_file_str, out_mp4, "mp4")

        file_size = os.path.getsize(out_mp4)
        if file_size > (48 * 1024 * 1024):
            compressed_mp4 = str(out_dir_path / f"{title}_compressed.mp4")
            compress_video(out_mp4, compressed_mp4, target_mb=44.0)
            if os.path.exists(compressed_mp4) and os.path.getsize(compressed_mp4) > 0:
                out_mp4 = compressed_mp4

        return out_mp4, "video", f"{title}.mp4"

def download_media_package(url: str, out_dir: str) -> dict:
    """
    Downloads media package directly from any platform URL (TikTok, YouTube, Instagram, Pinterest, etc.).
    Extracts video first, and original/extracted audio track (MP3) or extra photos automatically.
    Returns:
    {
        "media_type": "video" | "photo" | "album" | "document",
        "primary_file": str,
        "audio_file": str | None,
        "extra_photos": list[str],
        "title": str,
        "author": str | None,
        "duration": int | None,
        "clean_stem": str,
        "audio_title": str | None,
        "platform": str,
        "icon": str
    }
    """
    platform, icon = extract_platform(url)
    out_dir_path = Path(out_dir)
    out_dir_path.mkdir(parents=True, exist_ok=True)

    # 1. Direct file URL
    is_direct, direct_ext = is_direct_file_url(url)
    if is_direct:
        parsed_name = Path(urllib.parse.urlparse(url).path).name or f"download.{direct_ext}"
        primary_file = str(out_dir_path / parsed_name)
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=30) as resp, open(primary_file, 'wb') as f:
            shutil.copyfileobj(resp, f)

        clean_stem = Path(parsed_name).stem
        if direct_ext in ["mp4", "mov", "mkv", "avi", "webm"]:
            audio_file = str(out_dir_path / f"{clean_stem}.mp3")
            try:
                video_to_mp3(primary_file, audio_file)
            except Exception:
                audio_file = None
            return {
                "media_type": "video",
                "primary_file": primary_file,
                "audio_file": audio_file if audio_file and os.path.exists(audio_file) else None,
                "extra_photos": [],
                "title": clean_stem,
                "author": None,
                "duration": None,
                "clean_stem": clean_stem,
                "audio_title": clean_stem,
                "platform": platform,
                "icon": icon
            }
        elif direct_ext in ["jpg", "jpeg", "png", "webp"]:
            return {
                "media_type": "photo",
                "primary_file": primary_file,
                "audio_file": None,
                "extra_photos": [],
                "title": clean_stem,
                "author": None,
                "duration": None,
                "clean_stem": clean_stem,
                "audio_title": None,
                "platform": platform,
                "icon": icon
            }
        else:
            return {
                "media_type": "document",
                "primary_file": primary_file,
                "audio_file": None,
                "extra_photos": [],
                "title": parsed_name,
                "author": None,
                "duration": None,
                "clean_stem": clean_stem,
                "audio_title": None,
                "platform": platform,
                "icon": icon
            }

    # 2. TikTok fast package download via TikWM
    if platform == "TikTok":
        try:
            api_url = f"https://www.tikwm.com/api/?url={urllib.parse.quote(url)}"
            resp = cffi_requests.get(api_url, impersonate="chrome124", timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                if data.get("code") == 0 and "data" in data:
                    tdata = data["data"]
                    raw_title = tdata.get("title") or "TikTok video"
                    clean_stem = re.sub(r'[\\/*?:"<>|]', "", raw_title).strip() or "tiktok"
                    if len(clean_stem) > 45:
                        clean_stem = clean_stem[:45]
                    
                    author_info = tdata.get("author") or {}
                    author_name = author_info.get("nickname") or author_info.get("unique_id") or "TikTok"
                    duration = tdata.get("duration")

                    # Download Audio (MP3)
                    audio_file = None
                    music_url = tdata.get("music")
                    music_title = (tdata.get("music_info") or {}).get("title") or f"{clean_stem} sound"
                    if music_url:
                        out_mp3 = str(out_dir_path / f"{clean_stem}_audio.mp3")
                        m_resp = cffi_requests.get(music_url, impersonate="chrome124", timeout=20)
                        if m_resp.status_code == 200:
                            with open(out_mp3, "wb") as f:
                                f.write(m_resp.content)
                            audio_file = out_mp3

                    # Download Video or Photo Slide
                    video_url = tdata.get("play") or tdata.get("wmplay")
                    if video_url:
                        out_video = str(out_dir_path / f"{clean_stem}.mp4")
                        v_resp = cffi_requests.get(video_url, impersonate="chrome124", timeout=35)
                        if v_resp.status_code == 200:
                            with open(out_video, "wb") as f:
                                f.write(v_resp.content)
                            return {
                                "media_type": "video",
                                "primary_file": out_video,
                                "audio_file": audio_file,
                                "extra_photos": [],
                                "title": raw_title[:80],
                                "author": author_name,
                                "duration": duration,
                                "clean_stem": clean_stem,
                                "audio_title": music_title,
                                "platform": "TikTok",
                                "icon": "🎵"
                            }
                    elif tdata.get("images"):
                        # Photo slideshow
                        img_urls = tdata["images"]
                        downloaded_imgs = []
                        for idx, i_url in enumerate(img_urls[:10]):
                            img_path = str(out_dir_path / f"{clean_stem}_{idx+1}.jpg")
                            i_resp = cffi_requests.get(i_url, impersonate="chrome124", timeout=15)
                            if i_resp.status_code == 200:
                                with open(img_path, "wb") as f:
                                    f.write(i_resp.content)
                                downloaded_imgs.append(img_path)
                        if downloaded_imgs:
                            return {
                                "media_type": "photo" if len(downloaded_imgs) == 1 else "album",
                                "primary_file": downloaded_imgs[0],
                                "audio_file": audio_file,
                                "extra_photos": downloaded_imgs[1:],
                                "title": raw_title[:80],
                                "author": author_name,
                                "duration": None,
                                "clean_stem": clean_stem,
                                "audio_title": music_title,
                                "platform": "TikTok",
                                "icon": "🎵"
                            }
        except Exception:
            pass

    # 3. Instagram fast package download via cffi
    if platform == "Instagram":
        try:
            m_code = re.search(r'/(?:reel|p|tv)/([A-Za-z0-9_-]+)', url)
            if m_code:
                code = m_code.group(1)
                embed_url = f"https://www.instagram.com/p/{code}/embed/captioned/"
                res = cffi_requests.get(embed_url, impersonate="chrome124", timeout=10)
                if res.status_code == 200:
                    caption_m = re.search(r'class=\"Caption\"[^>]*>(.*?)</div>', res.text, re.DOTALL)
                    caption_text = ""
                    if caption_m:
                        raw_cap = re.sub(r'<[^>]+>', ' ', caption_m.group(1))
                        caption_text = re.sub(r'[\r\n\t]+', ' ', raw_cap).strip()
                    clean_stem = (caption_text[:40] if caption_text else f"instagram_{code}").strip()
                    clean_stem = re.sub(r'[\\/*?:"<>|]', "", clean_stem) or f"instagram_{code}"

                    video_m = re.search(r'video_url\\?\":\\?\"([^\"]+)', res.text)
                    display_m = re.search(r'display_url\\?\":\\?\"([^\"]+)', res.text)

                    if video_m:
                        raw_v_url = video_m.group(1).rstrip('\\\"')
                        clean_v_url = raw_v_url.replace(chr(92) + "/", "/").replace(chr(92), "")
                        v_res = cffi_requests.get(clean_v_url, impersonate="chrome124", timeout=30)
                        if v_res.status_code == 200 and len(v_res.content) > 1000:
                            out_video = str(out_dir_path / f"{clean_stem}.mp4")
                            with open(out_video, "wb") as f:
                                f.write(v_res.content)
                            
                            # Extract audio track
                            audio_file = str(out_dir_path / f"{clean_stem}_audio.mp3")
                            try:
                                video_to_mp3(out_video, audio_file)
                            except Exception:
                                audio_file = None

                            return {
                                "media_type": "video",
                                "primary_file": out_video,
                                "audio_file": audio_file if audio_file and os.path.exists(audio_file) else None,
                                "extra_photos": [],
                                "title": caption_text[:80] or f"Instagram Reel ({code})",
                                "author": None,
                                "duration": None,
                                "clean_stem": clean_stem,
                                "audio_title": f"{clean_stem} audio",
                                "platform": "Instagram",
                                "icon": "📸"
                            }
                    elif display_m:
                        raw_i_url = display_m.group(1).rstrip('\\\"')
                        clean_i_url = raw_i_url.replace(chr(92) + "/", "/").replace(chr(92), "")
                        i_res = cffi_requests.get(clean_i_url, impersonate="chrome124", timeout=20)
                        if i_res.status_code == 200:
                            out_img = str(out_dir_path / f"{clean_stem}.jpg")
                            with open(out_img, "wb") as f:
                                f.write(i_res.content)
                            return {
                                "media_type": "photo",
                                "primary_file": out_img,
                                "audio_file": None,
                                "extra_photos": [],
                                "title": caption_text[:80] or f"Instagram Photo ({code})",
                                "author": None,
                                "duration": None,
                                "clean_stem": clean_stem,
                                "audio_title": None,
                                "platform": "Instagram",
                                "icon": "📸"
                            }
        except Exception:
            pass

    # 4. Pinterest video or photo pin handling
    if platform == "Pinterest":
        try:
            pin_res = _download_pinterest(url, "video", out_dir_path)
            if pin_res:
                out_path, m_type, display_title = pin_res
                clean_stem = Path(display_title).stem
                audio_file = None
                if m_type == "video":
                    try:
                        audio_path = str(out_dir_path / f"{clean_stem}_audio.mp3")
                        video_to_mp3(out_path, audio_path)
                        if os.path.exists(audio_path):
                            audio_file = audio_path
                    except Exception:
                        pass
                return {
                    "media_type": m_type,
                    "primary_file": out_path,
                    "audio_file": audio_file,
                    "extra_photos": [],
                    "title": clean_stem,
                    "author": None,
                    "duration": None,
                    "clean_stem": clean_stem,
                    "audio_title": f"{clean_stem} audio",
                    "platform": "Pinterest",
                    "icon": "📌"
                }
        except Exception:
            pass

    # 5. Universal yt-dlp download (YouTube, Twitter, Facebook, etc.)
    base_template = str(out_dir_path / "%(id)s.%(ext)s")
    ydl_opts = get_yt_dlp_opts(base_template, target="video")

    raw_title = f"{platform}_media"
    author_name = None
    duration = None

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info:
                raw_title = info.get("title") or raw_title
                author_name = info.get("uploader") or info.get("channel")
                duration = info.get("duration")
    except Exception as e:
        err_str = str(e)
        if platform == "YouTube":
            # Fallback 1: try alternative YouTube player clients (android_vr / ios)
            for fallback_client in (["android_vr"], ["ios"]):
                try:
                    fb_opts = dict(ydl_opts)
                    fb_opts["extractor_args"] = {"youtube": {"player_client": fallback_client}}
                    with yt_dlp.YoutubeDL(fb_opts) as ydl:
                        info = ydl.extract_info(url, download=True)
                        if info:
                            raw_title = info.get("title") or raw_title
                            author_name = info.get("uploader") or info.get("channel")
                            duration = info.get("duration")
                            err_str = ""
                            break
                except Exception:
                    continue
            if not err_str:
                pass
            else:
                yt_res = _download_youtube_fast(url, "video", out_dir_path)
                if yt_res:
                    out_file, _, disp_name = yt_res
                    clean_stem = Path(disp_name).stem
                    audio_file = str(out_dir_path / f"{clean_stem}_audio.mp3")
                    try:
                        video_to_mp3(out_file, audio_file)
                    except Exception:
                        audio_file = None
                    return {
                        "media_type": "video",
                        "primary_file": out_file,
                        "audio_file": audio_file if audio_file and os.path.exists(audio_file) else None,
                        "extra_photos": [],
                        "title": clean_stem,
                        "author": None,
                        "duration": None,
                        "clean_stem": clean_stem,
                        "audio_title": clean_stem,
                        "platform": "YouTube",
                        "icon": "🔴"
                    }
        if err_str:
            if "private video" in err_str.lower() or "this video has been removed" in err_str.lower() or "video unavailable" in err_str.lower():
                raise RuntimeError("Ushbu video YouTube tomonidan cheklangan, yopiq (private) yoki o'chirib tashlangan.")
            raise

    clean_stem = re.sub(r'[\\/*?:"<>|]', "", raw_title).strip() or "media"
    if len(clean_stem) > 45:
        clean_stem = clean_stem[:45]

    downloaded_files = list(out_dir_path.glob("*"))
    if not downloaded_files:
        raise RuntimeError("Fayl yuklab olinmadi yoki havola mavjud emas.")

    primary_file = None
    for f in downloaded_files:
        if f.suffix.lower() in [".mp4", ".mkv", ".webm", ".avi", ".mov"]:
            primary_file = f
            break
    if not primary_file:
        for f in downloaded_files:
            if f.suffix.lower() in [".jpg", ".png", ".webp"]:
                primary_file = f
                break
    if not primary_file:
        primary_file = downloaded_files[0]

    input_file_str = str(primary_file)
    is_video = primary_file.suffix.lower() in [".mp4", ".mkv", ".webm", ".avi", ".mov"]

    if is_video:
        out_mp4 = input_file_str
        if primary_file.suffix.lower() != ".mp4":
            out_mp4 = str(out_dir_path / f"{clean_stem}.mp4")
            from converters.video_converter import convert_video_format
            convert_video_format(input_file_str, out_mp4, "mp4")

        # Compress if exceeds 48MB (Telegram Bot API limit)
        file_size = os.path.getsize(out_mp4)
        if file_size > (48 * 1024 * 1024):
            compressed_mp4 = str(out_dir_path / f"{clean_stem}_compressed.mp4")
            compress_video(out_mp4, compressed_mp4, target_mb=44.0)
            if os.path.exists(compressed_mp4) and os.path.getsize(compressed_mp4) > 0:
                out_mp4 = compressed_mp4

        # Extract audio track (MP3) in ~0.5s
        audio_file = str(out_dir_path / f"{clean_stem}_audio.mp3")
        try:
            video_to_mp3(out_mp4, audio_file)
            if not os.path.exists(audio_file) or os.path.getsize(audio_file) == 0:
                audio_file = None
        except Exception:
            audio_file = None

        return {
            "media_type": "video",
            "primary_file": out_mp4,
            "audio_file": audio_file,
            "extra_photos": [],
            "title": raw_title[:80],
            "author": author_name,
            "duration": duration,
            "clean_stem": clean_stem,
            "audio_title": raw_title[:50],
            "platform": platform,
            "icon": icon
        }
    else:
        return {
            "media_type": "photo",
            "primary_file": input_file_str,
            "audio_file": None,
            "extra_photos": [],
            "title": raw_title[:80],
            "author": author_name,
            "duration": None,
            "clean_stem": clean_stem,
            "audio_title": None,
            "platform": platform,
            "icon": icon
        }
