import asyncio
import hashlib
import json
import logging
import os
import re
import time
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)
logger = logging.getLogger("media-mcp")

DATA_DIR = Path(os.environ.get("MCP_DATA_DIR", "/data"))
SUBS_FILE = DATA_DIR / "mikan_subs.json"
SEEN_FILE = DATA_DIR / "mikan_seen.json"

PANSOU_URL = os.environ.get("PANSOU_URL", "https://sou.thpvip.com").rstrip("/")
PANSOU_USERNAME = os.environ.get("PANSOU_USERNAME", "")
PANSOU_PASSWORD = os.environ.get("PANSOU_PASSWORD", "")

MP_URL = os.environ.get("MP_INTERNAL_URL", "http://moviepilot:3000").rstrip("/")
MP_API_TOKEN = os.environ.get("MP_API_TOKEN", "")
MP_USERNAME = os.environ.get("MP_USERNAME", "")
MP_PASSWORD = os.environ.get("MP_PASSWORD", "")

DEFAULT_SAVE_PATH = os.environ.get("DEFAULT_SAVE_PATH", "/待整理")
MIKAN_BASE_URLS = [
    u.strip().rstrip("/")
    for u in os.environ.get("MIKAN_BASE_URLS", "https://mikanani.me,https://mikanime.tv").split(",")
    if u.strip()
]
MIKAN_POLL_MINUTES = max(5, int(os.environ.get("MIKAN_POLL_MINUTES", "30")))
MCP_AUTH_TOKEN = os.environ.get("MCP_AUTH_TOKEN", "")

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

JUNK_KEYWORDS = ("枪版", "抢先", "预告", "解说", "删减", "TC", "TS", "CAM", "HDCAM", "HDTS")
HEX40_RE = re.compile(r"\b([a-fA-F0-9]{40})\b")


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


def _format_size(num_bytes: int) -> str:
    if num_bytes <= 0:
        return ""
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.2f} {unit}" if unit in ("GB", "TB") else f"{val:.0f} {unit}"
        val /= 1024.0
    return ""


def score_pansou_item(item: Dict[str, Any]) -> Optional[int]:
    """Filter obvious junk and rank 115 PanSou search items."""
    note = str(item.get("note") or "")
    url = str(item.get("url") or "")
    if not url or ("115.com" not in url and "115cdn.com" not in url):
        return None

    upper = note.upper()
    for bad in JUNK_KEYWORDS:
        if bad.isascii():
            if re.search(rf"(?<![A-Z0-9]){re.escape(bad)}(?![A-Z0-9])", upper):
                return None
        elif bad in note:
            return None

    score = 0
    if "4K" in upper or "2160P" in upper:
        score += 40
    elif "1080P" in upper:
        score += 22
    if any(k in upper for k in ("WEB-DL", "WEBDL", "BLURAY", "REMUX", "高码")):
        score += 15
    if any(k in note for k in ("内封", "简繁", "中字", "双语", "特效", "官中", "国语")):
        score += 15
    if any(k in note for k in ("全集", "合集", "更至", "全", "年番")):
        score += 10
    if re.search(r"(?<![A-Z])DV(?![A-Z])", upper) and "HDR" not in upper:
        score -= 20

    dt = str(item.get("datetime") or "")
    if dt[:4].isdigit():
        year = int(dt[:4])
        score += max(0, (year - 2022) * 4)
    return score


def rank_pansou_results(items: List[Dict[str, Any]], limit: int = 8) -> List[Dict[str, Any]]:
    scored: List[Tuple[int, str, Dict[str, Any]]] = []
    seen_urls = set()
    for item in items:
        url = str(item.get("url") or "").strip()
        if not url or url in seen_urls:
            continue
        score = score_pansou_item(item)
        if score is None:
            continue
        seen_urls.add(url)
        scored.append((score, str(item.get("datetime") or ""), item))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    out = []
    for idx, (score, dt, item) in enumerate(scored[: max(1, min(limit, 20))], start=1):
        out.append(
            {
                "rank": idx,
                "score": score,
                "title": str(item.get("note") or "").strip(),
                "url": str(item.get("url") or "").strip(),
                "password": str(item.get("password") or "").strip(),
                "source": str(item.get("source") or "").strip(),
                "datetime": dt,
            }
        )
    return out


def parse_mikan_rss(xml_text: str) -> List[Dict[str, Any]]:
    """Parse Mikanani RSS XML (both /RSS/Search and /RSS/Bangumi) into magnet entries."""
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
    """Fetch Mikanani RSS XML with automatic mirror fallback and strict timeout."""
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

    async def search_115(self, keyword: str, limit: int = 8) -> List[Dict[str, Any]]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            if not self._token or (time.time() - self._token_ts) > 12 * 3600:
                await self._login(client)
            payload = {"kw": keyword, "cloud_types": ["115"]}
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
            raw_items = merged.get("115") or []
            return rank_pansou_results(raw_items, limit=limit)


