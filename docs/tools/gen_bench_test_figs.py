#!/usr/bin/env python3
"""docs/bench_test.md の図(基板図 + プローブ・負荷の接続先)を作る。

KiCad 同梱の Python で実行する(pcbnew と cairosvg を使うため):

    /Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3 \
        docs/tools/gen_bench_test_figs.py

基板の絵は kicad-cli で書き出した F.Cu / F.Mask / F.SilkS / Edge.Cuts を色を変えて重ね、
パッドの座標は .kicad_pcb から読む。基板を直したら再実行すれば、測定点は図の上で追従する
(札や外付け機器の位置は手で決めているので、部品を大きく動かしたときは見直す)。
出力: docs/images/bench_test/*.png
"""
import os
import re
import subprocess
import tempfile
from xml.sax.saxutils import escape

import cairosvg
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PCB = os.path.join(ROOT, "Chibi-T_MotorDriver.kicad_pcb")
OUT = os.path.join(ROOT, "docs", "images", "bench_test")
KICAD_CLI = os.environ.get(
    "KICAD_CLI", "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli")

# 描画範囲(基板左上を原点とする mm)
X0, X1, Y0, Y1 = -62.0, 207.0, -34.0, 140.0
PX_PER_MM = 6.8
FONT = "Hiragino Sans, Hiragino Kaku Gothic ProN, sans-serif"

RED = "#D62728"
BLACK = "#222222"
GRAY = "#8A8A8A"
MARK = "#E6007E"  # 測定点の丸と引き出し線
BADGE = {"r": RED, "k": BLACK, "g": GRAY}
C = {  # 配線の色
    "+": "#D62728", "-": "#222222", "INJ": "#E67E00", "IGN": "#2CA02C",
    "STR": "#1F5FBF", "MON": "#8E44AD",
}

# 層ごとの色の置き換え(KiCad の既定色 → 図の色)
LAYERS = [
    ("F.Cu", {"#C83434": "#EADCCB"}),
    ("F.Mask", {"#D864FF": "#C9A24A"}),
    ("F.SilkS", {"#F2EDA1": "#3A3A3A"}),
    ("Edge.Cuts", {"#D0D2CD": "#222222"}),
]


# ---------------------------------------------------------------- 基板データ
board = pcbnew.LoadBoard(PCB)
_bb = board.GetBoardEdgesBoundingBox()
_edge_w = min(pcbnew.ToMM(d.GetWidth()) for d in board.GetDrawings()
              if d.GetLayer() == pcbnew.Edge_Cuts)
OX = pcbnew.ToMM(_bb.GetX()) + _edge_w / 2
OY = pcbnew.ToMM(_bb.GetY()) + _edge_w / 2
BW = pcbnew.ToMM(_bb.GetWidth()) - _edge_w
BH = pcbnew.ToMM(_bb.GetHeight()) - _edge_w
_fps = {f.GetReference(): f for f in board.GetFootprints()}


def pad(ref, num, idx=0):
    """部品 ref のパッド num の座標(基板左上原点の mm)。同じ番号が複数あるときは idx 番目。"""
    pads = [p for p in _fps[ref].Pads() if p.GetNumber() == str(num)]
    p = pads[idx].GetPosition()
    return (pcbnew.ToMM(p.x) - OX, pcbnew.ToMM(p.y) - OY)


# ヒートシンクを測る目印: フットプリントの左側の取り付け穴(Edge.Cuts の円)の右隣
_hs_holes = sorted(
    (pcbnew.ToMM(g.GetCenter().x) - OX, pcbnew.ToMM(g.GetCenter().y) - OY)
    for f in board.GetFootprints() if f.GetFPIDAsString().startswith("Heatsink")
    for g in f.GraphicalItems()
    if g.GetLayer() == pcbnew.Edge_Cuts and g.GetShape() == pcbnew.SHAPE_T_CIRCLE)
HS = (_hs_holes[0][0] + 6.0, _hs_holes[0][1])

