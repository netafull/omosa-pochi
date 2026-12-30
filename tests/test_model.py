import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import model as m  # noqa: E402


def part(label="", net=None, container="", container_g=None, gross=None):
    return {"label": label, "net_g": net, "container": container, "container_g": container_g,
            "gross": f"容器込み{gross}g" if gross else None, "gross_g": gross}


def item(parts, total=None, price=(500, "list"), **kw):
    base = {"id": "1", "post_id": 1, "date": "2026-01-01", "url": "https://netaful.jp/x/0000001.html",
            "chain": "セブン", "product": "テスト", "size": "", "genres": ["bento"],
            "price": {"yen": price[0], "kind": price[1]} if price else None, "parts": parts, "total": total}
    base.update(kw)
    return base


class WeightTest(unittest.TestCase):
    def test_whole_net_is_used_and_container_is_not_subtracted(self):
        it = item([part("", 189, "容器2g", 2)])
        self.assertEqual(m.weight_g(it), 189)

    def test_net_total_wins(self):
        it = item([part("おかず", 300), part("ライス", 250)], total={"g": 550, "basis": "net"})
        self.assertEqual(m.weight_g(it), 550)

    def test_parts_only_is_not_ranked(self):
        it = item([part("おかず", 314, "容器11g", 11), part("ライス特盛", 351)])
        self.assertIsNone(m.weight_g(it))
        self.assertIsNone(m.per100yen(it))
        self.assertEqual(m.weight_headline(it), "おかず314g・ライス特盛351g")

    def test_parts_sum_is_ranked(self):
        # 部位しか書かれていない定食は、部位の合計(build_data.py が計算して total に入れる)で比べる(2026-12-30マサト判断)
        inner = dict(part("ロースかつ", 136), inner=True)
        it = item([part("ロースかつと海老フライ", 221, "容器11g", 11), part("大盛ライス", 302, "容器8g", 8), inner],
                  total={"g": 523, "basis": "parts_sum"}, size="ライス大盛")
        self.assertEqual(m.weight_g(it), 523)
        self.assertTrue(m.is_parts_sum(it))
        self.assertEqual(m.per100yen(it), 104.6)
        self.assertEqual(m.rice_size_text(it), "ライス大盛")
        it2 = item([part("おかず", 200), part("ライス", 194)], total={"g": 394, "basis": "parts_sum"})
        self.assertEqual(m.rice_size_text(it2), "ライス（サイズの記載なし）")

    def test_derived_net_is_ranked(self):
        p = dict(part("", 291, "包装紙二枚10g", 10, 301), net_derived=True)
        it = item([p])
        self.assertEqual(m.weight_g(it), 291)
        self.assertEqual(m.derived_parts(it), [p])
        self.assertIsNone(m.gross_only_g(it))

    def test_gross_total_is_not_a_weight(self):
        it = item([part("牛皿", 302), part("ライス", 340)], total={"g": 659, "basis": "gross"})
        self.assertIsNone(m.weight_g(it))
        self.assertIsNone(m.gross_only_g(it))  # 部位の中身が分かるので部位の値を見せる

    def test_gross_only(self):
        it = item([part("", None, "", None, 306)])
        self.assertIsNone(m.weight_g(it))
        self.assertEqual(m.gross_only_g(it), 306)
        self.assertEqual(m.weight_headline(it), "容器込み306g")

    def test_finished_state_label_counts_as_whole(self):
        it = item([part("盛り付け後", 600), part("ライス", 300)])
        self.assertEqual(m.weight_g(it), 600)
        it = item([part("生玉子を落とした状態", 480), part("生玉子なし", 430)])
        self.assertEqual(m.weight_g(it), 480)


class PriceTest(unittest.TestCase):
    def test_per100(self):
        self.assertEqual(m.per100yen(item([part("", 250)], price=(500, "list"))), 50.0)
        self.assertEqual(m.per100yen(item([part("", 250)], price=(400, "computed"))), 62.5)

    def test_tax_excluded_and_paid_are_not_compared(self):
        self.assertIsNone(m.per100yen(item([part("", 250)], price=(500, "excl_tax"))))
        self.assertIsNone(m.per100yen(item([part("", 250)], price=(500, "paid"))))
        self.assertIsNone(m.per100yen(item([part("", 250)], price=None)))
        self.assertEqual(m.price_text(item([part("", 1)], price=(500, "excl_tax"))), "500円（税抜）")

    def test_tax_converted_price_is_compared(self):
        it = item([part("", 86)], price=None)
        it["price"] = {"yen": 251, "kind": "incl_tax", "excl_tax_yen": 232}
        self.assertEqual(m.per100yen(it), 34.3)
        self.assertEqual(m.price_text(it), "251円（税込。記事は税抜232円の表記）")


