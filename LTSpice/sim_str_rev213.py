# -*- coding: utf-8 -*-
"""
Rev 2.13  STR チャンネル(一次側)のスイッチング確認: P-ch ハイサイド Q2/Q3 IRF4905PBF x2 並列

  Battery(Voc, Rbat) -- harness(Rwire, Lwire, 40A fuse) -- J4 = +BATT
     +BATT: C9 1uF, D7 SMBJ20A(to GNDPWR), D8 SBR20A45CTFP -> C7 2200uF -> J5 -> RSD-30G-12 (constant power)
     +BATT = S(Q2/Q3)  /  D = STR_OUT -- J2 -- starter motor (Ra, La, back-EMF K*w) -- GNDPWR
     D2/D3 SK1010C x2 : GNDPWR -> STR_OUT (freewheel)
     D4 P6KE33A       : K=+BATT, A=STR_OUT (FET S-D clamp)
     C3 0.1uF + R7 100: STR_OUT - GNDPWR (snubber)
  Gate: R4/R6 10k (G-S) x2, R3/R5 22 (merged, ignored), D6 1SMA4743A 13V (K=+BATT, A=G),
        U1 TLP240A contact (time-varying resistance) + R8 680 -> GNDPWR
        ON: VSG = VBATT * 5k / (5k + 680 + Ron) = 0.88 * VBATT (clamped 13V by D6)

  Two FETs are merged into one (2x capacitances, 2x transconductance). All values are rough models:
    IRF4905: Vth 3.0V, Rds(on) 30mohm/FET (20mohm max @25C x1.5 hot) -> Kp = 9.5 A/V^2 for the pair
             Cgs 2.8nF, Cds 0.76nF, Cgd 4nF/sqrt(1+|Vdg|/2) per FET (Qgd ~ 86nC to 44V)
    TLP240A: ton typ 1ms / max 3ms, toff typ 0.2ms / max 1ms (datasheet, RL 200ohm).
             Contact resistance modeled as R(t) = Ron + 1e8*exp(-t/tau_on)  (on)
                                          R(t) = Ron*exp(t/tau_off)           (off)
             tau chosen so that R reaches ~20ohm at ton / ~2kohm at toff.
  Backward-Euler + Newton on nodes [G, STR_OUT, +BATT, VIN(C7)].  Pure Python (no numpy).
  LTspice equivalent: Chibi-T_MotorDriver_STR_rev213.cir (VDMOS model, not run here)
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from svgplot import figure

# ---------------- parameters ----------------
RWIRE, LWIRE = 0.02, 1.5e-6        # harness + fuse + J4 [ohm], loop inductance [H]
C9 = 1e-6                          # U3 input cap on +BATT
C7, RC7 = 2200e-6, 0.03            # DC-DC hold-up cap + ESR
C3, R7 = 0.1e-6, 100.0             # snubber
P_IN = 12.4 / 0.85                 # RSD-30G-12 input power (typical 12V-side load 12.4W, eff 85%)
UVLO = 6.3
RA, LA, K = 0.10, 100e-6, 0.03     # starter (same as sim_pwr_crank.py, case A)
I_RUN = 30.0
J_M = 0.05 * K * K / 0.1           # inertia -> mech. time const 50ms at Ra=0.1
# FET pair
VTH, KP, LAM = 3.0, 9.5, 0.005
CGS, CDS, CGD0 = 2 * 2.8e-9, 2 * 0.76e-9, 2 * 4e-9
RGS = 10e3 / 2
R8, RON_U1 = 680.0, 1.5
# diodes: smooth piecewise-linear (knee V0, slope 1/Rs)
D8_V0, D8_RS = 0.27, 0.012         # SBR20A45CTFP, both legs
D23_V0, D23_RS = 0.42, 0.012       # SK1010C x2
BD_V0, BD_RS = 0.70, 0.02          # IRF4905 body diode x2
D4_BV, D4_RS = 33.7, 0.9           # P6KE33A
D6_VZ, D6_RS = 13.0, 10.0          # 1SMA4743A
D7_BV, D7_RS = 23.0, 0.5           # SMBJ20A


def sp(x):
    return x + math.log1p(math.exp(-x)) if x > 0 else math.log1p(math.exp(x))


def dio(v, v0, rs, s=0.01):
    return s * sp((v - v0) / s) / rs


def cgd(vdg):
    return CGD0 / math.sqrt(1 + abs(vdg) / 2)


def fet_isd(vsg, vsd):
    """channel current from S to D (P-ch), symmetric for vsd<0"""
    if vsd < 0:
        return -fet_isd(vsg + vsd, -vsd)       # vgd as control when reversed
    vov = 0.05 * sp((vsg - VTH) / 0.05)
    if vov <= 0:
        return 0.0
    if vsd < vov:
        return KP * (vov * vsd - 0.5 * vsd * vsd) * (1 + LAM * vsd)
    return 0.5 * KP * vov * vov * (1 + LAM * vsd)


def solve4(A, b):
    n = 4
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        pv = M[c][c] if abs(M[c][c]) > 1e-30 else 1e-30
        for r in range(c + 1, n):
            f = M[r][c] / pv
            for k in range(c, n + 1):
                M[r][k] -= f * M[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (M[r][n] - sum(M[r][k] * x[k] for k in range(r + 1, n))) / (M[r][r] if abs(M[r][r]) > 1e-30 else 1e-30)
    return x


class Circuit:
    def __init__(self, voc, rbat, state):
        self.voc, self.rs = voc, rbat + RWIRE
        self.__dict__.update(state)        # vg vd vb vin vc3 vc7 iw im w dc_on

    def residual(self, x, dt, ru):
        vg, vd, vb, vin = x
        cgs_i = CGS * ((vg - vb) - (self.vg - self.vb)) / dt
        cgd_i = cgd(self.vd - self.vg) * ((vg - vd) - (self.vg - self.vd)) / dt
        cds_i = CDS * ((vd - vb) - (self.vd - self.vb)) / dt
        rgs_i = (vg - vb) / RGS
        pull = vg / (R8 + ru)
        z6 = dio(vb - vg, D6_VZ, D6_RS, 0.05) - dio(vg - vb, 0.7, 1.0)
        isd = fet_isd(vb - vg, vb - vd)
        bd = dio(vd - vb, BD_V0, BD_RS)
        d4 = dio(vb - vd, D4_BV, D4_RS, 0.05)
        d23 = dio(-vd, D23_V0, D23_RS)
        im = (self.im + dt / LA * (vd - K * self.w)) / (1 + dt * RA / LA)
        if im < 0:
            im = 0.0
        snub = (vd - self.vc3) / (R7 + dt / C3)
        c9 = C9 * (vb - self.vb) / dt
        d7 = dio(vb, D7_BV, D7_RS, 0.05)
        d8 = dio(vb - vin, D8_V0, D8_RS)
        iw = (self.iw + dt / LWIRE * (self.voc - vb)) / (1 + dt * self.rs / LWIRE)
        c7 = (vin - self.vc7) / (RC7 + dt / C7)
        load = P_IN / max(vin, 1.0) if self.dc_on else 0.0
        fg = cgs_i + cgd_i + rgs_i + pull - z6
        fd = -cgd_i + cds_i - isd + bd - d4 - d23 + im + snub
        fb = -cgs_i - cds_i - rgs_i + z6 + isd - bd + d4 + c9 + d7 + d8 - iw
        fv = -d8 + c7 + load
        return [fg, fd, fb, fv], dict(isd=isd, bd=bd, d4=d4, d23=d23, im=im, snub=snub, d7=d7, d8=d8, iw=iw, c7=c7)

    def step(self, dt, ru):
        x = [self.vg, self.vd, self.vb, self.vin]
        for _ in range(40):
            f, _aux = self.residual(x, dt, ru)
            J = [[0.0] * 4 for _ in range(4)]
            for j in range(4):
                h = 1e-6 * max(1.0, abs(x[j]))
                xp = x[:]; xp[j] += h
                fp, _ = self.residual(xp, dt, ru)
                for i in range(4):
                    J[i][j] = (fp[i] - f[i]) / h
            dx = solve4(J, [-v for v in f])
            m = max(abs(v) for v in dx)
            if m > 2.0:
                dx = [v * 2.0 / m for v in dx]
            x = [a + b for a, b in zip(x, dx)]
            if m < 1e-7:
                break
        f, aux = self.residual(x, dt, ru)
        dv = max(abs(x[0] - self.vg), abs(x[1] - self.vd), abs(x[2] - self.vb))
        self.vg, self.vd, self.vb, self.vin = x
        self.vc3 += aux['snub'] * dt / C3
        self.vc7 += aux['c7'] * dt / C7
        self.iw, self.im = aux['iw'], aux['im']
        self.w = max(self.w + (K * self.im - K * I_RUN) / J_M * dt, 0.0) if self.w > 0 or K * self.im > K * I_RUN else self.w
        if self.dc_on and self.vin < UVLO:
            self.dc_on = False
        return dv, aux


def run(voc, rbat, mode, ton=1e-3, toff=0.2e-3, t_end=None):
    """mode 'on': U1 LED on at t=0.2ms from rest.  mode 'off': motor running at 30A, U1 LED off at t=0.1ms."""
    tau_on = ton / math.log(1e8 / 20.0)
    tau_off = toff / math.log(2000.0 / RON_U1)
    idc = P_IN / (voc - 1.0)
    if mode == 'on':
        vb = voc - (rbat + RWIRE) * idc
        st = dict(vg=vb, vd=0.0, vb=vb, vin=vb - 0.3, vc3=0.0, vc7=vb - 0.3, iw=idc, im=0.0, w=0.0, dc_on=True)
        t_ev, t_end = 0.2e-3, t_end or (ton * 1.6 + 6e-3)
    else:
        vb = voc - (rbat + RWIRE) * (I_RUN + idc)
        vsg = min(0.88 * vb, D6_VZ)
        rds = 1 / (KP * (vsg - VTH))
        vd = vb - I_RUN * rds
        st = dict(vg=vb - vsg, vd=vd, vb=vb, vin=vb - 0.3, vc3=vd, vc7=vb - 0.3, iw=I_RUN + idc, im=I_RUN,
                  w=(vd - RA * I_RUN) / K, dc_on=True)
        t_ev, t_end = 0.1e-3, t_end or (toff * 2.5 + 0.6e-3)
    c = Circuit(voc, rbat, st)
    t, dt = 0.0, 1e-7
    T, VSG, VSD, ID, PF, VB, IM, ID23, VD = [], [], [], [], [], [], [], [], []
    e_sw = e_lin = 0.0
    vsd_pk = vsd_neg = 0.0
    vb_pk, vb_min = c.vb, c.vb
    t_last = -1
    t90 = t10 = None
    while t < t_end:
        if mode == 'on':
            ru = 1e9 if t < t_ev else RON_U1 + 1e8 * math.exp(-(t - t_ev) / tau_on)
        else:
            ru = RON_U1 if t < t_ev else min(1e9, RON_U1 * math.exp((t - t_ev) / tau_off))
        if t < t_ev < t + dt:
            dt = max(t_ev - t, 1e-9)
        dv, aux = c.step(dt, ru)
        t += dt
        vsg, vsd = c.vb - c.vg, c.vb - c.vd
        p = aux['isd'] * vsd
        e_sw += p * dt
        if t10 is not None and t90 is None:
            e_lin += p * dt      # between 10% and 90% of the VSD swing
        vsd_pk = max(vsd_pk, vsd)
        vb_pk, vb_min = max(vb_pk, c.vb), min(vb_min, c.vb)
        # switching window: time between 10% and 90% of |VSD| swing
        if mode == 'off':
            if t10 is None and t > t_ev and vsd > 0.1 * c.vb:
                t10 = t
            if t90 is None and t > t_ev and vsd > 0.9 * c.vb:
                t90 = t
        else:
            if t10 is None and t > t_ev and vsd < 0.9 * c.vb:
                t10 = t
            if t90 is None and t > t_ev and vsd < 0.1 * c.vb:
                t90 = t
        if t - t_last >= (2e-6 if mode == 'on' else 0.5e-6) or dv > 0.2:
            T.append(t * 1e3); VSG.append(vsg); VSD.append(vsd); ID.append(aux['isd']); PF.append(p / 2)
            VB.append(c.vb); IM.append(c.im); ID23.append(aux['d23']); VD.append(c.vd)
            t_last = t
        # adaptive step
        if dv > 0.1:
            dt = max(dt * 0.5, 2e-9)
        elif dv < 0.01:
            dt = min(dt * 1.3, 2e-6)
    pk_p = max(PF)
    return dict(T=T, VSG=VSG, VSD=VSD, ID=ID, PF=PF, VB=VB, IM=IM, ID23=ID23, VD=VD,
                e_fet=e_sw / 2, e_lin=e_lin / 2, pk_p=pk_p, vsd_pk=vsd_pk, vb_pk=vb_pk, vb_min=vb_min,
                t_sw=(t90 - t10) if (t10 and t90) else float('nan'), im_end=c.im,
                ipk=max(IM), vsg_end=c.vb - c.vg)


CASES = [
    # name, Voc, Rbat, ton, toff
    ('A: 14.8V, U1 typ (ton 1ms / toff 0.2ms)', 14.8, 0.09, 1e-3, 0.2e-3),
    ('A: 14.8V, U1 max (ton 3ms / toff 1ms)', 14.8, 0.09, 3e-3, 1e-3),
    ('C: 13.6V/Rbat 0.15, U1 typ', 13.6, 0.15, 1e-3, 0.2e-3),
]

if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    on_res, off_res = [], []
    print('--- turn-on (motor at rest, inrush) ---')
    print(f'{"case":44} {"Ipk":>5} {"tsw":>7} {"Esw/FET":>8} {"Ewin/FET":>8} {"Ppk/FET":>8} {"VSGend":>7} {"VSDend":>7} {"VBmin":>6}')
    for name, voc, rb, ton, toff in CASES:
        r = run(voc, rb, 'on', ton, toff)
        on_res.append((name, r))
        print(f'{name:44} {r["ipk"]:5.1f} {r["t_sw"]*1e6:6.0f}u {r["e_lin"]*1e3:7.1f}m {r["e_fet"]*1e3:7.0f}m {r["pk_p"]:7.0f}W '
              f'{r["vsg_end"]:7.2f} {r["VSD"][-1]:7.3f} {r["vb_min"]:6.2f}')
    print('--- turn-off (motor running 30A) ---')
    print(f'{"case":44} {"tsw":>7} {"Esw/FET":>8} {"Ppk/FET":>8} {"VSDpk":>6} {"VBpk":>6} {"D23pk":>6}')
    for name, voc, rb, ton, toff in CASES:
        r = run(voc, rb, 'off', ton, toff)
        off_res.append((name, r))
        print(f'{name:44} {r["t_sw"]*1e6:6.0f}u {r["e_lin"]*1e3:7.1f}m {r["pk_p"]:7.0f}W {r["vsd_pk"]:6.2f} '
              f'{r["vb_pk"]:6.2f} {max(r["ID23"]):6.1f}')
    lab = lambda n: n.split(' (')[0]
    ser = lambda res, k: [(lab(n), r['T'], r[k], False) for n, r in res]
    panels = [
        dict(title='Turn-on: starter current (motor at rest -> inrush)', xlabel='t [ms] (U1 LED on at 0.2ms)',
             ylabel='A', series=ser(on_res, 'IM')),
        dict(title='Turn-on: VSG (gate drive) and VSD of Q2/Q3', xlabel='t [ms]', ylabel='V',
             series=[(lab(n) + ' VSG', r['T'], r['VSG'], False) for n, r in on_res[:2]] +
                    [(lab(n) + ' VSD', r['T'], r['VSD'], True) for n, r in on_res[:2]]),
        dict(title='Turn-off: VSD of Q2/Q3 and STR_OUT (motor 30A, freewheel via D2/D3)',
             xlabel='t [ms] (U1 LED off at 0.1ms)', ylabel='V',
             series=[(lab(n) + ' VSD', r['T'], r['VSD'], False) for n, r in off_res] +
                    [(lab(n) + ' STR_OUT', r['T'], r['VD'], True) for n, r in off_res[:1]],
             hlines=[(55, 'IRF4905 VDSS 55V')], ylim=(-3, 60)),
    ]
    figure(panels, 'Rev 2.13 STR high-side switch: IRF4905 x2, U1 TLP240A gate drive, D2/D3 SK1010C freewheel',
           os.path.join(here, 'sim_str_rev213.svg'))
    print('saved sim_str_rev213.svg')
