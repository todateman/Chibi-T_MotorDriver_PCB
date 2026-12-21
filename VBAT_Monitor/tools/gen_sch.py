#!/usr/bin/env python3
"""VBAT_Monitor の回路図(.kicad_sch)とローカルシンボル(.kicad_sym)を生成する。

バッテリー電圧(+BATT、GNDPWR 基準)を AMC3311 で絶縁し、差動→単端(2 倍)にして
ECU シールドの J21(V_MON)へ渡す外付け小基板(Issue #9)。

使い方(標準ライブラリだけで動く):
    python3 VBAT_Monitor/tools/gen_sch.py

KiCad 同梱のシンボルライブラリを読む。場所が違うときは環境変数 KICAD_SYMBOL_DIR で指定する
(既定は macOS の /Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols)。

回路図は KiCad で開いて手で直してもよいが、このスクリプトを実行し直すと上書きされる。
手で直したときは、同じ変更をこのスクリプトにも入れること。
"""

import math
import os
import re
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ_DIR = os.path.dirname(HERE)
PROJECT = "VBAT_Monitor"
SYM_DIR = os.environ.get(
    "KICAD_SYMBOL_DIR",
    "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols",
)
LOCAL_LIB = PROJECT  # ローカルシンボルライブラリ名(sym-lib-table と同じ)

G = 2.54  # 1 グリッド(mm)
NS = uuid.UUID("6f1d3c52-5c1e-4c1a-9a43-0b7a3e9d2a11")
ROOT_UUID = str(uuid.uuid5(NS, "root"))


def uid(*key):
    """実行し直しても変わらない UUID。"""
    return str(uuid.uuid5(NS, "/".join(str(k) for k in key)))


def mm(v):
    """座標の表記(0.01mm に丸めて、末尾の 0 を落とす)。"""
    s = "%.4f" % round(v, 4)
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---------------------------------------------------------------- ライブラリ


def sexpr_block(text, start):
    """text[start] の '(' に対応する ')' までを返す。"""
    depth = 0
    for j in range(start, len(text)):
        c = text[j]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return text[start : j + 1]
    raise ValueError("unbalanced")


def lib_symbol(lib, name):
    """ライブラリからトップレベルのシンボルを取り出す(extends は展開する)。"""
    text = open(os.path.join(SYM_DIR, lib + ".kicad_sym"), encoding="utf-8").read()
    i = text.find('\n\t(symbol "%s"\n' % name)
    if i < 0:
        raise KeyError("%s:%s" % (lib, name))
    blk = sexpr_block(text, i + 2)
    m = re.search(r'\(extends "([^"]+)"\)', blk)
    if not m:
        return blk
    # 派生シンボル: 親の図形・ピンに、子のプロパティを当てる
    base = lib_symbol(lib, m.group(1))
    base = rename_symbol(base, m.group(1), name)
    for prop in re.finditer(r'\(property "([^"]+)" "', blk):
        child = sexpr_block(blk, prop.start())
        pm = re.search(r'\(property "%s" "' % re.escape(prop.group(1)), base)
        if pm:
            parent = sexpr_block(base, pm.start())
            base = base.replace(parent, child, 1)
    return base


def rename_symbol(blk, old, new):
    blk = blk.replace('(symbol "%s"' % old, '(symbol "%s"' % new, 1)
    return re.sub(r'\(symbol "%s_(\d+_\d+)"' % re.escape(old), r'(symbol "%s_\1"' % new, blk)


def set_property(blk, key, value):
    pm = re.search(r'\(property "%s" "[^"]*"' % re.escape(key), blk)
    return blk[: pm.start()] + '(property "%s" "%s"' % (key, value) + blk[pm.end() :]


def edit_pin(blk, number, name=None, etype=None, at=None):
    """ピン番号 number の名前・電気的種類・位置を変える。"""
    for m in re.finditer(r"\(pin (\w+) (\w+)", blk):
        pin = sexpr_block(blk, m.start())
        if '(number "%s"' % number not in pin:
            continue
        new = pin
        if etype:
            new = re.sub(r"^\(pin \w+", "(pin " + etype, new)
        if name is not None:
            new = re.sub(r'\(name "[^"]*"', '(name "%s"' % name, new)
        if at is not None:
            new = re.sub(r"\(at [-\d.]+ [-\d.]+ \d+\)", "(at %s %s %d)" % (mm(at[0]), mm(at[1]), at[2]), new, count=1)
        return blk.replace(pin, new, 1)
    raise KeyError(number)


