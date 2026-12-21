#!/usr/bin/env python3
"""VBAT_Monitor の換算・A4 の電圧・誤差を計算する(docs/vbatt_monitor.md の表の元)。

使い方: python3 VBAT_Monitor/tools/calc.py
"""

import itertools

# 回路定数(回路図 VBAT_Monitor.kicad_sch と同じ)
R_TOP = 3 * 300e3  # R1〜R3
R_BOT = 100e3  # R4
R_IN = 10e3  # R5, R6
R_FB = 20e3  # R7, R8
R_OUT = 100.0  # R10
# ECU シールド Rev 2.05 以降の J21(V_MON)
R47 = 100e3  # +5V へのプルアップ
V5 = 5.0  # シールドの 5V(ADC の基準)

# AMC3311(SBASAQ5A)
AMC_GAIN_ERR = 0.002  # ±0.2%(25℃)
AMC_GAIN_DRIFT = 40e-6  # ±40ppm/℃
AMC_VOS = 1e-3  # ±1mV
AMC_IIB = 15e-9  # ±15nA
AMC_RIN = 1e9
AMC_VCM = (1.39, 1.44, 1.49)
AMC_CLIP_IN = 2.516
AMC_CLIP_OUT = 2.49
# TLV9001(SBOS833R)
OPA_VOS = 1.6e-3  # ±1.6mV(5V、25℃)
OPA_SWING = 0.020  # 出力が電源から 20mV まで(RL 10kΩ)
TOL = 0.001  # 0.1% 抵抗


def k_div(rt=R_TOP, rb=R_BOT):
    return rb / (rt + rb)


def v_out(vbat):
    """OP アンプの出力(理想)。"""
    vin = vbat * k_div()
    vd = min(vin, AMC_CLIP_IN) if vin <= 2.0 else min(AMC_CLIP_OUT, vin)
    return min(2 * vd, V5 - OPA_SWING)


def v_a4(vo):
    """シールドの A4 の電圧(C17 が充電し終わった状態。R48 には電流が流れない)。"""
    return vo + (V5 - vo) * R_OUT / (R_OUT + R47)


def diff_amp(vp, vn, r5, r6, r7, r8, vos=0.0):
    """差動アンプの出力。vp, vn は AMC3311 の OUTP / OUTN。"""
    v_plus = vp * r7 / (r5 + r7)
    return (v_plus + vos) * (1 + r8 / r6) - vn * r8 / r6


def table():
    print("VBAT [V] | 入力 IN [V] | OP アンプ出力 [V] | A4 [V] | 5 × A4 [V]")
    for vbat in (5.4, 8.0, 10.0, 12.0, 14.4, 16.8, 20.0, 22.5, 32.0):
        vin = vbat * k_div()
        vo = v_out(vbat)
        a4 = v_a4(vo)
        print("%5.1f | %.3f | %.3f | %.3f | %.2f" % (vbat, vin, vo, a4, 5 * a4))
    print("fail-safe: OP アンプ出力 0.02V 以下 → A4 %.3f V" % v_a4(OPA_SWING))
    print("J2 の断線: A4 = 5V(R47 のプルアップ)")


