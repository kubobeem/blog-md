// markdown -> HTML（build.py からビルド時に呼ぶ。vendored marked を使う）
// app.js の getBody と同じく、最初の # 見出しと tags コメントを除く。
const fs = require("fs");
const marked = require("./vendor/marked.min.js");

const md = fs.readFileSync(process.argv[2], "utf-8")
  .replace(/^#\s+.+$/m, "")
  .replace(/^<!--\s*tags:\s*.+?\s*-->\s*$/m, "");

let html = marked.parse(md);

// 相対パスはルート絶対に直す（記事ページは /<slug>/ にあるため）
html = html.replace(/(src|href)="([^"#][^"]*)"/g, (m, attr, u) => {
  if (/^(https?:)?\/\//.test(u) || u.startsWith("/")) return m;
  return `${attr}="/${u}"`;
});

// 画像は lazy + 分かっている寸法を付ける（app.js の KNOWN_IMG_SIZE と同じ）
const KNOWN = { "/images/2026-11-06-ai-pro-accounts.jpg": [956, 509] };
html = html.replace(/<img\s+src="([^"]+)"([^>]*)>/g, (m, src, rest) => {
  if (/loading=/.test(rest)) return m;
  const size = KNOWN[src];
  const dims = size ? ` width="${size[0]}" height="${size[1]}"` : "";
  return `<img src="${src}"${dims} loading="lazy" decoding="async"${rest}>`;
});

process.stdout.write(html);