# 端子(ねじなし端子台は 1 極に 2 ピンある。電線の差し込み口に近い側を使う)
J1 = {n: pad("J1", n, -1) for n in range(1, 5)}
J2 = {n: pad("J2", n) for n in range(1, 5)}
J3 = {n: pad("J3", n, -1) for n in range(1, 6)}
J4 = {n: pad("J4", n) for n in range(1, 5)}
J5 = {n: pad("J5", n) for n in range(1, 5)}
J6 = {n: pad("J6", n, -1) for n in range(1, 3)}
J7 = {n: pad("J7", n, -1) for n in range(1, 3)}
TP = {n: pad(f"TP{n}", 1) for n in range(1, 6)}


def board_svg():
    parts = []
    with tempfile.TemporaryDirectory() as tmp:
        for layer, colors in LAYERS:
            out = os.path.join(tmp, layer + ".svg")
            subprocess.run([KICAD_CLI, "pcb", "export", "svg", "--mode-single",
                            "--page-size-mode", "2", "--exclude-drawing-sheet",
                            "-l", layer, "-o", out, PCB],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            s = open(out, encoding="utf-8").read()
            s = s[s.index(">", s.index("<svg")) + 1: s.rindex("</svg>")]
            s = re.sub(r"<title>.*?</title>|<desc>.*?</desc>", "", s, flags=re.S)
            for a, b in colors.items():
                s = re.sub(a, b, s, flags=re.I)
            parts.append(f"<g>{s}</g>")
    bg = f'<rect x="0" y="0" width="{BW:.3f}" height="{BH:.3f}" rx="2" fill="#FBF8F1"/>'
    return f'<defs><g id="board">{bg}{"".join(parts)}</g></defs>'


# ---------------------------------------------------------------- 描画部品
def text_w(s, size):
    return sum((1.0 if ord(c) > 0x2000 else 0.62) for c in s) * size


def text(x, y, s, size=2.8, anchor="start", weight="normal", color="#111", halo=True):
    s = escape(s)
    common = (f'x="{x:.2f}" y="{y:.2f}" font-family="{FONT}" font-size="{size}" '
              f'font-weight="{weight}" text-anchor="{anchor}"')
    h = (f'<text {common} fill="none" stroke="#FFFFFF" stroke-width="{size * 0.3:.2f}" '
         f'stroke-linejoin="round">{s}</text>') if halo else ""
    return h + f'<text {common} fill="{color}">{s}</text>'


def badge(x, y, n, color):
    return (f'<circle cx="{x:.2f}" cy="{y:.2f}" r="1.95" fill="{color}" stroke="#FFFFFF" '
            f'stroke-width="0.35"/>' + text(x, y + 0.9, str(n), 2.5, "middle", "bold",
                                             "#FFFFFF", halo=False))


def marker(pt, r=1.4):
    return (f'<circle cx="{pt[0]:.2f}" cy="{pt[1]:.2f}" r="{r}" fill="none" stroke="{MARK}" '
            f'stroke-width="0.5"/>')


def callout(pts, anchor, side, label, badges=(), r=1.4):
    """測定点 pts(1 点または点のリスト)に丸を付け、anchor に「番号バッジ + 名前」の札を出す。
    side='r' なら札は anchor から右へ、'l' なら左へ伸びる。
    badges は (番号, 'r'=赤プローブ | 'k'=黒プローブ | 'g'=目視など)。"""
    if isinstance(pts[0], (int, float)):
        pts = [pts]
    ax, ay = anchor
    size = 2.7
    w = 1.4 + len(badges) * 4.4 + text_w(label, size) + 1.6 + (0.6 if badges else 0)
    x0 = ax if side == "r" else ax - w
    out = []
    for pt in pts:
        out += [marker(pt, r),
                f'<line x1="{pt[0]:.2f}" y1="{pt[1]:.2f}" x2="{ax:.2f}" y2="{ay:.2f}" '
                f'stroke="{MARK}" stroke-width="0.35"/>']
    out.append(f'<rect x="{x0:.2f}" y="{ay - 2.9:.2f}" width="{w:.2f}" height="5.8" rx="1.2" '
               f'fill="#FFFFFF" stroke="{MARK}" stroke-width="0.35"/>')
    bx = x0 + 1.4 + 1.95
    for n, c in badges:
        out.append(badge(bx, ay, n, BADGE[c]))
        bx += 4.4
    tx = (bx - 4.4 + 1.95 + 0.9) if badges else x0 + 1.6
    out.append(text(tx, ay + 1.0, label, size, halo=False))
    return "".join(out)


def wire(points, color, width=0.8, dash=None):
    d = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
    da = f' stroke-dasharray="{dash}"' if dash else ""
    x, y = points[0]
    return (f'<polyline points="{d}" fill="none" stroke="#FFFFFF" stroke-width="{width + 0.6}" '
            f'stroke-linejoin="round" stroke-linecap="round"/>'
            f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{width}" '
            f'stroke-linejoin="round" stroke-linecap="round"{da}/>'
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="1.0" fill="{color}" stroke="#FFFFFF" '
            f'stroke-width="0.3"/>')


def box(x, y, w, h, title, lines=(), fill="#FFFFFF", stroke="#555555", badges=()):
    s = [f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="1.5" '
         f'fill="{fill}" stroke="{stroke}" stroke-width="0.45"/>',
         text(x + 2, y + 4.8, title, 3.0, weight="bold", halo=False)]
    for i, ln in enumerate(lines):
        s.append(text(x + 2, y + 9.2 + i * 3.9, ln, 2.5, halo=False, color="#333"))
    for i, (n, c) in enumerate(badges):
        s.append(badge(x + w - 3.2 - i * 4.4, y + 3.6, n, BADGE[c]))
    return "".join(s)


def inline_box(cx, cy, w, h, label, stroke=RED):
    """配線の途中に入れる部品(ヒューズ・スイッチ)。"""
    return (f'<rect x="{cx - w / 2:.2f}" y="{cy - h / 2:.2f}" width="{w:.2f}" height="{h:.2f}" '
            f'rx="1" fill="#FFF4E0" stroke="{stroke}" stroke-width="0.45"/>'
            + text(cx, cy + 0.9, label, 2.5, "middle", halo=False))


def term(x, y, label, side="l"):
    """装置の箱の端子名(箱の縁の内側に書く)。"""
    if side == "l":
        return text(x + 1.2, y + 0.9, label, 2.3, "start", halo=False, color="#333")
    if side == "r":
        return text(x - 1.2, y + 0.9, label, 2.3, "end", halo=False, color="#333")
    if side == "t":
        return text(x, y + 3.2, label, 2.3, "middle", halo=False, color="#333")
    return text(x, y - 1.2, label, 2.3, "middle", halo=False, color="#333")


def inset(region, at, scale, label, links):
    """基板の一部 region=(x, y, w, h) を at=(x, y) に scale 倍で拡大して描く。
    links は基板側の枠の角と拡大図の角を結ぶ組 [((0|1, 0|1), (0|1, 0|1)), ...]。
    戻り値は (svg, 基板座標 → 図の座標の変換関数)。"""
    rx, ry, rw, rh = region
    ax, ay = at
    w, h = rw * scale, rh * scale

    def T(p):
        return (ax + (p[0] - rx) * scale, ay + (p[1] - ry) * scale)

    s = [f'<rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" fill="none" stroke="#555" '
         f'stroke-width="0.35" stroke-dasharray="1,0.7"/>']
    for (i, j), (k, l) in links:
        s.append(f'<line x1="{rx + i * rw}" y1="{ry + j * rh}" x2="{ax + k * w}" y2="{ay + l * h}" '
                 f'stroke="#555" stroke-width="0.3" stroke-dasharray="1,0.7"/>')
    s += [f'<svg x="{ax}" y="{ay}" width="{w}" height="{h}" viewBox="{rx} {ry} {rw} {rh}">'
          f'<use xlink:href="#board"/></svg>',
          f'<rect x="{ax}" y="{ay}" width="{w}" height="{h}" fill="none" stroke="#555" '
          f'stroke-width="0.45"/>',
          text(ax, ay - 1.5, label, 2.6, color="#333")]
    return "".join(s), T


def legend(probe=True, gray=False, extra=()):
    x, y = X0 + 3, Y1 - 4
    s = []
    if probe:
        s += [badge(x + 2, y - 1, "n", RED), text(x + 5, y, "テスターの赤(+)", 2.6),
              badge(x + 30, y - 1, "n", BLACK), text(x + 33, y, "テスターの黒(COM)", 2.6)]
        x += 60
        if gray:
            s += [badge(x + 2, y - 1, "n", GRAY), text(x + 5, y, "テスターを使わない確認", 2.6)]
            x += 40
        s.append(text(x, y, "番号は表の No.(同じ番号の赤・黒を当てる)", 2.6))
        x += 66
    for color, label, dash in extra:
        da = f' stroke-dasharray="{dash}"' if dash else ""
        s += [f'<line x1="{x:.2f}" y1="{y - 1:.2f}" x2="{x + 7:.2f}" y2="{y - 1:.2f}" '
              f'stroke="{color}" stroke-width="0.9"{da}/>', text(x + 9, y, label, 2.6)]
        x += 9 + text_w(label, 2.6) + 5
    return "".join(s)


def frame(y0, y1):
    """図の縦の範囲を決める(各図の最初に呼ぶ。legend() はこの下端に置かれる)。"""
    global Y0, Y1
    Y0, Y1 = y0, y1


def figure(name, title, subtitle, body):
    w, h = X1 - X0, Y1 - Y0
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           f'width="{w * PX_PER_MM:.0f}" height="{h * PX_PER_MM:.0f}" '
           f'viewBox="{X0} {Y0} {w} {h}">' + BOARD
           + f'<rect x="{X0}" y="{Y0}" width="{w}" height="{h}" fill="#FFFFFF"/>'
           + text(X0 + 3, Y0 + 7, title, 4.6, weight="bold", halo=False)
           + text(X0 + 3, Y0 + 13, subtitle, 3.0, halo=False, color="#444")
           + '<use xlink:href="#board"/>' + body + "</svg>")
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name + ".png")
    cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=path)
    print("wrote", os.path.relpath(path, ROOT))


