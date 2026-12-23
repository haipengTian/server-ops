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

    raw_quark = [
        {"url": "https://pan.quark.cn/s/5eabc57bbdf0", "note": "沙丘 2021 4K WEB-DL", "datetime": "2026-01-01T00:00:00Z"},
    ]
    ranked_q = mod.rank_pansou_results(raw_quark, limit=5, cloud_type="quark")
    assert len(ranked_q) == 1
    assert ranked_q[0]["auto_import"] is True


def test_quark_helpers():
    pwd_id, code = mod.parse_quark_share_url("https://pan.quark.cn/s/5eabc57bbdf0?pwd=abcd")
    assert pwd_id == "5eabc57bbdf0"
    assert code == "abcd"

    canon, local = mod.resolve_quark_category("国产剧集")
    assert canon == "国产剧"
    assert local == "tv/国产剧"

    strm_url = mod.build_openlist_strm_url("/quark/媒体库/华语电影/流浪地球.mkv", sign="abc:0")
    assert "/d/quark/" in strm_url
    assert strm_url.endswith(".mkv?sign=abc:0")


def test_subscription_candidate_matching():
    good = {"title": "沙丘2 (2024) 4K WEB-DL 内封简繁"}
    wrong_year = {"title": "沙丘2 (1984) 4K BluRay"}
    no_hd = {"title": "沙丘2 (2024) 资源合集"}
    assert mod.matches_subscription_candidate(good, "沙丘2", "2024", "电影") is True
    assert mod.matches_subscription_candidate(wrong_year, "沙丘2", "2024", "电影") is False
    assert mod.matches_subscription_candidate(no_hd, "沙丘2", "2024", "电影") is False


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
    assert eps[0]["size"] == "7.60 GB"
    assert mod._matches_filters(eps[0]["title"], "喵萌 简日", "繁日")


def test_non_feature_filtering_and_extra_penalty():
    assert mod.is_non_feature_media("PV/[DBD-Raws][Conan][PV][02].mkv") is True
    assert mod.is_non_feature_media("menu/[DBD-Raws][Conan][menu][01].mkv") is True
    assert mod.is_non_feature_media("特典映像/Tokuten.mkv") is True
    assert mod.is_non_feature_media("SP01.mkv") is True
    assert mod.is_non_feature_media("NCOP_01.mkv") is True
    assert mod.is_non_feature_media("名侦探柯南 - S01E1197 - 第 1197 集.mkv") is False
    assert mod.is_non_feature_media("星际穿越.2014.4K.WEB-DL.mp4") is False

    raw = [
        {"url": "https://115cdn.com/s/bdextra?password=1111", "note": "柯南剧场版29 正片+SP+特典映像 1080P BDRip", "datetime": "2026-12-10T00:00:00Z"},
        {"url": "https://115cdn.com/s/cleanweb?password=2222", "note": "柯南剧场版29 1080P WEB-DL 简繁中字", "datetime": "2026-12-10T00:00:00Z"},
    ]
    ranked = mod.rank_pansou_results(raw, limit=5, cloud_type="115")
    assert ranked[0]["url"].endswith("cleanweb?password=2222")


def test_pipeline_diagnosis():
    stage, diag, _ = mod._diagnose_pipeline(
        "名侦探柯南", [], [], [{"name": "a"}], [], [{"src": "x"}], {"count": 0}, {"ready_to_play": False}
    )
    assert stage == "transfer_failed_in_pending"
    assert "整理失败" in diag

    stage2, _, _ = mod._diagnose_pipeline(
        "星际穿越", [], [], [], [], [], {"count": 1}, {"ready_to_play": True, "movies": 1, "series": 0, "episodes": 0}
    )
    assert stage2 == "emby_ready"


def test_ddp_comments_to_bili_xml():
    xml = mod.ddp_comments_to_bili_xml([
        {"p": "12.5,1,16777215,u1", "m": "前方高能 <100%> & 测试"},
        {"p": "bad,1,0", "m": "skip"},
        {"p": "30.0,5,16711680,u2", "m": "顶部弹幕"},
    ])
    assert xml.startswith('<?xml version="1.0" encoding="utf-8"?><i>')
    assert 'p="12.50,1,25,16777215,0,0,0,0"' in xml
    assert "前方高能 &lt;100%&gt; &amp; 测试" in xml
    assert 'p="30.00,5,25,16711680,0,0,0,0"' in xml
    assert "skip" not in xml


def test_normalize_quark_strm_rel_parts():
    assert mod.clean_quark_show_name("D 斗破苍穹 1-4季+特别篇") == "斗破苍穹"
    assert mod.clean_quark_show_name("斗破苍穹 (2017)") == "斗破苍穹 (2017)"
    assert mod.normalize_quark_strm_rel_parts(["D 斗破苍穹 1-4季+特别篇", "第01季", "第01话 超清(720P).mp4"], True) == [
        "斗破苍穹", "Season 1", "第01话 超清(720P).mp4"
    ]
    assert mod.normalize_quark_strm_rel_parts(["D 斗破苍穹 1-4季+特别篇", "第02季", "01.mp4"], True) == [
        "斗破苍穹", "Season 2", "01.mp4"
    ]
    assert mod.normalize_quark_strm_rel_parts(["D 斗破苍穹 1-4季+特别篇", "斗破苍穹缘起4K", "01.mp4"], True) == [
        "斗破苍穹", "Season 0", "斗破苍穹缘起4K - 01.mp4"
    ]
    assert mod.normalize_quark_strm_rel_parts(["完美世界 (2021)", "劇场版 ⑨刧燓兲", "movie.mkv"], True) == [
        "完美世界 (2021)", "Season 0", "劇场版 ⑨刧燓兲 - movie.mkv"
    ]
    assert mod.normalize_quark_strm_rel_parts(["星际穿越.mp4"], False) == ["星际穿越.mp4"]


def test_strict_pansou_filters_and_public_bt_rss():
    raw = [
        {"url": "https://pan.quark.cn/s/ebook1", "note": "完美世界 辰东 小说全集 EPUB TXT", "datetime": "2026-10-01"},
        {"url": "https://pan.quark.cn/s/mega1", "note": "500部国漫4K大合集 含完美世界", "datetime": "2026-10-01"},
        {"url": "https://pan.quark.cn/s/zip1", "note": "完美世界 4K 全集 ZIP压缩包", "datetime": "2026-10-01"},
        {"url": "https://pan.quark.cn/s/clean4k", "note": "完美世界 (2021) 4K WEB-DL 全集 中字", "datetime": "2026-10-01"},
        {"url": "https://pan.quark.cn/s/unrelated", "note": "流浪地球2 4K 2023", "datetime": "2026-10-01"},
    ]
    ranked = mod.rank_pansou_results(raw, limit=5, cloud_type="quark", keyword="完美世界", quality="4k", exclude_archives=True)
    assert len(ranked) == 2
    assert ranked[0]["url"].endswith("clean4k")
    assert all("ebook1" not in r["url"] and "zip1" not in r["url"] and "unrelated" not in r["url"] for r in ranked)

    sample_nyaa = '''<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:nyaa="https://nyaa.si/xmlns/nyaa">
      <channel>
        <item>
          <title>[LoliHouse] Frieren - 01-28 [BDRip 1080p HEVC-10bit]</title>
          <link>https://nyaa.si/view/123456</link>
          <nyaa:infoHash>abcdef0123456789abcdef0123456789abcdef01</nyaa:infoHash>
          <nyaa:size>12.5 GiB</nyaa:size>
          <nyaa:seeders>88</nyaa:seeders>
        </item>
      </channel>
    </rss>'''
    parsed = mod.parse_public_bt_rss(sample_nyaa, "nyaa")
    assert len(parsed) == 1
    assert parsed[0]["seeders"] == 88
    assert parsed[0]["size"] == "12.5 GiB"
    assert parsed[0]["magnet"].startswith("magnet:?xt=urn:btih:abcdef0123456789")


def test_jyhui_html_parsers():
    search_html = '''
    <div id="movie-grid" class="movie-grid">
      <div class="movie-card">
        <a href="https://www.jyhui.net/movie/8294">
          <div class="movie-poster"><div class="movie-rating">7.9</div></div>
          <h3 class="movie-title">《星际穿越》中的科学</h3>
        </a>
      </div>
      <div class="movie-card">
        <a href="https://www.jyhui.net/movie/808462">
          <div class="movie-poster"><div class="movie-rating">9.4</div></div>
          <h3 class="movie-title">星际穿越</h3>
        </a>
      </div>
    </div>'''
    cards = mod.JyhuiClient.parse_search_html(search_html, keyword="星际穿越")
    assert len(cards) == 2
    assert cards[0]["title"] == "星际穿越"
    assert cards[0]["url"].endswith("/movie/808462")

    detail_html = '''
    <div>年份 | 2026</div>
    <ul class="magnet-list">
      <li class="magnet-item">
        <span class="magnet-type">WEB-4K</span>
        <a href="magnet:?xt=urn:btih:10abe64664a043d39800a17b00bfc251f744b1b7" class="magnet-title">欢迎来龙餐馆[高码版][国语音轨/简繁英字幕].2026.2160p.HQ.WEB-DL.H265.HDR.60fps-DreamHD</a>
        <span class="magnet-size">27.54 GB</span>
      </li>
      <li class="magnet-item">
        <span class="magnet-type">WEB-4K</span>
        <a href="magnet:?xt=urn:btih:20abe64664a043d39800a17b00bfc251f744b1b8" class="magnet-title">欢迎来龙餐馆[杜比视界].2026.2160p.WEB-DL.H265.DV-DreamHD</a>
        <span class="magnet-size">28.8 GB</span>
      </li>
    </ul>'''
    detail = mod.JyhuiClient.parse_detail_html(detail_html, "https://www.jyhui.net/movie/827176", "欢迎来龙餐馆")
    assert detail["year"] == "2026"
    assert len(detail["magnets"]) == 2
    assert detail["magnets"][0]["size"] == "27.54 GB"  # HDR ranked above pure DV
    assert detail["magnets"][0]["cloud_type"] == "jyhui"
    assert mod.format_115_offline_status(-1).startswith("离线失败")
    assert mod.format_115_offline_status(2) == "已完成"
    stage_fail, _, _ = mod._diagnose_pipeline(
        "欢迎来龙餐馆", [], [{"name": "x", "status": -1}], [], [], [], {"count": 0}, {"ready_to_play": False}
    )
    assert stage_fail == "offline_failed"