def make_local_symbols():
    """AMC3311 と TLV9001IDBV のシンボルを作る。

    AMC3311: KiCad 標準の AMC3330 と同じ 16 ピン配置で、違うのは 6 番(INP → IN)と
    7 番(INN → HGND)だけ(AMC3311 データシート SBASAQ5A の Table 5-1 で確認)。
    DIAG はオープンドレイン。
    TLV9001IDBV: SOT-23-5 の TLV9001(U なし)は 1 OUT / 2 V− / 3 IN+ / 4 IN− / 5 V+ で、
    MCP6L91T-EOT と同じ(TLV9001 データシート SBOS833R の Table 6-1 で確認)。
    TLV9001UIDBVR はピン配置が違うので使わない。
    """
    amc = rename_symbol(lib_symbol("Isolator_Analog", "AMC3330"), "AMC3330", "AMC3311")
    amc = set_property(amc, "Value", "AMC3311")
    amc = set_property(amc, "Datasheet", "https://www.ti.com/lit/ds/symlink/amc3311.pdf")
    amc = set_property(
        amc,
        "Description",
        "Precision 2-V input reinforced isolated amplifier with integrated DC/DC converter, SOIC-16W",
    )
    amc = edit_pin(amc, "6", name="IN")
    amc = edit_pin(amc, "7", name="HGND", etype="power_in")
    amc = edit_pin(amc, "14", etype="open_collector")

    opa = rename_symbol(lib_symbol("Amplifier_Operational", "MCP6L91T-EOT"), "MCP6L91T-EOT", "TLV9001IDBV")
    opa = set_property(opa, "Value", "TLV9001IDBV")
    opa = set_property(opa, "Footprint", "Package_TO_SOT_SMD:SOT-23-5")
    opa = set_property(opa, "Datasheet", "https://www.ti.com/lit/ds/symlink/tlv9001.pdf")
    opa = set_property(
        opa,
        "Description",
        "Low-power RRIO 1MHz op amp, SOT-23-5 (pinout 1 OUT, 2 V-, 3 IN+, 4 IN-, 5 V+; not TLV9001U)",
    )
    return {"AMC3311": amc, "TLV9001IDBV": opa}


def lib_value(blk, key):
    """ライブラリのプロパティの値(エスケープを戻した文字列)。"""
    m = re.search(r'\(property "%s" "((?:[^"\\]|\\.)*)"' % re.escape(key), blk)
    return re.sub(r"\\(.)", r"\1", m.group(1)) if m else ""


