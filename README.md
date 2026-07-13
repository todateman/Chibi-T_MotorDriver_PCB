# Chibi-T MotorDriver PCB

Arduino Uno R4 Minima の DC5V 信号(ON=Hi / OFF=Low)で、DC12V 車載負荷を駆動するローサイドスイッチ基板です。

- **INJ チャンネル**: フューエルインジェクタ駆動(IRLZ34N ×1)
- **STR チャンネル**: スターターリレー(マグネットスイッチ)コイル駆動(IRLZ34N ×2 並列)

> **重要な制約**
> STR チャンネルで駆動できるのは **2端子(フローティング)のリレーコイル/ソレノイドのみ**。
> 車体アース式(片端子)のスターターモーター本体は、ローサイドスイッチ構成では原理的に駆動できません。
> また、クランキング電流(80〜150A)は FET・端子台・基板パターンの定格を大きく超えるため、
> モーター本体の大電流は必ず純正スターターリレーの接点側に流してください。

## 回路構成(Rev1.00 修正後)

| 項目 | 内容 |
| --- | --- |
| FET | IRLZ34N(ロジックレベル、VDSS=55V)。5V 直接駆動 |
| ゲート回路 | INJ: R1=100Ω + R2=10kΩプルダウン / STR: R3,R6=22Ω + R4,R7=10kΩプルダウン |
| フライバック | INJ: D1 MBR3060FCT / STR: D2,D3 MBR10100CT(いずれも負荷両端) |
| D4 | P6KE33A — STR ドレイン–GND 間クランプ(VCL max 45.7V < VDSS 55V) |
| D5 | P6KE24A — 12V 入力サージ保護(ロードダンプ/イグニッションノイズ対策) |
| スナバ | C3 0.1µF + R9 100Ω(STR 負荷両端) |

## コネクタ

| コネクタ | 用途 | 接続先 |
| --- | --- | --- |
| J1 (INJ) | インジェクタ出力 | 1,2: +12V / 3,4: INJ−(スイッチ側) |
| J2 (STR) | スターターリレーコイル出力 | 1,2: +12V / 3,4: STR−(スイッチ側) |
| J3 (TRG_IN) | トリガ入力 (Arduino 5V 信号) | 1: INJ_TRG / 2: STR_TRG / 3:GND |
| J4 (POWER_IN) | 12V 電源入力 | 1,2: +12V / 3,4: GND |
| J5 (POWER_OUT) | 12V 電源出力(渡り) | 1,2: +12V / 3,4: GND |

## 2026-07 修正内容

旧回路で「STR 出力に 12V ソレノイドを接続しても動作しない」不具合があり、以下を修正した。

1. **TRG_GNDを新設** — トリガコネクタに GND がなく、Arduino との共通 GND 経路が存在しなかった(不動作の直接原因)
2. **R5/R8(0.1Ω ソース抵抗)を削除** — VGS を食って電流制限と異常発熱を招くため、Q2/Q3 ソースを直接 GND へ(重負荷時: 損失 33W → 約14W)
3. **D4 を P6KE62A → P6KE33A に変更し、負荷両端 → ドレイン–GND 間へ移設** — 旧構成はクランプ電圧(最大85V)が FET 耐圧 55V を超え、保護として機能していなかった
4. **D5(P6KE24A)を追加** — 12V 入力にサージ保護がなかった
5. **C1/C2(0.01µF ゲートコンデンサ)を削除** — スイッチング損失増の要因で、リレー駆動には不要

修正前の回路図は `Chibi-T_MotorDriver.kicad_sch.bak_before_fix` として保存してあります。

## シミュレーション(LTSpice フォルダ)

| ファイル | 内容 |
| --- | --- |
| `Chibi-T_MotorDriver_fixed.cir` | 修正後 STR チャンネル(ソレノイド 8Ω/30mH)。LTspice で開いて Run |
| `Chibi-T_MotorDriver_INJ.cir` | INJ チャンネル(インジェクタ 12Ω/10mH) |
| `irlz34n.spi` | IRLZ34N SPICE モデル(.cir から参照。同フォルダに置くこと) |
| `simulation_results_fixed.png` / `simulation_results_INJ.png` | 検証結果波形 |
| `Chibi-T_MotorDriver.asc` / `.cir` / `.lib` / `.plt` | 旧回路の検討用ファイル(参考) |

検証結果の要点:

- STR: ソレノイド負荷で定常 1.5A、ON 時 V(STR−)≈18mV、ターンオフは約 12.7V にクランプ。  
  フライバック故障時も D4 が 35V でクランプし耐圧内
- INJ: 保持電流 1A(高抵抗品)で正常動作。
  高速化のため INJ−–GND 間に P6KE33A(約 0.26ms)
- Arduino GND 未接続を模擬すると負荷電流 0A(旧不具合を再現)

## 使い方

1. J4 に車両 12V(バッテリー)を接続
2. J3 に Arduino(5V) のデジタル出力を接続(INJ_TRG / STR_TRG / GND)
3. J1 にインジェクタ、J2 にスターターリレーのコイルを接続(いずれも 2 端子負荷)
4. 出力ピンを HIGH にすると対応チャンネルが ON

## ファイル構成

```txt
Chibi-T_MotorDriver_PCB/
├── Chibi-T_MotorDriver.kicad_pro / .kicad_sch / .kicad_pcb   KiCad プロジェクト
├── Chibi-T_MotorDriver.kicad_sch.bak_before_fix              修正前バックアップ
├── LTSpice/                                                  シミュレーション一式
├── Phoenix Contact/                                          端子台ライブラリ(1017503 / 1017531)
├── IRF3710/ , Heatsink_*.pretty , logos.pretty               その他ライブラリ
└── production/                                               製造データ
```
