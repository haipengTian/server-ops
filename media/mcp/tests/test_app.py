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


def test_parse_mikan_rss_and_filters():
    sample_rss = '''<?xml version="1.0" encoding="utf-8"?>
    <rss version="2.0">
      <channel>
        <item>
          <title>【喵萌奶茶屋】[葬送的芙莉莲][29-38][1080p][简日双语]</title>
          <link>https://mikanani.me/Home/Episode/0123456789abcdef0123456789abcdef01234567</link>
          <torrent xmlns="https://mikanani.me/0.1/">
            <contentLength>8160437760</contentLength>
            <pubDate>2026-10-17T23:42:00</pubDate>
          </torrent>
          <enclosure type="application/x-bittorrent" length="8160437760" url="https://mikanani.me/Download/20261017/0123456789abcdef0123456789abcdef01234567.torrent" />
        </item>
      </channel>
    </rss>
    '''
    eps = mod.parse_mikan_rss(sample_rss)
    assert len(eps) == 1
    assert eps[0]["uid"] == "0123456789abcdef0123456789abcdef01234567"
    assert eps[0]["size"] == "7.60 GB"
    assert eps[0]["pub_date"] == "2026-10-17T23:42:00"
    assert eps[0]["magnet"].startswith("magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567")
    assert mod._matches_filters(eps[0]["title"], "喵萌 简日", "繁日")
    assert not mod._matches_filters(eps[0]["title"], "喵萌 繁日", "")


if __name__ == "__main__":
    test_rank_pansou_results_filters_junk_and_sorts()
    test_parse_mikan_rss_and_filters()
    print("ALL_MCP_TESTS_OK")
