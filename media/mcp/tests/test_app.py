import importlib.util
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "app.py"
spec = importlib.util.spec_from_file_location("media_mcp_app", MODULE_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(mod)


def test_rank_pansou_multi_types():
    raw_115 = [
        {"url": "https://115cdn.com/s/cam1?password=1111", "note": "某电影 TC 枪版 1080P", "datetime": "2026-12-01T00:00:00Z"},
        {"url": "https://quark.cn/s/abc", "note": "某电影 4K", "datetime": "2026-12-01T00:00:00Z"},
        {"url": "https://115cdn.com/s/rar1?password=9999", "note": "凡人修仙传 4K RAR 压缩包 解压密码123", "datetime": "2026-12-12T00:00:00Z"},
        {"url": "https://115cdn.com/s/good1080?password=2222", "note": "凡人修仙传 1080P 全集", "datetime": "2025-10-01T00:00:00Z"},
        {"url": "https://115cdn.com/s/best4k?password=3333", "note": "凡人修仙传 4K WEB-DL 内封简繁 全集", "datetime": "2026-12-10T00:00:00Z"},
    ]
    ranked = mod.rank_pansou_results(raw_115, limit=5, cloud_type="115")
    assert len(ranked) == 3
    assert ranked[0]["url"].endswith("best4k?password=3333")
    assert ranked[0]["auto_import"] is True
    assert ranked[-1]["url"].endswith("rar1?password=9999")
    assert "warning" in ranked[-1]

    raw_mag = [
        {"url": "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567", "note": "星际穿越 2014 4K BluRay 内封简繁", "datetime": "2026-01-01T00:00:00Z"},
        {"url": "magnet:?xt=urn:btih:0123456789ABCDEF0123456789ABCDEF01234567&dn=dup", "note": "duplicate hash", "datetime": "2026-01-01T00:00:00Z"},
    ]
    ranked_mag = mod.rank_pansou_results(raw_mag, limit=5, cloud_type="magnet")
    assert len(ranked_mag) == 1
    assert ranked_mag[0]["auto_import"] is True

    raw_quark = [
        {"url": "https://pan.quark.cn/s/5eabc57bbdf0", "note": "沙丘 2021 4K WEB-DL", "datetime": "2026-01-01T00:00:00Z"},
    ]
    ranked_q = mod.rank_pansou_results(raw_quark, limit=5, cloud_type="quark")
    assert len(ranked_q) == 1
    assert ranked_q[0]["auto_import"] is False


def test_subscription_candidate_matching():
    good = {"title": "沙丘2 (2024) 4K WEB-DL 内封简繁"}
    wrong_year = {"title": "沙丘2 (1984) 4K BluRay"}
    no_hd = {"title": "沙丘2 (2024) 资源合集"}
    assert mod.matches_subscription_candidate(good, "沙丘2", "2024", "电影") is True
    assert mod.matches_subscription_candidate(wrong_year, "沙丘2", "2024", "电影") is False
    assert mod.matches_subscription_candidate(no_hd, "沙丘2", "2024", "电影") is False

    tv_s2 = {"title": "庆余年 (2019) S02 4K WEB-DL 全集"}
    tv_s1_only = {"title": "庆余年 (2019) S01 4K WEB-DL"}
    assert mod.matches_subscription_candidate(tv_s2, "庆余年", "2019", "电视剧", season=2) is True
    assert mod.matches_subscription_candidate(tv_s1_only, "庆余年", "2019", "电视剧", season=2) is False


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
    assert mod._matches_filters(eps[0]["title"], "喵萌 简日", "繁日")


if __name__ == "__main__":
    test_rank_pansou_multi_types()
    test_subscription_candidate_matching()
    test_parse_mikan_rss_and_filters()
    print("ALL_MCP_TESTS_OK")
