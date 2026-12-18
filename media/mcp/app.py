import asyncio
import html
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
MIKAN_BASE_URL = os.environ.get("MIKAN_BASE_URL", "https://mikanani.me").rstrip("/")
MIKAN_POLL_MINUTES = max(5, int(os.environ.get("MIKAN_POLL_MINUTES", "30")))
MCP_AUTH_TOKEN = os.environ.get("MCP_AUTH_TOKEN", "")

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
    # Avoid pure Dolby Vision (Profile 5) without HDR fallback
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


def parse_mikan_search_html(raw_html: str, limit: int = 10) -> List[Dict[str, str]]:
    """Parse Mikanani search page HTML into bangumi_id + title entries."""
    results: List[Dict[str, str]] = []
    seen = set()
    # Pattern matches bangumi cards: <a href="/Home/Bangumi/1234" ...>...<div class="an-text" title="Title">
    card_pattern = re.compile(
        r'href="/Home/Bangumi/(\d+)"[^>]*>.*?<div[^>]*class="an-text"[^>]*title="([^"]+)"',
        re.S,
    )
    for m in card_pattern.finditer(raw_html):
        bid, title = m.group(1), html.unescape(m.group(2)).strip()
        if bid not in seen:
            seen.add(bid)
            results.append(
                {
                    "bangumi_id": bid,
                    "title": title,
                    "rss_url": f"{MIKAN_BASE_URL}/RSS/Bangumi?bangumiId={bid}",
                }
            )
            if len(results) >= limit:
                break

    if not results:
        fallback_re = re.compile(r'href="/Home/Bangumi/(\d+)"[^>]*>([^<]{2,120})</a>')
        for m in fallback_re.finditer(raw_html):
            bid, title = m.group(1), html.unescape(m.group(2)).strip()
            if bid not in seen and title:
                seen.add(bid)
                results.append(
                    {
                        "bangumi_id": bid,
                        "title": title,
                        "rss_url": f"{MIKAN_BASE_URL}/RSS/Bangumi?bangumiId={bid}",
                    }
                )
                if len(results) >= limit:
                    break
    return results


def parse_mikan_subgroups_html(raw_html: str) -> List[Dict[str, str]]:
    """Parse available fansub groups on a Mikanani bangumi detail page."""
    groups: List[Dict[str, str]] = []
    seen = set()
    pat = re.compile(
        r'class="subgroup-text"[^>]*id="(\d+)"[^>]*>.*?<a[^>]*>([^<]+)</a>',
        re.S,
    )
    for m in pat.finditer(raw_html):
        sid, name = m.group(1), html.unescape(m.group(2)).strip()
        if sid not in seen and name:
            seen.add(sid)
            groups.append({"subgroup_id": sid, "name": name})
    if not groups:
        pat2 = re.compile(r'data-anchor="#(\d+)"[^>]*>([^<]+)</a>')
        for m in pat2.finditer(raw_html):
            sid, name = m.group(1), html.unescape(m.group(2)).strip()
            if sid not in seen and name:
                seen.add(sid)
                groups.append({"subgroup_id": sid, "name": name})
    return groups


def parse_mikan_rss(xml_text: str) -> List[Dict[str, str]]:
    """Parse Mikanani RSS XML and convert episode hashes into magnet links."""
    items: List[Dict[str, str]] = []
    root = ET.fromstring(xml_text)
    for elem in root.findall("./channel/item"):
        title = (elem.findtext("title") or "").strip()
        link = (elem.findtext("link") or "").strip()
        guid = (elem.findtext("guid") or "").strip()
        enclosure = elem.find("enclosure")
        torrent_url = enclosure.attrib.get("url", "").strip() if enclosure is not None else ""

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
                "link": magnet,
                "page": link,
            }
        )
    return items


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
        async with httpx.AsyncClient(timeout=25.0) as client:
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
        async with httpx.AsyncClient(timeout=30.0) as client:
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
            raise RuntimeError("未配置 MP_API_TOKEN，请填写 MoviePilot 系统设置中的 API_TOKEN")
        async with httpx.AsyncClient(timeout=45.0) as client:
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


