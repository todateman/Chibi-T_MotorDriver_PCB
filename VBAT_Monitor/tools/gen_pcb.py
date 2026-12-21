#!/usr/bin/env python3
"""VBAT_Monitor の基板(.kicad_pcb)を生成する。

回路図から作ったネットリストを読み、部品の配置・配線・ベタ・外形・シルクを置いて保存する。
自動配線器は使わず、配線は下の ROUTES に座標で書く。

使い方(KiCad 同梱の Python で実行する。pcbnew モジュールが要る):
    KICAD=/Applications/KiCad/KiCad.app/Contents
    $KICAD/MacOS/kicad-cli sch export netlist -o /tmp/vbat.net VBAT_Monitor/VBAT_Monitor.kicad_sch
    $KICAD/Frameworks/Python.framework/Versions/Current/bin/python3 \
        VBAT_Monitor/tools/gen_pcb.py /tmp/vbat.net
    $KICAD/MacOS/kicad-cli pcb drc --schematic-parity --refill-zones --save-board \
        VBAT_Monitor/VBAT_Monitor.kicad_pcb

製造データ(VBAT_Monitor/production/)は、本体基板と同じ Fabrication Toolkit で作る
(KiCad のプラグイン。-t で JLCPCB 向けの回転補正をかける):
    cd ~/Documents/KiCad/10.0/3rdparty/plugins
    $KICAD/Frameworks/Python.framework/Versions/Current/bin/python3 -c "import runpy, sys; \
        sys.argv = ['ft', '-p', '<絶対パス>/VBAT_Monitor/VBAT_Monitor.kicad_pcb', '-t', '-nI', '-nB']; \
        runpy.run_module('com_github_bennymeg_JLC-Plugin-for-KiCad.cli', run_name='__main__')"

基板は 2 層、65 x 15 mm。J1・J2 は JST EH のサイド型で、差し込み口が基板の左右の辺を向く。左が一次側(+BATT・GNDPWR、ベタは HGND)、右が二次側(+5V・GND)。
中央の U1(AMC3311)の下は、両面とも銅箔を置かない(キープアウト)。

座標は mm(右が +x、下が +y)。原点は基板の左上から左へ BX0 だけずれている。
回転は KiCad の向き(度、反時計回り)。

基板は KiCad で開いて手で直してもよいが、このスクリプトを実行し直すと上書きされる。
"""

import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ_DIR = os.path.dirname(HERE)
PCB_PATH = os.path.join(PROJ_DIR, "VBAT_Monitor.kicad_pcb")
FP_DIR = os.environ.get(
    "KICAD_FOOTPRINT_DIR",
    "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints",
)

# 基板の大きさと、ページ上の置き場所(左上)
# 座標の原点は基板の左上から左へ BX0 ずれている(J1 をサイド型にしたとき、ほかの部品を動かさずに
# 左の辺を詰めたため)。基板の外形は x = BX0〜BX1、y = 0〜BH
BX0, BX1, BH = 2.75, 67.75, 15.0
BW = BX1 - BX0
OX, OY = 100.0 - BX0, 100.0

# U1 の中心と、その下のキープアウト(一次側と二次側の隙間)
UX, UY = 33.0, 7.0
GAP = 3.4  # UX ± GAP の範囲は両面とも銅箔なし(U1 のパッドの内側の端は ±3.625)

TRACK = 0.25  # 信号
POWER = 0.4  # 電源(+BATT は電流が小さいので信号と同じ)
VIA_D, VIA_DRILL = 0.6, 0.3

