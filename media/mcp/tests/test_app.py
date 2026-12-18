import importlib.util
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "app.py"
spec = importlib.util.spec_from_file_location("media_mcp_app", MODULE_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(mod)


def test_rank_pansou_results_filters_junk_and_sorts():
    raw = [
        {"url": "https://115cdn.com/s/cam1?password=1111", "note": "某电影 TC 枪版 1080P", "datetime": "2026-12-01T00:00:00Z"},
        {"url": "https://quark.cn/s/abc", "note": "某电影 4K", "datetime": "2026-12-01T00:00:00Z"},
        {"url": "https://115cdn.com/s/good1080?password=2222", "note": "凡人修仙传 1080P 全集", "datetime": "2025-10-01T00:00:00Z"},
        {"url": "https://115cdn.com/s/best4k?password=3333", "note": "凡人修仙传 4K WEB-DL 内封简繁 全集", "datetime": "2026-12-10T00:00:00Z"},
    ]
    ranked = mod.rank_pansou_results(raw, limit=5)
    assert len(ranked) == 2
    assert ranked[0]["url"].endswith("best4k?password=3333")
    assert ranked[1]["url"].endswith("good1080?password=2222")


def test_parse_mikan_search_and_rss():
    sample_html = '''
    <ul class="list-inline an-ul">
      <li>
        <a href="/Home/Bangumi/3521" target="_blank">
          <div class="an-info"><div class="an-text" title="葬送的芙莉莲 第二季">葬送的芙莉莲 第二季</div></div>
        </a>
      </li>
    </ul>
    '''
    bangumis = mod.parse_mikan_search_html(sample_html)
    assert len(bangumis) == 1
    assert bangumis[0]["bangumi_id"] == "3521"
    assert bangumis[0]["title"] == "葬送的芙莉莲 第二季"

    sample_rss = '''<?xml version="1.0" encoding="utf-8"?>
    <rss version="2.0">
      <channel>
        <item>
          <title>[LoliHouse] Frieren - 01 [WebRip 1080p][简日内封]</title>
          <link>https://mikanani.me/Home/Episode/0123456789abcdef0123456789abcdef01234567</link>
          <enclosure type="application/x-bittorrent" url="https://mikanani.me/Download/20261218/0123456789abcdef0123456789abcdef01234567.torrent" />
        </item>
      </channel>
    </rss>
    '''
    eps = mod.parse_mikan_rss(sample_rss)
    assert len(eps) == 1
    assert eps[0]["uid"] == "0123456789abcdef0123456789abcdef01234567"
    assert eps[0]["link"].startswith("magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567")


if __name__ == "__main__":
    test_rank_pansou_results_filters_junk_and_sorts()
    test_parse_mikan_search_and_rss()
    print("ALL_MCP_TESTS_OK")
