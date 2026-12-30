#!/usr/bin/env python3
"""data/items.json から docs/ 一式を生成する静的サイトジェネレータ(食べ物の重さポチ omosa.netaful.jp)。

100均ポチ・キャンペーンポチの骨格(ページ外枠・CSS・広告枠・検索・パンくず・sitemap・robots・feed.json)を踏襲。
ページ: トップ・商品ごとの個別ページ(/items/<記録ID>/)・ジャンル別(重い順 /genre/<slug>/・100円あたり順 /genre/<slug>/yen/)・
全体の重い順(/ranking/heavy/)・100円あたり順(/ranking/yen/)・同じ商品の再販比較(/history/)・ライスの重さ(/rice/)・
チェーン別(/chain/<slug>/)・検索・このサイトについて。

載せるのは記事から取り出した値(重さ・容器の重さ・価格・サイズ)と元記事のURL・日付だけ。記事の本文・写真・感想は載せない。
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import model as m  # noqa: E402
from fileio import atomic_write_text  # noqa: E402

CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
JST = datetime.timezone(datetime.timedelta(hours=9))
DOCS = ROOT / "docs"

SERIES_INDEX_HTML = (
    '<nav class="sites"><span class="lbl">ポチシリーズ一覧：</span>\n'
    '<a href="https://pochi.netaful.jp/">ポチフル</a>\n</nav>'
)

AI_TRAINING_BOTS = ["GPTBot", "CCBot", "Google-Extended", "Applebot-Extended", "anthropic-ai", "ClaudeBot",
                    "Bytespider", "meta-externalagent", "cohere-training-data-crawler", "Diffbot", "Omgilibot"]

CONTAINER_NOTE = "容器・袋・皿などの重さは記事の表記どおりで、中身の重さには含みません。"
PARTS_SUM_MARK = "部位の合計"


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def safe_http_url(url) -> str:
    if not isinstance(url, str):
        return ""
    u = url.strip()
    return u if re.match(r"https?://", u, re.I) and not re.search(r"[\x00-\x20]", u) else ""


def site_url() -> str:
    return CONFIG.get("site_url", "")


ASSET_SRC = ROOT / "static" / "assets"  # アイコン・OGP画像(scripts/make_assets.py で作る)。生成時に docs/assets/ へ写す
IMAGE_PREFIX = "https://netaful.jp/wp-content/uploads/"  # 商品写真は自サイト(ネタフル)の記事写真だけ(2026-12-30マサト判断)


def has_asset(name: str) -> bool:
    return (ASSET_SRC / name).is_file()


def item_image(item: dict) -> str:
    """記事の写真のURL。ネタフルの画像以外は使わない(空文字)。"""
    u = safe_http_url(item.get("image"))
    return u if u.startswith(IMAGE_PREFIX) else ""


# ---------------------------------------------------------------------------
# データの見せ方
# ---------------------------------------------------------------------------

def jp_date(s: str) -> str:
    d = datetime.date.fromisoformat(s[:10])
    return f"{d.year}年{d.month}月{d.day}日"


def item_path(item: dict) -> str:
    return f"items/{item['id']}/"


def chain_info(item_or_key) -> dict:
    key = item_or_key["chain"] if isinstance(item_or_key, dict) else item_or_key
    return CONFIG["chains"].get(key) or {"name": key, "short": key, "slug": None}


def genre_map() -> dict[str, dict]:
    return {g["slug"]: g for g in CONFIG["genres"]}


def display_name(item: dict) -> str:
    """「セブン 手巻おにぎり 紅しゃけ」「松屋 どっさり牛皿定食（ライス特盛）」"""
    size = f"（{item['size']}）" if item.get("size") else ""
    return f"{chain_info(item)['short']} {item['product']}{size}"


def page_title(item: dict) -> str:
    """個別ページの <title>。依頼の型「（チェーン名）（商品名）は何グラム？重さ○○g（実測）レビュー」そのまま。"""
    return f"{display_name(item)}は何グラム？重さ{m.weight_headline(item)}（実測）レビュー"


def sort_new(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda it: (it["date"], it["id"]), reverse=True)


def sort_heavy(items: list[dict]) -> list[dict]:
    return sorted((it for it in items if m.weight_g(it) is not None),
                  key=lambda it: (-m.weight_g(it), it["date"], it["id"]))


def sort_yen(items: list[dict]) -> list[dict]:
    return sorted((it for it in items if m.per100yen(it) is not None),
                  key=lambda it: (-m.per100yen(it), it["date"], it["id"]))


def g_text(v) -> str:
    return f"{int(v):,}g" if v else "－"


def per100_text(item: dict) -> str:
    v = m.per100yen(item)
    return f"{v:.1f}g" if v is not None else "－"


# ---------------------------------------------------------------------------
# CSS・広告・外枠
# ---------------------------------------------------------------------------

CSS = """
:root { --bg: #f8f7f5; --card: #ffffff; --text: #1f1d1b; --muted: #67625d; --accent: __ACCENT__; --line: #e6e1dc; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #161412; --card: #201d1a; --text: #ece8e4; --muted: #a39d97; --line: #3a3531; --accent: __ACCENT_DARK__; }
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: var(--bg); color: var(--text); font-family: "Hiragino Sans", "Noto Sans JP", sans-serif; line-height: 1.6; }
a { color: inherit; }
header { padding: 24px 16px 12px; max-width: 980px; margin: 0 auto; }
header h1 a, header .site-title a { text-decoration: none; font-size: 22px; display: inline-flex; align-items: center; gap: 8px; }
header .site-title { font-size: 2em; font-weight: 700; }
header p { color: var(--muted); font-size: 13px; margin-top: 4px; }
nav.gnav { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
nav.gnav a { text-decoration: none; padding: 5px 12px; border-radius: 999px; border: 1px solid var(--line);
  background: var(--card); font-size: 13px; }
nav.gnav a:hover { border-color: var(--accent); }
nav.crumbs { font-size: 12px; color: var(--muted); margin-top: 8px; }
nav.crumbs a { text-decoration: none; color: var(--accent); }
.sites { margin-top: 10px; display: flex; gap: 8px; flex-wrap: wrap; align-items: baseline; }
.sites .lbl { font-size: 12px; color: var(--muted); }
.sites a { font-size: 12px; padding: 3px 10px; border-radius: 999px; border: 1px solid var(--line);
  background: var(--card); text-decoration: none; }
main { max-width: 980px; margin: 0 auto; padding: 8px 16px 48px; }
h2, h1.pt { font-size: 18px; padding-left: 10px; border-left: 4px solid var(--accent); margin: 24px 0 12px; }
.lead { color: var(--muted); font-size: 13px; margin: 4px 0 10px; }
.grid { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }
.item { display: block; background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 12px;
  text-decoration: none; }
.item:hover { border-color: var(--accent); }
.item .t { font-size: 14px; font-weight: 600; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden; }
.item .w { margin-top: 4px; font-size: 15px; font-weight: 700; color: var(--accent); }
.item .meta { font-size: 11px; color: var(--muted); }
.more { margin: 14px 0; font-size: 14px; }
.more a { color: var(--accent); }
.tabs { display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0 12px; }
.tabs a, .tabs span { padding: 6px 12px; border-radius: 8px; border: 1px solid var(--line); background: var(--card);
  font-size: 13px; text-decoration: none; }
.tabs span { border-color: var(--accent); font-weight: 700; }
.monthlist { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
.monthlist a { text-decoration: none; padding: 8px 12px; background: var(--card); border: 1px solid var(--line);
  border-radius: 8px; font-size: 13px; }
.monthlist a:hover { border-color: var(--accent); }
.monthlist .n { color: var(--muted); font-size: 12px; margin-left: 6px; }
.tablewrap { overflow-x: auto; background: var(--card); border: 1px solid var(--line); border-radius: 10px; }
table.list { width: 100%; border-collapse: collapse; font-size: 13px; }
table.list th, table.list td { border-bottom: 1px solid var(--line); text-align: left; padding: 7px 8px; vertical-align: top; }
table.list th { color: var(--muted); font-weight: 500; white-space: nowrap; background: var(--bg); }
table.list td.num, table.list td.d, table.list td.r { white-space: nowrap; }
table.list td.num { text-align: right; }
table.list td.w { font-weight: 700; }
table.list a { color: var(--accent); text-decoration: none; }
.detail { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 20px; margin-top: 12px; }
.detail h1 { font-size: 20px; }
.detail .photo { margin: 12px 0 4px; max-width: 560px; }
.detail .photo img { display: block; width: 100%; height: auto; border-radius: 8px; background: var(--line); }
.detail .photo figcaption { font-size: 11px; color: var(--muted); margin-top: 4px; }
header .site-title img, header h1 img { width: 44px; height: 44px; }
.detail .big { font-size: 30px; font-weight: 700; color: var(--accent); margin-top: 10px; }
.detail .big small { font-size: 13px; color: var(--muted); font-weight: 400; margin-left: 6px; }
.detail h2 { margin: 18px 0 6px; font-size: 15px; padding: 0; border: 0; }
.detail table.facts { border-collapse: collapse; font-size: 13px; margin-top: 10px; max-width: 560px; width: 100%; }
.detail table.facts th, .detail table.facts td { border-bottom: 1px solid var(--line); text-align: left; padding: 6px 4px; }
.detail table.facts th { color: var(--muted); font-weight: 500; width: 38%; }
.detail .note { font-size: 12px; color: var(--muted); margin-top: 8px; }
.detail a { color: var(--accent); }
.detail .tablewrap { border: 0; border-radius: 0; }
.official { display: inline-block; margin-top: 12px; padding: 8px 16px; border-radius: 8px; border: 1px solid var(--accent);
  text-decoration: none; font-size: 14px; }
.series { margin-top: 18px; }
.series h3 { font-size: 15px; margin-bottom: 6px; }
.series h3 a { color: var(--accent); text-decoration: none; }
.searchbox { margin: 12px 0; }
.searchbox input { width: 100%; font-size: 15px; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--line);
  background: var(--card); color: var(--text); font-family: inherit; }
#search-status { font-size: 12px; color: var(--muted); margin: 6px 0; }
.about-body p { margin-top: 10px; font-size: 14px; }
.about-body a { color: var(--accent); }
.about { max-width: 980px; margin: 40px auto 0; padding: 20px 16px 0; border-top: 1px solid var(--line);
  color: var(--muted); font-size: 13px; line-height: 1.9; }
.about h2 { font-size: 14px; border-left-width: 3px; margin-bottom: 8px; color: var(--text); }
.about a { color: var(--accent); }
.empty { color: var(--muted); font-size: 14px; padding: 12px 0; }
footer { max-width: 980px; margin: 0 auto; padding: 16px; color: var(--muted); font-size: 12px; border-top: 1px solid var(--line); }
footer a { color: inherit; }
/* 手動のAdSense広告枠。設定が空の間は何も出力しない(width:100%必須、未充填は畳む) */
.ad-slot { width: 100%; max-width: 960px; margin: 16px auto; background: var(--card); border: 1px solid var(--line);
  border-radius: 10px; padding: 12px; text-align: center; }
.ad-slot:has(ins[data-ad-status="unfilled"]) { display: none; }
.grid > .ad-slot { max-width: none; margin: 0; }
"""


def build_css() -> str:
    return (CSS.replace("__ACCENT__", CONFIG.get("site_accent") or "#8D5A2B")
            .replace("__ACCENT_DARK__", CONFIG.get("site_accent_dark") or "#E0B88F"))


ADS_EVERY = 12
ADS_MAX_PER_GRID = 3


def render_ad_slot() -> str:
    """手動設置のディスプレイ広告。adsense_client_id / adsense_ad_slot のどちらかが空なら何も出さない。"""
    ad_slot = CONFIG.get("adsense_ad_slot", "")
    adsense_id = CONFIG.get("adsense_client_id", "")
    if not ad_slot or not adsense_id:
        return ""
    return f"""<div class="ad-slot">
<ins class="adsbygoogle" style="display:block" data-ad-client="{esc(adsense_id)}" data-ad-slot="{esc(ad_slot)}"
     data-ad-format="rectangle" data-full-width-responsive="true"></ins>
</div>"""


AD_JS = """
<script>
function syncAds() {
  document.querySelectorAll("ins[data-ad-slot]").forEach(function (ins) {
    if (ins.dataset.pushed) return;
    if (ins.offsetParent === null) { ins.classList.remove("adsbygoogle"); return; }
    ins.classList.add("adsbygoogle");
    ins.dataset.pushed = "1";
    (window.adsbygoogle = window.adsbygoogle || []).push({});
  });
}
syncAds();
</script>
"""


def disclosure_text() -> str:
    """フッター開示文(ポチ共通の統一文。2026-11-23)。実際に使っているものだけを書く。"""
    ads = bool(CONFIG.get("adsense_client_id"))
    ga = bool(CONFIG.get("ga_measurement_id"))
    if ads and ga:
        return "当サイトはGoogle AdSenseを掲載し、Googleアナリティクスを使っています。いずれもCookieを使うことがあります。"
    if ga:
        return "Googleアナリティクス（Cookie）を利用しています。"
    if ads:
        return "当サイトはGoogle AdSenseを掲載しています。Cookieを使うことがあります。"
    return ""


GNAV = ('<nav class="gnav"><a href="/">トップ</a><a href="/ranking/heavy/">重い順</a><a href="/ranking/yen/">100円あたり</a>'
        '<a href="/genre/">ジャンル別</a><a href="/rice/">ライスの重さ</a><a href="/history/">再販比較</a>'
        '<a href="/chain/">チェーン別</a><a href="/search/">検索</a><a href="/about/">このサイトについて</a></nav>')


def page_shell(title: str, description: str, body: str, path: str, extra_head: str = "",
               header_ad: bool = False, is_top: bool = False, exact_title: bool = False, og_image: str = "") -> str:
    """exact_title=True のときはサイト名を付けずに title をそのまま <title> にする(個別ページ。依頼の型どおり)。
    og_image を渡すと、その画像(商品ページでは記事の写真)を og:image にする。無ければサイト共通の ogp.jpg。"""
    canonical = site_url() + path
    if exact_title:
        full_title = esc(title)
    elif title != CONFIG["site_title"]:
        full_title = f'{esc(title)}｜{esc(CONFIG["site_title"])}'
    else:
        full_title = esc(CONFIG.get("top_title") or title)
    ga_id = CONFIG.get("ga_measurement_id")
    ga_tag = ""
    if ga_id:  # 未設定(空)の間はタグを出さない
        ga_tag = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={esc(ga_id)}"></script>\n'
                  "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
                  f"gtag('js',new Date());gtag('config','{esc(ga_id)}');</script>")
    adsense_id = CONFIG.get("adsense_client_id", "")
    adsense_tag = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/'
                   f'adsbygoogle.js?client={esc(adsense_id)}" crossorigin="anonymous"></script>' if adsense_id else "")
    ad_js = AD_JS if adsense_id and CONFIG.get("adsense_ad_slot") else ""
    header_ad_html = render_ad_slot() if header_ad else ""

    icon_tags = []
    if has_asset("favicon.png"):
        icon_tags.append('<link rel="icon" type="image/png" sizes="96x96" href="/assets/favicon.png">')
    if has_asset("apple-touch-icon.png"):
        icon_tags.append('<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">')
    ogp_tags = []
    if og_image:
        ogp_tags = [f'<meta property="og:image" content="{esc(og_image)}">',
                    '<meta name="twitter:card" content="summary_large_image">']
    elif has_asset("ogp.jpg"):
        ogp_tags = [f'<meta property="og:image" content="{esc(site_url())}assets/ogp.jpg">',
                    '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
                    '<meta name="twitter:card" content="summary_large_image">']

    related = CONFIG.get("related_sites") or []
    links = "\n".join(f'<a href="{esc(s["url"])}">{esc(s["name"])}'
                      + (f'<span class="lbl"> {esc(s["desc"])}</span>' if s.get("desc") else "") + "</a>"
                      for s in related)
    related_html = f'<nav class="sites"><span class="lbl">関連サイト</span>\n{links}\n</nav>' if related else ""
    disclosure = disclosure_text()
    logo = '<img src="/assets/logo.png" alt="" width="44" height="44">' if has_asset("logo.png") else ""
    site_name = f'<a href="/">{logo}{esc(CONFIG["site_title"])}</a>'
    site_head = f"<h1>{site_name}</h1>" if is_top else f'<div class="site-title">{site_name}</div>'
    src = safe_http_url(CONFIG.get("source_url"))

    out = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{full_title}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
{ga_tag}
{adsense_tag}
{chr(10).join(icon_tags)}
<meta property="og:type" content="website">
<meta property="og:title" content="{full_title}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:site_name" content="{esc(CONFIG['site_title'])}">
<meta property="og:locale" content="ja_JP">
{chr(10).join(ogp_tags)}
<style>{build_css()}</style>
{extra_head}
</head>
<body>
<header>
{site_head}
<p>{esc(CONFIG["site_tagline"])}</p>
{GNAV}
</header>
{header_ad_html}
<main>
{body}
</main>
<footer>
重さは<a href="{esc(src)}">{esc(CONFIG["source_name"])}</a>のレビュー記事で実際に量った値（実測）で、公式の内容量ではありません。{esc(CONTAINER_NOTE)}価格・量は時期や店舗によって変わります。
当サイトは各チェーン・メーカーとは関係のない非公式サイトです。
{disclosure}
｜ <a href="/about/">このサイトについて</a>
{related_html}
{SERIES_INDEX_HTML}
</footer>
{ad_js}
</body>
</html>
"""
    if adsense_id:
        out = re.sub(r'<a (?![^>]*data-google-vignette)', '<a data-google-vignette="false" ', out)
    return out


def breadcrumb_ld(crumbs: list[tuple[str, str]]) -> str:
    data = {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": site_url() + p}
                                for i, (n, p) in enumerate(crumbs, 1)]}
    return ('<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
            + "</script>")


