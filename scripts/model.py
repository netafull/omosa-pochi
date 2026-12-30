"""食べ物の重さポチのデータの読み方(比較に使う重さ・100円あたり・ライス・再販比較)。

data/items.json の1件 = ネタフルのレビュー記事1本の1商品(1記事で2商品を量った記事は2件に分けてある)。
値は記事に書かれた実測値そのまま。ここでは**容器を足したり引いたりしない**。
例外は所有者(マサト)の判断で入れたものだけで、data 側で印が付いている:
- total.basis == "parts_sum": 定食などで部位しか書かれていない記録の、部位の中身の合計(内数の部位 inner は足さない)
- part.net_derived: 容器込みから容器の重さを引いた中身(容器の重さは記事の値、または同じ容器の値)

- 比較に使う重さ(weight_g)は「中身の重さ」だけ。決め方は次の順:
  1. 記事に中身の合計が書かれている(total.basis == "net")、または部位の合計(parts_sum) → その合計
  2. 商品まるごと(部位名なし、または「盛り付け後」のような完成状態)の中身の重さ → その値
  3. どちらも無い(部位しか量っていない・容器込みしか分からない) → None(重い順・100円あたりの比較に入れない)
- 価格は税込で持つ。記事が税抜の表記だったものは、所有者(マサト)の判断で税込に直した価格(price.kind == "incl_tax"、
  記事の税抜価格は price.excl_tax_yen)を持つ(2026-12-30)。
- 100円あたりの重さは、weight_g と通常価格(price.kind が list・computed・incl_tax)があるときだけ。
  税抜価格のまま(excl_tax)と割引額の分からない支払額(paid)は使わない。
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

# 商品まるごとの重さとして扱う部位名(完成状態で量ったもの)
WHOLE_LABELS = {"", "盛り付け後", "全て盛り付けた状態", "生玉子を落とした状態", "生卵を落とした状態", "玉子あり"}

PRICE_KINDS_FOR_RATIO = {"list", "computed", "incl_tax"}

RICE_WORDS = ("ライス", "ご飯", "ごはん")
RICE_EXCLUDE = re.compile(r"[＋+と、]|タレ|たれ|福神|醤油|チキン|の絡んだ|のかかった|付け合わせ")
RICE_SIZES = ("小盛", "並盛", "大盛", "特盛", "ミニ")


def load_items(data_dir: Path) -> list[dict]:
    path = Path(data_dir) / "items.json"
    text = path.read_text(encoding="utf-8")
    items = json.loads(text)  # 壊れていたら例外で止める(黙って空にしない)
    if not isinstance(items, list):
        raise ValueError(f"{path}: リストではありません")
    for it in items:
        for key in ("id", "post_id", "date", "url", "chain", "product", "parts"):
            if key not in it:
                raise ValueError(f"{path}: {it.get('id')} に {key} がありません")
    return items


def whole_part(item: dict) -> dict | None:
    """商品まるごとの部位(部位名なし→完成状態の順)。無ければ None。"""
    for label in ("",) + tuple(sorted(WHOLE_LABELS - {""})):
        for p in item["parts"]:
            if p["label"] == label:
                return p
    return None


def weight_g(item: dict) -> int | None:
    t = item.get("total")
    if t and t.get("basis") in ("net", "parts_sum") and t.get("g"):
        return int(t["g"])
    p = whole_part(item)
    if p and p.get("net_g"):
        return int(p["net_g"])
    return None


def is_parts_sum(item: dict) -> bool:
    t = item.get("total")
    return bool(t and t.get("basis") == "parts_sum")


def derived_parts(item: dict) -> list[dict]:
    """容器込みから容器を引いた中身の部位(所有者の判断で入れた値)。"""
    return [p for p in item["parts"] if p.get("net_derived")]


def rice_size_text(item: dict) -> str:
    """一覧のサイズ欄。サイズの記載があればそのまま。無くてもライスを量っていれば「ライス（サイズの記載なし）」。"""
    if item.get("size"):
        return item["size"]
    if any(any(w in p["label"] for w in RICE_WORDS) for p in item["parts"] if not p.get("inner")) and is_parts_sum(item):
        return "ライス（サイズの記載なし）"
    return ""


def gross_only_g(item: dict) -> int | None:
    """中身が分からず容器込みだけ分かるときの容器込みの重さ(表示用。比較には使わない)。"""
    if weight_g(item) is not None or any(p.get("net_g") for p in item["parts"]):
        return None  # 部位の中身が分かるなら、部位の値を見せる(容器込み合計は個別ページの表で出す)
    t = item.get("total")
    if t and t.get("basis") == "gross" and t.get("g"):
        return int(t["g"])
    p = whole_part(item)
    if p and p.get("gross_g") and not p.get("net_g"):
        return int(p["gross_g"])
    return None


def ratio_price(item: dict) -> int | None:
    pr = item.get("price")
    if pr and pr.get("kind") in PRICE_KINDS_FOR_RATIO and pr.get("yen"):
        return int(pr["yen"])
    return None


def per100yen(item: dict) -> float | None:
    w, yen = weight_g(item), ratio_price(item)
    if w is None or not yen:
        return None
    return round(w / yen * 100, 1)


def price_text(item: dict) -> str:
    pr = item.get("price")
    if not pr or not pr.get("yen"):
        return "記載なし"
    yen = f"{int(pr['yen']):,}円"
    return {
        "list": yen,
        "computed": f"{yen}（割引額から計算した通常価格）",
        "incl_tax": f"{yen}（税込。記事は税抜{int(pr.get('excl_tax_yen') or 0):,}円の表記）",
        "excl_tax": f"{yen}（税抜）",
        "paid": f"{yen}（クーポン等の支払額）",
    }.get(pr.get("kind"), yen)


def measured_parts(item: dict) -> list[dict]:
    """中身か容器込みのどちらかの値がある部位。"""
    return [p for p in item["parts"] if p.get("net_g") or p.get("gross_g")]


def weight_headline(item: dict) -> str:
    """ページタイトル・一覧用の重さの見出し。「659g」「おかず314g・ライス特盛351g」「容器込み306g」。"""
    w = weight_g(item)
    if w is not None:
        return f"{w}g"
    g = gross_only_g(item)
    if g is not None:
        return f"容器込み{g}g"
    bits = []
    for p in measured_parts(item):
        name = p["label"] or "全体"
        bits.append(f"{name}{p['net_g']}g" if p.get("net_g") else f"{name}容器込み{p['gross_g']}g")
    return "・".join(bits[:2]) + ("ほか" if len(bits) > 2 else "")


def norm_name(s: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or ""))


def series_key(item: dict, alias: dict[str, str]) -> str:
    name = alias.get(f"{item['chain']}|{item['product']}", item["product"])
    return f"{item['chain']}|{norm_name(name)}"


def series_groups(items: list[dict], alias: dict[str, str]) -> list[list[dict]]:
    """同じチェーン・同じ商品名(表記ゆれは alias で寄せる)で2件以上ある組。各組は古い順。組は新しい記録順。"""
    groups: dict[str, list[dict]] = defaultdict(list)
    for it in items:
        groups[series_key(it, alias)].append(it)
    out = [sorted(g, key=lambda x: (x["date"], x["id"])) for g in groups.values() if len(g) >= 2]
    return sorted(out, key=lambda g: (g[-1]["date"], g[-1]["id"]), reverse=True)


def rice_size(label: str, item_size: str) -> str:
    for s in RICE_SIZES:
        if s in label:
            return s
    for s in RICE_SIZES:
        if s in (item_size or ""):
            return s
    return "サイズ不明"


def rice_rows(items: list[dict]) -> list[dict]:
    """ライス(ご飯)だけを量った部位。タレ・具・福神漬などと一緒に量ったものは除く。"""
    rows = []
    for it in items:
        for p in it["parts"]:
            label = p["label"]
            if not p.get("net_g") or not any(w in label for w in RICE_WORDS) or RICE_EXCLUDE.search(label):
                continue
            rows.append({"item": it, "label": label, "size": rice_size(label, it.get("size", "")),
                         "net_g": int(p["net_g"]), "container": p.get("container") or ""})
    return rows