async def poll_mikan_once(target_bangumi_id: Optional[str] = None) -> Dict[str, Any]:
    async with poll_lock:
        subs: Dict[str, Dict[str, Any]] = _load_json(SUBS_FILE, {})
        seen: Dict[str, str] = _load_json(SEEN_FILE, {})
        summary: List[Dict[str, Any]] = []

        if not subs:
            return {"checked": 0, "submitted": 0, "details": []}

        total_submitted = 0
        async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
            for bid, sub in list(subs.items()):
                if target_bangumi_id and bid != target_bangumi_id:
                    continue
                rss_url = f"{MIKAN_BASE_URL}/RSS/Bangumi?bangumiId={bid}"
                if sub.get("subgroup_id"):
                    rss_url += f"&subgroupid={sub['subgroup_id']}"
                kw_filter = str(sub.get("keyword_filter") or "").strip().lower()
                save_path = str(sub.get("save_path") or DEFAULT_SAVE_PATH)

                try:
                    resp = await client.get(rss_url)
                    resp.raise_for_status()
                    episodes = parse_mikan_rss(resp.text)
                except Exception as exc:
                    logger.warning("Mikan RSS poll failed for %s: %s", bid, exc)
                    summary.append({"bangumi_id": bid, "title": sub.get("title", ""), "error": str(exc)})
                    continue

                new_links: List[str] = []
                new_items: List[Dict[str, str]] = []
                for ep in episodes:
                    if ep["uid"] in seen:
                        continue
                    if kw_filter and kw_filter not in ep["title"].lower():
                        continue
                    new_links.append(ep["link"])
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
                        "bangumi_id": bid,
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
        "description": "在蜜柑计划（mikanani.me）搜索当季新番或动漫，返回 bangumi_id、标题以及可选字幕组列表，方便订阅每周自动追更。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "动漫名称关键词"},
                "with_subgroups": {"type": "boolean", "description": "是否同时查询首个匹配番剧的字幕组列表，默认 true", "default": True},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "subscribe_mikan_anime",
        "description": "订阅蜜柑计划番剧 RSS 自动追更：后台每 30 分钟自动巡检新集磁力并推送到 115 离线下载（/待整理），自动去重、自动整理入库 Emby。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bangumi_id": {"type": "string", "description": "蜜柑计划的 bangumi_id（从 search_mikan_anime 获取）"},
                "title": {"type": "string", "description": "番剧名称"},
                "subgroup_id": {"type": "string", "description": "可选：指定字幕组 subgroup_id，避免重复抓取多个字幕组"},
                "keyword_filter": {"type": "string", "description": "可选：标题关键词过滤，如 简日、CHS、1080P"},
                "fetch_now": {"type": "boolean", "description": "订阅后是否立即抓取当前 RSS 里的集数推送离线，默认 true", "default": True},
            },
            "required": ["bangumi_id"],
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
                    "description": "list=查看订阅列表，remove=取消指定 bangumi_id 订阅，check_now=立即巡检推送新集",
                },
                "bangumi_id": {"type": "string", "description": "action=remove 时必填，action=check_now 时可选"},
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
        with_subgroups = bool(args.get("with_subgroups", True))
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(f"{MIKAN_BASE_URL}/Home/Search", params={"searchstr": keyword})
            resp.raise_for_status()
            bangumis = parse_mikan_search_html(resp.text, limit=10)
            if with_subgroups and bangumis:
                top_id = bangumis[0]["bangumi_id"]
                try:
                    detail = await client.get(f"{MIKAN_BASE_URL}/Home/Bangumi/{top_id}")
                    detail.raise_for_status()
                    bangumis[0]["subgroups"] = parse_mikan_subgroups_html(detail.text)[:15]
                except Exception as exc:
                    bangumis[0]["subgroups_error"] = str(exc)
        return {"keyword": keyword, "count": len(bangumis), "results": bangumis}

    if name == "subscribe_mikan_anime":
        bid = str(args.get("bangumi_id") or "").strip()
        if not bid.isdigit():
            raise ValueError("bangumi_id 必须是数字")
        subs: Dict[str, Dict[str, Any]] = _load_json(SUBS_FILE, {})
        subs[bid] = {
            "bangumi_id": bid,
            "title": str(args.get("title") or f"Bangumi-{bid}").strip(),
            "subgroup_id": str(args.get("subgroup_id") or "").strip(),
            "keyword_filter": str(args.get("keyword_filter") or "").strip(),
            "save_path": DEFAULT_SAVE_PATH,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _save_json(SUBS_FILE, subs)
        poll_res = None
        if bool(args.get("fetch_now", True)):
            poll_res = await poll_mikan_once(target_bangumi_id=bid)
        return {"subscribed": subs[bid], "poll_result": poll_res}

    if name == "manage_mikan_subscriptions":
        action = str(args.get("action") or "list").strip()
        bid = str(args.get("bangumi_id") or "").strip()
        subs: Dict[str, Dict[str, Any]] = _load_json(SUBS_FILE, {})
        if action == "list":
            return {"count": len(subs), "subscriptions": list(subs.values())}
        if action == "remove":
            if not bid or bid not in subs:
                return {"removed": False, "msg": f"未找到订阅 {bid}"}
            removed = subs.pop(bid)
            _save_json(SUBS_FILE, subs)
            return {"removed": True, "subscription": removed}
        if action == "check_now":
            return await poll_mikan_once(target_bangumi_id=bid or None)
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

    # JSON-RPC notifications have no id and expect HTTP 202 Accepted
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
                "serverInfo": {"name": "media-mcp", "version": "1.0.0"},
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