def test_disc_image_and_tv_pack_batch_selection():
    # Raw BDMV / UHD Blu-ray disc folders must be rejected; Remux / BDRip / WEB-DL / x265 allowed
    assert mod.is_disc_image_release(
        "蜘蛛侠：崭新之日.Spider-Man.Brand.New.Day.2026.2160p.UHD.Blu-ray.HEVC.Atmos.TrueHD7.1-TGA"
    ) is True
    assert mod.is_disc_image_release("UHD原盘 沙丘2 2024 蓝光原盘 BDMV") is True
    assert mod.is_disc_image_release("阿凡达2.2022.BDISO.ISO") is True
    assert mod.is_disc_image_release("沙丘2.2024.2160p.UHD.BluRay.Remux.HEVC.TrueHD.mkv") is False
    assert mod.is_disc_image_release("星际穿越.2014.2160p.BluRay.x265.10bit-CHD") is False
    assert mod.is_disc_image_release("[DBD-Raws][青之箱][01-25TV全集][1080P][BDRip][HEVC-10bit][MKV]") is False
    assert mod.matches_subscription_candidate(
        {"title": "蜘蛛侠：崭新之日.Spider-Man.Brand.New.Day.2026.2160p.UHD.Blu-ray.HEVC.Atmos.TrueHD7.1-TGA"},
        "蜘蛛侠：崭新之日",
        "2026",
        "电影",
    ) is False

    # Season pack vs single episode parsing
    assert mod.is_season_pack("[DBD-Raws][青之箱][01-25TV全集][1080P][BDRip]") is True
    assert mod.is_season_pack("[BDrip] Ranma 1-2 S01 [ktnbytes]") is True
    assert mod.is_season_pack("[LoliHouse] Ao Ashi S2 - 06 [WebRip 1080p HEVC-10bit]") is False
    assert mod.extract_episode_number("[LoliHouse] Ao Ashi S2 - 06 [WebRip 1080p HEVC-10bit]") == 6
    assert mod.extract_episode_number("【喵萌奶茶屋】[青之箱][10][1080p][简日双语]") == 10
    assert mod.extract_episode_number("仙逆 S01E171 4K WEB-DL") == 171
    assert mod.extract_episode_number("[DBD-Raws][青之箱][01-25TV全集][1080P][BDRip]") is None
    assert mod.extract_release_group("[4K][DBD-Raws][青之箱][01-25]") == "dbd-raws"
    assert mod.extract_release_group("[LoliHouse] Ao Ashi S2 - 06 [WebRip 1080p]") == "lolihouse"

    # Case 1: Pack beats single episodes
    mixed = [
        {"cloud_type": "mikan", "title": "[LoliHouse] 青之箱 - 01 [1080p][简日]", "url": "magnet:?xt=urn:btih:1", "score": 15},
        {"cloud_type": "mikan", "title": "[LoliHouse] 青之箱 - 02 [1080p][简日]", "url": "magnet:?xt=urn:btih:2", "score": 15},
        {"cloud_type": "dmhy", "title": "[DBD-Raws][青之箱][01-25TV全集][1080P][BDRip]", "url": "magnet:?xt=urn:btih:3", "score": 30},
    ]
    mode, picked, _ = mod.select_tv_candidates(mixed)
    assert mode == "pack"
    assert len(picked) == 1
    assert "01-25TV全集" in picked[0]["title"]

    # Case 2: Ongoing weekly anime with no pack -> locks onto best subgroup and backfills E01..E04 in ascending order
    ongoing = [
        {"cloud_type": "mikan", "title": "[OtherSub] 青之箱 - 04 [720p]", "url": "magnet:?xt=urn:btih:a4", "score": 15},
        {"cloud_type": "mikan", "title": "[LoliHouse] 青之箱 - 04 [1080p][简日]", "url": "magnet:?xt=urn:btih:b4", "score": 15},
        {"cloud_type": "mikan", "title": "[LoliHouse] 青之箱 - 02 [1080p][简日]", "url": "magnet:?xt=urn:btih:b2", "score": 15},
        {"cloud_type": "mikan", "title": "[LoliHouse] 青之箱 - 01 [1080p][简日]", "url": "magnet:?xt=urn:btih:b1", "score": 15},
        {"cloud_type": "mikan", "title": "[LoliHouse] 青之箱 - 03 [1080p][简日]", "url": "magnet:?xt=urn:btih:b3", "score": 15},
    ]
    mode2, picked2, grp2 = mod.select_tv_candidates(ongoing)
    assert mode2 == "batch_episodes"
    assert grp2 == "lolihouse"
    assert [p["episode_num"] for p in picked2] == [1, 2, 3, 4]

    # Case 3: Weekly incremental update -> skips already downloaded E01..E04, stays with lolihouse for E05
    ongoing_next = ongoing + [
        {"cloud_type": "mikan", "title": "[LoliHouse] 青之箱 - 05 [1080p][简日]", "url": "magnet:?xt=urn:btih:b5", "score": 15},
        {"cloud_type": "mikan", "title": "[OtherSub] 青之箱 - 05 [1080p][简日]", "url": "magnet:?xt=urn:btih:a5", "score": 15},
    ]
    mode3, picked3, grp3 = mod.select_tv_candidates(ongoing_next, known_episodes={1, 2, 3, 4}, preferred_group="lolihouse")
    assert mode3 == "batch_episodes"
    assert grp3 == "lolihouse"
    assert [p["episode_num"] for p in picked3] == [5]


def test_external_subtitle_scoring_and_decoding():
    # Reject trailer duration & non-feature names; prefer Simplified SRT synced to runtime
    trailer = {
        "url": "https://sub.example/t.srt",
        "ext": "srt",
        "languages": ["简体"],
        "duration": 150000,
        "name": "SPIDER-MAN- BRAND NEW DAY – New Trailer (4K).srt",
    }
    good_web = {
        "url": "https://sub.example/good.srt",
        "ext": "srt",
        "languages": ["简体"],
        "duration": 8668000,
        "name": "Spider-Man.Brand.New.Day.2026.2160p.WEB-DL.zh-CN.srt",
    }
    cam_sub = {
        "url": "https://sub.example/cam.srt",
        "ext": "srt",
        "languages": ["简体"],
        "duration": 8677000,
        "name": "Spider-Man.Brand.New.Day.2026.1080p.TELESYNC.x264.zh-CN.srt",
    }
    assert mod.score_xunlei_subtitle(trailer, runtime_sec=8700) is None
    sc_web = mod.score_xunlei_subtitle(good_web, runtime_sec=8700)
    sc_cam = mod.score_xunlei_subtitle(cam_sub, runtime_sec=8700)
    assert sc_web is not None and sc_cam is not None and sc_web > sc_cam

    # Episode mismatch rejected, exact match boosted
    wrong_ep = {
        "url": "https://sub.example/ep2.srt",
        "ext": "srt",
        "languages": ["简体"],
        "duration": 3600000,
        "name": "Game.of.Thrones.S01E02.1080p.BluRay.chs.srt",
    }
    right_ep = {
        "url": "https://sub.example/ep1.srt",
        "ext": "srt",
        "languages": ["简体"],
        "duration": 3625000,
        "name": "Game.of.Thrones.S01E01.1080p.BluRay.chs.YYeTs.srt",
    }
    assert mod.score_xunlei_subtitle(wrong_ep, runtime_sec=3620, media_type="Episode", season=1, episode=1) is None
    assert mod.score_xunlei_subtitle(right_ep, runtime_sec=3620, media_type="Episode", season=1, episode=1) > 100

    # Subtitle decoding: rejects HTML and tiny files, decodes GB18030 SRT to UTF-8
    assert mod.decode_subtitle_bytes(b"<html>404 Not Found</html>", "srt") is None
    srt_sample = "\n\n".join(
        f"{i}\n00:00:{i:02d},000 --> 00:00:{i+1:02d},000\n中文字幕测试第{i}句"
        for i in range(1, 16)
    )
    decoded = mod.decode_subtitle_bytes(srt_sample.encode("gb18030"), "srt")
    assert decoded is not None and "中文字幕测试第15句" in decoded


def test_quark_inspect_and_manage_helpers():
    assert mod.is_quark_junk_ad("长期更新.几千T 资源大合集 必须看.doc") is True
    assert mod.is_quark_junk_ad("重点必看.jpg") is True
    assert mod.is_quark_junk_ad("Family.Guy.S01E01.1080p.mp4") is False

    assert mod.classify_quark_season_name("恶搞之家：第24季") == "Season 24"
    assert mod.classify_quark_season_name("第01季") == "Season 1"
    assert mod.classify_quark_season_name("第一季") == "Season 1"
    assert mod.classify_quark_season_name("Season 5") is None
    assert mod.classify_quark_season_name("S01 ~ S02") is None

    clean, parts = mod._validate_quark_media_path("/媒体库/国漫/斗破苍穹 (2017)", allow_category_root=False)
    assert clean == "/媒体库/国漫/斗破苍穹 (2017)" and len(parts) == 3

    for bad_path, allow_cat in [("/", True), ("/私人资料/test", True), ("/媒体库/../etc", True), ("/媒体库/国漫", False)]:
        blocked = False
        try:
            mod._validate_quark_media_path(bad_path, allow_category_root=allow_cat)
        except ValueError:
            blocked = True
        assert blocked, f"Expected guardrail to block {bad_path}"