def breadcrumb_nav(crumbs: list[tuple[str, str]]) -> str:
    parts = [f'<a href="/{esc(p)}">{esc(n)}</a>' for n, p in crumbs[:-1]]
    if crumbs:
        parts.append(f'<span aria-current="page">{esc(crumbs[-1][0])}</span>')
    return '<nav class="crumbs" aria-label="パンくずリスト">' + " &gt; ".join(parts) + "</nav>"


def list_page(title: str, h1: str, description: str, path: str, crumbs, body: str, lead: str = "") -> str:
    lead_html = f'<p class="lead">{esc(lead)}</p>' if lead else ""
    inner = f'<h1 class="pt">{esc(h1)}</h1>\n{breadcrumb_nav(crumbs)}\n{lead_html}\n{body}'
    return page_shell(title, description, inner, path, extra_head=breadcrumb_ld(crumbs), header_ad=True)


# ---------------------------------------------------------------------------
# 部品
# ---------------------------------------------------------------------------

def render_card(item: dict) -> str:
    p100 = m.per100yen(item)
    sub = (f"（{PARTS_SUM_MARK}）" if m.is_parts_sum(item) else "") + (f"・100円あたり{p100:.1f}g" if p100 is not None else "")
    return f"""<a class="item" href="/{item_path(item)}">
<div class="meta">{esc(chain_info(item)['name'])}・記事 {esc(jp_date(item['date']))}</div>
<div class="t">{esc(item['product'])}{esc('（' + item['size'] + '）' if item.get('size') else '')}</div>
<div class="w">{esc(m.weight_headline(item))}<span class="meta">{esc(sub)}</span></div></a>"""