# ---------------------------------------------------------------- 配置
# ref: (x, y, 回転)
PLACE = {
    # 一次側
    "J1": (BX0 + 7.25, 9.5, 90),  # サイド型。差し込み口が左の辺
    "F1": (8.6, 2.0, 0),
    "R1": (13.0, 2.0, 0),
    "R2": (16.6, 2.0, 0),
    "R3": (20.2, 2.0, 0),
    "R4": (19.5, 6.0, 180),
    "FB2": (13.0, 8.0625, 270),
    "C3": (24.1, 2.0, 180),
    "C2": (24.1, 4.05, 180),
    "C4": (24.1, 6.1, 180),
    "C6": (24.1, 8.15, 180),
    "C5": (24.1, 10.2, 180),
    "FB1": (24.0, 13.5, 0),
    "C1": (27.6, 13.5, 0),
    "U1": (UX, UY, 0),
    # 二次側
    "C7": (42.6, 2.0, 0),
    "C9": (42.6, 5.05, 0),
    "C8": (42.6, 7.1, 0),
    "R9": (45.6, 2.4, 90),
    "TP1": (48.4, 1.7, 0),
    "R5": (46.1, 8.905, 0),
    "R6": (46.1, 11.2, 0),
    "R7": (48.9, 6.4, 90),
    "C10": (50.85, 6.4, 90),
    "U2": (52.1, 10.3, 270),
    "R8": (55.3, 9.4, 90),
    "C11": (57.4, 9.4, 90),
    "R10": (56.4, 6.0, 0),
    "C12": (54.4, 13.5, 180),
    "J2": (BX1 - 7.25, 4.5, 270),  # サイド型。差し込み口が右の辺
}

# 参照番号をシルクに出す部品(手はんだする部品)。ほかは Fab 層だけに出す
SILK_REF = {"U1", "J1", "J2", "TP1"}

