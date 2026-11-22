# -*- coding: utf-8 -*-
"""
Chibi-T MotorDriver STRチャンネル 過渡解析
IRLZ34N MODPEXモデル(LEVEL=1)パラメータを使用:
  VTO=2.09128, KP=14.4595, LAMBDA=0.00659881, RS=0.0237, RD=0.0001
負荷: 12Vソレノイド(スターターリレーコイル相当 R=8ohm, L=30mH)
"""
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

# --- device models -----------------------------------------------------
VTO, KP, LAM, RS_FET = 2.09128, 14.4595, 0.00659881, 0.0237

def fet_id(vgs_ext, vds, n_par=2):
    """parallel IRLZ34N pair, source resistance included by iteration"""
    if vds <= 0:
        return 0.0
    i = 0.0
    for _ in range(6):  # fixed-point for source degeneration (RS is tiny)
        vgs = vgs_ext - (i * RS_FET)
        vov = vgs - VTO
        if vov <= 0:
            i_new = 0.0
        elif vds < vov:  # triode
            i_new = KP * (vov * vds - 0.5 * vds * vds) * (1 + LAM * vds)
        else:            # saturation
            i_new = 0.5 * KP * vov * vov * (1 + LAM * vds)
        if abs(i_new - i) < 1e-6:
            i = i_new
            break
        i = 0.5 * i + 0.5 * i_new
    return n_par * i

def diode_i(v, is_=5.31e-13, n=1.011, rs=0.009, npar=2):
    """MBR10100 flyback (2 devices, each dual-die -> npar junctions x2)"""
    if v < 0.2:
        return 0.0
    # solve v = vd + i*rs with exponential diode, Newton
    i = 1e-3
    vt = 0.02585 * n
    for _ in range(10):
        vd = v - i * rs / npar  # per-branch approx
        i_new = npar * 2 * is_ * (np.exp(min(vd / vt, 60)) - 1)
        if abs(i_new - i) < 1e-9 + 1e-6 * abs(i):
            i = i_new
            break
        i = 0.7 * i + 0.3 * i_new
    return max(i, 0.0)

def tvs_i(v, vbr=33.7, rz=0.9):
    """P6KE33A drain-GND clamp"""
    return (v - vbr) / rz if v > vbr else 0.0

def fet_avalanche(v, bv=55.0, rz=0.05):
    """IRLZ34N body-diode avalanche (should never trigger)"""
    return 2 * (v - bv) / rz if v > bv else 0.0

# --- transient solver ---------------------------------------------------
def simulate(RL=8.0, LL=30e-3, vbat=12.0, use_flyback=True, use_tvs=True,
             use_src_res=0.0, vgs_on=4.989, t_on=5e-3, t_off=30e-3,
             t_end=45e-3, dt=4e-6):
    """use_src_res: 旧回路の0.1Ωソース抵抗を入れる場合 >0"""
    n = int(t_end / dt)
    t = np.arange(n) * dt
    iL = 0.0
    out_iL, out_vd, out_pfet, out_itvs, out_vgs_eff = [], [], [], [], []
    for k in range(n):
        tk = t[k]
        vg = vgs_on if (t_on <= tk < t_off) else 0.0
        # OFF & no inductor current -> node sits at vbat (no current anywhere)
        if vg < VTO and iL <= 1e-9:
            vd = vbat
            vgs_eff = vg
            out_step = True
        # solve drain voltage: iL == i_fet + i_tvs + i_aval + i_flyback(vd->bat)
        # (flyback carries current OUT of the drain node back to battery)
        lo, hi = -1.0, 80.0
        for _ in range(38 if not (vg < VTO and iL <= 1e-9) else 0):
            vd = 0.5 * (lo + hi)
            # source resistor (old design) lifts source potential
            if use_src_res > 0:
                # per-FET current ~ iL/2 through 0.1 -> effective vgs reduction
                vs = (iL / 2) * use_src_res
                vgs_eff = vg - vs
                i_sw = fet_id(vgs_eff, vd - vs) if vd > vs else 0.0
            else:
                vgs_eff = vg
                i_sw = fet_id(vg, vd)
            i_out = i_sw
            if use_tvs:
                i_out += tvs_i(vd)
            i_out += fet_avalanche(vd)
            if use_flyback:
                i_out += diode_i(vd - vbat)
            if i_out > iL:
                hi = vd
            else:
                lo = vd
        if not (vg < VTO and iL <= 1e-9):
            vd = 0.5 * (lo + hi)
        # inductor update (semi-implicit euler)
        didt = (vbat - iL * RL - vd) / LL
        iL = max(iL + didt * dt, 0.0)
        if k % 20 == 0:
            out_iL.append(iL); out_vd.append(vd)
            out_pfet.append(max(vd, 0) * max(iL - (tvs_i(vd) if use_tvs else 0)
                                             - (fet_avalanche(vd)), 0)
                            if (t_on <= tk < t_off) or vd < vbat else 0)
            out_itvs.append(tvs_i(vd) if use_tvs else 0.0)
            out_vgs_eff.append(vgs_eff if 'vgs_eff' in dir() else vg)
    ts = t[::20] * 1e3
    return ts, np.array(out_iL), np.array(out_vd), np.array(out_pfet), np.array(out_itvs), np.array(out_vgs_eff)