# ---------------------------------------------------------------- 図
def fig_stage0a():
    frame(-24, 124)
    b = [
        callout(HS, (-5, 8), "l", "ヒートシンク(金属部)", [(3, "r"), (4, "r")]),
        callout(J4[3], (-5, 60), "l", "J4-3 GNDPWR", [(1, "k")]),
        callout(J2[3], (40, 96), "l", "J2-3 STR_OUT(+)", [(3, "k"), (5, "r")]),
        callout(J6[1], (72, 104), "l", "J6-1 GNDPWR(IGN−)", [(2, "k")]),
        callout(J1[1], (89, 112), "r", "J1-1 GND", [(1, "r")]),
        callout(J1[4], (112, 96), "r", "J1-4 INJ−", [(4, "k"), (5, "k")]),
        callout(J3[5], (142, 76), "r", "J3-5 GND", [(2, "r")], r=1.15),
        legend(),
    ]
    figure("stage0a_isolation", "段階 0: 絶縁の確認(No.1〜5)",
           "電源なし。テスターの抵抗レンジで、すべて開放(MΩ 以上)になること", "".join(b))


def fig_stage0b():
    frame(-24, 122)
    b = [
        callout(J4[1], (-5, 42), "l", "J4-1 +BATT", [(8, "r"), (9, "k")]),
        callout(J4[3], (-5, 60), "l", "J4-3 GNDPWR", [(8, "k")]),
        callout(J2[1], (30, 90), "l", "J2-1 GNDPWR(−)", [(10, "r")]),
        callout(J2[3], (48, 102), "l", "J2-3 STR_OUT(+)", [(9, "r"), (10, "k")]),
        callout(J1[1], (82, 96), "l", "J1-1 GND", [(7, "k")]),
        callout(J1[2], (90, 110), "l", "J1-2 +12V", [(6, "r"), (7, "r")]),
        callout(J1[3], (104, 96), "r", "J1-3 INJ+(+12V)", [(6, "k")]),
        legend(),
    ]
    figure("stage0b_short_diode", "段階 0: 短絡・ダイオードの確認(No.6〜10)",
           "電源なし。No.6〜8 は抵抗レンジ、No.9・10 はダイオードレンジ(赤・黒の向きどおりに当てる)",
           "".join(b))