def errors(vbat=14.4):
    vin_nom = vbat * k_div()
    print("\n誤差(VBAT = %.1fV、IN = %.3fV、25℃、最悪値)" % (vbat, vin_nom))
    # 分圧の比
    worst = 0.0
    for st, sb in itertools.product((-1, 1), repeat=2):
        k = k_div(R_TOP * (1 + st * TOL), R_BOT * (1 + sb * TOL))
        worst = max(worst, abs(k / k_div() - 1))
    rth = R_TOP * R_BOT / (R_TOP + R_BOT)
    items = [
        ("分圧の比(0.1% × 4 本)", worst),
        ("AMC3311 のバイアス電流 15nA × %.0fkΩ" % (rth / 1e3), AMC_IIB * rth / vin_nom),
        ("AMC3311 の入力抵抗 1GΩ による分圧のずれ", rth / AMC_RIN),
        ("AMC3311 のオフセット ±1mV", AMC_VOS / vin_nom),
        ("AMC3311 のゲイン誤差", AMC_GAIN_ERR),
    ]
    # 差動アンプ: 抵抗 4 本の公差と、出力の同相電圧の範囲の組み合わせ
    vd = vin_nom
    ideal = 2 * vd
    worst_amp = 0.0
    for s in itertools.product((-1, 1), repeat=4):
        r5, r6, r7, r8 = (r * (1 + si * TOL) for r, si in zip((R_IN, R_IN, R_FB, R_FB), s))
        for vcm in AMC_VCM:
            vo = diff_amp(vcm + vd / 2, vcm - vd / 2, r5, r6, r7, r8)
            worst_amp = max(worst_amp, abs(vo / ideal - 1))
    items.append(("差動アンプの抵抗(0.1% × 4 本、同相電圧 1.39〜1.49V)", worst_amp))
    items.append(("TLV9001 のオフセット 1.6mV × 3", OPA_VOS * 3 / ideal))
    items.append(("R10 とシールドの R47 のプルアップ", v_a4(ideal) / ideal - 1))
    total = 0.0
    rss = 0.0
    for name, e in items:
        print("  %-48s ±%.3f%%  (±%.0f mV @VBAT)" % (name, e * 100, e * vbat * 1e3))
        total += abs(e)
        rss += e * e
    print("  %-48s ±%.2f%%  (±%.2f V)" % ("合計(最悪値の和)", total * 100, total * vbat))
    print("  %-48s ±%.2f%%  (±%.2f V)" % ("合計(二乗和の平方根)", rss**0.5 * 100, rss**0.5 * vbat))
    drift = AMC_GAIN_DRIFT * 60
    print("  参考: AMC3311 のゲインの温度ドリフト(25→85℃) ±%.2f%%" % (drift * 100))
    print("  参考: ADC の基準(シールドの 5V)の誤差はそのまま乗る。USB 給電で 4.8V なら +%.1f%%" % ((5 / 4.8 - 1) * 100))
    print("  参考: 10 ビットの ADC の 1 LSB = %.1f mV → VBAT で %.0f mV" % (5 / 1024 * 1e3, 5 / 1024 * 5e3))


def misc():
    print("\nその他")
    print("  分圧の電流: 16.8V で %.1f µA、14.4V で %.1f µA" % (16.8 / (R_TOP + R_BOT) * 1e6, 14.4 / (R_TOP + R_BOT) * 1e6))
    rth = R_TOP * R_BOT / (R_TOP + R_BOT)
    print("  C1 10nF との遮断周波数: %.0f Hz" % (1 / (2 * 3.14159 * rth * 10e-9)))
    print("  C10/C11 1nF と R7/R8 20kΩ の遮断周波数: %.0f Hz" % (1 / (2 * 3.14159 * 20e3 * 1e-9)))
    print("  IN が 2.0V(線形範囲の上限)になる VBAT: %.1f V" % (2.0 / k_div()))
    print("  A4 が 4.5V(断線と判定)を超える VBAT: %.1f V" % (4.5 / 2 / k_div()))
    for v in (16.8, 32.0):
        print("  R1〜R3 のうち 1 本が短絡したとき、VBAT %.1fV での IN: %.2f V" % (v, v * R_BOT / (R_TOP * 2 / 3 + R_BOT)))
    print("  無給電時に IN の ESD ダイオードへ流れる電流(32V): %.0f µA(絶対最大 10mA)" % ((32 * k_div() - 0.5) / rth * 1e6))
    print("  OP アンプの + 入力の同相電圧(最大): %.2f V(TLV9001 の切り替わり領域 3.6V より下)" % ((1.49 + 1.0) * R_FB / (R_IN + R_FB)))
    print("  AMC3311 の消費電流: 28.5mA typ / 41mA max → 5V で %.2f / %.2f W" % (0.0285 * 5, 0.041 * 5))


if __name__ == "__main__":
    table()
    errors()
    misc()