def render_grid(items: list[dict]) -> str:
    parts, ads = [], 0
    for i, it in enumerate(items):
        if i and i % ADS_EVERY == 0 and ads < ADS_MAX_PER_GRID:
            slot = render_ad_slot()
            if slot:
                parts.append(slot)
                ads += 1
        parts.append(render_card(it))
    return '<div class="grid">\n' + "\n".join(parts) + "\n</div>"


def render_table(items: list[dict], rank: bool = True, show_chain: bool = True) -> str:
    """一覧表。重さ(中身)・価格・100円あたり・記事の日付。"""
    rows = []
    for i, it in enumerate(items, 1):
        name = f'<a href="/{item_path(it)}">{esc(it["product"])}</a>'
        chain = f'<td>{esc(chain_info(it)["short"])}</td>' if show_chain else ""
        w = m.weight_g(it)
        wcell = g_text(w) if w is not None else esc(m.weight_headline(it))
        if w is not None and m.is_parts_sum(it):
            wcell += f'<br><small>{PARTS_SUM_MARK}</small>'
        rows.append(f'<tr>{f"<td class=r>{i}</td>" if rank else ""}{chain}<td>{name}</td><td>{esc(m.rice_size_text(it))}</td>'
                    f'<td class="num w">{wcell}</td><td class="num">{esc(m.price_text(it))}</td>'
                    f'<td class="num">{per100_text(it)}</td><td class="d">{esc(it["date"])}</td></tr>')
    head = (("<th>順位</th>" if rank else "") + ("<th>チェーン</th>" if show_chain else "")
            + "<th>商品</th><th>サイズ</th><th>重さ（中身）</th><th>価格</th><th>100円あたり</th><th>記事の日付</th>")
    return (f'<div class="tablewrap"><table class="list"><thead><tr>{head}</tr></thead>\n<tbody>\n'
            + "\n".join(rows) + "\n</tbody></table></div>")


