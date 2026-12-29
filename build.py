import hashlib, html, json, os, re, subprocess
from collections import Counter
from urllib.parse import quote as urlquote
import email.utils
from datetime import datetime, timezone, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
POSTS = os.path.join(BASE, "posts")
INDEX = os.path.join(BASE, "index.html")
TAG_RE = re.compile(r"^<!--\s*tags:\s*(.+?)\s*-->\s*$", re.M)
DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
SITE = "https://kubobeem.tech"
OG_IMAGE = "https://kubobeem.tech/images/og.png"
FEED = os.path.join(BASE, "feed.xml")
SITEMAP = os.path.join(BASE, "sitemap.xml")
ROBOTS = os.path.join(BASE, "robots.txt")

# style.css を minify して全ページの <head> にインライン化する。
# 外部 CSS の 1 RTT が消えて、HTML 1 往復だけで描画が始まる。
# style.css 自体は残す（minify の元）。リンクはもうどこからも張らない。
def minify_css(css: str) -> str:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"\s+", " ", css)
    css = re.sub(r"\s*([{:;,}])\s*", r"\1", css)
    css = re.sub(r"#([0-9a-f])\1([0-9a-f])\2([0-9a-f])\3\b", r"#\1\2\3", css)
    return css.replace(";}", "}").strip()


# 生成HTMLの空白を削る。pre/script/style/textarea とコメント（LISTマーカー等）は触らない。
def minify_html(text: str) -> str:
    parts = re.split(r"(<pre.*?</pre>|<script.*?</script>|<style.*?</style>|<textarea.*?</textarea>|<!--.*?-->)", text, flags=re.S)
    out = []
    for p in parts:
        if p.startswith(("<pre", "<script", "<style", "<textarea", "<!--")):
            out.append(p)
        else:
            p = re.sub(r">\s+<", "><", p)
            p = re.sub(r"\n\s*", "\n", p)
            out.append(p)
    return "".join(out)

# app.js を terser で minify して app.min.js に出す。無ければそのままコピー。
def build_app_js():
    src = os.path.join(BASE, "app.js")
    dst = os.path.join(BASE, "app.min.js")
    try:
        subprocess.run(["npx", "-y", "terser", src, "-c", "-m", "-o", dst],
                       check=True, timeout=120, capture_output=True)
    except Exception:
        import shutil
        shutil.copyfile(src, dst)

build_app_js()

INLINE_CSS = minify_css(open(os.path.join(BASE, "style.css"), encoding="utf-8").read())
INLINE_STYLE = f"<style data-inline>{INLINE_CSS}</style>"

# comments.js は内容ハッシュ付きファイル名で出す。URLが中身で決まるので
# _headers で immutable にでき、再訪時の再検証往復が消える。
# 元の comments.js はビルド専用（workflow の strip で配信物から外す）。
_comments_js = open(os.path.join(BASE, "comments.js"), "rb").read()
COMMENTS_JS = f"comments-{hashlib.sha256(_comments_js).hexdigest()[:8]}.js"
for _old in os.listdir(BASE):
    if re.fullmatch(r"comments-[0-9a-f]{8}\.js", _old) and _old != COMMENTS_JS:
        os.remove(os.path.join(BASE, _old))
with open(os.path.join(BASE, COMMENTS_JS), "wb") as _f:
    _f.write(_comments_js)

# トップページ用CSS: 描画順に合わせて2つに割る。
# critical は <head>（header と記事一覧の先頭が見えるまで）、
# rest は残り一覧の直後・sidebar の直前（sidebar と footer 用）。
# 記事・コメント・404用セレクタはトップでは落とす。
# 以前の正規表現pruneはセレクタリストの途中を消して
# header h1 のルールを壊していたので、ルール単位で振り分ける。
TOP_DROP = ("article", ".back", ".tags", ".related", ".prevnext", ".notfound",
            "pre", "code", ":not(pre)", "blockquote", "table", "th", "td",
            ".comments", ".comment", "#comment-form", "header .site-title",
            "header .desc", ".date", ".error")
TOP_REST = (".side", ".theme-toggle", "footer", "img")
TOP_VARS = {"--bg", "--panel", "--fg", "--fg-strong", "--muted", "--date",
            "--line", "--line-strong", "--quote-fg", "--link", "--visited",
            "--hover", "--hover-bg"}