# ---------------------------------------------------------------- 配線
# (ネット, 層, 幅, [点...])。点は (x, y) か "REF.PIN"(パッドの中心)
F, B = pcbnew.F_Cu, pcbnew.B_Cu
ROUTES = [
    # ---- 一次側: 分圧(上の列)と GNDPWR
    ("/+BATT_IN", F, 0.3, ["J1.1", (7.2, 9.5), "F1.1"]),  # J1 の本体の下を通る
    ("+BATT", F, 0.3, ["F1.2", "R1.1"]),
    ("Net-(R1-Pad2)", F, TRACK, ["R1.2", "R2.1"]),
    ("Net-(R2-Pad2)", F, TRACK, ["R2.2", "R3.1"]),
    ("/VDIV", F, TRACK, ["R3.2", (21.1125, 3.5), (20.4125, 4.2), "R4.1",
                          (20.4125, 12.6), (21.3125, 13.5), "FB1.1"]),
    ("GNDPWR", F, 0.3, ["R4.2", (18.5875, 7.0), "FB2.1", "J1.2"]),
    # ---- 一次側: AMC3311 のまわり
    ("/HDCDC", F, POWER, ["C3.1", "C2.1", "C4.1"]),
    ("/HDCDC", F, POWER, [(25.05, 2.555), "U1.1"]),
    ("/HDCDC", F, POWER, [(25.05, 5.095), "U1.3"]),
    ("/HLDO", F, POWER, ["C6.1", "C5.1"]),
    ("/HLDO", F, POWER, [(25.05, 7.635), "U1.5"]),
    ("/AIN", F, TRACK, ["U1.6", (26.3, 8.905), (26.3, 13.5), "C1.1"]),
    ("/AIN", F, TRACK, ["FB1.2", (26.3, 13.5)]),
    ("/HGND", F, POWER, ["U1.2", (26.25, 3.825)]),
    ("/HGND", F, POWER, ["U1.7", "U1.8", (28.45, 12.25), "C1.2"]),
    ("/HGND", F, POWER, [(27.7, 12.25), (28.45, 12.25)]),
    ("/HGND", F, POWER, ["C3.2", "C2.2", "C4.2", "C6.2", "C5.2"]),
    ("/HGND", F, POWER, [(21.75, 5.075), (23.15, 5.075)]),
    ("/HGND", F, POWER, [(21.75, 9.175), (23.15, 9.175)]),
    ("/HGND", F, POWER, ["FB2.2", (13.0, 10.4)]),
    # ---- 二次側: AMC3311 のまわり
    ("/LDCDC", F, POWER, ["U1.16", (41.65, 2.555), "C7.1"]),
    ("/LDCDC", F, POWER, ["U1.13", (39.55, 6.365)]),
    ("/LDCDC", B, POWER, [(39.55, 2.555), (39.55, 6.365)]),
    ("GND", F, POWER, ["U1.15", (40.5, 3.825)]),
    ("GND", F, POWER, ["U1.9", (39.6, 11.445)]),
    ("/DIAG", F, TRACK, ["U1.14", (40.5, 5.095)]),
    ("/DIAG", B, TRACK, [(40.5, 5.095), (47.0, 5.095), (47.0, 1.59)]),
    ("/DIAG", F, TRACK, ["R9.2", (47.0, 1.59), "TP1.1"]),
    ("+5V", F, POWER, ["U1.12", (41.65, 7.635)]),
    ("+5V", F, POWER, ["C8.1", "C9.1", (41.65, 3.6), (45.6, 3.6), "R9.1"]),
    ("+5V", F, POWER, [(45.6, 3.6), (BX1 - 7.25, 3.6), "J2.1"]),
    ("+5V", F, POWER, ["J2.1", (64.0, 4.5), (64.0, 13.5), "C12.1"]),  # J2 の本体の下を通る
    ("+5V", F, 0.3, ["U2.5", (53.05, 12.0), (55.35, 12.0), "C12.1"]),
    ("GND", F, POWER, ["C7.2", (44.35, 2.4)]),
    ("GND", F, POWER, ["C9.2", "C8.2"]),
    ("GND", F, POWER, [(43.55, 6.05), (44.5, 6.05)]),
    # ---- 二次側: 差動→単端
    ("Net-(U1-OUTP)", F, TRACK, ["U1.11", "R5.1"]),
    ("Net-(U1-OUTN)", F, TRACK, ["U1.10", (44.5, 10.175), "R6.1"]),
    ("/OPP", F, TRACK, ["R5.2", (48.9, 8.905), (50.9, 8.905), "U2.3"]),
    ("/OPP", F, TRACK, ["R7.1", (48.9, 8.905)]),
    ("/OPP", F, TRACK, ["C10.1", (51.15, 7.35), "U2.3"]),
    ("/OPN", F, TRACK, ["R6.2", (50.9, 11.2), "U2.4"]),
    ("/OPN", F, 0.2, ["U2.4", (51.15, 10.3), (55.3, 10.3), (57.4, 10.3), "C11.1"]),
    ("/AOUT", F, TRACK, ["U2.1", (53.05, 8.45), "R8.2", "C11.2"]),
    ("/AOUT", F, TRACK, ["R10.1", (55.4875, 8.45)]),
    ("/V_MON", F, TRACK, ["R10.2", (58.8, 6.0), "J2.2"]),
    ("GND", F, POWER, ["U2.2", (52.1, 5.45), "C10.2", "R7.2"]),
    ("GND", F, POWER, [(52.1, 5.45), (52.1, 4.6)]),
    ("GND", F, POWER, ["C12.2", (52.4, 13.5)]),
    ("GND", F, POWER, ["J2.3", (59.0, 9.5)]),
]
VIAS = [  # (ネット, x, y)
    ("/HGND", 26.25, 3.825),
    ("/HGND", 27.7, 12.25),
    ("/HGND", 21.75, 5.075),
    ("/HGND", 21.75, 9.175),
    ("/HGND", 13.0, 10.4),
    ("/HGND", 9.0, 13.6),
    ("/HGND", 16.5, 12.2),
    ("/HGND", 15.0, 10.0),
    ("/HGND", 15.0, 5.5),
    ("/LDCDC", 39.55, 2.555),
    ("/LDCDC", 39.55, 6.365),
    ("/DIAG", 40.5, 5.095),
    ("/DIAG", 47.0, 1.59),
    ("GND", 40.5, 3.825),
    ("GND", 39.6, 11.445),
    ("GND", 44.35, 2.4),
    ("GND", 44.5, 6.05),
    ("GND", 52.1, 4.6),
    ("GND", 52.4, 13.5),
    ("GND", 59.0, 9.5),
    ("GND", 40.5, 13.0),
    ("GND", 44.5, 13.0),
    ("GND", 48.5, 13.0),
    ("GND", 47.0, 6.6),
]