def render_tabs(cur: str, links: list[tuple[str, str, str]]) -> str:
    out = []
    for key, label, href in links:
        out.append(f"<span>{esc(label)}</span>" if key == cur else f'<a href="{esc(href)}">{esc(label)}</a>')
    return '<div class="tabs">' + "".join(out) + "</div>"


# ---------------------------------------------------------------------------
# 個別ページ
# ---------------------------------------------------------------------------

def render_parts_table(item: dict) -> str:
    rows = []
    for p in item["parts"]:
        label = (p["label"] or "全体") + ("（上の部位の内数）" if p.get("inner") else "")
        net = g_text(p.get("net_g")) if p.get("net_g") else "不明"
        if p.get("net_derived"):
            net += "（容器込み−容器）"
        rows.append(f'<tr><td>{esc(label)}</td><td class="num w">{esc(net)}</td>'
                    f'<td>{esc(p.get("container") or "－")}</td><td class="num">{g_text(p.get("gross_g"))}</td></tr>')
    return ('<div class="tablewrap"><table class="list"><thead><tr><th>部位</th><th>中身の重さ</th><th>容器など</th>'
            '<th>容器込み</th></tr></thead><tbody>\n' + "\n".join(rows) + "\n</tbody></table></div>")


def weight_basis_text(item: dict) -> str:
    t = item.get("total")
    if m.weight_g(item) is None:
        if m.gross_only_g(item) is not None:
            return "記事には容器込みの重さだけが書かれていて、中身の重さは分かりません。重い順・100円あたりの比較には入れていません。"
        return "記事では部位ごとに量っていて、商品全体の中身の重さは書かれていません。重い順・100円あたりの比較には入れていません。"
    if t and t.get("basis") == "net":
        return "比較に使う重さは、記事に書かれた中身の合計です。"
    if m.is_parts_sum(item):
        size = m.rice_size_text(item)
        return ("比較に使う重さは、部位ごとに量った中身の重さを足した合計です（記事には合計が書かれていません。内数の部位は足していません）。"
                f"実際に食べた量としての重さなので、ライスの大きさ（{size or 'サイズの記載なし'}）で変わります。")
    if m.derived_parts(item):
        p = m.derived_parts(item)[0]
        return (f"記事には{p.get('gross') or '容器込み'}の重さ（{g_text(p.get('gross_g'))}）が書かれています。"
                f"比較に使う中身の重さは、そこから{p.get('container')}を引いた値です。")
    if len(item["parts"]) > 1:
        return "比較に使う重さは、盛り付けた状態で量った値です。部位ごとの値は内訳として載せています。"
    return ""


def render_item_page(item: dict, series: list[dict] | None, by_genre: dict[str, list[dict]]) -> str:
    gm = genre_map()
    ci = chain_info(item)
    w = m.weight_g(item)
    p100 = m.per100yen(item)
    title = page_title(item)
    rows = [("チェーン", ci["name"]), ("商品名", item["product"])]
    if m.rice_size_text(item):
        rows.append(("サイズ", m.rice_size_text(item)))
    rows.append(("重さ（中身）", (g_text(w) + (f"（{PARTS_SUM_MARK}）" if m.is_parts_sum(item) else ""))
                 if w is not None else m.weight_headline(item)))
    t = item.get("total")
    if t and t.get("basis") == "gross":
        rows.append(("容器込みの合計", g_text(t["g"])))
    rows.append(("価格", m.price_text(item)))
    rows.append(("100円あたりの重さ", f"{p100:.1f}g" if p100 is not None else "－（比較できる価格・重さが無い）"))
    rows.append(("量った記事の日付", jp_date(item["date"])))
    facts = "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in rows)
    genres = [gm[g] for g in item.get("genres") or [] if g in gm]
    crumbs = [("トップ", "")]
    if genres:
        crumbs.append((genres[0]["label"], f"genre/{genres[0]['slug']}/"))
    crumbs.append((display_name(item), item_path(item)))

    big = (f'<p class="big">{esc(g_text(w))}<small>中身の重さ（実測）</small></p>' if w is not None
           else f'<p class="big" style="font-size:20px">{esc(m.weight_headline(item))}<small>実測</small></p>')
    img = item_image(item)
    photo = (f'<figure class="photo"><img src="{esc(img)}" alt="{esc(display_name(item))}" decoding="async">'
             f'<figcaption>写真：{esc(CONFIG["source_name"])}のレビュー記事より</figcaption></figure>') if img else ""
    parts = [f'<div class="detail"><h1>{esc(title)}</h1>', breadcrumb_nav(crumbs), photo, big,
             f'<table class="facts">{facts}</table>']
    basis = weight_basis_text(item)
    if len(item["parts"]) > 1 or any(p.get("container") or p.get("gross_g") for p in item["parts"]):
        parts.append("<h2>部位ごとの重さ</h2>" + render_parts_table(item))
    if basis:
        parts.append(f'<p class="note">{esc(basis)}</p>')
    parts.append(f'<p class="note">{esc(CONTAINER_NOTE)}</p>')
    url = safe_http_url(item.get("url"))
    if url:
        parts.append(f'<a class="official" href="{esc(url)}" target="_blank" rel="noopener">'
                     f'{esc(CONFIG["source_name"])}のレビュー記事を読む（写真・感想）</a>')
    parts.append("</div>")

    if series:
        parts.append(f'<h2>同じ商品の過去の重さ（{len(series)}回）</h2>')
        parts.append(render_series_table(series, current_id=item["id"]))
    for g in genres:
        ranked = sort_heavy(by_genre.get(g["slug"], []))
        if w is not None and ranked:
            pos = next((i for i, x in enumerate(ranked, 1) if x["id"] == item["id"]), None)
            if pos:
                parts.append(f'<p class="more">{esc(g["label"])}の中で重い順 {pos}位／{len(ranked)}件 ｜ '
                             f'<a href="/genre/{g["slug"]}/">{esc(g["label"])}の重さを比べる</a></p>')
                continue
        parts.append(f'<p class="more"><a href="/genre/{g["slug"]}/">{esc(g["label"])}の重さを比べる</a></p>')
    if ci.get("slug"):
        parts.append(f'<p class="more"><a href="/chain/{ci["slug"]}/">{esc(ci["name"])}の重さ一覧</a></p>')

    desc = (f"{ci['name']}の{item['product']}{'（' + item['size'] + '）' if item.get('size') else ''}の重さを実際に量りました。"
            f"重さ{m.weight_headline(item)}、価格{m.price_text(item)}"
            + (f"、100円あたり{p100:.1f}g" if p100 is not None else "") + f"（{jp_date(item['date'])}の記事）。")
    return page_shell(title, desc[:160], "\n".join(parts), item_path(item),
                      extra_head=breadcrumb_ld(crumbs), header_ad=True, exact_title=True, og_image=img)


