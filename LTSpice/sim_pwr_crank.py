# -*- coding: utf-8 -*-
"""
Rev 2.13  スターター直接駆動(一次側)時の DC-DC(RSD-30G-12)入力電圧と Q2/Q3 の導通損失
  Battery(Voc, Rbat) -- harness(Rwire, 40A fuse) -- J4(+BATT)
     +-- Q2/Q3 IRF4905 x2 (P-ch high side, Rds depends on VSG = 0.88*V(+BATT), clamp 13V)
           -- J2 (STR_OUT) -- starter motor (Ra, La, back-EMF k*w, load torque w/ compression ripple) -- GNDPWR
     +-- F2(5A) -- D8(SBR20A45CTFP) -- C7 2200uF -- J5 -- RSD-30G-12 (constant-power load, UVLO 6.3V / restart 8.3V)
  二次側(+12V/GND)は RSD-30G-12 の絶縁の向こう側なので、DC-DC が入力電圧を保てるかどうかだけを見ればよい。
Pure Python (no numpy). LTspice 版: Chibi-T_MotorDriver_PWR_crank.cir
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from svgplot import figure

# --- fixed parts ---
RWIRE = 0.02          # harness + 40A fuse + J4 [ohm]
VTH, KP = 3.0, 9.5    # Q2/Q3 IRF4905 x2: Rds = 1/(KP*(VSG-VTH)), 30mohm/FET @VSG10 (hot)  (same as sim_str_rev213.py)
R_PCB = 0.003         # PCB copper + J2 [ohm]
LA = 100e-6           # motor armature inductance [H]
K = 0.03              # motor constant [V/(rad/s)] = [Nm/A]
I_RUN = 30.0          # running (cranking) current set by load torque [A]
RIPPLE = 0.4          # compression torque ripple (+-40%)
F_COMP = 2.5          # compression strokes per second (~300 rpm, 4-stroke single)
TAU_M = 0.05          # mechanical time constant at Ra=0.1 [s]
RF = 0.015                         # F2
D8_MODELS = {'SBR20A45CTFP': (0.27, 0.012), 'MBR10100CT': (0.40, 0.03)}   # D8 (VF0, Rd), both legs
C7, RC7 = 2200e-6, 0.03           # C7 + ESR
P_TYP = 12.4 / 0.85               # RSD-30G-12 input power: typical 12V-side load 12.4W / eff 85% [W]
P_HEAVY = 28.3 / 0.85             # all 12V loads at peak at once 28.3W
UVLO_OFF, UVLO_ON = 6.3, 8.3      # RSD-30G undervoltage shutdown / recovery [V]
T_START, T_END, DT = 0.05, 1.20, 5e-6


def rsw(vb):
    vsg = min(0.88 * vb, 13.0)
    return 1.0 / (KP * max(vsg - VTH, 0.05)) + R_PCB


def run(voc, rbat, ra, c7=C7, p_in=P_TYP, d8='SBR20A45CTFP'):
    VF0, RD = D8_MODELS[d8]
    j = TAU_M * K * K / 0.1           # inertia giving TAU_M at Ra=0.1
    rs = rbat + RWIRE
    im = w = 0.0
    il = p_in / (voc - 1.0)
    vc = voc - 0.6
    on = True
    T, VB, VIN, IM = [], [], [], []
    t, n = 0.0, 0
    below9 = 0.0
    vin_min, vb_min = 1e9, 1e9
    uvlo_trips = 0
    e_fet = e_d8 = 0.0
    vsg_min = 99.0
    PF = []
    while t < T_END:
        # DC-DC branch (D8 conducts only forward)
        idd = (voc - rs * im - VF0 - vc + RC7 * il) / (rs + RF + RD + RC7)
        if idd < 0:
            idd = 0.0
        vb = voc - rs * (im + idd)
        vin = vc + RC7 * (idd - il)
        # RSD-30G-12 UVLO
        if on and vin < UVLO_OFF:
            on = False; uvlo_trips += 1
        elif not on and vin > UVLO_ON:
            on = True
        il = (p_in / max(vin, 1.0)) if on else 0.0
        il = min(il, 6.3)
        vc += (idd - il) / c7 * DT
        # starter
        if t >= T_START:
            rs_now = rsw(vb)
            dim = (vb - (rs_now + ra) * im - K * w) / LA
            im = max(im + dim * DT, 0.0)
            tl = K * I_RUN * (1 + RIPPLE * math.sin(2 * math.pi * F_COMP * (t - T_START)))
            tq = K * im - tl
            if w > 0 or tq > 0:
                w = max(w + tq / j * DT, 0.0)
        if t >= T_START:
            vin_min = min(vin_min, vin); vb_min = min(vb_min, vb)
            if vin < 9.0:
                below9 += DT
            pf = im * im * (rs_now - R_PCB) / 2         # per FET
            e_fet += pf * DT
            e_d8 += idd * (VF0 + RD * idd) * DT
            vsg_min = min(vsg_min, min(0.88 * vb, 13.0))
        if n % 20 == 0:
            T.append((t - T_START) * 1e3); VB.append(vb); VIN.append(vin); IM.append(im)
            PF.append(im * im * (rsw(vb) - R_PCB) / 2 if t >= T_START else 0.0)
        t += DT; n += 1
    tc = T_END - T_START
    return dict(T=T, VB=VB, VIN=VIN, IM=IM, PF=PF, vb_min=vb_min, vin_min=vin_min, below9=below9,
                trips=uvlo_trips, ipk=max(IM), irun=sum(IM[-2000:]) / 2000, pfet_avg=e_fet / tc,
                pfet_pk=max(PF), pfet_run=sum(PF[-2000:]) / 2000, pd8=e_d8 / tc, vsg_min=vsg_min)


CASES = [
    ('A: 14.8V, Rbat 0.09, Ra 0.10 (stall ~69A)', 14.8, 0.09, 0.10),
    ('B: 14.8V, Rbat 0.09, Ra 0.05 (stall ~90A)', 14.8, 0.09, 0.05),
    ('C: 13.6V(low), Rbat 0.15(aged/cold), Ra 0.05', 13.6, 0.15, 0.05),
    ('D: 16.4V(full), Rbat 0.09, Ra 0.10', 16.4, 0.09, 0.10),
]

if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    res = []
    hdr = (f'{"case":52} {"Ipk":>5} {"Irun":>5} {"VBmin":>6} {"VINmin":>6} {"<9V ms":>7} {"UVLO":>4} '
           f'{"VSGmin":>6} {"Pfet pk/avg/run":>17} {"Pd8":>5}')
    print(hdr)
    def show(name, r):
        print(f'{name:52} {r["ipk"]:5.1f} {r["irun"]:5.1f} {r["vb_min"]:6.2f} {r["vin_min"]:6.2f} '
              f'{r["below9"]*1e3:7.1f} {r["trips"]:4d} {r["vsg_min"]:6.2f} '
              f'{r["pfet_pk"]:5.0f}/{r["pfet_avg"]:4.1f}/{r["pfet_run"]:4.1f} W {r["pd8"]:5.2f}')
    for name, voc, rbat, ra in CASES:
        r = run(voc, rbat, ra)
        res.append((name, r)); show(name, r)
    heavy = []
    for name, voc, rbat, ra in (CASES[0], CASES[2]):
        r = run(voc, rbat, ra, p_in=P_HEAVY)
        nm = name.split(':')[0] + ' heavy load 28W'
        heavy.append((nm, r)); show(nm, r)
    r_old = run(*CASES[2][1:], p_in=P_HEAVY, d8='MBR10100CT')
    show('C heavy load 28W, D8 = MBR10100CT (old, reference)', r_old)
    r0 = run(13.6, 0.15, 0.05, c7=100e-6)
    show('C without C7 (100uF only, reference)', r0)
    sel = lambda r, k, tmax: [(x, y) for x, y in zip(r['T'], r[k]) if x <= tmax]
    def ser(k, tmax, extra=()):
        out = []
        for name, r in list(res) + list(extra):
            pts = sel(r, k, tmax)
            out.append((name.split(':')[0] if ':' in name else name, [p[0] for p in pts], [p[1] for p in pts],
                        name in dict(extra)))
        return out
    panels = [
        dict(title='Starter current I(motor)  (Q2/Q3 high side, Rds rises as V(+BATT) sags)',
             xlabel='t [ms] (starter ON at 0)', ylabel='A', series=ser('IM', 1150)),
        dict(title='V(J4) = +BATT at board (starter + DC-DC share this node)', xlabel='t [ms]', ylabel='V',
             series=ser('VB', 1150), ylim=(4, 17)),
        dict(title='V(J5) = RSD-30G-12 input (after F2 / D8 / C7 hold-up) - first 200 ms  (dashed: heavy load 28W)',
             xlabel='t [ms]', ylabel='V', series=ser('VIN', 200, heavy),
             hlines=[(9.0, 'RSD-30G min 9V'), (6.3, 'UVLO 6.3V')], ylim=(4, 17)),
    ]
    figure(panels, 'Rev 2.13 cranking: starter high-side drive vs. DC-DC input', os.path.join(here, 'sim_pwr_crank.svg'))
    print('saved sim_pwr_crank.svg')