# ---------------------------------------------------------------- ネットリスト


def parse_sexpr(text):
    """S 式をリストの入れ子にする(文字列は str、ほかの原子も str)。"""
    tokens = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "()":
            tokens.append(c)
            i += 1
        elif c.isspace():
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while text[j] != '"':
                if text[j] == "\\":
                    j += 1
                buf.append(text[j])
                j += 1
            tokens.append(("str", "".join(buf)))
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in "()":
                j += 1
            tokens.append(("atom", text[i:j]))
            i = j
    stack = [[]]
    for t in tokens:
        if t == "(":
            stack.append([])
        elif t == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(t[1])
    return stack[0][0]


def find(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def first(node, key):
    r = find(node, key)
    return r[0] if r else None


def load_netlist(path):
    with open(path, encoding="utf-8") as f:
        tree = parse_sexpr(f.read())
    comps = {}
    for c in find(first(tree, "components"), "comp"):
        ref = first(c, "ref")[1]
        fields = {}
        fs = first(c, "fields")
        if fs:
            for fl in find(fs, "field"):
                name = first(fl, "name")[1]
                val = fl[2] if len(fl) > 2 and isinstance(fl[2], str) else ""
                fields[name] = val
        desc = first(c, "description")
        comps[ref] = {
            "description": desc[1] if desc else "",
            "value": first(c, "value")[1],
            "footprint": first(c, "footprint")[1],
            "fields": fields,
            "tstamp": first(c, "tstamps")[1],
            "sheetpath": first(first(c, "sheetpath"), "tstamps")[1],
            "sheetname": first(first(c, "sheetpath"), "names")[1],
        }
    nets = {}
    for nt in find(first(tree, "nets"), "net"):
        name = first(nt, "name")[1]
        nets[name] = [(first(nd, "ref")[1], first(nd, "pin")[1]) for nd in find(nt, "node")]
    return comps, nets


# ---------------------------------------------------------------- 基板


def P(x, y):
    """基板の座標 → KiCad の内部単位(ページ上)。"""
    return pcbnew.VECTOR2I(pcbnew.FromMM(OX + x), pcbnew.FromMM(OY + y))


def to_local(v):
    return (round(pcbnew.ToMM(v.x) - OX, 4), round(pcbnew.ToMM(v.y) - OY, 4))


class Board:
    def __init__(self):
        self.b = pcbnew.BOARD()
        self.b.SetCopperLayerCount(2)
        self.nets = {}
        self.fps = {}

    def net(self, name):
        if name not in self.nets:
            ni = pcbnew.NETINFO_ITEM(self.b, name)
            self.b.Add(ni)
            self.nets[name] = ni
        return self.nets[name]

    def add_footprint(self, ref, comp):
        lib, name = comp["footprint"].split(":")
        fp = pcbnew.FootprintLoad(os.path.join(FP_DIR, lib + ".pretty"), name)
        if fp is None:
            raise SystemExit("footprint not found: " + comp["footprint"])
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(comp["value"])
        fp.SetPath(pcbnew.KIID_PATH(comp["sheetpath"] + comp["tstamp"]))
        fp.SetSheetname(comp["sheetname"])
        fp.SetSheetfile("VBAT_Monitor.kicad_sch")
        if comp["description"]:
            fp.SetLibDescription(comp["description"])
            fp.SetField("Description", comp["description"])
            fp.GetField("Description").SetVisible(False)
        for k in ("MPN", "Manufacturer_Name", "LCSC", "Datasheet"):
            v = comp["fields"].get(k)
            if v:
                fp.SetField(k, v)
                fp.GetField(k).SetVisible(False)
        x, y, rot = PLACE[ref]
        self.b.Add(fp)
        fp.SetPosition(P(x, y))
        fp.SetOrientationDegrees(rot)
        self.fps[ref] = fp
        return fp

    def pad(self, ref, num):
        for p in self.fps[ref].Pads():
            if p.GetNumber() == num:
                return p
        raise KeyError(ref + "." + num)

    def pad_xy(self, spec):
        ref, num = spec.split(".")
        return to_local(self.pad(ref, num).GetPosition())

    def track(self, net, layer, width, pts):
        pts = [self.pad_xy(p) if isinstance(p, str) else p for p in pts]
        for a, b in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(self.b)
            t.SetStart(P(*a))
            t.SetEnd(P(*b))
            t.SetWidth(pcbnew.FromMM(width))
            t.SetLayer(layer)
            t.SetNet(self.net(net))
            self.b.Add(t)

    def via(self, net, x, y):
        v = pcbnew.PCB_VIA(self.b)
        v.SetPosition(P(x, y))
        v.SetWidth(pcbnew.FromMM(VIA_D))
        v.SetDrill(pcbnew.FromMM(VIA_DRILL))
        v.SetViaType(pcbnew.VIATYPE_THROUGH)
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        v.SetNet(self.net(net))
        self.b.Add(v)

    def polygon(self, zone, pts):
        o = zone.Outline()
        o.NewOutline()
        for x, y in pts:
            o.Append(pcbnew.FromMM(OX + x), pcbnew.FromMM(OY + y))

    def pour(self, net, x0, x1, priority=0):
        for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
            z = pcbnew.ZONE(self.b)
            z.SetLayer(layer)
            z.SetNet(self.net(net))
            self.polygon(z, [(x0, 0), (x1, 0), (x1, BH), (x0, BH)])
            z.SetLocalClearance(pcbnew.FromMM(0.25))
            z.SetMinThickness(pcbnew.FromMM(0.25))
            z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
            z.SetThermalReliefGap(pcbnew.FromMM(0.3))
            z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.4))
            z.SetAssignedPriority(priority)
            self.b.Add(z)

    def keepout(self, x0, x1):
        z = pcbnew.ZONE(self.b)
        z.SetIsRuleArea(True)
        ls = pcbnew.LSET()
        ls.AddLayer(pcbnew.F_Cu)
        ls.AddLayer(pcbnew.B_Cu)
        z.SetLayerSet(ls)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowZoneFills(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        z.SetZoneName("isolation")
        self.polygon(z, [(x0, -1), (x1, -1), (x1, BH + 1), (x0, BH + 1)])
        self.b.Add(z)

    def line(self, layer, a, b, width=0.15):
        s = pcbnew.PCB_SHAPE(self.b)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(P(*a))
        s.SetEnd(P(*b))
        s.SetLayer(layer)
        s.SetWidth(pcbnew.FromMM(width))
        self.b.Add(s)

    def rect(self, layer, a, b, width):
        s = pcbnew.PCB_SHAPE(self.b)
        s.SetShape(pcbnew.SHAPE_T_RECT)
        s.SetStart(P(*a))
        s.SetEnd(P(*b))
        s.SetLayer(layer)
        s.SetWidth(pcbnew.FromMM(width))
        self.b.Add(s)

    def text(self, s, at, size=0.8, layer=pcbnew.F_SilkS, rot=0, just=0):
        t = pcbnew.PCB_TEXT(self.b)
        t.SetText(s)
        t.SetPosition(P(*at))
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
        t.SetTextThickness(pcbnew.FromMM(0.15))
        t.SetTextAngleDegrees(rot)
        if just < 0:
            t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        elif just > 0:
            t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT)
        self.b.Add(t)