def render_series_table(group: list[dict], current_id: str | None = None) -> str:
    rows = []
    prev_w = None
    for it in group:
        w = m.weight_g(it)
        diff = ""
        if w is not None and prev_w is not None:
            d = w - prev_w
            diff = f"{d:+d}g"
        if w is not None:
            prev_w = w
        name = esc(it["product"]) if it["id"] == current_id else f'<a href="/{item_path(it)}">{esc(it["product"])}</a>'
        if it["id"] == current_id:
            name += "（このページ）"
        wcell = g_text(w) if w is not None else esc(m.weight_headline(it))
        rows.append(f'<tr><td class="d">{esc(it["date"])}</td><td>{name}</td><td>{esc(m.rice_size_text(it))}</td>'
                    f'<td class="num w">{wcell}</td><td class="num">{esc(diff)}</td>'
                    f'<td class="num">{esc(m.price_text(it))}</td><td class="num">{per100_text(it)}</td></tr>')
    return ('<div class="tablewrap"><table class="list"><thead><tr><th>記事の日付</th><th>商品</th><th>サイズ</th>'
            '<th>重さ（中身）</th><th>前回との差</th><th>価格</th><th>100円あたり</th></tr></thead><tbody>\n'
            + "\n".join(rows) + "\n</tbody></table></div>")


# ---------------------------------------------------------------------------
# 一覧ページ
# ---------------------------------------------------------------------------

RANK_NOTE = ("重さは中身の値（実測）。定食などで部位ごとに量った記録は、部位の合計（実際に食べた量）で入れています。"
             "ライスの大きさ（並盛・大盛・特盛）で重さが変わるので、サイズ欄と合わせて見てください。"
             "全体の重さが分からない記録（一部の部位だけを量ったもの・容器込みの重さしか分からないもの）は入れていません。"
             "100円あたりは税込の通常価格（記事が税抜の表記なら税込に直した価格）で計算し、割引後の支払額だけの記録は入れていません。")


def genre_tabs(g: dict, cur: str) -> str:
    return render_tabs(cur, [("heavy", "重い順", f"/genre/{g['slug']}/"),
                             ("yen", "100円あたりの重さ順", f"/genre/{g['slug']}/yen/"),
                             ("new", "新しい記事順", f"/genre/{g['slug']}/new/")])


def render_genre(g: dict, items: list[dict], mode: str) -> str:
    base = f"genre/{g['slug']}/"
    crumbs = [("トップ", ""), ("ジャンル別", "genre/"), (g["label"], base)]
    if mode == "heavy":
        rows, path = sort_heavy(items), base
        title = f"{g['title']}ランキング｜重い順（実測）"
        h1 = f"{g['label']}の重さ 重い順（{len(rows)}件）"
        desc = f"{g['label']}は何グラム？コンビニ・チェーン店の{g['label']}を実際に量った重さを、重い順に比べられます。"
        unranked = [it for it in sort_new(items) if m.weight_g(it) is None]
    elif mode == "yen":
        rows, path = sort_yen(items), base + "yen/"
        crumbs.append(("100円あたり", path))
        title = f"{g['title']}｜100円あたりの重さランキング（実測）"
        h1 = f"{g['label']} 100円あたりの重さ順（{len(rows)}件）"
        desc = f"コンビニ・チェーン店の{g['label']}を、実測の重さと価格から100円あたりの重さで比べたランキング。"
        unranked = []
    else:
        rows, path = sort_new(items), base + "new/"
        crumbs.append(("新しい記事順", path))
        title = f"{g['title']}｜新しい記事順（実測）"
        h1 = f"{g['label']}の重さ 新しい記事順（{len(rows)}件）"
        desc = f"コンビニ・チェーン店の{g['label']}を実際に量った重さの記録を、新しい記事順に並べた一覧。"
        unranked = []
    body = genre_tabs(g, mode) + (render_table(rows, rank=(mode != "new")) if rows
                                  else '<p class="empty">比べられる記録がまだありません。</p>')
    if unranked:
        body += (f'<h2>比較に入らない記録（{len(unranked)}件）</h2><p class="lead">一部の部位の重さだけ、'
                 'または容器込みの重さだけが分かる記録です。</p>' + render_table(unranked, rank=False))
    return list_page(title, h1, desc, path, crumbs, body, lead=RANK_NOTE)


def render_genre_index(by_genre: dict[str, list[dict]]) -> str:
    links = "\n".join(f'<a href="/genre/{g["slug"]}/">{esc(g["label"])}<span class="n">{len(by_genre.get(g["slug"], []))}件</span></a>'
                      for g in CONFIG["genres"] if by_genre.get(g["slug"]))
    crumbs = [("トップ", ""), ("ジャンル別", "genre/")]
    return list_page("ジャンル別の重さ", "ジャンル別の重さ", "おにぎり・弁当・牛丼・定食・ハンバーグなど、ジャンルごとに実測の重さを比べられます。",
                     "genre/", crumbs, f'<div class="monthlist">{links}</div>',
                     lead="1つの商品が複数のジャンルに入ることがあります（例：ハンバーグ定食は「定食」と「ハンバーグ」）。")