def test_seedhub_search_and_detail_parsers():
    search_html = '''
    <div class="cover-container">
      <div class="cover">
        <a target="_blank" rel="noopener noreferrer" title="星际穿越 Interstellar" class="image" href="/movies/58/"><img src="https://sh1.pcie.pppoe.top/static/pics/p1.jpg" alt="星际穿越 Interstellar" ></a>
        <ul>
          <li><h2><a target="_blank" rel="noopener noreferrer" href="/movies/58/" aria-hidden="true" class="header-anchor">#</a> 星际穿越</h2></li>
          <li>2014 / 电影 / 美国 英国 加拿大 冰岛 / 英语 / 马修·麦康纳 安妮·海瑟薇 </li>
          <li>类型: <a target="_blank" title="剧情" href="/categories/1/types/7/movies/">剧情</a> / <a target="_blank" title="冒险" href="/categories/1/types/6/movies/">冒险</a> / <a target="_blank" title="科幻" href="/categories/1/types/2/movies/">科幻</a></li>
          <li>豆瓣评分: <a target="_blank" rel="noopener noreferrer nofollow" href="https://movie.douban.com/subject/1889243/">9.3</a></li>
        </ul>
      </div>
      <div class="cover">
        <a target="_blank" rel="noopener noreferrer" title="怪奇物语 第五季 Stranger Things" class="image" href="/movies/119254/"><img src="https://sh1.pcie.pppoe.top/static/pics/p2.jpg" alt="怪奇物语 第五季 Stranger Things" ></a>
        <ul>
          <li><h2><a target="_blank" rel="noopener noreferrer" href="/movies/119254/" aria-hidden="true" class="header-anchor">#</a> 怪奇物语 第五季</h2></li>
          <li>2025 / 剧集 / 美国 / 英语 / 薇诺娜·瑞德 大卫·哈伯 </li>
          <li>类型: <a target="_blank" title="剧情" href="/categories/3/types/33/movies/">剧情</a> / <a target="_blank" title="科幻" href="/categories/3/types/55/movies/">科幻</a></li>
          <li>豆瓣评分: <a target="_blank" rel="noopener nofollow" href="https://movie.douban.com/subject/1/">9.6</a></li>
        </ul>
      </div>
    </div>
    '''
    found = mod.parse_seedhub_search_html(search_html, limit=10)
    assert len(found) == 2
    first = found[0]
    assert first["movie_id"] == "58"
    assert first["title"] == "星际穿越"
    assert first["full_title"] == "星际穿越 Interstellar"
    assert first["year"] == "2014"
    assert first["media_type"] == "电影"
    assert first["country"] == "美国 英国 加拿大 冰岛"
    assert first["language"] == "英语"
    assert first["cast"] == "马修·麦康纳 安妮·海瑟薇"
    assert first["genres"] == ["剧情", "冒险", "科幻"]
    assert first["rating"] == "9.3"
    assert first["url"].endswith("/movies/58/")
    assert found[1]["year"] == "2025" and found[1]["media_type"] == "剧集"
    assert len(mod.parse_seedhub_search_html(search_html, limit=1)) == 1

    detail_html = '''
    <h1 id="cover"><a href="#cover" aria-hidden="true" class="header-anchor">#</a> 星际穿越 Interstellar</h1>
    <div class="cover-container">
      <img src="https://sh1.pcie.pppoe.top/static/pics/p158289000521747901.jpg" alt="星际穿越 Interstellar">
      <ul>
        <li>资源更新于: <code style="color: #FF0000;">2026-11-30 01:01</code></li>
        <li>导演: <a href="#">克里斯托弗·诺兰</a></li>
        <li>主演: <a href="#">马修·麦康纳</a> / <a href="#">安妮·海瑟薇</a></li>
        <li>类型: <a title="剧情" href="#">剧情</a> / <a title="科幻" href="#">科幻</a></li>
        <li>制片国家/地区: <a>美国</a> / <a>英国</a></li>
        <li>语言: <a>英语</a></li>
        <li>首播: <a>2014-11-12(中国大陆)</a></li>
        <li>集数: 1</li>
        <li>豆瓣评分: <a>9.3</a></li>
      </ul>
    </div>
    <div class="seed-list">
      <ul class="seeds" style="margin: 30px 0;">
        <li>
          <a target="_blank" rel="nofollow" title="Interstellar (2014) IMAX 2160p 4K UHD HDR10 DV Blu-ray REMUX" href="/link_start/?seed_id=786026&amp;movie_title=星际穿越的磁力">Interstellar ...</a> / <code class="size">67.17G</code>
          <code class="seed-feature">蓝光</code>
          <code class="seed-feature">4K</code>
          <span style="float:right; font-weight: 400; color: #aaa;">20天前</span>
          <span class="create-time" style="display:none;">2026-11-30 01:01</span>
        </li>
        <li>
          <a target="_blank" rel="nofollow" title="Interstellar 2014 BDMV" href="/link_start/?seed_id=786025&amp;movie_title=星际穿越的磁力">Interstellar BDMV</a> / <code class="size">80G</code>
          <code class="seed-feature">蓝光</code>
          <span style="float:right; font-weight: 400; color: #aaa;">19天前</span>
          <span class="create-time" style="display:none;">2026-11-29 01:01</span>
        </li>
      </ul>
    </div>
    <ul class="pan-links" style="margin: 30px 0;display:none;">
      <li><a target="_blank" rel="nofollow" title="星际穿越 4K WEB-DL 夸克" class="p-first" data-link="pan.quark.cn:443" href="/link_start/?redirect_to=pan_id_663388&amp;movie_title=x">星际穿越 4K WEB-DL 夸克</a></li>
      <li><a target="_blank" rel="nofollow" title="星际穿越 1080P 百度" class="p-first" data-link="pan.baidu.com" href="/link_start/?redirect_to=pan_id_868622&amp;movie_title=x">星际穿越 1080P 百度</a></li>
      <li><a target="_blank" rel="nofollow" title="星际穿越 4K 迅雷" class="p-first" data-link="pan.xunlei.com" href="/link_start/?redirect_to=pan_id_856496&amp;movie_title=x">星际穿越 4K 迅雷</a></li>
    </ul>
    '''
    detail = mod.parse_seedhub_detail_html(detail_html)
    assert detail["title"] == "星际穿越 Interstellar"
    assert detail["year"] == "2014"
    assert detail["media_type"] == "电影"
    assert detail["rating"] == "9.3"
    assert detail["genres"] == ["剧情", "科幻"]
    assert detail["counts"] == {"magnet": 2, "quark": 1, "baidu": 1, "xunlei": 1}
    assert len(detail["magnets"]) == 2
    m0 = detail["magnets"][0]
    assert m0["seed_id"] == "786026"
    assert m0["size"] == "67.17G"
    assert m0["features"] == ["蓝光", "4K"]
    assert m0["updated_at"] == "2026-11-30 01:01"
    assert m0["link_start"].endswith("seed_id=786026&movie_title=星际穿越的磁力")
    assert "warning" not in m0
    assert "warning" in detail["magnets"][1]
    assert len(detail["pan_links"]) == 3
    p0 = detail["pan_links"][0]
    assert p0["pan_type"] == "quark" and p0["pan_id"] == "663388"
    assert p0["link_start"].endswith("pan_id_663388&movie_title=x")

    # Link-start pages and quality/type helpers
    magnet_b64 = "bWFnbmV0Oj94dD11cm46YnRpaDozNDE2YWU3NmUxOGMxNWZjMjhlMjgzNTc3MjJhM2QyZjVkNTFjMDVm"
    magnet_html = f'<script>const data = "{magnet_b64}";</script>'
    assert mod.parse_seedhub_magnet_link_start(magnet_html) == "magnet:?xt=urn:btih:3416ae76e18c15fc28e28357722a3d2f5d51c05f"
    assert mod.parse_seedhub_magnet_link_start('<script>var data = "bWFnbmV0Oj94dD11cm46YnRpaDo=";</script>') == "magnet:?xt=urn:btih:"
    pan_html = '<script>var panLink = "https://pan.quark.cn/s/41716a908f9a";</script>'
    assert mod.parse_seedhub_pan_link_start(pan_html) == {"url": "https://pan.quark.cn/s/41716a908f9a", "passcode": ""}
    pan_pwd = '<script>var panLink = "https://pan.baidu.com/s/abc?pwd=1234";</script>'
    assert mod.parse_seedhub_pan_link_start(pan_pwd)["passcode"] == "1234"
    assert mod._seedhub_pan_type("pan.quark.cn:443") == "quark"
    assert mod._seedhub_pan_type("drive.uc.cn") == "uc"
    assert mod._seedhub_pan_type("pan.xunlei.com") == "xunlei"
    assert mod._seedhub_quality_ok("Interstellar 2160p 4K HDR", "4k") is True
    assert mod._seedhub_quality_ok("Interstellar 1080p WEB-DL", "4k") is False
    assert mod._seedhub_quality_ok("Interstellar 1080p WEB-DL", "1080p") is True
    assert mod._normalize_seedhub_types(["quark", "ali", "bad"]) == ["quark", "aliyun"]
    tool_names = {t["name"] for t in mod.TOOLS}
    assert "search_seedhub" in tool_names


def test_115_browse_organize_and_episode_normalizer():
    import asyncio

    # 1. _validate_115_path security guard
    assert mod._validate_115_path("/待整理")[0] == "/待整理"
    assert mod._validate_115_path("/媒体库/电视剧/国漫")[0] == "/媒体库/电视剧/国漫"
    for bad in ("/", "/私人照片", "/待整理/../私密", "/媒体库/.."):
        try:
            mod._validate_115_path(bad)
            assert False, f"expected ValueError for {bad}"
        except ValueError:
            pass
    try:
        mod._validate_115_path("/待整理", allow_root=False)
        assert False, "expected ValueError for root when allow_root=False"
    except ValueError:
        pass

    # 2. build_standard_episode_filename fixes real Emby mis-id filenames
    assert mod.build_standard_episode_filename("LS S02 4K 01.mp4", "灵笼 (2019)", season_num=2) == "灵笼 - S02E01 - 4K.mp4"
    assert mod.build_standard_episode_filename("LS S01 4K 16.mp4", "灵笼 (2019)", season_num=1) == "灵笼 - S01E16 - 4K.mp4"
    assert mod.build_standard_episode_filename("169_4K-.mp4", "仙逆 (2023)", season_num=1) == "仙逆 - S01E169 - 4K.mp4"
    assert mod.build_standard_episode_filename("140 4K.mp4", "遮天 (2023)", season_num=1) == "遮天 - S01E140 - 4K.mp4"
    assert mod.build_standard_episode_filename("172.mkv", "仙逆 (2023)", season_num=1) == "仙逆 - S01E172.mkv"
    assert mod.build_standard_episode_filename("第105话 4K.mp4", "牧神记 (2024)", season_num=1) == "牧神记 - S01E105 - 4K.mp4"
    # Already standard SxxExx or non-video files are untouched
    assert mod.build_standard_episode_filename("Renegade.Immortal.S01E170.2160p.mkv", "仙逆", season_num=1) is None
    assert mod.build_standard_episode_filename("仙逆 - S01E169 - 4K.mp4", "仙逆", season_num=1) is None
    assert mod.build_standard_episode_filename("海报.jpg", "仙逆", season_num=1) is None
    assert mod.build_standard_episode_filename("预告片 01.mp4", "仙逆", season_num=1) is None

    # 3. MCP tool definitions exist with expected schema
    tools_by_name = {t["name"]: t for t in mod.TOOLS}
    assert "list_115_files" in tools_by_name
    assert "organize_115_media" in tools_by_name
    assert "normalize_episodes" in tools_by_name["manage_quark_files"]["inputSchema"]["properties"]["action"]["enum"]

    # 4. Mocked async test for list_115_files_detailed and organize_115_media
    mp = mod.MoviePilotClient()
    mp._storage_id_115 = "storage-test115"
    mp._storage_id_ts = 10**12

    async def fake_list(path="/待整理", storage="", fileitem=None):
        if fileitem and "Xian NI - 158" in str(fileitem.get("name")):
            return [{
                "type": "file",
                "name": "[Shridhuu][4K] Renegade Immortal - 仙逆 Xian NI - 158.mkv",
                "path": "/待整理/[Shridhuu][4K] Renegade Immortal - 仙逆 Xian NI - 158.mkv/[Shridhuu][4K] Renegade Immortal - 仙逆 Xian NI - 158.mkv",
                "size": 1412460325,
                "storage": "storage-test115",
                "fileid": "f158",
            }]
        return [
            {
                "type": "dir",
                "name": "[Shridhuu][4K] Renegade Immortal - 仙逆 Xian NI - 158.mkv",
                "path": "/待整理/[Shridhuu][4K] Renegade Immortal - 仙逆 Xian NI - 158.mkv/",
                "storage": "storage-test115",
                "fileid": "d158",
            },
            {
                "type": "dir",
                "name": "Other.Movie.2025",
                "path": "/待整理/Other.Movie.2025/",
                "storage": "storage-test115",
                "fileid": "d999",
            },
        ]

    calls = []

    async def fake_manual(fileitem, **kwargs):
        calls.append((fileitem, kwargs))
        return {
            "success": True,
            "message": "",
            "data": {
                "items": [{
                    "target": "/媒体库/电视剧/国漫/仙逆 (2023)/Season 1/仙逆 - S01E158 - 第 158 集.mkv",
                    "title": "仙逆 (2023)",
                    "season": 1,
                    "episode": 158,
                }]
            },
        }

    mp.list_115_dir = fake_list
    mp.manual_transfer_115_fileitem = fake_manual

    listed = asyncio.run(mp.list_115_files_detailed(path="/待整理", keyword="Xian NI", include_children=True))
    assert listed["matched"] == 1
    assert listed["items"][0]["child_count"] == 1

    org = asyncio.run(
        mp.organize_115_media(path="/待整理", keyword="Xian NI", tmdbid=223911, type_name="电视剧", season=1, preview=True)
    )
    assert org["mode"] == "targeted_manual_transfer"
    assert org["matched_files"] == 1 and org["succeeded"] == 1 and org["failed"] == 0
    assert calls[0][1]["tmdbid"] == 223911 and calls[0][1]["preview"] is True


