#!/usr/bin/env python3
"""Build the practice page ("FP3 に向けて") from lab data.

  python lab/page/make_practice.py lab/page/races/2026-yasmarina.json out.html lab/data/2026-yasmarina-FP1.json lab/data/2026-yasmarina-FP2.json

Any number of practice files (FP1, FP2, FP3); a missing or empty file is skipped.
Same page shape as the race and qualifying pages (one <style>, markup in .wrap, one <script> with const D),
so the site's tools/gpdata_import.py can take it.
"""
import datetime as dt, json, os, re, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from make_quali import QCSS  # same extra rules as the qualifying page

PCSS = '''
.ty{display:inline-block;min-width:1.6em;padding:0 4px;border-radius:9px;font-size:11px;font-weight:800;text-align:center;line-height:1.6;border:1.5px solid}
.pses{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin:8px 0 0}.pses div{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:6px 10px;font-size:12.5px;line-height:1.6}
.pses b{font-size:14px}
'''
# FP1 reserve and rookie drivers (not in drivers_2026.json)
RESERVE = {'IWA': '岩佐歩夢', 'VES': 'ヴェスティ', 'VAN': 'バンドーン', 'CRA': 'クロフォード', 'BRO': 'ブラウニング', 'DUN': 'ダン', 'ARO': 'アロン', 'HIR': '平川亮', 'FOR': 'フォルナローリ', 'BEG': 'ベガノビッチ', 'ZHO': '周冠宇', 'DOO': 'ドゥーハン', 'SHW': 'シュワルツマン', 'MAI': 'マイニ'}
TT = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')) if s else None


def session(path, tz):
    if not path or not os.path.exists(path):
        return None
    d = json.load(open(path))
    if d.get('source') != 'OpenF1' or not d.get('laps'):
        print('skipped (no OpenF1 laps):', path)
        return None
    k = d['session']
    # red flags: drop laps that started while the session was stopped
    red, on = [], None
    for x in sorted(d.get('rc') or [], key=lambda x: x['at']):
        m = (x.get('msg') or '').upper()
        if re.search(r'(^|[^A-Z])RED FLAG', m) and on is None:  # not CHEQUERED FLAG
            on = x['at']
        elif on and ('GREEN' in m or 'SESSION RESUMED' in m or 'PIT EXIT OPEN' in m):
            red.append([on, x['at']]); on = None
    if on:
        red.append([on, '9999'])
    # deleted lap times: "CAR 44 (HAM) TIME 1:23.456 DELETED ... LAP 5 ...". Matched by the time itself,
    # because the lap number in the message is often one more than OpenF1's lap_number.
    dtimes = {}
    for x in sorted(d.get('rc') or [], key=lambda x: x['at']):
        m = x.get('msg') or ''
        g = re.search(r'\((\w{3})\) TIME (\d+):(\d+\.\d+) (DELETED|REINSTATED)', m)
        if g:
            key = (g.group(1), round(int(g.group(2)) * 60 + float(g.group(3)), 3))
            if g.group(4) == 'DELETED':
                dtimes[key] = 1
            else:
                dtimes.pop(key, None)
    deleted = set()
    for l in d['laps']:
        if l.get('t') and (l.get('d'), round(l['t'], 3)) in dtimes:
            deleted.add((l['d'], l['n']))
    stint = {}
    for s in d.get('stints') or []:
        for n in range((s.get('a') or 0), (s.get('b') or -1) + 1):
            stint[(s['d'], n)] = (s.get('s'), s.get('c'), (s.get('age') or 0) + n - s['a'])
    laps = {}
    for l in d['laps']:
        if not l.get('d'):
            continue
        laps.setdefault(l['d'], {})[l['n']] = l
    out = {}
    for a, L in laps.items():
        ns = sorted(L)
        rows = []
        for i, n in enumerate(ns):
            l = L[n]
            nxt = L.get(n + 1)
            pin = (nxt is not None and nxt.get('pout')) or i == len(ns) - 1
            r = any(a_ <= (l.get('ds') or '') < b_ for a_, b_ in red)
            s, c, age = stint.get((a, n), (None, None, None))
            rows.append({'n': n, 't': l.get('t'), 's': [l.get('s1'), l.get('s2'), l.get('s3')], 'st': l.get('st'), 'pout': bool(l.get('pout')),
                         'pin': bool(pin), 'red': r, 'del': (a, n) in deleted, 'stint': s, 'c': c, 'age': age, 'ds': l.get('ds')})
        out[a] = rows
    w = d.get('weather') or []
    tr = [x['track'] for x in w if x.get('track')]  # 0 is a missing reading, not a cold track
    start = TT(d.get('date') or min(l['ds'] for l in d['laps'] if l.get('ds')))
    res = {r['d']: r for r in d.get('result') or []}
    # rain needs 3 readings or more: one reading alone is often a sensor blip
    return {'k': k, 'laps': out, 'red': red, 'deleted': len(deleted), 'res': res, 'start': start, 'track': [min(tr), max(tr)] if tr else None,
            'air': [min(x['air'] for x in w if x.get('air') is not None), max(x['air'] for x in w if x.get('air') is not None)] if w else None,
            'rain': sum(1 for x in w if x.get('rain')) >= 3, 'drivers': d.get('drivers') or [], 'sk': d.get('session_key'), 'fetched': d.get('fetched')}