def render_ranking(items: list[dict], mode: str) -> str:
    n = int(CONFIG.get("ranking_rows", 300))
    tabs = render_tabs(mode, [("heavy", "重い順", "/ranking/heavy/"), ("yen", "100円あたりの重さ順", "/ranking/yen/")])
    if mode == "heavy":
        rows = sort_heavy(items)
        crumbs = [("トップ", ""), ("重い順", "ranking/heavy/")]
        return list_page("重い順ランキング（全ジャンル・実測）", f"重い順ランキング（{len(rows)}件）",
                         "コンビニ・チェーン店のメニューを、実際に量った中身の重さで重い順に並べたランキング。",
                         "ranking/heavy/", crumbs, tabs + render_table(rows[:n]), lead=RANK_NOTE)
    rows = sort_yen(items)
    crumbs = [("トップ", ""), ("100円あたりの重さ順", "ranking/yen/")]
    return list_page("100円あたりの重さランキング（全ジャンル・実測）", f"100円あたりの重さ順（{len(rows)}件）",
                     "実測の重さと価格から、100円で何グラム食べられるかを比べたランキング。コスパの目安に。",
                     "ranking/yen/", crumbs, tabs + render_table(rows[:n]), lead=RANK_NOTE)


def render_history(groups: list[list[dict]]) -> str:
    blocks = []
    for g in groups:
        last = g[-1]
        ci = chain_info(last)
        ws = [m.weight_g(x) for x in g if m.weight_g(x) is not None]
        rng = f"（{min(ws)}g〜{max(ws)}g）" if len(ws) >= 2 else ""
        blocks.append(f'<section class="series"><h3><a href="/{item_path(last)}">{esc(ci["short"])} {esc(last["product"])}</a>'
                      f' <span class="lead">{len(g)}回{esc(rng)}</span></h3>{render_series_table(g)}</section>')
    crumbs = [("トップ", ""), ("再販比較", "history/")]
    return list_page("同じ商品の再販比較（重さの変化）", f"同じ商品の再販比較（{len(groups)}商品）",
                     "再販・復活した同じ商品を量り直した記録を時系列で並べ、重さの変化を比べられます。",
                     "history/", crumbs, "\n".join(blocks) or '<p class="empty">まだありません。</p>',
                     lead=("同じチェーンの同じ商品名（表記ゆれは寄せています）を2回以上量った記録を、古い順に並べています。"
                           "サイズが違う記録も同じ表に入るので、サイズ欄を見て比べてください。前回との差は、中身の重さが分かる記録どうしの差です。"))


def render_rice(rows: list[dict]) -> str:
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        by[(r["item"]["chain"], r["size"])].append(r)
    order = {s: i for i, s in enumerate(m.RICE_SIZES + ("サイズ不明",))}
    keys = sorted(by, key=lambda k: (-len([r for r in rows if r["item"]["chain"] == k[0]]), k[0], order.get(k[1], 99)))
    summary = []
    for k in keys:
        rs = by[k]
        vals = [r["net_g"] for r in rs]
        avg = f"{sum(vals) / len(vals):.0f}g（{len(vals)}件の単純平均・参考）" if len(vals) >= 2 else "－"
        summary.append(f'<tr><td>{esc(chain_info(k[0])["short"])}</td><td>{esc(k[1])}</td><td class="num">{len(vals)}</td>'
                       f'<td class="num">{min(vals)}g</td><td class="num">{max(vals)}g</td><td class="num">{esc(avg)}</td></tr>')
    detail = []
    for r in sorted(rows, key=lambda r: (r["item"]["chain"], order.get(r["size"], 99), r["item"]["date"]), reverse=False):
        it = r["item"]
        detail.append(f'<tr><td>{esc(chain_info(it)["short"])}</td><td>{esc(r["size"])}</td>'
                      f'<td><a href="/{item_path(it)}">{esc(it["product"])}</a></td><td>{esc(r["label"])}</td>'
                      f'<td class="num w">{r["net_g"]}g</td><td>{esc(r["container"] or "－")}</td><td class="d">{esc(it["date"])}</td></tr>')
    body = ('<h2>チェーン・サイズ別のまとめ</h2><div class="tablewrap"><table class="list"><thead><tr><th>チェーン</th><th>サイズ</th>'
            '<th>件数</th><th>最小</th><th>最大</th><th>平均</th></tr></thead><tbody>\n' + "\n".join(summary)
            + '\n</tbody></table></div>'
            + '<h2>量った記録（全件）</h2><div class="tablewrap"><table class="list"><thead><tr><th>チェーン</th><th>サイズ</th>'
            '<th>一緒に頼んだ商品</th><th>記事での呼び方</th><th>ライスの重さ</th><th>容器など</th><th>記事の日付</th></tr></thead><tbody>\n'
            + "\n".join(detail) + "\n</tbody></table></div>")
    crumbs = [("トップ", ""), ("ライスの重さ", "rice/")]
    return list_page("定食・カレーのライスは何グラム？並盛・大盛・特盛の重さ（実測）",
                     f"ライス（ご飯）の重さ　並盛・大盛・特盛（{len(rows)}件）",
                     "松屋・松のや・かつやなどの定食やカレーのライスを、並盛・大盛・特盛ごとに実際に量った重さ。件数・最小・最大つき。",
                     "rice/", crumbs, body,
                     lead=("定食などでライスだけを別に量った記録です。タレや具と一緒に量ったものは入れていません。"
                           "同じサイズでも盛りによって重さが違うので、平均は件数と合わせて参考にしてください。"))


def render_chain_index(by_chain: dict[str, list[dict]]) -> str:
    keys = sorted(by_chain, key=lambda k: -len(by_chain[k]))
    links = "\n".join(f'<a href="/chain/{chain_info(k)["slug"]}/">{esc(chain_info(k)["name"])}<span class="n">{len(by_chain[k])}件</span></a>'
                      for k in keys if chain_info(k).get("slug"))
    crumbs = [("トップ", ""), ("チェーン別", "chain/")]
    return list_page("チェーン別の重さ", "チェーン別の重さ", "セブン-イレブン・ファミマ・ローソン・松屋・すき家などチェーンごとの実測の重さ。",
                     "chain/", crumbs, f'<div class="monthlist">{links}</div>')


