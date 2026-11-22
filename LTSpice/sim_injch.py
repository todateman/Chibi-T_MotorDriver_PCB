# -*- coding: utf-8 -*-
"""
INJ channel - CURRENT circuit (D1 = P6KE33A drain-GND TVS clamp)
Old circuit (MBR3060FCT schottky freewheel) shown as dashed reference.
"""
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

VTO, KP, LAM, RS_FET = 2.09128, 14.4595, 0.00659881, 0.0237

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

def schottky_i(v, junctions=2):
    if v < 0.15:
        return 0.0
    i, vt = 1e-3, 0.02585 * 1.011
    for _ in range(10):
        vd = v - i * 0.009 / junctions
        i_new = junctions * 5.31e-13 * (np.exp(min(vd / vt, 60)) - 1)
        i = 0.7 * i + 0.3 * i_new
    return max(i, 0.0)

def tvs_i(v, vbr=33.7, rz=0.9):
    return (v - vbr) / rz if v > vbr else 0.0

def sim_inj(RL, LL, clamp, vbat=12.0, vgs_on=4.951,
            t_on=2e-3, t_off=12e-3, t_end=16e-3, dt=2e-6):
    n = int(t_end / dt)
    t = np.arange(n) * dt
    iL = 0.0
    T, I, VD = [], [], []
    for k in range(n):
        tk = t[k]
        vg = vgs_on if (t_on <= tk < t_off) else 0.0
        if vg < VTO and iL <= 1e-9:
            vd = vbat
        else:
            lo, hi = -1.0, 80.0
            for _ in range(38):
                vd = 0.5 * (lo + hi)
                i_out = fet_id(vg, vd)
                i_out += schottky_i(vd - vbat) if clamp == 'schottky' else tvs_i(vd)
                i_out += 2 * max(vd - 55.0, 0) / 0.05
                if i_out > iL:
                    hi = vd
                else:
                    lo = vd
            vd = 0.5 * (lo + hi)
        iL = max(iL + (vbat - iL * RL - vd) / LL * dt, 0.0)
        if k % 10 == 0:
            T.append(tk * 1e3); I.append(iL); VD.append(vd)
    return np.array(T), np.array(I), np.array(VD)

fig, axes = plt.subplots(2, 2, figsize=(13, 9))
fig.suptitle('INJ channel - CURRENT circuit: D1 = P6KE33A drain-GND clamp\n'
             '(dashed: previous circuit w/ MBR3060FCT schottky freewheel, for reference)',
             fontsize=12)
for col, (RL, LL, name) in enumerate([(12.0, 10e-3, 'High-Z injector 12ohm / 10mH'),
                                      (3.0, 4e-3, 'Low-Z injector 3ohm / 4mH')]):
    Tn, In, Vn = sim_inj(RL, LL, 'tvs33')
    To, Io, Vo = sim_inj(RL, LL, 'schottky')
    ax = axes[0, col]
    ax.plot(Tn, In, 'C1-', lw=2, label='I_load NEW (P6KE33A)')
    ax.plot(To, Io, 'C0--', lw=1, label='I_load OLD (schottky)')
    ax.set_title(name); ax.set_xlabel('t [ms]'); ax.set_ylabel('A')
    ax.grid(True); ax.legend()
    ax = axes[1, col]
    ax.plot(Tn, Vn, 'C1-', lw=2, label='V(INJ-) NEW (P6KE33A)')
    ax.plot(To, Vo, 'C0--', lw=1, label='V(INJ-) OLD (schottky)')
    ax.axhline(55, color='k', ls=':', lw=1)
    ax.text(0.2, 56, 'IRLZ34N VDSS = 55V', fontsize=8)
    ax.set_xlabel('t [ms]'); ax.set_ylabel('V'); ax.set_ylim(-2, 62)
    ax.grid(True); ax.legend()
    # release time annotation
    ion = In[(Tn > 10) & (Tn < 12)].mean()
    for (T_, I_, c, dy) in [(Tn, In, 'C1', 0.55), (To, Io, 'C0', 0.35)]:
        aft = T_ >= 12.0
        idx = np.where(I_[aft] < ion * 0.25)[0]
        if len(idx):
            tr = T_[aft][idx[0]] - 12.0
            axes[0, col].annotate(f'1/4 decay: {tr:.2f} ms',
                                  xy=(12 + tr, ion * 0.25),
                                  xytext=(12.6, ion * dy), color=c, fontsize=9,
                                  arrowprops=dict(arrowstyle='->', color=c, lw=0.8))
plt.tight_layout(rect=[0, 0, 1, 0.93])
plt.savefig('sim_inj_results_v2.png', dpi=110)
print('saved')
