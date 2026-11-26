"""Unit tests for safe Weibo Cookie write-back wrapper."""

from http.cookiejar import Cookie
import importlib.util
from pathlib import Path
import sys
import threading
import time
from types import ModuleType, SimpleNamespace
import unittest


MODULE_PATH = Path(__file__).resolve().parents[1] / "cookie_writeback.py"


def _make_cookie(name: str, value: str, *, expires=None) -> Cookie:
    return Cookie(
        version=0,
        name=name,
        value=value,
        port=None,
        port_specified=False,
        domain=".weibo.cn",
        domain_specified=True,
        domain_initial_dot=True,
        path="/",
        path_specified=True,
        secure=True,
        expires=expires,
        discard=expires is None,
        comment=None,
        comment_url=None,
        rest={},
        rfc2109=False,
    )


def _load_wrapper(fake_store, fake_weibo, fake_app):
    saved = {name: sys.modules.get(name) for name in ("store", "weibo", "app", "cookie_writeback_test")}
    sys.modules["store"] = fake_store
    sys.modules["weibo"] = fake_weibo
    sys.modules["app"] = fake_app
    try:
        spec = importlib.util.spec_from_file_location("cookie_writeback_test", MODULE_PATH)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["cookie_writeback_test"] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        for name, orig in saved.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig


def _build_fakes(accounts: list[dict], *, responses_by_method: dict):
    logs: list[tuple[str, str]] = []
    updates_written: list[tuple[str, dict]] = []

    fake_store = ModuleType("store")
    fake_store._lock = threading.RLock()
    fake_store.get_accounts = lambda: [dict(acc, cookies=dict(acc["cookies"])) for acc in accounts]

    def update_account(acc_id, **fields):
        for acc in accounts:
            if acc["id"] == acc_id:
                acc.update(fields)
                updates_written.append((acc_id, dict(fields)))
                return acc
        return None

    fake_store.update_account = update_account
    fake_store.append_log = lambda kind, msg: logs.append((kind, msg))

    class FakeSession:
        def __init__(self):
            self.cookies = {}
            self.hooks = {"response": []}

        def emit(self, response):
            for hook in list(self.hooks.get("response", [])):
                hook(response)

    class BaseWeiboClient:
        def __init__(self, cookies):
            self.session = FakeSession()
            self.session.cookies.update(cookies)

        def login_info(self):
            resp, result = responses_by_method["login_info"]
            if resp is not None:
                self.session.emit(resp)
            return result

        def fetch_topics(self):
            resp, result = responses_by_method.get("fetch_topics", (None, ([], 0, 0)))
            if resp is not None:
                self.session.emit(resp)
            return result

        def sign(self, item):
            resp, result = responses_by_method.get("sign", (None, (True, "ok")))
            if resp is not None:
                self.session.emit(resp)
            return result

        def detect(self):
            resp, result = responses_by_method.get("detect", (None, {"total": 0, "done": 0, "pending": []}))
            if resp is not None:
                self.session.emit(resp)
            return result

    fake_weibo = ModuleType("weibo")
    fake_weibo.WeiboClient = BaseWeiboClient

    fake_app = ModuleType("app")
    fake_app.WeiboClient = BaseWeiboClient
    fake_app.app = SimpleNamespace(title="upstream-fastapi")

    return fake_store, fake_weibo, fake_app, logs, updates_written