class MoviePilotClient:
    def __init__(self) -> None:
        self._bearer: str = ""
        self._bearer_ts: float = 0.0

    async def _login_bearer(self, client: httpx.AsyncClient) -> str:
        if not MP_USERNAME or not MP_PASSWORD:
            raise RuntimeError("未配置 MP_USERNAME / MP_PASSWORD，无法调用需要登录态的离线接口")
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
        self, method: str, path: str, json_body: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=25.0) as client:
            if not self._bearer or (time.time() - self._bearer_ts) > 6 * 3600:
                await self._login_bearer(client)
            resp = await client.request(
                method,
                f"{MP_URL}{path}",
                headers={"Authorization": f"Bearer {self._bearer}"},
                json=json_body,
            )
            if resp.status_code in (401, 403):
                await self._login_bearer(client)
                resp = await client.request(
                    method,
                    f"{MP_URL}{path}",
                    headers={"Authorization": f"Bearer {self._bearer}"},
                    json=json_body,
                )
            resp.raise_for_status()
            return resp.json()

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
        return await self._bearer_request(
            "POST", "/api/v1/plugin/P115StrmHelper/offline_tasks", json_body={"page": 1, "limit": limit}
        )


pansou_client = PanSouClient()
mp_client = MoviePilotClient()
poll_lock = asyncio.Lock()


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
    async with poll_lock:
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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    task = asyncio.create_task(_mikan_poller_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="media-mcp", lifespan=lifespan)

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_pansou_115",
        "description": "在自建 PanSou (sou.thpvip.com) 搜索影视/剧集/动漫的 115 网盘分享链接，自动过滤枪版预告并按 4K/中字/全集和发布时间排序。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "片名或关键词，例如：凡人修仙传、庆余年、星际穿越"},
                "limit": {"type": "integer", "description": "返回条数（1-20，默认 8）", "default": 8},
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
        "name": "submit_115_offline",
        "description": "提交磁力链接（magnet:?）、电驴（ed2k://）或种子直链到 115 离线下载（保存到 /待整理），完成后由 MoviePilot 自动整理入库 Emby。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "links": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "磁力链接或下载链接列表",
                },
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
            "properties": {
                "limit": {"type": "integer", "description": "查看条数，默认 10", "default": 10},
            },
        },
    },
    {
        "name": "search_mikan_anime",
        "description": "通过蜜柑计划（Mikanani）官方 RSS 接口搜索动漫最新剧集/合集磁力链接（含大小与字幕组标题），可直接选磁力推给 submit_115_offline，或用 subscribe_mikan_anime 开启自动追更。",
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
        "description": "订阅蜜柑计划番剧 RSS 自动追更（支持按关键词搜索 RSS 或指定 bangumi_id）：后台每 30 分钟自动巡检新集磁力并推送到 115 离线下载（/待整理），自动去重、自动整理入库 Emby。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "追更关键词（用于 /RSS/Search，例如：葬送的芙莉莲）"},
                "bangumi_id": {"type": "string", "description": "可选：蜜柑计划数字 bangumi_id（填了则改用 /RSS/Bangumi）"},
                "subgroup_id": {"type": "string", "description": "可选：配合 bangumi_id 使用的字幕组 ID"},
                "keyword_filter": {"type": "string", "description": "可选：必须包含的字幕组/画质关键词，如 喵萌 简日 1080p"},
                "exclude_filter": {"type": "string", "description": "可选：排除关键词，如 繁日 BIG5"},
                "fetch_now": {"type": "boolean", "description": "订阅后是否立即抓取当前匹配集数推送 115 离线，默认 true", "default": True},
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
                "action": {
                    "type": "string",
                    "enum": ["list", "remove", "check_now"],
                    "description": "list=查看订阅列表，remove=取消指定 sub_id 订阅，check_now=立即巡检推送新集",
                },
                "sub_id": {"type": "string", "description": "action=remove 时必填，action=check_now 时可选"},
            },
            "required": ["action"],
        },
    },
]


async def execute_tool(name: str, args: Dict[str, Any]) -> Any:
    if name == "search_pansou_115":
        keyword = str(args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("keyword 不能为空")
        limit = int(args.get("limit") or 8)
        items = await pansou_client.search_115(keyword, limit=limit)
        return {"keyword": keyword, "count": len(items), "results": items}

    if name == "transfer_115_share":
        share_url = str(args.get("share_url") or "").strip()
        pan_path = str(args.get("pan_path") or DEFAULT_SAVE_PATH).strip()
        if not share_url:
            raise ValueError("share_url 不能为空")
        return await mp_client.transfer_115_share(share_url, pan_path=pan_path)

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
        return {
            "keyword": keyword,
            "rss_url": rss_url,
            "total_matched": len(items),
            "results": items[:limit],
        }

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


@app.get("/health")
async def health() -> Dict[str, Any]:
    subs = _load_json(SUBS_FILE, {})
    return {
        "status": "ok",
        "pansou_configured": bool(PANSOU_USERNAME and PANSOU_PASSWORD),
        "mp_api_token_configured": bool(MP_API_TOKEN),
        "mp_login_configured": bool(MP_USERNAME and MP_PASSWORD),
        "mikan_subscriptions": len(subs),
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
                "serverInfo": {"name": "media-mcp", "version": "1.1.0"},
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