def quote(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


# ---------------------------------------------------------------- 回路図


class Sch:
    def __init__(self):
        self.lib = {}  # lib_id -> block
        self.pins = {}  # lib_id -> {number: (x, y, angle)}
        self.props = {}  # lib_id -> {key: (x, y)}
        self.items = []
        self.wires = []  # ((x1,y1),(x2,y2))
        self.pin_points = []
        self.n_pwr = 0
        self.n_flg = 0
        self.local = make_local_symbols()

    # -- ライブラリ
    def load(self, lib_id):
        if lib_id in self.lib:
            return
        lib, name = lib_id.split(":")
        blk = self.local[name] if lib == LOCAL_LIB else lib_symbol(lib, name)
        pins = {}
        for m in re.finditer(r"\(pin (\w+) (\w+)", blk):
            pin = sexpr_block(blk, m.start())
            at = re.search(r"\(at ([-\d.]+) ([-\d.]+) (\d+)\)", pin)
            num = re.search(r'\(number "([^"]*)"', pin).group(1)
            pins[num] = (float(at.group(1)), float(at.group(2)), int(at.group(3)))
        props = {}
        for m in re.finditer(r'\(property "([^"]+)" "[^"]*"\s*\(at ([-\d.]+) ([-\d.]+)', blk):
            props[m.group(1)] = (float(m.group(2)), float(m.group(3)))
        self.pins[lib_id] = pins
        self.props[lib_id] = props
        # 回路図に埋め込むときは、トップレベルの名前だけ "lib:name" にする
        self.lib[lib_id] = blk.replace('(symbol "%s"' % name, '(symbol "%s"' % lib_id, 1)

    @staticmethod
    def xform(px, py, x, y, rot, mirror):
        if mirror:
            px = -px
        a = math.radians(rot)
        rx = px * math.cos(a) - py * math.sin(a)
        ry = px * math.sin(a) + py * math.cos(a)
        return (round(x + rx, 4), round(y - ry, 4))

    # -- 部品
    def part(self, lib_id, ref, value, at, rot=0, mirror=False, fields=None, show_value=True, text_at=None, in_bom=True):
        """at はグリッド単位。戻り値はピン番号 -> (座標 mm, 外向きの向き)。

        text_at: {"Reference": (dx, dy, justify), "Value": (...)}(グリッド単位、部品の中心から)。
        2 端子部品は向きから自動で決める(縦: 右に左寄せ、横: 上下に中央寄せ)。
        """
        if text_at is None and lib_id.split(":")[1] in TWO_PIN:
            if rot in (0, 180):
                text_at = {"Reference": (1.2, -0.5, "left"), "Value": (1.2, 0.5, "left")}
            else:
                text_at = {"Reference": (0, -1.3, None), "Value": (0, 1.3, None)}
        self.load(lib_id)
        x, y = at[0] * G, at[1] * G
        pins = {}
        for num, (px, py, pa) in self.pins[lib_id].items():
            p = self.xform(px, py, x, y, rot, mirror)
            # ピンの向き(本体へ向かう角度)の逆が外向き
            ang = (180 - pa if mirror else pa) + 180 + rot
            d = (round(math.cos(math.radians(ang))), -round(math.sin(math.radians(ang))))
            pins[num] = (p, d)
            self.pin_points.append(p)
        is_power = ref.startswith("#")
        props = [("Reference", ref, not is_power and True), ("Value", value, show_value)]
        lib_fp = lib_value(self.lib[lib_id], "Footprint")
        lib_ds = lib_value(self.lib[lib_id], "Datasheet")
        lib_desc = lib_value(self.lib[lib_id], "Description")
        f = dict(fields or {})
        props.append(("Footprint", f.pop("Footprint", lib_fp), False))
        props.append(("Datasheet", f.pop("Datasheet", lib_ds), False))
        props.append(("Description", f.pop("Description", lib_desc), False))
        for k, v in f.items():
            props.append((k, v, False))
        out = []
        out.append("\t(symbol")
        out.append('\t\t(lib_id "%s")' % lib_id)
        out.append("\t\t(at %s %s %d)" % (mm(x), mm(y), rot))
        if mirror:
            out.append("\t\t(mirror y)")
        out.append("\t\t(unit 1)")
        out.append("\t\t(body_style 1)")
        out.append("\t\t(exclude_from_sim no)")
        out.append("\t\t(in_bom %s)" % ("no" if is_power or not in_bom else "yes"))
        out.append("\t\t(on_board %s)" % ("no" if is_power else "yes"))
        out.append("\t\t(in_pos_files %s)" % ("no" if is_power else "yes"))
        out.append("\t\t(dnp no)")
        out.append('\t\t(uuid "%s")' % uid("sym", ref))
        for key, val, visible in props:
            lp = self.props[lib_id].get(key, (0.0, 0.0))
            just = None
            if text_at and key in text_at:
                dx, dy, just = text_at[key]
                px, py = x + dx * G, y + dy * G
            elif key in ("Reference", "Value"):
                px, py = self.xform(lp[0], lp[1], x, y, rot, mirror)
            else:
                px, py = x, y
            out.append('\t\t(property "%s" "%s"' % (key, quote(val)))
            out.append("\t\t\t(at %s %s %d)" % (mm(px), mm(py), rot % 180))
            if not visible or (is_power and key == "Reference"):
                out.append("\t\t\t(hide yes)")
            out.append("\t\t\t(show_name no)")
            out.append("\t\t\t(do_not_autoplace no)")
            out.append("\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)")
            if just:
                out.append("\t\t\t\t(justify %s)" % just)
            out.append("\t\t\t)\n\t\t)")
        for num in self.pins[lib_id]:
            out.append('\t\t(pin "%s"\n\t\t\t(uuid "%s")\n\t\t)' % (num, uid("pin", ref, num)))
        out.append("\t\t(instances")
        out.append('\t\t\t(project "%s"' % PROJECT)
        out.append('\t\t\t\t(path "/%s"' % ROOT_UUID)
        out.append('\t\t\t\t\t(reference "%s")' % ref)
        out.append("\t\t\t\t\t(unit 1)")
        out.append("\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)")
        self.items.append("\n".join(out))
        return pins

    # -- 配線
    def wire(self, *pts):
        """pts は mm の座標の並び(折れ線)。"""
        for a, b in zip(pts, pts[1:]):
            a = (round(a[0], 4), round(a[1], 4))
            b = (round(b[0], 4), round(b[1], 4))
            if a == b:
                continue
            self.wires.append((a, b))
            self.items.append(
                "\t(wire\n\t\t(pts\n\t\t\t(xy %s %s) (xy %s %s)\n\t\t)\n"
                "\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type default)\n\t\t)\n"
                '\t\t(uuid "%s")\n\t)' % (mm(a[0]), mm(a[1]), mm(b[0]), mm(b[1]), uid("wire", a, b))
            )

    def label(self, name, p, d):
        ang = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}[d]
        just = "left bottom" if ang in (0, 90) else "right bottom"
        self.items.append(
            '\t(label "%s"\n\t\t(at %s %s %d)\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n'
            "\t\t\t)\n\t\t\t(justify %s)\n\t\t)\n"
            '\t\t(uuid "%s")\n\t)' % (name, mm(p[0]), mm(p[1]), ang, just, uid("label", name, p))
        )

    def power(self, name, p, d):
        """電源シンボルを、本体が向き d(外向き)になるように置く。"""
        ground = name in ("GND", "GNDPWR")
        if ground:  # 本体が下向きのシンボル
            rot = {(0, 1): 0, (1, 0): 90, (0, -1): 180, (-1, 0): 270}[d]
        else:  # 本体が上向きのシンボル
            rot = {(0, -1): 0, (-1, 0): 90, (0, 1): 180, (1, 0): 270}[d]
        self.n_pwr += 1
        self.part("power:" + name, "#PWR%02d" % self.n_pwr, name, (p[0] / G, p[1] / G), rot)

    def flag(self, p, d=(0, -1)):
        rot = {(0, -1): 0, (-1, 0): 90, (0, 1): 180, (1, 0): 270}[d]
        self.n_flg += 1
        self.part("power:PWR_FLAG", "#FLG%02d" % self.n_flg, "PWR_FLAG", (p[0] / G, p[1] / G), rot)

    def conn(self, pin, net, length=1.0):
        """ピンから外向きに短い線を出し、先にラベルか電源シンボルを付ける。"""
        (x, y), d = pin
        end = (x + d[0] * length * G, y + d[1] * length * G)
        self.wire((x, y), end)
        if net in POWER_NETS:
            self.power(net, end, d)
        else:
            self.label(net, end, d)
        return end

    def no_connect(self, pin):
        p = pin[0]
        self.items.append('\t(no_connect\n\t\t(at %s %s)\n\t\t(uuid "%s")\n\t)' % (mm(p[0]), mm(p[1]), uid("nc", p)))

    def text(self, s, at, size=1.27):
        x, y = at[0] * G, at[1] * G
        s = s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        self.items.append(
            '\t(text "%s"\n\t\t(exclude_from_sim no)\n\t\t(at %s %s 0)\n\t\t(effects\n\t\t\t(font\n'
            "\t\t\t\t(size %s %s)\n\t\t\t)\n\t\t\t(justify left bottom)\n\t\t)\n"
            '\t\t(uuid "%s")\n\t)' % (s, mm(x), mm(y), mm(size), mm(size), uid("text", s))
        )

    def dashed(self, a, b):
        a = (a[0] * G, a[1] * G)
        b = (b[0] * G, b[1] * G)
        self.items.append(
            "\t(polyline\n\t\t(pts\n\t\t\t(xy %s %s) (xy %s %s)\n\t\t)\n"
            "\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type dash)\n\t\t)\n"
            '\t\t(uuid "%s")\n\t)' % (mm(a[0]), mm(a[1]), mm(b[0]), mm(b[1]), uid("poly", a, b))
        )

    def junctions(self):
        """3 本以上がつながる点に接続点を置く。"""
        count = {}

        def add(p, n=1):
            count[p] = count.get(p, 0) + n

        for a, b in self.wires:
            add(a)
            add(b)
        for p in self.pin_points:
            if p in count:
                add(p)
        # 線の途中に別の線の端が来る点
        for a, b in self.wires:
            for p in list(count):
                if p in (a, b):
                    continue
                if min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]):
                    if (a[0] == b[0] == p[0]) or (a[1] == b[1] == p[1]):
                        add(p, 2)
        for p, n in sorted(count.items()):
            if n >= 3:
                self.items.append(
                    "\t(junction\n\t\t(at %s %s)\n\t\t(diameter 0)\n\t\t(color 0 0 0 0)\n"
                    '\t\t(uuid "%s")\n\t)' % (mm(p[0]), mm(p[1]), uid("junction", p))
                )

    def write(self, path):
        self.junctions()
        head = [
            "(kicad_sch",
            "\t(version 20260306)",
            '\t(generator "eeschema")',
            '\t(generator_version "10.0")',
            '\t(uuid "%s")' % ROOT_UUID,
            '\t(paper "A4")',
            "\t(title_block",
            '\t\t(title "Chibi-T VBAT Monitor (AMC3311)")',
            '\t\t(date "2026-12-21")',
            '\t\t(rev "0.1")',
            '\t\t(company "Chibi-T International")',
            '\t\t(comment 1 "Tomohiro Kusu")',
            '\t\t(comment 2 "Issue #9: +BATT を絶縁して ECU シールド J21 (A4) で監視する外付け小基板")',
            "\t)",
            "\t(lib_symbols",
        ]
        body = []
        for blk in self.lib.values():
            body.append("\t\t" + blk.replace("\n", "\n\t"))
        tail = ["\t)"] + self.items + [
            "\t(sheet_instances",
            '\t\t(path "/"',
            '\t\t\t(page "1")',
            "\t\t)",
            "\t)",
            "\t(embedded_fonts no)",
            ")",
        ]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(head + body + tail) + "\n")


