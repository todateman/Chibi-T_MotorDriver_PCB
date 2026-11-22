# -*- coding: utf-8 -*-
"""
Rev 2.11 INJ チャンネル(二次側)の確認
  RSD-30G-12 (12V, Rout) -- J6 -- C6 1000uF / C4 330uF -- J1.1 -- injector (R, L) -- J1.2 = INJ-
  INJ- -- Q1 IRLZ34N (D) ; Q1 S -- R12 0.05ohm -- GND ; D1 P6KE33A: INJ- -> GND
  Gate: Arduino 5V pin (~25ohm) -- R1 330 -- G ; R2 10k G-GND
Pure Python (no numpy). LTspice 版: Chibi-T_MotorDriver_INJ_rev211.cir
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from svgplot import figure

VTO, KP, LAM, RS_FET = 2.09128, 14.4595, 0.00659881, 0.0237   # irlz34n.spi (level 1)
R1, R2, RPIN, VPIN = 330.0, 10e3, 25.0, 5.0
CG = 1.5e-9                       # effective gate capacitance (Ciss + Miller, rough)
R12 = 0.05
VOUT, ROUT = 12.0, 0.03           # RSD-30G-12 + J6 harness
CBULK = 1330e-6                   # C4 + C6
TVS_BV, TVS_RZ = 33.7, 0.9        # P6KE33A (same as Chibi-T_MotorDriver_INJ.cir)
DT = 0.5e-6


def fet_id(vgs, vds):
    if vds <= 0 or vgs <= VTO:
        return 0.0
    i = 0.0
    for _ in range(6):
        vov = (vgs - i * RS_FET) - VTO
        if vov <= 0:
            i_new = 0.0
        elif vds < vov:
            i_new = KP * (vov * vds - 0.5 * vds ** 2) * (1 + LAM * vds)
        else:
            i_new = 0.5 * KP * vov ** 2 * (1 + LAM * vds)
        i = 0.5 * i + 0.5 * i_new
    return i


def tvs_i(v):
    return (v - TVS_BV) / TVS_RZ if v > TVS_BV else 0.0


def run(RL, LL, pw=5e-3, period=10e-3, npulse=3, t0=1e-3):
    t_end = t0 + npulse * period
    il, vg, v12 = 0.0, 0.0, VOUT
    i_fet_prev = 0.0
    tau_g = (R1 + RPIN) * R2 / (R1 + RPIN + R2) * CG
    vg_on = VPIN * R2 / (R1 + RPIN + R2)
    T, I, VD, VG, V12 = [], [], [], [], []
    e_tvs = p_fet = 0.0
    vd_pk = 0.0
    t, n = 0.0, 0
    ion_end, vds_on, vgs_on, close_t = None, None, None, None
    while t < t_end:
        k = int((t - t0) // period) if t >= t0 else -1
        on = 0 <= k < npulse and (t - t0 - k * period) < pw
        vtarget = vg_on if on else 0.0
        vg += (vtarget - vg) * (1 - math.exp(-DT / tau_g))
        vgs = vg - i_fet_prev * R12
        if vgs < VTO and il <= 1e-9:
            vd, ifet = v12, 0.0
        else:
            lo, hi = -1.0, 80.0
            for _ in range(40):
                vd = 0.5 * (lo + hi)
                ifet = fet_id(vgs, vd - i_fet_prev * R12)
                itot = ifet + tvs_i(vd) + 2 * max(vd - 55.0, 0) / 0.05
                if itot > il:
                    hi = vd
                else:
                    lo = vd
            vd = 0.5 * (lo + hi)
            ifet = fet_id(vgs, vd - i_fet_prev * R12)
        i_fet_prev = ifet
        itvs = max(il - ifet, 0.0)
        e_tvs += vd * itvs * DT
        p_fet += vd * ifet * DT
        vd_pk = max(vd_pk, vd)
        il = max(il + (v12 - il * RL - vd) / LL * DT, 0.0)
        v12 += ((VOUT - v12) / ROUT - il) / CBULK * DT
        # first-pulse measurements
        tp = t - t0
        if ion_end is None and tp >= pw - DT:
            ion_end, vds_on, vgs_on = il, vd, vgs
        if ion_end is not None and close_t is None and tp > pw and il < 0.1 * ion_end:
            close_t = tp - pw
        if n % 10 == 0:
            T.append(t * 1e3); I.append(il); VD.append(vd); VG.append(vg); V12.append(v12)
        t += DT; n += 1
    tot = npulse * period
    return dict(T=T, I=I, VD=VD, VG=VG, V12=V12, ion=ion_end, vds_on=vds_on, vgs_on=vgs_on,
                vd_pk=vd_pk, close=close_t, e_tvs=e_tvs / npulse, p_tvs=e_tvs / tot, p_fet=p_fet / tot,
                v12_min=min(V12), visense=ion_end * R12)


CASES = [('10.7ohm / 10mH (measured R, L upper)', 10.7, 10e-3),
         ('10.7ohm / 4mH', 10.7, 4e-3),
         ('3ohm / 4mH (low-Z reference)', 3.0, 4e-3)]

if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    res = []
    print('PW 5ms, 100Hz (worst-case duty 50%)')
    print(f'{"case":38} {"Ion":>5} {"Vgs":>5} {"Vds_on":>7} {"VdPk":>5} {"close":>6} {"E_tvs":>6} {"P_tvs":>6} {"P_Q1":>6} {"V12min":>7}')
    for name, R, L in CASES:
        r = run(R, L)
        res.append((name, r))
        print(f'{name:38} {r["ion"]:5.2f} {r["vgs_on"]:5.2f} {r["vds_on"]*1e3:6.0f}m {r["vd_pk"]:5.1f} '
              f'{r["close"]*1e3:5.2f}m {r["e_tvs"]*1e3:5.1f}m {r["p_tvs"]:6.2f} {r["p_fet"]:6.3f} {r["v12_min"]:7.3f}')
    ser = lambda k: [(n.split(' (')[0], r['T'], r[k], False) for n, r in res]
    panels = [
        dict(title='Injector current', xlabel='t [ms]', ylabel='A', series=ser('I')),
        dict(title='V(INJ-) = Q1 drain (D1 P6KE33A clamp to GND)', xlabel='t [ms]', ylabel='V',
             series=ser('VD'), hlines=[(55, 'IRLZ34N VDSS 55V')], ylim=(-2, 60)),
        dict(title='+12V at J1 (RSD-30G-12 + C4/C6)', xlabel='t [ms]', ylabel='V', series=ser('V12')),
    ]
    figure(panels, 'Rev 2.11 INJ channel: IRLZ34N + R12 0.05ohm + D1 P6KE33A, 12V from RSD-30G-12',
           os.path.join(here, 'sim_inj_rev211.svg'))
    print('saved sim_inj_rev211.svg')
