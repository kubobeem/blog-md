# Puli / Magnitude / GSQ-RCO / StrataをRTX 4060 8GBで回してみた

StrataとDelta-HydraGenの比較の続きで、Puli、Magnitude 2bit、GSQ-RCO IQ2_XS、Strata v0.13.4aも同じPCで回してみた。

## 結論

このPC（RTX 4060 8GB / RAM 48GB / Windows）ではGSQ-RCO IQ2_XS + llama.cppが一番速い。decode 2.0 tok/s。

| 構成 | decode | prefill | 結果 |
| --- | ---: | ---: | --- |
| GSQ-RCO IQ2_XS + llama.cpp（-ngl 44、8層CPU） | 2.0 tok/s | 42.3 tok/s | 1位 |
| Strata v0.13.4a + MoE-4 Q4_K（VRAM 6GB / RAMオフロード） | 0.62 tok/s | 0.63 tok/s | 331秒で128トークン |
| Loyal Puli 30B + PyTorch/Triton（SDPA差し替え） | 0.51 tok/s | 1.26 tok/s | 313秒 |
| Magnitude 2bit | — | — | 「あと1.4GB必要」でロード拒否 |
| Betelgeuse | — | — | 12GB SM86 / Linux専用でこのPCでは不可 |

同じ172入力→128出力ではないので厳密な横並びではないが、桁が違うので順位は変わらない。GSQ-RCOは67秒、他は5分超。

## メモ

投稿の自慢値（49.74 / 30超 / 45 tok/s等）は12GB以上のGPUに全部載せた場合の数字で、8GBのこのPCではRAMオフロードで1/20〜1/100になる。「一番速い」はハードウェア次第、というのが実測の答え。

StrataはGSQ-RCO（BF16 embedding）だとCUDAに乗せられずCPU参照に落ちるため、MoE-4 Q4_K（15.99GB）側で検証した。

Puliは起動・生成自体は成功した。Windows版torch 2.6に公式のFlashAttention演算が無くSDPAに差し替えた計測なので、公式ランナー（MLX/CUDA Linux）の値ではない。Tritonの三元重みカーネルが1行列1.6ms×多数で約0.5 tok/sに留まった。attention自体は1.5msなので律速ではない。

Magnitudeはこの8GB VRAMで「あと1.4GB必要」と自身の適合判定でロードを拒否した。実速度は未確認で、8GB VRAMでは全候補がオフロード前提のため、この順位は12GB以上のGPUでは変わり得る。
