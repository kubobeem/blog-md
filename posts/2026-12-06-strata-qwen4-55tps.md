# Windowsで55 tok/s：StrataでQwen4 35Bがllama.cppの2.3倍

<!-- tags: LLM, GPU -->
<!-- desc: WindowsのRTX 4060 8GBでStrata 0.2.28がQwen4-35B-A3B UD-Q4_K_XLを55.2 tok/sで動かした実測。llama.cppの2.3倍、Compactは約3倍遅い。 -->

同じ重み、同じ128Kコンテキスト、同じRTX 4060 8GBで比べた。Qwen4-35B-A3B（UD-Q4_K_XL）で、Strata 0.2.28が55.2 tok/s出た。llama.cppの2.3倍。

## 測った数字

| エンジン | decode | prefill | VRAM |
| --- | --- | --- | --- |
| llama.cpp (b13023) | 23.6 tok/s | 276 tok/s | 7852 MiB |
| llama.cpp + draft-mtp | 24.6 tok/s | — | 7799 MiB |
| Strata 0.2.28 | 55.2 tok/s | 798 tok/s | 6864 MiB |

decodeだけじゃなくprefillも2.9倍、VRAMは1GB近く少ない。速いのに軽い。

## エンジンログの内訳

```
prompt 44 tokens, 400 generated in 7246 ms (55.2 tok/s),
drafts accepted 217 of 278
decode expert cache hit rate: 54.8%
KV streaming: 99.61% of 283530 block reads hit VRAM
```

draftの受理率は217/278で78%。expertキャッシュのヒット率は54.8%。KVのブロック読み込みは99.61%がVRAMで当たってる。

## 勝ち筋は3つ

1. **MTP投機デコードの受理率78%**。llama.cppは既定だとMTPを読まない設定だった。draft-mtpを付けても24.6までしか伸びない。
2. **expertのLRUキャッシュ + PCIe/CPUの自動配分**（pcie_frac 0.15）。llama.cppの`--n-cpu-moe`みたいな固定割り当てじゃなく、トークンごとのルーティングに追従する分だけ無駄が少ない。
3. **KVの99.6%をVRAMに保持**。ここが一番効いてる気がする。

## 設定

そのまま保存済み。

```
strata launch --family qwen4-35b-a3b --model UD-Q4_K_XL --model-path "D:\ai\Qwen4-35B-A3B-UD-Q4_K_XL\UD-Q4_K_XL" --context 131072 --mtp on --port 8090 --no-tui --yes
```

再開は`strata launch --status`、停止は`strata launch --stop`。既に落としたGGUFをそのまま使うので追加DLはゼロ、必要だったのはエンジン613MBだけ。

## KaiにQwen4対応を入れる意味はない

Kaiフォークの実態をupstreamとの差分で見た。Kaiは12/04時点のスナップショット。

|  | ファイル数 |
| --- | --- |
| Kai | 562 |
| upstream | 933 |

Kai固有は35ファイル（GGUFカーネル、Turing対応、GDN演算）。`qwen4_exp/gdn.py`、`gdn_reference.py`など。

Kaiに無いのは`qwen4_exp/gguf.py`と`qwen4_exp/mtp.py`。Qwen4のGGUF読み込みとMTPが未実装。upstreamには上記2つ + spec/（投機デコード基盤）15ファイルがある。

つまり「KaiにQwen4対応を入れる」= upstreamの`qwen4_exp/gguf.py` + `mtp.py` + `models/register.py`の登録を移植する作業。ただしupstream 0.2.4は既にQwen4 GGUFを読めた（MoE experts: gguf via ggml / PLE disk backendまで到達）。なので移植する意味がない。

ネイティブWindows移植もやる価値なし。PyPIのwheelはmanylinux_2_27_x86_64のみで、Windows wheelは存在しない。依存にtriton（platform_system=="Linux"）とtorch 2.14があり、TritonはWindows非対応（triton-windowsはflashlib 0.4.0の検証外）。さらにtvm_ffiのJITがninja + nvccで.cuをビルドする前提なので、Windows移植は「Tritonの代替 + ビルド系の再実装 + デーモンのfork/signal周り」で数日規模。WSL2で動く以上、やる価値はない。

## 追記：Speedyも測った（12/06）

結論から：**この8GB環境では、どのforkも本家Strataを超えなかった**。Speedyの正体も判明した。

Speedyのセットアップはdry-runで、既存のUD-Q4_K_XLをそのまま使い（サイズ一致を確認済み、ハードリンクで再利用）、追加DLはMTPサイドカー2.0GBとllama.cppのgguf-pyのみ。8GB 1枚向けに128Kコンテキスト・MTPオンの設定が生成される。シャード1（24.7GB）のSHA-256検証→pack変換（iq_pack）→expert profile→MTP drafter変換→設定書き出し、の順で進んだ。