def fig_stage1():
    frame(-24, 118)
    px, py = -52, 66
    ins, T = inset((69, 48, 16, 10), (148, 30), 3.5, "拡大: U3(5V レギュレータ)と C10",
                   [((1, 0), (0, 0)), ((1, 1), (0, 1))])
    b = [
        box(px, py, 34, 22, "安定化電源", ["12〜14V", "電流制限 0.1〜0.2A"], badges=[(1, "g")]),
        wire([J4[1], (-14, J4[1][1]), (-14, py + 12), (px + 34, py + 12)], C["+"]),
        wire([J4[3], (-10, J4[3][1]), (-10, py + 17), (px + 34, py + 17)], C["-"]),
        term(px + 34, py + 12, "+", "r"), term(px + 34, py + 17, "−", "r"),
        callout(J5[1], (-20, 24), "l", "J5-1 +DCDC_IN", [(2, "r")]),
        callout(J5[3], (-20, 34), "l", "J5-3 GNDPWR", [(2, "k")]),
        ins,
        callout(T(pad("C10", 1)), (148, 76), "r", "C10 の左(IGT_5V)", [(3, "r")]),
        callout(T(pad("C10", 2)), (148, 84), "r", "C10 の右(GNDPWR)", [(3, "k")]),
        callout(J6[1], (72, 98), "l", "J6-1 GNDPWR", [(4, "k")]),
        callout(J6[2], (88, 106), "r", "J6-2 IGT", [(4, "r")]),
        legend(gray=True, extra=[(C["+"], "電源 +", None), (C["-"], "電源 −", None)]),
    ]
    figure("stage1_power", "段階 1: 給電(DC-DC はまだつながない)",
           "安定化電源を J4 につなぐ(J4-1/2 が +、J4-3/4 が −)。No.1 は電源の電流表示で見る",
           "".join(b))


