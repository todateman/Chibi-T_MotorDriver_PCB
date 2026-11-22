# -*- coding: utf-8 -*-
"""
Rev 2.11  電源分離の確認: スターター直接駆動(一次側)時の DC-DC(RSD-30G-12)入力電圧
  Battery(Voc, Rbat) -- harness(Rwire, 40A fuse) -- J4(+BATT)
     +-- J2 -- starter motor (Ra, La, back-EMF k*w, load torque w/ compression ripple) -- Q2/Q3 (Rsw) -- GNDPWR
     +-- F2(5A) -- D8(MBR10100CT) -- C7 2200uF -- J5 -- RSD-30G-12 (constant-power load, UVLO 6.3V / restart 8.3V)
  二次側(+12V/GND)は RSD-30G-12 の絶縁の向こう側なので、DC-DC が入力電圧を保てるかどうかだけを見ればよい。
Pure Python (no numpy). LTspice 版: Chibi-T_MotorDriver_PWR_crank.cir
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from svgplot import figure

# --- fixed parts ---
RWIRE = 0.02          # harness + 40A fuse + J4 [ohm]
RSW = 0.005           # Q2/Q3 IRLB3036 x2 (hot) + PCB copper [ohm]
LA = 100e-6           # motor armature inductance [H]
K = 0.03              # motor constant [V/(rad/s)] = [Nm/A]
I_RUN = 30.0          # running (cranking) current set by load torque [A]
RIPPLE = 0.4          # compression torque ripple (+-40%)
F_COMP = 2.5          # compression strokes per second (~300 rpm, 4-stroke single)
TAU_M = 0.05          # mechanical time constant at Ra=0.1 [s]
RF, VF0, RD = 0.015, 0.40, 0.03   # F2 / D8 (forward drop model)
C7, RC7 = 2200e-6, 0.03           # C7 + ESR
P_IN = 15.6 / 0.85                # RSD-30G-12 input power: 12V x 1.3A / eff 85% [W]
UVLO_OFF, UVLO_ON = 6.3, 8.3      # RSD-30G undervoltage shutdown / recovery [V]
T_START, T_END, DT = 0.05, 1.20, 5e-6


def run(voc, rbat, ra, c7=C7):
    j = TAU_M * K * K / 0.1           # inertia giving TAU_M at Ra=0.1
    rs = rbat + RWIRE
    im = w = 0.0
    il = P_IN / (voc - 1.0)
    vc = voc - 0.6
    on = True
    T, VB, VIN, IM = [], [], [], []
    t, n = 0.0, 0
    below9 = 0.0
    vin_min, vb_min = 1e9, 1e9
    uvlo_trips = 0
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
        il = (P_IN / max(vin, 1.0)) if on else 0.0
        il = min(il, 6.3)
        vc += (idd - il) / c7 * DT
        # starter
        if t >= T_START:
            dim = (vb - (RSW + ra) * im - K * w) / LA
            im = max(im + dim * DT, 0.0)
            tl = K * I_RUN * (1 + RIPPLE * math.sin(2 * math.pi * F_COMP * (t - T_START)))
            tq = K * im - tl
            if w > 0 or tq > 0:
                w = max(w + tq / j * DT, 0.0)
        if t >= T_START:
            vin_min = min(vin_min, vin); vb_min = min(vb_min, vb)
            if vin < 9.0:
                below9 += DT
        if n % 20 == 0:
            T.append((t - T_START) * 1e3); VB.append(vb); VIN.append(vin); IM.append(im)
        t += DT; n += 1
    return dict(T=T, VB=VB, VIN=VIN, IM=IM, vb_min=vb_min, vin_min=vin_min, below9=below9,
                trips=uvlo_trips, ipk=max(IM), irun=sum(IM[-2000:]) / 2000)


CASES = [
    ('A: 14.8V, Rbat 0.09, Ra 0.10 (stall ~69A)', 14.8, 0.09, 0.10),
    ('B: 14.8V, Rbat 0.09, Ra 0.05 (stall ~90A)', 14.8, 0.09, 0.05),
    ('C: 13.6V(low), Rbat 0.15(aged/cold), Ra 0.05', 13.6, 0.15, 0.05),
    ('D: 16.4V(full), Rbat 0.09, Ra 0.10', 16.4, 0.09, 0.10),
]

if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    res = []
    print(f'{"case":50} {"Ipk":>6} {"Irun":>6} {"VBmin":>6} {"VINmin":>7} {"<9V ms":>7} {"UVLO":>5}')
    for name, voc, rbat, ra in CASES:
        r = run(voc, rbat, ra)
        res.append((name, r))
        print(f'{name:50} {r["ipk"]:6.1f} {r["irun"]:6.1f} {r["vb_min"]:6.2f} {r["vin_min"]:7.2f} '
              f'{r["below9"]*1e3:7.1f} {r["trips"]:5d}')
    # without C7 hold-up (reference)
    r0 = run(13.6, 0.15, 0.05, c7=100e-6)
    print(f'{"C without C7 (100uF only, reference)":50} {r0["ipk"]:6.1f} {r0["irun"]:6.1f} {r0["vb_min"]:6.2f} '
          f'{r0["vin_min"]:7.2f} {r0["below9"]*1e3:7.1f} {r0["trips"]:5d}')
    sel = lambda r, k, tmax: [(x, y) for x, y in zip(r['T'], r[k]) if x <= tmax]
    def ser(k, tmax, extra=()):
        out = []
        for name, r in list(res) + list(extra):
            pts = sel(r, k, tmax)
            out.append((name.split(':')[0] if ':' in name else name, [p[0] for p in pts], [p[1] for p in pts], False))
        return out
    extra = [('C w/o C7', r0)]
    panels = [
        dict(title='Starter current I(motor)', xlabel='t [ms] (starter ON at 0)', ylabel='A',
             series=ser('IM', 1150)),
        dict(title='V(J4) = +BATT at board (starter + DC-DC share this node)', xlabel='t [ms]', ylabel='V',
             series=ser('VB', 1150), ylim=(4, 17)),
        dict(title='V(J5) = RSD-30G-12 input (after F2 / D8 / C7 hold-up)  — first 200 ms',
             xlabel='t [ms]', ylabel='V', series=ser('VIN', 200, extra),
             hlines=[(9.0, 'RSD-30G min 9V'), (6.3, 'UVLO 6.3V')], ylim=(4, 17)),
    ]
    figure(panels, 'Rev 2.11 cranking: starter direct drive vs. DC-DC input', os.path.join(here, 'sim_pwr_crank.svg'))
    print('saved sim_pwr_crank.svg')
