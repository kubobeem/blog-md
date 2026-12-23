// トップページ用。一覧もタグも build.py が事前描画済みなので、
// ここでやるのはテーマ切替・カウンタ・#slug リダイレクトだけ。
// 以前は SPA で記事本文を描画していたが、本文 markdown はもう
// 配信しておらず静的ページがあるので、そのコードは消した。

// #slug 形式の古いリンクは静的ページへ送る
function redirectHash() {
  if (location.hash.length <= 1) return false;
  const h = decodeURIComponent(location.hash.slice(1));
  location.replace(h.startsWith("tag/")
    ? `/tag/${encodeURIComponent(h.slice(4))}/`
    : `/${encodeURIComponent(h)}/`);
  return true;
}

if (!redirectHash()) {
  addEventListener("hashchange", redirectHash);

  // テーマ。既定は OS の設定で、押したら localStorage に固定する
  const root = document.documentElement;
  const btn = document.getElementById("theme-toggle");
  const isDark = () => root.dataset.theme
    ? root.dataset.theme === "dark"
    : matchMedia("(prefers-color-scheme: dark)").matches;
  const label = () => { btn.textContent = isDark() ? "ライトにする" : "ダークにする"; };
  btn.addEventListener("click", () => {
    root.dataset.theme = isDark() ? "light" : "dark";
    try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
    label();
  });
  label();

  // カウンタは重い（SVG 8KB）ので、読み込みが落ち着いてから低優先で取る
  const loadCounter = () => document.querySelectorAll(".counter img[data-src]").forEach((img) => {
    img.src = img.dataset.src;
    img.removeAttribute("data-src");
  });
  if ("requestIdleCallback" in window) requestIdleCallback(loadCounter, { timeout: 3000 });
  else setTimeout(loadCounter, 3000);
}
