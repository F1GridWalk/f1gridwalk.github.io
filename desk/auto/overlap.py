import json,glob,re,sys,os
# 使い方: python3 overlap.py <og フォルダ> <slug> [<slug> ...]
O=sys.argv[1].rstrip('/')+'/'
REPO='/home/claude/f1gridwalk.github.io/'
EXC=re.compile(r'formula1\.com/en/(results|racing|latest/article/.*(preview|calendar))|fia\.com/(documents|system/files|news/v8-future)|formula1\.com/en/racing|indycar\.com')
def urls(x): return set(re.findall(r'https?://[^\s"\'）)」]+',json.dumps(x,ensure_ascii=False)))
def quotes(x):
  q=[]
  for b in x.get('body',[]):
    if b[0]=='quote': q+= [s for s in re.findall(r'「([^」]{8,})」',b[1])]
  return q
pub={}
for d in ['lens','topics','deep']:
  for f in glob.glob(REPO+d+'/*.json'):
    try: pub[f]=json.load(open(f))
    except: pass
drafts={f:json.load(open(f)) for f in [O+x+'.v.json' for x in sys.argv[2:]]}
for f,x in drafts.items():
  s=os.path.basename(f); print('##',s)
  own={u for u in urls(x) if 'f1gridwalk.github.io' not in u and not EXC.search(u)}
  for pf,px in pub.items():
    pu=urls(px)
    for u in own:
      if u.rstrip('/') in {v.rstrip('/') for v in pu}: print('  URL overlap',u,'<-',pf.replace(REPO,''))
  for g,y in drafts.items():
    if g!=f:
      for u in own & urls(y): print('  URL overlap draft',u,os.path.basename(g))
  # quotes
  allpub=json.dumps(list(pub.values()),ensure_ascii=False)
  for q in quotes(x):
    if q in allpub: print('  QUOTE overlap',q[:40])
  # title quotes
  body=json.dumps(x['body'],ensure_ascii=False)
  for tq in re.findall(r'「([^」]+)」',x['title']):
    ok=any(tq in q for q in re.findall(r'「([^」]+)」',body))
    print('  title quote',tq,'OK' if ok else 'NOT IN BODY QUOTE')
  print('  chars',len(re.sub(r'https?://\S+','',''.join(b[1] for b in x['body']))))