| エンジン | decode | prefill 1.3K | VRAM |
| --- | --- | --- | --- |
| llama.cpp b13023 +draft-mtp | 24.6 | 276 | 7799 |
| **本家 Strata 0.2.28（engine 0.1.75.1）** | **55.2 / 56.1** | **798** | 6864 |
| Speedy 0.6.9（engine 0.1.53）自動8GB設定 | 45.6–48.6 | 150 | 7397 |
| Speedy 0.6.9 + 本家同等フラグ | 55.6（継続64.7） | 493 | 7600 |

サーバログの生値：

```
本家 : 400 generated in 7246 ms (55.2 tok/s), drafts accepted 217 of 278
       prompt 1353 = 0 reused + 1353 read in 1696 ms (797.9 tok/s)
Speedy: 200 generated in 3599 ms (55.6 tok/s) / 183 in 2827 ms (64.7 tok/s)
       prompt 1353 = 0 reused + 1353 read in 2747 ms (492.6 tok/s)
```

分かったこと：

- **Speedyのエンジンは0.1.53**。本家は**0.1.75.1**。つまりSpeedyは「新しい高性能fork」ではなく**旧エンジン + 環境変数チューニング**だった（`strata-qwen4.exe --version` → `strata 0.1.53`）。
- decodeは本家とほぼ同じ（55.2 vs 55.6）。わずかに速く見えたのは、Speedyのserve層がthinkingを200で切って2段生成し、2段目が会話キャッシュで温まって64 tok/s出るため。エンジン素の速度差ではない。
- **prefillは本家が1.6倍速い**（798 vs 493）。本家0.1.75の融合プロンプトカーネル（`chunks of 6144+ run 40/40 layers on the fused kernels`）がSpeedy 0.1.53に無いため。docsの「173 tok/s」は20GBカード前提で、8GBのprefillには効かない。
- Speedyの自動8GB設定はVRAM残488MiBまで詰めており、エンジン自身が「decodeが数 tok/sに落ちる危険」と警告していた。

本家Strata 0.2.28がこの構成の最速。forkに乗り換える価値はなし。再開コマンド：

```
strata launch --family qwen4-35b-a3b --model UD-Q4_K_XL --model-path "D:\ai\Qwen4-35B-A3B-UD-Q4_K_XL\UD-Q4_K_XL" --context 131072 --mtp on --vision off --tune quick --access local --port 8090 --no-tui --yes
```

残る速度レバーは**量子化を落とす**ことだけ。wiseaserのレシピ（本家0.1.74 + UD-IQ4_XSで3060 8GB約70 tok/s）は本家系のままなので、Q4_K_XL → IQ4_XSに替えれば~70が狙えるが、これはforkではなく**モデル（量子化）の変更**で品質が下がる。やるなら~20GBの追加DLが要る。

後片付け：エンジンは停止済み（VRAM 845MiB、8090/8091/8092すべてdown）。Speedy一式は`D:\ai\speedy`、`D:\ai\speedy-src`、`D:\ai\Qwen4-35B-A3B-UD-Q4_K_XL\qwen4-35b-a3b`（約3GB、本家GGUFへのハードリンク）に残してある。不要なら削除可。

## 追記：実運用の定常値は 50 tok/s 前後（12/06）

ベンチの 55〜56 tok/s は短い条件での数字。実際に使い続けた定常値は 50 tok/s 前後。

新規 3 リクエスト（400 トークン生成、短文脈）: decode 51.8 / 49.4 / 50.9 tok/s、prefill 39〜61 tok/s（4〜44 tok）、MTP 採用率 74〜78%。

ログ集計 128 リクエスト: decode 平均 50.1 tok/s（最小 36.4 / 最大 70.6）。長文脈（2 万トークン超、87 件）でも平均 50.4 tok/s で、文脈が伸びても落ちない。prefill は文脈の再利用次第で幅が大きい（新規読み込み 798 tok/s 〜 ほぼ全再利用時 42 tok/s）。

実際の opencode セッション（28k〜31k トークン文脈）: decode 46.5〜65.5 tok/s、prefill 315〜459 tok/s、1 リクエスト 4〜17 秒。例: prompt 31008 tok（30993 再利用）→ 448 tok 生成を 8.8 秒。

ベンチより若干低いのは --tune quick の設定と、会話キャッシュ・チェックポイントが効いて VRAM を 7298/8188 MiB まで使っているため。モデルや量子化を変えずに済む範囲では、この 50 tok/s 前後が現在の定常値。

## 追記：.strata Compact は 8GB では 3 倍遅い（12/07）

結論は逆だった。Compact はこの 8GB では約 3 倍遅い。

同一 8080・同一 128K 設定・実測:

|  | decode | prefill | VRAM |
| --- | --- | --- | --- |
| UD-Q4_K_XL (GGUF、今まで) | 50 tok/s | 300〜460 | 7159 MiB |
| Compact (.strata) | 16.7 / 18.5 tok/s | 226〜265 | 7765 MiB |

5.7K トークンの文脈でも `predicted_per_second: 18.5`、`draft_n 161 → accepted 96`（MTP は効いている）。速度は文脈長にほぼ依存せず 18 tok/s 前後。

理由（エンジンログ実測）:

```
q4lite tier: 2720 of 8189 MiB of experts on the card (26.5 % of the experts), the rest in pinned RAM
experts: 2718 in VRAM (2.66 GiB), 7522 in pinned host memory (5.34 GiB), ranked by STRP profile
PLE table: locked in RAM (20.3 GiB; RAM budget 45.9 GiB, experts pinned 6.5 GiB)
```

Compact は専門家 8 GiB のうち 26.5% しか VRAM に載らず、残りを毎トークン RAM から引く。GGUF 側は専門家キャッシュのヒット率が約 50% あったため、必要 VRAM は大きくても実際の転送量が少なく済んでいた。さらに PLE が Q8_0（20.3 GiB）で RAM 側も重い。

VRAM 必要量 14.1 GiB vs 26.9 GiB だから Compact が有利、という見立ては外れ。8GB では GGUF のほうが速い。Balanced/Ultra はさらに VRAM を食うので論外。

品質で区別する件: 品質優先 = 今の `qwen4-128k`（Q4_K_XL、50 tok/s）が速度も上なので、実質これ一択。`qwen4-compact` プリセットは保存済み（`strata runtime start --profile launch-qwen4-compact` で切替可）だが、8GB では使う理由がない。

サーバーは停止、VRAM 1119 MiB。ディスクは Compact 一式で 47 GB 消費（空き 167.1 GB）。不要なら削除可。

## 追記：strata bench の正式測定（12/07）

`strata bench` を回した。3分51秒、21/21 リクエスト成功、失敗 0。128K 設定、中央値：

| ケース | prefill | decode | TTFT | 合計 |
| --- | --- | --- | --- | --- |
| short（約80 tok） | — | 48.2（45.1–49.3） | 0.83s | 11.4s |
| prompt 4K | 928 tok/s | 44.0（43.4–49.1） | 4.42s | 16.0s |
| prompt 16K | 1000 tok/s | 45.7（42.5–47.1） | 16.42s | 27.5s |

prefill の実力は約 1000 tok/s。前にログから拾った 300〜460 tok/s は会話キャッシュ再利用時の値だった。decode は文脈が伸びても 44〜48 tok/s でほぼ横ばい。専門家キャッシュが効いている。

品質チェックは 10/12 合格。落ちたのは I2 と R4、「JSON を 1 個だけ返す」指示に沿わず前後に文章が付いた。ツール呼び出し 4/4、検索 3/4、指示 3/4 は合格。

注意：ベンチは reasoning_effort xhigh・512 トークン上限で実行。性能リクエストは全部「上限到達（思考中に切れた）」なので、合計は回答完了までの時間ではなく上限までの時間。4K では最初の回答まで 14.7 秒かかっている（xhigh の思考が長い）。opencode で体感が重いなら reasoning_effort を medium/low に下げるのが効く。

モデルファイルは SATA SSD（TOSHIBA THNSNJ512GCSU）上。専門家の読み出しが絡むので、NVMe に移すと底上げの余地あり。

レポート：`D:\code\bench-results\2026-12-07-standard-rtx-4060-64c4e377\README.md`（詳細は outputs.jsonl）。ベンチ後サーバーは停止、VRAM 1015 MiB。

## Qwen4が作った例

- [works — 一枚刷り](https://works.kuboes.workers.dev/)。HTML一枚にCSSもJSも詰めた、墨と朱と生成りの三色のページ。
- [音を、つくる。｜MUSIC COMPOSER](https://music-site.kuboes.workers.dev/)。作曲家のポートフォリオサイト。作・編曲、作品一覧、ディスコグラフィ。

どっちもQwen4が作った。

## FreeTokenはやめた

FreeTokenはやめた。使うべきではない。

## 未検証

- Strataの128K実埋め時の挙動
- Hakua/Sisyphbaousの実機測定（SASSがsm_86/sm_120向けで4060のsm_89対象外、IQ2系で品質低下のため優先度低）
- IQ4_XSの実速度
- 定常 50 tok/s への低下の原因切り分け（--tune quick の再調整は未実施。strata bench による 128K 再測定は実施済み）
- Compact の strata tune による再チューニング（未実施。26.5% という VRAM 配分が根本なので 3 倍は詰まらないと判断）
- reasoning_effort を下げた場合の速度・体感（--condition medium での再ベンチは未実施）

## 注意

数字は全部自分の環境での実測で、きれいなベンチマークじゃない。測り方も条件も一回きり。