def fit(xs, ys):
    n = len(xs); mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs); syy = sum((y - my) ** 2 for y in ys)
    if not sxx:
        return 0, 0
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return b, (b * b * sxx / syy) if syy else 0


def long_runs(rows):
    """Runs of at least 5 laps on one set of tyres, at a steady pace (cool-down laps dropped)."""
    by = {}
    for r in rows:
        if r['stint'] is not None:
            by.setdefault(r['stint'], []).append(r)
    runs = []
    for s, L in sorted(by.items()):
        ok = [r for r in L if r['t'] and not r['pout'] and not r['pin'] and not r['red'] and not r['del']]
        if len(ok) < 5:
            continue
        m = st.median(r['t'] for r in ok)
        keep = [r for r in ok if r['t'] <= m * 1.03]
        if len(keep) < 5:
            continue
        m = st.median(r['t'] for r in keep)
        keep = [r for r in keep if m * 0.98 <= r['t'] <= m * 1.02]  # second pass, around the run's own pace (a push lap is not race pace either)
        if len(keep) < 5:
            continue
        b, r2 = fit([r['age'] for r in keep], [r['t'] for r in keep])
        runs.append({'c': keep[0]['c'], 'age0': L[0]['age'], 'laps': [[r['age'], r['t']] for r in keep], 'med': round(st.median(r['t'] for r in keep), 3),
                     'slope': round(b, 3), 'r2': round(r2, 2), 'n': len(keep), 'from': L[0]['n'], 'to': L[-1]['n']})
    return runs


