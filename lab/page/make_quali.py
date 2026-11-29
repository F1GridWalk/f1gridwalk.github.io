#!/usr/bin/env python3
"""Build the qualifying analysis page from lab data.

  python lab/page/make_quali.py lab/data/2026-qatar-Q.json lab/page/races/2026-qatar.json out.html

Uses the same race file as make_page.py (name, slug, tz; optional "qnews": [title, path] for one related story).
The page has the same shape as the race page (one <style>, markup in .wrap, one <script> with const D),
so the site's tools/gpdata_import.py can take it.
"""
import datetime as dt, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
QCSS = '''
.qsum{display:grid;gap:8px}
.qpole{font:inherit;text-align:left;width:100%;background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:10px 12px;color:var(--ink);cursor:pointer;display:grid;grid-template-columns:1fr auto;align-items:end;gap:2px 10px}
.qpole small{grid-column:1/-1;color:var(--muted);font-size:11.5px}.qpole b{font-size:20px;line-height:1.3}.qpole b span{font-size:12px;font-weight:400;color:var(--muted);margin-left:6px}
.qpole b i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}.qpole em{font-style:normal;font-size:22px;font-weight:700;font-variant-numeric:tabular-nums}
.qsum dl{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:0}.qsum dl div{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:6px 10px}
.qsum dt{font-size:11.5px;color:var(--muted)}.qsum dd{margin:0;font-size:15px;font-weight:700;font-variant-numeric:tabular-nums}
.qsum dl [data-a]{cursor:pointer}.qsum dl dt{line-height:1.4}
.dsel{font:inherit;font-size:16px;width:100%;min-height:44px;padding:6px 8px;border:2px solid var(--line);border-radius:10px;background:var(--surface);color:var(--ink)}
.lgq{display:flex;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--muted);margin:0 0 8px}.lgq i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:4px;vertical-align:-1px}
.box svg text{font-variant-numeric:tabular-nums}
.one{font-size:14.5px;font-weight:700;line-height:1.6;margin:4px 0 8px;padding-left:9px;border-left:3px solid var(--clay)}
.box svg g.hit{cursor:pointer;outline:none}.box svg g.hit:focus-visible>rect:first-child,.box svg g.hit:focus-visible>circle:first-child{stroke:var(--ink);stroke-width:2;stroke-dasharray:3 2}
.tab:disabled{opacity:.4;cursor:default}.tabs{flex-wrap:wrap}
.tw{overflow-x:auto;margin-top:8px}.cmp{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}.cmp caption{text-align:left;font-size:12px;color:var(--muted);padding-bottom:4px}
.cmp th,.cmp td{padding:6px 5px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}.cmp th[scope=row],.cmp thead th:first-child{text-align:left;font-weight:400;color:var(--muted)}
.cmp thead th{font-size:12px}.cmp thead i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:4px}.cmp td b{font-weight:800;display:block}.cmp td small{display:block;font-size:11px;color:var(--muted);font-weight:400}.cmp td{vertical-align:top}.cmp th[scope=row]{white-space:normal;min-width:4.5em}.cmp th,.cmp td{padding-left:4px;padding-right:4px}.cmp .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
'''