def _css_rules(css):
    """(セレクタ, 本体) の列。@media は (前置き, 中身) で返す。"""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, i = [], 0
    while i < len(css):
        j = css.find("{", i)
        if j < 0:
            break
        sel = css[i:j].strip()
        depth, k = 1, j + 1
        while k < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        out.append((sel, css[j + 1:k - 1]))
        i = k
    return out

def _top_bucket(sel):
    if sel.startswith(TOP_DROP):
        return None
    if sel.startswith(TOP_REST):
        return "rest"
    return "critical"

def split_top_css(css):
    crit, rest = [], []
    for sel, body in _css_rules(css):
        if sel.startswith("@media"):
            c_in, r_in = [], []
            for s2, b2 in _css_rules(body):
                keep = {"critical": [], "rest": []}
                for one in s2.split(","):
                    bucket = _top_bucket(one.strip())
                    if bucket:
                        keep[bucket].append(one.strip())
                for bucket, sels in keep.items():
                    if sels:
                        (c_in if bucket == "critical" else r_in).append(
                            ",".join(sels) + "{" + b2.strip() + "}")
            if c_in:
                crit.append(sel + "{" + "".join(c_in) + "}")
            if r_in:
                rest.append(sel + "{" + "".join(r_in) + "}")
            continue
        if sel.startswith(":root"):
            decls = [d.strip() for d in body.split(";") if d.strip()
                     and (not d.strip().startswith("--")
                          or d.split(":")[0].strip() in TOP_VARS)]
            crit.append(sel + "{" + ";".join(decls) + "}")
            continue
        keep = {"critical": [], "rest": []}
        for one in sel.split(","):
            bucket = _top_bucket(one.strip())
            if bucket:
                keep[bucket].append(one.strip())
        for bucket, sels in keep.items():
            if sels:
                (crit if bucket == "critical" else rest).append(
                    ",".join(sels) + "{" + body.strip() + "}")
    # SPA表示（#slug）のとき残り一覧を隠す。inline script が data-spa を立てる。
    crit.append("html[data-spa] .entries-rest{display:none}")
    return minify_css("".join(crit)), minify_css("".join(rest))

_top_critical, _top_rest = split_top_css(
    open(os.path.join(BASE, "style.css"), encoding="utf-8").read())
TOP_CRITICAL_STYLE = f"<style data-critical>{_top_critical}</style>"
TOP_REST_STYLE = f"<style data-rest>{_top_rest}</style>"



items = []
for name in sorted(os.listdir(POSTS), reverse=True):
    if not name.endswith(".md"):
        continue
    src = open(os.path.join(POSTS, name), encoding="utf-8").read()
    if "<!-- hidden -->" in src:  # 非公開（ファイルは残す）
        continue
    title = (re.search(r"^#\s+(.+)$", src, re.M) or [None, name[:-3]])[1].strip()
    tags = [t.strip() for t in ((TAG_RE.search(src) or [None, ""])[1]).split(",") if t.strip()]
    items.append({"file": f"posts/{name}", "title": title, "tags": tags})