class RiceSeriesTest(unittest.TestCase):
    def test_rice_rows(self):
        it = item([part("おかず", 200), part("大盛ライス", 300), part("ご飯（たれ付き）", 236),
                   part("ご飯と福神漬", 280), part("ライス", 250)], size="ライス特盛")
        rows = m.rice_rows([it])
        self.assertEqual([(r["label"], r["size"]) for r in rows], [("大盛ライス", "大盛"), ("ライス", "特盛")])

    def test_series_groups_and_alias(self):
        a = item([part("", 300)], id="a", date="2025-01-01", product="牛豆腐キムチチゲセット", chain="松屋")
        b = item([part("", 320)], id="b", date="2026-01-01", product="牛豆腐キムチチゲ", chain="松屋")
        c = item([part("", 320)], id="c", date="2026-01-01", product="牛豆腐キムチチゲ", chain="すき家")
        groups = m.series_groups([a, b, c], {"松屋|牛豆腐キムチチゲセット": "牛豆腐キムチチゲ"})
        self.assertEqual([[x["id"] for x in g] for g in groups], [["a", "b"]])


class RealDataTest(unittest.TestCase):
    """data/items.json そのものの約束ごと。"""

    @classmethod
    def setUpClass(cls):
        cls.items = m.load_items(ROOT / "data")

    def test_ids_unique(self):
        ids = [it["id"] for it in self.items]
        self.assertEqual(len(ids), len(set(ids)))

    def test_only_values_no_text(self):
        allowed = {"id", "post_id", "date", "url", "chain", "product", "size", "genres", "price", "parts", "total",
                   "image"}
        for it in self.items:
            self.assertLessEqual(set(it), allowed, it["id"])
            self.assertTrue(it["url"].startswith("https://netaful.jp/"), it["id"])

    def test_images_are_own_site_urls(self):
        # 写真は自サイト(ネタフル)の記事写真のURLだけ(2026-12-30マサト判断)。画像ファイルは持たない
        for it in self.items:
            self.assertRegex(it.get("image") or "", r"^https://netaful\.jp/wp-content/uploads/\S+\.(jpe?g|png|webp)$",
                             it["id"])

    def test_prices_are_tax_included_20261230(self):
        # 価格は税込。税抜の表記だった6件は税込に直した価格で、100円あたりも出す(2026-12-30マサト判断)
        by = {it["id"]: it for it in self.items}
        self.assertFalse([it["id"] for it in self.items if (it.get("price") or {}).get("kind") == "excl_tax"])
        expect = {"216438": (251, 232), "216430": (150, 139), "216379": (256, 237), "216394": (121, 112),
                  "212241": (225, 208), "184984": (322, 298)}
        for rid, (yen, excl) in expect.items():
            self.assertEqual(by[rid]["price"], {"yen": yen, "kind": "incl_tax", "excl_tax_yen": excl}, rid)
            self.assertIsNotNone(m.per100yen(by[rid]), rid)
        self.assertEqual(sum(1 for it in self.items if (it.get("price") or {}).get("kind") == "incl_tax"), 6)

    def test_163403_rice_is_namimori(self):
        # 本文の「特盛ライス184g」は並盛の誤り(2026-12-30マサト判断)
        it = next(x for x in self.items if x["id"] == "163403")
        self.assertEqual(it["size"], "ライス並盛")
        rows = [r for r in m.rice_rows(self.items) if r["item"]["id"] == "163403"]
        self.assertEqual([(r["size"], r["net_g"]) for r in rows], [("並盛", 184)])

    # 計量用の皿に載せて量った記録。皿200g(11件)は表示しない(2026-12-30マサト判断)ので data に無い。
    # 183854 の皿442gは記事の表記どおり容器欄に持つ(目視確認済み)
    PLATE_IDS = {"183854"}

    def test_plate_200_not_shown(self):
        for it in self.items:
            for p in it["parts"]:
                self.assertNotRegex(p.get("container") or "", r"(皿|容器)200g", it["id"])

    def test_owner_decisions_20261230(self):
        by = {it["id"]: it for it in self.items}
        for rid in ("181498", "204569", "189593", "204192"):  # 容器込みのみで除外
            self.assertNotIn(rid, by)
        for rid, g in (("187967", 291), ("186386", 291), ("201680", 555)):  # 容器込み−容器の中身で入れる
            self.assertEqual(m.weight_g(by[rid]), g, rid)
            self.assertTrue(m.derived_parts(by[rid]), rid)
        for it in self.items:  # 部位の合計は、内数以外の部位の中身の和と一致する
            if m.is_parts_sum(it):
                self.assertEqual(it["total"]["g"], sum(p["net_g"] for p in it["parts"] if not p.get("inner")), it["id"])

    def test_container_never_bigger_than_net(self):
        for it in self.items:
            for p in it["parts"]:
                if p.get("net_g") and p.get("container_g") and it["id"] not in self.PLATE_IDS:
                    self.assertLess(p["container_g"], p["net_g"], it["id"])

    def test_every_item_shows_some_weight(self):
        for it in self.items:
            self.assertTrue(m.weight_headline(it), it["id"])


if __name__ == "__main__":
    unittest.main()
