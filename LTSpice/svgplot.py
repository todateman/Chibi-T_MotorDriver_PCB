# -*- coding: utf-8 -*-
"""Minimal SVG line-plot helper (no numpy / matplotlib needed)."""

COLORS = ['#d62728', '#1f77b4', '#2ca02c', '#ff7f0e', '#9467bd', '#8c564b']


def _nice_ticks(lo, hi, n=5):
    import math
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw), default=raw)
    start = math.floor(lo / step) * step
    ticks, v = [], start
    while v <= hi + 1e-9 * step:
        if v >= lo - 1e-9 * step:
            ticks.append(round(v, 10))
        v += step
    return ticks


def figure(panels, title, path, width=1100, panel_h=260):
    """panels: list of dict(title, xlabel, ylabel, series=[(label, xs, ys, dashed)], hlines=[(y,label)], ylim=(lo,hi))"""
    ml, mr, mt, mb = 70, 20, 50, 45
    h = mt + len(panels) * (panel_h + mb) + 10
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{h}" '
           f'font-family="Helvetica,Arial,sans-serif" style="background:#fff">',
           f'<rect width="100%" height="100%" fill="#fff"/>',
           f'<text x="{width/2}" y="28" font-size="17" text-anchor="middle">{title}</text>']
    for pi, p in enumerate(panels):
        y0 = mt + pi * (panel_h + mb)
        pw = width - ml - mr
        xs_all = [x for s in p['series'] for x in s[1]]
        ys_all = [y for s in p['series'] for y in s[2]]
        xlo, xhi = min(xs_all), max(xs_all)
        ylo, yhi = p.get('ylim') or (min(ys_all), max(ys_all))
        if yhi - ylo < 1e-12:
            yhi = ylo + 1
        pad = 0.05 * (yhi - ylo)
        if not p.get('ylim'):
            ylo, yhi = ylo - pad, yhi + pad
        X = lambda x: ml + (x - xlo) / (xhi - xlo) * pw
        Y = lambda y: y0 + panel_h - (y - ylo) / (yhi - ylo) * panel_h
        out.append(f'<rect x="{ml}" y="{y0}" width="{pw}" height="{panel_h}" fill="none" stroke="#333"/>')
        for t in _nice_ticks(ylo, yhi):
            out.append(f'<line x1="{ml}" x2="{ml+pw}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" stroke="#ddd"/>'
                       f'<text x="{ml-6}" y="{Y(t)+4:.1f}" font-size="11" text-anchor="end">{t:g}</text>')
        for t in _nice_ticks(xlo, xhi, 8):
            out.append(f'<line y1="{y0}" y2="{y0+panel_h}" x1="{X(t):.1f}" x2="{X(t):.1f}" stroke="#eee"/>'
                       f'<text x="{X(t):.1f}" y="{y0+panel_h+15}" font-size="11" text-anchor="middle">{t:g}</text>')
        for yv, lab in p.get('hlines', []):
            if ylo <= yv <= yhi:
                out.append(f'<line x1="{ml}" x2="{ml+pw}" y1="{Y(yv):.1f}" y2="{Y(yv):.1f}" stroke="#000" '
                           f'stroke-dasharray="3,3"/><text x="{ml+pw-4}" y="{Y(yv)-3:.1f}" font-size="11" '
                           f'text-anchor="end">{lab}</text>')
        for si, (lab, xs, ys, dashed) in enumerate(p['series']):
            c = COLORS[si % len(COLORS)]
            step = max(1, len(xs) // 3000)
            pts = ' '.join(f'{X(x):.1f},{Y(min(max(y, ylo), yhi)):.1f}' for x, y in zip(xs[::step], ys[::step]))
            da = ' stroke-dasharray="6,4"' if dashed else ''
            out.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="1.6"{da}/>')
            out.append(f'<line x1="{ml+10}" x2="{ml+34}" y1="{y0+14+si*16}" y2="{y0+14+si*16}" stroke="{c}" '
                       f'stroke-width="2"{da}/><text x="{ml+40}" y="{y0+18+si*16}" font-size="12">{lab}</text>')
        out.append(f'<text x="{ml+pw/2}" y="{y0-6}" font-size="13" text-anchor="middle">{p["title"]}</text>')
        out.append(f'<text x="{ml+pw/2}" y="{y0+panel_h+32}" font-size="12" text-anchor="middle">{p["xlabel"]}</text>')
        out.append(f'<text x="16" y="{y0+panel_h/2}" font-size="12" text-anchor="middle" '
                   f'transform="rotate(-90 16 {y0+panel_h/2})">{p["ylabel"]}</text>')
    out.append('</svg>')
    open(path, 'w', encoding='utf-8').write('\n'.join(out))