def render_chain(key: str, items: list[dict]) -> str:
    ci = chain_info(key)
    path = f"chain/{ci['slug']}/"
    crumbs = [("トップ", ""), ("チェーン別", "chain/"), (ci["name"], path)]
    heavy = sort_heavy(items)
    other = [it for it in sort_new(items) if m.weight_g(it) is None]
    body = f"<h2>重い順（{len(heavy)}件）</h2>" + (render_table(heavy, show_chain=False) if heavy else '<p class="empty">なし</p>')
    if other:
        body += f"<h2>比較に入らない記録（{len(other)}件）</h2>" + render_table(other, rank=False, show_chain=False)
    return list_page(f"{ci['name']}のメニューは何グラム？重さ一覧（実測）", f"{ci['name']}の重さ（{len(items)}件）",
                     f"{ci['name']}のメニューを実際に量った重さの一覧。重い順・価格・100円あたりの重さつき。", path, crumbs, body,
                     lead=RANK_NOTE)


SEARCH_JS = """
<script>
(function () {
  var box = document.getElementById('search-input');
  var results = document.getElementById('search-results');
  var status = document.getElementById('search-status');
  if (!box || !results) return;
  var index = null;
  function esc(v) {
    return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function norm(s) { return String(s || '').normalize('NFKC').toLowerCase(); }
  function run() {
    var q = norm(box.value.trim());
    if (!q) { results.innerHTML = ''; status.textContent = ''; return; }
    if (!index) {
      status.textContent = '読み込み中…';
      fetch('/search-index.json').then(function (r) { return r.json(); }).then(function (data) {
        index = data.map(function (it) { it.k = norm(it.c + ' ' + it.n + ' ' + it.t + ' ' + it.s + ' ' + it.g); return it; }); run();
      }).catch(function () { status.textContent = '検索データを読み込めませんでした'; });
      return;
    }
    var words = q.split(/\\s+/);
    var hits = index.filter(function (it) {
      return words.every(function (w) { return it.k.indexOf(w) !== -1; });
    });
    status.textContent = hits.length + '件' + (hits.length > 100 ? '（新しい順に100件まで表示）' : '');
    results.innerHTML = hits.slice(0, 100).map(function (it) {
      return '<a class="item" href="/items/' + encodeURIComponent(it.i) + '/"><div class="meta">' + esc(it.c) +
        '・記事 ' + esc(it.d) + '</div><div class="t">' + esc(it.t) + (it.s ? '（' + esc(it.s) + '）' : '') +
        '</div><div class="w">' + esc(it.w) + '</div></a>';
    }).join('');
  }
  box.addEventListener('input', run);
  var q0 = new URLSearchParams(location.search).get('q');
  if (q0) { box.value = q0; run(); }
})();
</script>
"""


def render_search_box(autofocus: bool = False) -> str:
    return (f'<form class="searchbox" action="/search/" role="search"><input id="search-input" name="q" type="search"'
            f'{" autofocus" if autofocus else ""} placeholder="商品名・チェーン名で検索（例: 牛丼 並盛、ファミチキ、ハンバーグ）">'
            '</form>')


def build_search_index(items: list[dict]) -> list[dict]:
    gm = genre_map()
    return [{"i": it["id"], "t": it["product"], "s": it.get("size") or "", "c": chain_info(it)["name"],
             "n": chain_info(it)["short"], "d": jp_date(it["date"]), "w": m.weight_headline(it),
             "g": " ".join(gm[g]["label"] for g in it.get("genres") or [] if g in gm)}
            for it in sort_new(items)]


def render_search_page() -> str:
    body = (render_search_box(autofocus=True) + '<p id="search-status"></p><div class="grid" id="search-results"></div>'
            + '<p class="lead">商品名・チェーン名・ジャンル（一部でも可）で探せます。スペースで区切ると、すべてを含むものに絞ります。</p>'
            + SEARCH_JS)
    crumbs = [("トップ", ""), ("検索", "search/")]
    return list_page("検索", "検索", "実測の重さの記録を、商品名・チェーン名で検索。", "search/", crumbs, body)


def render_about_block() -> str:
    paras = "\n".join(f"<p>{esc(x)}</p>" for x in CONFIG.get("about") or [])
    return f'<section class="about"><h2>{esc(CONFIG["site_title"])}について</h2>\n{paras}\n<p><a href="/about/">詳しく</a></p></section>'


def render_about_page(items: list[dict]) -> str:
    paras = "".join(f"<p>{esc(x)}</p>" for x in CONFIG.get("about") or [])
    src = safe_http_url(CONFIG.get("source_url"))
    ranked = sum(1 for it in items if m.weight_g(it) is not None)
    extra = (f'<p>出典：<a href="{esc(src)}" target="_blank" rel="noopener">{esc(CONFIG["source_name"])}</a>のレビュー記事。'
             '各商品のページから元の記事（写真・感想）を読めます。</p>'
             f'<p>記録している商品は{len(items):,}件で、そのうち中身の重さで比べられるのは{ranked:,}件です。</p>')
    crumbs = [("トップ", ""), ("このサイトについて", "about/")]
    return list_page("このサイトについて", "このサイトについて", "食べ物の重さポチについて。重さの測り方の扱い・容器の重さ・価格の扱い。",
                     "about/", crumbs, f'<div class="about-body">{paras}{extra}</div>')


def render_top(items: list[dict], by_genre: dict[str, list[dict]], now: datetime.datetime) -> str:
    recent = sort_new(items)[:int(CONFIG.get("top_recent", 40))]
    heavy = sort_heavy(items)[:10]
    yen = sort_yen(items)[:10]
    glinks = "\n".join(f'<a href="/genre/{g["slug"]}/">{esc(g["label"])}<span class="n">{len(by_genre.get(g["slug"], []))}件</span></a>'
                       for g in CONFIG["genres"] if by_genre.get(g["slug"]))
    body = [
        render_search_box(),
        f'<h2>ジャンル別に重さを比べる</h2><div class="monthlist">{glinks}</div>',
        '<p class="more"><a href="/rice/">定食のライスは何グラム？（並盛・大盛・特盛）</a> ｜ <a href="/history/">同じ商品の再販比較</a>'
        ' ｜ <a href="/chain/">チェーン別</a></p>',
        '<h2>重い順 トップ10</h2>' + render_table(heavy) + '<p class="more"><a href="/ranking/heavy/">重い順をすべて見る</a></p>',
        '<h2>100円あたりの重さ トップ10</h2>' + render_table(yen) + '<p class="more"><a href="/ranking/yen/">100円あたりの重さ順をすべて見る</a></p>',
        f'<h2>新しく量った商品</h2><p class="lead">記事の新しい順。記録 {len(items):,}件。'
        f'最終更新: {esc(now.strftime("%Y年%m月%d日"))}</p>',
        render_grid(recent),
        render_about_block(),
    ]
    return page_shell(CONFIG["site_title"], CONFIG["site_description"], "\n".join(body), "", header_ad=True, is_top=True)


# ---------------------------------------------------------------------------
# sitemap・robots・feed
# ---------------------------------------------------------------------------