# === Scenario A: fixed circuit, solenoid load ===========================
tsA, iA, vdA, pA, itvsA, vgA = simulate()
# === Scenario B: flyback diodes fail/open -> TVS must clamp =============
tsB, iB, vdB, pB, itvsB, vgB = simulate(use_flyback=False)
# === Scenario C: OLD design w/ 0.1ohm source R, heavy load 0.5ohm =======
tsC, iC, vdC, pC, itvsC, vgC = simulate(RL=0.5, LL=1e-3, use_src_res=0.1,
                                        use_tvs=False, t_end=25e-3)
# === Scenario C2: NEW design same heavy load ============================
tsD, iD, vdD, pD, itvsD, vgD = simulate(RL=0.5, LL=1e-3, t_end=25e-3)
# === Scenario E: no common GND -> vgs stays 0 ===========================
tsE, iE, vdE, pE, itvsE, vgE = simulate(vgs_on=0.0)

fig, axes = plt.subplots(3, 2, figsize=(14, 12))
fig.suptitle('Chibi-T MotorDriver STR-ch  transient verification (fixed circuit)', fontsize=13)

ax = axes[0, 0]
ax.plot(tsA, iA, label='I_load [A]')
ax.plot(tsA, vdA, label='V(STR-) [V]')
ax.set_title('A: Fixed circuit / solenoid 8ohm 30mH')
ax.set_xlabel('t [ms]'); ax.grid(True); ax.legend()

ax = axes[0, 1]
ax.plot(tsB, vdB, 'r', label='V(STR-) [V]')
ax.plot(tsB, iB, label='I_load [A]')
ax.plot(tsB, itvsB, 'g', label='I_TVS [A]')
ax.axhline(55, color='k', ls='--', lw=0.8, label='VDSS 55V')
ax.set_title('B: Flyback OPEN fault -> P6KE33A clamp')
ax.set_xlabel('t [ms]'); ax.grid(True); ax.legend()

ax = axes[1, 0]
ax.plot(tsC, iC, label='I_load OLD (0.1ohm src R)')
ax.plot(tsD, iD, label='I_load NEW (no src R)')
ax.set_title('C: heavy load 0.5ohm - old vs new')
ax.set_xlabel('t [ms]'); ax.grid(True); ax.legend()

ax = axes[1, 1]
ax.plot(tsC, pC, label='P_FET OLD [W]')
ax.plot(tsD, pD, label='P_FET NEW [W]')
ax.set_title('C: FET dissipation - old vs new')
ax.set_xlabel('t [ms]'); ax.grid(True); ax.legend()

ax = axes[2, 0]
ax.plot(tsE, iE, label='I_load [A] (no common GND)')
ax.set_ylim(-0.5, 3)
ax.set_title('E: Arduino GND not connected -> VGS=0, no output')
ax.set_xlabel('t [ms]'); ax.grid(True); ax.legend()

ax = axes[2, 1]
ax.plot(tsA, pA, label='P_FET pair [W] scenario A')
ax.set_title('A: FET dissipation (solenoid)')
ax.set_xlabel('t [ms]'); ax.grid(True); ax.legend()

plt.tight_layout(rect=[0, 0, 1, 0.97])
plt.savefig('sim_results.png', dpi=110)

# --- numeric summary ----------------------------------------------------
onA = iA[(tsA > 20) & (tsA < 29)]
print('=== A: 修正後回路 + ソレノイド(8Ω/30mH) ===')
print(f'  定常負荷電流      : {onA.mean():.3f} A (理論 12/8.02 = {12/8.024:.3f} A)')
mask_on = (tsA > 20) & (tsA < 29)
print(f'  ON時 V(STR-)      : {vdA[mask_on].mean()*1000:.1f} mV')
print(f'  ON時 FET損失(2石) : {pA[mask_on].mean():.3f} W')
print(f'  OFF時ドレイン最大 : {vdA[tsA > 29.5].max():.2f} V (フライバックでクランプ)')
print(f'  TVS電流最大       : {itvsA.max():.3f} A')
print()
print('=== B: フライバック故障(オープン)時 -> TVSクランプ ===')
print(f'  ドレイン電圧最大  : {vdB.max():.2f} V  (IRLZ34N VDSS=55V 以下か: {"OK" if vdB.max()<55 else "NG"})')
print(f'  TVSピーク電流     : {itvsB.max():.2f} A')
epk = np.trapz(np.maximum(vdB,0)*itvsB, tsB/1000)
print(f'  TVS吸収エネルギー : {epk*1000:.2f} mJ (P6KE33A定格 600W/1ms)')
print()
print('=== C: 重負荷0.5Ω(〜24A級)での新旧比較 ===')
print(f'  旧(0.1Ωあり) 定常電流: {iC[tsC>20].mean():.2f} A / FET損失 {pC[tsC>20].mean():.1f} W')
print(f'  新(0.1Ωなし) 定常電流: {iD[tsD>20].mean():.2f} A / FET損失 {pD[tsD>20].mean():.2f} W')
print()
print('=== E: Arduino GND未接続(共通GNDなし) ===')
print(f'  負荷電流: {iE.max():.4f} A -> 全く動作しない(修正前の不具合を再現)')