class CookieWritebackTests(unittest.TestCase):
    def test_refreshes_valid_cookies_and_logs_only_names(self):
        accounts = [{"id": "a1", "uid": "12345", "nickname": "小明", "cookies": {"SUB": "old-sub", "SUBP": "keep-subp"}}]
        future = time.time() + 86400 * 30
        login_resp = SimpleNamespace(
            url="https://m.weibo.cn/api/config",
            cookies=[
                _make_cookie("SUB", "new-secret-sub-value", expires=future),
                _make_cookie("XSRF-TOKEN", "fresh-xsrf", expires=future),
                _make_cookie("M_WEIBOCN_PARAMS", "noisy-param", expires=future),
            ],
        )
        fake_store, fake_weibo, fake_app, logs, written = _build_fakes(
            accounts,
            responses_by_method={"login_info": (login_resp, {"login": True, "uid": "12345"})},
        )
        mod = _load_wrapper(fake_store, fake_weibo, fake_app)
        self.assertIs(mod.app, fake_app.app)
        self.assertIs(fake_app.WeiboClient, mod.WritebackWeiboClient)

        client = fake_app.WeiboClient(accounts[0]["cookies"])
        info = client.login_info()
        self.assertTrue(info["login"])
        self.assertEqual(accounts[0]["cookies"]["SUB"], "new-secret-sub-value")
        self.assertEqual(accounts[0]["cookies"]["SUBP"], "keep-subp")
        self.assertEqual(accounts[0]["cookies"]["XSRF-TOKEN"], "fresh-xsrf")
        self.assertNotIn("M_WEIBOCN_PARAMS", accounts[0]["cookies"])
        self.assertEqual(len(written), 1)
        self.assertEqual(len(logs), 1)
        # Never leak secret cookie values in logs.
        self.assertIn("SUB, XSRF-TOKEN", logs[0][1])
        self.assertNotIn("new-secret-sub-value", logs[0][1])

        # Identical values on a subsequent call do not trigger redundant writes.
        client.login_info()
        self.assertEqual(len(written), 1)

    def test_never_deletes_or_overwrites_with_deleted_expired_or_unauthenticated_cookies(self):
        accounts = [{"id": "a1", "uid": "12345", "nickname": "小明", "cookies": {"SUB": "good-sub", "ALF": "good-alf"}}]
        past = time.time() - 60
        bad_resp = SimpleNamespace(
            url="https://m.weibo.cn/api/config",
            cookies=[
                _make_cookie("SUB", "deleted"),
                _make_cookie("ALF", ""),
                _make_cookie("SUBP", "expired-val", expires=past),
            ],
        )
        fake_store, fake_weibo, fake_app, logs, written = _build_fakes(
            accounts,
            responses_by_method={"login_info": (bad_resp, {"login": True, "uid": "12345"})},
        )
        _load_wrapper(fake_store, fake_weibo, fake_app)

        client = fake_app.WeiboClient(accounts[0]["cookies"])
        client.login_info()
        self.assertEqual(accounts[0]["cookies"], {"SUB": "good-sub", "ALF": "good-alf"})
        self.assertEqual(written, [])
        self.assertEqual(logs, [])

        # Unauthenticated login_info response never writes back even valid-looking cookies.
        unauth_resp = SimpleNamespace(
            url="https://m.weibo.cn/api/config",
            cookies=[_make_cookie("SUB", "guest-sub")],
        )
        fake_store2, fake_weibo2, fake_app2, _, written2 = _build_fakes(
            accounts,
            responses_by_method={"login_info": (unauth_resp, {"login": False, "uid": ""})},
        )
        _load_wrapper(fake_store2, fake_weibo2, fake_app2)
        fake_app2.WeiboClient(accounts[0]["cookies"]).login_info()
        self.assertEqual(written2, [])
        self.assertEqual(accounts[0]["cookies"]["SUB"], "good-sub")

    def test_aborts_writeback_if_concurrent_qr_relogin_replaced_sub(self):
        accounts = [{"id": "a1", "uid": "12345", "nickname": "小明", "cookies": {"SUB": "old-sub"}}]
        sign_resp = SimpleNamespace(
            url="https://m.weibo.cn/api/container/button",
            cookies=[_make_cookie("XSRF-TOKEN", "from-old-session")],
        )
        fake_store, fake_weibo, fake_app, _, written = _build_fakes(
            accounts,
            responses_by_method={
                "login_info": (None, {"login": True, "uid": "12345"}),
                "sign": (sign_resp, (True, "ok")),
            },
        )
        _load_wrapper(fake_store, fake_weibo, fake_app)

        client = fake_app.WeiboClient(accounts[0]["cookies"])
        client.login_info()
        # Simulate user re-scanning QR code concurrently while check-in is running.
        accounts[0]["cookies"] = {"SUB": "brand-new-qr-sub", "XSRF-TOKEN": "brand-new-xsrf"}
        client.sign({"name": "测试超话"})

        self.assertEqual(written, [])
        self.assertEqual(accounts[0]["cookies"]["SUB"], "brand-new-qr-sub")
        self.assertEqual(accounts[0]["cookies"]["XSRF-TOKEN"], "brand-new-xsrf")

    def test_ignores_non_weibo_hosts(self):
        accounts = [{"id": "a1", "uid": "12345", "nickname": "小明", "cookies": {"SUB": "good-sub"}}]
        other_resp = SimpleNamespace(
            url="https://example.com/callback",
            cookies=[_make_cookie("SUB", "hijacked")],
        )
        fake_store, fake_weibo, fake_app, _, written = _build_fakes(
            accounts,
            responses_by_method={"login_info": (other_resp, {"login": True, "uid": "12345"})},
        )
        _load_wrapper(fake_store, fake_weibo, fake_app)
        fake_app.WeiboClient(accounts[0]["cookies"]).login_info()
        self.assertEqual(written, [])
        self.assertEqual(accounts[0]["cookies"]["SUB"], "good-sub")


if __name__ == "__main__":
    unittest.main()
