# DEEP GRID 用。slug は deep-<slug> の形（col_assets_deep の出力名）で渡す。
# build combined paste page from published OFF GRID slugs
import json,os,re,sys,shutil,html
# 使い方: python3 mkpaste.py <xposts.json のあるフォルダ> <daily/日付 フォルダ> <paste名 例 paste_1130a> <見出しの語 例 11/30朝のコラム> <slug>...
import sys
F=sys.argv[1]
LABEL=sys.argv[4]
D=sys.argv[2]
OUT=D+'/'+sys.argv[3]; os.makedirs(OUT+'/img',exist_ok=True)
T=open('/home/claude/reserve/daily/2026-10-22/paste_usgp3/index.html',encoding='utf-8').read()
head=T[:T.index('<main>')].replace('アメリカGPコラム note貼り付け',''+LABEL+' note貼り付け')
script=T[T.index('</section></main><script>')+len('</section></main>'):]
X=json.load(open(F+'/xposts.json',encoding='utf-8'))
def body(slug):
    s=open(f'{D}/note_{slug}_コピー用.html',encoding='utf-8').read()
    i=s.index('<div id="body"'); j=s.index('>',i)+1; depth=1; k=j
    for m in re.finditer(r'<(/?)div\b',s[j:]):
        depth+= -1 if m.group(1) else 1
        if depth==0: k=j+m.start(); break
    return s[j:k]
slugs=sys.argv[5:]
parts=[]
for n,slug in enumerate(slugs,1):
    d=json.load(open(f'{D}/note_{slug}_input.json',encoding='utf-8')); d['published']=json.load(open('/home/claude/f1gridwalk.github.io/deep/'+slug[5:]+'.json',encoding='utf-8'))['published']
    shutil.copy(f'{D}/note_{slug}_見出し画像.png',f'{OUT}/img/{slug}.png')
    shutil.copy(f'{D}/x_{slug}.png',f'{OUT}/img/x_{slug}.png')
    t=html.escape(d['title']); tags=html.escape(d['noteTags'])
    u=f'https://f1gridwalk.github.io/deep/{slug[5:]}/?utm_source=x&amp;utm_campaign={slug[5:]}'
    p=f'p{n}'
    parts.append(f'''<section class="part" id="{p}"><h2><span class="tag">DEEP GRID</span>{t}</h2><p class="sub">サイトに公開：{d['published'][11:16]}</p><ol class="steps">
<li class="st im"><div class="hd"><span class="no">1</span><b>見出し画像</b><em>画像</em></div><img src="img/{slug}.png" alt="見出し画像"><button class="cp dl" data-img="img/{slug}.png" data-name="{slug}_見出し画像.png">ダウンロード</button></li>
<li class="st"><div class="hd"><span class="no">2</span><b>タイトル</b></div><div class="bx" id="{p}t">{t}</div><button class="cp" data-plain="{p}t">タイトルをコピー</button></li>
<li class="st"><div class="hd"><span class="no">3</span><b>本文</b></div><div class="bx tall" id="{p}r">{body(slug)}</div><button class="cp" data-rich="{p}r">本文をコピー</button></li>
<li class="st"><div class="hd"><span class="no">4</span><b>ハッシュタグ</b></div><div class="bx" id="{p}h">{tags}</div><button class="cp" data-plain="{p}h">タグをコピー</button></li>
</ol><h3 class="xh">X</h3><ol class="steps">
<li class="st im"><div class="hd"><b>X用の画像</b><em>画像</em></div><img src="img/x_{slug}.png" alt="X用の画像"><button class="cp dl" data-img="img/x_{slug}.png" data-name="x_{slug}.png">ダウンロード</button></li>
<li class="st"><div class="hd"><b>① noteをシェアするときの文</b></div><div class="bx" id="{p}x0">{html.escape(X[slug])}</div><button class="cp" data-plain="{p}x0">コピー</button></li>
<li class="st"><div class="hd"><b>② ①への返信</b></div><div class="bx" id="{p}x1">ほかの海外記事も読みたい方は、F1 Grid Walkへ。
{u}</div><button class="cp" data-plain="{p}x1">コピー</button></li>
<li class="st"><div class="hd"><b>③ ②への返信</b></div><div class="bx" id="{p}x2">毎日の海外F1ニュースは、日本語でこちらにまとめています。
https://f1gridwalk.github.io/</div><button class="cp" data-plain="{p}x2">コピー</button></li>
</ol></section>''')
nav=''.join(f'<a href="#p{n}">{n}</a>' for n in range(1,len(slugs)+1))
page=head+f'<main><header><h1>'+LABEL+f' note貼り付け</h1><p>いま公開済みは{len(slugs)}本です。青い番号は文章、緑は画像です。</p><nav>{nav}</nav></header>'+''.join(parts)+'</main>'+script
open(OUT+'/index.html','w',encoding='utf-8').write(page)
md='# '+LABEL+' X投稿\n\n'+''.join(f"## {json.load(open(f'{D}/note_{s}_input.json',encoding='utf-8'))['title']}\n\n① {X[s]}\n\n② ほかの海外記事も読みたい方は、F1 Grid Walkへ。\nhttps://f1gridwalk.github.io/deep/{s[5:]}/?utm_source=x&utm_campaign={s[5:]}\n\n③ 毎日の海外F1ニュースは、日本語でこちらにまとめています。\nhttps://f1gridwalk.github.io/\n\n" for s in slugs)
open(D+'/X投稿_'+sys.argv[3].replace('paste_','')+'.md','w',encoding='utf-8').write(md)
print('ok',len(slugs))
