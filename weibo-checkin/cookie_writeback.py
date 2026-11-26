# -*- coding: utf-8 -*-
"""安全的微博 Cookie 回写包装器（不修改上游镜像源码）。

通过 uvicorn cookie_writeback:app 启动：在已确认登录有效（login_info 返回 login=True）
且账号未被并发重新扫码替换的前提下，将微博接口响应里新下发的非空 Set-Cookie
合并回写到 accounts.json，尽量延长自然有效期，绝不删除已有登录凭据或记录明文值。
"""
import logging
import time
from urllib.parse import urlparse

import store
import weibo
import app as upstream_app


logger = logging.getLogger("weibo.cookie_writeback")

ALLOWED_COOKIE_SUFFIXES = ("weibo.cn", "weibo.com", "sina.com.cn")
INVALID_COOKIE_VALUES = {"", "deleted", "null", "none"}
# 忽略每次请求都会变动、与登录态续期无关的临时追踪参数，避免频繁无意义写盘。
IGNORED_COOKIE_NAMES = {"M_WEIBOCN_PARAMS"}


def _is_weibo_host(url: str) -> bool:
    host = (urlparse(str(url or "")).hostname or "").strip().lower()
    return any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_COOKIE_SUFFIXES)


def _is_valid_cookie_value(value) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    return text.lower() not in INVALID_COOKIE_VALUES


def extract_response_cookies(response) -> dict:
    """从单次 HTTP 响应中提取微博域下发的有效非空 Set-Cookie。"""
    if not _is_weibo_host(getattr(response, "url", "")):
        return {}
    now = time.time()
    updates = {}
    jar = getattr(response, "cookies", None)
    if jar is None:
        return {}
    # 兼容 requests.cookies.RequestsCookieJar（迭代 Cookie 对象）与普通 dict（测试桩）
    if isinstance(jar, dict):
        items = [(k, v, None) for k, v in jar.items()]
    else:
        items = [(c.name, c.value, getattr(c, "expires", None)) for c in jar]
    for name, value, expires in items:
        key = str(name or "").strip()
        if not key or key in IGNORED_COOKIE_NAMES:
            continue
        if expires is not None:
            try:
                if float(expires) <= now:
                    continue
            except (TypeError, ValueError):
                pass
        if not _is_valid_cookie_value(value):
            continue
        updates[key] = str(value).strip()
    return updates


def merge_refreshed_cookies(existing: dict, updates: dict) -> tuple[dict, list[str]]:
    """安全合并 Cookie：只增改非空有效值，绝不删除已有键。"""
    merged = dict(existing or {})
    changed: list[str] = []
    for key, value in (updates or {}).items():
        if not key or key in IGNORED_COOKIE_NAMES or not _is_valid_cookie_value(value):
            continue
        clean = str(value).strip()
        if merged.get(key) != clean:
            merged[key] = clean
            changed.append(key)
    changed.sort()
    return merged, changed


_BaseWeiboClient = weibo.WeiboClient


class WritebackWeiboClient(_BaseWeiboClient):
    """在已验证登录态的请求后，将微博下发的新 Cookie 安全回写到 store。"""

    def __init__(self, cookies: dict):
        self._initial_cookies = dict(cookies or {})
        self._verified_uid = ""
        self._observed_updates: dict[str, str] = {}
        super().__init__(cookies)
        hooks = self.session.hooks.setdefault("response", [])
        if isinstance(hooks, list):
            hooks.append(self._capture_response_cookies)
        else:
            self.session.hooks["response"] = [hooks, self._capture_response_cookies]

    def _capture_response_cookies(self, response, *args, **kwargs):
        del args, kwargs
        try:
            updates = extract_response_cookies(response)
            if updates:
                self._observed_updates.update(updates)
        except Exception:
            logger.debug("Ignoring cookie capture error", exc_info=True)
        return response

    def _flush_cookies(self) -> list[str]:
        if not self._verified_uid or not self._observed_updates:
            return []
        pending = dict(self._observed_updates)
        with store._lock:
            accounts = store.get_accounts()
            target = next(
                (acc for acc in accounts if str(acc.get("uid") or "").strip() == self._verified_uid),
                None,
            )
            if target is None:
                return []
            stored_cookies = dict(target.get("cookies") or {})
            # 若用户刚在并发请求期间重新扫码（SUB 已变化），放弃回写，避免旧会话覆盖新登录态。
            initial_sub = self._initial_cookies.get("SUB")
            stored_sub = stored_cookies.get("SUB")
            if initial_sub and stored_sub and stored_sub != initial_sub:
                self._observed_updates.clear()
                return []

            merged, changed = merge_refreshed_cookies(stored_cookies, pending)
            if not changed:
                self._observed_updates.clear()
                return []

            store.update_account(target["id"], cookies=merged)
            self._initial_cookies = dict(merged)
            self._observed_updates.clear()

            name = target.get("nickname") or target.get("remark") or ("微博用户" + self._verified_uid)
            # 仅记录更新的 Cookie 名称，绝不把 Cookie 值写入日志。
            store.append_log("info", "账号【%s】已自动回写更新 Cookie (%s)" % (name, ", ".join(changed)))
            return changed

    def login_info(self) -> dict:
        info = super().login_info()
        if info.get("login") and info.get("uid"):
            self._verified_uid = str(info["uid"]).strip()
            self._flush_cookies()
        else:
            # 未登录或已失效的响应绝不回写。
            self._verified_uid = ""
            self._observed_updates.clear()
        return info

    def fetch_topics(self):
        result = super().fetch_topics()
        self._flush_cookies()
        return result

    def sign(self, item):
        result = super().sign(item)
        self._flush_cookies()
        return result

    def detect(self) -> dict:
        result = super().detect()
        self._flush_cookies()
        return result


def install() -> None:
    """将安全 Cookie 回写客户端注入上游模块。"""
    weibo.WeiboClient = WritebackWeiboClient
    upstream_app.WeiboClient = WritebackWeiboClient


install()
app = upstream_app.app