def generate_robots() -> str:
    lines = [f"User-agent: {bot}" for bot in AI_TRAINING_BOTS]
    lines += ["Disallow: /", "", "User-agent: *", "Allow: /", "", f"Sitemap: {site_url()}sitemap.xml", ""]
    return "\n".join(lines)


def generate_sitemap(paths: list[tuple[str, str | None]]) -> str:
    base = site_url()
    body = "\n".join(f"<url><loc>{esc(base + p)}</loc>" + (f"<lastmod>{d}</lastmod>" if d else "") + "</url>" for p, d in paths)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{body}\n</urlset>\n'


def generate_feed(items: list[dict], today: datetime.date, now: datetime.datetime) -> dict:
    """ポチフル連携用の feed.json(ポチフルの feed 仕様 v1)。記事の日付が直近 feed_days 日以内の記録を新しい順に最大 feed_max_items 件。
    image は記事の写真(自サイト=ネタフルの画像。ポチフルの netaful と同じく image_link は付けない)。"""
    days = int(CONFIG.get("feed_days", 3))
    out = []
    for it in sort_new(items):
        d = datetime.date.fromisoformat(it["date"][:10])
        if not 0 <= (today - d).days <= days:
            continue
        p100 = m.per100yen(it)
        note = f"重さ{m.weight_headline(it)}（実測）" + (f"・100円あたり{p100:.1f}g" if p100 is not None else "")
        entry = {"id": f"omosa:{it['id']}", "title": f"{display_name(it)}は何グラム？", "url": site_url() + item_path(it),
                 "date": d.isoformat(), "note": note, "brand": chain_info(it)["name"], "source": "omosa",
                 "source_name": CONFIG["site_title"]}
        if item_image(it):
            entry["image"] = item_image(it)
        out.append(entry)
    return {"version": 1, "site": "omosa", "site_name": CONFIG["site_title"], "site_url": site_url(),
            "generated": now.isoformat(timespec="seconds"), "items": out[:int(CONFIG.get("feed_max_items", 20))]}


# ---------------------------------------------------------------------------
# 書き出し
# ---------------------------------------------------------------------------

def generate(data_dir: Path, docs_dir: Path, today: datetime.date, now: datetime.datetime | None = None) -> dict:
    global DOCS
    DOCS = Path(docs_dir)
    now = now or datetime.datetime.now(JST)
    items = m.load_items(Path(data_dir))
    DOCS.mkdir(parents=True, exist_ok=True)
    gm = genre_map()
    unknown = sorted({g for it in items for g in it.get("genres") or [] if g not in gm}
                     | {it["chain"] for it in items if it["chain"] not in CONFIG["chains"]})
    if unknown:
        raise ValueError(f"config.json に無いジャンル・チェーン: {unknown}")

    by_genre: dict[str, list[dict]] = defaultdict(list)
    by_chain: dict[str, list[dict]] = defaultdict(list)
    for it in items:
        for g in it.get("genres") or []:
            by_genre[g].append(it)
        by_chain[it["chain"]].append(it)
    groups = m.series_groups(items, CONFIG.get("series_alias") or {})
    series_of = {it["id"]: g for g in groups for it in g}
    latest = max((it["date"] for it in items), default=None)
    pages: list[tuple[str, str]] = []  # (path, html)

    pages.append(("", render_top(items, by_genre, now)))
    for it in sort_new(items):
        pages.append((item_path(it), render_item_page(it, series_of.get(it["id"]), by_genre)))
    pages.append(("genre/", render_genre_index(by_genre)))
    for g in CONFIG["genres"]:
        its = by_genre.get(g["slug"])
        if not its:
            continue
        pages.append((f"genre/{g['slug']}/", render_genre(g, its, "heavy")))
        pages.append((f"genre/{g['slug']}/yen/", render_genre(g, its, "yen")))
        pages.append((f"genre/{g['slug']}/new/", render_genre(g, its, "new")))
    pages.append(("ranking/heavy/", render_ranking(items, "heavy")))
    pages.append(("ranking/yen/", render_ranking(items, "yen")))
    pages.append(("history/", render_history(groups)))
    pages.append(("rice/", render_rice(m.rice_rows(items))))
    pages.append(("chain/", render_chain_index(by_chain)))
    for k, its in by_chain.items():
        pages.append((f"chain/{chain_info(k)['slug']}/", render_chain(k, its)))
    pages.append(("search/", render_search_page()))
    pages.append(("about/", render_about_page(items)))

    for path, text in pages:
        atomic_write_text(DOCS / path / "index.html", text)

    # データから消えた記録のページを片付ける
    stale = 0
    valid = {str(it["id"]) for it in items}
    if (DOCS / "items").is_dir():
        for d in (DOCS / "items").iterdir():
            if d.is_dir() and d.name not in valid:
                shutil.rmtree(d)
                stale += 1

    by_id = {it["id"]: it for it in items}
    sitemap_paths = []
    for path, _ in pages:
        if path in ("search/",):
            continue
        if path.startswith("items/"):
            sitemap_paths.append((path, by_id[path.split("/")[1]]["date"]))
        else:
            sitemap_paths.append((path, latest if path != "about/" else None))
    atomic_write_text(DOCS / "search-index.json", json.dumps(build_search_index(items), ensure_ascii=False, separators=(",", ":")))
    atomic_write_text(DOCS / "sitemap.xml", generate_sitemap(sitemap_paths))
    atomic_write_text(DOCS / "robots.txt", generate_robots())
    atomic_write_text(DOCS / "feed.json", json.dumps(generate_feed(items, today, now), ensure_ascii=False, indent=1) + "\n")
    atomic_write_text(DOCS / "CNAME", site_url().replace("https://", "").strip("/") + "\n")
    atomic_write_text(DOCS / ".nojekyll", "")
    if ASSET_SRC.is_dir():
        (DOCS / "assets").mkdir(parents=True, exist_ok=True)
        for f in sorted(ASSET_SRC.iterdir()):
            if f.is_file():
                shutil.copyfile(f, DOCS / "assets" / f.name)
    return {"items": len(items), "pages": len(pages), "item_pages": sum(1 for p, _ in pages if p.startswith("items/")),
            "stale_removed": stale}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="食べ物の重さポチの静的サイト生成")
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--docs-dir", default=str(ROOT / "docs"))
    ap.add_argument("--today", help="今日の日付(YYYY-MM-DD。テスト・ローカル確認用)")
    args = ap.parse_args(argv)
    today = datetime.date.fromisoformat(args.today) if args.today else datetime.datetime.now(JST).date()
    r = generate(Path(args.data_dir), Path(args.docs_dir), today)
    print(f"generated: {r['pages']} HTML pages (item pages {r['item_pages']}), sitemap.xml, search-index.json, feed.json"
          + (f" / removed {r['stale_removed']} stale pages" if r["stale_removed"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