def build(netlist_path):
    comps, nets = load_netlist(netlist_path)
    bd = Board()
    for name in sorted(nets):
        bd.net(name)
    for ref in sorted(comps):
        if ref not in PLACE:
            raise SystemExit("no placement for " + ref)
        bd.add_footprint(ref, comps[ref])
    for name, nodes in nets.items():
        for ref, pin in nodes:
            bd.pad(ref, pin).SetNet(bd.net(name))

    # 参照番号: 手はんだの部品だけシルクに、ほかは Fab 層に
    for ref, fp in bd.fps.items():
        r = fp.Reference()
        if ref not in SILK_REF:
            r.SetLayer(pcbnew.F_Fab)
            r.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.5), pcbnew.FromMM(0.5)))
            r.SetTextThickness(pcbnew.FromMM(0.08))
            r.SetPosition(fp.GetPosition())
        fp.Value().SetVisible(False)

    if "--pads" in sys.argv:
        for ref in sorted(bd.fps):
            fp = bd.fps[ref]
            print(ref, [(p.GetNumber(), to_local(p.GetPosition()), p.GetNetname()) for p in fp.Pads()])
        return bd

    for net, layer, width, pts in ROUTES:
        bd.track(net, layer, width, pts)
    for net, x, y in VIAS:
        bd.via(net, x, y)

    # ベタと、U1 の下のキープアウト
    bd.keepout(UX - GAP, UX + GAP)
    bd.pour("/HGND", BX0, UX - GAP)
    bd.pour("GND", UX + GAP, BX1)

    # 外形。補助原点(製造データの原点)は左下の角
    bd.rect(pcbnew.Edge_Cuts, (BX0, 0), (BX1, BH), 0.05)
    bd.b.GetDesignSettings().SetAuxOrigin(P(BX0, BH))
    bd.b.GetDesignSettings().SetGridOrigin(P(BX0, BH))

    # シルク(表): 手はんだの部品の参照番号とコネクタの向き
    place_ref(bd, "J1", (5.0, 13.7))
    place_ref(bd, "U1", (UX, 13.7))
    place_ref(bd, "J2", (57.0, 12.4))
    place_ref(bd, "TP1", (50.7, 1.7), just=-1)
    bd.text("BATT", (4.7, 1.6))
    bd.text("ECU J21", (62.0, 14.1))
    # シルク(裏): 名前、ピン、絶縁の境界
    bs = pcbnew.B_SilkS
    bd.text("Chibi-T VBAT Monitor rev0.1", (UX, 2.0), 1.0, bs)
    bd.text("AMC3311 isolated", (UX, 3.6), 0.8, bs)
    bd.text("J1: 1=+BATT 2=GNDPWR", (14.0, 14.1), 0.8, bs)
    bd.text("J2: 1=+5V 2=V_MON 3=GND", (50.0, 14.1), 0.8, bs)
    bd.text("PRIMARY", (UX - 6.5, 7.5), 0.8, bs, rot=90)
    bd.text("SECONDARY", (49.6, 8.0), 0.8, bs, rot=90)
    for x in (UX - GAP, UX + GAP):
        y = 5.0
        while y < BH - 4.6:
            bd.line(bs, (x, y), (x, y + 0.6))
            y += 1.2
    for t in bd.b.GetDrawings():
        if t.GetLayer() == bs and isinstance(t, pcbnew.PCB_TEXT):
            t.SetMirrored(True)

    # ベタはここでは塗らない(ZONE_FILLER は KiCad の外では落ちる)。
    # kicad-cli pcb drc --refill-zones --save-board で塗って保存する
    return bd


def place_ref(bd, ref, at, just=0):
    r = bd.fps[ref].Reference()
    r.SetLayer(pcbnew.F_SilkS)
    r.SetTextAngleDegrees(0)
    r.SetPosition(P(*at))
    if just < 0:
        r.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    bd = build(sys.argv[1])
    if "--pads" in sys.argv:
        return
    pcbnew.SaveBoard(PCB_PATH, bd.b)
    print("wrote", PCB_PATH)


if __name__ == "__main__":
    main()