def main(race_path, out_path, *paths):
    R = json.load(open(race_path))
    tz = dt.timezone(dt.timedelta(hours=R.get('tz', 0)))
    jst = dt.timezone(dt.timedelta(hours=9))
    S = [s for s in (session(p, tz) for p in paths) if s]
    if not S:
        sys.exit('no practice data yet')
    names = json.load(open(os.path.join(HERE, 'drivers_2026.json')))['drivers']
    race_tpl = open(os.path.join(HERE, 'template.html')).read()
    tpl = open(os.path.join(HERE, 'template_practice.html')).read()
    head = race_tpl[:race_tpl.index('<div class="wrap">')]
    k = head.rindex('</style>')
    head = head[:k] + QCSS + PCSS + head[k:]

    last = S[-1]
    info = {}
    for s in S:
        for x in s['drivers']:
            info[x['abbr']] = x
    abbrs = sorted({a for s in S for a in s['laps']}, key=lambda a: (last['res'].get(a, {}).get('p') or 99, a))
    drivers, best, runs, cnt, top, sec = [], {}, {}, {}, {}, {}
    for a in abbrs:
        nm = names.get(a)
        if not nm:  # a reserve or rookie in FP1: Japanese name from RESERVE, team and colour from a regular of the same OpenF1 team
            reg = next((names[x['abbr']] for s in S for x in s['drivers'] if x['abbr'] in names and x.get('team') == info.get(a, {}).get('team')), None)
            nm = {'n': RESERVE.get(a) or (info.get(a, {}).get('name') or a).split()[-1].title(), 't': reg['t'] if reg else info.get(a, {}).get('team') or '', 'c': reg['c'] if reg else info.get(a, {}).get('color') or '#888888'}
            if a not in RESERVE:
                print('WARNING: no Japanese name for', a, '- add it to RESERVE')
        drivers.append({'a': a, 'n': nm['n'], 't': nm['t'], 'c': nm['c'], 'p': last['res'].get(a, {}).get('p')})
        best[a], cnt[a], runs[a] = {}, {}, []
        sp, sb = [], [[], [], []]
        for s in S:
            rows = s['laps'].get(a, [])
            cnt[a][s['k']] = len(rows)
            ok = [r for r in rows if r['t'] and not r['del'] and not r['red']]
            if ok:
                b = min(ok, key=lambda r: r['t'])
                best[a][s['k']] = [b['t'], b['c'], b['n'], b['age']]
            for r in rows:
                if r['st']:
                    sp.append(r['st'])
            for r in ok:
                for i in range(3):
                    if r['s'][i]:
                        sb[i].append(r['s'][i])
            for x in long_runs(rows):
                x['ses'] = s['k']; runs[a].append(x)
        top[a] = max(sp) if sp else None
        sec[a] = [min(v) if v else None for v in sb]

    # checks: our best lap and order against OpenF1's own classification of each session
    qa = []
    for s in S:
        bad, n = [], 0
        for a, r in s['res'].items():
            q = r.get('q')
            q = q[0] if isinstance(q, list) else q
            ours = best.get(a, {}).get(s['k'], [None])[0]
            if q is None and ours is None:
                continue
            n += 1
            if q is None or ours is None or abs(q - ours) > 0.002:
                bad.append(names.get(a, {}).get('n', a))
        qa.append([f"{s['k']} のベストタイム", 'warn' if bad else 'ok' if n else 'info',
                   (f'{n}人分を、OpenF1 のセッション結果と照らし合わせて一致。' if not bad else '一致しない：' + '、'.join(bad) + '。') if n else 'セッション結果がまだないため、照らし合わせていません。'])
        notes = []
        if s['red']:
            notes.append(f"赤旗が {len(s['red'])} 回。止まっている間に始まった周は使っていません")
        if s['deleted']:
            notes.append(f"消されたタイムが {s['deleted']} 周。ベストから外しています")
        if s['rain']:
            notes.append('雨の記録あり')
        qa.append([f"{s['k']} の記録", 'info' if notes else 'ok', '。'.join(notes) + '。' if notes else '赤旗・タイム削除・雨の記録はありません。'])
    qa.append(['公式結果との照合', 'info', 'フリー走行は Jolpica（公式結果の出どころ）に載らないため、もう一つの出どころとの照合はしていません。OpenF1 の中の、周のデータとセッション結果を照らし合わせています。'])

    ses = []
    for s in S:
        ses.append({'k': s['k'], 'loc': s['start'].astimezone(tz).strftime('%H:%M'), 'jst': s['start'].astimezone(jst).strftime('%-m/%-d %H:%M'),
                    'track': s['track'], 'air': s['air'], 'red': len(s['red']), 'rain': s['rain']})
    D = {'ses': ses, 'drivers': drivers, 'best': best, 'runs': runs, 'cnt': cnt, 'top': top, 'sec': sec, 'qa': qa}
    fetched = max(s['fetched'] for s in S if s['fetched'])
    up = dt.datetime.fromisoformat(fetched).astimezone(jst)
    js = lambda o: json.dumps(o, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    sk = '、'.join(f"{s['k']} session_key {s['sk']}" for s in S)
    names_s = '・'.join(s['k'] for s in S)
    html = (head.replace('<title>__TITLE__</title>', f"<title>{R['name']} フリー走行の比較</title>")
            + tpl.replace('__H1__', f"{R['name']} {names_s}を、図で見る").replace('__SUB__', f"{names_s}のデータから、次のセッションに向けて")
            .replace('__UPDATE__', f"{up.year}年{up.month}月{up.day}日 {up:%H:%M}").replace('__SESSION__', sk)
            .replace('__DATA__', js(D)).replace('__RACE__', js({'gp': f"/gp/{R['slug']}/", 'news': R.get('pnews')})))
    open(out_path, 'w').write(html)
    print('wrote', out_path, f'{len(html) // 1024} KB;', names_s, ';', len(drivers), 'drivers;', sum(len(v) for v in runs.values()), 'long runs')
    for k_, s_, m in qa:
        print(f'  [{s_}] {k_}: {m}')


if __name__ == '__main__':
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
