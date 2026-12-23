# StrataとDelta-HydraGen、RTX 4060 8GBでどっちが速いか試した

XでDelta-HydraGenのベンチ投稿を見た。Qwen4-35B-A3BでRTX 4070 Ti 10GB制限113.8 tok/s、投稿者自身「Strataとの比較が見たい」と締めていた。同じGGUFで比べた。

## 結果

このRTX 4060 8GBではStrataが約3.5倍速い。

| 設定 | decode tok/s（256トークン、temp=0、同一プロンプト） |
| --- | --- |
| Strata（0.1.79エンジン、MTP/spec 2・expert profile・KV int8） | 28.3 / 26.8（約27.6） |
| Delta-HydraGen 0.1.0-beta.11 既定（MTP自動オフ、experts RAM 19.9GiB＋GPUキャッシュ320枠、PLE 11.5GBはディスク） | 8.0 / 8.0 |
| Delta --lager-gib 9 --bilder aus（PLEをRAMに） | 6.4 |
| Delta --entwurf mtp --mtp-weichen aus（MTP強制） | 1.2 / 1.5 |

環境: RTX 4060 8GB / Ryzen 5 4500 / RAM 48GB / ドライバ 621.14 / PCIe Gen3 x8。モデルはQwen4-35B-A3B-UD-Q4_K_XL。

## 理由

Deltaの114 tok/sはRTX 4070 Ti（実12GB・PCIe Gen5・RAM 128GB・Linux）でMTPとCUDAグラフが乗る前提。8GBではMTPが「weichen」で落ち、PLEテーブルもexperts用ピン留めRAMと競合してディスクから毎回読むうえ、ホスト主導のexpertスケジュール（グラフなし）になるため。

Strataは事前準備済みプロファイルとMTPでこの8GBに合わせて詰めているぶん速い、という結果。

llama.cpp / Basaltは未測定で、DeltaはWindows版のみ（FAQの速さはLinux 4070 Ti値）なので、そこは条件が揃っていない。RTX 5090クラスなら差が逆転する可能性がある。
