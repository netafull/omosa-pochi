import datetime
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import generate_site as gs  # noqa: E402


class GenerateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.docs = Path(cls.tmp.name) / "docs"
        cls.result = gs.generate(ROOT / "data", cls.docs, datetime.date(2026, 12, 30),
                                 datetime.datetime(2026, 12, 30, 9, 0, tzinfo=gs.JST))
        cls.items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, path):
        return (self.docs / path).read_text(encoding="utf-8")

    def test_every_item_has_page(self):
        for it in self.items:
            self.assertTrue((self.docs / "items" / it["id"] / "index.html").is_file(), it["id"])

    def test_item_title_format(self):
        html = self.read("items/220895/index.html")
        title = re.search(r"<title>(.*?)</title>", html).group(1)
        self.assertEqual(title, "松屋 どっさり牛皿定食（ライス特盛）は何グラム？重さ642g（実測）レビュー")
        for it in self.items[:50]:
            t = re.search(r"<title>(.*?)</title>", self.read(f"items/{it['id']}/index.html")).group(1)
            self.assertRegex(t, r"は何グラム？重さ.+（実測）レビュー$")

    def test_lists_exist(self):
        for p in ("index.html", "ranking/heavy/index.html", "ranking/yen/index.html", "history/index.html",
                  "rice/index.html", "genre/index.html", "genre/onigiri/index.html", "genre/onigiri/yen/index.html",
                  "genre/hamburg/index.html", "chain/index.html", "chain/matsuya/index.html", "search/index.html",
                  "about/index.html", "sitemap.xml", "robots.txt", "feed.json", "CNAME", "search-index.json"):
            self.assertTrue((self.docs / p).is_file(), p)

    def test_heavy_order(self):
        html = self.read("ranking/heavy/index.html")
        ws = [int(x.replace(",", "")) for x in re.findall(r'<td class="num w">([\d,]+)g(?:<br><small>[^<]*</small>)?</td>', html)]
        self.assertGreater(len(ws), 100)
        self.assertEqual(ws, sorted(ws, reverse=True))

    def test_ads_and_ga_follow_config_and_no_rss(self):
        html = self.read("index.html")
        # タグは config.json に値があるときだけ出す
        config = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text(encoding="utf-8"))
        for key, tag in (("adsense_client_id", "adsbygoogle.js"), ("ga_measurement_id", "googletagmanager.com/gtag")):
            if config[key]:
                self.assertIn(f"{config[key]}", html)
                self.assertIn(tag, html)
            else:
                self.assertNotIn(tag, html)
        self.assertNotIn("application/rss+xml", html)
        self.assertFalse((self.docs / "rss.xml").exists())

    def test_top_about_is_short(self):
        config = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text(encoding="utf-8"))
        top, about = self.read("index.html"), self.read("about/index.html")
        self.assertIn(config["about_short"], top)
        for para in config["about"]:  # 全文は /about/ だけに出す
            self.assertNotIn(para, top)
            self.assertIn(para, about)

    def test_robots_and_cname(self):
        self.assertIn("User-agent: GPTBot\n", self.read("robots.txt"))
        self.assertEqual(self.read("CNAME"), "omosa.netaful.jp\n")

    def test_feed(self):
        feed = json.loads(self.read("feed.json"))
        self.assertEqual(feed["version"], 1)
        self.assertTrue(all(x["date"] >= "2026-12-27" for x in feed["items"]))

    def test_parts_sum_item_page(self):
        html = self.read("items/220796/index.html")
        title = re.search(r"<title>(.*?)</title>", html).group(1)
        self.assertEqual(title, "松屋 100%ビーフハンバーグ定食（ライス特盛）は何グラム？重さ665g（実測）レビュー")
        self.assertIn("部位ごとに量った中身の重さを足した合計", html)
        self.assertIn("ライスの大きさ（ライス特盛）", html)
        heavy = self.read("ranking/heavy/index.html")
        self.assertIn('<td>ライス特盛</td><td class="num w">665g<br><small>部位の合計</small></td>', heavy)

    def test_derived_item_page(self):
        html = self.read("items/187967/index.html")
        self.assertIn("291g", html)
        self.assertIn("包装紙二枚10gを引いた値", html)

    def test_item_photo_and_og_image(self):
        it = next(x for x in self.items if x["id"] == "220895")
        html = self.read("items/220895/index.html")
        self.assertIn(f'<img src="{it["image"]}"', html)
        self.assertIn(f'<meta property="og:image" content="{it["image"]}">', html)
        self.assertNotIn("assets/ogp.jpg", html)
        for it in self.items:
            self.assertIn(f'src="{it["image"]}"', self.read(f"items/{it['id']}/index.html"), it["id"])

    def test_site_assets(self):
        for name in ("ogp.jpg", "favicon.png", "favicon.ico", "apple-touch-icon.png", "logo.png"):
            self.assertTrue((self.docs / "assets" / name).is_file(), name)
        top = self.read("index.html")
        self.assertIn('<meta property="og:image" content="https://omosa.netaful.jp/assets/ogp.jpg">', top)
        self.assertIn('<link rel="icon" type="image/png" sizes="96x96" href="/assets/favicon.png">', top)
        self.assertIn('<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">', top)

    def test_tax_converted_price_shown(self):
        html = self.read("items/216438/index.html")
        self.assertIn("価格</th><td>251円</td>", html)
        self.assertNotIn("記事は税抜", html)
        self.assertIn("100円あたりの重さ</th><td>34.3g", html)

    def test_feed_images_are_own_site(self):
        feed = json.loads(self.read("feed.json"))
        self.assertTrue(feed["items"])
        for x in feed["items"]:
            self.assertTrue(x["image"].startswith("https://netaful.jp/wp-content/uploads/"), x["id"])
            self.assertNotIn("image_link", x)

    def test_source_links_point_to_netaful(self):
        html = self.read("items/220895/index.html")
        self.assertIn('href="https://netaful.jp/fast-food/0220895.html"', html)


if __name__ == "__main__":
    unittest.main()
