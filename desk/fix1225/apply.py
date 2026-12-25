import json,glob,os,sys,re
F='/home/claude/og_1225/fix/';B='/home/claude/og_1225/base/'
W='WRITE-BY-DESK' in sys.argv
bad=[u for u in ['f1-gate','topnews.jp','f1jouhou','f1are','wikipedia','f1technical','f1-fansite','pitdebrief','f1oversteer','grandprix247','scuderiafans','formula1-data','f1livepulse','paddocknews24','formula1-dictionary','lomazoma','headtopics','sundayguardian']]
n=0;titles={}
for f in sorted(glob.glob(F+'*.v.json')):
    d,s=os.path.basename(f)[:-7].split('__'); p=f'{d}/{s}.json'
    a=open(f'{B}{p}').read(); o=open(p).read(); t=open(f).read()
    if a!=o: print('CHANGED upstream',p); continue
    x=json.loads(t); y=json.loads(o)
    if x.get('published')!=y.get('published') or x.get('slug')!=y.get('slug'): print('PUB/SLUG',p); continue
    for u in re.findall(r'https?://[^\s"）)]+',t):
        if 'f1gridwalk' in u: continue
        for b in bad:
            if b in u.lower(): print('BAD',p,u)
    for w in ('Lambiase','ランビアーゼ'):
        if t.count(w)>o.count(w): print('NAME',p)
    if x['title']!=y['title']: titles[y['title']]=x['title'] if y['title']!='エアロレイクなしで' else None; print('TITLE',p,'\n  ',y['title'],'\n  ',x['title'])
    if '12月25日 訂正' in t: print('訂正',p)
    if W: open(p,'w').write(t if t.endswith('\n')==o.endswith('\n') else (t.rstrip('\n')+('\n' if o.endswith('\n') else '')))
    n+=1
print(n)
# 旧題名・規則集の言い方
subs=[(k,v) for k,v in titles.items() if v]+[
 ('切り替えの『0.1秒』をなぜ規則で縮めるのか','切り替えを『0.1秒』縮めるという報道　なぜ時間を規則で決めるのか'),
 ('FIAは2027年に向けて、切り替えの上限を0.3秒に縮める規則の変更を決めた（The Race）。','The Raceは、FIAが2027年に向けて、切り替えの上限を0.3秒に縮める規則の変更を決めたと報じた。')]
for f in glob.glob('deep/*.json')+glob.glob('lens/*.json')+glob.glob('topics/*.json'):
    t=open(f).read();o=t
    for k,v in subs:
        if k in t:
            t=t.replace(k,v);print('SUB',f,k[:30])
    if t!=o:
        json.loads(t)
        if W: open(f,'w').write(t)