POWER_NETS = {"+BATT", "GNDPWR", "+5V", "GND"}
TWO_PIN = {"R", "C", "Fuse", "FerriteBead"}

# 部品の MPN / LCSC(2026-12-21 に LCSC で在庫を確認。AMC3311 は LCSC で在庫切れ、DigiKey で入手)
# JLCPCB の実装費を抑えるため、精度に効かない部品は Basic 部品にしている(2026-12-22)。
# 0.1% の抵抗・TLV9001・ヒューズ・フェライトビーズは Basic に同等品がないので Extended のまま
R0805 = "Resistor_SMD:R_0805_2012Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"


def res(mpn, lcsc, mfr):
    return {"Footprint": R0805, "MPN": mpn, "Manufacturer_Name": mfr, "LCSC": lcsc}


def cap(mpn, lcsc, mfr):
    return {"Footprint": C0805, "MPN": mpn, "Manufacturer_Name": mfr, "LCSC": lcsc}


R300K = res("RT0805BRD07300KL", "C865386", "YAGEO")  # 300kΩ ±0.1% 25ppm
R100K = res("RT0805BRD07100KL", "C122537", "YAGEO")  # 100kΩ ±0.1% 25ppm
R10K = res("ARG05BTC1002", "C406725", "Viking")  # 10kΩ ±0.1% 25ppm
R20K = res("ARG05BTC2002", "C2828714", "Viking")  # 20kΩ ±0.1% 25ppm
R47K = res("0805W8F4702T5E", "C17713", "UNI-ROYAL")  # 47kΩ ±1%(Basic)
R100 = res("0805W8F1000T5E", "C17408", "UNI-ROYAL")  # 100Ω ±1%
C1U = cap("CL21B105KBFNNNE", "C28323", "Samsung")  # 1µF 50V X7R(Basic)
C100N = cap("CC0805KRX7R9BB104", "C49678", "YAGEO")  # 100nF 50V X7R(Basic)
C10N = cap("CL21B103KBANNNC", "C1710", "Samsung")  # 10nF 50V X7R(Basic。0805 の C0G は Basic にない)
C1N = cap("CL21B102KBCNNNC", "C46653", "Samsung")  # 1nF 50V X7R(Basic。0805 の C0G は Basic にない)
FB = {
    "Footprint": "Inductor_SMD:L_0805_2012Metric",
    "MPN": "BLM21BD182SN1D",
    "Manufacturer_Name": "Murata",
    "LCSC": "C527614",
}