def test_quark_episode_inspect_and_selective_transfer():
    import asyncio

    # 1. Episode spec & range helpers
    assert mod.parse_episode_spec("146-161") == set(range(146, 162))
    assert mod.parse_episode_spec("201-203, 210, 第215集") == {201, 202, 203, 210, 215}
    assert mod.format_episode_ranges([1, 2, 3, 146, 147, 148, 162]) == ["1-3", "146-148", "162"]

    # 2. Episode extraction from videos & archive packs
    assert mod.extract_episode_numbers_from_filename("遮天 - S01E146 - 4K.mp4") == {146}
    assert mod.extract_episode_numbers_from_filename("148 4K.mp4") == {148}
    assert mod.extract_episode_numbers_from_filename("LS S02 4K 05.mp4") == {5}
    assert mod.extract_episode_numbers_from_filename("第159集 2160p.mkv") == {159}
    assert mod.extract_episode_numbers_from_filename("201-211.zip") == set(range(201, 212))
    assert mod.extract_episode_numbers_from_filename("2023-2026合集.mp4", allow_range=True) == set()

    # 3. Tool schema exposes new selective parameters
    tools_by_name = {t["name"]: t for t in mod.TOOLS}
    inspect_props = tools_by_name["inspect_quark_share"]["inputSchema"]["properties"]
    transfer_props = tools_by_name["transfer_quark_share"]["inputSchema"]["properties"]
    assert "sub_path" in inspect_props and "target_episodes" in inspect_props
    assert "episodes" in transfer_props and "sub_path" in transfer_props and "season" in transfer_props

    # 4. End-to-end mocked inspect_share + selective transfer_share across subdirs
    class _FakeResp:
        def __init__(self, payload, status_code=200):
            self._payload = payload
            self.status_code = status_code

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    class _FakeAsyncClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, **kwargs):
            if "/share/sharepage/token" in url:
                return _FakeResp({"code": 0, "data": {"stoken": "tok123", "title": "遮天4K全集"}})
            return _FakeResp({"code": 0, "data": {}})

    qc = mod.QuarkClient()
    share_tree = {
        "0": [{"fid": "root_dir", "dir": True, "file_name": "遮天4K"}],
        "root_dir": [
            {"fid": "d1", "dir": True, "file_name": "001-150"},
            {"fid": "d2", "dir": True, "file_name": "151-194"},
        ],
        "d1": [
            {"fid": f"f{n}", "dir": False, "file_name": f"{n} 4K.mp4", "size": 1200_000_000, "share_fid_token": f"t{n}"}
            for n in (144, 145, 146, 147, 148, 149, 150)
        ],
        "d2": [
            {"fid": f"f{n}", "dir": False, "file_name": f"第{n}集 4K.mp4", "size": 1200_000_000, "share_fid_token": f"t{n}"}
            for n in (151, 152, 160, 161, 162)
        ],
    }

    async def fake_share_detail(client, pwd_id, stoken, pdir_fid="0", max_pages=10):
        return list(share_tree.get(pdir_fid, []))

    saved_calls = []
    ensured_dirs = []

    async def fake_ensure_dir(client, full_path):
        ensured_dirs.append(full_path)
        return "target_fid_s1"

    async def fake_save_batch(client, pwd_id, stoken, source_pdir, to_pdir_fid, fid_list, tok_list):
        saved_calls.append((source_pdir, to_pdir_fid, list(fid_list)))
        return "finished"

    orig_async_client = mod.httpx.AsyncClient
    orig_headers = qc._headers
    try:
        mod.httpx.AsyncClient = _FakeAsyncClient
        qc._headers = lambda: {}
        qc._share_detail = fake_share_detail
        qc.ensure_dir = fake_ensure_dir
        qc._save_share_batch = fake_save_batch

        insp = asyncio.run(qc.inspect_share("https://pan.quark.cn/s/abcdef123456", target_episodes="146-152,160-161"))
        assert insp["alive"] is True
        assert insp["episode_ranges"] == ["144-152", "160-162"]
        assert insp["target_check"]["fully_covered"] is True
        assert insp["target_check"]["matched_video_count"] == 9
        assert insp["verdict"] == "target_episodes_ready"

        tr = asyncio.run(
            qc.transfer_share(
                "https://pan.quark.cn/s/abcdef123456",
                category="国漫",
                title="遮天",
                year="2023",
                episodes="146-152,160-161",
                season=1,
            )
        )
        assert tr["saved"] is True
        assert tr["quark_dir"] == "/媒体库/国漫/遮天 (2023)/Season 1"
        assert tr["saved_count"] == 9
        assert tr["selected_episodes"] == ["146-152", "160-161"]
        assert tr["missing_episodes"] == []
        assert ensured_dirs == ["/媒体库/国漫/遮天 (2023)/Season 1"]
        # Verified 2 batches across d1 and d2, excluding 144, 145, 162
        all_saved_fids = {fid for _, _, fids in saved_calls for fid in fids}
        assert all_saved_fids == {"f146", "f147", "f148", "f149", "f150", "f151", "f152", "f160", "f161"}
    finally:
        mod.httpx.AsyncClient = orig_async_client
        qc._headers = orig_headers