def fig_stage2():
    frame(-24, 140)
    px, py = -40, 96
    dx, dy = -56, -2
    b = [
        box(px, py, 34, 22, "安定化電源", ["12〜14V", "電流制限 1A 程度"]),
        wire([J4[1], (-24, J4[1][1]), (-24, py)], C["+"]),
        wire([J4[3], (-30, J4[3][1]), (-30, py)], C["-"]),
        term(-24, py, "+", "t"), term(-30, py, "−", "t"),
        box(dx, dy, 36, 24, "RSD-30G-12", ["DC-DC コンバータ", "入力 9〜36V → 12V"]),
        # J5 → DC-DC 入力
        wire([J5[1], (-8, J5[1][1]), (-8, dy + 8), (dx + 36, dy + 8)], C["+"]),
        wire([J5[3], (-12, J5[3][1]), (-12, dy + 14), (dx + 36, dy + 14)], C["-"]),
        term(dx + 36, dy + 8, "IN+", "r"), term(dx + 36, dy + 14, "IN−", "r"),
        # DC-DC 出力 → J1
        wire([J1[2], (J1[2][0], 128), (dx + 6, 128), (dx + 6, dy + 24)], C["+"]),
        wire([J1[1], (J1[1][0], 125), (dx + 12, 125), (dx + 12, dy + 24)], C["-"]),
        term(dx + 6, dy + 24, "+V", "b"), term(dx + 12, dy + 24, "−V", "b"),
        callout(J1[2], (100, 96), "r", "J1-2 +12V", [(1, "r")]),
        callout(J1[1], (82, 104), "l", "J1-1 GND", [(1, "k")]),
        callout(J7[2], (142, 34), "r", "J7-2 GND", [(2, "k")]),
        callout(J7[1], (142, 44), "r", "J7-1 +12V", [(2, "r")]),
        callout([TP[1], TP[5]], (142, 54), "r", "TP1 +12V / TP5 GND でも測れる"),
        callout(J3[4], (142, 66), "r", "J3-4 V_MON", [(3, "r")], r=1.15),
        callout(J3[5], (142, 76), "r", "J3-5 GND", [(3, "k")], r=1.15),
        legend(extra=[(C["+"], "+", None), (C["-"], "−", None)]),
    ]
    figure("stage2_dcdc", "段階 2: DC-DC(RSD-30G-12)をつなぐ",
           "J5 → DC-DC の入力、DC-DC の出力 → J1-2(+)/ J1-1(−)。電流制限を 1A 程度に上げる",
           "".join(b))