def main(data_path, race_path, out_path):
    d = json.load(open(data_path))
    R = json.load(open(race_path))
    names = json.load(open(os.path.join(HERE, 'drivers_2026.json')))['drivers']
    race_tpl = open(os.path.join(HERE, 'template.html')).read()
    tpl = open(os.path.join(HERE, 'template_quali.html')).read()
    head = race_tpl[:race_tpl.index('<div class="wrap">')]  # same styles as the race page
    k = head.rindex('</style>')
    head = head[:k] + QCSS + head[k:]  # a few rules only this page uses

    res = {r['d']: r for r in d.get('result') or []}
    O = d.get('official') or {}
    OQ = {r['d']: r for r in O.get('qualifying') or []}
    info = {x['abbr']: x for x in d['drivers']}

    # the three parts of qualifying from race control (SESSION STARTED / FINISHED)
    starts = [x['at'] for x in d['rc'] if (x.get('msg') or '') == 'SESSION STARTED']
    ends = [x['at'] for x in d['rc'] if (x.get('msg') or '') == 'SESSION FINISHED']
    parts = []
    for i, a in enumerate(starts[:3]):
        b = next((e for e in ends if e > a), None)
        parts.append([a, b])
    T = lambda s: dt.datetime.fromisoformat(s).timestamp()
    def part_of(ds):
        if not ds:
            return None
        t = T(ds)
        for i, (a, b) in enumerate(parts):
            nxt = T(parts[i + 1][0]) if i + 1 < len(parts) else 1e12
            if T(a) - 120 <= t < nxt - 60:
                return i + 1
        return None

    comp = {}
    for s in d['stints']:
        for n in range(s['a'], s['b'] + 1):
            comp[(s['d'], n)] = s['c']

    def qpos(a):
        p = res.get(a, {}).get('p')
        return p if p is not None else OQ.get(a, {}).get('pos')

    abbrs = sorted({x['abbr'] for x in d['drivers']}, key=lambda a: (qpos(a) or 99, a))
    drivers, laps = [], {}
    for a in abbrs:
        nm = names.get(a) or {'n': info[a]['name'].split()[-1].title(), 't': info[a]['team'], 'c': info[a].get('color') or '#888888'}
        if a not in names:
            print('WARNING: no Japanese name for', a)
        q = res.get(a, {}).get('q')
        q = q if isinstance(q, list) else [q, None, None]
        q = (q + [None, None, None])[:3]
        drivers.append({'a': a, 'n': nm['n'], 't': nm['t'], 'c': nm['c'], 'p': qpos(a), 'q': q,
                        'off': 'official' if res.get(a, {}).get('p') is None and a in OQ else None})
        laps[a] = [[l['n'], l['t'], l.get('s1'), l.get('s2'), l.get('s3'), l.get('st'), part_of(l.get('ds')), comp.get((a, l['n'])), bool(l.get('pout'))]
                   for l in sorted([l for l in d['laps'] if l['d'] == a], key=lambda l: l['n'])]

    # checks against the official qualifying (Jolpica)
    qa = []
    if OQ:
        def secs(t):
            if not t:
                return None
            m_, s_ = t.split(':') if ':' in t else ('0', t)
            return int(m_) * 60 + float(s_)
        bad = [x['a'] for x in drivers if x['a'] in OQ and x['p'] != OQ[x['a']]['pos']]
        fixed = [x['a'] for x in drivers if x['off']]
        msg = '公式結果と一致。' if not (bad or fixed) else ''
        if fixed:
            msg += 'OpenF1 に順位がない人は公式の順位を使った：' + '、'.join(f"{names.get(a, {}).get('n', a)}（{OQ[a]['pos']}位）" for a in fixed) + '。'
        if bad:
            msg += '一致しない：' + '、'.join(names.get(a, {}).get('n', a) for a in bad) + '。'
        qa.append(['予選の順位', 'err' if bad else 'warn' if fixed else 'ok', msg])
        has_t = any(o.get(k) for o in OQ.values() for k in ('q1', 'q2', 'q3'))
        tb = []
        for x in drivers:
            o = OQ.get(x['a'])
            if not o:
                continue
            for k, key in enumerate(('q1', 'q2', 'q3')):
                a_, b_ = x['q'][k], secs(o.get(key))
                if (a_ is None) != (b_ is None) or (a_ is not None and abs(a_ - b_) > 0.002):
                    tb.append(f"{x['n']}の{key.upper()}")
        if not has_t:
            qa.append(['Q1・Q2・Q3 のタイム', 'info', '公式結果（Jolpica）にタイムがまだ入っていないため、順位だけ照らし合わせました。'])
        else:
            qa.append(['Q1・Q2・Q3 のタイム', 'warn' if tb else 'ok', '公式結果と一致。' if not tb else '一致しない：' + '、'.join(tb) + '。'])
    else:
        qa.append(['公式結果との照合', 'warn', '公式結果（Jolpica）が取れていないため、照らし合わせていません。'])
    np_ = sum(1 for p in parts if p[1])
    qa.append(['Q1・Q2・Q3 の区切り', 'ok' if np_ == 3 else 'warn', 'レースコントロールの記録から3つに分けた。' if np_ == 3 else f'区切りが {np_} つしか見つからなかった。周の Q1〜Q3 の振り分けは参考。'])

    D = {'drivers': drivers, 'laps': laps, 'parts': len(parts), 'qa': qa}
    t0 = dt.datetime.fromisoformat(parts[0][0] if parts else d['laps'][0]['ds'])
    jst = t0.astimezone(dt.timezone(dt.timedelta(hours=9)))
    loc = t0.astimezone(dt.timezone(dt.timedelta(hours=R.get('tz', 0))))
    part = '夜' if loc.hour >= 17 or loc.hour < 4 else '昼' if loc.hour >= 11 else '朝'
    local = f"現地は{loc.day}日の{part}" if loc.date() != jst.date() else f"現地も{loc.day}日"
    pole = drivers[0]
    sub = f"予選：{jst.year}年{jst.month}月{jst.day}日（日本時間。{local}） · ポール {pole['n']}"
    fetched = d.get('fetched')
    up = dt.datetime.fromisoformat(fetched).astimezone(dt.timezone(dt.timedelta(hours=9))) if fetched else dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    race = {'gp': f"/gp/{R['slug']}/", 'news': R.get('qnews')}
    js = lambda o: json.dumps(o, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    session = f"session_key {d['session_key']}、" if d.get('session_key') else ''
    html = (head.replace('<title>__TITLE__</title>', f"<title>{R['name']} 予選の比較</title>")
            + tpl.replace('__H1__', f"{R['name']} 予選を、図で見る").replace('__SUB__', sub)
            .replace('__UPDATE__', f"{up.year}年{up.month}月{up.day}日").replace('__SESSION__', session)
            .replace('__DATA__', js(D)).replace('__RACE__', js(race)))
    open(out_path, 'w').write(html)
    print('wrote', out_path, f'{len(html) // 1024} KB; pole', pole['n'], '; parts', len(parts), '; official', O.get('race'))
    for k, s_, m in qa:
        print(f'  [{s_}] {k}: {m}')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