with open(os.path.join(BASE, "posts.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump(items, f, ensure_ascii=False, indent=1)
    f.write("\n")

# 一覧を app.js と同じ並び（pin- 先頭、slug 降順）で事前描画する。
# こうすると初回表示で posts.json + JS 待ちにならず、HTML が届いた順に一覧が見える。
def slug_of(it):
    return it["file"][len("posts/"):-len(".md")]

# app.js と同じ並び: pin- を先頭に、残りは slug 降順
ordered = sorted(items, key=lambda it: (slug_of(it).startswith("pin-"), slug_of(it)), reverse=True)

def esc(s):
    return html.escape(s, quote=True)

def date_label(s):
    m = DATE_RE.match(s)
    return m.group(1) if m else "固定"

# 一覧のリンクは静的記事ページ（/<slug>/）へ。#slug だと Google は1ページ扱いになる。
# 全部出す。古い記事への内部リンクがトップから直接届く方が SEO には効く。
# ただし描画順のために12件で割る: 先頭12件 → 残り → sidebar。
# （残りを sidebar より前に置かないとモバイル低速で sidebar 先描画→一覧割り込みのずれが出る）
# 見た目の並びは style.css の grid-template-areas で戻す。
entries = []
for it in ordered:
    s = slug_of(it)
    entries.append(f'<li data-d="{date_label(s)}"><a href="/{esc(s)}/">{esc(it["title"])}</a></li>')
list_html = '<ul class="entries">' + "".join(entries[:12]) + "</ul>"
list2_html = '<ul class="entries">' + "".join(entries[12:]) + "</ul>"

counts = Counter()
for it in items:
    counts.update(it["tags"])
def tag_href(t):
    # app.js の encodeURIComponent と同じ逃がし方
    return urlquote(t, safe="-_.!~*'()")

tag_html = "".join(
    f'<li><a href="/tag/{tag_href(t)}/">{esc(t)}</a> ({n})</li>'
    for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
)

page = open(INDEX, encoding="utf-8").read()

def replace_between(text, start, end, new):
    i = text.index(start) + len(start)
    j = text.index(end, i)
    return text[:i] + new + text[j:]

page = replace_between(page, "<!-- LIST:START -->", "<!-- LIST:END -->", list_html)
page = replace_between(page, "<!-- LIST2:START -->", "<!-- LIST2:END -->", list2_html)
page = replace_between(page, "<!-- TAGS:START -->", "<!-- TAGS:END -->", tag_html)
# トップのCSSは critical（head）と rest（残り一覧の直後・sidebar直前）の2つ（何度走らせても同じ結果）。
page = re.sub(r'<style data-critical>.*?</style>',
              lambda _: TOP_CRITICAL_STYLE, page, count=1, flags=re.S)
page = re.sub(r'<style data-rest>.*?</style>',
              lambda _: TOP_REST_STYLE, page, count=1, flags=re.S)
# app.js は小さい（minify後1KB未満）ので外部ファイルにせず HTML 末尾に埋め込む。
# 1往復減るし、HTML と JS の版ずれも起きない。
_app_js = open(os.path.join(BASE, "app.min.js"), encoding="utf-8").read().strip()
page = re.sub(r'<script data-app>.*?</script>',
              lambda _: f"<script data-app>{_app_js}</script>", page, count=1, flags=re.S)
open(INDEX, "w", encoding="utf-8", newline="\n").write(minify_html(page))

print(f"{len(items)} posts -> posts.json + index.html prerendered")

# RSS feed (feed.xml)。各記事の最初の画像があれば media:thumbnail に入れる。
# 日付なし(pin-)は除外。
def rss_date(date_str):
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone(timedelta(hours=9)))
    return email.utils.format_datetime(dt)

def excerpt_and_image(md_text):
    body_lines = []
    for ln in md_text.splitlines():
        if ln.startswith("# "):
            continue
        if TAG_RE.match(ln):
            continue
        if re.match(r"^<!--\s*og:", ln):
            continue
        if re.match(r"^<!--\s*desc:", ln):
            continue
        body_lines.append(ln)
    body = "\n".join(body_lines).strip()
    img_src = None
    m = re.search(r"!\[.*?\]\(([^)]+)\)", body)
    if m:
        img_src = m.group(1)
    else:
        m2 = re.search(r'<img[^>]+src="([^"]+)"', body)
        if m2:
            img_src = m2.group(1)
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    text = ""
    for p in paras:
        p_clean = re.sub(r"!\[.*?\]\(.*?\)", "", p).strip()
        p_clean = re.sub(r"<img[^>]*>", "", p_clean).strip()
        p_clean = re.sub(r"[#>*`]", "", p_clean).strip()
        if p_clean:
            text = p_clean
            break
    if len(text) > 200:
        text = text[:200] + "…"
    return text, img_src

# 手書き description: <!-- desc: ... --> があればそれを優先する。
# なければ従来の冒頭抜粋。description は検索結果に出るので、キーワード＋数字入りで書く。
DESC_RE = re.compile(r"^<!--\s*desc:\s*(.+?)\s*-->", re.M)
def desc_of(md_text, fallback):
    m = DESC_RE.search(md_text)
    return m.group(1).strip() if m else fallback

def abs_url(src):
    if src.startswith("http"):
        return src
    if src.startswith("/"):
        return SITE + src
    return SITE + "/" + src

def media_type(url):
    u = url.lower()
    if u.endswith(".png"):
        return "image/png"
    if u.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if u.endswith(".gif"):
        return "image/gif"
    if u.endswith(".webp"):
        return "image/webp"
    return "image/png"

feed_items = []
for it in ordered:
    s = slug_of(it)
    m = DATE_RE.match(s)
    if not m:
        continue  # pin- など日付なしは除外
    date_str = m.group(1)
    md_path = os.path.join(POSTS, s + ".md")
    md_text = open(md_path, encoding="utf-8").read() if os.path.exists(md_path) else ""
    desc_text, img_src = excerpt_and_image(md_text)
    link = f"{SITE}/{s}/"
    img = abs_url(img_src) if img_src else OG_IMAGE
    desc_html = f'<p><img src="{esc(img)}" alt=""></p>'
    if desc_text:
        desc_html += f"<p>{esc(desc_text)}</p>"
    if not desc_html:
        desc_html = f"<p>{esc(it['title'])}</p>"
    cats = "".join(f"\n    <category>{esc(t)}</category>" for t in it["tags"])
    if img == OG_IMAGE:
        media = (f'\n    <media:thumbnail url="{esc(img)}" width="1280" height="720" />'
                 f'\n    <media:content url="{esc(img)}" type="image/png" medium="image" width="1280" height="720" />')
    else:
        media = (f'\n    <media:thumbnail url="{esc(img)}" />'
                 f'\n    <media:content url="{esc(img)}" type="{media_type(img)}" medium="image" />')
    feed_items.append(f"""  <item>
    <title>{esc(it['title'])}</title>
    <link>{link}</link>
    <guid isPermaLink="false">{link}</guid>
    <pubDate>{rss_date(date_str)}</pubDate>{cats}
    <description>{esc(desc_text or it['title'])}</description>
    <content:encoded><![CDATA[{desc_html}]]></content:encoded>{media}
  </item>""")

now_jst = datetime.now(timezone(timedelta(hours=9)))
feed_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>日々のメモ</title>
  <link>{SITE}/</link>
  <description>思ったことをだらだら書くだけのブログ。電子工作とプログラムと音楽。</description>
  <language>ja</language>
  <lastBuildDate>{email.utils.format_datetime(now_jst)}</lastBuildDate>
  <atom:link href="{SITE}/feed.xml" rel="self" type="application/rss+xml" />
  <image>
    <url>{OG_IMAGE}</url>
    <title>日々のメモ</title>
    <link>{SITE}/</link>
  </image>
{chr(10).join(feed_items)}
</channel>
</rss>
"""
with open(FEED, "w", encoding="utf-8", newline="\n") as f:
    f.write(feed_xml)
print(f"feed.xml: {len(feed_items)} items")

# ---- 静的記事ページ・タグページ・sitemap.xml（SEO: 記事ごとにURLを持たせる）----
# 今まで記事は #slug の1ページSPAで、Google は全記事をトップ1ページとしか見なかった。
# /<slug>/ の静的HTMLを出すことで、記事ごとに検索に当たるようになる。
def render_md(path):
    r = subprocess.run(["node", os.path.join(BASE, "render_md.js"), path],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"render_md failed: {path}\n{r.stderr}")
    return r.stdout

index_src = open(INDEX, encoding="utf-8").read()
header_html = index_src[index_src.index("<header>"):index_src.index("</header>") + len("</header>")]
# 記事・タグページではサイト名を h1 にしない（記事タイトルが h1 になるため）。
# トップの h1 はそのまま残す。
header_html_article = header_html.replace("<h1>", '<div class="site-title">').replace("</h1>", "</div>")
sidebar_html = index_src[index_src.index('<aside class="side">'):index_src.index("</aside>") + len("</aside>")]
footer_html = index_src[index_src.index("<footer>"):index_src.index("</footer>") + len("</footer>")]
# カウンタは全ページで 0.5 秒遅れにする。静的ページは app.js を読まないので、
# data-src のままにしておいて、下の COUNTER_SCRIPT で 10 秒後に src を入れる。
# （以前はここで data-src を src に変えて即読み込みにしていた）

THEME_SCRIPT = """<script>
(function(){var r=document.documentElement,b=document.getElementById('theme-toggle');
function isDark(){return r.dataset.theme?r.dataset.theme==='dark':matchMedia('(prefers-color-scheme: dark)').matches;}
function label(){b.textContent=isDark()?'ライトにする':'ダークにする';}
if(localStorage.getItem('theme'))r.dataset.theme=localStorage.getItem('theme');
b.addEventListener('click',function(){r.dataset.theme=isDark()?'light':'dark';localStorage.setItem('theme',r.dataset.theme);label();});
label();})();
</script>"""

# カウンタは重い（SVG 8KB）ので idle になってから読む（全ページ共通）。
COUNTER_SCRIPT = """<script>
(function(){function f(){document.querySelectorAll(".counter img[data-src]").forEach(function(img){img.src=img.dataset.src;img.removeAttribute("data-src");});}if("requestIdleCallback" in window)requestIdleCallback(f,{timeout:3000});else setTimeout(f,3000);})();
</script>"""

# OS のダーク設定を <head> で先に反映する。CSS の @media dark 重複を消した分。
HEAD_THEME_SCRIPT = "<script>try{var t=localStorage.theme;if(t)document.documentElement.dataset.theme=t}catch(e){}</script>"

def page_html(*, title, desc, canonical, og_type, og_image, og_dims, json_ld, main_html):
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{HEAD_THEME_SCRIPT}
<title>{esc(title)} - 日々のメモ</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:image" content="{og_image}">
<meta name="twitter:card" content="summary_large_image">
<link rel="alternate" type="application/rss+xml" title="日々のメモ" href="/feed.xml">
<link rel="icon" href="/favicon.svg">
{INLINE_STYLE}
{json_ld}
</head>
<body>
<div class="wrap">
{header_html_article}
<div class="layout">
<main id="posts">
{main_html}
</main>
{sidebar_html}
</div>
{footer_html}
</div>
{THEME_SCRIPT}
{COUNTER_SCRIPT}
</body>
</html>
"""

def json_ld(data):
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "</script>"

def write_page(rel_dir, html_text):
    d = os.path.join(BASE, rel_dir)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(minify_html(html_text))

def related_for(it):
    scored = []
    for other in items:
        if other is it:
            continue
        n = len(set(other["tags"]) & set(it["tags"]))
        if n > 0:
            scored.append((n, slug_of(other), other))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [x[2] for x in scored[:5]]

n_pages = 0
sitemap_urls = [(f"{SITE}/", None)]
# items は slug 降順（pin- が先頭）。前後記事はこの並びで取る。
for it in items:
    s = slug_of(it)
    date_str = date_label(s) if DATE_RE.match(s) else ""
    md_path = os.path.join(POSTS, s + ".md")
    md_text = open(md_path, encoding="utf-8").read()
    desc_text, img_src = excerpt_and_image(md_text)
    img = abs_url(img_src) if img_src else OG_IMAGE
    # 記事ごとの OGP 画像指定: <!-- og: images/xxx.png -->（本文には出さない）
    og_m = re.search(r"^<!--\s*og:\s*(\S+)\s*-->", md_text, re.M)
    og_dims = None
    gen_og = os.path.join(BASE, "images", "og", s + ".png")
    if os.path.exists(gen_og):
        img = abs_url(f"images/og/{s}.png")
        og_dims = (1200, 630)
    if og_m:
        img = abs_url(og_m.group(1))
        og_dims = (1200, 630)
    elif img == OG_IMAGE:
        og_dims = (1280, 720)
    desc = desc_of(md_text, desc_text or it["title"])
    body = render_md(md_path)
    tags_html = ""
    if it["tags"]:
        tags_html = '<p class="tags">タグ: ' + " ".join(
            f'<a href="/tag/{tag_href(t)}/">{esc(t)}</a>' for t in it["tags"]) + "</p>"
    rel = related_for(it)
    rel_html = ""
    if rel:
        rel_html = '<p class="related">関連: ' + " / ".join(
            f'<a href="/{esc(slug_of(x))}/">{esc(x["title"])}</a>' for x in rel) + "</p>"
    # 前後記事（新しい記事 ←→ 古い記事）。pin- は対象外。
    prevnext_html = ""
    if date_str:
        dated = [x for x in items if DATE_RE.match(slug_of(x))]
        i = dated.index(it)
        newer = dated[i - 1] if i > 0 else None
        older = dated[i + 1] if i + 1 < len(dated) else None
        links = []
        if newer:
            links.append(f'&laquo; 新しい記事: <a href="/{esc(slug_of(newer))}/">{esc(newer["title"])}</a>')
        if older:
            links.append(f'古い記事: <a href="/{esc(slug_of(older))}/">{esc(older["title"])}</a> &raquo;')
        if links:
            prevnext_html = '<p class="prevnext">' + " / ".join(links) + "</p>"
    main_html = f"""<article>
  <h1>{esc(it['title'])}</h1>
  <p class="date">{esc(date_str or '固定投稿')}</p>
  {body}
  {tags_html}
  {rel_html}
  {prevnext_html}
</article>
<section class="comments" id="comments" data-slug="{esc(s)}">
  <h2>コメント</h2>
  <div id="comment-list"><p class="comment-none">読み込み中</p></div>
  <form id="comment-form">
    <input name="name" maxlength="30" placeholder="名前（省略可）">
    <textarea name="body" maxlength="1000" rows="3" placeholder="コメント" required></textarea>
    <button type="submit">書く</button>
  </form>
</section>
<script src="/{COMMENTS_JS}" defer></script>
<p class="back"><a href="/">&laquo; 記事一覧へ戻る</a></p>"""
    ld_data = {"@context": "https://schema.org",
               "@type": "BlogPosting" if date_str else "WebPage",
               "headline": it["title"], "description": desc, "image": img,
               "author": {"@type": "Person", "@id": "https://kubobeem.me/#person",
                          "name": "くぁー", "alternateName": ["kubobeem", "qa_a_aa"],
                          "url": "https://kubobeem.me/",
                          "sameAs": ["https://x.com/qa_a_aa", "https://github.com/kubobeem",
                                     "https://huggingface.co/kubobeem", "https://kubobeem.tech/"]},
               "mainEntityOfPage": {"@type": "WebPage", "@id": f"{SITE}/{s}/"},
               "breadcrumb": {"@type": "BreadcrumbList", "itemListElement": [
                   {"@type": "ListItem", "position": 1, "name": "日々のメモ", "item": f"{SITE}/"},
                   {"@type": "ListItem", "position": 2, "name": it["title"], "item": f"{SITE}/{s}/"}]},
               "inLanguage": "ja"}
    if date_str:
        ld_data["datePublished"] = f"{date_str}T00:00:00+09:00"
    write_page(s, page_html(title=it["title"], desc=desc, canonical=f"{SITE}/{s}/",
                            og_type="article", og_image=img,
                            og_dims=og_dims,
                            json_ld=json_ld(ld_data), main_html=main_html))
    n_pages += 1
    sitemap_urls.append((f"{SITE}/{s}/", date_str or None))

# タグページ（/<tag>/<タグ>/）
for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
    hits = [it for it in ordered if t in it["tags"]]
    entries_t = "".join(
        f'<li data-d="{date_label(slug_of(x))}"><a href="/{esc(slug_of(x))}/">{esc(x["title"])}</a></li>'
        for i, x in enumerate(hits))
    main_html = (f"<h1>タグ: {esc(t)}</h1>\n<ul class=\"entries\">{entries_t}</ul>\n"
                 f"<p class=\"back\"><a href=\"/\">&laquo; 記事一覧へ戻る</a></p>")
    ld_data = {"@context": "https://schema.org", "@type": "CollectionPage",
               "name": f"タグ: {t}", "description": f"「{t}」の記事一覧（{n}件）",
               "mainEntityOfPage": {"@type": "WebPage", "@id": f"{SITE}/tag/{tag_href(t)}/"},
               "inLanguage": "ja"}
    # ディレクトリ名は日本語そのまま（URLは tag_href で %エンコードしたまま）。
    # Pages は URL の %XX をデコードしてから探すので、ディレクトリ名が
    # %E9%9B%BB... のままだと日本語タグが 404 になっていた（ASCII タグだけ動いた原因）。
    write_page(f"tag/{t}", page_html(title=f"タグ: {t}", desc=f"「{t}」の記事一覧（{n}件） - 日々のメモ",
                                     canonical=f"{SITE}/tag/{tag_href(t)}/", og_type="website",
                                     og_image=OG_IMAGE, og_dims=(1280, 720),
                                     json_ld=json_ld(ld_data), main_html=main_html))
    n_pages += 1
    sitemap_urls.append((f"{SITE}/tag/{tag_href(t)}/", None))

# sitemap.xml
sm = ['<?xml version="1.0" encoding="UTF-8"?>',
      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
for loc, lastmod in sitemap_urls:
    if lastmod:
        sm.append(f"  <url><loc>{loc}</loc><lastmod>{lastmod}</lastmod></url>")
    else:
        sm.append(f"  <url><loc>{loc}</loc></url>")
sm.append("</urlset>")
with open(SITEMAP, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(sm) + "\n")

with open(ROBOTS, "w", encoding="utf-8", newline="\n") as f:
    f.write("User-agent: *\nAllow: /\n\nSitemap: https://kubobeem.tech/sitemap.xml\n")

print(f"static pages: {n_pages} (articles + tags), sitemap.xml: {len(sitemap_urls)} urls")
