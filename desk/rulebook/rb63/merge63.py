#!/usr/bin/env python3
# rb63 merge: pp_*.v.json (people patches), pn_*.v.json (new people), v_*.v.json (new terms).
# Writes only with argument WRITE-BY-DESK. Run from the repo root.
import json, sys, glob, os, re
RB = os.path.dirname(os.path.abspath(__file__))
WRITE = len(sys.argv) > 1 and sys.argv[1] == 'WRITE-BY-DESK'
BAD = ['f1-gate', 'topnews.jp', 'f1jouhou', 'f1are', 'wikipedia', 'f1technical', 'f1-fansite', 'pitdebrief',
       'f1oversteer', 'sundayguardian', 'lomazoma', 'headtopics', 'grandprix247', 'scuderiafans', 'formula1-data',
       'f1livepulse', 'paddocknews24', 'formula1-dictionary']
LAMB = ['ランビアーゼ', 'lambiase', 'Lambiase']
errs = []

def load(pat):
    out = []
    for f in sorted(glob.glob(os.path.join(RB, pat))):
        out += json.load(open(f))
    return out

P = json.load(open('deep/people.json'))
R = json.load(open('deep/rules.json'))
people = {p['id']: p for p in P['people']}
terms = {t['id']: t for t in R['terms']}

def chk_src(lst, who):
    for s in lst:
        u = s.get('url', '').lower()
        if any(b in u for b in BAD): errs.append(f'{who}: bad source {u}')
        if not s.get('name') or not s.get('url'): errs.append(f'{who}: source missing name/url')

def chk_text(obj, who):
    t = json.dumps(obj, ensure_ascii=False)
    for w in LAMB:
        if w in t: errs.append(f'{who}: contains {w}')
    t = re.sub(r'衝撃吸収|(からの|の|にかかる|受けた|大きな|強い)衝撃(を|に|が|から|で)', '', t)
    for w in ['筆者', '衝撃', '激写']:
        if w in t: errs.append(f'{who}: banned word {w}')

# people patches
np = 0
for x in load('pp_*.v.json'):
    i = x['id']
    if i not in people: errs.append(f'patch unknown id {i}'); continue
    p = people[i]
    chk_text({k: v for k, v in x.items() if k not in ('src_remove', 'appears_remove')}, i)
    for k in ['body', 'short', 'role', 'org', 'avoid', 'words', 'kana', 'en', 'aliases', 'seo']:
        if k in x:
            if k == 'body':
                if not isinstance(x['body'], list) or not x['body']: errs.append(f'{i}: body not list'); continue
                old = len(''.join(p.get('body', [])))
                new = len(''.join(x['body']))
                if old and new < old * 0.8: errs.append(f'{i}: body shrinks {old}->{new}')
            p[k] = x[k]
    urls = {s['url'] for s in p['sources']}
    rm = set(x.get('src_remove', []))
    for u in rm:
        if u not in urls: errs.append(f'{i}: src_remove not found {u}')
    p['sources'] = [s for s in p['sources'] if s['url'] not in rm]
    add = x.get('src_add', [])
    chk_src(add, i)
    for s in add:
        if s['url'] not in {t['url'] for t in p['sources']}: p['sources'].append(s)
    p['appears'] = [a for a in p['appears'] if a not in set(x.get('appears_remove', []))]
    for a in x.get('appears_add', []):
        if a not in p['appears']: p['appears'].append(a)
    p['checked'] = x.get('checked', '2026-12-30')
    np += 1

# new people
nn = 0
keys = ['id', 'name', 'kana', 'en', 'aliases', 'role', 'org', 'short', 'avoid', 'words', 'sources', 'appears', 'checked', 'body']
for x in load('pn_*.v.json'):
    i = x['id']
    if i in people: errs.append(f'new id exists {i}'); continue
    if not re.fullmatch(r'[a-z0-9-]+', i): errs.append(f'bad id {i}')
    miss = [k for k in keys if k not in x]
    if miss: errs.append(f'{i}: missing {miss}')
    if not x.get('en'): errs.append(f'{i}: empty en')
    chk_text(x, i); chk_src(x.get('sources', []), i)
    for a in x.get('aliases', []):
        if len(a) <= 2: errs.append(f'{i}: short alias {a}')
    people[i] = x; P['people'].append(x); nn += 1

# new terms
nt = 0
tkeys = ['id', 'term', 'aliases', 'cat', 'short', 'body', 'rule', 'words', 'see', 'examples', 'src', 'checked']
newids = {y['id'] for y in load('v_*.v.json')}
for x in load('v_*.v.json'):
    i = x['id']
    if i in terms: errs.append(f'term exists {i}'); continue
    miss = [k for k in tkeys if k not in x]
    if miss: errs.append(f'{i}: missing {miss}')
    if x.get('cat') not in R['cats']: errs.append(f'{i}: bad cat {x.get("cat")}')
    for s in x.get('see', []):
        if s not in terms and s not in newids: errs.append(f'{i}: see unknown {s}')
    for e in x.get('examples', []):
        m = re.match(r'/news/([^/]+)/', e.get('u', ''))
        if not os.path.exists(e.get('u','').strip('/') + '/index.html'): errs.append(f'{i}: example missing {e.get("u")}')
    for a in x.get('aliases', []):
        if len(a) <= 3 and not re.search(r'[ぁ-んァ-ン一-龥]', a): errs.append(f'{i}: short alias {a}')
    chk_text(x, i); chk_src(x.get('src', []), i)
    terms[i] = x; R['terms'].append(x); nt += 1


# term patches (existing terms): replace only the given keys
ntp = 0
tpkeys = {'term','aliases','cat','short','body','rule','words','see','examples','src','checked'}
for x in load('tp_*.v.json'):
    i = x.get('id')
    if i not in terms: errs.append(f'tp unknown term {i}'); continue
    bad = [k for k in x if k != 'id' and k not in tpkeys]
    if bad: errs.append(f'{i}: tp bad keys {bad}')
    t = terms[i]
    if 'body' in x and sum(len(b) for b in x['body']) < (0.8 if i!='gardening-leave' else 0.5)*sum(len(b) for b in t.get('body', [])): errs.append(f'{i}: tp body shrank >20%')
    if 'cat' in x and x['cat'] not in R['cats']: errs.append(f'{i}: bad cat')
    for s_ in x.get('see', []):
        if s_ not in terms: errs.append(f'{i}: see unknown {s_}')
    for e in x.get('examples', []):
        m = re.match(r'/news/([^/]+)/', e.get('u', ''))
        if not os.path.exists(e.get('u','').strip('/') + '/index.html'): errs.append(f'{i}: example missing {e.get("u")}')
    for a in x.get('aliases', []):
        if len(a) <= 3 and not re.search(r'[ぁ-んァ-ン一-龥]', a): errs.append(f'{i}: short alias {a}')
    chk_text({k:v for k,v in x.items()}, i); chk_src(x.get('src', []), i)
    for k, v in x.items():
        if k != 'id': t[k] = v
    ntp += 1
print(f'term patches {ntp}')

print(f'people patched {np}, new people {nn}, new terms {nt}; people {len(P["people"])}, terms {len(R["terms"])}')
for e in errs: print('ERR', e)
if WRITE:
    if errs: print('NOT WRITTEN (errors)'); sys.exit(1)
    open('deep/people.json', 'w').write(json.dumps(P, ensure_ascii=False, indent=1))
    open('deep/rules.json', 'w').write(json.dumps(R, ensure_ascii=False, indent=1))
    print('WRITTEN')