def fig_stage3():
    frame(-34, 134)
    sx, sy = 150, 74
    ly = 108
    junction = (J3[3][0], sy + 16)
    ins, T = inset((74, 27, 16, 14), (148, -14), 3.5, "拡大: R3・R5・D6 付近",
                   [((1, 0), (0, 0)), ((1, 1), (0, 1))])
    b = [
        ins,
        callout([T(pad("R3", 1)), T(pad("R5", 1))], (150, 42), "r", "R3・R5 の左のパッド(ゲート)",
                [(5, "r")]),
        callout(T(pad("D6", 1)), (150, 50), "r", "D6 の上のパッド(+BATT)", [(5, "k")]),
        # 5V 電源(手動トリガ)
        box(sx, sy, 50, 26, "5V 電源(USB など)"),
        text(sx + 9, sy + 23, "+5V は試すチャンネルの 1 本だけ", 2.4, halo=False, color="#333"),
        wire([J3[5], (J3[5][0], sy + 10), (sx, sy + 10)], C["-"]),
        wire([J3[1], junction], C["INJ"], dash="1.4,0.9"),
        wire([J3[2], junction], C["IGN"], dash="1.4,0.9"),
        wire([J3[3], junction], C["STR"], dash="1.4,0.9"),
        wire([junction, (sx, sy + 16)], C["+"]),
        term(sx, sy + 10, "GND", "l"), term(sx, sy + 16, "+5V", "l"),
        # 負荷
        box(36, ly, 34, 14, "12V 電球", ["21〜55W(STR の負荷)"]),
        wire([J2[3], (J2[3][0], ly)], C["+"]),
        wire([J2[1], (J2[1][0], ly)], C["-"]),
        box(99, ly, 34, 14, "ソレノイドバルブ", ["12V(INJ の負荷)"]),
        wire([J1[3], (J1[3][0], ly)], C["+"]),
        wire([J1[4], (J1[4][0], ly)], C["-"]),
        # 測定点
        callout(TP[2], (104, -7), "l", "TP2 INJ−", [(1, "r"), (3, "r")]),
        callout(TP[5], (113, -11), "r", "TP5 GND", [(1, "k"), (2, "k"), (3, "k")]),
        callout(TP[4], (118, -3), "r", "TP4 シャント", [(2, "r")]),
        callout(J2[1], (46, 36), "l", "J2-1/2 GNDPWR(−)", [(4, "k")]),
        callout(J2[3], (70, 62), "r", "J2-3/4 STR_OUT(+)", [(4, "r")]),
        callout(J6[1], (66, 92), "r", "J6-1", [(6, "k")]),
        callout(J6[2], (84, 100), "r", "J6-2", [(6, "r")]),
        legend(extra=[(C["+"], "+", None), (C["-"], "− / GND", None),
                      (C["INJ"], "INJ", "1.4,0.9"), (C["IGN"], "IGT", "1.4,0.9"),
                      (C["STR"], "STR", "1.4,0.9")]),
    ]
    figure("stage3_manual_trigger", "段階 3: チャンネルごとの手動トリガ(ECU はつながない)",
           "電源と DC-DC は段階 2 のまま。5V の GND は J3-5 へ。J6(IGT)にはイグナイターをつながない",
           "".join(b))


def fig_stage4():
    frame(-24, 112)
    ex, ey = 150, 26
    rows = [  # (J3 の番号, シールドの端子, 色, y)
        (1, "J4-2 INJ", C["INJ"], 96),
        (2, "J1-2 IGN", C["IGN"], 92),
        (3, "J5-2 STR", C["STR"], 88),
        (4, "J21-2 V_MON", C["MON"], 84),
        (5, "J21-3 GND など", C["-"], 80),
    ]
    b = [box(ex, ey, 54, 78, "ECU シールド", fill="#F4F8FF", stroke="#1F5FBF"),
         text(ex + 2, ey + 26, "Chibi-T EFI RMC-RA4M1 Shield", 2.4, halo=False, color="#333"),
         text(ex + 2, ey + 30, "(Rev 2.03 以降)+ UNO R4 Minima", 2.4, halo=False, color="#333"),
         text(ex + 2, ey + 36, "J11 は 1 番 = GND、2 番 = +", 2.4, color=RED, halo=False),
         text(ex + 2, ey + 40, "(J7 と番号の極性が逆)", 2.4, color=RED, halo=False),
         text(ex + 2, ey + 46, "ECU は USB で PC へ", 2.4, halo=False, color="#333")]
    for n, name, color, y in rows:
        b.append(wire([J3[n], (J3[n][0], y), (ex, y)], color))
        b.append(term(ex, y, name, "l"))
    b += [
        wire([J7[2], (ex, J7[2][1])], C["-"]),
        wire([J7[1], (ex, J7[1][1])], C["+"]),
        term(ex, J7[2][1], "J11-1 (GND) → J7-2", "l"), term(ex, J7[1][1], "J11-2 (+) → J7-1", "l"),
        text(J3[1][0] - 2, 100, "J3: 左から INJ・IGN・STR・V_MON・GND", 2.6, "end"),
        legend(probe=False, extra=[(C["INJ"], "INJ", None), (C["IGN"], "IGN", None),
                                   (C["STR"], "STR", None), (C["MON"], "V_MON", None),
                                   (C["+"], "+12V", None), (C["-"], "GND", None)]),
    ]
    figure("stage4_ecu", "段階 4: ECU とつなぐ",
           "電源・DC-DC・負荷は段階 3 のまま。5V の手動トリガは外す", "".join(b))