def build():
    s = Sch()
    # ------------------------------------------------------------ 一次側(GNDPWR 基準)
    s.text(
        "一次側(GNDPWR 基準。バッテリーのハーネスから取る)",
        (6, 8),
        1.524,
    )
    j1 = s.part(
        "Connector_Generic:Conn_01x02",
        "J1",
        "BATT_IN",
        (8, 22),
        mirror=True,
        text_at={"Reference": (1, -1.5, None), "Value": (1, 2.5, None)},
        fields={
            "Footprint": "Connector_JST:JST_EH_S2B-EH_1x02_P2.50mm_Horizontal",
            "MPN": "S2B-EH(LF)(SN)",
            "Manufacturer_Name": "JST",
            "LCSC": "C514173",
        },
    )
    f1 = s.part(
        "Device:Fuse",
        "F1",
        "500mA",
        (14, 22),
        rot=90,
        fields={
            "Footprint": "Fuse:Fuse_1206_3216Metric",
            "MPN": "0466.500NRHF",
            "Manufacturer_Name": "Littelfuse",
            "LCSC": "C151133",
        },
    )
    s.wire(j1["1"][0], f1["1"][0])
    s.label("+BATT_IN", (j1["1"][0][0] + 1 * G, j1["1"][0][1]), (0, -1))
    (x2, y2), _ = j1["2"]
    s.wire((x2, y2), (x2 + G, y2), (x2 + G, y2 + 2 * G))
    s.power("GNDPWR", (x2 + G, y2 + 2 * G), (0, 1))

    # 分圧 1/10: 300k × 3 + 100k(1 本が短絡しても IN が絶対最大定格を超えない)
    x = 20
    r1 = s.part("Device:R", "R1", "300k 0.1%", (x, 24), fields=R300K)
    r2 = s.part("Device:R", "R2", "300k 0.1%", (x, 28), fields=R300K)
    r3 = s.part("Device:R", "R3", "300k 0.1%", (x, 32), fields=R300K)
    r4 = s.part("Device:R", "R4", "100k 0.1%", (x, 38), fields=R100K)
    top = (x * G, 17.5 * G)
    s.wire(f1["2"][0], (x * G, f1["2"][0][1]))
    s.wire(top, r1["1"][0])
    s.power("+BATT", top, (0, -1))
    s.wire(r1["2"][0], r2["1"][0])
    s.wire(r2["2"][0], r3["1"][0])
    s.wire(r3["2"][0], r4["1"][0])
    s.conn(r4["2"], "GNDPWR", 1)
    vdiv = (x * G, 35 * G)
    s.label("VDIV", (vdiv[0] + 0.5 * G, vdiv[1]), (1, 0))

    fb1 = s.part("Device:FerriteBead", "FB1", "BLM21BD182SN1D", (24, 35), rot=90, fields=FB)
    s.wire(vdiv, fb1["1"][0])
    c1 = s.part("Device:C", "C1", "10nF", (28, 38), fields=C10N)
    ain = (28 * G, 35 * G)
    s.wire(fb1["2"][0], ain, c1["1"][0])
    s.wire(ain, (31 * G, ain[1]))
    s.label("AIN", (31 * G, ain[1]), (1, 0))
    s.conn(c1["2"], "HGND", 1)

    fb2 = s.part("Device:FerriteBead", "FB2", "BLM21BD182SN1D", (24, 45), rot=90, fields=FB)
    (xf, yf), _ = fb2["1"]
    s.wire((xf, yf), (xf - 3 * G, yf), (xf - 3 * G, yf + 1.5 * G))
    s.power("GNDPWR", (xf - 3 * G, yf + 1.5 * G), (0, 1))
    s.conn(fb2["2"], "HGND", 1.5)

    # AMC3311 の一次側のコンデンサ(データシート Figure 8-5 の推奨値)
    def cap_pair(ref, val, fields, at, top_net, bot_net):
        c = s.part("Device:C", ref, val, at, fields=fields)
        s.conn(c["1"], top_net, 1)
        s.conn(c["2"], bot_net, 1)

    cap_pair("C2", "1uF", C1U, (6, 55), "HDCDC", "HGND")
    cap_pair("C3", "1nF", C1N, (12, 55), "HDCDC", "HGND")
    cap_pair("C4", "100nF", C100N, (18, 55), "HDCDC", "HGND")
    cap_pair("C5", "100nF", C100N, (24, 55), "HLDO", "HGND")
    cap_pair("C6", "1nF", C1N, (30, 55), "HLDO", "HGND")
    s.text("C2・C3: DCDC_OUT 直近 / C4: HLDO_IN 直近 / C5・C6: HLDO_OUT 直近", (4, 61))

    # ------------------------------------------------------------ AMC3311
    u1 = s.part(
        LOCAL_LIB + ":AMC3311",
        "U1",
        "AMC3311",
        (44, 30),
        fields={
            "Footprint": "Package_SO:SOIC-16W_7.5x10.3mm_P1.27mm",
            "MPN": "AMC3311DWER",
            "Manufacturer_Name": "Texas Instruments",
            "LCSC": "C22441843",
        },
    )
    s.conn(u1["1"], "HDCDC", 2)
    s.conn(u1["2"], "HGND", 2)
    s.conn(u1["3"], "HDCDC", 2)
    s.conn(u1["5"], "HLDO", 2)
    s.conn(u1["6"], "AIN", 2)
    s.conn(u1["7"], "HGND", 2)
    s.conn(u1["8"], "HGND", 1)
    s.no_connect(u1["4"])
    s.conn(u1["9"], "GND", 1)
    s.conn(u1["12"], "+5V", 1)
    s.conn(u1["13"], "LDCDC", 2)
    s.conn(u1["16"], "LDCDC", 2)
    s.conn(u1["15"], "GND", 2)
    s.conn(u1["14"], "DIAG", 2)
    s.dashed((44, 10), (44, 60))
    s.text("絶縁境界(U1 の下は銅箔なし)", (39, 62))

    # ------------------------------------------------------------ 二次側(GND 基準)
    s.text("二次側(GND 基準。ECU シールドの J21 から +5V をもらう)", (56, 8), 1.524)
    cap_pair("C7", "100nF", C100N, (59, 20), "LDCDC", "GND")
    cap_pair("C8", "1nF", C1N, (65, 20), "+5V", "GND")
    cap_pair("C9", "1uF", C1U, (71, 20), "+5V", "GND")
    s.text("C7: DCDC_IN 直近\nC8・C9: VDD 直近", (58, 15))

    r9 = s.part("Device:R", "R9", "47k", (76, 20), fields=R47K)
    s.conn(r9["1"], "+5V", 1)
    s.conn(r9["2"], "DIAG", 1)
    tp1 = s.part(
        "Connector:TestPoint",
        "TP1",
        "DIAG",
        (80, 18),
        fields={"Footprint": "TestPoint:TestPoint_Pad_D1.5mm"},
        in_bom=False,
    )
    s.conn(tp1["1"], "DIAG", 1)
    s.text("DIAG: H = 正常\nL = 起動中・一次側の電源異常\n(出力は fail-safe)", (79, 25))

    # 差動 → 単端(2 倍): VO = 2 × (OUTP − OUTN)
    r5 = s.part("Device:R", "R5", "10k 0.1%", (60, 32), rot=90, fields=R10K)
    r6 = s.part("Device:R", "R6", "10k 0.1%", (60, 39), rot=90, fields=R10K)
    s.wire(u1["11"][0], r5["1"][0])
    s.wire(u1["10"][0], (u1["10"][0][0] + 2 * G, u1["10"][0][1]), (u1["10"][0][0] + 2 * G, r6["1"][0][1]), r6["1"][0])
    s.conn(r5["2"], "OPP", 1)
    s.conn(r6["2"], "OPN", 1)

    r7 = s.part("Device:R", "R7", "20k 0.1%", (66, 48), fields=R20K)
    c10 = s.part("Device:C", "C10", "1nF", (72, 48), fields=C1N)
    s.conn(r7["1"], "OPP", 1)
    s.conn(r7["2"], "GND", 1)
    s.conn(c10["1"], "OPP", 1)
    s.conn(c10["2"], "GND", 1)

    u2 = s.part(
        LOCAL_LIB + ":TLV9001IDBV",
        "U2",
        "TLV9001IDBVR",
        (78, 36),
        fields={"MPN": "TLV9001IDBVR", "Manufacturer_Name": "Texas Instruments", "LCSC": "C398363"},
        text_at={"Reference": (1, -3, "left"), "Value": (1, 3, "left")},
    )
    s.conn(u2["3"], "OPP", 2)
    s.conn(u2["4"], "OPN", 2)
    s.conn(u2["5"], "+5V", 1)
    s.conn(u2["2"], "GND", 1)
    s.conn(u2["1"], "AOUT", 1)
    c12 = s.part("Device:C", "C12", "100nF", (92, 26), fields=C100N)
    s.conn(c12["1"], "+5V", 1)
    s.conn(c12["2"], "GND", 1)

    r8 = s.part("Device:R", "R8", "20k 0.1%", (80, 46), rot=90, fields=R20K)
    c11 = s.part("Device:C", "C11", "1nF", (80, 51), rot=90, fields=C1N)
    s.conn(r8["1"], "OPN", 1)
    s.conn(r8["2"], "AOUT", 1)
    s.conn(c11["1"], "OPN", 1)
    s.conn(c11["2"], "AOUT", 1)
    s.text("R5〜R8 は 0.1% 品(差動アンプのゲインと CMRR)\nC10・C11: 遮断周波数 約 8kHz", (62, 56))

    r10 = s.part("Device:R", "R10", "100", (90, 36), rot=90, fields=R100)
    s.conn(r10["1"], "AOUT", 1)
    s.conn(r10["2"], "V_MON", 1)

    j2 = s.part(
        "Connector_Generic:Conn_01x03",
        "J2",
        "ECU_J21",
        (104, 36),
        fields={
            "Footprint": "Connector_JST:JST_EH_S3B-EH_1x03_P2.50mm_Horizontal",
            "MPN": "S3B-EH(LF)(SN)",
            "Manufacturer_Name": "JST",
            "LCSC": "C263754",
        },
    )
    (x1, y1), _ = j2["1"]
    s.wire((x1, y1), (x1 - G, y1), (x1 - G, y1 - 2 * G))
    s.power("+5V", (x1 - G, y1 - 2 * G), (0, -1))
    (x3, y3), _ = j2["3"]
    s.wire((x3, y3), (x3 - G, y3), (x3 - G, y3 + 2 * G))
    s.power("GND", (x3 - G, y3 + 2 * G), (0, 1))
    s.conn(j2["2"], "V_MON", 3)
    s.text(
        "J2 → ECU シールドの J21(JST EH 3P)へ 1:1\n1: +5V / 2: V_MON(A4)/ 3: GND\n換算: VBAT = 5 × V_ADC",
        (86, 62),
    )

    # 電源ネットの駆動元(コネクタから来るので PWR_FLAG を付ける)
    for net, at, d in (
        ("+BATT", (16, 12), (0, -1)),
        ("GNDPWR", (20, 12), (0, 1)),
        ("+5V", (88, 14), (0, -1)),
        ("GND", (92, 14), (0, 1)),
    ):
        p = (at[0] * G, at[1] * G)
        q = (p[0], p[1] + G)
        if d == (0, -1):  # 電源: 上に電源シンボル、下に PWR_FLAG
            s.power(net, p, (0, -1))
            s.wire(p, q)
            s.flag(q, (0, 1))
        else:  # GND: 上に PWR_FLAG、下に GND
            s.flag(p, (0, -1))
            s.wire(p, q)
            s.power(net, q, (0, 1))

    s.text(
        "J1 ← バッテリーのハーネス(1: +BATT、2: GNDPWR)。分岐点の近くにヒューズを入れる。\n"
        "AMC3311 の IN に保護ダイオードを付けない(漏れ電流が誤差になる。データシート 8.3)",
        (4, 70),
    )
    return s


def main():
    s = build()
    # ローカルシンボルライブラリ
    lib_path = os.path.join(PROJ_DIR, PROJECT + ".kicad_sym")
    with open(lib_path, "w", encoding="utf-8") as f:
        f.write("(kicad_symbol_lib\n\t(version 20251024)\n\t(generator \"kicad_symbol_editor\")\n")
        f.write('\t(generator_version "10.0")\n')
        for blk in s.local.values():
            f.write("\t" + blk + "\n")
        f.write(")\n")
    sch_path = os.path.join(PROJ_DIR, PROJECT + ".kicad_sch")
    s.write(sch_path)
    print("wrote", lib_path)
    print("wrote", sch_path)


if __name__ == "__main__":
    main()