def test_pansou_subscription_fallback():
    import asyncio
    import tempfile

    # 1. Strict filtering rejects warnings, low scores, wrong titles, and stray single-ep share links
    grouped = {
        "115": [
            {"url": "https://115cdn.com/s/warn1?password=1111", "title": "云初令 2026 4K 压缩包", "score": 60, "warning": "含压缩包"},
            {"url": "https://115cdn.com/s/low1?password=2222", "title": "云初令 2026 1080P", "score": 10},
            {"url": "https://115cdn.com/s/ep1?password=3333", "title": "云初令 第01集 4K", "score": 65},
            {"url": "https://115cdn.com/s/good1?password=4444", "title": "云初令 2026 4K 全集 高码", "score": 70},
        ],
        "magnet": [
            {"url": "magnet:?xt=urn:btih:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "title": "云初令.2026.S01.2160p.WEB-DL", "score": 55},
        ],
        "quark": [
            {"url": "https://pan.quark.cn/s/badzip111111", "title": "云初令 2026 4K 全集", "score": 65},
            {"url": "https://pan.quark.cn/s/clean222222", "title": "云初令 2026 4K 全集", "score": 60},
        ],
    }
    cands = mod.filter_pansou_subscription_candidates(
        grouped, sub_name="云初令", sub_year="2026", media_type="电视剧", season=1
    )
    urls = [c["url"] for c in cands]
    assert "https://115cdn.com/s/good1?password=4444" in urls
    assert "https://115cdn.com/s/warn1?password=1111" not in urls
    assert "https://115cdn.com/s/low1?password=2222" not in urls
    assert "https://115cdn.com/s/ep1?password=3333" not in urls
    assert "https://pan.quark.cn/s/clean222222" in urls

    # 2. End-to-end poll_mp_subscriptions_once: pure sources empty -> PanSou Quark fallback inspects and skips archive share
    with tempfile.TemporaryDirectory() as td:
        orig_state_file = mod.MP_SUB_STATE_FILE
        orig_mp_tok, orig_mp_u, orig_mp_p = mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD
        orig_ps_u, orig_ps_p = mod.PANSOU_USERNAME, mod.PANSOU_PASSWORD
        orig_jy_u, orig_jy_p = mod.JYHUI_USERNAME, mod.JYHUI_PASSWORD
        orig_read_qk = mod._read_quark_cookie
        orig_list_subs = mod.mp_client.list_subscribes
        orig_ps_search = mod.pansou_client.search_types
        orig_insp = mod.quark_client.inspect_share
        orig_tr = mod.quark_client.transfer_share
        orig_sync = mod.openlist_client.sync_quark_strm

        inspected = []
        transferred = []
        try:
            mod.MP_SUB_STATE_FILE = Path(td) / "mp_sub_state.json"
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = "t", "u", "p"
            mod.PANSOU_USERNAME, mod.PANSOU_PASSWORD = "pu", "pp"
            mod.JYHUI_USERNAME, mod.JYHUI_PASSWORD = "", ""
            mod._read_quark_cookie = lambda: "fake_cookie=1"

            async def fake_subs():
                return [{"id": 99, "name": "无名之辈：意义非凡", "year": "2026", "type": "电影", "state": "R"}]

            async def fake_ps_search(keyword, cloud_types=None, **kwargs):
                return {
                    "115": [],
                    "magnet": [],
                    "quark": [
                        {"url": "https://pan.quark.cn/s/ziponly11111", "title": "无名之辈：意义非凡 2026 4K", "score": 70},
                        {"url": "https://pan.quark.cn/s/cleanvid2222", "title": "无名之辈：意义非凡 2026 4K WEB-DL", "score": 65},
                    ],
                }

            async def fake_insp(url, **kwargs):
                inspected.append(url)
                if "ziponly" in url:
                    return {"alive": True, "verdict": "archives_only"}
                return {"alive": True, "verdict": "clean_videos"}

            async def fake_tr(url, **kwargs):
                transferred.append((url, kwargs))
                return {"saved": True, "quark_dir": "/媒体库/华语电影/无名之辈：意义非凡 (2026)"}

            async def fake_sync(only_category=""):
                return {"synced": True}

            mod.mp_client.list_subscribes = fake_subs
            mod.pansou_client.search_types = fake_ps_search
            mod.quark_client.inspect_share = fake_insp
            mod.quark_client.transfer_share = fake_tr
            mod.openlist_client.sync_quark_strm = fake_sync

            res = asyncio.run(mod.poll_mp_subscriptions_once(target_sub_id=99, dry_run=False))
            assert res["fulfilled"] == 1
            assert res["details"][0]["status"] == "transfer_quark_movie"
            assert inspected == [
                "https://pan.quark.cn/s/ziponly11111",
                "https://pan.quark.cn/s/cleanvid2222",
            ]
            assert len(transferred) == 1 and "cleanvid2222" in transferred[0][0]
        finally:
            mod.MP_SUB_STATE_FILE = orig_state_file
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = orig_mp_tok, orig_mp_u, orig_mp_p
            mod.PANSOU_USERNAME, mod.PANSOU_PASSWORD = orig_ps_u, orig_ps_p
            mod.JYHUI_USERNAME, mod.JYHUI_PASSWORD = orig_jy_u, orig_jy_p
            mod._read_quark_cookie = orig_read_qk
            mod.mp_client.list_subscribes = orig_list_subs
            mod.pansou_client.search_types = orig_ps_search
            mod.quark_client.inspect_share = orig_insp
            mod.quark_client.transfer_share = orig_tr
            mod.openlist_client.sync_quark_strm = orig_sync


def test_seedhub_subscription_poll_integration():
    import asyncio
    import tempfile

    clean_url = "magnet:?xt=urn:btih:cccccccccccccccccccccccccccccccccccccccc"
    details = [
        {
            "title": "测试电影 Test Movie",
            "year": "2024",
            "magnets": [
                {
                    "title": "Test.Movie.2024.BDMV.2160p",
                    "features": ["4K"],
                    "url": "magnet:?xt=urn:btih:dddddddddddddddddddddddddddddddddddddddd",
                    "warning": "疑似蓝光原盘/BDMV/ISO",
                },
                {
                    "title": "Test.Movie.2024.2160p.WEB-DL",
                    "features": ["4K", "杜比视界"],
                    "url": clean_url,
                },
            ],
        }
    ]
    candidates = mod.filter_seedhub_subscription_candidates(
        details, sub_name="测试电影", sub_year="2024", media_type="电影"
    )
    assert len(candidates) == 1
    assert candidates[0]["cloud_type"] == "seedhub"
    assert candidates[0]["url"] == clean_url
    assert "测试电影 Test Movie (2024)" in candidates[0]["title"]

    with tempfile.TemporaryDirectory() as td:
        orig_state_file = mod.MP_SUB_STATE_FILE
        orig_mp_tok, orig_mp_u, orig_mp_p = mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD
        orig_ps_u, orig_ps_p = mod.PANSOU_USERNAME, mod.PANSOU_PASSWORD
        orig_jy_u, orig_jy_p = mod.JYHUI_USERNAME, mod.JYHUI_PASSWORD
        orig_list_subs = mod.mp_client.list_subscribes
        orig_offline = mod.mp_client.add_offline_tasks
        orig_transfer_115 = mod.mp_client.transfer_115_share
        orig_ps_search = mod.pansou_client.search_types
        orig_seed_search = mod.seedhub_client.search
        orig_seed_links = mod.seedhub_client.get_movie_links
        orig_sleep = mod.asyncio.sleep

        offline_calls = []
        pansou_calls = []
        seed_state = {"with_movie": True}
        try:
            mod.MP_SUB_STATE_FILE = Path(td) / "mp_sub_state.json"
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = "t", "u", "p"
            mod.PANSOU_USERNAME, mod.PANSOU_PASSWORD = "pu", "pp"
            mod.JYHUI_USERNAME, mod.JYHUI_PASSWORD = "", ""

            async def fake_subs():
                return [{"id": 88, "name": "测试电影", "year": "2024", "type": "电影", "state": "R"}]

            async def fake_offline(links, save_path=""):
                offline_calls.append((list(links), save_path))
                return {"code": 0, "msg": "ok"}

            async def fake_transfer_115(url, pan_path=""):
                return {"code": 0, "msg": "ok"}

            async def fake_ps_search(keyword, cloud_types=None, **kwargs):
                pansou_calls.append(keyword)
                return {
                    "115": [
                        {
                            "url": "https://115cdn.com/s/fallback?password=1111",
                            "title": "测试电影 (2024) 4K WEB-DL",
                            "score": 70,
                        }
                    ],
                    "magnet": [],
                    "quark": [],
                }

            async def fake_seed_search(keyword, year="", limit=10):
                if not seed_state["with_movie"]:
                    return {"results": []}
                return {
                    "results": [
                        {
                            "movie_id": "29",
                            "title": "测试电影",
                            "full_title": "测试电影 Test Movie",
                            "year": "2024",
                            "media_type": "电影",
                        }
                    ]
                }

            async def fake_seed_links(movie_id, **kwargs):
                assert movie_id == "29"
                return details[0]

            async def no_sleep(_seconds):
                return None

            mod.mp_client.list_subscribes = fake_subs
            mod.mp_client.add_offline_tasks = fake_offline
            mod.mp_client.transfer_115_share = fake_transfer_115
            mod.pansou_client.search_types = fake_ps_search
            mod.seedhub_client.search = fake_seed_search
            mod.seedhub_client.get_movie_links = fake_seed_links
            mod.asyncio.sleep = no_sleep

            # SeedHub 命中：直接 115 离线，不调用 PanSou。
            res = asyncio.run(mod.poll_mp_subscriptions_once(target_sub_id=88, dry_run=False))
            assert res["fulfilled"] == 1
            assert res["details"][0]["status"] == "offline_movie_seedhub"
            assert offline_calls == [([clean_url], mod.DEFAULT_SAVE_PATH)]
            assert pansou_calls == []

            # SeedHub 无结果：继续落到 PanSou 严格兜底并转存 115 分享。
            mod.MP_SUB_STATE_FILE.unlink()
            seed_state["with_movie"] = False
            res2 = asyncio.run(mod.poll_mp_subscriptions_once(target_sub_id=88, dry_run=False))
            assert res2["fulfilled"] == 1
            assert res2["details"][0]["status"] == "transfer_115_movie"
            assert pansou_calls == ["测试电影"]
            assert len(offline_calls) == 1
        finally:
            mod.MP_SUB_STATE_FILE = orig_state_file
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = orig_mp_tok, orig_mp_u, orig_mp_p
            mod.PANSOU_USERNAME, mod.PANSOU_PASSWORD = orig_ps_u, orig_ps_p
            mod.JYHUI_USERNAME, mod.JYHUI_PASSWORD = orig_jy_u, orig_jy_p
            mod.mp_client.list_subscribes = orig_list_subs
            mod.mp_client.add_offline_tasks = orig_offline
            mod.mp_client.transfer_115_share = orig_transfer_115
            mod.pansou_client.search_types = orig_ps_search
            mod.seedhub_client.search = orig_seed_search
            mod.seedhub_client.get_movie_links = orig_seed_links
            mod.asyncio.sleep = orig_sleep


def test_ranking_sync_initial_bulk_and_incremental_dedupe():
    import asyncio
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        orig_state_file = mod.RANK_SYNC_STATE_FILE
        orig_mp_tok, orig_mp_u, orig_mp_p = mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD
        orig_initial, orig_daily = mod.RANK_SYNC_INITIAL_LIMIT, mod.RANK_SYNC_DAILY_LIMIT
        orig_sources = mod.RANK_SYNC_SOURCES
        orig_get_ranking = mod.mp_client.get_ranking
        orig_search_media = mod.mp_client.search_media
        orig_list_subs = mod.mp_client.list_subscribes
        orig_create_sub = mod.mp_client.create_subscribe
        orig_emby_list = mod.emby_client.list_library_items
        orig_emby_key = mod.EMBY_API_KEY

        subscriptions = [
            {
                "name": "已订阅电影",
                "year": "2022",
                "type": "电影",
                "media_source": "douban",
                "media_id": "100",
            }
        ]
        created = []
        library = [
            {"Name": "已入库电影", "ProductionYear": "2023", "Type": "Movie", "ProviderIds": {"Tmdb": "200"}},
            {"Name": "已有剧", "ProductionYear": "2021", "Type": "Series", "ProviderIds": {}},
        ]
        rankings = {
            "douban_movie_hot": [
                {"title": "已订阅电影", "year": "2022", "type": "电影", "media_source": "douban", "media_id": "100"},
                {"title": "已入库电影", "year": "2023", "type": "电影", "tmdb_id": 200},
                {"title": "新片一", "year": "2024", "type": "电影", "media_source": "themoviedb", "media_id": "301"},
                {"title": "新片二", "year": "2024", "type": "电影", "douban_id": "302"},
            ],
            "douban_tv_hot": [
                {"title": "已有剧 第2季", "year": "2025", "type": "电视剧", "season": 2},
                {
                    "title": "新剧一",
                    "year": "2025",
                    "type": "电视剧",
                    "season": 1,
                    "media_source": "themoviedb",
                    "media_id": "401",
                },
                {"title": "新剧二", "year": "2025", "type": "电视剧", "season": 2, "douban_id": "402"},
            ],
        }

        async def fake_get_ranking(name, params=None):
            return list(rankings.get(name) or [])

        async def fake_search_media(title, media_type="", year=""):
            return None

        async def fake_list_subs():
            return list(subscriptions)

        async def fake_create_sub(payload):
            created.append(dict(payload))
            subscriptions.append(dict(payload))
            return {"success": True, "message": "ok", "data": {"id": len(subscriptions)}}

        async def fake_emby_list(limit=5000):
            return list(library)

        try:
            mod.RANK_SYNC_STATE_FILE = Path(td) / "ranking_sync_state.json"
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = "t", "u", "p"
            mod.RANK_SYNC_INITIAL_LIMIT, mod.RANK_SYNC_DAILY_LIMIT = 2, 1
            mod.RANK_SYNC_SOURCES = (
                ("douban_movie_hot", "豆瓣热门电影", "movie"),
                ("douban_tv_hot", "豆瓣热门电视剧", "tv"),
            )
            mod.EMBY_API_KEY = "emby-key"
            mod.mp_client.get_ranking = fake_get_ranking
            mod.mp_client.search_media = fake_search_media
            mod.mp_client.list_subscribes = fake_list_subs
            mod.mp_client.create_subscribe = fake_create_sub
            mod.emby_client.list_library_items = fake_emby_list

            # dry-run 不创建订阅、不写状态文件，按轮询交错和首次额度预演
            preview = asyncio.run(mod.rank_sync_once(dry_run=True))
            assert preview["ok"] is True and preview["mode"] == "initial"
            assert preview["processed"] == 2 and preview["created"] == 0
            assert preview["already_known"] == 3 and preview["deferred"] == 2
            assert created == [] and not mod.RANK_SYNC_STATE_FILE.exists()

            # 首次批量：轮询交错先各取 1 部（新剧一 + 新片一），避免单榜占满额度
            first = asyncio.run(mod.rank_sync_once())
            assert first["mode"] == "initial" and first["created"] == 2 and first["deferred"] == 2
            assert first["already_known"] == 3
            assert [p["name"] for p in created] == ["新剧一", "新片一"]
            assert created[0]["media_source"] == "themoviedb" and created[0]["media_id"] == "401"
            assert created[1]["media_source"] == "themoviedb" and created[1]["media_id"] == "301"
            state = mod._load_json(mod.RANK_SYNC_STATE_FILE, {})
            assert state["initialized"] is True
            assert state["last_summary"]["created"] == 2

            # 第二次已是增量模式：已成功的两条被跳过，按 DAILY_LIMIT=1 创建下一条
            second = asyncio.run(mod.rank_sync_once())
            assert second["mode"] == "incremental" and second["created"] == 1 and second["deferred"] == 1
            assert created[-1]["name"] == "新剧二" and created[-1]["season"] == 2
            assert len(created) == 3

            # 手动 run_now 使用 retry_failed 语义不影响本轮去重
            third = asyncio.run(mod.rank_sync_once(retry_failed=True))
            assert third["mode"] == "incremental" and third["created"] == 1
            assert created[-1]["name"] == "新片二" and created[-1]["media_id"] == "302"
        finally:
            mod.RANK_SYNC_STATE_FILE = orig_state_file
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = orig_mp_tok, orig_mp_u, orig_mp_p
            mod.RANK_SYNC_INITIAL_LIMIT, mod.RANK_SYNC_DAILY_LIMIT = orig_initial, orig_daily
            mod.RANK_SYNC_SOURCES = orig_sources
            mod.EMBY_API_KEY = orig_emby_key
            mod.mp_client.get_ranking = orig_get_ranking
            mod.mp_client.search_media = orig_search_media
            mod.mp_client.list_subscribes = orig_list_subs
            mod.mp_client.create_subscribe = orig_create_sub
            mod.emby_client.list_library_items = orig_emby_list


def test_cn_platform_rankings_and_special_unreleased_filters():
    import asyncio
    import tempfile
    from datetime import datetime, timezone

    # 1. Title suffix cleanup for Tencent / iQIYI
    assert mod._clean_cn_platform_title("飞常日志2[普通话版]") == "飞常日志2"
    assert mod._clean_cn_platform_title("名侦探柯南 普通话") == "名侦探柯南"
    assert mod._clean_cn_platform_title("间谍过家家 第2季[日语版]") == "间谍过家家 第2季"

    # 2. Release date parsing & special / unreleased filters
    today = datetime(2026, 12, 22, tzinfo=timezone.utc)
    assert mod._parse_ranking_release_date("2026-12-25").day == 25
    assert mod._parse_ranking_release_date("12.28", fallback_year="2026").month == 12
    assert mod._ranking_filter_reason({"title": "复仇者联盟5：全球首映礼", "type": "电影", "year": "2026"}, today=today) == "special"
    assert mod._ranking_filter_reason({"title": "Disney Parks Magical Christmas Day Parade 2026", "type": "电影", "year": "2026"}, today=today) == "special"
    assert mod._ranking_filter_reason({"title": "开心锤锤 第一季", "type": "电视剧", "year": "2020"}, today=today) == "special"
    assert mod._ranking_filter_reason({"title": "某番剧", "type": "电视剧", "season": 0, "year": "2026"}, today=today) == "special"
    assert mod._ranking_filter_reason({"title": "读心仵作", "type": "电视剧", "year": "2027", "release_date": "2027-02-26"}, today=today) == "unreleased"
    assert mod._ranking_filter_reason({"title": "跨年新片", "type": "电影", "year": "2026", "release_date": "2026-12-25"}, today=today) == "unreleased"
    assert mod._ranking_filter_reason({"title": "银发合唱团", "type": "电视剧", "year": "2026", "latest_order": 0}, today=today) == "unreleased"
    assert mod._ranking_filter_reason({"title": "剑来剧场版", "type": "电影", "is_advance": True}, today=today) == "unreleased"
    # Released feature films/dramas pass cleanly
    assert mod._ranking_filter_reason({"title": "云初令", "type": "电视剧", "year": "2026", "release_date": "2026-12-15", "latest_order": 24}, today=today) is None
    assert mod._ranking_filter_reason({"title": "欢迎来龙餐馆", "type": "电影", "year": "2026", "release_date": "2026-08-11"}, today=today) is None

    # 3. Verify Tencent & iQIYI sources are registered in RANK_SYNC_SOURCES
    src_names = {s[0] for s in mod.RANK_SYNC_SOURCES}
    for req in ("qq_tv_hot", "qq_movie_hot", "qq_anime_hot", "iqiyi_tv_hot", "iqiyi_movie_hot", "iqiyi_anime_hot"):
        assert req in src_names

    # 4. End-to-end rank_sync_once with Tencent + iQIYI + TMDB release_date enrichment & filtering
    with tempfile.TemporaryDirectory() as td:
        orig_state_file = mod.RANK_SYNC_STATE_FILE
        orig_mp_tok, orig_mp_u, orig_mp_p = mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD
        orig_sources = mod.RANK_SYNC_SOURCES
        orig_fetch_rows = mod.fetch_ranking_source_rows
        orig_search_media = mod.mp_client.search_media
        orig_list_subs = mod.mp_client.list_subscribes
        orig_create_sub = mod.mp_client.create_subscribe
        orig_emby_list = mod.emby_client.list_library_items
        orig_emby_key = mod.EMBY_API_KEY

        created = []
        fake_sources = {
            "qq_tv_hot": [
                {"title": "交锋", "type": "电视剧", "year": "2026", "release_date": "2026-09-06", "needs_media_resolve": True},
                {"title": "开心锤锤 第一季", "type": "电视剧", "year": "2020", "release_date": "2020-12-30", "needs_media_resolve": True},
            ],
            "iqiyi_tv_hot": [
                {"title": "云初令", "type": "电视剧", "year": "2026", "release_date": "2026-12-15", "latest_order": 24, "needs_media_resolve": True},
                {"title": "未开播新剧", "type": "电视剧", "year": "2027", "release_date": "2027-03-01", "latest_order": 0, "needs_media_resolve": True},
            ],
            "douban_movie_hot": [
                {"title": "复仇者联盟5：全球首映礼", "type": "电影", "year": "2026", "tmdb_id": 1870711},
                {"title": "待映大片", "type": "电影", "year": "2026", "douban_id": "999"},
                {"title": "欢迎来龙餐馆", "type": "电影", "year": "2026", "release_date": "2026-08-11", "tmdb_id": 55555},
            ],
        }
        fake_tmdb = {
            "交锋": {"title": "交锋", "type": "电视剧", "year": "2026", "release_date": "2026-09-06", "tmdb_id": 70001},
            "云初令": {"title": "云初令", "type": "电视剧", "year": "2026", "release_date": "2026-12-09", "tmdb_id": 310818},
            "待映大片": {"title": "待映大片", "type": "电影", "year": "2026", "release_date": "2099-01-01", "tmdb_id": 88888},
        }

        async def fake_fetch(name, count=50):
            return list(fake_sources.get(name) or [])

        async def fake_search(title, media_type="", year=""):
            return fake_tmdb.get(title)

        async def fake_subs():
            return []

        async def fake_emby(limit=5000):
            return []

        async def fake_create(payload):
            created.append(dict(payload))
            return {"success": True, "data": {"id": len(created)}}

        try:
            mod.RANK_SYNC_STATE_FILE = Path(td) / "rank_state.json"
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = "t", "u", "p"
            mod.EMBY_API_KEY = "ek"
            mod.RANK_SYNC_SOURCES = (
                ("qq_tv_hot", "腾讯视频热播剧", "tv"),
                ("iqiyi_tv_hot", "爱奇艺热播剧", "tv"),
                ("douban_movie_hot", "豆瓣热门电影", "movie"),
            )
            mod.fetch_ranking_source_rows = fake_fetch
            mod.mp_client.search_media = fake_search
            mod.mp_client.list_subscribes = fake_subs
            mod.mp_client.create_subscribe = fake_create
            mod.emby_client.list_library_items = fake_emby

            res = asyncio.run(mod.rank_sync_once(dry_run=False))
            assert res["ok"] is True
            assert res["created"] == 3
            assert res["skipped_special"] == 2
            assert res["skipped_unreleased"] == 2
            names = [c["name"] for c in created]
            assert names == ["交锋", "云初令", "欢迎来龙餐馆"]
            assert created[0]["media_source"] == "themoviedb" and created[0]["media_id"] == "70001"
            assert created[1]["media_source"] == "themoviedb" and created[1]["media_id"] == "310818"
        finally:
            mod.RANK_SYNC_STATE_FILE = orig_state_file
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = orig_mp_tok, orig_mp_u, orig_mp_p
            mod.RANK_SYNC_SOURCES = orig_sources
            mod.fetch_ranking_source_rows = orig_fetch_rows
            mod.mp_client.search_media = orig_search_media
            mod.mp_client.list_subscribes = orig_list_subs
            mod.mp_client.create_subscribe = orig_create_sub
            mod.emby_client.list_library_items = orig_emby_list
            mod.EMBY_API_KEY = orig_emby_key


def test_subscription_poll_speedup_round_robin_cooldown_and_emby_preskip():
    import asyncio
    import tempfile
    import time

    # 1. Emby movie index & pre-skip helper
    emby_idx = mod._build_emby_movie_index([
        {"Name": "星际穿越", "ProductionYear": 2014, "Type": "Movie", "ProviderIds": {"Tmdb": "157336"}},
        {"Name": "庆余年", "ProductionYear": 2019, "Type": "Series", "ProviderIds": {"Tmdb": "96316"}},
    ])
    assert mod._sub_movie_already_in_emby({"type": "电影", "name": "Interstellar", "tmdbid": 157336}, emby_idx) is True
    assert mod._sub_movie_already_in_emby({"type": "电影", "name": "星际穿越", "year": "2014"}, emby_idx) is True
    assert mod._sub_movie_already_in_emby({"type": "电影", "name": "新电影", "year": "2026"}, emby_idx) is False
    # Series must NOT be skipped by movie pre-skip (may still need new episodes)
    assert mod._sub_movie_already_in_emby({"type": "电视剧", "name": "庆余年", "tmdbid": 96316}, emby_idx) is False

    # 2. Round-robin ordering puts never-checked / oldest-checked first
    ordered = mod._order_mp_subscriptions_for_poll(
        [{"id": 1}, {"id": 2}, {"id": 3}],
        {"1": {"last_checked_at": 200.0}, "2": {"last_checked_at": 100.0}},
    )
    assert [s["id"] for s in ordered] == [3, 2, 1]

    # 3. End-to-end poll: Emby pre-skip + miss cooldown + round-robin + concurrency
    with tempfile.TemporaryDirectory() as td:
        orig_state_file = mod.MP_SUB_STATE_FILE
        orig_mp_tok, orig_mp_u, orig_mp_p = mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD
        orig_jy_u, orig_jy_p = mod.JYHUI_USERNAME, mod.JYHUI_PASSWORD
        orig_ps_u, orig_ps_p = mod.PANSOU_USERNAME, mod.PANSOU_PASSWORD
        orig_emby_key = mod.EMBY_API_KEY
        orig_list_subs = mod.mp_client.list_subscribes
        orig_emby_list = mod.emby_client.list_library_items
        orig_jy_search = mod.jyhui_client.search
        orig_seed_search = mod.seedhub_client.search
        orig_offline = mod.mp_client.add_offline_tasks
        orig_sleep = mod.asyncio.sleep

        searched_names = []
        offline_calls = []

        subs = [
            {"id": 1, "name": "已在Emby的电影", "year": "2025", "type": "电影", "tmdbid": 9001},
            {"id": 2, "name": "暂无资源冷门片", "year": "2026", "type": "电影", "tmdbid": 9002},
            {"id": 3, "name": "热门新片", "year": "2026", "type": "电影", "tmdbid": 9003},
        ]

        async def fake_subs():
            return list(subs)

        async def fake_emby(limit=5000):
            return [{"Name": "已在Emby的电影", "ProductionYear": 2025, "Type": "Movie", "ProviderIds": {"Tmdb": "9001"}}]

        async def fake_jy_search(name, year="", max_pages=1, limit=10):
            searched_names.append(name)
            if name == "热门新片":
                return {
                    "results": [
                        {
                            "cloud_type": "jyhui",
                            "title": "热门新片.2026.2160p.WEB-DL.H265.mkv",
                            "url": "magnet:?xt=urn:btih:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                            "score": 90,
                        }
                    ]
                }
            return {"results": []}

        async def fake_seed_search(keyword, year="", limit=5):
            return {"results": []}

        async def fake_offline(urls, save_path="/待整理"):
            offline_calls.append(urls)
            return {"code": 0, "msg": "ok"}

        async def no_sleep(_sec):
            return None

        try:
            mod.MP_SUB_STATE_FILE = Path(td) / "mp_sub_state.json"
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = "t", "u", "p"
            mod.JYHUI_USERNAME, mod.JYHUI_PASSWORD = "ju", "jp"
            mod.PANSOU_USERNAME, mod.PANSOU_PASSWORD = "", ""
            mod.EMBY_API_KEY = "ek"
            mod.mp_client.list_subscribes = fake_subs
            mod.emby_client.list_library_items = fake_emby
            mod.jyhui_client.search = fake_jy_search
            mod.seedhub_client.search = fake_seed_search
            mod.mp_client.add_offline_tasks = fake_offline
            mod.asyncio.sleep = no_sleep

            # Cycle 1: sub 1 skipped via Emby, sub 2 misses & enters miss cooldown, sub 3 fulfilled
            r1 = asyncio.run(mod.poll_mp_subscriptions_once(dry_run=False, max_actions=10, concurrency=3))
            assert r1["fulfilled"] == 1
            assert r1["skipped"].get("already_in_emby") == 1
            assert "已在Emby的电影" not in searched_names
            assert set(searched_names) == {"暂无资源冷门片", "热门新片"}
            assert len(offline_calls) == 1

            # Cycle 2 right after: sub 2 MUST be skipped by miss_cooldown_skip (NOT re-searched!)
            searched_names.clear()
            r2 = asyncio.run(mod.poll_mp_subscriptions_once(dry_run=False, max_actions=10, concurrency=3))
            assert r2["scanned"] == 0
            assert r2["skipped"].get("miss_cooldown_skip") == 1
            assert r2["skipped"].get("already_in_emby") == 1
            assert searched_names == []

            # Explicit target_sub_id=2 bypasses miss cooldown
            r3 = asyncio.run(mod.poll_mp_subscriptions_once(target_sub_id=2, dry_run=False))
            assert r3["scanned"] == 1
            assert searched_names == ["暂无资源冷门片"]
        finally:
            mod.MP_SUB_STATE_FILE = orig_state_file
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = orig_mp_tok, orig_mp_u, orig_mp_p
            mod.JYHUI_USERNAME, mod.JYHUI_PASSWORD = orig_jy_u, orig_jy_p
            mod.PANSOU_USERNAME, mod.PANSOU_PASSWORD = orig_ps_u, orig_ps_p
            mod.EMBY_API_KEY = orig_emby_key
            mod.mp_client.list_subscribes = orig_list_subs
            mod.emby_client.list_library_items = orig_emby_list
            mod.jyhui_client.search = orig_jy_search
            mod.seedhub_client.search = orig_seed_search
            mod.mp_client.add_offline_tasks = orig_offline
            mod.asyncio.sleep = orig_sleep

    # 4. Schema exposes background flag on manage_mp_subscriptions and manage_ranking_sync
    tools_by_name = {t["name"]: t for t in mod.TOOLS}
    assert "background" in tools_by_name["manage_mp_subscriptions"]["inputSchema"]["properties"]
    assert "background" in tools_by_name["manage_ranking_sync"]["inputSchema"]["properties"]


def test_pending_115_safe_auto_cleanup():
    import asyncio
    import tempfile

    now_ts = 1_800_000_000.0
    old_ts = now_ts - 10_000
    fresh_ts = now_ts - 600  # 10 min ago -> must be protected!

    history_rows = [
        {
            "status": False,
            "errmsg": "媒体库存在同名文件，当前覆盖模式为不覆盖",
            "src": "/待整理/Dup.Movie.2025/Dup.Movie.2025.2160p.mkv",
        },
        {
            "status": False,
            "errmsg": "未识别到媒体信息",
            "src": "/待整理/Unrecognized.Show/ep01.mkv",
        },
        {
            "status": True,
            "errmsg": None,
            "src": "/待整理/Already.Moved/ep01.mkv",
        },
    ]
    dups = mod.extract_overwrite_skipped_pending_paths(history_rows, root_path="/待整理")
    assert dups == {"/待整理/Dup.Movie.2025/Dup.Movie.2025.2160p.mkv"}

    # Safety rules on classify_pending_115_item
    assert mod.classify_pending_115_item(
        {"type": "dir", "name": "x", "path": "/媒体库/电影/星际穿越/", "modify_time": old_ts}, [], dups, now_ts, 7200
    )[0] == "protected_path"
    assert mod.classify_pending_115_item(
        {"type": "dir", "name": "fresh", "path": "/待整理/fresh/", "modify_time": fresh_ts}, [], dups, now_ts, 7200
    )[0] == "protected_recent"
    assert mod.classify_pending_115_item(
        {"type": "dir", "name": "empty", "path": "/待整理/empty/", "modify_time": old_ts}, [], dups, now_ts, 7200
    )[0] == "delete_empty"
    assert mod.classify_pending_115_item(
        {"type": "dir", "name": "ad_shell", "path": "/待整理/ad_shell/", "modify_time": old_ts},
        [
            {"type": "file", "name": "【更多无水印高清电影请访问 www.HDBTHD.com】.mkv", "extension": "mkv", "path": "/待整理/ad_shell/ad.mkv"},
            {"type": "dir", "name": "Sample", "path": "/待整理/ad_shell/Sample/"},
        ],
        dups, now_ts, 7200,
    )[0] == "delete_ad_or_sample"
    assert mod.classify_pending_115_item(
        {"type": "dir", "name": "Dup.Movie.2025", "path": "/待整理/Dup.Movie.2025/", "modify_time": old_ts},
        [
            {"type": "file", "name": "Dup.Movie.2025.2160p.mkv", "extension": "mkv", "path": "/待整理/Dup.Movie.2025/Dup.Movie.2025.2160p.mkv"},
            {"type": "file", "name": "poster.jpg", "extension": "jpg", "path": "/待整理/Dup.Movie.2025/poster.jpg"},
        ],
        dups, now_ts, 7200,
    )[0] == "delete_dup"
    # Unrecognized real video MUST be kept!
    assert mod.classify_pending_115_item(
        {"type": "dir", "name": "Unrecognized.Show", "path": "/待整理/Unrecognized.Show/", "modify_time": old_ts},
        [{"type": "file", "name": "ep01.mkv", "extension": "mkv", "path": "/待整理/Unrecognized.Show/ep01.mkv"}],
        dups, now_ts, 7200,
    )[0] == "keep_video"
    # Nested real season dir MUST be kept!
    assert mod.classify_pending_115_item(
        {"type": "dir", "name": "MultiSeason", "path": "/待整理/MultiSeason/", "modify_time": old_ts},
        [{"type": "dir", "name": "Season 1", "path": "/待整理/MultiSeason/Season 1/"}],
        dups, now_ts, 7200,
    )[0] == "keep_nested"

    # Hard guard in delete_115_pending_item rejects /媒体库
    mp = mod.MoviePilotClient()
    try:
        asyncio.run(mp.delete_115_pending_item({"path": "/媒体库/电影/x"}))
        raise AssertionError("should reject /媒体库")
    except ValueError:
        pass

    # End-to-end cleanup_pending_115_once
    with tempfile.TemporaryDirectory() as td:
        orig_state = mod.PENDING_CLEANUP_STATE_FILE
        orig_tok, orig_u, orig_p = mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD
        orig_hist = mod.mp_client.list_transfer_history_pages
        orig_ls = mod.mp_client.list_115_dir
        orig_del = mod.mp_client.delete_115_pending_item

        deleted_names = []
        top_items = [
            {"type": "dir", "name": "EmptyDir", "path": "/待整理/EmptyDir/", "modify_time": 1_000_000},
            {"type": "dir", "name": "AdOnlyDir", "path": "/待整理/AdOnlyDir/", "modify_time": 1_000_000},
            {"type": "dir", "name": "Dup.Movie.2025", "path": "/待整理/Dup.Movie.2025/", "modify_time": 1_000_000},
            {"type": "dir", "name": "Unrecognized.Show", "path": "/待整理/Unrecognized.Show/", "modify_time": 1_000_000},
            {"type": "dir", "name": "FreshDownload", "path": "/待整理/FreshDownload/", "modify_time": mod.time.time() - 120},
        ]
        child_map = {
            "EmptyDir": [],
            "AdOnlyDir": [{"type": "file", "name": "RARBG.mp4", "extension": "mp4", "path": "/待整理/AdOnlyDir/RARBG.mp4"}],
            "Dup.Movie.2025": [{"type": "file", "name": "Dup.Movie.2025.2160p.mkv", "extension": "mkv", "path": "/待整理/Dup.Movie.2025/Dup.Movie.2025.2160p.mkv"}],
            "Unrecognized.Show": [{"type": "file", "name": "ep01.mkv", "extension": "mkv", "path": "/待整理/Unrecognized.Show/ep01.mkv"}],
            "FreshDownload": [],
        }

        async def fake_hist(pages=5, count=100):
            return history_rows

        async def fake_ls(path="/待整理", storage="", fileitem=None):
            if fileitem:
                return child_map.get(fileitem["name"], [])
            return top_items

        async def fake_del(item, allowed_root="/待整理"):
            deleted_names.append(item["name"])
            return {"success": True}

        try:
            mod.PENDING_CLEANUP_STATE_FILE = Path(td) / "cleanup.json"
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = "t", "u", "p"
            mod.mp_client.list_transfer_history_pages = fake_hist
            mod.mp_client.list_115_dir = fake_ls
            mod.mp_client.delete_115_pending_item = fake_del

            dry = asyncio.run(mod.cleanup_pending_115_once(dry_run=True))
            assert dry["ok"] is True and dry["eligible_to_delete"] == 3 and dry["deleted"] == 0
            assert deleted_names == []

            real = asyncio.run(mod.cleanup_pending_115_once(dry_run=False))
            assert real["ok"] is True and real["deleted"] == 3 and real["failed"] == 0
            assert set(deleted_names) == {"EmptyDir", "AdOnlyDir", "Dup.Movie.2025"}
            assert "Unrecognized.Show" not in deleted_names
            assert "FreshDownload" not in deleted_names
        finally:
            mod.PENDING_CLEANUP_STATE_FILE = orig_state
            mod.MP_API_TOKEN, mod.MP_USERNAME, mod.MP_PASSWORD = orig_tok, orig_u, orig_p
            mod.mp_client.list_transfer_history_pages = orig_hist
            mod.mp_client.list_115_dir = orig_ls
            mod.mp_client.delete_115_pending_item = orig_del

    # Schema exposes cleanup_pending actions
    tools_by_name = {t["name"]: t for t in mod.TOOLS}
    actions = tools_by_name["manage_mp_subscriptions"]["inputSchema"]["properties"]["action"]["enum"]
    assert "cleanup_pending" in actions and "cleanup_pending_dry_run" in actions


def test_v212_quality_guards_subtitles_and_categories():
    import asyncio
    import tempfile

    # 1. Chinese / local libraries must be skipped by external subtitle sync
    assert mod.should_skip_subtitle_path("/media/tv/国漫/雪中悍刀行 (2026)/Season 1/S01E01.strm") is True
    assert mod.should_skip_subtitle_path("/media/tv/国产剧/庆余年 (2019)/Season 1/S01E01.strm") is True
    assert mod.should_skip_subtitle_path("/media/movies/华语电影/镖人 (2026)/镖人.strm") is True
    assert mod.should_skip_subtitle_path("/media/tv/欧美剧/行尸走肉 (2010)/Season 1/S01E01.strm") is False
    assert mod.should_skip_subtitle_path("/media/movies/外语电影/沙丘2 (2024)/沙丘2.strm") is False
    assert mod.should_skip_subtitle_path("/media/tv/日番/青之箱 (2024)/Season 2/S02E10.strm") is False

    # 2. Xunlei subtitle scoring rejects danmu ASS and unrelated song/movie titles
    danmu_sub = {
        "url": "https://sub.example/dm.ass",
        "ext": "ass",
        "languages": ["简体"],
        "duration": 1500000,
        "name": "牧神记.S01E01.B站弹幕.ass",
    }
    unrelated_sub = {
        "url": "https://sub.example/song.srt",
        "ext": "srt",
        "languages": ["简体"],
        "duration": 1500000,
        "name": "Goodbye.My.Friend.S01E01.chs.srt",
    }
    matched_sub = {
        "url": "https://sub.example/ok.srt",
        "ext": "srt",
        "languages": ["简体"],
        "duration": 3600000,
        "name": "Better.Call.Saul.S01E01.2160p.WEB-DL.chs.srt",
    }
    assert mod.score_xunlei_subtitle(danmu_sub, media_type="Episode", season=1, episode=1, expected_titles=["牧神记"]) is None
    assert mod.score_xunlei_subtitle(unrelated_sub, media_type="Episode", season=1, episode=1, expected_titles=["雪中悍刀行"]) is None
    assert mod.score_xunlei_subtitle(matched_sub, runtime_sec=3600, media_type="Episode", season=1, episode=1, expected_titles=["Better Call Saul", "风骚律师"]) > 100

    # 3. infer_category_from_mp_sub uses TMDB metadata instead of Chinese display name
    assert mod.infer_category_from_mp_sub({"name": "沙丘3", "type": "电影"}, {"origin_country": ["US"], "original_language": "en"}) == "外语电影"
    assert mod.infer_category_from_mp_sub({"name": "戴帽子的猫", "type": "电影"}) == "外语电影"
    assert mod.infer_category_from_mp_sub({"name": "镖人：风起大漠", "type": "电影"}, {"origin_country": ["CN"], "original_language": "zh"}) == "华语电影"
    assert mod.infer_category_from_mp_sub({"name": "傲风", "type": "电视剧"}, {"origin_country": ["CN"], "genre_ids": [16]}) == "国漫"
    assert mod.infer_category_from_mp_sub({"name": "龙珠超：比鲁斯", "type": "电视剧"}, {"origin_country": ["JP"], "genre_ids": [16]}) == "日番"
    assert mod.infer_category_from_mp_sub({"name": "政盗鲁邦", "type": "电视剧"}, {"origin_country": ["JP"], "original_language": "ja"}) == "亚洲剧"
    assert mod.infer_category_from_mp_sub({"name": "风骚律师", "type": "电视剧"}, {"origin_country": ["US"], "original_language": "en"}) == "欧美剧"

    # 4. Quark STRM wrapper dirs (国语版 / HDR.60fps / [ANi]...) flatten into Season 1
    assert mod.normalize_quark_strm_rel_parts(["中华小当家 (1997)", "国语版", "S01E01.mkv"], True) == [
        "中华小当家 (1997)", "Season 1", "S01E01.mkv"
    ]
    assert mod.normalize_quark_strm_rel_parts(["过遍千城才识君 (2026)", "HDR.60fps", "S01E01.mp4"], True) == [
        "过遍千城才识君 (2026)", "Season 1", "S01E01.mp4"
    ]

    # 5. select_tv_candidates rejects mid-series single-episode orphans for brand-new shows (min_ep > 3)
    orphan_only = [
        {"cloud_type": "mikan", "title": "[GM-Team][国漫][逆天至尊][370][4K]", "url": "magnet:?xt=urn:btih:370", "score": 15},
        {"cloud_type": "mikan", "title": "[GM-Team][国漫][逆天至尊][371][4K]", "url": "magnet:?xt=urn:btih:371", "score": 15},
    ]
    mode_o, picked_o, _ = mod.select_tv_candidates(orphan_only)
    assert mode_o == "none" and picked_o == []
    # But if we already started collecting the show (known_episodes non-empty), continuing at E370 is allowed
    mode_c, picked_c, _ = mod.select_tv_candidates(orphan_only, known_episodes={1, 2, 3})
    assert mode_c == "batch_episodes" and [p["episode_num"] for p in picked_c] == [370, 371]

    # 6. cleanup_chinese_auto_subtitles removes only auto-generated Chinese subs and never touches .strm or foreign subs
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        orig_root = mod.STRM_MEDIA_ROOT
        orig_state = mod.SUBTITLE_STATE_FILE
        orig_emby_key = mod.EMBY_API_KEY
        try:
            mod.STRM_MEDIA_ROOT = root
            mod.SUBTITLE_STATE_FILE = root / "sub_state.json"
            mod.EMBY_API_KEY = ""
            cn_dir = root / "tv" / "国漫" / "雪中悍刀行 (2026)" / "Season 1"
            cn_dir.mkdir(parents=True)
            cn_strm = cn_dir / "S01E01.strm"
            cn_bad = cn_dir / "S01E01.zh.简体.default.srt"
            cn_strm.write_text("http://example/1\n", encoding="utf-8")
            cn_bad.write_text("1\n00:00:01,000 --> 00:00:02,000\nbad\n", encoding="utf-8")

            us_dir = root / "tv" / "欧美剧" / "风骚律师 (2015)" / "Season 1"
            us_dir.mkdir(parents=True)
            us_sub = us_dir / "S01E01.zh.简体.default.srt"
            us_sub.write_text("1\n00:00:01,000 --> 00:00:02,000\nok\n", encoding="utf-8")

            res = asyncio.run(mod.cleanup_chinese_auto_subtitles(dry_run=False))
            assert res["ok"] is True and res["removed"] == 1
            assert cn_strm.exists()
            assert not cn_bad.exists()
            assert us_sub.exists()
        finally:
            mod.STRM_MEDIA_ROOT = orig_root
            mod.SUBTITLE_STATE_FILE = orig_state
            mod.EMBY_API_KEY = orig_emby_key


if __name__ == "__main__":
    test_rank_pansou_multi_types()
    test_quark_helpers()
    test_subscription_candidate_matching()
    test_parse_mikan_rss_and_filters()
    test_non_feature_filtering_and_extra_penalty()
    test_pipeline_diagnosis()
    test_ddp_comments_to_bili_xml()
    test_normalize_quark_strm_rel_parts()
    test_strict_pansou_filters_and_public_bt_rss()
    test_jyhui_html_parsers()
    test_disc_image_and_tv_pack_batch_selection()
    test_external_subtitle_scoring_and_decoding()
    test_quark_inspect_and_manage_helpers()
    test_seedhub_search_and_detail_parsers()
    test_115_browse_organize_and_episode_normalizer()
    test_quark_episode_inspect_and_selective_transfer()
    test_pansou_subscription_fallback()
    test_seedhub_subscription_poll_integration()
    test_ranking_sync_initial_bulk_and_incremental_dedupe()
    test_cn_platform_rankings_and_special_unreleased_filters()
    test_subscription_poll_speedup_round_robin_cooldown_and_emby_preskip()
    test_pending_115_safe_auto_cleanup()
    test_v212_quality_guards_subtitles_and_categories()
    print("ALL_MCP_TESTS_OK")