LOAD_Y = 108  # 段階 5・6 の負荷の箱の上端


def battery():
    """バッテリー → 40A ヒューズ → 非常停止 → J4 の配線(段階 5・6 共通)。"""
    bx, by = -60, 34
    return [
        box(bx, by, 20, 26, "バッテリー", ["12V"]),
        wire([J4[1], (bx + 20, J4[1][1])], C["+"]),
        wire([J4[3], (bx + 20, J4[3][1])], C["-"]),
        term(bx + 20, J4[1][1], "+", "r"), term(bx + 20, J4[3][1], "−", "r"),
        inline_box(-31, J4[1][1], 10, 6, "40A"),
        inline_box(-16, J4[1][1], 14, 6, "非常停止"),
        text(-31, J4[1][1] - 4.5, "遅延型ヒューズ", 2.3, "middle"),
    ]


def str_load(title, lines):
    """J2 につなぐ負荷(モーターまたはバルブ)。"""
    return [
        box(36, LOAD_Y, 34, 14, title, lines),
        wire([J2[3], (J2[3][0], LOAD_Y)], C["+"]),
        wire([J2[1], (J2[1][0], LOAD_Y)], C["-"]),
    ]


def clamp(badges):
    """スターターの + の線を挟むクランプメーター。"""
    x, y = J2[3][0], 97
    return [
        f'<ellipse cx="{x:.2f}" cy="{y}" rx="3.6" ry="1.7" fill="none" stroke="{GRAY}" '
        f'stroke-width="1.1"/>',
        callout((x - 3.6, y), (44, y), "l", "クランプメーター(+ の線だけを挟む)", badges, r=0.6),
    ]


def d4(badges):
    """D4 の両端(FET の電圧降下)。badges は番号のリスト。"""
    return [
        callout(pad("D4", 2), (58, -5), "l", "D4 の左の足(STR_OUT)", [(n, "k") for n in badges]),
        callout(pad("D4", 1), (69, -5), "r", "D4 の右の足(+BATT)", [(n, "r") for n in badges]),
    ]


def fet_temp(badges):
    q2, q3 = pad("Q2", 2), pad("Q3", 2)
    return callout([(q2[0], q2[1] - 4), (q3[0], q3[1] - 4)], (83, 8), "r", "Q2・Q3 の温度", badges)


