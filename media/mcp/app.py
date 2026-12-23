import asyncio
import base64
import gzip
import hashlib
import html as html_lib
import json
import logging
import os
import random
import re
import time
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote, urlparse
from xml.sax.saxutils import escape as xml_escape

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)
logger = logging.getLogger("media-mcp")

DATA_DIR = Path(os.environ.get("MCP_DATA_DIR", "/data"))
STRM_MEDIA_ROOT = Path(os.environ.get("STRM_MEDIA_ROOT", "/media"))
SUBS_FILE = DATA_DIR / "mikan_subs.json"
SEEN_FILE = DATA_DIR / "mikan_seen.json"
MP_SUB_STATE_FILE = DATA_DIR / "mp_sub_state.json"
ALERT_STATE_FILE = DATA_DIR / "alert_state.json"
SUBTITLE_STATE_FILE = DATA_DIR / "subtitle_state.json"
SEEDHUB_SESSION_FILE = DATA_DIR / "seedhub_session.json"
RANK_SYNC_STATE_FILE = DATA_DIR / "ranking_sync_state.json"
PENDING_CLEANUP_STATE_FILE = DATA_DIR / "pending_cleanup_state.json"

APP_VERSION = "2.12.0"

PANSOU_URL = os.environ.get("PANSOU_URL", "https://sou.thpvip.com").rstrip("/")
PANSOU_USERNAME = os.environ.get("PANSOU_USERNAME", "")
PANSOU_PASSWORD = os.environ.get("PANSOU_PASSWORD", "")

JYHUI_URL = os.environ.get("JYHUI_URL", "https://www.jyhui.net").rstrip("/")
JYHUI_USERNAME = os.environ.get("JYHUI_USERNAME", "").strip()
JYHUI_PASSWORD = os.environ.get("JYHUI_PASSWORD", "").strip()

SEEDHUB_BASE_URL = os.environ.get("SEEDHUB_BASE_URL", "https://www.seedhub.cc").rstrip("/")
SEEDHUB_BROWSER_URL = os.environ.get("SEEDHUB_BROWSER_URL", "").strip().rstrip("/")

MP_URL = os.environ.get("MP_INTERNAL_URL", "http://moviepilot:3000").rstrip("/")
MP_API_TOKEN = os.environ.get("MP_API_TOKEN", "")
MP_USERNAME = os.environ.get("MP_USERNAME", "")
MP_PASSWORD = os.environ.get("MP_PASSWORD", "")

OPENLIST_URL = os.environ.get("OPENLIST_INTERNAL_URL", "http://openlist:5244").rstrip("/")
OPENLIST_PUBLIC_URL = os.environ.get("OPENLIST_PUBLIC_URL", "").strip().rstrip("/")
OPENLIST_QUARK_MOUNT = "/" + os.environ.get("OPENLIST_QUARK_MOUNT", "/quark").strip("/")
OPENLIST_USERNAME = os.environ.get("OPENLIST_USERNAME", "")
OPENLIST_PASSWORD = os.environ.get("OPENLIST_PASSWORD", "")
EMBY_URL = os.environ.get("EMBY_INTERNAL_URL", "http://emby:8096").rstrip("/")
EMBY_API_KEY = os.environ.get("EMBY_API_KEY", "")
DANMU_URL = os.environ.get("DANMU_INTERNAL_URL", "http://danmu-api:9321").rstrip("/")
DANMU_TOKEN = os.environ.get("DANMU_TOKEN", "87654321").strip()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
QUARK_COOKIE_FILE = Path(os.environ.get("QUARK_COOKIE_FILE", "/data/quark.cookie"))
QUARK_STRM_MIN_BYTES = max(1, int(os.environ.get("QUARK_STRM_MIN_MB", "100"))) * 1024 * 1024
QUARK_STRM_POLL_MINUTES = max(5, int(os.environ.get("QUARK_STRM_POLL_MINUTES", "30")))

DEFAULT_SAVE_PATH = os.environ.get("DEFAULT_SAVE_PATH", "/待整理")
MIKAN_BASE_URLS = [
    u.strip().rstrip("/")
    for u in os.environ.get(
        "MIKAN_BASE_URLS", "https://mikanani.me,https://mikanime.tv,https://mikan.tangbai.cc"
    ).split(",")
    if u.strip()
]
MIKAN_POLL_MINUTES = max(5, int(os.environ.get("MIKAN_POLL_MINUTES", "30")))
MP_SUB_POLL_MINUTES = max(5, int(os.environ.get("MP_SUB_POLL_MINUTES", "15")))
MP_SUB_MAX_PER_CYCLE = max(1, int(os.environ.get("MP_SUB_MAX_PER_CYCLE", "20")))
MP_SUB_MISS_COOLDOWN_MINUTES = max(15, int(os.environ.get("MP_SUB_MISS_COOLDOWN_MINUTES", "360")))
MP_SUB_CONCURRENCY = max(1, min(int(os.environ.get("MP_SUB_CONCURRENCY", "3")), 6))
MP_SUB_MAX_SCAN_PER_CYCLE = max(10, int(os.environ.get("MP_SUB_MAX_SCAN_PER_CYCLE", "60")))
MP_SUB_PANSOU_FALLBACK = os.environ.get("MP_SUB_PANSOU_FALLBACK", "true").strip().lower() not in ("0", "false", "no")
RANK_SYNC_ENABLED = os.environ.get("RANK_SYNC_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")
RANK_SYNC_POLL_MINUTES = max(60, int(os.environ.get("RANK_SYNC_POLL_MINUTES", "1440")))
RANK_SYNC_START_DELAY_SECONDS = max(0, int(os.environ.get("RANK_SYNC_START_DELAY_SECONDS", "120")))
RANK_SYNC_INITIAL_LIMIT = max(1, int(os.environ.get("RANK_SYNC_INITIAL_LIMIT", "300")))
RANK_SYNC_DAILY_LIMIT = max(1, int(os.environ.get("RANK_SYNC_DAILY_LIMIT", "100")))
RANK_SYNC_SOURCE_COUNT = max(10, min(int(os.environ.get("RANK_SYNC_SOURCE_COUNT", "50")), 100))
RANK_SYNC_EXCLUDE_SPECIALS = os.environ.get("RANK_SYNC_EXCLUDE_SPECIALS", "true").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)
RANK_SYNC_EXCLUDE_UNRELEASED = os.environ.get("RANK_SYNC_EXCLUDE_UNRELEASED", "true").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)
RANK_SYNC_SOURCES = (
    ("qq_tv_hot", "腾讯视频热播剧", "tv"),
    ("iqiyi_tv_hot", "爱奇艺热播剧", "tv"),
    ("douban_tv_weekly_chinese", "豆瓣国产剧周榜", "tv"),
    ("qq_movie_hot", "腾讯视频热播电影", "movie"),
    ("iqiyi_movie_hot", "爱奇艺热播电影", "movie"),
    ("douban_movie_hot", "豆瓣热门电影", "movie"),
    ("qq_anime_hot", "腾讯视频热播动漫", "tv"),
    ("iqiyi_anime_hot", "爱奇艺热播动漫", "tv"),
    ("douban_tv_animation", "豆瓣动画剧集", "tv"),
    ("douban_showing", "豆瓣正在热映", "movie"),
    ("douban_tv_hot", "豆瓣热门电视剧", "tv"),
    ("douban_tv_weekly_global", "豆瓣全球剧集周榜", "tv"),
    ("tmdb_trending", "TMDB流行趋势", "all"),
)
ORGANIZE_POLL_MINUTES = max(5, int(os.environ.get("ORGANIZE_POLL_MINUTES", "15")))
PENDING_CLEANUP_ENABLED = os.environ.get("PENDING_CLEANUP_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")
PENDING_CLEANUP_POLL_MINUTES = max(30, int(os.environ.get("PENDING_CLEANUP_POLL_MINUTES", "360")))
PENDING_CLEANUP_MIN_AGE_MINUTES = max(30, int(os.environ.get("PENDING_CLEANUP_MIN_AGE_MINUTES", "120")))
PENDING_CLEANUP_MAX_DELETE_PER_RUN = max(1, min(int(os.environ.get("PENDING_CLEANUP_MAX_DELETE_PER_RUN", "100")), 300))
SUBTITLE_POLL_MINUTES = max(5, int(os.environ.get("SUBTITLE_POLL_MINUTES", "20")))
SUBTITLE_MAX_PER_CYCLE = max(1, int(os.environ.get("SUBTITLE_MAX_PER_CYCLE", "40")))
XUNLEI_SUB_API = "https://api-shoulei-ssl.xunlei.com/oracle/subtitle"
MCP_AUTH_TOKEN = os.environ.get("MCP_AUTH_TOKEN", "")

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

QUARK_HEADERS_BASE = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) quark-cloud-drive/3.14.2 Chrome/112.0.5615.165 "
        "Electron/24.1.3.8 Safari/537.36 Channel/pckk_other_ch"
    ),
    "Referer": "https://pan.quark.cn/",
    "Origin": "https://pan.quark.cn",
    "Accept": "application/json, text/plain, */*",
}

# Maps Quark /媒体库/<category> directly to Emby's fine-grained local STRM folders
QUARK_CATEGORY_TO_LOCAL: Dict[str, str] = {
    "华语电影": "movies/华语电影",
    "外语电影": "movies/外语电影",
    "动画电影": "movies/动画电影",
    "国产剧": "tv/国产剧",
    "国产剧集": "tv/国产剧",
    "欧美剧": "tv/欧美剧",
    "欧美剧集": "tv/欧美剧",
    "亚洲剧": "tv/亚洲剧",
    "日韩亚洲剧": "tv/亚洲剧",
    "国漫": "tv/国漫",
    "国产动漫": "tv/国漫",
    "日番": "tv/日番",
    "动漫剧集": "tv/日番",
    "其他动画": "tv/其他动画",
    "纪录片": "tv/纪录片",
    "记录纪实": "tv/纪录片",
    "综艺": "tv/综艺",
    "综艺节目": "tv/综艺",
    "儿童": "tv/儿童",
    "儿童剧集": "tv/儿童",
}

# Canonical Quark folder name for each category alias
QUARK_CANONICAL_CATEGORY: Dict[str, str] = {
    "华语电影": "华语电影",
    "外语电影": "外语电影",
    "动画电影": "动画电影",
    "国产剧": "国产剧",
    "国产剧集": "国产剧",
    "欧美剧": "欧美剧",
    "欧美剧集": "欧美剧",
    "亚洲剧": "亚洲剧",
    "日韩亚洲剧": "亚洲剧",
    "国漫": "国漫",
    "国产动漫": "国漫",
    "日番": "日番",
    "动漫剧集": "日番",
    "其他动画": "其他动画",
    "纪录片": "纪录片",
    "记录纪实": "纪录片",
    "综艺": "综艺",
    "综艺节目": "综艺",
    "儿童": "儿童",
    "儿童剧集": "儿童",
}

VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".ts", ".m2ts", ".flv", ".wmv", ".webm", ".rmvb", ".iso", ".m4v"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z"}
SKIP_SAVE_EXTS = {".rar", ".zip", ".7z", ".txt", ".url", ".html", ".htm", ".apk", ".exe", ".png", ".jpg", ".jpeg", ".gif"}

ALL_CLOUD_TYPES = [
    "115",
    "magnet",
    "ed2k",
    "quark",
    "baidu",
    "aliyun",
    "123",
    "tianyi",
    "uc",
    "mobile",
    "xunlei",
    "pikpak",
]
DEFAULT_MULTI_TYPES = ["115", "magnet", "ed2k", "quark"]
AUTO_IMPORT_TYPES = {"115", "magnet", "ed2k", "quark"}

JUNK_KEYWORDS = (
    "枪版",
    "抢先",
    "预告",
    "解说",
    "删减",
    "花絮",
    "片段",
    "试看",
    "小说",
    "电子书",
    "有声书",
    "听书",
    "漫画",
    "绘本",
    "壁纸",
    "教程",
    "网课",
    "课件",
    "源码",
    "软件",
    "游戏",
    "原声带",
    "TC",
    "TS",
    "CAM",
    "HDCAM",
    "HDTS",
    "HC",
    "EPUB",
    "PDF",
    "TXT",
    "MOBI",
    "AZW3",
    "MP3",
    "OST",
)
MEGA_COLLECTION_RE = re.compile(r"(?<!\d)\d{2,4}\s*部")
NON_FIRST_PART_RE = re.compile(r"(?i)(?:\.part0*(?:[2-9]|\d{2,})\.rar|\.r\d{2}|\.z\d{2}|\.7z\.(?:0*(?:[2-9]|\d{2,})))$")
HD_MARKERS = ("4K", "2160P", "1080P", "WEB-DL", "WEBDL", "BLURAY", "BDRIP", "REMUX", "HDR", "高码", "蓝光")
ARCHIVE_MARKERS = ("压缩包", "解压", "RAR", "ZIP", "7Z", "分卷")
EXTRA_HEAVY_MARKERS = ("特典", "特典映像", "BDMV", "原盘", "MENU", "扫图", "+SP", "SP+")
PACK_MARKERS = ("全集", "合集", "全季", "打包", "01-", "1-", "S01-", "001-")
NON_FEATURE_RE = re.compile(
    r"(?i)(?:^|[/\\\[\(._\-\s])"
    r"(?:PV|CM|NCOP|NCED|MENU|TRAILER|SAMPLE|PREVIEW|TOKUTEN|FEATURETTE|MAKING|CREDITLESS|BONUS|EXTRAS?|SCANS|CDs|SP\d*)"
    r"(?:[/\\\]\)._\-\s\d]|$)"
    r"|(?:特典|预告|花絮|菜单|片头|片尾|广告|宣传片|试看|扫图)"
)
HEX40_RE = re.compile(r"\b([a-fA-F0-9]{40})\b")
YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
NORM_RE = re.compile(r"[\s\-_.:：·,，。!！?？()（）\[\]【】《》'\"/\\]+")
QUARK_URL_RE = re.compile(r"pan\.quark\.cn/s/([A-Za-z0-9]+)")


def _load_json(path: Path, default: Any) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to load %s: %s", path, exc)
    return default


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _read_quark_cookie() -> str:
    env_cookie = os.environ.get("QUARK_COOKIE", "").strip()
    if env_cookie:
        return env_cookie
    try:
        if QUARK_COOKIE_FILE.exists():
            return QUARK_COOKIE_FILE.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except Exception:
        pass
    return ""


def _format_size(num_bytes: int) -> str:
    if num_bytes <= 0:
        return ""
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.2f} {unit}" if unit in ("GB", "TB") else f"{val:.0f} {unit}"
        val /= 1024.0
    return ""


def _norm_text(text: str) -> str:
    return NORM_RE.sub("", text or "").lower()


def is_non_feature_media(name_or_path: str) -> bool:
    """Detect trailers, PVs, CMs, Blu-ray menus, NCOP/NCED, scans, and bonus extras."""
    if not name_or_path:
        return False
    parts = [p for p in re.split(r"[/\\]+", str(name_or_path)) if p]
    return any(bool(NON_FEATURE_RE.search(p)) for p in parts)


async def send_telegram_alert(text: str) -> bool:
    """Send a short alert to Telegram when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are configured."""
    if not (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID and text.strip()):
        return False
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                json={
                    "chat_id": TELEGRAM_CHAT_ID,
                    "text": text.strip()[:3800],
                    "disable_web_page_preview": True,
                },
            )
            return resp.status_code == 200
    except Exception as exc:
        logger.debug("Telegram alert skipped/failed: %s", exc)
        return False


def _item_key(cloud_type: str, url: str) -> str:
    if cloud_type == "magnet":
        m = HEX40_RE.search(url)
        if m:
            return f"magnet:{m.group(1).lower()}"
    if cloud_type == "quark":
        m = QUARK_URL_RE.search(url)
        if m:
            return f"quark:{m.group(1)}"
    return f"{cloud_type}:{url.strip()}"


def parse_quark_share_url(share_url: str, passcode: str = "") -> Tuple[str, str]:
    """Extract (pwd_id, passcode) from a Quark share URL."""
    m = QUARK_URL_RE.search(share_url or "")
    if not m:
        raise ValueError(f"无效的夸克分享链接：{share_url}")
    pwd_id = m.group(1)
    code = (passcode or "").strip()
    if not code:
        parsed = urlparse(share_url)
        qs = parse_qs(parsed.query)
        for key in ("pwd", "password", "code"):
            if qs.get(key):
                code = qs[key][0].strip()
                break
    return pwd_id, code


def resolve_quark_category(category: str, media_type: str = "电影") -> Tuple[str, str]:
    """Return (canonical_quark_folder, relative_local_strm_dir)."""
    c = (category or "").strip()
    if c in QUARK_CANONICAL_CATEGORY:
        canon = QUARK_CANONICAL_CATEGORY[c]
        return canon, QUARK_CATEGORY_TO_LOCAL[canon]
    if media_type == "电视剧":
        return "国产剧", "tv/国产剧"
    return "外语电影", "movies/外语电影"


CN_COUNTRY_CODES = {"CN", "HK", "TW", "CHN", "HKG", "TWN", "中国", "中国大陆", "中国香港", "中国台湾"}
JP_COUNTRY_CODES = {"JP", "JPN", "日本"}
ASIAN_COUNTRY_CODES = {"JP", "KR", "TH", "SG", "MY", "VN", "PH", "ID", "IN", "JPN", "KOR", "THA", "SGP", "日本", "韩国", "泰国", "新加坡"}
WESTERN_COUNTRY_CODES = {"US", "GB", "UK", "CA", "AU", "NZ", "FR", "DE", "ES", "IT", "SE", "NO", "DK", "NL", "BE", "IE", "CH", "AT", "PL", "RU", "BR", "MX", "USA", "GBR"}
QUARK_WRAPPER_DIR_RE = re.compile(
    r"(?i)^(?:"
    r"(?:国语|日语|粤语|英语|原声|中字|双语|简繁|高清|蓝光|未删减|纯净|高码|修复)(?:版|配音)?|"
    r"(?:4K|2160P|1080P|720P|HDR\d*|DV|SDR|HEVC|H\.?265|H\.?264|60FPS|WEB-?DL|BDRIP|REMUX|HQ|高码率|杜比视界)(?:[\s._\-]*(?:4K|2160P|1080P|HDR\d*|DV|SDR|60FPS|高码率|杜比视界|HEVC|10BIT|AAC|国语|中字))*|"
    r"[\[【][^\]】]{1,32}[\]】].*"
    r")$"
)


def _extract_meta_signals(sub: Dict[str, Any], media_info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Extract country, language, genre, and original title signals from MP subscription + TMDB media_info."""
    countries: set[str] = set()
    langs: set[str] = set()
    genre_ids: set[int] = set()
    genre_names: set[str] = set()
    orig_titles: List[str] = []

    for src in (sub or {}, media_info or {}):
        if not isinstance(src, dict):
            continue
        for k in ("origin_country", "production_countries", "countries", "country"):
            v = src.get(k)
            if isinstance(v, str) and v.strip():
                for part in re.split(r"[,，/\s]+", v.strip()):
                    if part:
                        countries.add(part.upper() if part.isascii() else part)
            elif isinstance(v, list):
                for item in v:
                    if isinstance(item, str) and item.strip():
                        countries.add(item.upper() if item.isascii() else item.strip())
                    elif isinstance(item, dict):
                        for ck in ("iso_3166_1", "name", "code"):
                            cv = str(item.get(ck) or "").strip()
                            if cv:
                                countries.add(cv.upper() if cv.isascii() else cv)
        ol = str(src.get("original_language") or src.get("language") or "").strip().lower()
        if ol:
            langs.add(ol)
        for gid in (src.get("genre_ids") or []):
            try:
                genre_ids.add(int(gid))
            except Exception:
                pass
        for g in (src.get("genres") or []):
            if isinstance(g, dict):
                if g.get("id") is not None:
                    try:
                        genre_ids.add(int(g["id"]))
                    except Exception:
                        pass
                gn = str(g.get("name") or "").strip()
                if gn:
                    genre_names.add(gn.lower())
            elif isinstance(g, str) and g.strip():
                genre_names.add(g.strip().lower())
        for tk in ("original_title", "original_name", "en_title"):
            tv = str(src.get(tk) or "").strip()
            if tv:
                orig_titles.append(tv)

    return {
        "countries": countries,
        "langs": langs,
        "genre_ids": genre_ids,
        "genre_names": genre_names,
        "orig_titles": orig_titles,
    }


def infer_category_from_mp_sub(sub: Dict[str, Any], media_info: Optional[Dict[str, Any]] = None) -> str:
    """Infer accurate Quark /媒体库/<category> folder using TMDB metadata instead of Chinese display name."""
    mtype = str(sub.get("type") or (media_info or {}).get("type") or "电影").strip()
    name = str(sub.get("name") or (media_info or {}).get("title") or "")
    desc = str(sub.get("description") or (media_info or {}).get("overview") or "")
    sig = _extract_meta_signals(sub, media_info)
    countries = sig["countries"]
    langs = sig["langs"]
    genre_ids = sig["genre_ids"]
    genre_names = sig["genre_names"]
    orig_titles = sig["orig_titles"]

    is_anim = (
        16 in genre_ids
        or any(k in genre_names for k in ("动画", "animation", "anime"))
        or any(k in name for k in ("剧场版", "动画", "动漫", "国漫", "日番"))
        or any(k in desc for k in ("动漫", "动画", "新番", "国漫", "日番"))
    )
    is_doc = 99 in genre_ids or any(k in genre_names for k in ("纪录", "纪录片", "documentary"))
    is_variety = bool({10764, 10767} & genre_ids) or any(k in genre_names for k in ("真人秀", "脱口秀", "综艺", "reality", "talk"))
    is_kids = 10762 in genre_ids or any(k in genre_names for k in ("儿童", "kids"))

    is_cn = bool(countries & CN_COUNTRY_CODES) or bool(langs & {"zh", "cn", "zh-cn", "zh-tw", "zh-hk", "汉语普通话", "国语", "粤语"})
    is_jp = bool(countries & JP_COUNTRY_CODES) or ("ja" in langs) or ("日语" in langs)
    is_asian = is_jp or bool(countries & ASIAN_COUNTRY_CODES) or bool(langs & {"ko", "th", "vi", "hi", "韩语", "泰语"})
    is_western = bool(countries & WESTERN_COUNTRY_CODES) or bool(langs & {"en", "fr", "de", "es", "it", "pt", "ru", "sv", "no", "da", "nl", "pl", "英语", "法语", "德语", "西班牙语"})

    # Fallback original_title check ONLY when explicit country/language signals are absent
    if not (is_cn or is_asian or is_western) and orig_titles:
        ot = orig_titles[0]
        if re.search(r"[\u3040-\u30ff]", ot):
            is_jp = is_asian = True
        elif re.search(r"[\uac00-\ud7af]", ot):
            is_asian = True
        elif re.search(r"[A-Za-z]{3,}", ot) and not re.search(r"[\u4e00-\u9fff]", ot):
            is_western = True
        elif re.search(r"[\u4e00-\u9fff]", ot):
            is_cn = True

    if mtype == "电影":
        if is_anim:
            return "动画电影"
        if is_cn and not is_western:
            return "华语电影"
        # Default movies to 外语电影 when origin is unknown (MoviePilot sub['name'] is always translated to Chinese!)
        return "外语电影"

    # TV / Anime
    if is_anim:
        if is_cn and not is_jp:
            return "国漫"
        if is_jp:
            return "日番"
        if is_western:
            return "其他动画"
        return "日番"
    if is_doc:
        return "纪录片"
    if is_variety:
        return "综艺"
    if is_kids:
        return "儿童"
    if is_cn and not is_western and not is_asian:
        return "国产剧"
    if is_asian:
        return "亚洲剧"
    if is_western:
        return "欧美剧"
    return "国产剧"


QUARK_TV_CATEGORIES = {"国产剧", "欧美剧", "亚洲剧", "国漫", "日番", "其他动画", "纪录片", "综艺", "儿童"}
CN_NUM_MAP = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
SEASON_DIR_RE = re.compile(
    r"(?i)^(?:第\s*0*(\d{1,2})\s*[季部]|第([一二三四五六七八九十]{1,2})[季部]|S(?:eason)?\s*0*(\d{1,2}))$"
)
SPECIAL_DIR_RE = re.compile(
    r"(?i)(?:特别篇|番外|剧场版|劇场版|缘起|三年之约|沙之澜歌|前传|后传|SP\d*|OVA|OAD|Specials?)"
)


def _cn_to_int(s: str) -> Optional[int]:
    if not s:
        return None
    if s in CN_NUM_MAP:
        return CN_NUM_MAP[s]
    if s.startswith("十") and len(s) == 2 and s[1] in CN_NUM_MAP:
        return 10 + CN_NUM_MAP[s[1]]
    return None


def clean_quark_show_name(raw: str) -> str:
    """Strip common Quark anti-ban prefixes and noisy pack suffixes from a top-level show folder."""
    s = (raw or "").strip()
    if not s:
        return s
    # Keep already-standard "片名 (YYYY)" folders untouched
    if re.search(r"\(\d{4}\)\s*$", s):
        return s
    # Strip single-letter anti-ban prefixes like "D 斗破苍穹..." or "W 完美世界..."
    s = re.sub(r"^[A-Za-z][.\-_ ]+(?=[\u4e00-\u9fff])", "", s).strip()
    # Strip bracketed tags and common pack suffixes
    s = re.sub(r"[【\[][^】\]]*[】\]]", " ", s)
    s = re.sub(
        r"(?i)[\s._\-]*(?:\d+\s*[-~至到]\s*\d+\s*季|\+?特别篇|\+?剧场版|\+?OVA|全集|合集|4K|2160P|1080P|HDR\d*|WEB-DL|高码|国漫|更新至.*|更至.*).*$",
        "",
        s,
    ).strip(" ._-+")
    return s or raw.strip()


QUARK_JUNK_EXTS = {".doc", ".docx", ".txt", ".jpg", ".jpeg", ".png", ".gif", ".url", ".html", ".htm", ".md", ".pdf", ".epub"}
QUARK_JUNK_WORDS = ("必看", "防失联", "公众号", "加群", "资源合集", "资源文档", "二维码", "免费领", "易和谐")
QUARK_SEASON_PREFIX_RE = re.compile(
    r"(?i)(?:第\s*0*(\d{1,2})\s*[季部]|第([一二三四五六七八九十]{1,2})[季部]|(?<![A-Z0-9])S0*(\d{1,2})(?![A-Z0-9E]))"
)


def is_quark_junk_ad(filename: str) -> bool:
    """Detect ad/promo/novel files commonly bundled inside Quark shares."""
    s = (filename or "").strip()
    if not s:
        return False
    ext = Path(s).suffix.lower()
    if ext in QUARK_JUNK_EXTS:
        return True
    return any(w in s for w in QUARK_JUNK_WORDS)


def classify_quark_season_name(dir_name: str) -> Optional[str]:
    """Map Chinese/prefixed season folder names like '恶搞之家：第24季' or '第01季' to 'Season N'."""
    s = (dir_name or "").strip()
    if not s or re.fullmatch(r"Season\s+\d{1,2}", s):
        return None
    # Skip multi-season ranges like 'S01 ~ S02' or '1-4季'
    if re.search(r"(?i)(?:S0?\d\s*[-~～]\s*S?0?\d|\d+\s*[-~～至到]\s*\d+\s*季)", s):
        return None
    m = QUARK_SEASON_PREFIX_RE.search(s)
    if not m:
        return None
    num = int(m.group(1)) if m.group(1) else (_cn_to_int(m.group(2)) if m.group(2) else int(m.group(3)))
    if num and 1 <= num <= 99:
        return f"Season {num}"
    return None


def _validate_quark_media_path(raw_path: str, allow_category_root: bool = True) -> Tuple[str, List[str]]:
    """Enforce that AI Quark file operations stay strictly inside /媒体库/."""
    parts = [p for p in str(raw_path or "").replace("\\", "/").strip("/").split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise ValueError("无效的夸克路径")
    if parts[0] != "媒体库":
        raise ValueError("安全限制：仅允许操作 /媒体库/ 目录下的影视文件")
    if not allow_category_root and len(parts) < 3:
        raise ValueError("安全限制：禁止直接删除或重命名 /媒体库 或顶级分类目录")
    return "/" + "/".join(parts), parts


def normalize_quark_strm_rel_parts(rel_parts: List[str], is_tv_category: bool) -> List[str]:
    """Normalize Quark relative path segments into clean Emby-friendly Show/Season N/file.strm."""
    if not rel_parts:
        return rel_parts
    if not is_tv_category or len(rel_parts) == 1:
        return rel_parts

    show_dir = clean_quark_show_name(rel_parts[0])
    filename = rel_parts[-1]
    mid_dirs = rel_parts[1:-1]

    if not mid_dirs:
        return [show_dir, filename]

    season_folder = ""
    special_label = ""
    for seg in mid_dirs:
        seg_s = seg.strip()
        m = SEASON_DIR_RE.match(seg_s)
        if m:
            num = int(m.group(1)) if m.group(1) else (_cn_to_int(m.group(2)) if m.group(2) else int(m.group(3)))
            if num and num > 0:
                season_folder = f"Season {num}"
                continue
        if SPECIAL_DIR_RE.search(seg_s):
            season_folder = "Season 0"
            special_label = seg_s
            continue

    if season_folder == "Season 0" and special_label:
        # Prefix generic filenames like "01.mp4" so multiple specials don't collide in Season 0
        stem = Path(filename).stem
        ext = Path(filename).suffix
        if special_label not in stem:
            filename = f"{special_label} - {stem}{ext}"
        return [show_dir, "Season 0", filename]

    if season_folder:
        return [show_dir, season_folder, filename]

    # Flatten quality/audio/subgroup wrapper folders (e.g. 国语版 / HDR.60fps / 4K / [ANi]...) into Season 1
    # so Emby never mis-scrapes the wrapper folder as an independent TV series.
    if mid_dirs and all(QUARK_WRAPPER_DIR_RE.match(seg.strip()) for seg in mid_dirs):
        return [show_dir, "Season 1", filename]

    return [show_dir] + mid_dirs + [filename]


def build_openlist_strm_url(openlist_file_path: str, sign: str = "") -> str:
    """Build public HTTPS OpenList direct 302 URL (works with gpYule/Infuse/VidHub/Emby Web)."""
    clean = "/" + openlist_file_path.lstrip("/")
    encoded = quote(clean, safe="/")
    base_url = OPENLIST_PUBLIC_URL or OPENLIST_URL
    url = f"{base_url}/d{encoded}"
    if sign:
        return f"{url}?sign={quote(sign, safe=':')}"
    return url


def score_pansou_item(
    item: Dict[str, Any],
    cloud_type: str = "115",
    keyword: str = "",
    quality: str = "",
    year: str = "",
    only_complete: bool = False,
    exclude_archives: bool = False,
) -> Optional[int]:
    """Filter obvious junk/off-topic items and rank PanSou items of any cloud/protocol type."""
    note = str(item.get("note") or "")
    url = str(item.get("url") or "").strip()
    if not url:
        return None
    if cloud_type == "115" and ("115.com" not in url and "115cdn.com" not in url):
        return None
    if cloud_type == "magnet" and not url.lower().startswith("magnet:"):
        return None
    if cloud_type == "ed2k" and not url.lower().startswith("ed2k://"):
        return None
    if cloud_type == "quark" and "pan.quark.cn" not in url:
        return None

    upper = note.upper()
    for bad in JUNK_KEYWORDS:
        if bad.isascii():
            if re.search(rf"(?<![A-Z0-9]){re.escape(bad)}(?![A-Z0-9])", upper):
                return None
        elif bad in note:
            return None

    has_archive = any(k in upper or k in note for k in ARCHIVE_MARKERS)
    if exclude_archives and has_archive:
        return None

    q_filter = (quality or "").strip().lower()
    if q_filter == "4k" and ("4K" not in upper and "2160P" not in upper):
        return None
    if q_filter == "1080p" and not any(k in upper for k in ("1080P", "4K", "2160P")):
        return None

    y_filter = str(year or "").strip()
    if y_filter.isdigit() and len(y_filter) == 4:
        target_y = int(y_filter)
        found_years = [int(y) for y in YEAR_RE.findall(note)]
        if found_years and not any(abs(y - target_y) <= 1 for y in found_years):
            return None

    if only_complete and not any(k in note or k in upper for k in PACK_MARKERS + ("完结", "全")):
        return None

    score = 0
    if keyword.strip():
        norm_kw = _norm_text(keyword)
        norm_note = _norm_text(note)
        if norm_kw and norm_kw in norm_note:
            score += 25
        else:
            tokens = [t for t in re.split(r"[\s/·\-_]+", keyword.strip()) if len(_norm_text(t)) >= 2]
            if tokens:
                hits = sum(1 for t in tokens if _norm_text(t) in norm_note)
                if hits == 0:
                    return None
                score += int(15 * hits / len(tokens))
            elif norm_kw and len(norm_kw) >= 2:
                return None

    if MEGA_COLLECTION_RE.search(note):
        score -= 45
    if "4K" in upper or "2160P" in upper:
        score += 40
    elif "1080P" in upper:
        score += 22
    if any(k in upper for k in ("WEB-DL", "WEBDL", "BLURAY", "BDRIP", "REMUX", "高码")):
        score += 15
    if any(k in note for k in ("内封", "简繁", "中字", "双语", "特效", "官中", "国语")):
        score += 15
    if any(k in note for k in ("全集", "合集", "更至", "全", "年番")):
        score += 10
    if has_archive:
        score -= 35
    if any(k in upper or k in note for k in EXTRA_HEAVY_MARKERS):
        score -= 25
    if re.search(r"(?<![A-Z])DV(?![A-Z])", upper) and "HDR" not in upper:
        score -= 20

    dt = str(item.get("datetime") or "")
    if dt[:4].isdigit():
        y_dt = int(dt[:4])
        score += max(0, (y_dt - 2022) * 4)
    return score


def rank_pansou_results(
    items: List[Dict[str, Any]],
    limit: int = 8,
    cloud_type: str = "115",
    keyword: str = "",
    quality: str = "",
    year: str = "",
    only_complete: bool = False,
    exclude_archives: bool = False,
) -> List[Dict[str, Any]]:
    scored: List[Tuple[int, str, Dict[str, Any]]] = []
    seen_keys = set()
    for item in items:
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        k = _item_key(cloud_type, url)
        if k in seen_keys:
            continue
        score = score_pansou_item(
            item,
            cloud_type=cloud_type,
            keyword=keyword,
            quality=quality,
            year=year,
            only_complete=only_complete,
            exclude_archives=exclude_archives,
        )
        if score is None:
            continue
        seen_keys.add(k)
        scored.append((score, str(item.get("datetime") or ""), item))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    if cloud_type == "115":
        action_hint = "transfer_115_share（秒存115，0离线配额）"
    elif cloud_type in ("magnet", "ed2k"):
        action_hint = "submit_115_offline（115离线下载入库Emby）"
    elif cloud_type == "quark":
        action_hint = "transfer_quark_share（秒存夸克SVIP并自动生成STRM入库Emby）"
    else:
        action_hint = "需用户自行打开转存"

    out = []
    for idx, (score, dt, item) in enumerate(scored[: max(1, min(limit, 20))], start=1):
        title_str = str(item.get("note") or "").strip()
        upper_title = title_str.upper()
        has_archive = any(k in upper_title or k in title_str for k in ARCHIVE_MARKERS)
        entry: Dict[str, Any] = {
            "rank": idx,
            "cloud_type": cloud_type,
            "auto_import": cloud_type in AUTO_IMPORT_TYPES,
            "action_hint": action_hint,
            "score": score,
            "title": title_str,
            "url": str(item.get("url") or "").strip(),
            "password": str(item.get("password") or "").strip(),
            "source": str(item.get("source") or "").strip(),
            "datetime": dt,
        }
        if has_archive:
            entry["warning"] = "疑似含压缩包(RAR/ZIP/7Z)，需云解压后Emby才可播放"
        out.append(entry)
    return out


DISC_IMAGE_EXPLICIT_RE = re.compile(
    r"(?i)(?:BDMV|BDISO|DVDISO|VIDEO_TS|蓝光原盘|UHD原盘|DIY原盘|中字原盘|原盘|"
    r"(?<![A-Z0-9])ISO(?![A-Z0-9])|COMPLETE[\s._-]*(?:UHD[\s._-]*)?BLU-?RAY|FULL[\s._-]*BLU-?RAY)"
)
RAW_BLURAY_RE = re.compile(r"(?i)(?:UHD[\s._-]*)?BLU-?RAY")
SINGLE_FILE_ENCODE_RE = re.compile(
    r"(?i)(?:REMUX|BDRIP|BRRIP|WEB-?DL|WEBRIP|X264|X265|H\.?264|H\.?265|AV1|\.(?:MKV|MP4)(?:\b|$))"
)
PACK_RANGE_RE = re.compile(
    r"(?i)(?:[\[\(【\s._-](?:EP?|第)?0*(\d{1,3})\s*[-~～至到]\s*(?:EP?|第)?0*(\d{1,3})\s*(?:[\]\)】集话話回]|TV|全|$))"
)
SINGLE_EP_PATTERNS = [
    re.compile(r"(?i)S\d{1,2}E0*(\d{1,4})(?!\s*[-~～]\s*E?\d)"),
    re.compile(r"第\s*0*(\d{1,4})\s*[集话話回](?!\s*[-~～至到])"),
    re.compile(r"(?i)(?<![A-Za-z0-9])EP?\s*0*(\d{1,4})(?![A-Za-z0-9\-~～])"),
    re.compile(r"[\[\(【]\s*0*(\d{1,4})(?:v\d)?\s*(?:集|话|話)?\s*[\]\)】]"),
    re.compile(r"\s[-–—]\s*0*(\d{1,4})(?:v\d)?(?=\s*[\[\(【.]|\s+(?:1080|2160|720|WEB|BD|HEVC|AVC|CHS|CHT|GB|BIG5|MP4|MKV)|$)"),
]
NON_GROUP_TAG_RE = re.compile(
    r"(?i)^(?:4K|2160P|1080P|720P|BDRIP|BDREMUX|REMUX|WEB-?DL|WEBRIP|HEVC|AVC|MKV|MP4|CHS|CHT|GB|BIG5|10BIT|8BIT|HDR\d*|DV|新番|国漫|日番|动画|剧场版)$"
)
PREFERRED_SUBGROUPS = (
    "lolihouse",
    "nekomoe",
    "喵萌奶茶屋",
    "sakurato",
    "桜都",
    "ani",
    "北宇治",
    "澄空",
    "诸神",
    "雪飘",
    "漫猫",
    "千夏",
    "幻樱",
    "lilith-raws",
    "dbd-raws",
    "tsdm",
    "霜庭云花",
    "sweetsub",
    "悠哈璃羽",
    "极影字幕社",
)


def is_disc_image_release(name_or_title: str) -> bool:
    """Detect raw BDMV/ISO/UHD Blu-ray disc folder releases unsuitable for STRM+302 playback."""
    s = str(name_or_title or "").strip()
    if not s:
        return False
    if DISC_IMAGE_EXPLICIT_RE.search(s):
        return True
    if RAW_BLURAY_RE.search(s) and not SINGLE_FILE_ENCODE_RE.search(s):
        return True
    return False


def is_season_pack(title: str) -> bool:
    """Return True if title represents a full-season or multi-episode pack rather than a single episode."""
    s = str(title or "").strip()
    if not s:
        return False
    upper = s.upper()
    if any(m in upper or m in s for m in PACK_MARKERS):
        return True
    if re.search(r"(?i)全\s*\d+\s*[集话話季]|S0?\d\s*[-~]\s*S0?\d|COMPLETE|BATCH|COLLECTION", s):
        return True
    for m in PACK_RANGE_RE.finditer(s):
        start_n, end_n = int(m.group(1)), int(m.group(2))
        if 1 <= start_n < end_n <= 500 and (end_n - start_n) >= 2:
            # Avoid misclassifying years like 2024-2026 or bitrates
            if start_n < 1900 and end_n < 1900:
                return True
    if re.search(r"(?i)(?<![A-Z0-9])S0?\d{1,2}(?![A-Z0-9E])", s) and re.search(
        r"(?i)(?:BDRIP|WEB-?DL|WEBRIP|REMUX)", s
    ):
        if extract_episode_number(s, check_pack=False) is None:
            return True
    return False


def extract_episode_number(title: str, check_pack: bool = True) -> Optional[int]:
    """Extract a single episode number from a torrent/RSS title; returns None for season packs."""
    s = str(title or "").strip()
    if not s:
        return None
    if check_pack and is_season_pack(s):
        return None
    for pat in SINGLE_EP_PATTERNS:
        for m in pat.finditer(s):
            num = int(m.group(1))
            if num <= 0 or num > 2500:
                continue
            if num in (480, 720, 1080, 2160) or (1950 <= num <= 2099):
                continue
            return num
    return None


def extract_release_group(title: str) -> str:
    """Extract normalized fansub/release group name for consistent multi-episode batching."""
    s = str(title or "").strip()
    if not s:
        return "__ungrouped__"
    pos = 0
    while pos < len(s):
        m = re.match(r"^\s*[\[\(【]([^\]\)】]{1,40})[\]\)】]", s[pos:])
        if not m:
            break
        tag = m.group(1).strip()
        pos += m.end()
        if tag and not NON_GROUP_TAG_RE.match(tag) and not tag.isdigit():
            return re.sub(r"\s+", " ", tag).lower()
    m_tail = re.search(r"-([A-Za-z0-9_]{2,24})(?:\.(?:mkv|mp4))?$", s)
    if m_tail:
        return m_tail.group(1).lower()
    return "__ungrouped__"


def select_tv_candidates(
    candidates: List[Dict[str, Any]],
    known_episodes: Optional[set[int]] = None,
    preferred_group: str = "",
    max_batch: int = 24,
) -> Tuple[str, List[Dict[str, Any]], str]:
    """Choose season pack first; otherwise pick one best subgroup and batch all missing episodes E01..latest."""
    known = set(known_episodes or ())
    clean = [
        c
        for c in candidates
        if not is_non_feature_media(str(c.get("title") or ""))
        and not is_disc_image_release(f"{c.get('tag', '')} {c.get('title', '')}")
    ]
    if not clean:
        return "none", [], ""

    packs = [c for c in clean if is_season_pack(str(c.get("title") or ""))]
    if packs:
        return "pack", packs[:3], ""

    by_group: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for c in clean:
        title = str(c.get("title") or "")
        ep = extract_episode_number(title)
        if ep is None or ep in known:
            continue
        grp = extract_release_group(title)
        ep_map = by_group.setdefault(grp, {})
        prev = ep_map.get(ep)
        c_score = int(c.get("score") or 0)
        if any(k in title for k in ("简日", "简中", "简繁", "CHS", "JPSC", "双语", "中字")):
            c_score += 12
        if "1080" in title or "2160" in title or "4K" in title.upper():
            c_score += 8
        if ".mkv" in title.lower() or "[mkv]" in title.lower():
            c_score += 3
        if prev is None or c_score > int(prev.get("_rank_score", -9999)):
            ep_map[ep] = {**c, "episode_num": ep, "_rank_score": c_score}

    if by_group:
        pref_norm = (preferred_group or "").strip().lower()

        def _group_rank(item: Tuple[str, Dict[int, Dict[str, Any]]]) -> Tuple[int, int, float]:
            grp, ep_map = item
            bonus = 0
            if pref_norm and grp == pref_norm:
                bonus += 40
            if any(pg in grp for pg in PREFERRED_SUBGROUPS):
                bonus += 20
            if grp == "__ungrouped__":
                bonus -= 15
            avg_score = sum(int(v.get("_rank_score") or 0) for v in ep_map.values()) / max(1, len(ep_map))
            return (len(ep_map) * 15 + bonus, len(ep_map), avg_score)

        best_group, best_ep_map = max(by_group.items(), key=_group_rank)
        # Guard against polluting Emby with 1-episode mid-series orphans (e.g. E22 / E370 / E1340)
        # when we have no prior episodes and no season pack exists yet.
        if not known and best_ep_map and min(best_ep_map.keys()) > 3:
            return "none", [], ""
        ordered = [
            {k: v for k, v in best_ep_map[ep].items() if k != "_rank_score"}
            for ep in sorted(best_ep_map.keys())[: max(1, max_batch)]
        ]
        return "batch_episodes", ordered, best_group

    return "single", clean[:3], ""


def matches_subscription_candidate(
    candidate: Dict[str, Any],
    sub_name: str,
    sub_year: str = "",
    media_type: str = "电影",
    season: Optional[int] = None,
    require_hd: bool = True,
) -> bool:
    """Strict title, year, disc-image, and quality check for automatic subscription fulfillment."""
    title = str(candidate.get("title") or "")
    tag = str(candidate.get("tag") or "")
    if is_non_feature_media(title) or is_disc_image_release(f"{tag} {title}"):
        return False
    norm_title = _norm_text(title)
    norm_name = _norm_text(sub_name)
    if not norm_name or norm_name not in norm_title:
        return False

    upper = title.upper()
    if require_hd and not any(m in upper or m in title for m in HD_MARKERS):
        return False

    if sub_year and str(sub_year).isdigit():
        target_y = int(sub_year)
        found_years = [int(y) for y in YEAR_RE.findall(title)]
        if found_years and not any(abs(y - target_y) <= 1 for y in found_years):
            return False

    if media_type == "电视剧" and season and int(season) > 1:
        s_num = int(season)
        season_markers = (f"S0{s_num}", f"S{s_num}", f"第{s_num}季", f"第0{s_num}季")
        has_any_season = bool(re.search(r"S0?\d|第[一二三四五六七八九十0-9]+季", upper))
        has_pack = any(k in title for k in ("全季", "合集", "S01-", "1-", "全集"))
        if has_any_season and not has_pack and not any(m in upper or m in title for m in season_markers):
            return False

    return True


def parse_mikan_rss(xml_text: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    root = ET.fromstring(xml_text)
    for elem in root.findall("./channel/item"):
        title = (elem.findtext("title") or "").strip()
        link = (elem.findtext("link") or "").strip()
        guid = (elem.findtext("guid") or "").strip()
        enclosure = elem.find("enclosure")
        torrent_url = enclosure.attrib.get("url", "").strip() if enclosure is not None else ""
        size_bytes = 0
        if enclosure is not None and str(enclosure.attrib.get("length", "")).isdigit():
            size_bytes = int(enclosure.attrib["length"])

        pub_date = ""
        for child in elem:
            if child.tag.endswith("torrent"):
                for sub in child:
                    if sub.tag.endswith("pubDate") and sub.text:
                        pub_date = sub.text.strip()
                    elif sub.tag.endswith("contentLength") and sub.text and sub.text.strip().isdigit():
                        size_bytes = int(sub.text.strip())

        info_hash = ""
        for candidate in (link, torrent_url, guid):
            m = HEX40_RE.search(candidate)
            if m:
                info_hash = m.group(1).lower()
                break

        if info_hash:
            magnet = f"magnet:?xt=urn:btih:{info_hash}&dn={quote(title)}"
            uid = info_hash
        elif torrent_url:
            magnet = torrent_url
            uid = torrent_url
        else:
            continue

        items.append(
            {
                "uid": uid,
                "title": title,
                "size": _format_size(size_bytes),
                "pub_date": pub_date,
                "magnet": magnet,
                "page": link,
            }
        )
    return items


async def fetch_mikan_rss(path_and_query: str) -> Tuple[str, str]:
    last_err: Optional[Exception] = None
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(12.0, connect=6.0),
        follow_redirects=True,
        headers=BROWSER_HEADERS,
    ) as client:
        for base in MIKAN_BASE_URLS:
            url = f"{base}{path_and_query}"
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                if "<rss" in resp.text[:500] or "<channel" in resp.text[:500]:
                    return url, resp.text
                last_err = RuntimeError(f"非 RSS 响应 ({url}): {resp.text[:120]}")
            except Exception as exc:
                last_err = exc
                logger.warning("Mikan RSS fetch failed (%s): %s", url, exc)
    raise RuntimeError(f"蜜柑计划 RSS 请求失败：{last_err}")


def parse_public_bt_rss(xml_text: str, source_name: str) -> List[Dict[str, Any]]:
    """Parse DMHY / Nyaa RSS feeds into clean magnet items suitable for 115 offline."""
    items: List[Dict[str, Any]] = []
    root = ET.fromstring(xml_text)
    for elem in root.findall("./channel/item"):
        title = (elem.findtext("title") or "").strip()
        if not title:
            continue
        link = (elem.findtext("link") or "").strip()
        pub_date = (elem.findtext("pubDate") or "").strip()
        enclosure = elem.find("enclosure")
        enc_url = enclosure.attrib.get("url", "").strip() if enclosure is not None else ""
        size_str = ""
        if enclosure is not None and str(enclosure.attrib.get("length", "")).isdigit():
            size_str = _format_size(int(enclosure.attrib["length"]))

        info_hash = ""
        seeders = 0
        for child in elem:
            tag_low = child.tag.lower()
            txt = (child.text or "").strip()
            if tag_low.endswith("infohash") and txt:
                info_hash = txt.lower()
            elif tag_low.endswith("size") and txt and not size_str:
                size_str = txt
            elif tag_low.endswith("seeders") and txt.isdigit():
                seeders = int(txt)

        magnet = ""
        if enc_url.lower().startswith("magnet:"):
            magnet = enc_url
        if not info_hash:
            for cand in (magnet, enc_url, link):
                m = HEX40_RE.search(cand)
                if m:
                    info_hash = m.group(1).lower()
                    break
        if not magnet:
            if info_hash:
                magnet = f"magnet:?xt=urn:btih:{info_hash}&dn={quote(title)}"
            elif enc_url:
                magnet = enc_url
            else:
                continue

        items.append(
            {
                "source": source_name,
                "uid": info_hash or magnet,
                "title": title,
                "size": size_str,
                "seeders": seeders,
                "pub_date": pub_date,
                "magnet": magnet,
                "page": link,
                "action_hint": "submit_115_offline（公开BT无压缩包无考核，可直接115离线）",
            }
        )
    return items


async def search_public_bt_sources(
    keyword: str, source: str = "all", filter_text: str = "", limit: int = 10
) -> Dict[str, Any]:
    """Query DMHY and/or Nyaa public RSS feeds concurrently."""
    kw = keyword.strip()
    if not kw:
        raise ValueError("keyword 不能为空")
    src = (source or "all").strip().lower()
    targets: List[Tuple[str, str]] = []
    if src in ("all", "dmhy"):
        targets.append(("dmhy", f"https://share.dmhy.org/topics/rss/rss.xml?keyword={quote(kw)}"))
    if src in ("all", "nyaa"):
        targets.append(("nyaa", f"https://nyaa.si/?page=rss&q={quote(kw)}&c=0_0&f=0"))
    if not targets:
        targets = [
            ("dmhy", f"https://share.dmhy.org/topics/rss/rss.xml?keyword={quote(kw)}"),
            ("nyaa", f"https://nyaa.si/?page=rss&q={quote(kw)}&c=0_0&f=0"),
        ]

    async def _fetch_one(name: str, url: str) -> Tuple[str, List[Dict[str, Any]], str]:
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(12.0, connect=6.0), follow_redirects=True, headers=BROWSER_HEADERS
            ) as client:
                r = await client.get(url)
                r.raise_for_status()
                if "<rss" not in r.text[:600] and "<channel" not in r.text[:600]:
                    return name, [], "返回非 RSS 内容"
                return name, parse_public_bt_rss(r.text, name), ""
        except Exception as exc:
            return name, [], str(exc)

    fetched = await asyncio.gather(*(_fetch_one(n, u) for n, u in targets))
    merged: List[Dict[str, Any]] = []
    errors: Dict[str, str] = {}
    seen_uids: set[str] = set()
    for name, rows, err in fetched:
        if err:
            errors[name] = err
        for row in rows:
            if row["uid"] in seen_uids:
                continue
            if filter_text and not _matches_filters(row["title"], filter_text, ""):
                continue
            if is_non_feature_media(row["title"]):
                continue
            seen_uids.add(row["uid"])
            merged.append(row)

    merged.sort(key=lambda r: (int(r.get("seeders") or 0), str(r.get("pub_date") or "")), reverse=True)
    return {
        "keyword": kw,
        "source": src,
        "total_matched": len(merged),
        "results": merged[: max(1, min(limit, 60))],
        "errors": errors,
    }


class JyhuiClient:
    """Client for jyhui.net (极影会) with WordPress AJAX login, session persistence, caching, and polite rate limiting."""

    CARD_RE = re.compile(
        r'<div\s+class="movie-card">\s*<a\s+href="(https?://[^"]+)"[^>]*>.*?'
        r'(?:<div\s+class="movie-rating">([^<]*)</div>)?.*?'
        r'<h3\s+class="movie-title">([^<]+)</h3>',
        re.S,
    )
    MAGNET_ITEM_RE = re.compile(
        r'<li\s+class="magnet-item">(.*?)</li>',
        re.S,
    )
    MAGNET_TYPE_RE = re.compile(r'<span\s+class="magnet-type">([^<]*)</span>', re.S)
    MAGNET_LINK_RE = re.compile(
        r'<a\s+href="(magnet:\?[^"]+)"[^>]*class="magnet-title"[^>]*>(.*?)</a>',
        re.S,
    )
    MAGNET_SIZE_RE = re.compile(r'<span\s+class="magnet-size">([^<]*)</span>', re.S)
    DETAIL_YEAR_RE = re.compile(r'年份.*?(\b(?:19|20)\d{2}\b)', re.S)

    def __init__(self) -> None:
        self._cookies: List[Tuple[str, str, str, str]] = []
        self._login_ts: float = 0.0
        self._last_req_ts: float = 0.0
        self._lock = asyncio.Lock()
        self._cache: Dict[str, Tuple[float, Any]] = {}

    @classmethod
    def parse_search_html(cls, html_text: str, keyword: str = "") -> List[Dict[str, Any]]:
        cards: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for m in cls.CARD_RE.finditer(html_text or ""):
            url = html_lib.unescape(m.group(1)).strip()
            rating_raw = html_lib.unescape(m.group(2) or "").strip()
            title = html_lib.unescape(m.group(3) or "").strip()
            if not url or url in seen or not title:
                continue
            seen.add(url)
            try:
                rating = float(rating_raw)
            except ValueError:
                rating = 0.0
            cards.append({"title": title, "url": url, "rating": rating})

        if keyword.strip():
            norm_kw = _norm_text(keyword)

            def _rank(c: Dict[str, Any]) -> Tuple[int, int, float]:
                nt = _norm_text(c["title"])
                exact = 2 if (norm_kw and nt == norm_kw) else (1 if (norm_kw and norm_kw in nt) else 0)
                return (exact, -abs(len(nt) - len(norm_kw)), float(c.get("rating") or 0.0))

            cards.sort(key=_rank, reverse=True)
        return cards

    @classmethod
    def parse_detail_html(cls, html_text: str, page_url: str = "", card_title: str = "") -> Dict[str, Any]:
        year = ""
        ym = cls.DETAIL_YEAR_RE.search(html_text[:25000] if html_text else "")
        if ym:
            year = ym.group(1)
        items: List[Dict[str, Any]] = []
        seen_hashes: set[str] = set()
        for m in cls.MAGNET_ITEM_RE.finditer(html_text or ""):
            block = m.group(1)
            lm = cls.MAGNET_LINK_RE.search(block)
            if not lm:
                continue
            magnet = html_lib.unescape(lm.group(1)).strip()
            title = re.sub(r"<[^>]+>", "", html_lib.unescape(lm.group(2))).strip()
            hm = HEX40_RE.search(magnet)
            hkey = hm.group(1).lower() if hm else magnet
            if hkey in seen_hashes:
                continue
            seen_hashes.add(hkey)
            tm = cls.MAGNET_TYPE_RE.search(block)
            sm = cls.MAGNET_SIZE_RE.search(block)
            tag = html_lib.unescape(tm.group(1)).strip() if tm else ""
            size = html_lib.unescape(sm.group(1)).strip() if sm else ""

            upper = f"{tag} {title}".upper()
            score = 0
            if "4K" in upper or "2160P" in upper:
                score += 45
            elif "1080P" in upper:
                score += 25
            if any(k in upper for k in ("WEB-DL", "WEBDL", "REMUX", "BLURAY", "BDRIP", "HQ", "高码")):
                score += 15
            if any(k in title for k in ("中字", "简繁", "国语", "特效", "双语", "官中")):
                score += 15
            if any(k in title for k in ("全集", "全", "合集")):
                score += 10
            if re.search(r"(?<![A-Z])DV(?![A-Z])", upper) and "HDR" not in upper:
                score -= 18
            is_disc = is_disc_image_release(f"{tag} {title}")
            if is_disc:
                score -= 60

            entry_item: Dict[str, Any] = {
                "cloud_type": "jyhui",
                "source": "jyhui",
                "card_title": card_title,
                "year": year,
                "tag": tag,
                "title": title,
                "size": size,
                "url": magnet,
                "magnet": magnet,
                "page": page_url,
                "score": score,
                "action_hint": "submit_115_offline（极影会高码纯净磁力，直接115离线秒离）",
            }
            if is_disc:
                entry_item["warning"] = "疑似蓝光原盘/BDMV/ISO，不适合 115 STRM 302 播放，请优先选 Remux/WEB-DL/BDRip"
            items.append(entry_item)
        items.sort(key=lambda x: int(x.get("score") or 0), reverse=True)
        return {"title": card_title, "year": year, "url": page_url, "magnets": items}

    async def _polite_wait(self) -> None:
        gap = time.time() - self._last_req_ts
        if gap < 1.0:
            await asyncio.sleep(1.0 - gap)
        self._last_req_ts = time.time()

    async def _login(self, client: httpx.AsyncClient) -> None:
        if not (JYHUI_USERNAME and JYHUI_PASSWORD):
            raise RuntimeError("未配置 JYHUI_USERNAME / JYHUI_PASSWORD")
        await self._polite_wait()
        resp = await client.post(
            f"{JYHUI_URL}/wp-admin/admin-ajax.php",
            data={"username": JYHUI_USERNAME, "password": JYHUI_PASSWORD, "action": "ajax_login_action"},
            headers={**BROWSER_HEADERS, "Referer": f"{JYHUI_URL}/login-gate/", "X-Requested-With": "XMLHttpRequest"},
        )
        resp.raise_for_status()
        body = resp.json()
        if not body.get("success"):
            raise RuntimeError(f"极影会登录失败：{body.get('data') or body}")
        # WordPress sets duplicate cookie names on different paths (/wp-admin vs /wp-content/plugins);
        # avoid dict(client.cookies) which raises httpx.CookieConflict.
        self._cookies = [
            (c.name, c.value, c.domain or "", c.path or "/")
            for c in client.cookies.jar
            if c.name and c.value is not None
        ]
        self._login_ts = time.time()

    async def _get_html(self, client: httpx.AsyncClient, url: str) -> str:
        if not self._cookies or (time.time() - self._login_ts) > 6 * 3600:
            await self._login(client)
        else:
            for cname, cval, cdom, cpath in self._cookies:
                client.cookies.set(cname, cval, domain=cdom, path=cpath)
        await self._polite_wait()
        resp = await client.get(url, headers={**BROWSER_HEADERS, "Referer": f"{JYHUI_URL}/"}, follow_redirects=True)
        if "login-gate" in str(resp.url):
            await self._login(client)
            await self._polite_wait()
            resp = await client.get(url, headers={**BROWSER_HEADERS, "Referer": f"{JYHUI_URL}/"}, follow_redirects=True)
        resp.raise_for_status()
        if "login-gate" in str(resp.url):
            raise RuntimeError("极影会登录态失效，请检查账号密码")
        return resp.text

    async def search(
        self, keyword: str, quality: str = "", year: str = "", max_pages: int = 2, limit: int = 10
    ) -> Dict[str, Any]:
        kw = keyword.strip()
        if not kw:
            raise ValueError("keyword 不能为空")
        cache_key = f"{kw}|{quality.lower()}|{year}|{max_pages}"
        now = time.time()
        cached = self._cache.get(cache_key)
        if cached and now < cached[0]:
            out = dict(cached[1])
            out["results"] = out["results"][: max(1, min(limit, 20))]
            return out

        async with self._lock:
            now = time.time()
            cached = self._cache.get(cache_key)
            if cached and now < cached[0]:
                out = dict(cached[1])
                out["results"] = out["results"][: max(1, min(limit, 20))]
                return out

            async with httpx.AsyncClient(timeout=httpx.Timeout(18.0, connect=6.0)) as client:
                search_html = await self._get_html(client, f"{JYHUI_URL}/?s={quote(kw)}")
                cards = self.parse_search_html(search_html, keyword=kw)
                all_magnets: List[Dict[str, Any]] = []
                matched_pages: List[Dict[str, Any]] = []
                q_flt = (quality or "").strip().lower()
                y_flt = str(year or "").strip()

                for card in cards[: max(1, min(max_pages, 4))]:
                    detail_html = await self._get_html(client, card["url"])
                    parsed = self.parse_detail_html(detail_html, page_url=card["url"], card_title=card["title"])
                    if y_flt.isdigit() and parsed["year"] and abs(int(parsed["year"]) - int(y_flt)) > 1:
                        continue
                    matched_pages.append(
                        {"title": parsed["title"], "year": parsed["year"], "rating": card["rating"], "url": card["url"]}
                    )
                    for m in parsed["magnets"]:
                        upper = f"{m['tag']} {m['title']}".upper()
                        if q_flt == "4k" and ("4K" not in upper and "2160P" not in upper):
                            continue
                        if q_flt == "1080p" and not any(k in upper for k in ("1080P", "4K", "2160P")):
                            continue
                        all_magnets.append(m)

            all_magnets.sort(key=lambda x: int(x.get("score") or 0), reverse=True)
            result = {
                "keyword": kw,
                "matched_pages": matched_pages,
                "total_magnets": len(all_magnets),
                "results": all_magnets[: max(1, min(limit, 20))],
            }
            if len(self._cache) >= 64:
                self._cache.clear()
            self._cache[cache_key] = (time.time() + 600, {**result, "results": all_magnets[:20]})
            return result


class PanSouClient:
    def __init__(self) -> None:
        self._token: str = ""
        self._token_ts: float = 0.0

    async def _login(self, client: httpx.AsyncClient) -> str:
        if not PANSOU_USERNAME or not PANSOU_PASSWORD:
            raise RuntimeError("未配置 PANSOU_USERNAME / PANSOU_PASSWORD")
        resp = await client.post(
            f"{PANSOU_URL}/api/auth/login",
            json={"username": PANSOU_USERNAME, "password": PANSOU_PASSWORD},
        )
        resp.raise_for_status()
        data = resp.json()
        token = data.get("token") or (data.get("data") or {}).get("token") or ""
        if not token:
            raise RuntimeError(f"PanSou 登录未返回 token: {data}")
        self._token = token
        self._token_ts = time.time()
        return token

    async def search_types(
        self,
        keyword: str,
        cloud_types: Optional[List[str]] = None,
        limit_per_type: int = 6,
        quality: str = "",
        year: str = "",
        only_complete: bool = False,
        exclude_archives: bool = False,
    ) -> Dict[str, List[Dict[str, Any]]]:
        types = [t.strip().lower() for t in (cloud_types or DEFAULT_MULTI_TYPES) if t.strip()]
        if not types:
            types = list(DEFAULT_MULTI_TYPES)
        async with httpx.AsyncClient(timeout=22.0) as client:
            if not self._token or (time.time() - self._token_ts) > 12 * 3600:
                await self._login(client)
            payload = {"kw": keyword, "cloud_types": types}
            resp = await client.post(
                f"{PANSOU_URL}/api/search",
                headers={"Authorization": f"Bearer {self._token}"},
                json=payload,
            )
            if resp.status_code == 401:
                await self._login(client)
                resp = await client.post(
                    f"{PANSOU_URL}/api/search",
                    headers={"Authorization": f"Bearer {self._token}"},
                    json=payload,
                )
            resp.raise_for_status()
            body = resp.json()
            merged = (body.get("data") or {}).get("merged_by_type") or {}
            out: Dict[str, List[Dict[str, Any]]] = {}
            for t in types:
                raw_items = merged.get(t) or []
                out[t] = rank_pansou_results(
                    raw_items,
                    limit=limit_per_type,
                    cloud_type=t,
                    keyword=keyword,
                    quality=quality,
                    year=year,
                    only_complete=only_complete,
                    exclude_archives=exclude_archives,
                )
            return out


def format_115_offline_status(status: Any) -> str:
    """Translate 115 offline numeric status into clear Chinese text."""
    try:
        code = int(status)
    except (TypeError, ValueError):
        return str(status or "未知")
    return {
        2: "已完成",
        1: "下载中",
        0: "排队中",
        -1: "离线失败（死种或版权拦截）",
    }.get(code, f"未知({code})")


def parse_episode_spec(spec: str) -> set[int]:
    """Parse episode range specs like '146-161', '201-209,211-219', '1~12 15' into a set of episode ints."""
    raw = (spec or "").strip()
    if not raw:
        return set()
    out: set[int] = set()
    tokens = [t.strip() for t in re.split(r"[,，;；\s]+", raw) if t.strip()]
    for tok in tokens:
        clean = re.sub(r"(?i)^(?:EP|E|第)|[集话話回]$", "", tok).strip()
        m_range = re.fullmatch(r"0*(\d{1,4})\s*(?:-|~|～|到|至)\s*(?:(?i:EP|E|第))?0*(\d{1,4})", clean)
        if m_range:
            a, b = int(m_range.group(1)), int(m_range.group(2))
            if a > b:
                a, b = b, a
            if 1 <= a <= 3000 and (b - a) <= 1000:
                out.update(range(a, b + 1))
            continue
        m_single = re.fullmatch(r"0*(\d{1,4})", clean)
        if m_single:
            n = int(m_single.group(1))
            if 1 <= n <= 3000:
                out.add(n)
    return out


def format_episode_ranges(nums: Any) -> List[str]:
    """Format an iterable of episode integers into compact human-readable ranges like ['1-145', '162-194']."""
    sorted_nums = sorted({int(x) for x in nums if isinstance(x, int) and x > 0})
    if not sorted_nums:
        return []
    out: List[str] = []
    start = prev = sorted_nums[0]
    for n in sorted_nums[1:]:
        if n == prev + 1:
            prev = n
        else:
            out.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = n
    out.append(f"{start}-{prev}" if start != prev else str(start))
    return out


def extract_episode_numbers_from_filename(name: str, allow_range: bool = False) -> set[int]:
    """Extract episode integer(s) covered by a video, archive, or folder name."""
    raw = (name or "").strip()
    if not raw:
        return set()
    ext = Path(raw).suffix.lower()
    stem = Path(raw).stem.strip() if ext in (VIDEO_EXTS | ARCHIVE_EXTS) else raw
    if not stem:
        return set()

    # 1. Range patterns (primarily for archive packs like 201-211.zip or subdirs like 01-138 / E146-E161)
    if allow_range or ext in ARCHIVE_EXTS:
        cleaned_r = QUALITY_STRIP_RE.sub(" ", stem)
        m_rng = re.search(
            r"(?i)(?:第|EP?|Episode)?\s*0*(\d{1,4})\s*(?:-|~|～|到|至)\s*(?:EP?|Episode)?\s*0*(\d{1,4})(?:\s*[集话話回])?",
            cleaned_r,
        )
        if m_rng:
            a, b = int(m_rng.group(1)), int(m_rng.group(2))
            if 1 <= a < b <= 2500 and (b - a) <= 500 and not (1950 <= a <= 2035 and 1950 <= b <= 2035):
                return set(range(a, b + 1))

    # 2. Explicit SxxExxx marker
    m_se = re.search(r"(?i)(?<![A-Z0-9])S0*\d{1,2}\s*[._ -]*E0*(\d{1,4})(?![A-Z0-9])", stem)
    if m_se:
        n = int(m_se.group(1))
        return {n} if 1 <= n <= 2500 else set()

    # 3. Explicit Chinese/English episode marker
    m_ep = re.search(r"第\s*0*(\d{1,4})\s*[集话話回]", stem)
    if not m_ep:
        m_ep = re.search(r"(?i)(?<![A-Z])(?:EP|Episode|E)0*(\d{1,4})(?![A-Z0-9])", stem)
    if m_ep:
        n = int(m_ep.group(1))
        return {n} if 1 <= n <= 2500 else set()

    # 4. Naked / quality-tagged episode number (e.g. '146 4K.mp4', '169_4K-.mp4', 'LS S02 4K 01.mp4', '172.mkv')
    cleaned = QUALITY_STRIP_RE.sub(" ", stem)
    cleaned = re.sub(r"(?i)(?<![A-Z0-9])S0*\d{1,2}(?![A-Z0-9])", " ", cleaned)
    cleaned = re.sub(r"[\[\(（【][^\]\)）】]{0,30}[\]\)）】]", " ", cleaned)
    nums = [int(n) for n in re.findall(r"(?<!\d)(\d{1,4})(?!\d)", cleaned)]
    nums = [n for n in nums if 1 <= n <= 2500 and not (1950 <= n <= 2035)]
    if len(nums) == 1:
        return {nums[0]}
    if len(nums) > 1:
        tail_m = re.search(r"(\d{1,4})\s*[-_.\s]*$", cleaned)
        if tail_m:
            cand = int(tail_m.group(1))
            if 1 <= cand <= 2500 and not (1950 <= cand <= 2035):
                return {cand}
    return set()


ALLOWED_115_ROOTS = ("待整理", "媒体库")
QUALITY_STRIP_RE = re.compile(
    r"(?i)(?:(?<![A-Z0-9])(?:2160p|1080p|720p|480p|4K|8K|60fps|120fps|10bit|8bit|HDR10\+?|HDR|SDR|DV|DoVi|"
    r"WEB-?DL|WEBRip|BluRay|BDRip|Remux|HEVC|AVC|H\.?265|H\.?264|x265|x264|AAC|DDP\d?\.?\d?|DTS(?:-HD)?|Atmos|FLAC|v\d)(?![A-Z0-9]))"
)


def _validate_115_path(raw_path: str, allow_root: bool = True) -> Tuple[str, List[str]]:
    """Validate that a 115 path stays strictly inside /待整理 or /媒体库."""
    raw = (raw_path or DEFAULT_SAVE_PATH).strip().replace("\\", "/")
    parts = [p for p in raw.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise ValueError(f"非法的 115 路径：{raw_path}")
    if parts[0] not in ALLOWED_115_ROOTS:
        raise ValueError(f"安全限制：仅允许访问 /待整理 或 /媒体库 目录（收到：{raw_path}）")
    if not allow_root and len(parts) < 2:
        raise ValueError(f"安全限制：请指定子目录或具体文件路径（收到：{raw_path}）")
    return "/" + "/".join(parts), parts


def build_standard_episode_filename(
    filename: str,
    show_name: str,
    season_num: int = 1,
    pad_width: int = 2,
) -> Optional[str]:
    """Build Emby-safe '<show> - SxxExxx[ - 4K].<ext>' filename for ambiguous episode names.

    Returns None when the file is not a video, already has a clean SxxExx tag, or no confident
    episode number can be extracted.
    """
    fname = (filename or "").strip()
    ext = Path(fname).suffix.lower()
    if ext not in VIDEO_EXTS:
        return None
    stem = Path(fname).stem.strip()
    if not stem:
        return None
    # Already has an explicit standard SxxExx tag (e.g. S01E170 / S02E05)
    if re.search(r"(?i)(?<![A-Z0-9])S0*\d{1,2}\s*[._ -]*E0*\d{1,4}(?![A-Z0-9])", stem):
        return None
    if is_non_feature_media(fname):
        return None

    ep: Optional[int] = None
    # 1. Explicit Chinese or EP marker: 第169集 / 第01话 / EP140 / E140
    m = re.search(r"第\s*0*(\d{1,4})\s*[集话話回]", stem)
    if not m:
        m = re.search(r"(?i)(?<![A-Z])(?:EP|Episode|E)0*(\d{1,4})(?![A-Z0-9])", stem)
    if m:
        ep = int(m.group(1))
    else:
        # 2. Strip quality & standalone season tags (fixes 'LS S02 4K 01', '169_4K-', '140 4K', '172')
        cleaned = QUALITY_STRIP_RE.sub(" ", stem)
        cleaned = re.sub(r"(?i)(?<![A-Z0-9])S0*\d{1,2}(?![A-Z0-9])", " ", cleaned)
        cleaned = re.sub(r"[\[\(（【][^\]\)）】]{0,30}[\]\)）】]", " ", cleaned)
        nums = [int(n) for n in re.findall(r"(?<!\d)(\d{1,4})(?!\d)", cleaned)]
        # Filter out obvious 4-digit release years
        nums = [n for n in nums if 1 <= n <= 2000 and not (1950 <= n <= 2035)]
        if len(nums) == 1:
            ep = nums[0]
        elif len(nums) > 1:
            # Prefer trailing episode number when preceding numbers are part of show prefix
            tail_m = re.search(r"(\d{1,4})\s*[-_.\s]*$", cleaned)
            if tail_m:
                cand = int(tail_m.group(1))
                if 1 <= cand <= 2000 and not (1950 <= cand <= 2035):
                    ep = cand

    if ep is None or ep <= 0:
        return None

    clean_show = re.sub(r"\s*\(\d{4}\)\s*$", "", (show_name or "").strip())
    clean_show = re.sub(r'[\\/:*?"<>|]+', " ", clean_show).strip() or "Episode"
    width = max(int(pad_width or 2), 3 if ep >= 100 else 2)
    ep_str = f"{ep:0{width}d}"
    s_num = max(0, int(season_num if season_num is not None else 1))
    upper = stem.upper()
    qtag = " - 4K" if ("4K" in upper or "2160P" in upper) else ""
    new_name = f"{clean_show} - S{s_num:02d}E{ep_str}{qtag}{ext}"
    return None if new_name == fname else new_name


class MoviePilotClient:
    def __init__(self) -> None:
        self._bearer: str = ""
        self._bearer_ts: float = 0.0
        self._storage_id_115: str = ""
        self._storage_id_ts: float = 0.0

    async def _login_bearer(self, client: httpx.AsyncClient) -> str:
        if not MP_USERNAME or not MP_PASSWORD:
            raise RuntimeError("未配置 MP_USERNAME / MP_PASSWORD，无法调用需要登录态的接口")
        resp = await client.post(
            f"{MP_URL}/api/v1/login/access-token",
            data={"username": MP_USERNAME, "password": MP_PASSWORD},
        )
        resp.raise_for_status()
        data = resp.json()
        token = data.get("access_token") or ""
        if not token:
            raise RuntimeError(f"MoviePilot 登录未返回 access_token: {data}")
        self._bearer = token
        self._bearer_ts = time.time()
        return token

    async def _bearer_request(
        self,
        method: str,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        timeout: float = 25.0,
    ) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if not self._bearer or (time.time() - self._bearer_ts) > 6 * 3600:
                await self._login_bearer(client)
            resp = await client.request(
                method,
                f"{MP_URL}{path}",
                headers={"Authorization": f"Bearer {self._bearer}"},
                params=params,
                json=json_body,
            )
            if resp.status_code in (401, 403):
                await self._login_bearer(client)
                resp = await client.request(
                    method,
                    f"{MP_URL}{path}",
                    headers={"Authorization": f"Bearer {self._bearer}"},
                    params=params,
                    json=json_body,
                )
            resp.raise_for_status()
            return resp.json()

    async def list_subscribes(self) -> List[Dict[str, Any]]:
        if not MP_API_TOKEN:
            raise RuntimeError("未配置 MP_API_TOKEN，无法读取 MoviePilot 订阅列表")
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                f"{MP_URL}/api/v1/subscribe/",
                headers={"X-API-KEY": MP_API_TOKEN},
            )
            resp.raise_for_status()
            body = resp.json()
            if isinstance(body, list):
                return body
            data = body.get("data")
            return data if isinstance(data, list) else []

    async def get_ranking(self, name: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Fetch a MoviePilot v3 recommendation/ranking list."""
        if not MP_API_TOKEN:
            raise RuntimeError("未配置 MP_API_TOKEN，无法读取榜单")
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{MP_URL}/api/v1/recommend/{name}",
                headers={"X-API-KEY": MP_API_TOKEN},
                params=params or {},
            )
            resp.raise_for_status()
            body = resp.json()
        if isinstance(body, list):
            return body
        data = body.get("data") if isinstance(body, dict) else None
        return data if isinstance(data, list) else []

    async def search_media(self, title: str, media_type: str = "", year: str = "") -> Optional[Dict[str, Any]]:
        """Search MoviePilot media metadata (TMDB/Douban) to resolve exact ID and release_date."""
        kw = (title or "").strip()
        if not kw or not (MP_API_TOKEN or (MP_USERNAME and MP_PASSWORD)):
            return None
        params: Dict[str, Any] = {"title": kw, "page": 1, "count": 5}
        try:
            if MP_API_TOKEN:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.get(
                        f"{MP_URL}/api/v1/media/search",
                        headers={"X-API-KEY": MP_API_TOKEN},
                        params=params,
                    )
                    resp.raise_for_status()
                    body = resp.json()
            else:
                body = await self._bearer_request("GET", "/api/v1/media/search", params=params, timeout=15.0)
        except Exception:
            return None
        rows = body if isinstance(body, list) else ((body.get("data") if isinstance(body, dict) else None) or [])
        if not isinstance(rows, list) or not rows:
            return None

        want_type = _normalize_rank_media_type(media_type) if media_type else ""
        want_norm = _norm_text(_strip_ranking_season_suffix(kw))
        best: Optional[Dict[str, Any]] = None
        best_score = -1
        for row in rows:
            if not isinstance(row, dict):
                continue
            rtitle = str(row.get("title") or row.get("name") or "").strip()
            if not rtitle:
                continue
            rtype = _normalize_rank_media_type(row.get("type") or row.get("media_type"))
            if want_type and rtype != want_type:
                continue
            ryear = str(row.get("year") or "").strip()
            if year and year.isdigit() and ryear and ryear.isdigit() and abs(int(ryear) - int(year)) > 1:
                continue
            rnorm = _norm_text(_strip_ranking_season_suffix(rtitle))
            sc = 0
            if want_norm and rnorm == want_norm:
                sc += 50
            elif want_norm and (want_norm in rnorm or rnorm in want_norm):
                sc += 25
            else:
                continue
            if year and ryear == year:
                sc += 15
            if row.get("tmdb_id"):
                sc += 10
            if row.get("release_date"):
                sc += 5
            if sc > best_score:
                best_score = sc
                best = row
        return best

    async def get_media_detail(self, sub: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Resolve TMDB media metadata (origin_country, original_language, genres, original_title) for a subscription."""
        if not (MP_API_TOKEN or (MP_USERNAME and MP_PASSWORD)):
            return None
        tmdbid = sub.get("tmdbid")
        mtype = str(sub.get("type") or "电影").strip()
        name = str(sub.get("name") or "").strip()
        year = str(sub.get("year") or "").strip()
        if tmdbid:
            try:
                params = {"type_name": mtype, "title": name, "year": year}
                if MP_API_TOKEN:
                    async with httpx.AsyncClient(timeout=12.0) as client:
                        resp = await client.get(
                            f"{MP_URL}/api/v1/media/tmdb:{tmdbid}",
                            headers={"X-API-KEY": MP_API_TOKEN},
                            params=params,
                        )
                        if resp.status_code == 200:
                            body = resp.json()
                            if isinstance(body, dict) and (body.get("origin_country") or body.get("genres") or body.get("original_language") or body.get("tmdb_id")):
                                return body
                else:
                    body = await self._bearer_request("GET", f"/api/v1/media/tmdb:{tmdbid}", params=params, timeout=12.0)
                    if isinstance(body, dict) and (body.get("origin_country") or body.get("genres") or body.get("original_language") or body.get("tmdb_id")):
                        return body
            except Exception:
                pass
        return await self.search_media(name, media_type=mtype, year=year)

    async def create_subscribe(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Create one MoviePilot subscription through the authenticated user API."""
        return await self._bearer_request("POST", "/api/v1/subscribe/", json_body=payload)

    async def transfer_115_share(self, share_url: str, pan_path: str = DEFAULT_SAVE_PATH) -> Dict[str, Any]:
        if not MP_API_TOKEN:
            raise RuntimeError("未配置 MP_API_TOKEN，请填写 MoviePilot 系统设置中的 API 令牌")
        async with httpx.AsyncClient(timeout=40.0) as client:
            params: Dict[str, str] = {"share_url": share_url, "apikey": MP_API_TOKEN}
            if pan_path:
                params["pan_path"] = pan_path
            resp = await client.get(
                f"{MP_URL}/api/v1/plugin/P115StrmHelper/add_transfer_share",
                params=params,
            )
            resp.raise_for_status()
            return resp.json()

    async def add_offline_tasks(self, links: List[str], save_path: str = DEFAULT_SAVE_PATH) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"links": links}
        if save_path:
            payload["path"] = save_path
        return await self._bearer_request(
            "POST", "/api/v1/plugin/P115StrmHelper/add_offline_task", json_body=payload
        )

    async def list_offline_tasks(self, limit: int = 10) -> Dict[str, Any]:
        res = await self._bearer_request(
            "POST", "/api/v1/plugin/P115StrmHelper/offline_tasks", json_body={"page": 1, "limit": limit}
        )
        data = res.get("data")
        tasks = data.get("tasks") if isinstance(data, dict) else data
        if isinstance(tasks, list):
            for t in tasks:
                if isinstance(t, dict) and "status" in t:
                    t["status_text"] = format_115_offline_status(t.get("status"))
        return res

    async def resolve_115_storage_id(self) -> str:
        """Resolve MoviePilot's configured 115 storage ID (e.g. P115Plus custom storage or u115)."""
        if self._storage_id_115 and (time.time() - self._storage_id_ts) < 1800:
            return self._storage_id_115
        if MP_API_TOKEN:
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.get(
                        f"{MP_URL}/api/v1/system/setting/Directories",
                        headers={"X-API-KEY": MP_API_TOKEN},
                    )
                    if resp.status_code == 200:
                        dirs = (resp.json().get("data") or {}).get("value") or []
                        if isinstance(dirs, list):
                            for d in dirs:
                                if not isinstance(d, dict):
                                    continue
                                dlp = str(d.get("download_path") or "").rstrip("/")
                                st = str(d.get("storage") or "").strip()
                                if st and (dlp == DEFAULT_SAVE_PATH.rstrip("/") or dlp == "/待整理"):
                                    self._storage_id_115 = st
                                    self._storage_id_ts = time.time()
                                    return st
                            for d in dirs:
                                if isinstance(d, dict) and str(d.get("storage") or "").startswith(("storage-", "u115")):
                                    self._storage_id_115 = str(d["storage"]).strip()
                                    self._storage_id_ts = time.time()
                                    return self._storage_id_115
            except Exception as exc:
                logger.warning("Resolve 115 storage ID failed, falling back to u115: %s", exc)
        self._storage_id_115 = "u115"
        self._storage_id_ts = time.time()
        return self._storage_id_115

    async def list_115_dir(
        self,
        path: str = DEFAULT_SAVE_PATH,
        storage: str = "",
        fileitem: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        if not MP_API_TOKEN:
            return []
        st = storage.strip() or (await self.resolve_115_storage_id())
        if fileitem:
            payload = dict(fileitem)
            if not payload.get("storage"):
                payload["storage"] = st
        else:
            norm_path = path.rstrip("/") + "/"
            payload = {"storage": st, "path": norm_path, "type": "dir"}
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                f"{MP_URL}/api/v1/storage/list",
                headers={"X-API-KEY": MP_API_TOKEN},
                json=payload,
            )
            resp.raise_for_status()
            body = resp.json()
            data = body.get("data")
            if isinstance(data, list):
                return data
            if st != "u115" and not fileitem:
                resp2 = await client.post(
                    f"{MP_URL}/api/v1/storage/list",
                    headers={"X-API-KEY": MP_API_TOKEN},
                    json={"storage": "u115", "path": payload["path"], "type": "dir"},
                )
                resp2.raise_for_status()
                d2 = resp2.json().get("data")
                return d2 if isinstance(d2, list) else []
            return []

    async def list_115_files_detailed(
        self,
        path: str = DEFAULT_SAVE_PATH,
        keyword: str = "",
        include_children: bool = False,
        limit: int = 50,
    ) -> Dict[str, Any]:
        """Safely list files/directories inside 115 /待整理 or /媒体库 via MoviePilot storage API."""
        clean_path, _ = _validate_115_path(path, allow_root=True)
        st = await self.resolve_115_storage_id()
        raw_items = await self.list_115_dir(clean_path, storage=st)
        kw_low = (keyword or "").strip().lower()
        filtered = [
            it
            for it in raw_items
            if isinstance(it, dict)
            and (not kw_low or kw_low in str(it.get("name") or "").lower() or kw_low in str(it.get("path") or "").lower())
        ]
        cap = max(1, min(int(limit or 50), 150))
        rows: List[Dict[str, Any]] = []
        peeked = 0
        for it in filtered[:cap]:
            is_dir = str(it.get("type") or "") == "dir"
            entry: Dict[str, Any] = {
                "type": "dir" if is_dir else "file",
                "name": str(it.get("name") or ""),
                "path": str(it.get("path") or ""),
                "size": "" if is_dir else _format_size(int(it.get("size") or 0)),
                "storage": str(it.get("storage") or st),
                "fileid": str(it.get("fileid") or ""),
            }
            if include_children and is_dir and peeked < 15:
                peeked += 1
                try:
                    sub = await self.list_115_dir(fileitem=it, storage=entry["storage"])
                    entry["child_count"] = len(sub)
                    entry["children"] = [
                        {
                            "type": str(c.get("type") or "file"),
                            "name": str(c.get("name") or ""),
                            "path": str(c.get("path") or ""),
                            "size": "" if str(c.get("type") or "") == "dir" else _format_size(int(c.get("size") or 0)),
                        }
                        for c in sub[:15]
                    ]
                except Exception as exc:
                    entry["children_error"] = str(exc)
            rows.append(entry)
        return {
            "storage": st,
            "path": clean_path,
            "keyword": keyword.strip(),
            "total_in_dir": len(raw_items),
            "matched": len(filtered),
            "returned": len(rows),
            "items": rows,
        }

    async def trigger_manual_transfer(self, path: str = DEFAULT_SAVE_PATH) -> Dict[str, Any]:
        return await self._bearer_request(
            "POST",
            "/api/v1/plugin/P115StrmHelper/manual_transfer",
            json_body={"path": path.rstrip("/") or DEFAULT_SAVE_PATH},
        )

    async def manual_transfer_115_fileitem(
        self,
        fileitem: Dict[str, Any],
        tmdbid: Optional[int] = None,
        type_name: str = "",
        season: Optional[int] = None,
        episode_detail: str = "",
        episode_offset: str = "",
        target_storage: str = "",
        target_path: str = "/媒体库",
        transfer_type: str = "move",
        preview: bool = False,
    ) -> Dict[str, Any]:
        """Call MoviePilot /api/v1/transfer/manual synchronously for one 115 FileItem."""
        st = target_storage.strip() or str(fileitem.get("storage") or "") or (await self.resolve_115_storage_id())
        payload: Dict[str, Any] = {
            "fileitem": fileitem,
            "transfer_type": transfer_type or "move",
            "target_storage": st,
            "target_path": target_path or "/媒体库",
            "scrape": False,
            "library_type_folder": True,
            "library_category_folder": True,
            "preview": bool(preview),
        }
        if tmdbid is not None and int(tmdbid) > 0:
            tid = int(tmdbid)
            payload["tmdbid"] = tid
            payload["media_source"] = "themoviedb"
            payload["media_id"] = str(tid)
        if type_name.strip():
            payload["type_name"] = type_name.strip()
        if season is not None and int(season) >= 0:
            payload["season"] = int(season)
        if episode_detail.strip():
            payload["episode_detail"] = episode_detail.strip()
        if episode_offset.strip():
            payload["episode_offset"] = episode_offset.strip()
        return await self._bearer_request(
            "POST",
            "/api/v1/transfer/manual",
            json_body=payload,
            params={"background": "false"},
            timeout=65.0,
        )

    async def organize_115_media(
        self,
        path: str = DEFAULT_SAVE_PATH,
        keyword: str = "",
        tmdbid: Optional[int] = None,
        type_name: str = "",
        season: Optional[int] = None,
        episode_detail: str = "",
        episode_offset: str = "",
        preview: bool = False,
        max_files: int = 20,
    ) -> Dict[str, Any]:
        """Organize 115 /待整理 items: full directory scan or precise TMDB/season manual transfer."""
        clean_path, parts = _validate_115_path(path or DEFAULT_SAVE_PATH, allow_root=True)
        kw = (keyword or "").strip()

        # Mode A: full /待整理 scan via P115StrmHelper when no specific target/keyword/tmdbid is given
        if len(parts) == 1 and parts[0] == "待整理" and not kw and not tmdbid:
            res = await self.trigger_manual_transfer(DEFAULT_SAVE_PATH)
            return {
                "mode": "directory_scan",
                "path": DEFAULT_SAVE_PATH,
                "triggered": True,
                "result": res,
            }

        st = await self.resolve_115_storage_id()
        cap = max(1, min(int(max_files or 20), 30))
        target_files: List[Dict[str, Any]] = []

        async def _collect_video_files(entry: Dict[str, Any], depth: int = 0) -> None:
            if len(target_files) >= cap:
                return
            ename = str(entry.get("name") or "")
            if str(entry.get("type") or "") == "file":
                ext = Path(ename).suffix.lower()
                if ext in VIDEO_EXTS and not is_non_feature_media(ename):
                    target_files.append(entry)
                return
            if depth >= 2 or is_disc_image_release(ename):
                return
            children = await self.list_115_dir(fileitem=entry, storage=st)
            for ch in children:
                if len(target_files) >= cap:
                    break
                await _collect_video_files(ch, depth=depth + 1)

        # Resolve target FileItem(s)
        if len(parts) == 1:
            root_items = await self.list_115_dir(clean_path, storage=st)
            kw_low = kw.lower()
            matched = [
                it
                for it in root_items
                if isinstance(it, dict)
                and (not kw_low or kw_low in str(it.get("name") or "").lower())
            ]
            for it in matched:
                if len(target_files) >= cap:
                    break
                await _collect_video_files(it, depth=0)
        else:
            parent_path = "/" + "/".join(parts[:-1])
            leaf = parts[-1]
            siblings = await self.list_115_dir(parent_path, storage=st)
            hit = next((it for it in siblings if str(it.get("name") or "") == leaf), None)
            if not hit:
                raise RuntimeError(f"115 路径不存在：{clean_path}")
            if kw and str(hit.get("type") or "") == "dir":
                children = await self.list_115_dir(fileitem=hit, storage=st)
                kw_low = kw.lower()
                for ch in children:
                    if len(target_files) >= cap:
                        break
                    if kw_low in str(ch.get("name") or "").lower():
                        await _collect_video_files(ch, depth=1)
            else:
                await _collect_video_files(hit, depth=0)

        if not target_files:
            return {
                "mode": "targeted_manual_transfer",
                "path": clean_path,
                "keyword": kw,
                "preview": bool(preview),
                "matched_files": 0,
                "succeeded": 0,
                "failed": 0,
                "results": [],
                "message": "未找到匹配的可整理视频文件（可能已被整理移动或仅含非视频文件）",
            }

        results: List[Dict[str, Any]] = []
        succeeded = 0
        failed = 0
        for fitem in target_files:
            try:
                res = await self.manual_transfer_115_fileitem(
                    fitem,
                    tmdbid=tmdbid,
                    type_name=type_name,
                    season=season,
                    episode_detail=episode_detail,
                    episode_offset=episode_offset,
                    target_storage=st,
                    preview=preview,
                )
                ok = bool(res.get("success"))
                data = res.get("data") or {}
                item_info = (data.get("items") or [{}])[0] if isinstance(data, dict) else {}
                if ok:
                    succeeded += 1
                else:
                    failed += 1
                results.append(
                    {
                        "source": str(fitem.get("path") or fitem.get("name") or ""),
                        "ok": ok,
                        "target": item_info.get("target"),
                        "title": item_info.get("title"),
                        "season": item_info.get("season"),
                        "episode": item_info.get("episode"),
                        "message": str(res.get("message") or item_info.get("message") or ""),
                    }
                )
            except Exception as exc:
                failed += 1
                results.append(
                    {
                        "source": str(fitem.get("path") or fitem.get("name") or ""),
                        "ok": False,
                        "message": str(exc),
                    }
                )
            await asyncio.sleep(0.3)

        emby_refreshed = False
        if not preview and succeeded > 0:
            try:
                emby_refreshed = await emby_client.refresh_library()
            except Exception:
                pass

        return {
            "mode": "targeted_manual_transfer",
            "path": clean_path,
            "keyword": kw,
            "preview": bool(preview),
            "tmdbid": tmdbid,
            "season": season,
            "matched_files": len(target_files),
            "succeeded": succeeded,
            "failed": failed,
            "emby_refreshed": emby_refreshed,
            "results": results,
        }

    async def search_transfer_history(self, title: str = "", count: int = 30, page: int = 1) -> List[Dict[str, Any]]:
        if not MP_API_TOKEN:
            return []
        params: Dict[str, Any] = {"page": max(1, int(page or 1)), "count": max(1, min(count, 100))}
        if title.strip():
            params["title"] = title.strip()
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                f"{MP_URL}/api/v1/history/transfer",
                headers={"X-API-KEY": MP_API_TOKEN},
                params=params,
            )
            resp.raise_for_status()
            body = resp.json()
            data = body.get("data") or {}
            items = data.get("list") if isinstance(data, dict) else data
            return items if isinstance(items, list) else []

    async def list_transfer_history_pages(self, pages: int = 5, count: int = 100) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        cap_pages = max(1, min(int(pages or 5), 10))
        page_size = max(1, min(int(count or 100), 100))
        for pg in range(1, cap_pages + 1):
            batch = await self.search_transfer_history(title="", count=page_size, page=pg)
            if not batch:
                break
            rows.extend(batch)
            if len(batch) < page_size:
                break
        return rows

    async def delete_115_pending_item(self, fileitem: Dict[str, Any], allowed_root: str = DEFAULT_SAVE_PATH) -> Dict[str, Any]:
        """Strictly delete a single file/directory ONLY inside 115 /待整理 (never /媒体库 or root)."""
        root = (allowed_root or DEFAULT_SAVE_PATH).strip().rstrip("/") or "/待整理"
        item_path = str(fileitem.get("path") or "").strip()
        norm_path = item_path.rstrip("/")
        if not norm_path.startswith(root + "/") or ".." in norm_path.split("/"):
            raise ValueError(f"安全拦截：拒绝删除非 {root}/ 子路径的条目 ({item_path})")
        return await self._bearer_request("POST", "/api/v1/storage/delete", json_body=fileitem, timeout=25.0)


class EmbyClient:
    async def refresh_library(self) -> bool:
        if not EMBY_API_KEY:
            return False
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(
                f"{EMBY_URL}/emby/Library/Refresh",
                headers={"X-Emby-Token": EMBY_API_KEY},
            )
            return r.status_code in (200, 204)

    async def search_items(self, keyword: str, limit: int = 25) -> List[Dict[str, Any]]:
        if not EMBY_API_KEY or not keyword.strip():
            return []
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{EMBY_URL}/emby/Items",
                headers={"X-Emby-Token": EMBY_API_KEY},
                params={
                    "SearchTerm": keyword.strip(),
                    "Recursive": "true",
                    "IncludeItemTypes": "Movie,Series,Episode",
                    "Fields": "Path,RunTimeTicks,MediaSources",
                    "Limit": max(1, min(limit, 50)),
                },
            )
            resp.raise_for_status()
            body = resp.json()
            items = body.get("Items")
            return items if isinstance(items, list) else []

    async def get_item(self, item_id: str) -> Optional[Dict[str, Any]]:
        if not EMBY_API_KEY or not item_id.strip():
            return None
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{EMBY_URL}/emby/Items",
                headers={"X-Emby-Token": EMBY_API_KEY},
                params={
                    "Ids": item_id.strip(),
                    "Fields": "OriginalTitle,ProductionYear,SeriesName,ParentIndexNumber,IndexNumber",
                },
            )
            resp.raise_for_status()
            items = (resp.json() or {}).get("Items") or []
            return items[0] if items else None

    async def list_library_items(self, limit: int = 5000) -> List[Dict[str, Any]]:
        """List movies/series already present in Emby (for ranking-sync dedupe)."""
        if not EMBY_API_KEY:
            return []
        items: List[Dict[str, Any]] = []
        page_size = 500
        start = 0
        async with httpx.AsyncClient(timeout=20.0) as client:
            while len(items) < limit:
                resp = await client.get(
                    f"{EMBY_URL}/emby/Items",
                    headers={"X-Emby-Token": EMBY_API_KEY},
                    params={
                        "Recursive": "true",
                        "IncludeItemTypes": "Movie,Series",
                        "Fields": "ProviderIds,ProductionYear",
                        "StartIndex": start,
                        "Limit": page_size,
                    },
                )
                resp.raise_for_status()
                batch = (resp.json() or {}).get("Items") or []
                if not isinstance(batch, list) or not batch:
                    break
                items.extend(batch)
                start += len(batch)
                if len(batch) < page_size:
                    break
        return items[:limit]


XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
DANMU_MAX_COMMENTS = max(500, int(os.environ.get("DANMU_MAX_COMMENTS", "3500")))


def ddp_comments_to_bili_xml(comments: List[Dict[str, Any]], max_comments: int = DANMU_MAX_COMMENTS) -> str:
    """Convert DanDanPlay JSON comments to standard Bilibili/emby-plugin-danmu XML (evenly sampled to avoid multi-MB transfers)."""
    parsed: List[Tuple[float, str, str, str]] = []
    for cm in comments:
        text = XML_CTRL_RE.sub("", str(cm.get("m") or "")).strip()
        if not text:
            continue
        p_raw = str(cm.get("p") or "")
        segs = [s.strip() for s in p_raw.split(",")]
        if len(segs) < 3:
            continue
        try:
            t_sec = float(segs[0])
            if t_sec < 0:
                continue
        except ValueError:
            continue
        mode = segs[1] if segs[1] in ("1", "4", "5") else "1"
        color = segs[2] if segs[2].isdigit() else "16777215"
        parsed.append((t_sec, mode, color, text))

    if max_comments > 0 and len(parsed) > max_comments:
        parsed.sort(key=lambda x: x[0])
        step = len(parsed) / float(max_comments)
        parsed = [parsed[int(i * step)] for i in range(max_comments)]

    parts = ['<?xml version="1.0" encoding="utf-8"?><i>']
    for t_sec, mode, color, text in parsed:
        parts.append(f'<d p="{t_sec:.2f},{mode},25,{color},0,0,0,0">{xml_escape(text)}</d>')
    parts.append("</i>")
    return "".join(parts)


class DanmuBridgeClient:
    """Bridges Emby /api/danmu/{itemId}/raw to self-hosted danmu-api (DanDanPlay v2)."""

    def __init__(self) -> None:
        # item_id -> (expires_at, xml_str_or_empty)
        self._cache: Dict[str, Tuple[float, str]] = {}
        self._inflight: Dict[str, asyncio.Lock] = {}

    def _api_base(self) -> str:
        base = DANMU_URL.rstrip("/")
        if DANMU_TOKEN and DANMU_TOKEN != "87654321":
            return f"{base}/{DANMU_TOKEN.strip('/')}"
        return base

    async def get_xml_for_emby_item(self, item_id: str) -> Optional[str]:
        clean_id = item_id.strip()
        if not clean_id or not DANMU_URL or not EMBY_API_KEY:
            return None
        now = time.time()
        cached = self._cache.get(clean_id)
        if cached and now < cached[0]:
            return cached[1] or None

        lock = self._inflight.setdefault(clean_id, asyncio.Lock())
        async with lock:
            now = time.time()
            cached = self._cache.get(clean_id)
            if cached and now < cached[0]:
                return cached[1] or None
            return await self._fetch_xml_uncached(clean_id)

    async def _fetch_xml_uncached(self, clean_id: str) -> Optional[str]:
        item = await emby_client.get_item(clean_id)
        if not item:
            return None

        itype = str(item.get("Type") or "")
        is_episode = itype.lower() == "episode"
        title = str(item.get("SeriesName") or item.get("Name") or "").strip() if is_episode else str(item.get("Name") or "").strip()
        year = item.get("ProductionYear")
        season = int(item.get("ParentIndexNumber") or 0)
        ep = int(item.get("IndexNumber") or 0)
        if not title:
            return None

        if is_episode:
            if season > 0 and ep > 0:
                match_name = f"{title} S{season:02d}E{ep:02d}.mp4"
            elif ep > 0:
                match_name = f"{title} E{ep:02d}.mp4"
            else:
                match_name = f"{title}.mp4"
        else:
            match_name = f"{title} ({year}).mp4" if year else f"{title}.mp4"

        base = self._api_base()
        episode_id: Optional[int] = None
        async with httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=5.0)) as client:
            # 1. Try POST /api/v2/match first (best cross-platform accuracy)
            try:
                m_resp = await client.post(
                    f"{base}/api/v2/match",
                    json={
                        "fileName": match_name,
                        "fileHash": "",
                        "fileSize": 0,
                        "videoDuration": 0,
                        "matchMode": "fileNameOnly",
                    },
                    timeout=18.0,
                )
                if m_resp.status_code == 200:
                    matches = (m_resp.json() or {}).get("matches") or []
                    if matches and matches[0].get("episodeId"):
                        episode_id = int(matches[0]["episodeId"])
            except Exception as exc:
                logger.warning("danmu-api match failed for %s: %r", match_name, exc)

            # 2. Fallback to GET /api/v2/search/episodes
            if not episode_id:
                try:
                    params: Dict[str, Any] = {"anime": title}
                    if is_episode and ep > 0:
                        params["episode"] = str(ep)
                    s_resp = await client.get(f"{base}/api/v2/search/episodes", params=params, timeout=18.0)
                    if s_resp.status_code == 200:
                        animes = (s_resp.json() or {}).get("animes") or []
                        for anime in animes:
                            eps = anime.get("episodes") or []
                            if not eps:
                                continue
                            if is_episode and ep > 0 and len(eps) >= ep:
                                episode_id = int(eps[ep - 1].get("episodeId") or eps[0].get("episodeId") or 0) or None
                            else:
                                episode_id = int(eps[0].get("episodeId") or 0) or None
                            if episode_id:
                                break
                except Exception as exc:
                    logger.warning("danmu-api search failed for %s: %r", title, exc)

            if not episode_id:
                self._store_cache(clean_id, "", ttl=300)
                return None

            c_resp = await client.get(
                f"{base}/api/v2/comment/{episode_id}",
                params={"format": "json", "withRelated": "true"},
                timeout=35.0,
            )
            if c_resp.status_code != 200:
                return None
            comments = (c_resp.json() or {}).get("comments") or []
            if not comments:
                self._store_cache(clean_id, "", ttl=300)
                return None

            xml_text = ddp_comments_to_bili_xml(comments)
            self._store_cache(clean_id, xml_text, ttl=6 * 3600)
            return xml_text

    def _store_cache(self, key: str, value: str, ttl: int) -> None:
        if len(self._cache) >= 128:
            now = time.time()
            self._cache = {k: v for k, v in self._cache.items() if now < v[0]}
            if len(self._cache) >= 128:
                self._cache.clear()
        self._cache[key] = (time.time() + ttl, value)


class QuarkClient:
    BASE = "https://drive-pc.quark.cn"

    def _headers(self) -> Dict[str, str]:
        cookie = _read_quark_cookie()
        if not cookie:
            raise RuntimeError("未配置夸克 Cookie，请在服务器将夸克网页 Cookie 写入 /opt/media/mcp/quark.cookie（权限 600）")
        h = dict(QUARK_HEADERS_BASE)
        h["Cookie"] = cookie
        return h

    async def _list_dir(self, client: httpx.AsyncClient, pdir_fid: str) -> List[Dict[str, Any]]:
        resp = await client.get(
            f"{self.BASE}/1/clouddrive/file/sort",
            headers=self._headers(),
            params={
                "pr": "ucpro",
                "fr": "pc",
                "uc_param_str": "",
                "pdir_fid": pdir_fid,
                "_page": 1,
                "_size": 100,
                "_fetch_total": 1,
                "_fetch_sub_dirs": 0,
                "_sort": "file_type:asc,updated_at:desc",
            },
        )
        resp.raise_for_status()
        body = resp.json()
        if body.get("code") not in (0, None) and body.get("status") != 200:
            raise RuntimeError(f"夸克列目录失败：{body.get('message') or body}")
        return (body.get("data") or {}).get("list") or []

    async def _mkdir(self, client: httpx.AsyncClient, pdir_fid: str, name: str) -> str:
        resp = await client.post(
            f"{self.BASE}/1/clouddrive/file",
            headers=self._headers(),
            params={"pr": "ucpro", "fr": "pc", "uc_param_str": ""},
            json={"pdir_fid": pdir_fid, "file_name": name, "dir_path": "", "dir_init_lock": False},
        )
        resp.raise_for_status()
        body = resp.json()
        fid = (body.get("data") or {}).get("fid")
        if not fid:
            raise RuntimeError(f"夸克创建目录失败({name})：{body.get('message') or body}")
        return str(fid)

    async def ensure_dir(self, client: httpx.AsyncClient, full_path: str) -> str:
        parts = [p for p in full_path.strip("/").split("/") if p]
        cur_fid = "0"
        for seg in parts:
            items = await self._list_dir(client, cur_fid)
            matched = next(
                (str(it["fid"]) for it in items if it.get("dir") and str(it.get("file_name") or "") == seg),
                None,
            )
            cur_fid = matched if matched else await self._mkdir(client, cur_fid, seg)
        return cur_fid

    async def rename_path(self, full_path: str, new_name: str) -> Dict[str, Any]:
        """Rename a file or directory on Quark Drive via PC API."""
        parts = [p for p in full_path.strip("/").split("/") if p]
        clean_new = new_name.strip().replace("/", " ").replace("\\", " ")
        if not parts or not clean_new:
            raise ValueError("full_path 与 new_name 不能为空")
        async with httpx.AsyncClient(timeout=20.0) as client:
            cur_fid = "0"
            for seg in parts[:-1]:
                items = await self._list_dir(client, cur_fid)
                matched = next(
                    (str(it["fid"]) for it in items if it.get("dir") and str(it.get("file_name") or "") == seg),
                    None,
                )
                if not matched:
                    raise RuntimeError(f"夸克目录不存在：{seg} ({full_path})")
                cur_fid = matched
            siblings = await self._list_dir(client, cur_fid)
            target = next((it for it in siblings if str(it.get("file_name") or "") == parts[-1]), None)
            if not target:
                raise RuntimeError(f"夸克路径不存在：{full_path}")
            resp = await client.post(
                f"{self.BASE}/1/clouddrive/file/rename",
                headers=self._headers(),
                params={"pr": "ucpro", "fr": "pc", "uc_param_str": ""},
                json={"fid": str(target["fid"]), "file_name": clean_new},
            )
            resp.raise_for_status()
            body = resp.json()
            if body.get("code") not in (0, None) and body.get("status") != 200:
                raise RuntimeError(f"夸克重命名失败：{body.get('message') or body}")
            return {"renamed": True, "from": full_path, "to": "/" + "/".join(parts[:-1] + [clean_new])}

    async def _resolve_dir_fid(self, client: httpx.AsyncClient, full_path: str) -> str:
        parts = [p for p in full_path.strip("/").split("/") if p]
        cur_fid = "0"
        for seg in parts:
            items = await self._list_dir(client, cur_fid)
            matched = next(
                (str(it["fid"]) for it in items if it.get("dir") and str(it.get("file_name") or "") == seg),
                None,
            )
            if not matched:
                raise RuntimeError(f"夸克目录不存在：{seg} ({full_path})")
            cur_fid = matched
        return cur_fid

    async def _resolve_share_subpath(
        self,
        client: httpx.AsyncClient,
        pwd_id: str,
        stoken: str,
        start_pdir: str,
        start_items: List[Dict[str, Any]],
        sub_path: str,
    ) -> Tuple[str, List[Dict[str, Any]], List[str]]:
        """Navigate into a relative sub_path inside a Quark share."""
        segs = [s.strip() for s in (sub_path or "").replace("\\", "/").split("/") if s.strip()]
        if not segs:
            return start_pdir, start_items, []
        cur_pdir = start_pdir
        cur_items = start_items
        traversed: List[str] = []
        for seg in segs:
            dirs = [it for it in cur_items if it.get("dir") and it.get("fid")]
            hit = next((it for it in dirs if str(it.get("file_name") or "").strip() == seg), None)
            if not hit:
                seg_low = seg.lower()
                cands = [it for it in dirs if seg_low in str(it.get("file_name") or "").lower()]
                if len(cands) == 1:
                    hit = cands[0]
                elif cands:
                    cands.sort(key=lambda x: len(str(x.get("file_name") or "")))
                    hit = cands[0]
            if not hit:
                avail = [str(it.get("file_name") or "") for it in dirs[:12]]
                raise RuntimeError(f"夸克分享内未找到子目录 `{seg}`（当前可选目录：{avail}）")
            cur_pdir = str(hit["fid"])
            traversed.append(str(hit.get("file_name") or seg))
            cur_items = await self._share_detail(client, pwd_id, stoken, cur_pdir)
        return cur_pdir, cur_items, traversed

    async def inspect_share(
        self,
        share_url: str,
        passcode: str = "",
        sub_path: str = "",
        target_episodes: str = "",
        max_dirs: int = 25,
    ) -> Dict[str, Any]:
        """Verify Quark share liveness, walk subfolders (with pagination), summarize episode ranges, and check target episodes."""
        pwd_id, code = parse_quark_share_url(share_url, passcode=passcode)
        req_eps = parse_episode_spec(target_episodes)
        dir_budget = max(3, min(int(max_dirs or 25), 40))

        async with httpx.AsyncClient(timeout=25.0) as client:
            tok_resp = await client.post(
                f"{self.BASE}/1/clouddrive/share/sharepage/token",
                headers=self._headers(),
                params={"pr": "ucpro", "fr": "pc"},
                json={"pwd_id": pwd_id, "passcode": code},
            )
            if tok_resp.status_code in (403, 404):
                return {"alive": False, "pwd_id": pwd_id, "reason": f"链接已失效或无权限 (HTTP {tok_resp.status_code})"}
            tok_resp.raise_for_status()
            tok_body = tok_resp.json()
            if tok_body.get("code") != 0 or not (tok_body.get("data") or {}).get("stoken"):
                return {
                    "alive": False,
                    "pwd_id": pwd_id,
                    "reason": str(tok_body.get("message") or "链接失效或提取码错误"),
                }

            stoken = tok_body["data"]["stoken"]
            share_title = str(tok_body["data"].get("title") or "").strip()
            pdir = "0"
            items = await self._share_detail(client, pwd_id, stoken, pdir)
            unwrapped: List[str] = []
            for _ in range(2):
                if len(items) == 1 and items[0].get("dir"):
                    first_name = str(items[0].get("file_name") or "")
                    # Don't auto-unwrap if caller explicitly targets this outer folder name via sub_path
                    if sub_path.strip() and sub_path.strip().strip("/").split("/")[0] == first_name:
                        break
                    unwrapped.append(first_name)
                    pdir = str(items[0]["fid"])
                    items = await self._share_detail(client, pwd_id, stoken, pdir)
                else:
                    break

            traversed_sub: List[str] = []
            if sub_path.strip():
                pdir, items, traversed_sub = await self._resolve_share_subpath(
                    client, pwd_id, stoken, pdir, items, sub_path
                )

            video_count = 0
            archive_count = 0
            dir_count = 0
            junk_count = 0
            nested_archive_dirs: List[str] = []
            video_eps: set[int] = set()
            archive_eps: set[int] = set()
            dirs_summary: List[Dict[str, Any]] = []
            samples: List[Dict[str, Any]] = []
            matched_sub_paths: set[str] = set()
            scanned_dirs = 0

            async def _walk(cur_items: List[Dict[str, Any]], rel_prefix: str, depth: int) -> None:
                nonlocal video_count, archive_count, dir_count, junk_count, scanned_dirs
                local_vids = 0
                local_zips = 0
                local_v_eps: set[int] = set()
                local_a_eps: set[int] = set()
                local_samples: List[str] = []
                subdirs: List[Tuple[str, str]] = []

                for it in cur_items:
                    fname = str(it.get("file_name") or "").strip()
                    is_dir = bool(it.get("dir"))
                    sz = int(it.get("size") or 0)
                    ext = Path(fname).suffix.lower()
                    if is_dir:
                        if depth == 0:
                            dir_count += 1
                        if it.get("fid"):
                            subdirs.append((str(it["fid"]), fname))
                    else:
                        if ext in VIDEO_EXTS:
                            video_count += 1
                            local_vids += 1
                            ep_hits = extract_episode_numbers_from_filename(fname, allow_range=False)
                            video_eps.update(ep_hits)
                            local_v_eps.update(ep_hits)
                            if req_eps and (ep_hits & req_eps):
                                matched_sub_paths.add(rel_prefix or "/")
                        elif ext in ARCHIVE_EXTS:
                            archive_count += 1
                            local_zips += 1
                            ep_hits = extract_episode_numbers_from_filename(fname, allow_range=True)
                            archive_eps.update(ep_hits)
                            local_a_eps.update(ep_hits)
                            if req_eps and (ep_hits & req_eps):
                                matched_sub_paths.add(rel_prefix or "/")
                        elif is_quark_junk_ad(fname):
                            junk_count += 1
                        if len(local_samples) < 5:
                            local_samples.append(fname)
                        if depth == 0 and len(samples) < 25:
                            samples.append({"type": "file", "name": fname, "size": _format_size(sz)})

                if depth > 0:
                    if local_zips > 0 and rel_prefix:
                        nested_archive_dirs.append(rel_prefix)
                    if len(dirs_summary) < 30:
                        dirs_summary.append(
                            {
                                "sub_path": rel_prefix,
                                "items": len(cur_items),
                                "videos": local_vids,
                                "archives": local_zips,
                                "video_episode_ranges": format_episode_ranges(local_v_eps),
                                "archive_episode_ranges": format_episode_ranges(local_a_eps),
                                "sample": local_samples[:4],
                            }
                        )

                if depth >= 3:
                    return
                for sfid, sname in subdirs:
                    if scanned_dirs >= dir_budget:
                        break
                    scanned_dirs += 1
                    child_rel = f"{rel_prefix}/{sname}" if rel_prefix else sname
                    try:
                        sub_items = await self._share_detail(client, pwd_id, stoken, sfid)
                        await _walk(sub_items, child_rel, depth + 1)
                    except Exception:
                        pass

            await _walk(items, "", 0)

        ep_ranges = format_episode_ranges(video_eps)
        arch_ranges = format_episode_ranges(archive_eps)

        target_check: Optional[Dict[str, Any]] = None
        if req_eps:
            matched_v = req_eps & video_eps
            matched_a = (req_eps - video_eps) & archive_eps
            missing = req_eps - video_eps - archive_eps
            target_check = {
                "requested": format_episode_ranges(req_eps),
                "requested_count": len(req_eps),
                "matched_video_count": len(matched_v),
                "matched_video_ranges": format_episode_ranges(matched_v),
                "matched_archive_count": len(matched_a),
                "matched_archive_ranges": format_episode_ranges(matched_a),
                "missing_count": len(missing),
                "missing_ranges": format_episode_ranges(missing),
                "fully_covered": len(missing) == 0,
                "matched_sub_paths": sorted(matched_sub_paths),
            }

        if not items or (video_count == 0 and archive_count == 0 and dir_count == 0):
            verdict = "junk_or_empty"
            advice = "链接为空或仅含广告/文档，请跳过换下一个链接。"
        elif target_check and target_check["matched_video_count"] == 0 and target_check["matched_archive_count"] == 0:
            verdict = "missing_target_episodes"
            advice = (
                f"链接存活（视频区间 {ep_ranges or ['无']}，压缩包区间 {arch_ranges or ['无']}），"
                f"但不包含目标集 {target_check['requested']}，请跳过换链。"
            )
        elif target_check and target_check["fully_covered"] and target_check["matched_archive_count"] == 0:
            verdict = "target_episodes_ready"
            advice = (
                f"目标集 {target_check['requested']} 全部命中纯净视频！"
                f"可直接调用 transfer_quark_share(..., episodes=\"{target_episodes.strip()}\", season=1) 精准只转存缺失集。"
            )
        elif archive_count > 0 and video_count == 0:
            verdict = "archives_only"
            advice = f"内含 {archive_count} 个压缩包（覆盖 {arch_ranges or nested_archive_dirs[:3]}），转存时请设置 auto_extract=true 自动云解压，或优先寻找无压缩包链接。"
        elif archive_count > 0:
            verdict = "mixed_videos_and_archives"
            advice = f"含 {video_count} 个直接视频（{ep_ranges}）与 {archive_count} 个压缩包（{arch_ranges}），可用 episodes 参数精准选存缺失集。"
        else:
            verdict = "clean_videos"
            advice = f"链接存活且为纯净视频/剧集目录（共 {video_count} 个视频，集号区间 {ep_ranges}），可直接调用 transfer_quark_share 传入标准中文 title 和 year 秒存入库（补缺集可传 episodes 参数精准选存）。"

        out: Dict[str, Any] = {
            "alive": True,
            "pwd_id": pwd_id,
            "share_title": share_title,
            "unwrapped_outer": unwrapped,
            "sub_path": "/".join(traversed_sub),
            "item_count": len(items),
            "video_count": video_count,
            "archive_count": archive_count,
            "dir_count": dir_count,
            "scanned_subdirs": scanned_dirs,
            "junk_ad_count": junk_count,
            "episode_ranges": ep_ranges,
            "archive_episode_ranges": arch_ranges,
            "nested_archive_dirs": nested_archive_dirs[:15],
            "verdict": verdict,
            "advice": advice,
            "dirs_summary": dirs_summary,
            "samples": samples,
        }
        if target_check is not None:
            out["target_check"] = target_check
        return out

    async def manage_files(
        self,
        action: str,
        path: str,
        new_name: str = "",
        clean_junk: bool = True,
        season: Optional[int] = None,
        show_name: str = "",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Safely list, rename, delete, normalize season folders, or normalize episode filenames inside Quark /媒体库/."""
        act = (action or "list").strip().lower()
        if act == "list":
            clean_path, _ = _validate_quark_media_path(path, allow_category_root=True)
            async with httpx.AsyncClient(timeout=20.0) as client:
                dir_fid = await self._resolve_dir_fid(client, clean_path)
                items = await self._list_dir(client, dir_fid)
            rows = []
            for it in items[:80]:
                fname = str(it.get("file_name") or "")
                is_dir = bool(it.get("dir"))
                ext = Path(fname).suffix.lower()
                rows.append(
                    {
                        "type": "dir" if is_dir else "file",
                        "name": fname,
                        "size": "" if is_dir else _format_size(int(it.get("size") or 0)),
                        "is_archive": (not is_dir) and (ext in ARCHIVE_EXTS),
                        "is_junk": (not is_dir) and is_quark_junk_ad(fname),
                    }
                )
            return {"action": "list", "path": clean_path, "total": len(items), "items": rows}

        if act == "rename":
            clean_path, _ = _validate_quark_media_path(path, allow_category_root=False)
            return await self.rename_path(clean_path, new_name)

        if act == "delete":
            clean_path, parts = _validate_quark_media_path(path, allow_category_root=False)
            parent_path = "/" + "/".join(parts[:-1])
            target_name = parts[-1]
            async with httpx.AsyncClient(timeout=20.0) as client:
                parent_fid = await self._resolve_dir_fid(client, parent_path)
                siblings = await self._list_dir(client, parent_fid)
                target = next((it for it in siblings if str(it.get("file_name") or "") == target_name), None)
                if not target:
                    raise RuntimeError(f"夸克路径不存在：{clean_path}")
                ok = await self._delete_fids(client, [str(target["fid"])])
            return {"action": "delete", "path": clean_path, "deleted": ok}

        if act == "normalize_seasons":
            clean_path, _ = _validate_quark_media_path(path, allow_category_root=False)
            renamed: List[Dict[str, str]] = []
            deleted_junk: List[str] = []
            skipped: List[str] = []
            async with httpx.AsyncClient(timeout=25.0) as client:
                dir_fid = await self._resolve_dir_fid(client, clean_path)
                items = await self._list_dir(client, dir_fid)
                existing_names = {str(it.get("file_name") or "") for it in items}
                junk_fids: List[str] = []
                for it in items:
                    fname = str(it.get("file_name") or "").strip()
                    fid = str(it.get("fid") or "")
                    if not fname or not fid:
                        continue
                    if it.get("dir"):
                        std_name = classify_quark_season_name(fname)
                        if not std_name or std_name == fname:
                            continue
                        if std_name in existing_names:
                            skipped.append(f"{fname} -> {std_name}（目标已存在）")
                            continue
                        resp = await client.post(
                            f"{self.BASE}/1/clouddrive/file/rename",
                            headers=self._headers(),
                            params={"pr": "ucpro", "fr": "pc", "uc_param_str": ""},
                            json={"fid": fid, "file_name": std_name},
                        )
                        if resp.status_code == 200 and (resp.json() or {}).get("code") in (0, None):
                            renamed.append({"from": fname, "to": std_name})
                            existing_names.add(std_name)
                        await asyncio.sleep(0.25)
                    elif clean_junk and is_quark_junk_ad(fname):
                        junk_fids.append(fid)
                        deleted_junk.append(fname)
                if junk_fids:
                    await self._delete_fids(client, junk_fids)
            return {
                "action": "normalize_seasons",
                "path": clean_path,
                "renamed": renamed,
                "deleted_junk": deleted_junk,
                "skipped": skipped,
            }

        if act == "normalize_episodes":
            clean_path, parts = _validate_quark_media_path(path, allow_category_root=False)
            # Infer show_name and season from path like /媒体库/国漫/灵笼 (2019)/Season 2
            inferred_season = season
            if inferred_season is None:
                m_s = re.search(r"(?i)^Season\s*(\d+)$", parts[-1])
                if m_s:
                    inferred_season = int(m_s.group(1))
                else:
                    std_s = classify_quark_season_name(parts[-1])
                    if std_s and std_s.startswith("Season "):
                        inferred_season = int(std_s.split()[-1])
                    else:
                        inferred_season = 1
            inferred_show = show_name.strip()
            if not inferred_show:
                if len(parts) >= 4 and (
                    re.match(r"(?i)^Season\s*\d+$", parts[-1]) or classify_quark_season_name(parts[-1])
                ):
                    inferred_show = parts[-2]
                elif len(parts) >= 3:
                    inferred_show = parts[2]
                else:
                    inferred_show = parts[-1]

            renamed: List[Dict[str, str]] = []
            skipped: List[str] = []
            async with httpx.AsyncClient(timeout=30.0) as client:
                dir_fid = await self._resolve_dir_fid(client, clean_path)
                items = await self._list_dir(client, dir_fid)
                existing_names = {str(it.get("file_name") or "") for it in items}
                video_items = [
                    it
                    for it in items
                    if not it.get("dir") and Path(str(it.get("file_name") or "")).suffix.lower() in VIDEO_EXTS
                ]
                pad_width = 3 if len(video_items) >= 100 else 2
                for it in video_items:
                    fname = str(it.get("file_name") or "").strip()
                    fid = str(it.get("fid") or "")
                    if not fname or not fid:
                        continue
                    new_fn = build_standard_episode_filename(
                        fname, show_name=inferred_show, season_num=inferred_season, pad_width=pad_width
                    )
                    if not new_fn:
                        continue
                    if new_fn in existing_names:
                        skipped.append(f"{fname} -> {new_fn}（目标已存在）")
                        continue
                    if dry_run:
                        renamed.append({"from": fname, "to": new_fn})
                        existing_names.add(new_fn)
                        continue
                    resp = await client.post(
                        f"{self.BASE}/1/clouddrive/file/rename",
                        headers=self._headers(),
                        params={"pr": "ucpro", "fr": "pc", "uc_param_str": ""},
                        json={"fid": fid, "file_name": new_fn},
                    )
                    if resp.status_code == 200 and (resp.json() or {}).get("code") in (0, None):
                        renamed.append({"from": fname, "to": new_fn})
                        existing_names.add(new_fn)
                    else:
                        skipped.append(f"{fname} -> {new_fn}（重命名失败）")
                    await asyncio.sleep(0.25)
            return {
                "action": "normalize_episodes",
                "path": clean_path,
                "show_name": re.sub(r"\s*\(\d{4}\)\s*$", "", inferred_show).strip(),
                "season": inferred_season,
                "dry_run": bool(dry_run),
                "total_videos": len(video_items),
                "renamed_count": len(renamed),
                "renamed": renamed[:50],
                "skipped": skipped[:20],
            }

        raise ValueError(f"不支持的 action: {action}（支持 list/rename/delete/normalize_seasons/normalize_episodes）")

    async def _delete_fids(self, client: httpx.AsyncClient, fids: List[str]) -> bool:
        if not fids:
            return False
        resp = await client.post(
            f"{self.BASE}/1/clouddrive/file/delete",
            headers=self._headers(),
            params={"pr": "ucpro", "fr": "pc", "uc_param_str": ""},
            json={"action_type": 2, "filelist": fids, "exclude_fids": []},
        )
        resp.raise_for_status()
        body = resp.json()
        return body.get("code") in (0, None) or body.get("status") == 200

    async def _unarchive_one(
        self,
        client: httpx.AsyncClient,
        archive_fid: str,
        to_pdir_fid: str,
        password: str = "",
        poll_seconds: int = 45,
    ) -> Dict[str, Any]:
        """Trigger Quark SVIP cloud extraction via /1/clouddrive/archive/unarchive and poll status."""
        resp = await client.post(
            f"{self.BASE}/1/clouddrive/archive/unarchive",
            headers=self._headers(),
            params={"uc_param_str": "", "fr": "pc", "pr": "ucpro"},
            json={
                "fid": archive_fid,
                "to_pdir_fid": to_pdir_fid,
                "conflict_mode": 3,
                "suffix_type": 0,
                "pwd": password or "",
                "select_mode": 0,
            },
        )
        resp.raise_for_status()
        body = resp.json()
        if body.get("code") not in (0, None) and body.get("status") != 200:
            return {"ok": False, "status": "rejected", "error": str(body.get("message") or body)}

        data = body.get("data") or {}
        task_id = data.get("task_id") or data.get("taskId")
        if not task_id:
            return {"ok": True, "status": "submitted", "raw": data}

        retries = max(5, poll_seconds // 2)
        for idx in range(retries):
            await asyncio.sleep(2.0)
            t_resp = await client.get(
                f"{self.BASE}/1/clouddrive/task",
                headers=self._headers(),
                params={"pr": "ucpro", "fr": "pc", "task_id": task_id, "retry_index": idx},
            )
            if t_resp.status_code != 200:
                continue
            t_data = (t_resp.json() or {}).get("data") or {}
            st = t_data.get("status")
            if st == 2:
                return {"ok": True, "status": "finished", "task_id": task_id}
            if st == 3:
                return {
                    "ok": False,
                    "status": "failed",
                    "task_id": task_id,
                    "error": str(t_data.get("message") or t_data),
                }
        return {"ok": True, "status": "running_in_cloud", "task_id": task_id}

    async def extract_archives_in_dir(
        self,
        quark_dir: str,
        password: str = "",
        delete_after: bool = False,
        max_files: int = 10,
        max_depth: int = 2,
    ) -> Dict[str, Any]:
        """Find .zip/.rar/.7z files under quark_dir and cloud-extract them on Quark SVIP."""
        clean_dir = "/" + quark_dir.strip("/")
        cap = max(1, min(int(max_files or 10), 25))
        archives: List[Tuple[str, str, str, int]] = []  # (fid, parent_fid, rel_name, size)

        async with httpx.AsyncClient(timeout=30.0) as client:
            root_fid = await self._resolve_dir_fid(client, clean_dir)

            async def _walk(dir_fid: str, prefix: str, depth: int) -> None:
                if depth > max_depth or len(archives) >= cap * 2:
                    return
                items = await self._list_dir(client, dir_fid)
                for it in items:
                    fname = str(it.get("file_name") or "").strip()
                    fid = str(it.get("fid") or "")
                    if not fname or not fid:
                        continue
                    rel = f"{prefix}/{fname}" if prefix else fname
                    if it.get("dir"):
                        await _walk(fid, rel, depth + 1)
                    else:
                        ext = Path(fname).suffix.lower()
                        if ext in ARCHIVE_EXTS and not NON_FIRST_PART_RE.search(fname):
                            archives.append((fid, dir_fid, rel, int(it.get("size") or 0)))

            await _walk(root_fid, "", 0)
            if not archives:
                return {"quark_dir": clean_dir, "found": 0, "extracted": [], "running_in_cloud": [], "failed": [], "deleted": 0}

            extracted: List[Dict[str, Any]] = []
            running: List[Dict[str, Any]] = []
            failed: List[Dict[str, Any]] = []
            done_fids: List[str] = []

            for fid, parent_fid, rel_name, sz in archives[:cap]:
                res = await self._unarchive_one(client, fid, parent_fid, password=password)
                entry = {"file": rel_name, "size": _format_size(sz), **res}
                if res.get("status") == "finished":
                    extracted.append(entry)
                    done_fids.append(fid)
                elif res.get("ok"):
                    running.append(entry)
                else:
                    failed.append(entry)

            deleted = 0
            if delete_after and done_fids:
                try:
                    if await self._delete_fids(client, done_fids):
                        deleted = len(done_fids)
                except Exception as exc:
                    logger.warning("Delete extracted Quark archives failed: %s", exc)

        return {
            "quark_dir": clean_dir,
            "found": len(archives),
            "processed": min(len(archives), cap),
            "remaining": max(0, len(archives) - cap),
            "extracted": extracted,
            "running_in_cloud": running,
            "failed": failed,
            "deleted": deleted,
        }

    async def _share_detail(
        self,
        client: httpx.AsyncClient,
        pwd_id: str,
        stoken: str,
        pdir_fid: str = "0",
        max_pages: int = 10,
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for page in range(1, max(1, max_pages) + 1):
            det_resp = await client.get(
                f"{self.BASE}/1/clouddrive/share/sharepage/detail",
                headers=self._headers(),
                params={
                    "pr": "ucpro",
                    "fr": "pc",
                    "pwd_id": pwd_id,
                    "stoken": stoken,
                    "pdir_fid": pdir_fid,
                    "_page": page,
                    "_size": 100,
                },
            )
            det_resp.raise_for_status()
            det_body = det_resp.json()
            rows = (det_body.get("data") or {}).get("list") or []
            out.extend(rows)
            if len(rows) < 100:
                break
        return out

    async def _save_share_batch(
        self,
        client: httpx.AsyncClient,
        pwd_id: str,
        stoken: str,
        source_pdir: str,
        to_pdir_fid: str,
        fid_list: List[str],
        tok_list: List[str],
    ) -> str:
        """Save one batch (same source_pdir) of files from a Quark share and poll async task status."""
        task_status = "submitted"
        for i in range(0, len(fid_list), 50):
            chunk_fids = fid_list[i : i + 50]
            chunk_toks = tok_list[i : i + 50]
            save_resp = await client.post(
                f"{self.BASE}/1/clouddrive/share/sharepage/save",
                headers=self._headers(),
                params={
                    "pr": "ucpro",
                    "fr": "pc",
                    "uc_param_str": "",
                    "app": "clouddrive",
                    "__dt": random.randint(1000, 5000),
                    "__t": int(time.time() * 1000),
                },
                json={
                    "fid_list": chunk_fids,
                    "fid_token_list": chunk_toks,
                    "to_pdir_fid": to_pdir_fid,
                    "pwd_id": pwd_id,
                    "stoken": stoken,
                    "pdir_fid": source_pdir,
                    "scene": "link",
                },
            )
            save_resp.raise_for_status()
            save_body = save_resp.json()
            if save_body.get("code") not in (0, None) and save_body.get("status") != 200:
                raise RuntimeError(f"夸克转存失败：{save_body.get('message') or save_body}")

            task_id = (save_body.get("data") or {}).get("task_id")
            if task_id:
                for idx in range(10):
                    await asyncio.sleep(1.5)
                    t_resp = await client.get(
                        f"{self.BASE}/1/clouddrive/task",
                        headers=self._headers(),
                        params={"pr": "ucpro", "fr": "pc", "task_id": task_id, "retry_index": idx},
                    )
                    if t_resp.status_code != 200:
                        continue
                    t_data = (t_resp.json().get("data") or {})
                    if t_data.get("status") == 2:
                        task_status = "finished"
                        break
                    if t_data.get("status") == 3:
                        raise RuntimeError(f"夸克异步转存任务失败：{t_data.get('message') or t_data}")
        return task_status

    async def transfer_share(
        self,
        share_url: str,
        category: str = "华语电影",
        passcode: str = "",
        media_type: str = "电影",
        title: str = "",
        year: str = "",
        auto_extract: bool = False,
        extract_password: str = "",
        episodes: str = "",
        sub_path: str = "",
        season: Optional[int] = None,
    ) -> Dict[str, Any]:
        pwd_id, code = parse_quark_share_url(share_url, passcode=passcode)
        canon_cat, local_rel = resolve_quark_category(category, media_type=media_type)
        clean_title = re.sub(r'[\\/:*?"<>|]+', " ", (title or "").strip()).strip()
        clean_year = str(year or "").strip()
        if clean_title and clean_year.isdigit() and len(clean_year) == 4 and clean_year not in clean_title:
            std_folder = f"{clean_title} ({clean_year})"
        else:
            std_folder = clean_title
        quark_target_dir = f"/媒体库/{canon_cat}/{std_folder}" if std_folder else f"/媒体库/{canon_cat}"
        if season is not None and int(season) >= 0 and std_folder:
            quark_target_dir = f"{quark_target_dir}/Season {int(season)}"

        target_ep_set = parse_episode_spec(episodes)

        async with httpx.AsyncClient(timeout=30.0) as client:
            # 1. Exchange pwd_id for stoken
            tok_resp = await client.post(
                f"{self.BASE}/1/clouddrive/share/sharepage/token",
                headers=self._headers(),
                params={
                    "pr": "ucpro",
                    "fr": "pc",
                    "uc_param_str": "",
                    "__dt": random.randint(100, 500),
                    "__t": int(time.time() * 1000),
                },
                json={"pwd_id": pwd_id, "passcode": code},
            )
            tok_resp.raise_for_status()
            tok_body = tok_resp.json()
            stoken = (tok_body.get("data") or {}).get("stoken")
            if not stoken:
                raise RuntimeError(f"夸克分享解析失败（可能已失效或提取码错误）：{tok_body.get('message') or tok_body}")

            # 2. Fetch share root items (unwrap single obfuscated root folder when standard title is provided)
            source_pdir = "0"
            raw_list = await self._share_detail(client, pwd_id, stoken, pdir_fid="0")
            if not raw_list:
                raise RuntimeError("夸克分享内无文件")
            for _ in range(2):
                if std_folder and len(raw_list) == 1 and bool(raw_list[0].get("dir")) and raw_list[0].get("fid"):
                    first_name = str(raw_list[0].get("file_name") or "")
                    if sub_path.strip() and sub_path.strip().strip("/").split("/")[0] == first_name:
                        break
                    inner = await self._share_detail(client, pwd_id, stoken, pdir_fid=str(raw_list[0]["fid"]))
                    if inner:
                        source_pdir = str(raw_list[0]["fid"])
                        raw_list = inner
                        continue
                break

            if sub_path.strip():
                source_pdir, raw_list, _ = await self._resolve_share_subpath(
                    client, pwd_id, stoken, source_pdir, raw_list, sub_path
                )

            batches: Dict[str, Tuple[List[str], List[str]]] = {}
            saved_names: List[str] = []
            skipped_junk: List[str] = []
            skipped_archives = 0
            saved_archives = 0
            selected_eps: set[int] = set()

            if target_ep_set:
                # Selective episode mode: walk up to 3 levels and pick ONLY files matching requested episodes
                video_candidates: List[Tuple[str, Dict[str, Any], set[int]]] = []
                archive_candidates: List[Tuple[str, Dict[str, Any], set[int]]] = []
                walked_dirs = 0

                async def _collect_ep_items(cur_pdir: str, cur_items: List[Dict[str, Any]], depth: int) -> None:
                    nonlocal walked_dirs, skipped_archives
                    subdirs: List[str] = []
                    for it in cur_items:
                        fname = str(it.get("file_name") or "")
                        is_dir = bool(it.get("dir"))
                        if is_dir:
                            if it.get("fid"):
                                subdirs.append(str(it["fid"]))
                            continue
                        if is_non_feature_media(fname):
                            skipped_junk.append(fname)
                            continue
                        ext = Path(fname).suffix.lower()
                        if not (it.get("fid") and it.get("share_fid_token")):
                            continue
                        if ext in VIDEO_EXTS:
                            eps_hit = extract_episode_numbers_from_filename(fname, allow_range=False) & target_ep_set
                            if eps_hit:
                                video_candidates.append((cur_pdir, it, eps_hit))
                        elif ext in ARCHIVE_EXTS:
                            eps_hit = extract_episode_numbers_from_filename(fname, allow_range=True) & target_ep_set
                            if eps_hit:
                                if auto_extract:
                                    archive_candidates.append((cur_pdir, it, eps_hit))
                                else:
                                    skipped_archives += 1
                    if depth >= 3:
                        return
                    for sfid in subdirs:
                        if walked_dirs >= 30:
                            break
                        walked_dirs += 1
                        try:
                            sub_items = await self._share_detail(client, pwd_id, stoken, pdir_fid=sfid)
                            await _collect_ep_items(sfid, sub_items, depth + 1)
                        except Exception:
                            pass

                await _collect_ep_items(source_pdir, raw_list, 0)

                # Prefer larger / 4K video files first when deduplicating same episode
                def _vid_priority(entry: Tuple[str, Dict[str, Any], set[int]]) -> Tuple[int, int]:
                    it = entry[1]
                    up = str(it.get("file_name") or "").upper()
                    is_4k = 1 if ("4K" in up or "2160P" in up) else 0
                    return (is_4k, int(it.get("size") or 0))

                video_candidates.sort(key=_vid_priority, reverse=True)
                covered_eps: set[int] = set()
                for p_fid, it, eps_hit in video_candidates:
                    new_eps = eps_hit - covered_eps
                    if not new_eps:
                        continue
                    covered_eps.update(new_eps)
                    selected_eps.update(new_eps)
                    fids, toks = batches.setdefault(p_fid, ([], []))
                    fids.append(str(it["fid"]))
                    toks.append(str(it["share_fid_token"]))
                    saved_names.append(str(it.get("file_name") or ""))

                # Fallback to matching archives only for episodes still uncovered when auto_extract=True
                remaining_eps = target_ep_set - covered_eps
                if remaining_eps and auto_extract and archive_candidates:
                    for p_fid, it, eps_hit in archive_candidates:
                        new_eps = eps_hit & remaining_eps
                        if not new_eps:
                            continue
                        remaining_eps -= new_eps
                        selected_eps.update(new_eps)
                        fids, toks = batches.setdefault(p_fid, ([], []))
                        fids.append(str(it["fid"]))
                        toks.append(str(it["share_fid_token"]))
                        saved_names.append(str(it.get("file_name") or ""))
                        saved_archives += 1

                if not batches:
                    if skipped_archives > 0:
                        raise RuntimeError(
                            f"该夸克分享中目标集 {format_episode_ranges(target_ep_set)} 仅存在于压缩包内（共 {skipped_archives} 个），"
                            "请传 auto_extract=true 再调用，或换纯净视频源。"
                        )
                    raise RuntimeError(
                        f"该夸克分享中未找到目标集 {format_episode_ranges(target_ep_set)} 的对应视频文件，请先用 inspect_quark_share(target_episodes=...) 核实集号。"
                    )
            else:
                fid_list: List[str] = []
                tok_list: List[str] = []
                for it in raw_list:
                    fname = str(it.get("file_name") or "")
                    is_dir = bool(it.get("dir"))
                    ext = Path(fname).suffix.lower()
                    if not is_dir and ext in ARCHIVE_EXTS:
                        if auto_extract:
                            if it.get("fid") and it.get("share_fid_token"):
                                fid_list.append(str(it["fid"]))
                                tok_list.append(str(it["share_fid_token"]))
                                saved_names.append(fname)
                                saved_archives += 1
                        else:
                            skipped_archives += 1
                        continue
                    if not is_dir and ext in SKIP_SAVE_EXTS:
                        continue
                    if is_non_feature_media(fname):
                        skipped_junk.append(fname)
                        continue
                    if it.get("fid") and it.get("share_fid_token"):
                        fid_list.append(str(it["fid"]))
                        tok_list.append(str(it["share_fid_token"]))
                        saved_names.append(fname)

                if not fid_list:
                    if skipped_archives > 0:
                        raise RuntimeError(
                            f"该夸克分享内仅有压缩包（共 {skipped_archives} 个 .zip/.rar/.7z），未发现直接可播视频。"
                            "如需自动云解压，请传 auto_extract=true（有密码同时传 extract_password）再调用 transfer_quark_share，或换其他无压缩包链接。"
                        )
                    raise RuntimeError("夸克分享里没有可播放的正片视频或目录（仅有预告片或垃圾文件）")
                batches[source_pdir] = (fid_list, tok_list)

            # 3. Ensure target folder /媒体库/<canon_cat>[/<std_folder>[/Season N]]
            to_pdir_fid = await self.ensure_dir(client, quark_target_dir)

            # 4. Save shared files (per source_pdir batch)
            task_status = "submitted"
            for p_fid, (fids, toks) in batches.items():
                task_status = await self._save_share_batch(
                    client, pwd_id, stoken, p_fid, to_pdir_fid, fids, toks
                )

        extract_res = None
        if auto_extract:
            try:
                extract_res = await self.extract_archives_in_dir(
                    quark_target_dir, password=extract_password, delete_after=False, max_files=10
                )
            except Exception as exc:
                extract_res = {"error": str(exc)}

        out_res: Dict[str, Any] = {
            "saved": True,
            "task_status": task_status,
            "quark_dir": quark_target_dir,
            "local_strm_dir": str(STRM_MEDIA_ROOT / local_rel),
            "saved_count": len(saved_names),
            "items": saved_names,
            "skipped_junk": skipped_junk,
            "skipped_archives": skipped_archives,
            "saved_archives": saved_archives,
            "cloud_extract": extract_res,
        }
        if target_ep_set:
            out_res["requested_episodes"] = format_episode_ranges(target_ep_set)
            out_res["selected_episodes"] = format_episode_ranges(selected_eps)
            out_res["missing_episodes"] = format_episode_ranges(target_ep_set - selected_eps)
        return out_res


class OpenListClient:
    def __init__(self) -> None:
        self._token: str = ""
        self._token_ts: float = 0.0

    async def _ensure_token(self, client: httpx.AsyncClient) -> str:
        if not OPENLIST_USERNAME or not OPENLIST_PASSWORD:
            return ""
        if self._token and (time.time() - self._token_ts) < 12 * 3600:
            return self._token
        resp = await client.post(
            f"{OPENLIST_URL}/api/auth/login",
            json={"username": OPENLIST_USERNAME, "password": OPENLIST_PASSWORD},
        )
        resp.raise_for_status()
        body = resp.json()
        tok = (body.get("data") or {}).get("token") or ""
        if tok:
            self._token = tok
            self._token_ts = time.time()
        return self._token

    async def list_fs(self, client: httpx.AsyncClient, path: str, refresh: bool = False) -> List[Dict[str, Any]]:
        token = await self._ensure_token(client)
        headers = {"Authorization": token} if token else {}
        resp = await client.post(
            f"{OPENLIST_URL}/api/fs/list",
            headers=headers,
            json={"path": path, "password": "", "page": 1, "per_page": 0, "refresh": refresh},
        )
        if resp.status_code == 401 and OPENLIST_USERNAME and OPENLIST_PASSWORD:
            self._token = ""
            token = await self._ensure_token(client)
            resp = await client.post(
                f"{OPENLIST_URL}/api/fs/list",
                headers={"Authorization": token} if token else {},
                json={"path": path, "password": "", "page": 1, "per_page": 0, "refresh": refresh},
            )
        resp.raise_for_status()
        body = resp.json()
        if body.get("code") != 200:
            raise RuntimeError(f"OpenList 列目录失败({path}): {body.get('message') or body}")
        return (body.get("data") or {}).get("content") or []

    async def _walk_videos(
        self,
        client: httpx.AsyncClient,
        ol_path: str,
        rel_parts: List[str],
        depth: int,
        out: List[Tuple[str, List[str], int, str]],
        stats: Optional[Dict[str, int]] = None,
    ) -> None:
        if depth > 6:
            return
        entries = await self.list_fs(client, ol_path, refresh=(depth <= 1))
        for item in entries:
            name = str(item.get("name") or "").strip()
            if not name or name.startswith("."):
                continue
            if is_non_feature_media(name):
                if stats is not None:
                    stats["filtered_non_feature"] = stats.get("filtered_non_feature", 0) + 1
                continue
            child_ol = f"{ol_path.rstrip('/')}/{name}"
            if item.get("is_dir"):
                await self._walk_videos(client, child_ol, rel_parts + [name], depth + 1, out, stats=stats)
            else:
                ext = Path(name).suffix.lower()
                size = int(item.get("size") or 0)
                sign = str(item.get("sign") or "").strip()
                if ext not in VIDEO_EXTS:
                    continue
                if size > 0 and size < QUARK_STRM_MIN_BYTES:
                    if stats is not None:
                        stats["filtered_small"] = stats.get("filtered_small", 0) + 1
                    continue
                out.append((child_ol, rel_parts + [name], size, sign))

    async def sync_quark_strm(self, only_category: str = "") -> Dict[str, Any]:
        """Scan OpenList /quark/媒体库/<category> and write .strm files into /media/... for Emby."""
        quark_root = f"{OPENLIST_QUARK_MOUNT}/媒体库"
        created = 0
        updated = 0
        skipped = 0
        removed = 0
        created_names: List[str] = []
        filter_stats: Dict[str, int] = {"filtered_non_feature": 0, "filtered_small": 0}
        errors: List[str] = []
        active_strms: set[Path] = set()
        scanned_categories: List[str] = []

        async with httpx.AsyncClient(timeout=25.0) as client:
            try:
                # Refresh mount root first so newly created /媒体库 is visible in OpenList cache
                await self.list_fs(client, OPENLIST_QUARK_MOUNT, refresh=True)
                top_dirs = await self.list_fs(client, quark_root, refresh=True)
            except Exception as exc:
                return {"synced": False, "error": f"无法访问 OpenList {quark_root}（请先在 OpenList 挂载夸克TV驱动到 {OPENLIST_QUARK_MOUNT}）：{exc}"}

            for entry in top_dirs:
                if not entry.get("is_dir"):
                    continue
                cat_name = str(entry.get("name") or "").strip()
                if only_category and cat_name != only_category:
                    continue
                if cat_name not in QUARK_CATEGORY_TO_LOCAL:
                    continue
                local_rel = QUARK_CATEGORY_TO_LOCAL[cat_name]
                local_cat_root = STRM_MEDIA_ROOT / local_rel
                local_cat_root.mkdir(parents=True, exist_ok=True)
                scanned_categories.append(cat_name)

                videos: List[Tuple[str, List[str], int, str]] = []
                try:
                    await self._walk_videos(client, f"{quark_root}/{cat_name}", [], 0, videos, stats=filter_stats)
                except Exception as exc:
                    errors.append(f"{cat_name}: {exc}")
                    continue

                is_tv_cat = cat_name in QUARK_TV_CATEGORIES
                for ol_file_path, rel_parts, _size, sign in videos:
                    norm_parts = normalize_quark_strm_rel_parts(rel_parts, is_tv_category=is_tv_cat)
                    strm_rel = Path(*norm_parts).with_suffix(".strm")
                    strm_path = local_cat_root / strm_rel
                    strm_path.parent.mkdir(parents=True, exist_ok=True)
                    url = build_openlist_strm_url(ol_file_path, sign=sign)
                    active_strms.add(strm_path)
                    if strm_path.exists():
                        try:
                            if strm_path.read_text(encoding="utf-8").strip() == url:
                                skipped += 1
                                continue
                        except Exception:
                            pass
                        strm_path.write_text(url + "\n", encoding="utf-8")
                        updated += 1
                    else:
                        strm_path.write_text(url + "\n", encoding="utf-8")
                        created += 1
                        created_names.append(f"{cat_name}/{'/'.join(norm_parts)}")

                # Prune removed Quark-owned .strm files inside this scanned category (never touch 115 .strm!)
                quark_prefixes = tuple(
                    p
                    for p in (
                        f"{OPENLIST_URL}/d{OPENLIST_QUARK_MOUNT}/",
                        f"{OPENLIST_PUBLIC_URL}/d{OPENLIST_QUARK_MOUNT}/" if OPENLIST_PUBLIC_URL else "",
                        f"http://media-mcp:8080/quark-302/{OPENLIST_QUARK_MOUNT.lstrip('/')}/",
                    )
                    if p
                )
                for existing in local_cat_root.rglob("*.strm"):
                    if existing in active_strms:
                        continue
                    try:
                        content = existing.read_text(encoding="utf-8").strip()
                        if content.startswith(quark_prefixes):
                            existing.unlink()
                            removed += 1
                    except Exception:
                        pass

                # Clean up any empty subdirectories left behind after pruning old Quark STRM paths
                if removed > 0:
                    for d in sorted(
                        (p for p in local_cat_root.rglob("*") if p.is_dir()),
                        key=lambda x: len(x.parts),
                        reverse=True,
                    ):
                        try:
                            if not any(d.iterdir()):
                                d.rmdir()
                        except Exception:
                            pass

        emby_refreshed = False
        if (created > 0 or updated > 0 or removed > 0) and EMBY_API_KEY:
            try:
                emby_refreshed = await emby_client.refresh_library()
            except Exception as exc:
                errors.append(f"emby_refresh: {exc}")

        if created > 0:
            preview = "\n".join(f"• {n}" for n in created_names[:8])
            more = f"\n…等共 {created} 个文件" if created > 8 else ""
            await send_telegram_alert(
                f"✅ 夸克网盘新入库 Emby（{created} 个 STRM，刷库={'成功' if emby_refreshed else '跳过'}）：\n{preview}{more}"
            )

        return {
            "synced": True,
            "categories": scanned_categories,
            "created": created,
            "updated": updated,
            "unchanged": skipped,
            "removed": removed,
            "filtered_non_feature": filter_stats["filtered_non_feature"],
            "filtered_small": filter_stats["filtered_small"],
            "min_file_size_mb": QUARK_STRM_MIN_BYTES // (1024 * 1024),
            "emby_refreshed": emby_refreshed,
            "errors": errors,
        }


def _seedhub_clean_text(raw: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", raw or "", flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def _seedhub_attr(attrs: str, name: str) -> str:
    m = re.search(rf'\b{re.escape(name)}\s*=\s*"([^"]*)"', attrs or "", flags=re.I)
    if not m:
        m = re.search(rf"\b{re.escape(name)}\s*=\s*'([^']*)'", attrs or "", flags=re.I)
    return html_lib.unescape(m.group(1)).strip() if m else ""


def _seedhub_pan_type(data_link: str) -> str:
    host = (data_link or "").strip().lower().split("/")[0].split(":")[0]
    if "quark" in host:
        return "quark"
    if "baidu" in host:
        return "baidu"
    if "xunlei" in host:
        return "xunlei"
    if "uc.cn" in host:
        return "uc"
    if "ali" in host:
        return "aliyun"
    return host or "unknown"


def _normalize_seedhub_types(types: Any) -> List[str]:
    aliases = {
        "magnet": "magnet",
        "quark": "quark",
        "baidu": "baidu",
        "uc": "uc",
        "xunlei": "xunlei",
        "aliyun": "aliyun",
        "ali": "aliyun",
        "aliyundrive": "aliyun",
    }
    if isinstance(types, str):
        types = [x for x in re.split(r"[,，\s]+", types.strip()) if x]
    normalized: List[str] = []
    for t in types or []:
        alias = aliases.get(str(t).strip().lower())
        if alias and alias not in normalized:
            normalized.append(alias)
    return normalized or ["magnet", "quark"]


def _seedhub_quality_ok(text: str, quality: str) -> bool:
    q = (quality or "").strip().lower()
    if not q:
        return True
    upper = (text or "").upper()
    if q == "4k":
        return "4K" in upper or "2160P" in upper
    if q == "1080p":
        return any(k in upper for k in ("1080P", "4K", "2160P"))
    return True


def parse_seedhub_search_html(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse SeedHub search result cards from /s/<keyword>/ HTML."""
    items: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for block in re.findall(r'<div class="cover">(.*?)</div>', html_text or "", flags=re.S):
        id_m = re.search(r'href="/movies/(\d+)/?"', block)
        if not id_m:
            continue
        movie_id = id_m.group(1)
        if movie_id in seen:
            continue
        seen.add(movie_id)

        title_m = re.search(r"<h2[^>]*>\s*<a[^>]*>.*?</a>\s*(.*?)</h2>", block, flags=re.S)
        title = _seedhub_clean_text(title_m.group(1)) if title_m else ""
        img_a_m = re.search(r'<a\b([^>]*class="image"[^>]*)>', block, flags=re.S)
        full_title = _seedhub_attr(img_a_m.group(1), "title") if img_a_m else ""
        if not full_title:
            alt_m = re.search(r'<img[^>]+alt="([^"]*)"', block, flags=re.S)
            full_title = html_lib.unescape(alt_m.group(1)).strip() if alt_m else ""
        if not title:
            title = full_title

        meta_m = re.search(r"<li>\s*((?:19|20)\d{2}\s*/[^<]*)</li>", block, flags=re.S)
        meta = _seedhub_clean_text(meta_m.group(1)) if meta_m else ""
        parts = [p.strip() for p in re.split(r"\s*/\s*", meta) if p.strip()]
        year = parts[0] if parts and re.fullmatch(r"(?:19|20)\d{2}", parts[0]) else ""
        media_type = parts[1] if len(parts) > 1 else ""
        country = parts[2] if len(parts) > 2 else ""
        language = parts[3] if len(parts) > 3 else ""
        cast = " / ".join(parts[4:]) if len(parts) > 4 else ""

        genre_m = re.search(r"<li>\s*类型\s*:\s*(.*?)</li>", block, flags=re.S)
        genre_raw = genre_m.group(1) if genre_m else ""
        genres = [html_lib.unescape(x).strip() for x in re.findall(r'title="([^"]+)"', genre_raw)]
        if not genres and genre_raw:
            genres = [x.strip() for x in _seedhub_clean_text(genre_raw).split("/") if x.strip()]

        rating_m = re.search(r"豆瓣评分\s*:\s*<a[^>]*>(.*?)</a>", block, flags=re.S)
        rating = _seedhub_clean_text(rating_m.group(1)) if rating_m else ""
        poster_m = re.search(r'<img[^>]+src="([^"]+)"', block, flags=re.S)
        poster = html_lib.unescape(poster_m.group(1)).strip() if poster_m else ""

        items.append(
            {
                "source": "seedhub",
                "movie_id": movie_id,
                "title": title,
                "full_title": full_title or title,
                "year": year,
                "media_type": media_type,
                "country": country,
                "language": language,
                "cast": cast,
                "genres": genres,
                "rating": rating,
                "poster": poster,
                "url": f"{SEEDHUB_BASE_URL}/movies/{movie_id}/",
            }
        )
        if len(items) >= max(1, limit):
            break
    return items


def parse_seedhub_detail_html(html_text: str) -> Dict[str, Any]:
    """Parse a SeedHub movie detail page including magnets and pan share entries."""
    html_text = html_text or ""

    def li_text(label: str) -> str:
        m = re.search(rf"<li>\s*{re.escape(label)}\s*:\s*(.*?)</li>", html_text, flags=re.S)
        return _seedhub_clean_text(m.group(1)) if m else ""

    title_m = re.search(r'<h1[^>]*id="cover"[^>]*>(.*?)</h1>', html_text, flags=re.S)
    title = _seedhub_clean_text(title_m.group(1)) if title_m else ""
    title = re.sub(r"^#\s*", "", title).strip()

    updated_at = li_text("资源更新于")
    director = li_text("导演")
    cast = li_text("主演")
    genres = [x.strip() for x in li_text("类型").split("/") if x.strip()]
    country = li_text("制片国家/地区")
    language = li_text("语言")
    premiere = li_text("首播") or li_text("上映日期") or li_text("上映")
    episodes_raw = li_text("集数")
    episodes = int(episodes_raw) if episodes_raw.isdigit() else 0
    media_type = "剧集" if episodes > 1 else ("电影" if episodes == 1 else "")
    rating = li_text("豆瓣评分")
    year_m = re.search(r"(?:19|20)\d{2}", premiere)
    year = year_m.group(0) if year_m else ""
    poster_m = re.search(r'<div class="cover-container">\s*<img[^>]+src="([^"]+)"', html_text, flags=re.S)
    poster = html_lib.unescape(poster_m.group(1)).strip() if poster_m else ""

    magnets: List[Dict[str, Any]] = []
    seeds_m = re.search(r'<ul class="seeds"[^>]*>(.*?)</ul>', html_text, flags=re.S)
    if seeds_m:
        for li in re.findall(r"<li>(.*?)</li>", seeds_m.group(1), flags=re.S):
            a_m = re.search(r"<a\b([^>]*)>(.*?)</a>", li, flags=re.S)
            if not a_m:
                continue
            attrs = a_m.group(1)
            href = _seedhub_attr(attrs, "href")
            seed_id_m = re.search(r"[?&]seed_id=(\d+)", href)
            if not seed_id_m:
                continue
            seed_id = seed_id_m.group(1)
            link_title = _seedhub_attr(attrs, "title") or _seedhub_clean_text(a_m.group(2))
            size_m = re.search(r'<code class="size">(.*?)</code>', li, flags=re.S)
            size = _seedhub_clean_text(size_m.group(1)) if size_m else ""
            features = [
                _seedhub_clean_text(x)
                for x in re.findall(r'<code class="seed-feature">(.*?)</code>', li, flags=re.S)
            ]
            updated_at_m = re.search(r'<span class="create-time"[^>]*>(.*?)</span>', li, flags=re.S)
            precise_time = _seedhub_clean_text(updated_at_m.group(1)) if updated_at_m else ""
            rel_m = re.search(r'<span style="float:right[^"]*">(.*?)</span>', li, flags=re.S)
            updated = _seedhub_clean_text(rel_m.group(1)) if rel_m else precise_time
            link_start = href if href.startswith("http") else (
                f"https:{href}" if href.startswith("//") else f"{SEEDHUB_BASE_URL}{href}"
            )
            item: Dict[str, Any] = {
                "source": "seedhub",
                "cloud_type": "magnet",
                "type": "magnet",
                "seed_id": seed_id,
                "title": link_title,
                "size": size,
                "features": features,
                "updated": updated,
                "updated_at": precise_time,
                "link_start": link_start,
                "url": None,
                "magnet": None,
                "page": "",
            }
            if is_disc_image_release(link_title):
                item["warning"] = "疑似蓝光原盘/BDMV/ISO，不适合 115 STRM 302 播放，请优先选 Remux/WEB-DL/BDRip"
            magnets.append(item)

    pan_links: List[Dict[str, Any]] = []
    pan_block_m = re.search(r'<ul class="pan-links"[^>]*>(.*?)</ul>', html_text, flags=re.S)
    if pan_block_m:
        for li in re.findall(r"<li>(.*?)</li>", pan_block_m.group(1), flags=re.S):
            a_m = re.search(r"<a\b([^>]*)>(.*?)</a>", li, flags=re.S)
            if not a_m:
                continue
            attrs = a_m.group(1)
            href = _seedhub_attr(attrs, "href")
            pan_id_m = re.search(r"pan_id_(\d+)", href)
            if not pan_id_m:
                continue
            pan_id = pan_id_m.group(1)
            data_link = _seedhub_attr(attrs, "data-link")
            pan_type = _seedhub_pan_type(data_link)
            link_title = _seedhub_attr(attrs, "title") or _seedhub_clean_text(a_m.group(2))
            link_start = href if href.startswith("http") else (
                f"https:{href}" if href.startswith("//") else f"{SEEDHUB_BASE_URL}{href}"
            )
            pan_links.append(
                {
                    "source": "seedhub",
                    "cloud_type": pan_type,
                    "type": "pan",
                    "pan_type": pan_type,
                    "pan_id": pan_id,
                    "data_link": data_link,
                    "title": link_title,
                    "link_start": link_start,
                    "url": None,
                    "passcode": "",
                    "page": "",
                }
            )

    counts: Dict[str, int] = {"magnet": len(magnets)}
    for p in pan_links:
        t = str(p.get("pan_type") or "unknown")
        counts[t] = counts.get(t, 0) + 1

    return {
        "title": title,
        "year": year,
        "media_type": media_type,
        "updated_at": updated_at,
        "director": director,
        "cast": cast,
        "genres": genres,
        "country": country,
        "language": language,
        "premiere": premiere,
        "episodes": episodes,
        "rating": rating,
        "poster": poster,
        "magnets": magnets,
        "pan_links": pan_links,
        "counts": counts,
    }


def parse_seedhub_magnet_link_start(html_text: str) -> str:
    """Extract the base64-encoded magnet from SeedHub /link_start/?seed_id= page."""
    html_text = html_text or ""
    m = re.search(r'(?:const|let|var)\s+data\s*=\s*"([^"]+)"', html_text)
    if m:
        raw = html_lib.unescape(m.group(1)).strip()
        try:
            decoded = base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "ignore")
        except Exception:
            decoded = ""
        if decoded.startswith("magnet:"):
            return decoded
    fallback = re.search(r"(magnet:\?xt=[^\s\"'<>]+)", html_text)
    return html_lib.unescape(fallback.group(1)) if fallback else ""


def parse_seedhub_pan_link_start(html_text: str) -> Dict[str, str]:
    """Extract pan URL and optional passcode from SeedHub /link_start/?redirect_to=pan_id_ page."""
    html_text = html_text or ""
    m = re.search(r'(?:var|let|const)\s+panLink\s*=\s*"([^"]+)"', html_text)
    url = html_lib.unescape(m.group(1)).strip() if m else ""
    if not url:
        fallback = re.search(
            r"(https?://(?:pan\.quark\.cn|pan\.baidu\.com|drive\.uc\.cn|pan\.xunlei\.com|aliyundrive\.com|alipan\.com)[^\s\"'<>]+)",
            html_text,
        )
        url = html_lib.unescape(fallback.group(1)).strip() if fallback else ""
    passcode = ""
    if url:
        query = parse_qs(urlparse(url).query)
        passcode = (query.get("pwd") or query.get("password") or [""])[0]
    return {"url": url, "passcode": passcode}


class SeedHubClient:
    """Search SeedHub and resolve magnet/pan links; reuses a browser-solved CF clearance session."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._cache: Dict[str, Tuple[float, Any]] = {}
        self._session: Dict[str, Any] = {}

    def _cache_get(self, key: str) -> Optional[Any]:
        entry = self._cache.get(key)
        if entry and time.time() < entry[0]:
            return entry[1]
        return None

    def _cache_set(self, key: str, value: Any, ttl: int = 300) -> None:
        if len(self._cache) >= 64:
            self._cache.clear()
        self._cache[key] = (time.time() + ttl, value)

    def _load_session(self) -> Dict[str, Any]:
        if self._session:
            return self._session
        raw = _load_json(SEEDHUB_SESSION_FILE, {})
        if isinstance(raw, dict) and raw.get("cookies"):
            self._session = raw
            return raw
        return {}

    def _save_session(self, data: Dict[str, Any]) -> None:
        self._session = data
        _save_json(SEEDHUB_SESSION_FILE, data)
        try:
            os.chmod(SEEDHUB_SESSION_FILE, 0o600)
        except OSError:
            pass

    @staticmethod
    def _make_client(session: Dict[str, Any]) -> httpx.AsyncClient:
        headers = {**BROWSER_HEADERS}
        ua = str(session.get("user_agent") or "").strip()
        if ua:
            headers["User-Agent"] = ua
        headers["Accept"] = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        headers["Referer"] = f"{SEEDHUB_BASE_URL}/"
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=15.0),
            follow_redirects=True,
            trust_env=False,
            headers=headers,
        )
        for c in session.get("cookies") or []:
            if not isinstance(c, dict):
                continue
            name = str(c.get("name") or "").strip()
            value = c.get("value")
            if not name or value is None:
                continue
            try:
                client.cookies.set(
                    name,
                    str(value),
                    domain=str(c.get("domain") or ".seedhub.cc").strip(),
                    path=str(c.get("path") or "/").strip() or "/",
                )
            except Exception:
                pass
        return client

    @staticmethod
    def _looks_like_challenge(resp: httpx.Response) -> bool:
        if (resp.headers.get("cf-mitigated") or "").lower() == "challenge":
            return True
        if resp.status_code not in (403, 429, 503):
            return False
        low = (resp.text or "")[:8000].lower()
        return any(
            marker in low
            for marker in (
                "just a moment",
                "cf-chl",
                "challenges.cloudflare.com",
                "正在进行安全验证",
                "请稍候",
                "安全验证",
            )
        )

    @staticmethod
    def _is_seedhub_title(title: str) -> bool:
        low = (title or "").lower()
        if "seedhub" not in low:
            return False
        return not any(marker in low for marker in ("just a moment", "请稍候", "checking your browser", "安全验证"))

    async def _solve_challenge(self) -> Dict[str, Any]:
        """Open SeedHub in the headful Selenium sidecar, click Turnstile once, and return cookies."""
        if not SEEDHUB_BROWSER_URL:
            raise RuntimeError(
                "SeedHub 被 Cloudflare 人机验证拦截，且未配置 SEEDHUB_BROWSER_URL；"
                "请启动 media 服务的 seedhub-browser 容器并设置 SEEDHUB_BROWSER_URL=http://seedhub-browser:4444"
            )
        base = SEEDHUB_BROWSER_URL
        wd_timeout = httpx.Timeout(60.0, connect=10.0)
        async with httpx.AsyncClient(timeout=wd_timeout, trust_env=False) as wd:
            async def wd_json(method: str, path: str, **kwargs: Any) -> Dict[str, Any]:
                resp = await wd.request(method, f"{base}{path}", **kwargs)
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"SeedHub 浏览器 WebDriver {method} {path} 失败：HTTP {resp.status_code} {resp.text[:300]}"
                    )
                try:
                    return resp.json()
                except Exception:
                    return {}

            sid = ""
            try:
                caps = {
                    "capabilities": {
                        "alwaysMatch": {
                            "browserName": "chrome",
                            "goog:chromeOptions": {
                                "args": [
                                    "--window-size=1280,900",
                                    "--lang=zh-CN",
                                    "--no-sandbox",
                                    "--disable-dev-shm-usage",
                                    "--disable-gpu",
                                    "--disable-notifications",
                                    "--disable-blink-features=AutomationControlled",
                                ],
                                "excludeSwitches": ["enable-automation"],
                            },
                        }
                    }
                }
                data: Dict[str, Any] = {}
                last_err = ""
                for attempt in range(4):
                    try:
                        resp = await wd.post(f"{base}/session", json=caps)
                        if resp.status_code in (200, 201):
                            data = resp.json()
                            break
                        last_err = f"HTTP {resp.status_code}: {resp.text[:300]}"
                    except Exception as exc:
                        last_err = f"{type(exc).__name__}: {exc}"
                    if attempt < 3:
                        await asyncio.sleep(2)
                if not data:
                    raise RuntimeError(f"无法连接 SeedHub 浏览器容器 {base}：{last_err}")
                value = data.get("value") if isinstance(data.get("value"), dict) else {}
                sid = str(value.get("sessionId") or data.get("sessionId") or "")
                if not sid:
                    raise RuntimeError(f"SeedHub 浏览器未返回 sessionId：{str(data)[:300]}")

                await wd_json("POST", f"/session/{sid}/url", json={"url": f"{SEEDHUB_BASE_URL}/"})

                async def get_title() -> str:
                    d = await wd_json("GET", f"/session/{sid}/title")
                    return str(d.get("value") or "")

                async def wait_solved(seconds: float) -> tuple[str, bool]:
                    deadline = time.monotonic() + seconds
                    title = ""
                    while time.monotonic() < deadline:
                        try:
                            title = await get_title()
                        except Exception:
                            title = ""
                        if self._is_seedhub_title(title):
                            return title, True
                        await asyncio.sleep(1.0)
                    return title, False

                await asyncio.sleep(6.0)
                title, solved = await wait_solved(1.0)
                if not solved:
                    vp = await wd_json(
                        "POST",
                        f"/session/{sid}/execute/sync",
                        json={"script": "return [window.innerWidth, window.innerHeight];", "args": []},
                    )
                    vp_val = vp.get("value") or [1264, 805]
                    vw = float(vp_val[0]) if isinstance(vp_val, list) and vp_val else 1264.0
                    # Turnstile 复选框位于居中的 .main-content 左侧；取复选框中心 (content_left + 28, 313)。
                    # 不同 Linux 字体下纵向会偏移几像素，多点几次覆盖 300~326；点击后 Cloudflare 可能还需数十秒完成校验。
                    click_x = 52.0 + max(0.0, (vw - 960.0) / 2.0)
                    for click_y in (313, 313, 313, 308, 318, 303, 323, 313, 313, 313):
                        if solved:
                            break
                        actions = {
                            "actions": [
                                {
                                    "type": "pointer",
                                    "id": "mouse",
                                    "parameters": {"pointerType": "mouse"},
                                    "actions": [
                                        {
                                            "type": "pointerMove",
                                            "duration": 100,
                                            "origin": "viewport",
                                            "x": int(click_x),
                                            "y": int(click_y),
                                        },
                                        {"type": "pointerDown", "button": 0},
                                        {"type": "pause", "duration": 80},
                                        {"type": "pointerUp", "button": 0},
                                    ],
                                }
                            ]
                        }
                        await wd_json("POST", f"/session/{sid}/actions", json=actions)
                        try:
                            await wd_json("DELETE", f"/session/{sid}/actions")
                        except Exception:
                            pass
                        await asyncio.sleep(3.0)
                        title, solved = await wait_solved(2.0)
                if not solved:
                    raise RuntimeError(f"SeedHub Cloudflare 人机验证未通过（当前标题：{title!r}）")

                cookies_resp = await wd_json("GET", f"/session/{sid}/cookie")
                raw_cookies = cookies_resp.get("value") or []
                cookies: List[Dict[str, Any]] = []
                for c in raw_cookies:
                    if not isinstance(c, dict):
                        continue
                    item = {
                        k: c.get(k)
                        for k in ("name", "value", "path", "domain", "secure", "httpOnly", "sameSite", "expiry")
                        if c.get(k) is not None
                    }
                    if item.get("name"):
                        cookies.append(item)
                ua_resp = await wd_json(
                    "POST",
                    f"/session/{sid}/execute/sync",
                    json={"script": "return navigator.userAgent;", "args": []},
                )
                ua = str(ua_resp.get("value") or "")
                if not any(c.get("name") == "cf_clearance" for c in cookies):
                    logger.warning(
                        "SeedHub browser solved page but no cf_clearance cookie returned: %s",
                        [c.get("name") for c in cookies],
                    )
                logger.info("SeedHub Cloudflare session refreshed (cookies=%s)", [c.get("name") for c in cookies])
                return {"cookies": cookies, "user_agent": ua, "saved_at": time.time()}
            finally:
                if sid:
                    try:
                        await wd.delete(f"{base}/session/{sid}")
                    except Exception:
                        pass

    async def _fetch_html(self, path_or_url: str) -> str:
        url = path_or_url if path_or_url.startswith("http") else f"{SEEDHUB_BASE_URL}{path_or_url}"
        async with self._lock:
            for attempt in range(2):
                session = self._load_session()
                if not session.get("cookies"):
                    session = await self._solve_challenge()
                    self._save_session(session)
                try:
                    async with self._make_client(session) as client:
                        resp = await client.get(url)
                except httpx.RequestError as exc:
                    raise RuntimeError(f"SeedHub 请求失败：{exc}") from exc
                if resp.status_code == 200 and not self._looks_like_challenge(resp):
                    return resp.text
                if self._looks_like_challenge(resp) and attempt == 0:
                    logger.info("SeedHub Cloudflare challenge detected, refreshing browser session...")
                    self._session = {}
                    session = await self._solve_challenge()
                    self._save_session(session)
                    continue
                raise RuntimeError(f"SeedHub 请求失败：HTTP {resp.status_code} {url}")
        raise RuntimeError("SeedHub 请求失败：Cloudflare 验证未能通过")

    async def search(self, keyword: str, year: str = "", limit: int = 10) -> Dict[str, Any]:
        kw = (keyword or "").strip()
        if not kw:
            raise ValueError("keyword 不能为空")
        cache_key = f"search:{kw}:{year}"
        cached = self._cache_get(cache_key)
        if cached is None:
            search_path = f"/s/{quote(kw, safe='')}/"
            html_text = await self._fetch_html(search_path)
            all_items = parse_seedhub_search_html(html_text, limit=100)
            y = (year or "").strip()
            if y:
                filtered = [it for it in all_items if not it.get("year") or it.get("year") == y]
            else:
                filtered = all_items
            cached = {
                "keyword": kw,
                "source": "seedhub",
                "search_url": f"{SEEDHUB_BASE_URL}{search_path}",
                "total_matches": len(all_items),
                "results": filtered,
            }
            self._cache_set(cache_key, cached, ttl=300)
        out = dict(cached)
        out["results"] = list(cached.get("results") or [])[: max(1, min(int(limit or 10), 10))]
        return out

    async def get_movie_links(
        self,
        movie_id: str,
        types: Any = None,
        quality: str = "",
        max_links_per_type: int = 4,
    ) -> Dict[str, Any]:
        mid = str(movie_id or "").strip()
        if not mid.isdigit():
            raise ValueError("movie_id 必须是数字")
        types_norm = _normalize_seedhub_types(types)
        q = (quality or "").strip().lower()
        cap = max(1, min(int(max_links_per_type or 4), 20))
        cache_key = f"links:{mid}:{'/'.join(types_norm)}:{q}:{cap}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        detail_key = f"detail:{mid}"
        detail = self._cache_get(detail_key)
        if detail is None:
            detail_html = await self._fetch_html(f"/movies/{mid}/")
            detail = parse_seedhub_detail_html(detail_html)
            self._cache_set(detail_key, detail, ttl=300)

        detail_url = f"{SEEDHUB_BASE_URL}/movies/{mid}/"
        errors: List[str] = []
        magnets_out: List[Dict[str, Any]] = []
        pans_out: List[Dict[str, Any]] = []

        if "magnet" in types_norm:
            candidates = [
                m
                for m in detail.get("magnets") or []
                if _seedhub_quality_ok(f"{m.get('title') or ''} {' '.join(m.get('features') or [])}", q)
            ]
            candidates.sort(key=lambda m: 1 if m.get("warning") else 0)
            for m in candidates[:cap]:
                try:
                    ls_html = await self._fetch_html(str(m.get("link_start") or ""))
                    magnet = parse_seedhub_magnet_link_start(ls_html)
                    if not magnet:
                        errors.append(f"磁力 seed_id={m.get('seed_id')} 未解析到 magnet 链接")
                        continue
                    item = dict(m)
                    item["url"] = magnet
                    item["magnet"] = magnet
                    item["page"] = detail_url
                    item["auto_import"] = True
                    item["action_hint"] = "submit_115_offline（SeedHub 磁力，可直接 115 离线；有 warning 时请避开蓝光原盘/ISO）"
                    magnets_out.append(item)
                except Exception as exc:
                    errors.append(f"磁力 seed_id={m.get('seed_id')} 解析失败：{exc}")
                await asyncio.sleep(0.2)

        for ptype in types_norm:
            if ptype == "magnet":
                continue
            candidates = [
                p
                for p in detail.get("pan_links") or []
                if p.get("pan_type") == ptype and _seedhub_quality_ok(str(p.get("title") or ""), q)
            ]
            for p in candidates[:cap]:
                try:
                    ls_html = await self._fetch_html(str(p.get("link_start") or ""))
                    parsed = parse_seedhub_pan_link_start(ls_html)
                    if not parsed.get("url"):
                        errors.append(f"{ptype} pan_id={p.get('pan_id')} 未解析到网盘链接")
                        continue
                    item = dict(p)
                    item["url"] = parsed["url"]
                    item["passcode"] = parsed.get("passcode") or ""
                    item["page"] = detail_url
                    item["auto_import"] = ptype == "quark"
                    item["action_hint"] = (
                        "inspect_quark_share 验货后 transfer_quark_share（SeedHub 夸克分享）"
                        if ptype == "quark"
                        else f"仅提供 {ptype} 网盘分享链接，需在对应网盘手动转存"
                    )
                    pans_out.append(item)
                except Exception as exc:
                    errors.append(f"{ptype} pan_id={p.get('pan_id')} 解析失败：{exc}")
                await asyncio.sleep(0.2)

        out = {
            "source": "seedhub",
            "movie_id": mid,
            "title": detail.get("title") or "",
            "year": detail.get("year") or "",
            "media_type": detail.get("media_type") or "",
            "detail_url": detail_url,
            "metadata": {
                k: detail.get(k)
                for k in (
                    "updated_at",
                    "director",
                    "cast",
                    "genres",
                    "country",
                    "language",
                    "premiere",
                    "episodes",
                    "rating",
                    "poster",
                )
            },
            "counts": detail.get("counts") or {},
            "types_requested": types_norm,
            "quality": q,
            "magnets": magnets_out,
            "pan_links": pans_out,
            "errors": errors,
        }
        self._cache_set(cache_key, out, ttl=300)
        return out

    async def search_with_links(
        self,
        keyword: str,
        limit: int = 5,
        year: str = "",
        quality: str = "",
        types: Any = None,
        resolve_links: bool = True,
        detail_limit: int = 1,
        max_links_per_type: int = 4,
    ) -> Dict[str, Any]:
        search_res = await self.search(keyword, year=year, limit=limit)
        out: Dict[str, Any] = {**search_res, "details": [], "errors": []}
        if resolve_links and search_res.get("results"):
            for item in search_res["results"][: max(1, min(int(detail_limit or 1), 3))]:
                try:
                    out["details"].append(
                        await self.get_movie_links(
                            str(item["movie_id"]),
                            types=types,
                            quality=quality,
                            max_links_per_type=max_links_per_type,
                        )
                    )
                except Exception as exc:
                    out["errors"].append(f"{item.get('title') or item['movie_id']}: {exc}")
        return out


seedhub_client = SeedHubClient()
pansou_client = PanSouClient()
jyhui_client = JyhuiClient()
mp_client = MoviePilotClient()
emby_client = EmbyClient()
danmu_bridge = DanmuBridgeClient()
quark_client = QuarkClient()
openlist_client = OpenListClient()
mikan_poll_lock = asyncio.Lock()
mp_sub_poll_lock = asyncio.Lock()
rank_sync_lock = asyncio.Lock()
quark_sync_lock = asyncio.Lock()
subtitle_sync_lock = asyncio.Lock()
pending_cleanup_lock = asyncio.Lock()


SUBTITLE_EXTS = {".srt", ".ass", ".ssa", ".vtt"}
SUBTITLE_ZH_MARKERS = (".zh", ".chs", ".cht", ".chi", ".zho", ".cn", "简", "繁", "中字", "中文")
SUBTITLE_CAM_RE = re.compile(r"(?i)(?:TELESYNC|TELECINE|HDCAM|(?<![A-Z])(?:CAM|TS|TC)(?![A-Z])|枪版|抢先)")
SUBTITLE_SE_RE = re.compile(r"(?i)S0*(\d{1,2})\s*[._ -]*E0*(\d{1,3})")


def has_local_chinese_subtitle(strm_path: Path) -> Optional[Path]:
    """Return an existing sibling external Chinese subtitle path for strm_path if present."""
    parent = strm_path.parent
    if not parent.exists():
        return None
    stem_low = strm_path.stem.lower()
    for p in parent.iterdir():
        if not p.is_file():
            continue
        if p.suffix.lower() not in SUBTITLE_EXTS:
            continue
        name_low = p.name.lower()
        if not name_low.startswith(stem_low):
            continue
        rest = name_low[len(stem_low) :]
        if any(m in rest for m in SUBTITLE_ZH_MARKERS):
            return p
    return None


def decode_subtitle_bytes(raw: bytes, ext: str = "srt") -> Optional[str]:
    """Decode raw subtitle bytes into clean UTF-8 text and verify real subtitle structure."""
    if not raw or len(raw) < 400:
        return None
    head_low = raw[:300].lower()
    if b"<html" in head_low or b"<!doctype" in head_low:
        return None
    text = ""
    for enc in ("utf-8-sig", "utf-16", "gb18030", "big5", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except Exception:
            continue
    if not text:
        text = raw.decode("utf-8", errors="ignore")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(text) < 300:
        return None
    ext_low = (ext or "srt").lower().lstrip(".")
    if ext_low in ("srt", "vtt"):
        if text.count("-->") < 10:
            return None
    elif ext_low in ("ass", "ssa"):
        if "[Events]" not in text or text.count("Dialogue:") < 10:
            return None
    return text + "\n"


SUBTITLE_SKIP_PATH_FRAGMENTS = (
    "/study/",
    "/movies/华语电影/",
    "/tv/国产剧/",
    "/tv/国漫/",
    "/tv/综艺/",
    "/tv/儿童/",
)
CHINESE_SUBTITLE_CLEANUP_RELDIRS = (
    "movies/华语电影",
    "tv/国产剧",
    "tv/国漫",
    "tv/综艺",
    "tv/儿童",
)
SUBTITLE_DANMU_RE = re.compile(r"(?i)(?:弹幕|danmu|danmaku|bilibili|b站弹幕)")
SUBTITLE_EN_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "your", "our", "part", "season", "episode",
}


def should_skip_subtitle_path(raw_path: str) -> bool:
    """Skip privacy/study library and Chinese-origin libraries that already carry native Chinese hardsubs."""
    norm = "/" + str(raw_path or "").replace("\\", "/").lstrip("/")
    return any(frag in norm for frag in SUBTITLE_SKIP_PATH_FRAGMENTS)


def _subtitle_matches_expected_titles(sub_name: str, expected_titles: Optional[List[str]]) -> bool:
    """Verify a Xunlei subtitle filename actually corresponds to the target movie/series title."""
    if not expected_titles:
        return True
    sub_norm = _norm_text(sub_name)
    if not sub_norm:
        return False
    sub_en_words = set(re.findall(r"[a-z0-9]{2,}", sub_name.lower()))
    valid_targets = 0
    for title in expected_titles:
        t = str(title or "").strip()
        if not t:
            continue
        t_norm = _norm_text(t)
        if len(t_norm) < 2:
            continue
        valid_targets += 1
        # Exact normalized substring match (covers Chinese and compact English titles)
        if t_norm in sub_norm:
            return True
        # CJK title match: require >=2 char Chinese stem match
        cjk_chunks = re.findall(r"[\u4e00-\u9fff]{2,}", t)
        if cjk_chunks and any(ch in sub_name for ch in cjk_chunks):
            return True
        # English/alphanumeric word overlap: require >=50% significant words (min 1 word if 1-2 words, min 2 if >=3 words)
        en_words = [w for w in re.findall(r"[a-z0-9]{2,}", t.lower()) if w not in SUBTITLE_EN_STOPWORDS]
        if en_words:
            hits = sum(1 for w in en_words if w in sub_en_words or (len(w) >= 4 and w in sub_norm))
            need = 1 if len(en_words) <= 2 else max(2, (len(en_words) + 1) // 2)
            if hits >= need:
                return True
    return valid_targets == 0


def score_xunlei_subtitle(
    row: Dict[str, Any],
    runtime_sec: int = 0,
    media_type: str = "Movie",
    season: int = 0,
    episode: int = 0,
    expected_titles: Optional[List[str]] = None,
) -> Optional[int]:
    """Rank Xunlei public subtitle candidates by title match, Chinese language, runtime sync, and clean format."""
    url = str(row.get("url") or "").strip()
    ext = str(row.get("ext") or "").strip().lower().lstrip(".")
    name = str(row.get("name") or "").strip()
    if not url or ext not in ("srt", "ass", "vtt"):
        return None
    if is_non_feature_media(name) or SUBTITLE_DANMU_RE.search(name):
        return None
    if expected_titles and not _subtitle_matches_expected_titles(name, expected_titles):
        return None

    langs = [str(x) for x in (row.get("languages") or [])]
    lang_joined = " ".join(langs)
    low = name.lower()
    is_simp = ("简体" in lang_joined) or any(k in low for k in ("chs", "zh-cn", "zh_cn", "zh-hans", "简体", "简中", "简英", "简繁"))
    is_trad = ("繁体" in lang_joined) or any(k in low for k in ("cht", "zh-tw", "zh-hant", "big5", "繁体", "繁中"))
    is_zh = is_simp or is_trad or ("中文" in lang_joined) or ("双语" in lang_joined) or any(k in low for k in ("chi", "chn", "中文", "中字", "中英", "双语"))
    if not is_zh:
        return None

    # For episodes, reject explicit mismatched SxxEyy tags
    ep_bonus = 0
    if media_type == "Episode" and season > 0 and episode > 0:
        se_matches = SUBTITLE_SE_RE.findall(name)
        if se_matches:
            if any(int(s) == season and int(e) == episode for s, e in se_matches):
                ep_bonus = 30
            else:
                return None

    dur_ms = int(row.get("duration") or 0)
    dur_bonus = 0
    if runtime_sec >= 120 and dur_ms > 0:
        sub_sec = dur_ms / 1000.0
        if sub_sec < runtime_sec * 0.55 or sub_sec > runtime_sec * 1.45:
            return None
        diff = abs(sub_sec - runtime_sec)
        if diff <= 90:
            dur_bonus = 45
        elif diff <= 240:
            dur_bonus = 25
        elif diff <= 480:
            dur_bonus = 10

    score = ep_bonus + dur_bonus
    if is_simp:
        score += 35
    elif is_trad:
        score += 15
    else:
        score += 10

    if ext == "srt":
        score += 18
    elif ext == "vtt":
        score += 16
    else:
        score += 8

    upper = name.upper()
    if any(k in upper for k in ("WEB-DL", "WEBDL", "BLURAY", "BDRIP", "REMUX")):
        score += 15
    elif "HDTV" in upper:
        score += 5
    if SUBTITLE_CAM_RE.search(name):
        score -= 45
    if any(k in low for k in ("简英", "中英", "双语", "yyets", "人人")):
        score += 8
    return score


async def _fetch_xunlei_candidates(client: httpx.AsyncClient, query: str) -> List[Dict[str, Any]]:
    q = re.sub(r"[:：/\\*?\"<>|]+", " ", (query or "").strip())
    q = re.sub(r"\s+", " ", q).strip()
    if not q:
        return []
    resp = await client.get(XUNLEI_SUB_API, params={"name": q}, headers=BROWSER_HEADERS)
    resp.raise_for_status()
    body = resp.json()
    return [r for r in (body.get("data") or []) if isinstance(r, dict) and r.get("url")]


async def sync_external_subtitles_once(
    keyword: str = "",
    max_items: int = SUBTITLE_MAX_PER_CYCLE,
    force: bool = False,
) -> Dict[str, Any]:
    """Download external Simplified Chinese subtitles (.chs.default.srt/ass) alongside .strm files for instant playback."""
    async with subtitle_sync_lock:
        if not EMBY_API_KEY:
            return {"synced": False, "error": "未配置 EMBY_API_KEY"}
        cap = max(1, min(int(max_items or SUBTITLE_MAX_PER_CYCLE), 120))
        kw_norm = _norm_text(keyword)
        state: Dict[str, Any] = _load_json(SUBTITLE_STATE_FILE, {"done": {}, "misses": {}, "last_run": None})
        done_map: Dict[str, Any] = state.setdefault("done", {})
        miss_map: Dict[str, Any] = state.setdefault("misses", {})
        now_ts = time.time()
        now_iso = datetime.now(timezone.utc).isoformat()

        downloaded: List[Dict[str, Any]] = []
        skipped_existing = 0
        skipped_cooldown = 0
        skipped_chinese = 0
        misses: List[str] = []
        errors: List[str] = []

        async with httpx.AsyncClient(timeout=httpx.Timeout(18.0, connect=6.0), follow_redirects=True) as client:
            # 1. Get Emby user ID
            u_resp = await client.get(f"{EMBY_URL}/emby/Users", headers={"X-Emby-Token": EMBY_API_KEY})
            u_resp.raise_for_status()
            users = u_resp.json() or []
            if not users:
                return {"synced": False, "error": "Emby 无可用用户"}
            uid = str(users[0].get("Id") or "")

            # 2. Build Series OriginalTitle lookup so foreign TV episodes query English titles cleanly
            s_resp = await client.get(
                f"{EMBY_URL}/emby/Users/{uid}/Items",
                headers={"X-Emby-Token": EMBY_API_KEY},
                params={"Recursive": "true", "IncludeItemTypes": "Series", "Fields": "OriginalTitle,ProductionYear"},
            )
            series_orig: Dict[str, str] = {}
            if s_resp.status_code == 200:
                for sr in (s_resp.json() or {}).get("Items") or []:
                    sid = str(sr.get("Id") or "")
                    ot = str(sr.get("OriginalTitle") or sr.get("Name") or "").strip()
                    if sid and ot:
                        series_orig[sid] = ot

            # 3. Fetch newest Movies & Episodes
            it_resp = await client.get(
                f"{EMBY_URL}/emby/Users/{uid}/Items",
                headers={"X-Emby-Token": EMBY_API_KEY},
                params={
                    "Recursive": "true",
                    "IncludeItemTypes": "Movie,Episode",
                    "SortBy": "DateCreated",
                    "SortOrder": "Descending",
                    "Fields": "Path,OriginalTitle,ProductionYear,RunTimeTicks,SeriesName,SeriesId,ParentIndexNumber,IndexNumber,MediaSources",
                },
            )
            it_resp.raise_for_status()
            items = (it_resp.json() or {}).get("Items") or []

            processed = 0
            for it in items:
                if processed >= cap:
                    break
                raw_path = str(it.get("Path") or "").strip()
                if not raw_path.lower().endswith(".strm"):
                    continue
                if should_skip_subtitle_path(raw_path) and not (force and kw_norm):
                    skipped_chinese += 1
                    continue
                item_id = str(it.get("Id") or "")
                mtype = str(it.get("Type") or "Movie")
                name = str(it.get("Name") or "").strip()
                orig = str(it.get("OriginalTitle") or "").strip()
                series_name = str(it.get("SeriesName") or "").strip()
                series_id = str(it.get("SeriesId") or "")
                year = str(it.get("ProductionYear") or "").strip()
                season_num = int(it.get("ParentIndexNumber") or 0)
                ep_num = int(it.get("IndexNumber") or 0)

                display_name = f"{series_name} S{season_num:02d}E{ep_num:02d}" if mtype == "Episode" else f"{name} ({year})"
                if kw_norm and kw_norm not in _norm_text(f"{name} {orig} {series_name} {series_orig.get(series_id, '')}"):
                    continue

                strm_path = Path(raw_path)
                if not strm_path.exists():
                    continue

                if not force:
                    if has_local_chinese_subtitle(strm_path):
                        skipped_existing += 1
                        continue
                    last_miss = float(miss_map.get(item_id) or 0)
                    if last_miss and (now_ts - last_miss) < 72 * 3600:
                        skipped_cooldown += 1
                        continue

                processed += 1
                runtime_sec = int((it.get("RunTimeTicks") or 0) / 10_000_000)

                queries: List[str] = []
                expected_titles: List[str] = []
                if mtype == "Episode":
                    s_ot = series_orig.get(series_id) or series_name
                    if s_ot:
                        expected_titles.append(s_ot)
                    if series_name and series_name != s_ot:
                        expected_titles.append(series_name)
                    if s_ot and season_num > 0 and ep_num > 0:
                        queries.append(f"{s_ot} S{season_num:02d}E{ep_num:02d}")
                    if series_name and series_name != s_ot and season_num > 0 and ep_num > 0:
                        queries.append(f"{series_name} S{season_num:02d}E{ep_num:02d}")
                else:
                    if orig:
                        expected_titles.append(orig)
                        queries.append(f"{orig} {year}".strip())
                    if name and name != orig:
                        expected_titles.append(name)
                        queries.append(f"{name} {year}".strip())

                scored: List[Tuple[int, Dict[str, Any]]] = []
                seen_urls: set[str] = set()
                for q in queries:
                    try:
                        rows = await _fetch_xunlei_candidates(client, q)
                        for row in rows:
                            u = str(row.get("url") or "").strip()
                            if not u or u in seen_urls:
                                continue
                            sc = score_xunlei_subtitle(
                                row,
                                runtime_sec=runtime_sec,
                                media_type=mtype,
                                season=season_num,
                                episode=ep_num,
                                expected_titles=expected_titles,
                            )
                            if sc is not None:
                                seen_urls.add(u)
                                scored.append((sc, row))
                    except Exception as exc:
                        errors.append(f"{display_name}: {exc}")
                    await asyncio.sleep(0.3)
                    if scored and max(s for s, _ in scored) >= 85:
                        break

                scored.sort(key=lambda x: x[0], reverse=True)
                saved_file = ""
                for _sc, cand in scored[:3]:
                    ext = str(cand.get("ext") or "srt").strip().lower().lstrip(".")
                    if ext not in ("srt", "ass", "vtt"):
                        ext = "srt"
                    try:
                        dl = await client.get(str(cand["url"]), headers=BROWSER_HEADERS)
                        dl.raise_for_status()
                        clean_text = decode_subtitle_bytes(dl.content, ext=ext)
                        if not clean_text:
                            continue
                        target_path = strm_path.with_name(f"{strm_path.stem}.zh.简体.default.{ext}")
                        target_path.write_text(clean_text, encoding="utf-8")
                        saved_file = target_path.name
                        done_map[item_id] = {
                            "title": display_name,
                            "file": saved_file,
                            "source_name": cand.get("name", ""),
                            "at": now_iso,
                        }
                        miss_map.pop(item_id, None)
                        downloaded.append({"title": display_name, "file": saved_file, "source": cand.get("name", "")})
                        break
                    except Exception:
                        continue

                if not saved_file:
                    miss_map[item_id] = now_ts
                    misses.append(display_name)

        emby_refreshed = False
        if downloaded:
            try:
                emby_refreshed = await emby_client.refresh_library()
            except Exception as exc:
                errors.append(f"emby_refresh: {exc}")

        state["last_run"] = now_iso
        _save_json(SUBTITLE_STATE_FILE, state)
        return {
            "synced": True,
            "downloaded": len(downloaded),
            "skipped_existing": skipped_existing,
            "skipped_cooldown": skipped_cooldown,
            "skipped_chinese": skipped_chinese,
            "missed": len(misses),
            "emby_refreshed": emby_refreshed,
            "samples": downloaded[:15],
            "miss_samples": misses[:10],
            "errors": errors[:10],
        }


async def cleanup_chinese_auto_subtitles(dry_run: bool = False) -> Dict[str, Any]:
    """Remove auto-generated .zh.简体.default.(srt|ass|vtt) external subtitles under Chinese-origin STRM libraries."""
    async with subtitle_sync_lock:
        removed: List[str] = []
        by_dir: Dict[str, int] = {}
        errors: List[str] = []
        suffixes = (".zh.简体.default.srt", ".zh.简体.default.ass", ".zh.简体.default.vtt")

        for rel in CHINESE_SUBTITLE_CLEANUP_RELDIRS:
            root = STRM_MEDIA_ROOT / rel
            if not root.exists():
                continue
            cnt = 0
            for p in root.rglob("*"):
                if not p.is_file() or not p.name.endswith(suffixes):
                    continue
                cnt += 1
                if not dry_run:
                    try:
                        p.unlink()
                    except Exception as exc:
                        errors.append(f"{p.name}: {exc}")
                        continue
                if len(removed) < 30:
                    removed.append(str(p))
            if cnt:
                by_dir[rel] = cnt

        total = sum(by_dir.values())
        emby_refreshed = False
        if not dry_run and total > 0 and EMBY_API_KEY:
            try:
                emby_refreshed = await emby_client.refresh_library()
            except Exception as exc:
                errors.append(f"emby_refresh: {exc}")

        if not dry_run:
            state: Dict[str, Any] = _load_json(SUBTITLE_STATE_FILE, {"done": {}, "misses": {}, "last_run": None})
            state["chinese_cleanup_v212"] = {
                "at": datetime.now(timezone.utc).isoformat(),
                "removed": total,
                "by_dir": by_dir,
            }
            _save_json(SUBTITLE_STATE_FILE, state)

        return {
            "ok": True,
            "dry_run": dry_run,
            "removed": total,
            "by_dir": by_dir,
            "samples": removed[:20],
            "emby_refreshed": emby_refreshed,
            "errors": errors[:10],
        }


def _sub_rss_path(sub: Dict[str, Any]) -> str:
    bid = str(sub.get("bangumi_id") or "").strip()
    if bid and bid.isdigit():
        path = f"/RSS/Bangumi?bangumiId={bid}"
        if sub.get("subgroup_id"):
            path += f"&subgroupid={sub['subgroup_id']}"
        return path
    kw = str(sub.get("keyword") or sub.get("title") or "").strip()
    return f"/RSS/Search?searchstr={quote(kw)}"


def _matches_filters(title: str, include_filter: str, exclude_filter: str) -> bool:
    low = title.lower()
    if include_filter:
        for token in re.split(r"[,，\s]+", include_filter.strip()):
            if token and token.lower() not in low:
                return False
    if exclude_filter:
        for token in re.split(r"[,，\s]+", exclude_filter.strip()):
            if token and token.lower() in low:
                return False
    return True


async def poll_mikan_once(target_sub_id: Optional[str] = None) -> Dict[str, Any]:
    async with mikan_poll_lock:
        subs: Dict[str, Dict[str, Any]] = _load_json(SUBS_FILE, {})
        seen: Dict[str, str] = _load_json(SEEN_FILE, {})
        summary: List[Dict[str, Any]] = []

        if not subs:
            return {"checked": 0, "submitted": 0, "details": []}

        total_submitted = 0
        for sid, sub in list(subs.items()):
            if target_sub_id and sid != target_sub_id:
                continue
            rss_path = _sub_rss_path(sub)
            include_filter = str(sub.get("keyword_filter") or "")
            exclude_filter = str(sub.get("exclude_filter") or "")
            save_path = str(sub.get("save_path") or DEFAULT_SAVE_PATH)

            try:
                _, xml_text = await fetch_mikan_rss(rss_path)
                episodes = parse_mikan_rss(xml_text)
            except Exception as exc:
                logger.warning("Mikan RSS poll failed for %s: %s", sid, exc)
                summary.append({"sub_id": sid, "title": sub.get("title", ""), "error": str(exc)})
                continue

            new_links: List[str] = []
            new_items: List[Dict[str, Any]] = []
            for ep in episodes:
                if ep["uid"] in seen:
                    continue
                if not _matches_filters(ep["title"], include_filter, exclude_filter):
                    continue
                new_links.append(ep["magnet"])
                new_items.append(ep)

            submitted = 0
            err_msg = ""
            if new_links:
                try:
                    res = await mp_client.add_offline_tasks(new_links, save_path=save_path)
                    if res.get("code", 0) == 0:
                        now_iso = datetime.now(timezone.utc).isoformat()
                        for ep in new_items:
                            seen[ep["uid"]] = now_iso
                        submitted = len(new_links)
                        total_submitted += submitted
                    else:
                        err_msg = str(res.get("msg") or res)
                except Exception as exc:
                    err_msg = str(exc)

            sub["last_checked"] = datetime.now(timezone.utc).isoformat()
            summary.append(
                {
                    "sub_id": sid,
                    "title": sub.get("title", ""),
                    "rss_items": len(episodes),
                    "submitted": submitted,
                    "new_titles": [ep["title"] for ep in new_items[:10]],
                    "error": err_msg,
                }
            )

        _save_json(SUBS_FILE, subs)
        _save_json(SEEN_FILE, seen)
        return {"checked": len(summary), "submitted": total_submitted, "details": summary}


def filter_seedhub_subscription_candidates(
    details: List[Dict[str, Any]],
    sub_name: str,
    sub_year: str = "",
    media_type: str = "电影",
    season: Optional[int] = None,
    tried_set: Optional[set[str]] = None,
) -> List[Dict[str, Any]]:
    """Convert resolved SeedHub magnets into strict first-tier subscription candidates."""
    tried = tried_set or set()
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for detail in details or []:
        movie_title = str(detail.get("title") or "").strip()
        movie_year = str(detail.get("year") or "").strip()
        for magnet in detail.get("magnets") or []:
            url = str(magnet.get("url") or magnet.get("magnet") or "").strip()
            raw_title = str(magnet.get("title") or "").strip()
            if not url or not raw_title or magnet.get("warning"):
                continue
            features = " ".join(str(x) for x in (magnet.get("features") or []))
            combined = f"{movie_title} ({movie_year}) {raw_title} {features}".strip()
            upper = f"{raw_title} {features}".upper()
            if is_non_feature_media(raw_title) or is_disc_image_release(f"{raw_title} {features}"):
                continue
            if any(marker in upper or marker in raw_title for marker in ARCHIVE_MARKERS):
                continue
            key = _item_key("magnet", url)
            if key in tried or key in seen:
                continue
            score = 50
            if any(k in upper for k in ("4K", "2160P")):
                score += 25
            elif "1080P" in upper:
                score += 15
            if is_season_pack(combined):
                score += 10
            cand = {
                "cloud_type": "seedhub",
                "title": combined,
                "url": url,
                "score": score,
                "source": "seedhub",
            }
            if not matches_subscription_candidate(
                cand, sub_name=sub_name, sub_year=sub_year, media_type=media_type, season=season, require_hd=True
            ):
                continue
            seen.add(key)
            out.append(cand)
    out.sort(key=lambda c: int(c.get("score") or 0), reverse=True)
    return out


def filter_pansou_subscription_candidates(
    grouped: Dict[str, List[Dict[str, Any]]],
    sub_name: str,
    sub_year: str = "",
    media_type: str = "电影",
    season: Optional[int] = None,
    tried_set: Optional[set[str]] = None,
    min_score: int = 20,
) -> List[Dict[str, Any]]:
    """Strictly filter PanSou results for unattended MoviePilot subscription fallback."""
    tried = tried_set or set()
    out: List[Dict[str, Any]] = []
    type_map = [("115", "pansou_115"), ("magnet", "pansou_magnet"), ("quark", "pansou_quark")]
    for raw_type, cand_type in type_map:
        for row in grouped.get(raw_type) or []:
            if not isinstance(row, dict):
                continue
            url = str(row.get("url") or "").strip()
            title = str(row.get("title") or row.get("note") or "").strip()
            if not url or not title:
                continue
            if row.get("warning"):
                continue
            score = int(row.get("score") or 0)
            if score < min_score:
                continue
            key = _item_key(raw_type, url)
            if key in tried:
                continue
            cand = {
                "cloud_type": cand_type,
                "raw_cloud_type": raw_type,
                "title": title,
                "url": url,
                "score": score,
            }
            if not matches_subscription_candidate(
                cand, sub_name=sub_name, sub_year=sub_year, media_type=media_type, season=season, require_hd=True
            ):
                continue
            # For TV shares (115/quark), only treat whole-series/season folders (not stray single-ep shares) as packs
            if media_type == "电视剧" and raw_type in ("115", "quark"):
                if extract_episode_number(title, check_pack=False) is not None and not is_season_pack(title):
                    continue
                cand["is_share_pack"] = True
            out.append(cand)
    return out


def _build_emby_movie_index(library_items: List[Dict[str, Any]]) -> Dict[str, set[str]]:
    """Build fast Emby movie lookup (TMDB IDs + normalized title/year) for pre-skip in subscription polling."""
    tmdb_ids: set[str] = set()
    title_years: set[str] = set()
    titles_only: set[str] = set()
    for item in library_items or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("Type") or "").lower() != "movie":
            continue
        pids = item.get("ProviderIds") if isinstance(item.get("ProviderIds"), dict) else {}
        tmdb_val = str(pids.get("Tmdb") or pids.get("tmdb") or "").strip()
        if tmdb_val.isdigit():
            tmdb_ids.add(tmdb_val)
        year = str(item.get("ProductionYear") or "").strip()
        for raw_name in (item.get("Name"), item.get("OriginalTitle")):
            norm = _norm_text(str(raw_name or ""))
            if not norm:
                continue
            titles_only.add(norm)
            if year.isdigit() and len(year) == 4:
                title_years.add(f"{norm}|{year}")
    return {"tmdb_ids": tmdb_ids, "title_years": title_years, "titles_only": titles_only}


def _sub_movie_already_in_emby(sub: Dict[str, Any], emby_movies: Dict[str, set[str]]) -> bool:
    if not emby_movies:
        return False
    mtype = str(sub.get("type") or "电影").strip()
    if mtype != "电影":
        return False
    tmdb_val = str(sub.get("tmdbid") or sub.get("tmdb_id") or "").strip()
    if not tmdb_val and str(sub.get("media_source") or "").lower() in ("themoviedb", "tmdb"):
        tmdb_val = str(sub.get("media_id") or "").strip()
    if tmdb_val and tmdb_val in emby_movies.get("tmdb_ids", set()):
        return True
    norm = _norm_text(str(sub.get("name") or ""))
    year = str(sub.get("year") or "").strip()
    if norm and year.isdigit() and len(year) == 4 and f"{norm}|{year}" in emby_movies.get("title_years", set()):
        return True
    if norm and not year and norm in emby_movies.get("titles_only", set()):
        return True
    return False


def _order_mp_subscriptions_for_poll(
    mp_subs: List[Dict[str, Any]], sub_records: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Round-robin ordering: never-checked / oldest-checked subscriptions go first."""
    def _sort_key(sub: Dict[str, Any]) -> Tuple[float, int]:
        sid = sub.get("id")
        rec = sub_records.get(str(sid)) if sid is not None else None
        last_checked_at = float(rec.get("last_checked_at") or 0.0) if isinstance(rec, dict) else 0.0
        try:
            sid_num = int(sid) if sid is not None else 0
        except (TypeError, ValueError):
            sid_num = 0
        return (last_checked_at, sid_num)

    return sorted([s for s in (mp_subs or []) if isinstance(s, dict)], key=_sort_key)


async def poll_mp_subscriptions_once(
    target_sub_id: Optional[int] = None,
    dry_run: bool = False,
    max_actions: int = MP_SUB_MAX_PER_CYCLE,
    max_scan: int = MP_SUB_MAX_SCAN_PER_CYCLE,
    concurrency: int = MP_SUB_CONCURRENCY,
) -> Dict[str, Any]:
    """Auto-fulfillment for MoviePilot subscriptions: round-robin + miss cooldown + Emby pre-skip + bounded concurrent search."""
    async with mp_sub_poll_lock:
        if not (MP_API_TOKEN and MP_USERNAME and MP_PASSWORD):
            return {"checked": 0, "fulfilled": 0, "skipped": "缺少 MoviePilot 凭据（MP_API_TOKEN/MP_USERNAME/MP_PASSWORD）", "details": []}

        state: Dict[str, Any] = _load_json(MP_SUB_STATE_FILE, {"subs": {}, "last_run": None, "last_summary": []})
        sub_records: Dict[str, Any] = state.setdefault("subs", {})
        jyhui_enabled = bool(JYHUI_USERNAME and JYHUI_PASSWORD)
        pansou_enabled = bool(MP_SUB_PANSOU_FALLBACK and PANSOU_USERNAME and PANSOU_PASSWORD)
        quark_enabled = bool(_read_quark_cookie())

        mp_subs = await mp_client.list_subscribes()
        emby_movies: Dict[str, set[str]] = {}
        if EMBY_API_KEY and target_sub_id is None:
            try:
                emby_movies = _build_emby_movie_index(await emby_client.list_library_items())
            except Exception as exc:
                logger.debug("Emby pre-skip index unavailable: %s", exc)

        details: List[Dict[str, Any]] = []
        fulfilled_count = 0
        scanned_count = 0
        skipped_counts: Dict[str, int] = {}
        now_ts = time.time()
        now_iso = datetime.now(timezone.utc).isoformat()
        miss_cooldown_sec = MP_SUB_MISS_COOLDOWN_MINUTES * 60
        eff_concurrency = max(1, min(int(concurrency or MP_SUB_CONCURRENCY), 6))
        eff_max_scan = max(max_actions, int(max_scan or MP_SUB_MAX_SCAN_PER_CYCLE))

        ordered_subs = (
            [s for s in (mp_subs or []) if isinstance(s, dict)]
            if target_sub_id is not None
            else _order_mp_subscriptions_for_poll(mp_subs, sub_records)
        )

        # Phase 1: Filter eligible subscriptions before hitting external sources
        eligible: List[Dict[str, Any]] = []
        for sub in ordered_subs:
            sub_id = sub.get("id")
            if sub_id is None:
                continue
            if target_sub_id is not None and int(sub_id) != int(target_sub_id):
                continue

            sub_key = str(sub_id)
            name = str(sub.get("name") or "").strip()
            year = str(sub.get("year") or "").strip()
            mtype = str(sub.get("type") or "电影").strip()
            season = sub.get("season")
            mp_state = str(sub.get("state") or "")
            total_ep = int(sub.get("total_episode") or 0)
            lack_ep = sub.get("lack_episode")
            desc = str(sub.get("description") or "")
            is_anime = mtype == "电视剧" and any(
                k in (name + " " + desc) for k in ("动漫", "动画", "番", "新番", "国漫", "日番", "剧场")
            )

            if not name or mtype == "音乐" or mp_state.upper() == "S":
                continue
            if mtype == "电视剧" and total_ep > 0 and lack_ep is not None and int(lack_ep) <= 0:
                skipped_counts["already_complete"] = skipped_counts.get("already_complete", 0) + 1
                details.append({"id": sub_id, "name": name, "status": "already_complete"})
                continue

            rec = sub_records.setdefault(
                sub_key,
                {"name": name, "tried_keys": [], "fulfilled_at": 0, "downloaded_episodes": [], "preferred_group": ""},
            )
            rec["name"] = name

            if target_sub_id is None and _sub_movie_already_in_emby(sub, emby_movies):
                if not dry_run:
                    rec["fulfilled_at"] = now_ts
                    rec["fulfill_mode"] = "emby_exists"
                    rec["last_checked_at"] = now_ts
                    rec["last_checked"] = now_iso
                skipped_counts["already_in_emby"] = skipped_counts.get("already_in_emby", 0) + 1
                details.append({"id": sub_id, "name": name, "status": "already_in_emby"})
                continue

            if rec.get("fulfilled_at", 0):
                last_mode = str(rec.get("fulfill_mode") or "")
                if mtype == "电影":
                    cooldown = 7 * 86400
                elif last_mode == "pack":
                    cooldown = 3 * 86400
                else:
                    cooldown = 6 * 3600
                if (now_ts - float(rec["fulfilled_at"])) < cooldown:
                    skipped_counts["cooldown_skip"] = skipped_counts.get("cooldown_skip", 0) + 1
                    details.append({"id": sub_id, "name": name, "status": "cooldown_skip"})
                    continue

            if target_sub_id is None and rec.get("last_miss_at", 0):
                if (now_ts - float(rec["last_miss_at"])) < miss_cooldown_sec:
                    skipped_counts["miss_cooldown_skip"] = skipped_counts.get("miss_cooldown_skip", 0) + 1
                    continue

            eligible.append(
                {
                    "sub": sub,
                    "sub_id": sub_id,
                    "sub_key": sub_key,
                    "name": name,
                    "year": year,
                    "mtype": mtype,
                    "season": season,
                    "is_anime": is_anime,
                    "rec": rec,
                    "tried_set": set(rec.get("tried_keys") or []),
                    "known_eps": {int(e) for e in (rec.get("downloaded_episodes") or []) if str(e).isdigit()},
                    "pref_group": str(rec.get("preferred_group") or ""),
                }
            )

        sem = asyncio.Semaphore(eff_concurrency)

        async def _find_candidates_for_item(item: Dict[str, Any]) -> List[Dict[str, Any]]:
            name = item["name"]
            year = item["year"]
            mtype = item["mtype"]
            season = item["season"]
            is_anime = item["is_anime"]
            tried_set = item["tried_set"]

            async with sem:
                # Tier 1: Pure sources (Jyhui + Mikanani + DMHY/Nyaa)
                candidates: List[Dict[str, Any]] = []

                if jyhui_enabled:
                    try:
                        jy_res = await jyhui_client.search(name, year=year, max_pages=1, limit=10)
                        for cand in jy_res.get("results") or []:
                            key = _item_key("magnet", cand["url"])
                            if key in tried_set:
                                continue
                            if matches_subscription_candidate(
                                cand, sub_name=name, sub_year=year, media_type=mtype, season=season, require_hd=True
                            ):
                                candidates.append(cand)
                    except Exception as exc:
                        logger.debug("Jyhui sub search skipped for %s: %s", name, exc)

                has_tv_pack = mtype == "电视剧" and any(is_season_pack(c["title"]) for c in candidates)
                if mtype == "电视剧" and (is_anime or not has_tv_pack):
                    async def _search_mikan_inner() -> List[Dict[str, Any]]:
                        found: List[Dict[str, Any]] = []
                        try:
                            _, xml_text = await fetch_mikan_rss(f"/RSS/Search?searchstr={quote(name)}")
                            for ep in parse_mikan_rss(xml_text)[:80]:
                                key = _item_key("magnet", ep["magnet"])
                                if key in tried_set or is_non_feature_media(ep["title"]):
                                    continue
                                cand = {
                                    "cloud_type": "mikan",
                                    "title": ep["title"],
                                    "url": ep["magnet"],
                                    "score": 35 if is_season_pack(ep["title"]) else 15,
                                }
                                if matches_subscription_candidate(
                                    cand, sub_name=name, sub_year=year, media_type=mtype, season=season, require_hd=True
                                ):
                                    found.append(cand)
                        except Exception as exc:
                            logger.debug("Mikan sub search skipped for %s: %s", name, exc)
                        return found

                    async def _search_bt_inner() -> List[Dict[str, Any]]:
                        found: List[Dict[str, Any]] = []
                        try:
                            bt_res = await search_public_bt_sources(name, source="all", limit=40)
                            for row in bt_res.get("results") or []:
                                key = _item_key("magnet", row["magnet"])
                                if key in tried_set:
                                    continue
                                cand = {
                                    "cloud_type": row["source"],
                                    "title": row["title"],
                                    "url": row["magnet"],
                                    "score": 30 if is_season_pack(row["title"]) else 12,
                                }
                                if matches_subscription_candidate(
                                    cand, sub_name=name, sub_year=year, media_type=mtype, season=season, require_hd=True
                                ):
                                    found.append(cand)
                        except Exception as exc:
                            logger.debug("Public BT sub search skipped for %s: %s", name, exc)
                        return found

                    mikan_found, bt_found = await asyncio.gather(_search_mikan_inner(), _search_bt_inner())
                    candidates.extend(mikan_found)
                    candidates.extend(bt_found)

                # Tier 1 supplemental: SeedHub (via browser-solved session) when the pure RSS/PT sources found nothing.
                if not candidates:
                    try:
                        seed_search = await seedhub_client.search(name, year=year, limit=5)
                        norm_name = _norm_text(name)
                        matched_movies: List[Dict[str, Any]] = []
                        for movie in seed_search.get("results") or []:
                            movie_title = str(movie.get("full_title") or movie.get("title") or "")
                            if norm_name and norm_name not in _norm_text(movie_title):
                                continue
                            movie_year = str(movie.get("year") or "").strip()
                            if year.isdigit() and len(year) == 4 and movie_year != year:
                                continue
                            movie_kind = str(movie.get("media_type") or "")
                            if mtype == "电视剧" and movie_kind == "电影":
                                continue
                            if mtype == "电影" and any(k in movie_kind for k in ("剧集", "动漫", "纪录片", "综艺")):
                                continue
                            matched_movies.append(movie)
                        seed_details: List[Dict[str, Any]] = []
                        for movie in matched_movies[:2]:
                            try:
                                seed_details.append(
                                    await seedhub_client.get_movie_links(
                                        str(movie["movie_id"]), types="magnet", max_links_per_type=4
                                    )
                                )
                            except Exception as exc:
                                logger.debug("SeedHub links skipped for %s: %s", name, exc)
                        seed_candidates = filter_seedhub_subscription_candidates(
                            seed_details,
                            sub_name=name,
                            sub_year=year,
                            media_type=mtype,
                            season=season,
                            tried_set=tried_set,
                        )
                        candidates.extend(seed_candidates[:4])
                    except Exception as exc:
                        logger.warning("SeedHub sub search skipped for %s: %s", name, exc)

                # Tier 2: Strict PanSou fallback when pure sources + SeedHub found no match
                if not candidates and pansou_enabled:
                    try:
                        ps_types = ["115", "magnet", "quark"] if quark_enabled else ["115", "magnet"]
                        ps_grouped = await pansou_client.search_types(
                            name,
                            cloud_types=ps_types,
                            limit_per_type=6,
                            year=year,
                            exclude_archives=True,
                        )
                        candidates.extend(
                            filter_pansou_subscription_candidates(
                                ps_grouped,
                                sub_name=name,
                                sub_year=year,
                                media_type=mtype,
                                season=season,
                                tried_set=tried_set,
                            )
                        )
                    except Exception as exc:
                        logger.debug("PanSou fallback search skipped for %s: %s", name, exc)

                if len(candidates) > 1:
                    tier_order = (
                        {
                            "jyhui": 0,
                            "dmhy": 1,
                            "nyaa": 1,
                            "mikan": 2,
                            "seedhub": 3,
                            "pansou_115": 4,
                            "pansou_magnet": 5,
                            "pansou_quark": 6,
                        }
                        if not is_anime
                        else {
                            "mikan": 0,
                            "dmhy": 0,
                            "nyaa": 1,
                            "jyhui": 2,
                            "seedhub": 3,
                            "pansou_115": 4,
                            "pansou_magnet": 5,
                            "pansou_quark": 6,
                        }
                    )
                    candidates.sort(
                        key=lambda c: (
                            0 if (mtype == "电视剧" and (is_season_pack(c["title"]) or c.get("is_share_pack"))) else 1,
                            tier_order.get(c["cloud_type"], 7),
                            -int(c.get("score") or 0),
                        )
                    )
                return candidates

        # Phase 2: Process eligible subs in small concurrent lookup batches; submit to 115/Quark serially
        batch_size = max(eff_concurrency * 2, 4)
        idx = 0
        total_eligible = len(eligible)
        while idx < total_eligible:
            if fulfilled_count >= max_actions:
                skipped_counts["deferred_rate_limit"] = skipped_counts.get("deferred_rate_limit", 0) + (total_eligible - idx)
                break
            if target_sub_id is None and scanned_count >= eff_max_scan:
                skipped_counts["deferred_scan_budget"] = skipped_counts.get("deferred_scan_budget", 0) + (total_eligible - idx)
                break

            remain_scan = (eff_max_scan - scanned_count) if target_sub_id is None else (total_eligible - idx)
            take = min(batch_size, max(1, remain_scan), total_eligible - idx)
            batch = eligible[idx : idx + take]
            idx += take

            batch_candidates = await asyncio.gather(*(_find_candidates_for_item(item) for item in batch))

            for item, candidates in zip(batch, batch_candidates):
                sub = item["sub"]
                sub_id = item["sub_id"]
                name = item["name"]
                year = item["year"]
                mtype = item["mtype"]
                rec = item["rec"]
                tried_set = item["tried_set"]
                known_eps = item["known_eps"]
                pref_group = item["pref_group"]

                if fulfilled_count >= max_actions:
                    skipped_counts["deferred_rate_limit"] = skipped_counts.get("deferred_rate_limit", 0) + 1
                    continue

                scanned_count += 1
                if not dry_run:
                    rec["last_checked_at"] = now_ts
                    rec["last_checked"] = now_iso

                if not candidates:
                    if not dry_run:
                        rec["last_miss_at"] = now_ts
                    details.append({"id": sub_id, "name": name, "status": "no_hd_match_yet"})
                    continue

                if mtype == "电视剧":
                    share_packs = [c for c in candidates if c.get("is_share_pack")]
                    magnet_cands = [c for c in candidates if not c.get("is_share_pack")]
                    tv_mode, selected, chosen_group = select_tv_candidates(
                        magnet_cands, known_episodes=known_eps, preferred_group=pref_group, max_batch=24
                    )
                    if not selected and share_packs:
                        tv_mode, selected, chosen_group = "pack", share_packs[:3], ""
                    if not selected:
                        if not dry_run:
                            rec["last_miss_at"] = now_ts
                        details.append({"id": sub_id, "name": name, "status": "no_new_episodes_yet"})
                        continue
                else:
                    tv_mode, selected, chosen_group = "movie", candidates[:3], ""

                if dry_run:
                    top = selected[0]
                    details.append(
                        {
                            "id": sub_id,
                            "name": name,
                            "status": "dry_run_match",
                            "mode": tv_mode,
                            "subgroup": chosen_group,
                            "count": len(selected) if tv_mode == "batch_episodes" else 1,
                            "episodes": [c.get("episode_num") for c in selected if c.get("episode_num") is not None],
                            "candidate_type": top["cloud_type"],
                            "candidate_title": top["title"],
                            "candidate_url": top["url"],
                        }
                    )
                    continue

                action_done = False
                last_err = ""
                if tv_mode == "batch_episodes":
                    submitted_eps: List[int] = []
                    submitted_titles: List[str] = []
                    # Submit missing episodes in chunks of 15 to 115 offline
                    for i in range(0, len(selected), 15):
                        chunk = selected[i : i + 15]
                        urls = [c["url"] for c in chunk]
                        try:
                            res = await mp_client.add_offline_tasks(urls, save_path=DEFAULT_SAVE_PATH)
                            if res.get("code", -1) == 0:
                                for c in chunk:
                                    tried_set.add(_item_key("magnet", c["url"]))
                                    if c.get("episode_num") is not None:
                                        ep_n = int(c["episode_num"])
                                        known_eps.add(ep_n)
                                        submitted_eps.append(ep_n)
                                    submitted_titles.append(c["title"])
                                action_done = True
                            else:
                                last_err = str(res.get("msg") or res)
                        except Exception as exc:
                            last_err = str(exc)
                    if action_done:
                        rec["fulfilled_at"] = now_ts
                        rec["last_miss_at"] = 0
                        rec["fulfill_mode"] = "batch_episodes"
                        if chosen_group and chosen_group != "__ungrouped__":
                            rec["preferred_group"] = chosen_group
                        rec["downloaded_episodes"] = sorted(known_eps)
                        rec["last_title"] = submitted_titles[-1] if submitted_titles else ""
                        rec["last_type"] = selected[0]["cloud_type"]
                        fulfilled_count += 1
                        details.append(
                            {
                                "id": sub_id,
                                "name": name,
                                "status": f"offline_batch_{selected[0]['cloud_type']}",
                                "subgroup": chosen_group,
                                "episodes": submitted_eps,
                                "count": len(submitted_titles),
                            }
                        )
                else:
                    for cand in selected[:3]:
                        ctype = cand["cloud_type"]
                        raw_ctype = str(cand.get("raw_cloud_type") or "magnet")
                        key = _item_key(raw_ctype, cand["url"])
                        tried_set.add(key)
                        try:
                            if ctype == "pansou_115":
                                res = await mp_client.transfer_115_share(cand["url"], pan_path=DEFAULT_SAVE_PATH)
                                ok = bool(res.get("success")) or res.get("code") == 0
                                if ok:
                                    rec["fulfilled_at"] = now_ts
                                    rec["last_miss_at"] = 0
                                    rec["fulfill_mode"] = tv_mode
                                    rec["last_title"] = cand["title"]
                                    rec["last_type"] = ctype
                                    fulfilled_count += 1
                                    action_done = True
                                    details.append(
                                        {
                                            "id": sub_id,
                                            "name": name,
                                            "status": f"transfer_115_{tv_mode}",
                                            "title": cand["title"],
                                        }
                                    )
                                    break
                                last_err = str(res.get("message") or res.get("msg") or res)
                            elif ctype == "pansou_quark":
                                insp = await quark_client.inspect_share(cand["url"])
                                if not insp.get("alive") or insp.get("verdict") != "clean_videos":
                                    last_err = f"夸克验货未通过({insp.get('verdict') or insp.get('reason')})"
                                    continue
                                media_info: Optional[Dict[str, Any]] = None
                                try:
                                    media_info = await mp_client.get_media_detail(sub)
                                except Exception:
                                    media_info = None
                                cat = infer_category_from_mp_sub(sub, media_info=media_info)
                                qres = await quark_client.transfer_share(
                                    cand["url"],
                                    category=cat,
                                    media_type=mtype,
                                    title=name,
                                    year=year,
                                )
                                if qres.get("saved"):
                                    canon_cat, _ = resolve_quark_category(cat, media_type=mtype)
                                    try:
                                        async with quark_sync_lock:
                                            await openlist_client.sync_quark_strm(only_category=canon_cat)
                                    except Exception:
                                        pass
                                    rec["fulfilled_at"] = now_ts
                                    rec["last_miss_at"] = 0
                                    rec["fulfill_mode"] = tv_mode
                                    rec["last_title"] = cand["title"]
                                    rec["last_type"] = ctype
                                    fulfilled_count += 1
                                    action_done = True
                                    details.append(
                                        {
                                            "id": sub_id,
                                            "name": name,
                                            "status": f"transfer_quark_{tv_mode}",
                                            "title": cand["title"],
                                            "quark_dir": qres.get("quark_dir"),
                                        }
                                    )
                                    break
                                last_err = str(qres)
                            else:
                                res = await mp_client.add_offline_tasks([cand["url"]], save_path=DEFAULT_SAVE_PATH)
                                if res.get("code", -1) == 0:
                                    rec["fulfilled_at"] = now_ts
                                    rec["last_miss_at"] = 0
                                    rec["fulfill_mode"] = tv_mode
                                    rec["last_title"] = cand["title"]
                                    rec["last_type"] = ctype
                                    fulfilled_count += 1
                                    action_done = True
                                    details.append(
                                        {
                                            "id": sub_id,
                                            "name": name,
                                            "status": f"offline_{tv_mode}_{ctype}",
                                            "title": cand["title"],
                                        }
                                    )
                                    break
                                last_err = str(res.get("msg") or res)
                        except Exception as exc:
                            last_err = str(exc)

                rec["tried_keys"] = list(tried_set)[-120:]
                if not action_done:
                    rec["last_miss_at"] = now_ts
                    details.append({"id": sub_id, "name": name, "status": "all_candidates_failed", "error": last_err})
                else:
                    await asyncio.sleep(0.5)

        state["last_run"] = now_iso
        state["last_summary"] = details[:30]
        state["last_stats"] = {
            "total_subs": len(mp_subs or []),
            "eligible": total_eligible,
            "scanned": scanned_count,
            "fulfilled": fulfilled_count,
            "skipped": skipped_counts,
        }
        _save_json(MP_SUB_STATE_FILE, state)
        return {
            "checked": len(details),
            "scanned": scanned_count,
            "eligible": total_eligible,
            "fulfilled": fulfilled_count,
            "skipped": skipped_counts,
            "details": details,
        }


async def check_and_organize_pending_once(path: str = DEFAULT_SAVE_PATH) -> Dict[str, Any]:
    if not (MP_API_TOKEN and MP_USERNAME and MP_PASSWORD):
        return {"triggered": False, "reason": "missing_mp_credentials"}
    items = await mp_client.list_115_dir(path)
    if not items:
        return {"triggered": False, "pending_items": 0}
    res = await mp_client.trigger_manual_transfer(path)
    return {
        "triggered": True,
        "pending_items": len(items),
        "sample": [str(it.get("name") or "") for it in items[:5]],
        "response": res,
    }


PENDING_VIDEO_EXTS = frozenset({"mkv", "mp4", "avi", "ts", "mov", "m2ts", "flv", "wmv", "rmvb", "webm", "iso"})
PENDING_JUNK_SUBDIRS = frozenset(
    {
        "sample",
        "samples",
        "proof",
        "subs",
        "subtitles",
        "featurettes",
        "extras",
        "behind the scenes",
        "deleted scenes",
        "trailers",
        "screens",
        "scans",
    }
)
PENDING_AD_VIDEO_RE = re.compile(
    r"(?:更多(?:无水印)?(?:高清|原盘|电影|蓝光|高品质|(?:电视)?剧集)|打包下载|免费下载|最新域名|关注公众号|进群防迷路|欢迎加入[^\n/\\]*粉丝|^RARBG(?:\.com)?\.)",
    re.I,
)


def extract_overwrite_skipped_pending_paths(
    history_rows: List[Dict[str, Any]], root_path: str = DEFAULT_SAVE_PATH
) -> set[str]:
    """Collect exact /待整理/... source paths that MoviePilot explicitly skipped due to existing file in library."""
    prefix = (root_path or DEFAULT_SAVE_PATH).strip().rstrip("/") + "/"
    paths: set[str] = set()
    for row in history_rows or []:
        if not isinstance(row, dict) or row.get("status"):
            continue
        err = str(row.get("errmsg") or "")
        src = str(row.get("src") or "").strip()
        if ("存在同名文件" in err or "不覆盖" in err) and src.startswith(prefix):
            paths.add(src)
    return paths


def classify_pending_115_item(
    item: Dict[str, Any],
    children: Optional[List[Dict[str, Any]]],
    dup_src_paths: set[str],
    now_ts: float,
    min_age_sec: int,
    root_path: str = DEFAULT_SAVE_PATH,
) -> Tuple[str, str]:
    """Classify one top-level /待整理 item into a safe cleanup bucket without ever touching fresh or unrecognized real media."""
    root = (root_path or DEFAULT_SAVE_PATH).strip().rstrip("/") or "/待整理"
    name = str(item.get("name") or "").strip()
    path = str(item.get("path") or "").strip()
    norm_path = path.rstrip("/")
    if not norm_path.startswith(root + "/") or ".." in norm_path.split("/"):
        return ("protected_path", "outside_pending_root")

    try:
        mt = float(item.get("modify_time") or 0.0)
    except (TypeError, ValueError):
        mt = 0.0
    if mt > 0 and (now_ts - mt) < max(0, int(min_age_sec)):
        return ("protected_recent", f"age={int(now_ts - mt)}s")

    if str(item.get("type") or "") == "file":
        if path in dup_src_paths:
            return ("delete_dup", "overwrite_skipped_file")
        ext = str(item.get("extension") or "").strip().lower()
        if not ext and "." in name:
            ext = name.rsplit(".", 1)[-1].lower()
        if ext not in PENDING_VIDEO_EXTS or PENDING_AD_VIDEO_RE.search(name):
            return ("delete_ad_or_junk", "junk_or_ad_file")
        return ("keep_video", "top_level_video")

    if children is None:
        return ("keep_error", "children_unavailable")
    if not children:
        return ("delete_empty", "empty_dir")

    subdirs = [c for c in children if isinstance(c, dict) and str(c.get("type") or "") == "dir"]
    files = [c for c in children if isinstance(c, dict) and str(c.get("type") or "") == "file"]
    non_junk_subdirs = [
        d for d in subdirs if str(d.get("name") or "").strip().lower() not in PENDING_JUNK_SUBDIRS
    ]
    if non_junk_subdirs:
        return ("keep_nested", f"subdirs={len(non_junk_subdirs)}")

    real_vids: List[Dict[str, Any]] = []
    for f in files:
        fname = str(f.get("name") or "")
        ext = str(f.get("extension") or "").strip().lower()
        if not ext and "." in fname:
            ext = fname.rsplit(".", 1)[-1].lower()
        if ext in PENDING_VIDEO_EXTS and not PENDING_AD_VIDEO_RE.search(fname):
            real_vids.append(f)

    if not real_vids:
        return ("delete_ad_or_sample", f"files={len(files)},junk_subdirs={len(subdirs)}")

    if dup_src_paths and all(str(v.get("path") or "").strip() in dup_src_paths for v in real_vids):
        return ("delete_dup", f"all_{len(real_vids)}_vids_overwrite_skipped")

    return ("keep_video", f"real_vids={len(real_vids)}")


async def cleanup_pending_115_once(
    path: str = DEFAULT_SAVE_PATH,
    dry_run: bool = False,
    min_age_minutes: Optional[int] = None,
    max_delete: Optional[int] = None,
) -> Dict[str, Any]:
    """Safely auto-clean empty dirs, ad/Sample-only shells, and confirmed overwrite-skipped dups inside 115 /待整理."""
    async with pending_cleanup_lock:
        if not (MP_API_TOKEN and MP_USERNAME and MP_PASSWORD):
            return {"ok": False, "skipped": "缺少 MoviePilot 凭据（MP_API_TOKEN/MP_USERNAME/MP_PASSWORD）"}

        root = (path or DEFAULT_SAVE_PATH).strip().rstrip("/") or "/待整理"
        if root != DEFAULT_SAVE_PATH.rstrip("/") and root != "/待整理":
            raise ValueError(f"安全拦截：自动清理仅允许作用于 {DEFAULT_SAVE_PATH}（收到 {path}）")

        age_min = PENDING_CLEANUP_MIN_AGE_MINUTES if min_age_minutes is None else max(0, int(min_age_minutes))
        del_cap = PENDING_CLEANUP_MAX_DELETE_PER_RUN if max_delete is None else max(1, min(int(max_delete), 300))
        now_ts = time.time()
        now_iso = datetime.now(timezone.utc).isoformat()

        history_rows = await mp_client.list_transfer_history_pages(pages=5, count=100)
        dup_src_paths = extract_overwrite_skipped_pending_paths(history_rows, root_path=root)
        pending_items = await mp_client.list_115_dir(root)

        sem = asyncio.Semaphore(3)

        async def _inspect_and_classify(item: Dict[str, Any]) -> Tuple[str, str, Dict[str, Any]]:
            if str(item.get("type") or "") != "dir":
                kind, note = classify_pending_115_item(item, None, dup_src_paths, now_ts, age_min * 60, root_path=root)
                return (kind, note, item)
            # Check age/path fast before hitting 115 API for children
            try:
                mt = float(item.get("modify_time") or 0.0)
            except (TypeError, ValueError):
                mt = 0.0
            if mt > 0 and (now_ts - mt) < age_min * 60:
                return ("protected_recent", f"age={int(now_ts - mt)}s", item)
            async with sem:
                try:
                    kids = await mp_client.list_115_dir(fileitem=item)
                except Exception as exc:
                    return ("keep_error", str(exc)[:100], item)
            kind, note = classify_pending_115_item(item, kids, dup_src_paths, now_ts, age_min * 60, root_path=root)
            return (kind, note, item)

        classified = await asyncio.gather(*(_inspect_and_classify(it) for it in pending_items if isinstance(it, dict)))

        counts: Dict[str, int] = {}
        candidates: List[Tuple[str, str, Dict[str, Any]]] = []
        delete_kinds = {"delete_empty", "delete_ad_or_sample", "delete_ad_or_junk", "delete_dup"}
        for kind, note, item in classified:
            counts[kind] = counts.get(kind, 0) + 1
            if kind in delete_kinds:
                candidates.append((kind, note, item))

        deleted = 0
        failed = 0
        deleted_samples: List[Dict[str, str]] = []
        if not dry_run:
            for kind, note, item in candidates[:del_cap]:
                try:
                    res = await mp_client.delete_115_pending_item(item, allowed_root=root)
                    ok = True if not isinstance(res, dict) else bool(res.get("success", True))
                    if ok:
                        deleted += 1
                        if len(deleted_samples) < 20:
                            deleted_samples.append({"name": str(item.get("name") or ""), "reason": kind, "detail": note})
                    else:
                        failed += 1
                except Exception as exc:
                    failed += 1
                    logger.debug("Pending cleanup delete failed for %s: %s", item.get("name"), exc)
        else:
            deleted_samples = [
                {"name": str(item.get("name") or ""), "reason": kind, "detail": note}
                for kind, note, item in candidates[:20]
            ]

        summary = {
            "ok": True,
            "dry_run": bool(dry_run),
            "path": root,
            "min_age_minutes": age_min,
            "scanned": len(classified),
            "eligible_to_delete": len(candidates),
            "deleted": deleted,
            "failed": failed,
            "remaining_estimate": max(0, len(classified) - deleted),
            "counts": counts,
            "samples": deleted_samples,
            "ran_at": now_iso,
        }
        if not dry_run:
            _save_json(PENDING_CLEANUP_STATE_FILE, {"last_run": now_iso, "last_summary": summary})
        return summary


def _scan_local_strms(keyword: str, limit: int = 15) -> Dict[str, Any]:
    """Find matching .strm files under STRM_MEDIA_ROOT and classify source (115 vs quark)."""
    norm_kw = _norm_text(keyword)
    if not norm_kw or not STRM_MEDIA_ROOT.exists():
        return {"count": 0, "sources": {}, "samples": []}
    matched: List[str] = []
    sources: Dict[str, int] = {}
    for p in STRM_MEDIA_ROOT.rglob("*.strm"):
        try:
            rel = p.relative_to(STRM_MEDIA_ROOT).as_posix()
        except Exception:
            rel = str(p)
        if norm_kw not in _norm_text(rel):
            continue
        src = "other"
        try:
            content = p.read_text(encoding="utf-8", errors="ignore").strip()
            if "P115StrmHelper" in content or "115" in content:
                src = "115"
            elif "/d/quark/" in content or "quark" in content:
                src = "quark"
        except Exception:
            pass
        sources[src] = sources.get(src, 0) + 1
        if len(matched) < limit:
            matched.append(rel)
    return {"count": sum(sources.values()), "sources": sources, "samples": matched}


def _diagnose_pipeline(
    keyword: str,
    subs: List[Dict[str, Any]],
    offline: List[Dict[str, Any]],
    pending: List[Dict[str, Any]],
    succeeded: List[Dict[str, Any]],
    failed: List[Dict[str, Any]],
    local_strm: Dict[str, Any],
    emby_summary: Dict[str, Any],
) -> Tuple[str, str, str]:
    emby_ready = bool(emby_summary.get("ready_to_play"))
    strm_count = int(local_strm.get("count") or 0)
    if emby_ready:
        detail = f"电影 {emby_summary['movies']} 部 / 剧集 {emby_summary['series']} 部 / 分集 {emby_summary['episodes']} 集"
        if failed:
            return (
                "emby_partial_with_failures",
                f"✅ Emby 已可观看（{detail}），但另有 {len(failed)} 条整理失败记录停留在 115:/待整理",
                "已入库部分可直接观看；若缺集/缺剧场版，可查看 failed_samples 或在 MoviePilot 历史记录手动识别。",
            )
        return (
            "emby_ready",
            f"✅ 已入库 Emby，可直接观看（{detail}）",
            "直接在 Emby 或播放器里播放即可。",
        )
    if strm_count > 0:
        return (
            "strm_ready_waiting_emby",
            f"⏳ 已生成 {strm_count} 个本地 .strm 文件，但 Emby 暂未搜到对应条目",
            "等待 Emby 实时监视生效，或调用 sync_quark_strm / 在 Emby 手动刷新媒体库。",
        )
    if failed and pending:
        return (
            "transfer_failed_in_pending",
            f"⚠️ 卡在识别整理阶段：有 {len(failed)} 条整理失败记录，文件仍停在 115:/待整理（{len(pending)} 项）",
            "常见原因是文件名缺少清晰年份或剧名，请在 MoviePilot「历史记录 → 整理记录」点手动识别，或重新搜索标准命名资源。",
        )
    if pending:
        return (
            "waiting_organize",
            f"⏳ 文件已到达 115:/待整理（{len(pending)} 项），等待自动整理入库",
            "后台每 15 分钟自动整理一次；想立刻入库可调用 manage_mp_subscriptions(action='organize_now')。",
        )
    if offline:
        failed_off = [t for t in offline if str(t.get("status")) == "-1"]
        active_off = [t for t in offline if str(t.get("status")) in ("0", "1")]
        if failed_off and not active_off:
            return (
                "offline_failed",
                f"❌ 115 离线下载失败（{len(failed_off)} 条任务返回 status=-1，通常是死种或版权拦截）",
                "请换极影会/公开 BT 的另一条磁力重新离线，或手动粘贴夸克/115 分享链接转存。",
            )
        return (
            "offline_downloading",
            f"⏳ 正在 115 离线下载中（匹配 {len(offline)} 条任务）",
            "等待离线完成后会自动进入 115:/待整理 并整理入库；可在 MoviePilot「115网盘STRM助手 → 离线下载」查看实时进度。",
        )
    if subs:
        return (
            "subscribed_searching",
            f"🔍 已在 MoviePilot 订阅列表（{len(subs)} 条），等待自动搜源转存",
            "后台每小时先查极影会/蜜柑/DMHY/Nyaa 与 SeedHub 纯净源；未命中时再由 PanSou 严格校验兜底（115分享 → 磁力 → 夸克），也可直接让我现在搜片转存。",
        )
    return (
        "not_found",
        f"❌ 全链路暂未发现与「{keyword}」相关的订阅、转存、STRM 或 Emby 记录",
        "可以直接告诉我片名，我先帮你用 PanSou 搜片再转存入库。",
    )


async def check_media_pipeline(keyword: str) -> Dict[str, Any]:
    """Inspect a title across the full pipeline: MP Sub -> 115 Offline -> /待整理 -> Transfer History -> STRM -> Emby."""
    kw = keyword.strip()
    if not kw:
        raise ValueError("keyword 不能为空")
    norm_kw = _norm_text(kw)
    stage_errors: Dict[str, str] = {}

    # 1. MoviePilot subscriptions + local state
    matched_subs: List[Dict[str, Any]] = []
    if MP_API_TOKEN:
        try:
            mp_state = _load_json(MP_SUB_STATE_FILE, {"subs": {}})
            sub_records = mp_state.get("subs") or {}
            for s in await mp_client.list_subscribes():
                sname = str(s.get("name") or "")
                if norm_kw in _norm_text(sname):
                    rec = sub_records.get(str(s.get("id"))) or {}
                    matched_subs.append(
                        {
                            "id": s.get("id"),
                            "name": sname,
                            "year": s.get("year"),
                            "type": s.get("type"),
                            "season": s.get("season"),
                            "state": s.get("state"),
                            "total_episode": s.get("total_episode"),
                            "lack_episode": s.get("lack_episode"),
                            "last_auto_type": rec.get("last_type"),
                            "last_auto_title": rec.get("last_title"),
                            "last_checked": rec.get("last_checked"),
                        }
                    )
        except Exception as exc:
            stage_errors["mp_subscriptions"] = str(exc)

    # 2. 115 offline tasks
    matched_offline: List[Dict[str, Any]] = []
    if MP_USERNAME and MP_PASSWORD:
        try:
            off_resp = await mp_client.list_offline_tasks(limit=30)
            tasks = (off_resp.get("data") or {}).get("tasks") if isinstance(off_resp.get("data"), dict) else off_resp.get("data")
            if isinstance(tasks, list):
                for t in tasks:
                    tname = str(t.get("name") or t.get("url") or "")
                    if norm_kw in _norm_text(tname):
                        matched_offline.append(
                            {
                                "name": tname,
                                "status": t.get("status"),
                                "status_text": format_115_offline_status(t.get("status")),
                                "percent": t.get("percentDone") or t.get("percent"),
                            }
                        )
        except Exception as exc:
            stage_errors["offline_115"] = str(exc)

    # 3. 115 /待整理 pending items
    matched_pending: List[Dict[str, Any]] = []
    if MP_API_TOKEN:
        try:
            for it in await mp_client.list_115_dir(DEFAULT_SAVE_PATH):
                iname = str(it.get("name") or "")
                if norm_kw in _norm_text(iname):
                    matched_pending.append(
                        {
                            "name": iname,
                            "type": it.get("type"),
                            "size": _format_size(int(it.get("size") or 0)),
                        }
                    )
        except Exception as exc:
            stage_errors["pending_115"] = str(exc)

    # 4. MoviePilot transfer history (succeeded vs failed)
    succeeded_hist: List[Dict[str, Any]] = []
    failed_hist: List[Dict[str, Any]] = []
    if MP_API_TOKEN:
        try:
            hist = await mp_client.search_transfer_history(title=kw, count=50)
            for h in hist:
                entry = {
                    "date": h.get("date"),
                    "title": h.get("title"),
                    "se": f"{h.get('seasons') or ''}{h.get('episodes') or ''}",
                    "src": h.get("src"),
                    "dest": h.get("dest"),
                    "errmsg": h.get("errmsg") or "",
                }
                if h.get("status"):
                    succeeded_hist.append(entry)
                else:
                    failed_hist.append(entry)
        except Exception as exc:
            stage_errors["transfer_history"] = str(exc)

    # 5. Local .strm files
    local_strm = _scan_local_strms(kw)

    # 6. Emby library items
    emby_summary: Dict[str, Any] = {
        "ready_to_play": False,
        "movies": 0,
        "series": 0,
        "episodes": 0,
        "samples": [],
    }
    if EMBY_API_KEY:
        try:
            eitems = await emby_client.search_items(kw, limit=30)
            for it in eitems:
                itype = str(it.get("Type") or "")
                if itype == "Movie":
                    emby_summary["movies"] += 1
                elif itype == "Series":
                    emby_summary["series"] += 1
                elif itype == "Episode":
                    emby_summary["episodes"] += 1
                if len(emby_summary["samples"]) < 8:
                    ticks = int(it.get("RunTimeTicks") or 0)
                    emby_summary["samples"].append(
                        {
                            "type": itype,
                            "name": it.get("Name"),
                            "year": it.get("ProductionYear"),
                            "duration_min": round(ticks / 600_000_000, 1) if ticks > 0 else None,
                            "path": it.get("Path"),
                        }
                    )
            emby_summary["ready_to_play"] = (
                emby_summary["movies"] + emby_summary["series"] + emby_summary["episodes"]
            ) > 0
        except Exception as exc:
            stage_errors["emby"] = str(exc)

    stage, diagnosis, suggested_action = _diagnose_pipeline(
        kw,
        matched_subs,
        matched_offline,
        matched_pending,
        succeeded_hist,
        failed_hist,
        local_strm,
        emby_summary,
    )
    return {
        "keyword": kw,
        "current_stage": stage,
        "diagnosis": diagnosis,
        "suggested_action": suggested_action,
        "stages": {
            "1_mp_subscriptions": matched_subs[:10],
            "2_offline_115": matched_offline[:10],
            "3_pending_115": matched_pending[:10],
            "4_transfer_history": {
                "succeeded_count": len(succeeded_hist),
                "failed_count": len(failed_hist),
                "recent_succeeded": succeeded_hist[:5],
                "recent_failed": failed_hist[:5],
            },
            "5_local_strm": local_strm,
            "6_emby": emby_summary,
        },
        "errors": stage_errors,
    }


_MEDIA_SOURCE_ALIASES = {
    "tmdb": "themoviedb",
    "themoviedb": "themoviedb",
    "douban": "douban",
    "bangumi": "bangumi",
    "anilist": "anilist",
    "imdb": "imdb",
    "tvdb": "tvdb",
}


def _normalize_rank_media_type(raw: Any) -> str:
    value = str(raw or "").strip().lower()
    if value in ("电视剧", "剧集", "动漫", "动画", "tv", "series", "anime"):
        return "电视剧"
    return "电影"


def _normalize_rank_media_source(raw: Any) -> str:
    value = str(raw or "").strip().lower()
    return _MEDIA_SOURCE_ALIASES.get(value, value)


def _ranking_identity_keys(source: str, media_id: str) -> List[str]:
    src = _normalize_rank_media_source(source)
    mid = str(media_id or "").strip()
    if not src or not mid:
        return []
    keys = [f"id:{src}:{mid}"]
    if src == "themoviedb":
        keys.append(f"tmdb:{mid}")
    elif src == "douban":
        keys.append(f"douban:{mid}")
    elif src == "bangumi":
        keys.append(f"bangumi:{mid}")
    return keys


def _ranking_base_key(title: str, media_type: str, year: str) -> str:
    return f"title:{media_type}:{_norm_text(title)}:{str(year or '').strip()}"


def _strip_ranking_season_suffix(title: str) -> str:
    cleaned = re.sub(
        r"(?i)\s*(?:第\s*[0-9一二三四五六七八九十]{1,3}\s*[季部]|S(?:EASON)?\s*0?\d{1,2}|Season\s*\d{1,2})\s*$",
        "",
        str(title or "").strip(),
    ).strip()
    return cleaned or str(title or "").strip()


RANKING_SPECIAL_RE = re.compile(
    r"(?:首映礼|颁奖礼|颁奖典礼|晚会|春晚|跨年晚会|跨年演唱会|跨年盛典|演唱会|音乐会|巡演|巡回演出|幕后|花絮|特辑|"
    r"特别节目|特别篇|先导片|预告片?|彩蛋|回顾|盛典|嘉年华|红毯|发布会|圣诞大游行|短视频|"
    r"开心锤锤|\b(?:premiere|parade|awards?|ceremony|concert|tour|special|making\s+of|"
    r"behind\s+the\s+scenes|featurette|recap|preview|trailer|gala|countdown)\b)",
    re.I,
)
CN_PLATFORM_TITLE_SUFFIX_RE = re.compile(
    r"(?:\s*[\[\(（【]\s*(?:普通话版?|国语版?|粤语版?|日语版?|中文版?|英文版?|方言版?|4K|杜比|臻彩)[^\]\)）】]{0,12}[\]\)）】]"
    r"|\s+(?:普通话版?|国语版?|粤语版?|日语版?))+\s*$",
    re.I,
)
QQ_VIDEO_PAGE_API = "https://pbaccess.video.qq.com/trpc.vector_layout.page_view.PageService/getPage?video_appid=3000010"
IQIYI_RECOMMEND_API = "https://pcw-api.iqiyi.com/search/recommend/list"


def _clean_cn_platform_title(title: str) -> str:
    cleaned = CN_PLATFORM_TITLE_SUFFIX_RE.sub("", str(title or "").strip()).strip()
    return cleaned or str(title or "").strip()


def _parse_ranking_release_date(raw_date: Any, fallback_year: str = "") -> Optional[datetime]:
    """Parse YYYY-MM-DD / YYYY.MM.DD / YYYY-MM / MM.DD release dates into UTC midnight datetime."""
    s = str(raw_date or "").strip()
    if not s:
        return None
    m_full = re.search(r"\b((?:19|20)\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})\b", s)
    if m_full:
        try:
            return datetime(int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3)), tzinfo=timezone.utc)
        except ValueError:
            return None
    m_ym = re.search(r"\b((?:19|20)\d{2})[-/.年](\d{1,2})(?!\d)", s)
    if m_ym:
        try:
            return datetime(int(m_ym.group(1)), int(m_ym.group(2)), 1, tzinfo=timezone.utc)
        except ValueError:
            return None
    m_md = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})", s)
    if m_md and fallback_year and re.fullmatch(r"(?:19|20)\d{2}", fallback_year):
        try:
            return datetime(int(fallback_year), int(m_md.group(1)), int(m_md.group(2)), tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _is_special_ranking_item(title: str, season: Optional[int] = None, description: str = "") -> bool:
    """Return True if a ranking entry is a special/premiere/parade/event/short-skit rather than a feature film or TV season."""
    if season is not None and int(season) == 0:
        return True
    t = str(title or "").strip()
    if not t:
        return True
    if RANKING_SPECIAL_RE.search(t):
        return True
    if is_non_feature_media(t):
        return True
    desc = str(description or "")
    if "原创搞笑短视频" in desc or "微短剧" in desc:
        return True
    return False


def _ranking_filter_reason(
    item: Dict[str, Any],
    today: Optional[datetime] = None,
    exclude_specials: bool = RANK_SYNC_EXCLUDE_SPECIALS,
    exclude_unreleased: bool = RANK_SYNC_EXCLUDE_UNRELEASED,
) -> Optional[str]:
    """Return skip reason ('special' or 'unreleased') if a normalized ranking item should be excluded, else None."""
    now_day = (today or datetime.now(timezone.utc)).replace(hour=0, minute=0, second=0, microsecond=0)
    if exclude_specials and _is_special_ranking_item(
        str(item.get("title") or ""),
        season=item.get("season"),
        description=str(item.get("description") or ""),
    ):
        return "special"
    if exclude_unreleased:
        if item.get("is_advance"):
            return "unreleased"
        if item.get("type") == "电视剧" and item.get("latest_order") is not None:
            try:
                if int(item["latest_order"]) <= 0:
                    return "unreleased"
            except (TypeError, ValueError):
                pass
        rd = _parse_ranking_release_date(item.get("release_date"), fallback_year=str(item.get("year") or ""))
        if rd is not None and rd > now_day:
            return "unreleased"
        yr = str(item.get("year") or "").strip()
        if yr.isdigit() and int(yr) > now_day.year:
            return "unreleased"
    return None


def _interleave_ranking_sources(by_source: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Round-robin interleave items across ranking sources so domestic/foreign/movie/TV/anime share quota evenly."""
    out: List[Dict[str, Any]] = []
    if not by_source:
        return out
    max_len = max((len(lst) for lst in by_source), default=0)
    for idx in range(max_len):
        for lst in by_source:
            if idx < len(lst):
                out.append(lst[idx])
    return out


async def fetch_iqiyi_ranking(channel_id: int, media_type: str, count: int = 30) -> List[Dict[str, Any]]:
    """Fetch iQIYI public hot ranking list (channel 1=movie, 2=tv, 4=anime)."""
    ret_num = max(5, min(int(count or 30), 50))
    headers = {**BROWSER_HEADERS, "Referer": "https://www.iqiyi.com/"}
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        resp = await client.get(
            IQIYI_RECOMMEND_API,
            headers=headers,
            params={"channel_id": channel_id, "data_type": 1, "mode": 11, "page_id": 1, "ret_num": ret_num},
        )
        resp.raise_for_status()
        body = resp.json()
    rows = (body.get("data") or {}).get("list") or []
    out: List[Dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        raw_name = str(r.get("name") or r.get("title") or "").strip()
        title = _clean_cn_platform_title(raw_name)
        if not title:
            continue
        period = str(r.get("period") or r.get("releaseDate") or "").strip()
        ym = YEAR_RE.search(period)
        year = ym.group(1) if ym else ""
        out.append(
            {
                "title": title,
                "type": media_type,
                "year": year,
                "release_date": period,
                "description": str(r.get("description") or "").strip(),
                "is_advance": bool(r.get("isAdvance")),
                "latest_order": r.get("latestOrder") if media_type == "电视剧" else None,
                "needs_media_resolve": True,
            }
        )
    return out


async def fetch_qq_video_ranking(channel_id: str, media_type: str, count: int = 30) -> List[Dict[str, Any]]:
    """Fetch Tencent Video public hot/new ranking list (100113=tv, 100173=movie, 100119=anime)."""
    sorts = ("75", "79") if channel_id in ("100113", "100173") else ("75", "21")
    headers = {
        **BROWSER_HEADERS,
        "Content-Type": "application/json",
        "Origin": "https://v.qq.com",
        "Referer": "https://v.qq.com/",
    }
    raw_items: List[Dict[str, Any]] = []
    seen_titles: set[str] = set()
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        for sort_val in sorts:
            payload = {
                "page_context": {"page_index": "1"},
                "page_params": {
                    "page_id": "channel_list_second_page",
                    "page_type": "operation",
                    "channel_id": channel_id,
                    "filter_params": f"sort={sort_val}",
                    "page": "0",
                },
                "page_bypass_params": {
                    "params": {
                        "page_id": "channel_list_second_page",
                        "page_type": "operation",
                        "channel_id": channel_id,
                        "filter_params": f"sort={sort_val}",
                        "caller_id": "3000010",
                        "platform_id": "2",
                        "data_mode": "default",
                        "user_mode": "default",
                    },
                    "scene": "operation",
                    "app_version": "",
                },
            }
            resp = await client.post(QQ_VIDEO_PAGE_API, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()
            for card in (body.get("data") or {}).get("CardList") or []:
                for child in ((card.get("children_list") or {}).get("list") or {}).get("cards") or []:
                    p = child.get("params") or {}
                    raw_title = str(p.get("title") or p.get("second_title") or "").strip()
                    title = _clean_cn_platform_title(raw_title)
                    if not title:
                        continue
                    norm_k = _norm_text(title)
                    if norm_k in seen_titles:
                        continue
                    pub_date = str(p.get("publish_date") or "").strip()
                    timelong = str(p.get("timelong") or "").strip()
                    # Upcoming/placeholder entries on Tencent Video lack both publish_date and episode/duration info
                    is_adv = (not pub_date and not timelong) or ("即将" in timelong) or ("预告" in timelong)
                    ym = YEAR_RE.search(pub_date)
                    year = ym.group(1) if ym else ""
                    seen_titles.add(norm_k)
                    raw_items.append(
                        {
                            "title": title,
                            "type": media_type,
                            "year": year,
                            "release_date": pub_date,
                            "description": str(p.get("second_title") or "").strip(),
                            "is_advance": is_adv,
                            "needs_media_resolve": True,
                        }
                    )
                    if len(raw_items) >= max(5, min(int(count or 30), 60)):
                        return raw_items
    return raw_items


def _normalize_ranking_item(item: Any, source_name: str = "", source_label: str = "") -> Optional[Dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    title = _clean_cn_platform_title(str(item.get("title") or item.get("name") or "").strip())
    if not title:
        return None
    media_type = _normalize_rank_media_type(item.get("type") or item.get("media_type"))
    release_date = ""
    for k in ("release_date", "first_air_date", "premiere", "period", "publish_date"):
        v = str(item.get(k) or "").strip()
        if v:
            release_date = v
            break
    year = str(item.get("year") or "").strip()
    if not re.fullmatch(r"(?:19|20)\d{2}", year):
        date_text = " ".join(
            str(item.get(k) or "") for k in ("release_date", "first_air_date", "title_year", "premiere", "period", "publish_date")
        )
        ym = YEAR_RE.search(date_text)
        year = ym.group(1) if ym else ""
    try:
        raw_season = item.get("season")
        season_num = int(raw_season) if raw_season not in (None, "") else None
    except (TypeError, ValueError):
        season_num = None
    season = season_num if (media_type == "电视剧" and season_num is not None and season_num >= 0) else None

    source = ""
    media_id = ""
    raw_source = _normalize_rank_media_source(item.get("media_source"))
    raw_media_id = str(item.get("media_id") or "").strip()
    if raw_source and raw_media_id:
        source, media_id = raw_source, raw_media_id
    elif item.get("tmdb_id"):
        source, media_id = "themoviedb", str(item["tmdb_id"])
    elif item.get("douban_id"):
        source, media_id = "douban", str(item["douban_id"])
    elif item.get("bangumi_id"):
        source, media_id = "bangumi", str(item["bangumi_id"])

    id_keys: List[str] = []
    if source and media_id:
        id_keys.extend(_ranking_identity_keys(source, media_id))
    if item.get("tmdb_id"):
        id_keys.append(f"tmdb:{item['tmdb_id']}")
    if item.get("douban_id"):
        id_keys.append(f"douban:{item['douban_id']}")
    if item.get("bangumi_id"):
        id_keys.append(f"bangumi:{item['bangumi_id']}")
    base = _ranking_base_key(title, media_type, year)
    primary = id_keys[0] if id_keys else (f"{base}:s{season}" if (season and season > 0) else base)
    payload: Dict[str, Any] = {"name": title, "type": media_type}
    if year:
        payload["year"] = year
    if season and season > 0:
        payload["season"] = season
    if source and media_id:
        payload["media_source"] = source
        payload["media_id"] = media_id
    return {
        "title": title,
        "year": year,
        "type": media_type,
        "season": season,
        "release_date": release_date,
        "description": str(item.get("description") or item.get("overview") or "").strip(),
        "is_advance": bool(item.get("is_advance")),
        "latest_order": item.get("latest_order"),
        "needs_media_resolve": bool(item.get("needs_media_resolve")) or (not source and not media_id),
        "source": source,
        "media_id": media_id,
        "id_keys": list(dict.fromkeys(id_keys)),
        "base": base,
        "primary": primary,
        "ranking_source": source_name,
        "ranking_label": source_label,
        "payload": payload,
    }


def _build_ranking_known_index(
    subscriptions: List[Dict[str, Any]], library_items: List[Dict[str, Any]]
) -> Dict[str, set[str]]:
    known: Dict[str, set[str]] = {
        "ids": set(),
        "titles": set(),
        "seasons": set(),
        "anysub": set(),
        "lib_titles": set(),
        "lib_series_titles": set(),
    }
    for sub in subscriptions or []:
        if not isinstance(sub, dict):
            continue
        name = str(sub.get("name") or sub.get("title") or "").strip()
        if not name:
            continue
        year = str(sub.get("year") or "").strip()
        media_type = _normalize_rank_media_type(sub.get("type"))
        base = _ranking_base_key(name, media_type, year)
        known["titles"].add(base)
        source = _normalize_rank_media_source(sub.get("media_source"))
        media_id = str(sub.get("media_id") or "").strip()
        if source and media_id:
            known["ids"].update(_ranking_identity_keys(source, media_id))
        for field, label in (("tmdb_id", "tmdb"), ("douban_id", "douban"), ("bangumi_id", "bangumi")):
            if sub.get(field):
                known["ids"].add(f"{label}:{sub[field]}")
        if media_type == "电视剧":
            try:
                season_num = int(sub.get("season")) if sub.get("season") not in (None, "") else 0
            except (TypeError, ValueError):
                season_num = 0
            if season_num > 0:
                known["seasons"].add(f"{base}:s{season_num}")
            else:
                known["anysub"].add(base)

    for item in library_items or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or item.get("OriginalTitle") or "").strip()
        if not name:
            continue
        media_type = "电视剧" if str(item.get("Type") or "").lower() == "series" else "电影"
        year = str(item.get("ProductionYear") or "").strip()
        base = _ranking_base_key(name, media_type, year)
        known["lib_titles"].add(base)
        known["titles"].add(base)
        if media_type == "电视剧":
            known["lib_series_titles"].add(_norm_text(_strip_ranking_season_suffix(name)))
        providers = item.get("ProviderIds") or {}
        if isinstance(providers, dict):
            for provider, value in providers.items():
                if not value:
                    continue
                label = str(provider).strip().lower()
                if label in ("tmdb", "themoviedb"):
                    label = "tmdb"
                elif label == "douban":
                    label = "douban"
                elif label == "bangumi":
                    label = "bangumi"
                known["ids"].add(f"{label}:{str(value).strip()}")
    return known


def _ranking_is_known(normalized: Dict[str, Any], known: Dict[str, set[str]]) -> bool:
    if any(key in known["ids"] for key in normalized.get("id_keys") or []):
        return True
    base = normalized["base"]
    if base in known["lib_titles"]:
        return True
    if normalized["type"] == "电影":
        return base in known["titles"]
    if _norm_text(_strip_ranking_season_suffix(normalized["title"])) in known["lib_series_titles"]:
        return True
    season = normalized.get("season")
    if season:
        return f"{base}:s{season}" in known["seasons"] or base in known["anysub"]
    return base in known["titles"]


def _mark_ranking_known(normalized: Dict[str, Any], known: Dict[str, set[str]]) -> None:
    known["ids"].update(normalized.get("id_keys") or [])
    known["titles"].add(normalized["base"])
    if normalized["type"] == "电视剧":
        if normalized.get("season"):
            known["seasons"].add(f"{normalized['base']}:s{normalized['season']}")
        else:
            known["anysub"].add(normalized["base"])


async def fetch_ranking_source_rows(source_name: str, count: int = RANK_SYNC_SOURCE_COUNT) -> List[Dict[str, Any]]:
    """Dispatch ranking source fetch across Tencent Video, iQIYI, and MoviePilot built-in Douban/TMDB lists."""
    if source_name == "qq_tv_hot":
        return await fetch_qq_video_ranking("100113", "电视剧", count=count)
    if source_name == "qq_movie_hot":
        return await fetch_qq_video_ranking("100173", "电影", count=count)
    if source_name == "qq_anime_hot":
        return await fetch_qq_video_ranking("100119", "电视剧", count=count)
    if source_name == "iqiyi_tv_hot":
        return await fetch_iqiyi_ranking(2, "电视剧", count=count)
    if source_name == "iqiyi_movie_hot":
        return await fetch_iqiyi_ranking(1, "电影", count=count)
    if source_name == "iqiyi_anime_hot":
        return await fetch_iqiyi_ranking(4, "电视剧", count=count)
    params: Dict[str, Any] = {"page": 1}
    if source_name != "tmdb_trending":
        params["count"] = count
    return await mp_client.get_ranking(source_name, params=params)


async def rank_sync_once(dry_run: bool = False, retry_failed: bool = False) -> Dict[str, Any]:
    """Daily ranking-driven import (Tencent/iQIYI/Douban/TMDB): filters specials & unreleased titles, dedupes, and creates missing subscriptions."""
    async with rank_sync_lock:
        if not (MP_API_TOKEN and MP_USERNAME and MP_PASSWORD):
            return {
                "ok": False,
                "error": "缺少 MoviePilot 凭据（MP_API_TOKEN/MP_USERNAME/MP_PASSWORD）",
                "dry_run": dry_run,
            }
        state = _load_json(RANK_SYNC_STATE_FILE, {})
        if not isinstance(state, dict):
            state = {}
        seen = dict(state.get("seen") or {}) if isinstance(state.get("seen"), dict) else {}
        initialized = bool(state.get("initialized"))
        mode = "incremental" if initialized else "initial"
        limit = RANK_SYNC_DAILY_LIMIT if initialized else RANK_SYNC_INITIAL_LIMIT
        errors: List[str] = []
        source_counts: Dict[str, int] = {}
        per_source_items: List[List[Dict[str, Any]]] = []

        for source_name, source_label, _kind in RANK_SYNC_SOURCES:
            try:
                rows = await fetch_ranking_source_rows(source_name, count=RANK_SYNC_SOURCE_COUNT)
                source_counts[source_name] = len(rows)
                bucket: List[Dict[str, Any]] = []
                for row in rows:
                    normalized = _normalize_ranking_item(row, source_name, source_label)
                    if normalized:
                        bucket.append(normalized)
                if bucket:
                    per_source_items.append(bucket)
            except Exception as exc:
                source_counts[source_name] = 0
                errors.append(f"{source_name}: {exc}")
                logger.warning("Ranking source %s failed: %s", source_name, exc)

        # Interleave across all sources so Tencent/iQIYI/Douban/TMDB & movie/TV/anime share quota evenly
        interleaved = _interleave_ranking_sources(per_source_items)
        unique: Dict[str, Dict[str, Any]] = {}
        seen_bases: set[str] = set()
        for item in interleaved:
            if item["primary"] in unique or item["base"] in seen_bases:
                continue
            unique[item["primary"]] = item
            seen_bases.add(item["base"])
        candidates = list(unique.values())

        # Without the current subscription list we cannot safely dedupe; abort instead of creating duplicates.
        try:
            subscriptions = await mp_client.list_subscribes()
        except Exception as exc:
            return {
                "ok": False,
                "error": f"读取 MoviePilot 订阅列表失败：{exc}",
                "dry_run": dry_run,
                "mode": mode,
                "sources": source_counts,
                "errors": errors + [str(exc)],
            }
        try:
            library_items = await emby_client.list_library_items()
        except Exception as exc:
            if EMBY_API_KEY:
                return {
                    "ok": False,
                    "error": f"读取 Emby 媒体库失败，已中止以避免重复订阅：{exc}",
                    "dry_run": dry_run,
                    "mode": mode,
                    "sources": source_counts,
                    "errors": errors + [str(exc)],
                }
            library_items = []
            errors.append(f"emby_library: {exc}")
            logger.warning("Ranking sync Emby library dedupe failed: %s", exc)

        known = _build_ranking_known_index(subscriptions, library_items)
        now_dt = datetime.now(timezone.utc)
        now_ts = time.time()
        now_iso = now_dt.isoformat()
        processed = 0
        created = 0
        existing = 0
        failed = 0
        skipped_known = 0
        skipped_special = 0
        skipped_unreleased = 0
        deferred = 0
        samples: List[Dict[str, Any]] = []

        def record_seen(normalized: Dict[str, Any], status: str, error: str = "") -> None:
            key = normalized["primary"]
            prev = seen.get(key) if isinstance(seen.get(key), dict) else {}
            seen[key] = {
                "title": normalized["title"],
                "year": normalized["year"],
                "type": normalized["type"],
                "season": normalized.get("season"),
                "source": normalized.get("ranking_source") or normalized.get("source") or "",
                "status": status,
                "error": error[:300],
                "first_seen": prev.get("first_seen") or now_iso,
                "last_seen": now_iso,
                "last_attempt_ts": now_ts,
            }

        for item in candidates:
            # 1. Early filter specials and obviously unreleased titles
            skip_reason = _ranking_filter_reason(item, today=now_dt)
            if skip_reason == "special":
                skipped_special += 1
                continue
            if skip_reason == "unreleased":
                skipped_unreleased += 1
                continue

            if _ranking_is_known(item, known):
                skipped_known += 1
                continue
            prev = seen.get(item["primary"])
            if isinstance(prev, dict):
                prev_status = str(prev.get("status") or "")
                if prev_status in ("subscribed", "existing"):
                    skipped_known += 1
                    continue
                if (
                    prev_status == "failed"
                    and not retry_failed
                    and (now_ts - float(prev.get("last_attempt_ts") or 0)) < 7 * 86400
                ):
                    skipped_known += 1
                    continue

            # 2. Enrich platform items (Tencent/iQIYI) or current-year items missing exact release_date via MoviePilot TMDB search
            needs_date_check = (
                RANK_SYNC_EXCLUDE_UNRELEASED
                and _parse_ranking_release_date(item.get("release_date"), fallback_year=str(item.get("year") or "")) is None
                and (not item.get("year") or int(item["year"]) >= now_dt.year)
            )
            if item.get("needs_media_resolve") or needs_date_check:
                meta = await mp_client.search_media(item["title"], media_type=item["type"], year=item.get("year") or "")
                if meta:
                    if meta.get("release_date"):
                        item["release_date"] = str(meta["release_date"])
                    if meta.get("year") and not item.get("year"):
                        item["year"] = str(meta["year"])
                        item["payload"]["year"] = item["year"]
                    if meta.get("tmdb_id") and not item.get("media_id"):
                        tid = str(meta["tmdb_id"])
                        item["source"] = "themoviedb"
                        item["media_id"] = tid
                        item["payload"]["media_source"] = "themoviedb"
                        item["payload"]["media_id"] = tid
                        for k in _ranking_identity_keys("themoviedb", tid):
                            if k not in item["id_keys"]:
                                item["id_keys"].append(k)
                        item["primary"] = item["id_keys"][0]
                    # Re-check filter & known index with authoritative TMDB metadata
                    post_reason = _ranking_filter_reason(item, today=now_dt)
                    if post_reason == "special":
                        skipped_special += 1
                        continue
                    if post_reason == "unreleased":
                        skipped_unreleased += 1
                        continue
                    if _ranking_is_known(item, known):
                        skipped_known += 1
                        continue
                elif item.get("needs_media_resolve") and not item.get("media_id"):
                    # Skip unresolvable platform skits/non-standard entries to keep MoviePilot clean
                    skipped_special += 1
                    continue

            if processed >= limit:
                deferred += 1
                continue
            processed += 1
            if dry_run:
                if len(samples) < 30:
                    samples.append(
                        {
                            "title": item["title"],
                            "year": item["year"],
                            "type": item["type"],
                            "season": item.get("season"),
                            "release_date": item.get("release_date") or "",
                            "source": item.get("ranking_source"),
                            "key": item["primary"],
                        }
                    )
                continue

            try:
                res = await mp_client.create_subscribe(item["payload"])
                data = res.get("data") if isinstance(res, dict) else None
                ok = bool(res.get("success")) or str(res.get("code")) == "0" or bool(
                    isinstance(data, dict) and data.get("id")
                )
                msg = str((res or {}).get("message") or (res or {}).get("msg") or "")
                if ok:
                    created += 1
                    record_seen(item, "subscribed")
                    if len(samples) < 30:
                        samples.append({"title": item["title"], "year": item["year"], "type": item["type"], "source": item.get("ranking_source")})
                    _mark_ranking_known(item, known)
                elif any(k in msg.lower() or k in msg for k in ("已订阅", "已存在", "已经订阅", "exist", "duplicate")):
                    existing += 1
                    record_seen(item, "existing", msg)
                    _mark_ranking_known(item, known)
                else:
                    failed += 1
                    record_seen(item, "failed", msg or str(res))
            except Exception as exc:
                failed += 1
                record_seen(item, "failed", str(exc))
                logger.warning("Ranking subscribe failed for %s: %s", item["title"], exc)

        summary = {
            "ok": True,
            "mode": mode,
            "dry_run": dry_run,
            "limit": limit,
            "fetched": sum(source_counts.values()),
            "unique": len(candidates),
            "processed": processed,
            "created": created,
            "existing": existing,
            "failed": failed,
            "already_known": skipped_known,
            "skipped_special": skipped_special,
            "skipped_unreleased": skipped_unreleased,
            "deferred": deferred,
            "sources": source_counts,
            "samples": samples,
            "errors": errors,
        }
        if not dry_run:
            state["initialized"] = initialized or bool(candidates)
            state["cycles"] = int(state.get("cycles") or 0) + 1
            state["last_run"] = now_iso
            state["seen"] = dict(list(seen.items())[-5000:])
            state["last_summary"] = {k: v for k, v in summary.items() if k not in ("samples", "errors")}
            state["last_summary"]["errors"] = errors[:10]
            _save_json(RANK_SYNC_STATE_FILE, state)
            if created:
                logger.info(
                    "Ranking sync (%s) created=%s existing=%s failed=%s deferred=%s",
                    mode, created, existing, failed, deferred,
                )
                await send_telegram_alert(
                    f"📈 榜单驱动入库：新增订阅 {created} 条"
                    f"（{mode}，已有 {existing}，失败 {failed}，待后续 {deferred}）"
                )
        return summary


async def _rank_sync_loop() -> None:
    await asyncio.sleep(RANK_SYNC_START_DELAY_SECONDS)
    while True:
        if RANK_SYNC_ENABLED:
            try:
                await rank_sync_once()
            except Exception as exc:
                logger.exception("Ranking sync loop error: %s", exc)
        await asyncio.sleep(RANK_SYNC_POLL_MINUTES * 60)


async def _notify_new_transfer_failures() -> int:
    """Check latest MoviePilot transfer history and alert Telegram once per new failure."""
    if not (MP_API_TOKEN and TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID):
        return 0
    try:
        recent = await mp_client.search_transfer_history(title="", count=20)
    except Exception as exc:
        logger.debug("Transfer failure check failed: %s", exc)
        return 0
    state: Dict[str, Any] = _load_json(ALERT_STATE_FILE, {"seen_failed_ids": []})
    seen_ids = set(str(x) for x in (state.get("seen_failed_ids") or []))
    new_failures: List[Dict[str, Any]] = []
    for item in recent:
        if item.get("status"):
            continue
        fid = str(item.get("id") or f"{item.get('date')}:{item.get('src')}")
        if fid in seen_ids:
            continue
        seen_ids.add(fid)
        new_failures.append(item)

    if new_failures:
        lines = []
        for f in new_failures[:6]:
            src_name = Path(str(f.get("src") or "")).name or str(f.get("title") or "未知文件")
            reason = str(f.get("errmsg") or "识别失败，仍停留在 /待整理")
            lines.append(f"• {src_name}（{reason}）")
        more = f"\n…另有 {len(new_failures) - 6} 条" if len(new_failures) > 6 else ""
        await send_telegram_alert(
            f"⚠️ MoviePilot 整理失败提醒（{len(new_failures)} 条）：\n" + "\n".join(lines) + more
        )
        state["seen_failed_ids"] = list(seen_ids)[-200:]
        _save_json(ALERT_STATE_FILE, state)
    return len(new_failures)


async def _mikan_poller_loop() -> None:
    await asyncio.sleep(20)
    while True:
        try:
            result = await poll_mikan_once()
            if result["checked"] > 0:
                logger.info("Mikan poll complete: checked=%s submitted=%s", result["checked"], result["submitted"])
        except Exception as exc:
            logger.exception("Mikan poller error: %s", exc)
        await asyncio.sleep(MIKAN_POLL_MINUTES * 60)


async def _mp_sub_poller_loop() -> None:
    await asyncio.sleep(45)
    while True:
        try:
            result = await poll_mp_subscriptions_once()
            if result.get("checked", 0) > 0:
                logger.info("MP subscribe poll complete: checked=%s fulfilled=%s", result["checked"], result["fulfilled"])
        except Exception as exc:
            logger.exception("MP subscribe poller error: %s", exc)
        await asyncio.sleep(MP_SUB_POLL_MINUTES * 60)


async def _pending_organize_loop() -> None:
    await asyncio.sleep(60)
    while True:
        try:
            res = await check_and_organize_pending_once(DEFAULT_SAVE_PATH)
            if res.get("triggered"):
                logger.info("Auto-triggered /待整理 organize: pending=%s", res.get("pending_items"))
            await _notify_new_transfer_failures()
        except Exception as exc:
            logger.exception("Pending organize loop error: %s", exc)
        await asyncio.sleep(ORGANIZE_POLL_MINUTES * 60)


async def _quark_strm_loop() -> None:
    await asyncio.sleep(75)
    while True:
        try:
            async with quark_sync_lock:
                res = await openlist_client.sync_quark_strm()
            if res.get("synced") and (res.get("created") or res.get("updated") or res.get("removed")):
                logger.info(
                    "Quark STRM sync: created=%s updated=%s removed=%s",
                    res.get("created"),
                    res.get("updated"),
                    res.get("removed"),
                )
        except Exception as exc:
            logger.debug("Quark STRM poll skipped/error: %s", exc)
        await asyncio.sleep(QUARK_STRM_POLL_MINUTES * 60)


async def _subtitle_sync_loop() -> None:
    await asyncio.sleep(30)
    try:
        st = _load_json(SUBTITLE_STATE_FILE, {})
        if not (isinstance(st, dict) and st.get("chinese_cleanup_v212")):
            cl = await cleanup_chinese_auto_subtitles(dry_run=False)
            if cl.get("removed"):
                logger.info("One-time Chinese subtitle cleanup: removed=%s by_dir=%s", cl.get("removed"), cl.get("by_dir"))
    except Exception as exc:
        logger.debug("One-time Chinese subtitle cleanup skipped/error: %s", exc)
    while True:
        try:
            res = await sync_external_subtitles_once()
            if res.get("downloaded") or res.get("missed"):
                logger.info(
                    "External subtitle sync: downloaded=%s missed=%s skipped=%s refreshed=%s",
                    res.get("downloaded"),
                    res.get("missed"),
                    res.get("skipped_existing"),
                    res.get("emby_refreshed"),
                )
        except Exception as exc:
            logger.debug("External subtitle loop error: %s", exc)
        await asyncio.sleep(SUBTITLE_POLL_MINUTES * 60)


async def _pending_cleanup_loop() -> None:
    await asyncio.sleep(180)
    while True:
        if PENDING_CLEANUP_ENABLED:
            try:
                res = await cleanup_pending_115_once(DEFAULT_SAVE_PATH, dry_run=False)
                if res.get("deleted") or res.get("failed"):
                    logger.info(
                        "Pending 115 auto-cleanup: scanned=%s deleted=%s failed=%s remaining=%s",
                        res.get("scanned"),
                        res.get("deleted"),
                        res.get("failed"),
                        res.get("remaining_estimate"),
                    )
            except Exception as exc:
                logger.warning("Pending 115 auto-cleanup error: %s", exc)
        await asyncio.sleep(PENDING_CLEANUP_POLL_MINUTES * 60)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tasks = [
        asyncio.create_task(_mikan_poller_loop()),
        asyncio.create_task(_mp_sub_poller_loop()),
        asyncio.create_task(_pending_organize_loop()),
        asyncio.create_task(_pending_cleanup_loop()),
        asyncio.create_task(_quark_strm_loop()),
        asyncio.create_task(_subtitle_sync_loop()),
        asyncio.create_task(_rank_sync_loop()),
    ]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass


app = FastAPI(title="media-mcp", lifespan=lifespan)

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_jyhui",
        "description": "【电影/剧集最高质量首选】在极影会 (jyhui.net) 搜索纯净 PT 级 4K/1080P 电影与剧集磁力（含精确文件大小、画质标签、字幕组名称，无压缩包、无火星文），返回磁力后优先选单文件 Remux/WEB-DL/BDRip（避开带 warning 的 BDMV/ISO 蓝光原盘）并调用 submit_115_offline 秒离入库 Emby。动漫/日剧查不到时改查 search_mikan_anime 或 search_public_bt。也可同时调用 search_seedhub 补充 SeedHub 的磁力/夸克网盘资源。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "片名关键词，如：星际穿越、欢迎来龙餐馆、沙丘"},
                "quality": {"type": "string", "enum": ["", "4k", "1080p"], "description": "可选：画质过滤（4k 或 1080p）", "default": ""},
                "year": {"type": "string", "description": "可选：4 位年份过滤（如 2026）", "default": ""},
                "limit": {"type": "integer", "description": "返回条数（1-20，默认 8）", "default": 8},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "search_seedhub",
        "description": "【追加影视资源源】在 SeedHub（seedhub.cc）搜索电影/剧集/动漫，返回磁力与网盘（夸克/百度/UC/迅雷/阿里）资源。常规找片时请与 search_jyhui、search_mikan_anime、search_public_bt 一起作为补充源，可找到它们没有的版本或网盘分享。默认会对首条结果解析可直接使用的磁力/夸克链接：磁力直接交 submit_115_offline；夸克分享先 inspect_quark_share 验货再 transfer_quark_share（传标准 title/year）。也可传 movie_id 跳过搜索直接解析该影片。SeedHub 有 Cloudflare 人机验证，首次或会话过期后可能需要 20-50 秒刷新，之后复用缓存。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "片名关键词（中文效果最好，如：星际穿越、怪奇物语）；与 movie_id 二选一"},
                "movie_id": {"type": "string", "description": "可选：已知 SeedHub 影片 ID（如 58）；提供时跳过搜索直接解析该影片的链接", "default": ""},
                "limit": {"type": "integer", "description": "搜索返回影片数（1-10，默认 5）", "default": 5},
                "year": {"type": "string", "description": "可选：4 位年份过滤（如 2026）", "default": ""},
                "quality": {"type": "string", "enum": ["", "4k", "1080p"], "description": "可选：链接画质过滤（4k 或 1080p）", "default": ""},
                "types": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["magnet", "quark", "baidu", "uc", "xunlei", "aliyun"]},
                    "description": "要解析的链接类型，默认 ['magnet', 'quark']",
                    "default": ["magnet", "quark"],
                },
                "resolve_links": {"type": "boolean", "description": "是否解析前 detail_limit 条结果的下载链接；false 时只返回影片信息（更快）", "default": True},
                "detail_limit": {"type": "integer", "description": "自动解析前几条影片的链接（1-3，默认 1）", "default": 1},
                "max_links_per_type": {"type": "integer", "description": "每种类型最多解析多少条链接（1-20，默认 4）", "default": 4},
            },
            "required": [],
        },
    },
    {
        "name": "search_pansou_all",
        "description": "【仅限学习资料或用户主动指定搜网盘/PanSou时使用】常规电影/剧集/动漫请优先使用 search_jyhui、search_mikan_anime、search_public_bt、search_seedhub，不要主动用 PanSou 搜常规影视。用于在自建 PanSou 搜学习资料或冷门 115/夸克网盘分享。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "关键词"},
                "cloud_types": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "可选：指定搜索类型，默认 ['115','magnet','ed2k','quark']，也支持 baidu/aliyun/123/tianyi/uc/xunlei",
                },
                "quality": {"type": "string", "enum": ["", "4k", "1080p"], "description": "可选：画质硬过滤（4k 或 1080p）", "default": ""},
                "year": {"type": "string", "description": "可选：4位年份过滤（如 2024）", "default": ""},
                "only_complete": {"type": "boolean", "description": "可选：只看全集/合集/完结资源，默认 false", "default": False},
                "exclude_archives": {"type": "boolean", "description": "可选：直接过滤掉标题带 ZIP/RAR/压缩包 的结果，默认 false", "default": False},
                "limit_per_type": {"type": "integer", "description": "每种类型最多返回条数（1-10，默认 5）", "default": 5},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "search_pansou_115",
        "description": "【仅限学习资料或用户明确指定查 PanSou 115 分享时使用】常规电影/剧集/动漫不要主动调用此工具，改用 search_jyhui / search_mikan_anime / search_public_bt / search_seedhub。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "片名或关键词"},
                "limit": {"type": "integer", "description": "返回条数（1-20，默认 8）", "default": 8},
                "include_magnet": {"type": "boolean", "description": "115 结果不足时是否同时返回 magnet/ed2k，默认 true", "default": True},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "transfer_115_share",
        "description": "将选中的 115 分享链接直接永久转存到用户的 115 网盘目录（默认 /待整理），随后由 MoviePilot 自动识别重命名整理进媒体库、生成 STRM 并刷新 Emby。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "share_url": {"type": "string", "description": "完整的 115 分享链接（含 password 提取码参数）"},
                "pan_path": {"type": "string", "description": "115 保存路径，默认 /待整理", "default": DEFAULT_SAVE_PATH},
            },
            "required": ["share_url"],
        },
    },
    {
        "name": "transfer_quark_share",
        "description": "将选中的夸克网盘分享链接（pan.quark.cn/s/...）秒转存到夸克 SVIP 对应分类标准目录（/媒体库/<分类>/<片名 (年份)>），自动剥离火星文外层目录并生成 .strm 入库 Emby。支持按 episodes（如 \"146-161\"、\"201-209,211-219\"）与 sub_path / season 从大合集里**精准只转存缺失集**，不重复拉整包；若内含压缩包可设 auto_extract=true 自动云解压。调用时务必传入标准中文 title 和 year。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "share_url": {"type": "string", "description": "夸克分享链接（如 https://pan.quark.cn/s/xxxx）"},
                "category": {
                    "type": "string",
                    "description": "目标分类名，支持：华语电影、外语电影、动画电影、国产剧、欧美剧、亚洲剧、国漫、日番、其他动画、纪录片、综艺、儿童",
                    "default": "华语电影",
                },
                "title": {"type": "string", "description": "强烈建议填标准片名（如：斗破苍穹、遮天、完美世界），用于创建规范目录避免刮削失败", "default": ""},
                "year": {"type": "string", "description": "可选：4 位首播/上映年份（如 2017、2023）", "default": ""},
                "passcode": {"type": "string", "description": "可选：提取码（如有）", "default": ""},
                "episodes": {"type": "string", "description": "可选：精准只转存指定集号范围（如 \"146-161\" 或 \"201-209,211-219\"），自动跨子目录挑出对应视频转存，避免重复拉整包", "default": ""},
                "sub_path": {"type": "string", "description": "可选：只进入分享内的指定子目录转存（如 \"101-200\" 或 \"4K\"）", "default": ""},
                "season": {"type": "integer", "description": "可选：补缺集时指定存入 Season N 子目录（如 1、5）"},
                "auto_extract": {"type": "boolean", "description": "可选：遇到压缩包(.zip/.rar/.7z)时是否转存后自动调用夸克SVIP云解压，默认 false", "default": False},
                "extract_password": {"type": "string", "description": "可选：压缩包解压密码（如有）", "default": ""},
            },
            "required": ["share_url"],
        },
    },
    {
        "name": "extract_quark_archives",
        "description": "扫描夸克网盘指定目录（含 2 层子目录）里的 .zip/.rar/.7z 压缩包，调用夸克 SVIP 云端在线解压（0 VPS 流量与硬盘占用），解压完成后自动生成 .strm 刷新 Emby。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "quark_dir": {"type": "string", "description": "夸克目录路径，例如：/媒体库/国漫/完美世界 (2021)"},
                "password": {"type": "string", "description": "可选：压缩包解压密码", "default": ""},
                "delete_after": {"type": "boolean", "description": "解压完成后是否删除原压缩包释放空间，默认 false", "default": False},
                "max_files": {"type": "integer", "description": "本次最多解压几个压缩包（1-25，默认 10）", "default": 10},
            },
            "required": ["quark_dir"],
        },
    },
    {
        "name": "sync_quark_strm",
        "description": "手动扫描 OpenList 挂载的夸克 SVIP `/quark/媒体库` 目录，立即将新增视频生成 .strm 到本地 Emby 分类目录（后台也会每 30 分钟自动同步）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "可选：只同步某一个分类（如 华语电影、国产剧），留空则同步全部", "default": ""},
            },
        },
    },
    {
        "name": "submit_115_offline",
        "description": "提交磁力链接（magnet:?）、电驴（ed2k://）或种子直链到 115 离线下载（默认保存到 /待整理，私密学习资料请传 /媒体库/学习资料）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "links": {"type": "array", "items": {"type": "string"}, "description": "磁力链接或下载链接列表"},
                "save_path": {"type": "string", "description": "115 保存目录，默认 /待整理", "default": DEFAULT_SAVE_PATH},
            },
            "required": ["links"],
        },
    },
    {
        "name": "list_115_offline_tasks",
        "description": "查看最近提交的 115 离线下载任务状态与进度。",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "description": "查看条数，默认 10", "default": 10}},
        },
    },
    {
        "name": "search_mikan_anime",
        "description": "通过蜜柑计划（Mikanani）官方 RSS 接口搜索动漫最新剧集/合集磁力链接（含大小与字幕组标题）。也可同时调用 search_seedhub 补充 SeedHub 的动漫磁力/网盘资源。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "动漫名称关键词，例如：葬送的芙莉莲"},
                "filter": {"type": "string", "description": "可选：标题筛选词（空格分隔多个词），例如：简日 1080p"},
                "limit": {"type": "integer", "description": "返回条数（1-20，默认 10）", "default": 10},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "subscribe_mikan_anime",
        "description": "订阅蜜柑计划番剧 RSS 自动追更：后台每 30 分钟自动巡检新集磁力并推送到 115 离线下载（/待整理），自动去重入库 Emby。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "追更关键词"},
                "bangumi_id": {"type": "string", "description": "可选：蜜柑计划数字 bangumi_id"},
                "subgroup_id": {"type": "string", "description": "可选：配合 bangumi_id 使用的字幕组 ID"},
                "keyword_filter": {"type": "string", "description": "可选：必须包含的关键词"},
                "exclude_filter": {"type": "string", "description": "可选：排除关键词"},
                "fetch_now": {"type": "boolean", "description": "是否立即抓取一次，默认 true", "default": True},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "manage_mikan_subscriptions",
        "description": "查看、取消或立即刷新当前的蜜柑计划追番订阅列表。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "remove", "check_now"]},
                "sub_id": {"type": "string", "description": "action=remove 时必填，action=check_now 时可选"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "manage_mp_subscriptions",
        "description": "接管 MoviePilot 原生订阅列表（点爱心与胖虎订阅中心）：后台优先从纯净高质量源（极影会 + 蜜柑计划 + 动漫花园 + Nyaa）自动拉取单文件高清磁力（避开 BDMV/ISO 原盘）到 115 离线入库；以上纯净源均无命中时，先用浏览器会话直查 SeedHub 并解析磁力补充到 115 离线；仍未命中时自动启用 PanSou 严格校验兜底（剔除压缩包/预告/低分杂项，优先 115 分享/磁力，夸克分享必须先验活确认纯视频再转存并同步 STRM）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["status", "run_now", "dry_run", "reset_sub", "organize_now", "cleanup_pending", "cleanup_pending_dry_run"],
                    "description": "status=查状态，run_now=立即巡检拉片，dry_run=试匹配不转存，reset_sub=重置某条订阅记录，organize_now=立即整理115待整理目录，cleanup_pending=安全清理115待整理中的空壳/纯广告/同名重复残留（保护2小时内新片与未识别正片），cleanup_pending_dry_run=仅预览可清理项不删除",
                },
                "sub_id": {"type": "integer", "description": "可选：指定 MoviePilot 订阅 ID"},
                "background": {"type": "boolean", "description": "action=run_now 时设为 true 后台异步立即触发并返回，避免长任务触发 30s MCP 超时，默认 false", "default": False},
            },
            "required": ["action"],
        },
    },
    {
        "name": "search_public_bt",
        "description": "搜索公开 BT 站（动漫花园 DMHY + Nyaa）干净无压缩包的磁力链接（含大小与做种数），无 passkey 与保种考核，可直接配合 submit_115_offline 秒离进 115 入库 Emby，非常适合动漫、日剧、欧美剧与完整合集。也可同时调用 search_seedhub 补充 SeedHub 的网盘/磁力版本。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "片名或关键词（中/英文均可）"},
                "source": {"type": "string", "enum": ["all", "dmhy", "nyaa"], "description": "搜索站点，默认 all（同时查 DMHY 和 Nyaa）", "default": "all"},
                "filter": {"type": "string", "description": "可选：标题必须包含的筛选词（空格分隔），如 1080p 简日", "default": ""},
                "limit": {"type": "integer", "description": "返回条数（1-20，默认 10）", "default": 10},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "check_media_pipeline",
        "description": "一键追踪某部影视/动漫从「订阅 → 115离线 → 115:/待整理 → MoviePilot整理记录(含失败原因) → 本地.strm → Emby入库」的全链路当前进度，直接定位卡在哪一步以及该如何处理。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "片名或关键词，例如：名侦探柯南、星际穿越、青之芦苇"},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "inspect_quark_share",
        "description": "【转存夸克前必先验货】检查夸克网盘分享链接是否存活、全量翻页扫描多层子目录并自动汇总实际覆盖的集号区间（如 1-194 / 183-194，不再受限于前 15 条样本截断），支持传入 sub_path 钻进指定子目录，以及传入 target_episodes（如 \"146-161\"）直接核对缺集命中情况并给出精准选存建议。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "share_url": {"type": "string", "description": "夸克分享链接（如 https://pan.quark.cn/s/xxxx）"},
                "passcode": {"type": "string", "description": "可选：提取码（如有）", "default": ""},
                "sub_path": {"type": "string", "description": "可选：钻进分享内的指定子目录细查（如 \"101-200\"）", "default": ""},
                "target_episodes": {"type": "string", "description": "可选：指定要核对的缺失集号范围（如 \"146-161\" 或 \"201-209,211-219\"），直接返回命中与缺失明细", "default": ""},
            },
            "required": ["share_url"],
        },
    },
    {
        "name": "manage_quark_files",
        "description": "安全管理夸克 SVIP `/媒体库/` 目录内的影视文件：支持 list（查看目录与文件体积/压缩包/广告）、rename（重命名火星文片名或季目录）、delete（删广告/重复版本/错链，严禁删除根目录和顶级分类）、normalize_seasons（一键把「第1季/恶搞之家：第24季」批量规范成「Season 1..N」并清理 .doc/.jpg/.txt 广告）、normalize_episodes（一键把 `LS S02 4K 01.mp4`、`169_4K-.mp4`、`140 4K.mp4` 等易被 Emby 错认集号的文件名规范成 `片名 - SxxExxx - 4K.mp4`），修改后自动同步 STRM 刷新 Emby。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "rename", "delete", "normalize_seasons", "normalize_episodes"]},
                "path": {"type": "string", "description": "夸克路径，必须以 /媒体库/ 开头，如 /媒体库/国漫/灵笼 (2019)/Season 2"},
                "new_name": {"type": "string", "description": "action=rename 时必填的新名称", "default": ""},
                "clean_junk": {"type": "boolean", "description": "action=normalize_seasons 时是否顺手清理广告/文档垃圾文件，默认 true", "default": True},
                "season": {"type": "integer", "description": "action=normalize_episodes 时可选指定季号（默认从路径 Season N 自动推断，否则 1）"},
                "show_name": {"type": "string", "description": "action=normalize_episodes 时可选指定标准片名（默认从路径自动推断）", "default": ""},
                "dry_run": {"type": "boolean", "description": "action=normalize_episodes 时设为 true 仅预览不实际重命名，默认 false", "default": False},
            },
            "required": ["action", "path"],
        },
    },
    {
        "name": "list_115_files",
        "description": "直接浏览 115 网盘 `/待整理` 或 `/媒体库` 目录及其子文件（绕过 MoviePilot 内置文件工具对 115 插件存储的限制），支持按关键词筛选和展开子目录查看实际视频文件名与大小。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "115 目录路径，必须在 /待整理 或 /媒体库 下，默认 /待整理", "default": "/待整理"},
                "keyword": {"type": "string", "description": "可选：按目录名或文件名关键词过滤（不区分大小写）", "default": ""},
                "include_children": {"type": "boolean", "description": "是否顺便展开一层子目录查看内部视频文件（最多展开 15 个目录），默认 false", "default": False},
                "limit": {"type": "integer", "description": "最多返回条数（1-150，默认 50）", "default": 50},
            },
        },
    },
    {
        "name": "organize_115_media",
        "description": "在 115 `/待整理` 中触发全目录整理，或针对 MoviePilot 自动识别失败（报「未识别到媒体信息」）的目录/单集，按指定路径/关键词 + TMDB ID + 季号同步执行精准手动整理入库 `/媒体库` 并刷新 Emby，无需用户回网页端手动操作。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "115 目录或文件路径（默认 /待整理；不传 keyword 和 tmdbid 时触发全目录自动整理）", "default": "/待整理"},
                "keyword": {"type": "string", "description": "可选：按名称关键词匹配 /待整理 下的多个子目录/文件批量整理（如 仙逆、Xian Ni、Perfect World）", "default": ""},
                "tmdbid": {"type": "integer", "description": "可选但强烈建议：手动指定 TMDB ID（如 仙逆=223911、完美世界=124003、牧神记=236534），彻底解决自动识别失败"},
                "type_name": {"type": "string", "description": "媒体类型：电视剧 或 电影（指定 tmdbid 时建议一并填写）", "default": ""},
                "season": {"type": "integer", "description": "剧集季号（如 1、2、5）"},
                "episode_detail": {"type": "string", "description": "可选：仅当单个文件需要强制指定集号时填写（如 25）", "default": ""},
                "episode_offset": {"type": "string", "description": "可选：集数偏移表达式（如 EP+100）", "default": ""},
                "preview": {"type": "boolean", "description": "设为 true 仅预览整理目标路径和识别结果，不实际移动文件，默认 false", "default": False},
                "max_files": {"type": "integer", "description": "单次最多同步整理的视频文件数（1-30，默认 20）", "default": 20},
            },
        },
    },
    {
        "name": "sync_subtitles",
        "description": "为已入库 Emby 的外语电影/欧美剧/日韩剧/日番 .strm 自动下载外挂简体中文字幕（自动跳过国漫/国产剧/华语电影等自带中文字幕的华语库并校验片名匹配，支持一键清理华语库历史误挂外挂字幕）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "可选：只给指定片名补字幕（如 蜘蛛侠、权力的游戏），留空则扫描全库缺失字幕的外语影片", "default": ""},
                "max_items": {"type": "integer", "description": "本次最多处理条数（1-120，默认 40）", "default": 40},
                "force": {"type": "boolean", "description": "是否强制重新下载覆盖，默认 false", "default": False},
                "cleanup_chinese": {"type": "boolean", "description": "设为 true 时清理华语库（国漫/国产剧/华语电影/综艺/儿童）下自动生成的误挂外挂字幕，默认 false", "default": False},
            },
        },
    },
    {
        "name": "manage_ranking_sync",
        "description": "榜单驱动自动订阅：每天轮询交错抓取腾讯视频（热播剧/电影/动漫）、爱奇艺（热播剧/电影/动漫）、豆瓣（国产剧周榜/热门电影/热门电视剧/动画剧集/正在热映/全球剧集周榜）与 TMDB 流行趋势，自动过滤特别节目/首映礼/晚会与未上映/未开播片目，去重 MoviePilot 已有订阅与 Emby 已入库媒体，并自动补录缺失订阅。status=查状态，dry_run=预演不创建，run_now=立即执行一轮。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "dry_run", "run_now"], "description": "操作类型"},
                "background": {"type": "boolean", "description": "action=run_now 时设为 true 后台异步执行并立即返回，避免 30s MCP 超时，默认 false", "default": False},
            },
            "required": ["action"],
        },
    },
]

_bg_manual_tasks: Dict[str, asyncio.Task] = {}


async def execute_tool(name: str, args: Dict[str, Any]) -> Any:
    if name == "search_jyhui":
        keyword = str(args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("keyword 不能为空")
        return await jyhui_client.search(
            keyword,
            quality=str(args.get("quality") or ""),
            year=str(args.get("year") or ""),
            limit=int(args.get("limit") or 8),
        )

    if name == "search_seedhub":
        keyword = str(args.get("keyword") or "").strip()
        movie_id = str(args.get("movie_id") or "").strip()
        if not keyword and not movie_id:
            raise ValueError("keyword 和 movie_id 至少填一个")
        types = _normalize_seedhub_types(args.get("types"))
        quality = str(args.get("quality") or "").strip().lower()
        if quality not in ("", "4k", "1080p"):
            quality = ""
        max_links = max(1, min(int(args.get("max_links_per_type") or 4), 20))
        if movie_id:
            return await seedhub_client.get_movie_links(
                movie_id,
                types=types,
                quality=quality,
                max_links_per_type=max_links,
            )
        limit = max(1, min(int(args.get("limit") or 5), 10))
        detail_limit = max(1, min(int(args.get("detail_limit") or 1), 3))
        return await seedhub_client.search_with_links(
            keyword,
            limit=limit,
            year=str(args.get("year") or "").strip(),
            quality=quality,
            types=types,
            resolve_links=bool(args.get("resolve_links", True)),
            detail_limit=detail_limit,
            max_links_per_type=max_links,
        )

    if name == "search_pansou_all":
        keyword = str(args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("keyword 不能为空")
        req_types = args.get("cloud_types") or DEFAULT_MULTI_TYPES
        valid_types = [t.strip().lower() for t in req_types if t.strip().lower() in ALL_CLOUD_TYPES]
        if not valid_types:
            valid_types = list(DEFAULT_MULTI_TYPES)
        limit_per = max(1, min(int(args.get("limit_per_type") or 5), 10))
        grouped = await pansou_client.search_types(
            keyword,
            cloud_types=valid_types,
            limit_per_type=limit_per,
            quality=str(args.get("quality") or ""),
            year=str(args.get("year") or ""),
            only_complete=bool(args.get("only_complete", False)),
            exclude_archives=bool(args.get("exclude_archives", False)),
        )
        auto_importable = {t: grouped.get(t, []) for t in valid_types if t in AUTO_IMPORT_TYPES}
        other_clouds = {t: grouped.get(t, []) for t in valid_types if t not in AUTO_IMPORT_TYPES}
        return {
            "keyword": keyword,
            "summary": {t: len(grouped.get(t, [])) for t in valid_types},
            "auto_importable_to_emby": auto_importable,
            "other_clouds_manual_fallback": other_clouds,
        }

    if name == "search_pansou_115":
        keyword = str(args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("keyword 不能为空")
        limit = int(args.get("limit") or 8)
        include_magnet = bool(args.get("include_magnet", True))
        types = ["115", "magnet", "ed2k"] if include_magnet else ["115"]
        grouped = await pansou_client.search_types(keyword, cloud_types=types, limit_per_type=limit)
        res_115 = grouped.get("115") or []
        out: Dict[str, Any] = {"keyword": keyword, "count": len(res_115), "results": res_115}
        if include_magnet and (len(res_115) < 3):
            out["magnet_fallback"] = (grouped.get("magnet") or [])[:5]
            out["ed2k_fallback"] = (grouped.get("ed2k") or [])[:3]
        return out

    if name == "transfer_115_share":
        share_url = str(args.get("share_url") or "").strip()
        pan_path = str(args.get("pan_path") or DEFAULT_SAVE_PATH).strip()
        if not share_url:
            raise ValueError("share_url 不能为空")
        return await mp_client.transfer_115_share(share_url, pan_path=pan_path)

    if name == "transfer_quark_share":
        share_url = str(args.get("share_url") or "").strip()
        category = str(args.get("category") or "华语电影").strip()
        passcode = str(args.get("passcode") or "").strip()
        title = str(args.get("title") or "").strip()
        year = str(args.get("year") or "").strip()
        auto_extract = bool(args.get("auto_extract", False))
        extract_password = str(args.get("extract_password") or "").strip()
        episodes = str(args.get("episodes") or "").strip()
        sub_path = str(args.get("sub_path") or "").strip()
        raw_season = args.get("season")
        season_val = int(raw_season) if raw_season is not None and str(raw_season).strip() != "" else None
        if not share_url:
            raise ValueError("share_url 不能为空")
        save_res = await quark_client.transfer_share(
            share_url,
            category=category,
            passcode=passcode,
            title=title,
            year=year,
            auto_extract=auto_extract,
            extract_password=extract_password,
            episodes=episodes,
            sub_path=sub_path,
            season=season_val,
        )
        # Trigger immediate OpenList STRM sync for that category so Emby picks it up in ~10s
        canon_cat, _ = resolve_quark_category(category)
        try:
            async with quark_sync_lock:
                sync_res = await openlist_client.sync_quark_strm(only_category=canon_cat)
        except Exception as exc:
            sync_res = {"synced": False, "error": str(exc)}
        save_res["strm_sync"] = sync_res
        return save_res

    if name == "extract_quark_archives":
        quark_dir = str(args.get("quark_dir") or "").strip()
        if not quark_dir:
            raise ValueError("quark_dir 不能为空")
        password = str(args.get("password") or "").strip()
        delete_after = bool(args.get("delete_after", False))
        max_files = int(args.get("max_files") or 10)
        res = await quark_client.extract_archives_in_dir(
            quark_dir, password=password, delete_after=delete_after, max_files=max_files
        )
        # If target is under /媒体库/<category>, sync STRM right after cloud extraction
        parts = [p for p in quark_dir.strip("/").split("/") if p]
        cat_hint = parts[1] if len(parts) >= 2 and parts[0] == "媒体库" and parts[1] in QUARK_CATEGORY_TO_LOCAL else ""
        if res.get("extracted"):
            try:
                async with quark_sync_lock:
                    res["strm_sync"] = await openlist_client.sync_quark_strm(only_category=cat_hint)
            except Exception as exc:
                res["strm_sync"] = {"synced": False, "error": str(exc)}
        return res

    if name == "sync_quark_strm":
        cat = str(args.get("category") or "").strip()
        if cat:
            cat, _ = resolve_quark_category(cat)
        async with quark_sync_lock:
            return await openlist_client.sync_quark_strm(only_category=cat)

    if name == "submit_115_offline":
        links = [str(x).strip() for x in (args.get("links") or []) if str(x).strip()]
        save_path = str(args.get("save_path") or DEFAULT_SAVE_PATH).strip()
        if not links:
            raise ValueError("links 不能为空")
        return await mp_client.add_offline_tasks(links, save_path=save_path)

    if name == "list_115_offline_tasks":
        limit = int(args.get("limit") or 10)
        return await mp_client.list_offline_tasks(limit=limit)

    if name == "search_mikan_anime":
        keyword = str(args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("keyword 不能为空")
        flt = str(args.get("filter") or "").strip()
        limit = max(1, min(int(args.get("limit") or 10), 20))
        rss_url, xml_text = await fetch_mikan_rss(f"/RSS/Search?searchstr={quote(keyword)}")
        items = parse_mikan_rss(xml_text)
        if flt:
            items = [it for it in items if _matches_filters(it["title"], flt, "")]
        return {"keyword": keyword, "rss_url": rss_url, "total_matched": len(items), "results": items[:limit]}

    if name == "subscribe_mikan_anime":
        keyword = str(args.get("keyword") or "").strip()
        bid = str(args.get("bangumi_id") or "").strip()
        if not keyword and not bid:
            raise ValueError("keyword 或 bangumi_id 至少填一个")
        if bid and not bid.isdigit():
            raise ValueError("bangumi_id 必须是数字")
        sub_id = bid if bid else f"kw-{hashlib.sha1(keyword.encode('utf-8')).hexdigest()[:8]}"
        subs: Dict[str, Dict[str, Any]] = _load_json(SUBS_FILE, {})
        subs[sub_id] = {
            "sub_id": sub_id,
            "title": keyword or f"Bangumi-{bid}",
            "keyword": keyword,
            "bangumi_id": bid,
            "subgroup_id": str(args.get("subgroup_id") or "").strip(),
            "keyword_filter": str(args.get("keyword_filter") or "").strip(),
            "exclude_filter": str(args.get("exclude_filter") or "").strip(),
            "save_path": DEFAULT_SAVE_PATH,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _save_json(SUBS_FILE, subs)
        poll_res = None
        if bool(args.get("fetch_now", True)):
            poll_res = await poll_mikan_once(target_sub_id=sub_id)
        return {"subscribed": subs[sub_id], "poll_result": poll_res}

    if name == "manage_mikan_subscriptions":
        action = str(args.get("action") or "list").strip()
        sid = str(args.get("sub_id") or args.get("bangumi_id") or "").strip()
        subs: Dict[str, Dict[str, Any]] = _load_json(SUBS_FILE, {})
        if action == "list":
            return {"count": len(subs), "subscriptions": list(subs.values())}
        if action == "remove":
            if not sid or sid not in subs:
                return {"removed": False, "msg": f"未找到订阅 {sid}"}
            removed = subs.pop(sid)
            _save_json(SUBS_FILE, subs)
            return {"removed": True, "subscription": removed}
        if action == "check_now":
            return await poll_mikan_once(target_sub_id=sid or None)
        raise ValueError(f"不支持的 action: {action}")

    if name == "manage_mp_subscriptions":
        action = str(args.get("action") or "status").strip()
        sub_id = args.get("sub_id")
        background = bool(args.get("background", False))
        if action == "status":
            state = _load_json(MP_SUB_STATE_FILE, {"subs": {}, "last_run": None, "last_summary": []})
            mp_subs = await mp_client.list_subscribes()
            return {
                "active_mp_subscribes": len(mp_subs),
                "poll_interval_minutes": MP_SUB_POLL_MINUTES,
                "max_per_cycle": MP_SUB_MAX_PER_CYCLE,
                "miss_cooldown_minutes": MP_SUB_MISS_COOLDOWN_MINUTES,
                "concurrency": MP_SUB_CONCURRENCY,
                "max_scan_per_cycle": MP_SUB_MAX_SCAN_PER_CYCLE,
                "running": mp_sub_poll_lock.locked(),
                "pansou_fallback_enabled": bool(MP_SUB_PANSOU_FALLBACK and PANSOU_USERNAME and PANSOU_PASSWORD),
                "seedhub_browser_configured": bool(SEEDHUB_BROWSER_URL),
                "quark_fallback_enabled": bool(_read_quark_cookie()),
                "last_run": state.get("last_run"),
                "last_stats": state.get("last_stats") or {},
                "last_summary": state.get("last_summary", []),
                "tracked_subs": len(state.get("subs", {})),
            }
        if action == "run_now":
            if mp_sub_poll_lock.locked():
                return {"started": False, "already_running": True, "message": "订阅补片巡检已在后台运行中，无需重复触发"}
            if background and sub_id is None:
                _bg_manual_tasks["mp_sub_poll"] = asyncio.create_task(poll_mp_subscriptions_once(dry_run=False))
                return {"started": True, "background": True, "message": "已在后台启动一轮订阅补片巡检，稍后调用 status 查看结果"}
            return await poll_mp_subscriptions_once(target_sub_id=sub_id, dry_run=False)
        if action == "dry_run":
            if mp_sub_poll_lock.locked():
                return {"started": False, "already_running": True, "message": "订阅补片巡检正在运行中，请稍后重试 dry_run"}
            return await poll_mp_subscriptions_once(target_sub_id=sub_id, dry_run=True)
        if action == "reset_sub":
            if sub_id is None:
                raise ValueError("reset_sub 需要提供 sub_id")
            state = _load_json(MP_SUB_STATE_FILE, {"subs": {}, "last_run": None, "last_summary": []})
            removed = state.get("subs", {}).pop(str(sub_id), None)
            _save_json(MP_SUB_STATE_FILE, state)
            return {"reset": removed is not None, "sub_id": sub_id}
        if action == "organize_now":
            return await check_and_organize_pending_once(DEFAULT_SAVE_PATH)
        if action == "cleanup_pending":
            if pending_cleanup_lock.locked():
                return {"ok": True, "already_running": True, "message": "115 /待整理 安全清理已在后台运行中"}
            if background:
                _bg_manual_tasks["pending_cleanup"] = asyncio.create_task(cleanup_pending_115_once(DEFAULT_SAVE_PATH, dry_run=False))
                return {"ok": True, "started": True, "background": True, "message": "已在后台启动 115 /待整理 安全清理"}
            return await cleanup_pending_115_once(DEFAULT_SAVE_PATH, dry_run=False)
        if action == "cleanup_pending_dry_run":
            return await cleanup_pending_115_once(DEFAULT_SAVE_PATH, dry_run=True)
        raise ValueError(f"不支持的 action: {action}")

    if name == "search_public_bt":
        keyword = str(args.get("keyword") or "").strip()
        source = str(args.get("source") or "all").strip()
        flt = str(args.get("filter") or "").strip()
        limit = int(args.get("limit") or 10)
        return await search_public_bt_sources(keyword, source=source, filter_text=flt, limit=limit)

    if name == "check_media_pipeline":
        keyword = str(args.get("keyword") or "").strip()
        return await check_media_pipeline(keyword)

    if name == "inspect_quark_share":
        share_url = str(args.get("share_url") or "").strip()
        passcode = str(args.get("passcode") or "").strip()
        sub_path = str(args.get("sub_path") or "").strip()
        target_episodes = str(args.get("target_episodes") or "").strip()
        if not share_url:
            raise ValueError("share_url 不能为空")
        return await quark_client.inspect_share(
            share_url,
            passcode=passcode,
            sub_path=sub_path,
            target_episodes=target_episodes,
        )

    if name == "manage_quark_files":
        action = str(args.get("action") or "list").strip()
        path = str(args.get("path") or "").strip()
        new_name = str(args.get("new_name") or "").strip()
        clean_junk = bool(args.get("clean_junk", True))
        raw_season = args.get("season")
        season_val = int(raw_season) if raw_season is not None and str(raw_season).strip() != "" else None
        show_name = str(args.get("show_name") or "").strip()
        dry_run = bool(args.get("dry_run", False))
        res = await quark_client.manage_files(
            action=action,
            path=path,
            new_name=new_name,
            clean_junk=clean_junk,
            season=season_val,
            show_name=show_name,
            dry_run=dry_run,
        )
        if action in ("rename", "delete", "normalize_seasons") or (
            action == "normalize_episodes" and not dry_run and int(res.get("renamed_count") or 0) > 0
        ):
            async with quark_sync_lock:
                res["strm_sync"] = await openlist_client.sync_quark_strm()
        return res

    if name == "list_115_files":
        path = str(args.get("path") or DEFAULT_SAVE_PATH).strip()
        keyword = str(args.get("keyword") or "").strip()
        include_children = bool(args.get("include_children", False))
        limit = int(args.get("limit") or 50)
        return await mp_client.list_115_files_detailed(
            path=path,
            keyword=keyword,
            include_children=include_children,
            limit=limit,
        )

    if name == "organize_115_media":
        path = str(args.get("path") or DEFAULT_SAVE_PATH).strip()
        keyword = str(args.get("keyword") or "").strip()
        raw_tmdb = args.get("tmdbid")
        tmdbid_val = int(raw_tmdb) if raw_tmdb is not None and str(raw_tmdb).strip() != "" else None
        type_name = str(args.get("type_name") or "").strip()
        raw_season = args.get("season")
        season_val = int(raw_season) if raw_season is not None and str(raw_season).strip() != "" else None
        episode_detail = str(args.get("episode_detail") or "").strip()
        episode_offset = str(args.get("episode_offset") or "").strip()
        preview = bool(args.get("preview", False))
        max_files = int(args.get("max_files") or 20)
        return await mp_client.organize_115_media(
            path=path,
            keyword=keyword,
            tmdbid=tmdbid_val,
            type_name=type_name,
            season=season_val,
            episode_detail=episode_detail,
            episode_offset=episode_offset,
            preview=preview,
            max_files=max_files,
        )

    if name == "sync_subtitles":
        if bool(args.get("cleanup_chinese", False)):
            return await cleanup_chinese_auto_subtitles(dry_run=False)
        keyword = str(args.get("keyword") or "").strip()
        max_items = int(args.get("max_items") or SUBTITLE_MAX_PER_CYCLE)
        force = bool(args.get("force", False))
        return await sync_external_subtitles_once(keyword=keyword, max_items=max_items, force=force)

    if name == "manage_ranking_sync":
        action = str(args.get("action") or "status").strip()
        background = bool(args.get("background", False))
        if action == "status":
            state = _load_json(RANK_SYNC_STATE_FILE, {})
            if not isinstance(state, dict):
                state = {}
            seen = state.get("seen") if isinstance(state.get("seen"), dict) else {}
            return {
                "enabled": bool(RANK_SYNC_ENABLED),
                "running": rank_sync_lock.locked(),
                "poll_minutes": RANK_SYNC_POLL_MINUTES,
                "start_delay_seconds": RANK_SYNC_START_DELAY_SECONDS,
                "initial_limit": RANK_SYNC_INITIAL_LIMIT,
                "daily_limit": RANK_SYNC_DAILY_LIMIT,
                "source_count": RANK_SYNC_SOURCE_COUNT,
                "exclude_specials": bool(RANK_SYNC_EXCLUDE_SPECIALS),
                "exclude_unreleased": bool(RANK_SYNC_EXCLUDE_UNRELEASED),
                "sources": [name for name, _label, _kind in RANK_SYNC_SOURCES],
                "initialized": bool(state.get("initialized")),
                "cycles": int(state.get("cycles") or 0),
                "last_run": state.get("last_run"),
                "last_summary": state.get("last_summary") or {},
                "tracked_seen": len(seen),
                "failed_in_state": sum(1 for row in seen.values() if isinstance(row, dict) and row.get("status") == "failed"),
            }
        if action == "dry_run":
            if rank_sync_lock.locked():
                return {"ok": True, "already_running": True, "message": "榜单同步正在运行中，请稍后重试"}
            return await rank_sync_once(dry_run=True)
        if action == "run_now":
            if rank_sync_lock.locked():
                return {"ok": True, "already_running": True, "message": "榜单同步已在后台运行中，无需重复触发"}
            if background:
                _bg_manual_tasks["rank_sync"] = asyncio.create_task(rank_sync_once(dry_run=False, retry_failed=True))
                return {"ok": True, "started": True, "background": True, "message": "已在后台启动榜单同步，稍后调用 status 查看结果"}
            return await rank_sync_once(dry_run=False, retry_failed=True)
        raise ValueError(f"不支持的 action: {action}")

    raise ValueError(f"未知工具: {name}")


def _check_auth(authorization: Optional[str], x_api_key: Optional[str]) -> None:
    if not MCP_AUTH_TOKEN:
        return
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_api_key:
        token = x_api_key.strip()
    if token != MCP_AUTH_TOKEN:
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.api_route("/quark-302/{file_path:path}", methods=["GET", "HEAD"])
async def quark_302_proxy(file_path: str, request: Request, sign: str = ""):
    """Fail-fast for Emby's overseas ffprobe (Lavf/ffmpeg) so PlaybackInfo returns in <0.2s, while 302-redirecting real playback."""
    ua = (request.headers.get("user-agent") or "").lower()
    if "lavf" in ua or "ffmpeg" in ua or "ffprobe" in ua:
        return JSONResponse(status_code=403, content={"detail": "skip overseas ffprobe"})
    encoded = quote("/" + file_path.lstrip("/"), safe="/")
    target = f"{OPENLIST_URL}/d{encoded}"
    if sign:
        target += f"?sign={quote(sign, safe=':')}"
    return RedirectResponse(url=target, status_code=302)


@app.get("/api/danmu/{item_id}/raw")
@app.get("/emby/api/danmu/{item_id}/raw")
async def emby_danmu_raw(item_id: str, request: Request):
    """Emby-plugin-danmu compatible XML endpoint backed by self-hosted danmu-api."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", item_id or ""):
        raise HTTPException(status_code=400, detail="invalid item_id")
    try:
        xml_text = await danmu_bridge.get_xml_for_emby_item(item_id)
    except Exception as exc:
        logger.warning("Danmu bridge error for item %s: %r", item_id, exc)
        raise HTTPException(status_code=502, detail=f"danmu upstream error: {type(exc).__name__}")
    if not xml_text:
        raise HTTPException(status_code=404, detail="no danmaku found")
    raw_bytes = xml_text.encode("utf-8")
    accept_enc = (request.headers.get("accept-encoding") or "").lower()
    if "gzip" in accept_enc:
        return Response(
            content=gzip.compress(raw_bytes, compresslevel=6),
            media_type="application/xml; charset=utf-8",
            headers={
                "Content-Encoding": "gzip",
                "Vary": "Accept-Encoding",
                "Cache-Control": "public, max-age=3600",
            },
        )
    return Response(
        content=raw_bytes,
        media_type="application/xml; charset=utf-8",
        headers={"Cache-Control": "public, max-age=3600", "Vary": "Accept-Encoding"},
    )


@app.post("/api/subtitles/sync")
async def api_sync_subtitles(keyword: str = "", max_items: int = 40, force: bool = False):
    return await sync_external_subtitles_once(keyword=keyword, max_items=max_items, force=force)


@app.post("/api/subtitles/cleanup-chinese")
async def api_cleanup_chinese_subtitles(dry_run: bool = False):
    return await cleanup_chinese_auto_subtitles(dry_run=dry_run)


@app.get("/health")
async def health() -> Dict[str, Any]:
    subs = _load_json(SUBS_FILE, {})
    mp_state = _load_json(MP_SUB_STATE_FILE, {"subs": {}, "last_run": None})
    sub_state = _load_json(SUBTITLE_STATE_FILE, {"done": {}, "last_run": None})
    rank_state = _load_json(RANK_SYNC_STATE_FILE, {})
    if not isinstance(rank_state, dict):
        rank_state = {}
    cleanup_state = _load_json(PENDING_CLEANUP_STATE_FILE, {})
    if not isinstance(cleanup_state, dict):
        cleanup_state = {}
    return {
        "status": "ok",
        "version": APP_VERSION,
        "pansou_configured": bool(PANSOU_USERNAME and PANSOU_PASSWORD),
        "jyhui_configured": bool(JYHUI_USERNAME and JYHUI_PASSWORD),
        "mp_api_token_configured": bool(MP_API_TOKEN),
        "mp_login_configured": bool(MP_USERNAME and MP_PASSWORD),
        "quark_cookie_configured": bool(_read_quark_cookie()),
        "seedhub_browser_configured": bool(SEEDHUB_BROWSER_URL),
        "seedhub_session_cached": bool((_load_json(SEEDHUB_SESSION_FILE, {}) or {}).get("cookies")),
        "emby_refresh_configured": bool(EMBY_API_KEY),
        "danmu_bridge_enabled": bool(DANMU_URL and EMBY_API_KEY),
        "external_subtitle_sync_enabled": bool(EMBY_API_KEY),
        "external_subtitles_downloaded": len(sub_state.get("done") or {}),
        "telegram_alert_configured": bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID),
        "quark_min_mb": QUARK_STRM_MIN_BYTES // (1024 * 1024),
        "mikan_subscriptions": len(subs),
        "mp_sub_last_run": mp_state.get("last_run"),
        "mp_sub_last_stats": mp_state.get("last_stats") or {},
        "mp_sub_concurrency": MP_SUB_CONCURRENCY,
        "mp_sub_miss_cooldown_minutes": MP_SUB_MISS_COOLDOWN_MINUTES,
        "rank_sync_enabled": bool(RANK_SYNC_ENABLED),
        "rank_sync_initialized": bool(rank_state.get("initialized")),
        "rank_sync_last_run": rank_state.get("last_run"),
        "rank_sync_last_summary": rank_state.get("last_summary") or {},
        "pending_cleanup_enabled": bool(PENDING_CLEANUP_ENABLED),
        "pending_cleanup_poll_minutes": PENDING_CLEANUP_POLL_MINUTES,
        "pending_cleanup_last_run": cleanup_state.get("last_run"),
        "pending_cleanup_last_summary": cleanup_state.get("last_summary") or {},
    }


@app.post("/mcp")
async def mcp_endpoint(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
):
    _check_auth(authorization, x_api_key)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            status_code=400,
            content={"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}},
        )

    req_id = body.get("id")
    method = body.get("method", "")
    params = body.get("params") or {}

    if method.startswith("notifications/"):
        return JSONResponse(status_code=202, content={"status": "accepted"})

    if method == "initialize":
        client_version = params.get("protocolVersion") or "2025-03-26"
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "media-mcp", "version": APP_VERSION},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            result = await execute_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            logger.exception("Tool %s failed: %s", tool_name, exc)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"工具执行失败：{exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }
