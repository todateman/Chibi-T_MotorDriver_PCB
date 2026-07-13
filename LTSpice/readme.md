# Chibi-T Motor Driver (LTspice用)

このフォルダには、LTspiceでスターターモーター駆動回路をシミュレーションするためのファイルが含まれています。

## 内容物

- `Chibi-T_MotorDriver.asc` : 回路図ファイル
- `Chibi-T_MotorDriver.lib` : モデルファイル（IRLZ34N, MBR10100, P6KE62A）
- `Chibi-T_MotorDriver.plt` : 波形プロット設定（STR_TRG, STR-, I(Vin)）
- `README_Edited.md` : このファイル

## シミュレーション手順

1. `.asc`, `.lib`, `.plt` を同じフォルダに保存
2. `.asc` をLTspiceで開く
3. Run ボタンでシミュレーション開始
4. 入力・出力・電流の波形が自動表示されます

## 補足

- `.tran 50m` が設定されています
- モデルは簡易版ですが実用的な挙動を再現します