def fig_stage5():
    frame(-34, 140)
    ly = LOAD_Y
    b = battery() + str_load("スターターモーター", ["無負荷(圧縮なし)"]) + [
        box(72, ly, 27, 22, "イグナイター", ["+ コイル", "プラグは", "GNDPWR へ接地"],
            badges=[(2, "g")]),
        wire([J6[2], (J6[2][0], ly)], C["IGN"]),
        wire([J6[1], (J6[1][0], ly)], C["-"]),
        box(101, ly, 28, 14, "インジェクタ", ["10.7Ω など"]),
        wire([J1[3], (J1[3][0], ly)], C["+"]),
        wire([J1[4], (J1[4][0], ly)], C["-"]),
        # 測定点
        callout(TP[4], (145, 4), "r", "TP4 シャント", [(1, "r")]),
        callout(TP[2], (145, 14), "r", "TP2 INJ−(オシロ)", [(7, "r")]),
        callout(TP[5], (145, 24), "r", "TP5 GND", [(1, "k"), (7, "k")]),
        callout(J3[4], (145, 66), "r", "V_MON(PC の表示)", [(6, "g")], r=1.15),
        callout(J4[1], (-5, 24), "l", "J4-1/2 +BATT", [(3, "r"), (4, "r")]),
        callout(J4[3], (-5, 70), "l", "J4-3/4 GNDPWR", [(4, "k")]),
        callout(J2[3], (70, 62), "r", "J2-3/4 STR_OUT", [(3, "k")]),
        callout(HS, (-5, 8), "l", "ヒートシンクの温度", [(5, "g")]),
        fet_temp([(9, "g")]),
    ] + d4([10]) + clamp([(8, "g"), (10, "g")]) + [
        legend(gray=True, extra=[(C["+"], "+", None), (C["-"], "− / GNDPWR", None),
                                 (C["IGN"], "IGT", None)]),
    ]
    figure("stage5_real_load", "段階 5: 実負荷(無負荷のクランキング。No.1〜10)",
           "電源はバッテリー。+ 側のバッテリー直近に 40A 遅延型ヒューズと非常停止スイッチ。"
           "DC-DC と ECU は段階 4 のまま", "".join(b))


def fig_stage5b():
    frame(-34, 140)

    def mid(ref):
        p, q = pad(ref, 1), pad(ref, 2)
        return ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)

    ins, T = inset((74, 29, 13, 11), (148, -14), 4.2, "拡大: R3・R5 付近",
                   [((1, 0), (0, 0)), ((1, 1), (0, 1))])
    b = battery() + str_load("ソレノイドバルブ", ["モーターは外す"]) + [
        ins,
        callout(T(mid("R5")), (146, -10), "l", "R5: 外すと Q2 だけになる", r=5.2),
        callout(T(mid("R3")), (150, 42), "r", "R3: 外すと Q3 だけになる", r=5.2),
        box(84, LOAD_Y - 8, 76, 26, "測る順番", [
            "1. 両方: R3・R5 とも付いたまま",
            "2. Q3 だけ: R3 を外す(R5 は付いたまま)",
            "3. Q2 だけ: R3 を戻してから、R5 を外す",
            "4. R5 を戻す。片方を外したままモーターを回さない"]),
    ] + d4([11]) + [
        legend(extra=[(C["+"], "+", None), (C["-"], "− / GNDPWR", None)]),
    ]
    figure("stage5b_fet_check", "段階 5: Q2・Q3 を片方ずつ動かす(No.11)",
           "D4 の両端の電圧(mV レンジ)と、バルブが動くかを見る。"
           "はんだ付けは、毎回バッテリーと USB を外してから行う", "".join(b))


def fig_stage6():
    frame(-34, 134)
    b = battery() + str_load("スターターモーター", ["負荷あり(圧縮あり)"]) + [
        callout(J3[4], (145, 66), "r", "V_MON(PC の表示)", [(4, "g")], r=1.15),
        callout(J4[1], (-5, 24), "l", "J4-1/2 +BATT", [(2, "r"), (3, "r")]),
        callout(J4[3], (-5, 70), "l", "J4-3/4 GNDPWR", [(3, "k")]),
        callout(J2[3], (70, 62), "r", "J2-3/4 STR_OUT", [(2, "k")]),
        callout(HS, (-5, 8), "l", "ヒートシンクの温度", [(5, "g"), (9, "g")]),
        fet_temp([(6, "g")]),
    ] + d4([1]) + clamp([(1, "g")]) + [
        legend(gray=True, extra=[(C["+"], "+", None), (C["-"], "− / GNDPWR", None)]),
    ]
    figure("stage6_loaded_cranking", "段階 6: 圧縮がかかった負荷ありのクランキング",
           "No.1 の電圧(D4 の両端)と電流は同じ瞬間の値を読む。"
           "インジェクタと点火系の配線は省略(段階 5 の図と同じ)", "".join(b))


if __name__ == "__main__":
    BOARD = board_svg()
    fig_stage0a()
    fig_stage0b()
    fig_stage1()
    fig_stage2()
    fig_stage3()
    fig_stage4()
    fig_stage5()
    fig_stage5b()
    fig_stage6()
