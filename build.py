#!/usr/bin/env python3
"""Build static pages for F1 Grid Walk.

Reads articles.json (plus teams.json, circuits.json) and writes:
  news/<id>/index.html   one page per article (kept even after the article leaves articles.json)
  news/index.html        a plain-HTML list of every article page (crawlable without JavaScript)
  news/archive.json      the data behind the pages (merged every run, never shrinks)
  sitemap.xml            home + list + every article page

Run from the repository root:  python3 build.py
Only the Python standard library is used.
"""
import hashlib
import html
import json
import os
import re
import urllib.parse
from urllib.parse import quote
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
SITE = 'https://f1gridwalk.github.io'
JST = timezone(timedelta(hours=9))
OG_IMAGE = SITE + '/og-image.png?v=2'

KIND = {'primary': '一次情報', 'news': '報道', 'tech': '技術', 'rumor': '噂', 'fan': 'ファン投稿', 'voice': 'ファンの声'}
KIND_TIP = {
    'primary': 'F1・FIA・チームなど当事者の公式発表',
    'news': '報道機関の記事',
    'tech': '技術の解説・分析記事',
    'rumor': '報道で出たうわさ・未確認の話',
    'fan': 'ファン掲示板で話題の投稿（未確認を含む）',
    'voice': '日本と海外のファンの反応を、F1 Grid Walk がまとめたもの（ファンの意見です）',
}
PRIMARY_SRC = re.compile(r'^(Formula1\.com|F1公式|FIA)(\s|$)', re.I)
LANG = {'en': '英語', 'it': 'イタリア語', 'de': 'ドイツ語', 'es': 'スペイン語', 'fr': 'フランス語',
        'pt': 'ポルトガル語', 'nl': 'オランダ語', 'pl': 'ポーランド語', 'fi': 'フィンランド語',
        'sv': 'スウェーデン語', 'da': 'デンマーク語', 'hu': 'ハンガリー語', 'zh': '中国語',
        'ko': '韓国語', 'ja': '日本語'}
KEEP = ('id', 'kind', 'primary', 'lang', 'region', 'source', 'provider', 'cat', 'circuit', 'teams', 'topic',
        'title', 'summary', 'orig', 'url', 'published', 'voices', 'note', 'new', 'before')
ID_OK = re.compile(r'^[a-z0-9][a-z0-9-]{0,120}$')

e = lambda s: html.escape(str(s if s is not None else ''), quote=True)


# who publishes the summaries and columns (structured data for search engines)
PUBLISHER = {'@type': 'Organization', 'name': 'F1 Grid Walk', 'alternateName': 'F1グリッドウォーク', 'url': SITE + '/', 'publishingPrinciples': SITE + '/about/',
             'logo': {'@type': 'ImageObject', 'url': SITE + '/icon-512.png', 'width': 512, 'height': 512}}


def ld(obj):
    """One <script type="application/ld+json"> tag, safe inside HTML."""
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace('</', '<\\/') + '</script>\n'


def load(name, default=None):
    p = os.path.join(ROOT, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def write(rel, text):
    p = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    old = None
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            old = f.read()
    if old != text:
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        return True
    return False


OLD_LASTMOD = {}  # loc -> lastmod in the sitemap.xml from the last build (read in main)


def lastmod_of(url, changed):
    """A page's date for the sitemap: now if this build changed the page, else the date it had (owner's OK, 21 Nov 2026),
    so a page that did not change does not look new to search engines."""
    return RUN_NOW.astimezone(JST).isoformat(timespec='seconds') if changed or url not in OLD_LASTMOD else OLD_LASTMOD[url]


def kind_of(a):
    k = a.get('kind') or 'news'
    if k == 'news' and (a.get('primary') or PRIMARY_SRC.match(a.get('source') or '')):
        return 'primary'
    return k if k in KIND else 'news'


RUN_NOW = datetime.now(timezone.utc)
if os.environ.get('BUILD_NOW'):  # a fixed "now" for tests: BUILD_NOW=2026-11-21T12:00:00+09:00 python3 build.py (21 Nov 2026)
    RUN_NOW = datetime.fromisoformat(os.environ['BUILD_NOW']).astimezone(timezone.utc)


SITE_PUB, SITE_MOD = {}, {}  # id -> the time this site first put the page out / last changed it (filled in main)


def src_when(a):
    """The original outlet's time, never later than now: ROUTINE.md sets a date-only article to 12:00
    outlet time, which is 21:00 in Japan for a British outlet, so the top page, RSS, sitemap and JSON-LD
    showed a time still to come (found by the owner's outside review, 20 Nov 2026)."""
    try:
        return min(datetime.fromisoformat(a['published'].replace('Z', '+00:00')), RUN_NOW)
    except Exception:
        return datetime(2000, 1, 1, tzinfo=timezone.utc)


def _iso(s):
    try:
        return datetime.fromisoformat(s.replace('Z', '+00:00'))
    except Exception:
        return None


def src_fixed(a):
    """The outlet's own time, or None while it is still to come (a date-only article set to 12:00 outlet time),
    so nothing built from it moves from one build to the next (20 Nov 2026)."""
    d = _iso(a.get('published') or '')
    return d if d and d <= RUN_NOW else None


def when(a):
    """When this site put the article out (sitePublished in news/archive.json). It is set once and never moves:
    articles already here keep their outlet time, a new one gets the time the build first saw it
    (outside review, owner's OK, 20 Nov 2026). Before that is known, the outlet time."""
    sp = a.get('sitePublished') or SITE_PUB.get(a.get('id'))
    return (sp and _iso(sp)) or src_when(a)


def mod_when(a):
    """When this site last changed the article (siteModified), else when it was put out."""
    sm = a.get('siteModified') or SITE_MOD.get(a.get('id'))
    return (sm and _iso(sm)) or when(a)


def jst_text(d):
    d = d.astimezone(JST)
    wd = '月火水木金土日'[d.weekday()]
    return f'{d.year}年{d.month}月{d.day}日({wd}) {d.hour:02d}:{d.minute:02d}'


def shared_css():
    """Flag colours and the logo, taken from the top page (index.html and its own assets/home.css, assets/home.js) so both stay in step."""
    src = ''.join(open(os.path.join(ROOT, f), encoding='utf-8').read() for f in ('index.html', 'assets/home.css', 'assets/home.js')
                  if os.path.exists(os.path.join(ROOT, f)))
    m = re.search(r'\n(\[data-c="jp"\]\{.*?\n:root\[data-theme="dark"\] \.srcbadge::before\{[^\n]*\})', src, re.S)
    flags = m.group(1) if m else ''
    fm = re.search(r'var FLAG = (\{.*?\});', src, re.S)
    flag_map = {}
    if fm:
        for k, v in re.findall(r"'([^']+)':'([a-z]{2})'", fm.group(1)):
            flag_map[k] = v
    lm = re.search(r'<a class="brand"[^>]*>\s*(<svg.*?</svg>)', src, re.S)
    logo = lm.group(1) if lm else ''
    return flags, flag_map, logo


CSS = '''
/* その後の結論 on news written before a STORYLINE was decided (owner's OK, 21 Nov 2026) */
.stup{margin:14px 0;padding:12px 14px;border:1px solid var(--line);border-left:4px solid var(--ink);border-radius:10px;background:var(--paper)}
.stup small{display:block;font-size:11px;font-weight:800;letter-spacing:.08em;color:var(--muted)}
.stup p{margin:4px 0 0;font-weight:700;line-height:1.7}.stup p.stup-n{font-weight:400;font-size:12px;color:var(--muted)}
.stup a{display:inline-block;margin-top:6px;font-size:13px;font-weight:700}
/* phone: bottom tab bar (owner's choice A, 11 Oct 2026) */
.bt{display:none}
@media (max-width:520px){
.bt{display:grid;position:fixed;left:0;right:0;bottom:0;z-index:60;grid-template-columns:repeat(5,1fr);background:var(--paper);border-top:1px solid var(--line);padding:5px 4px calc(5px + env(safe-area-inset-bottom));box-shadow:0 -4px 16px rgba(0,0,0,.06)}
.bt a,.bt button{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;min-height:48px;font:inherit;font-size:11px;font-weight:700;line-height:1.2;color:var(--muted);background:none;border:0;text-decoration:none;cursor:pointer;padding:2px 0;-webkit-tap-highlight-color:transparent}
.bt svg{width:23px;height:23px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.bt .on{color:var(--ink)}
.bt .on svg{stroke-width:2.3}
body{padding-bottom:calc(66px + env(safe-area-inset-bottom))}
}
:root{--paper:#F3EFE6;--surface:#FBF9F4;--line:#DDD5C5;--ink:#1F2420;--ink-2:#3A3E37;--muted:#5B5F57;--moss:#1F2420;--clay:#9E4E2B;--on-ink:#FBF9F4;
--sans:'IBM Plex Sans JP','Hiragino Sans','Noto Sans JP','Yu Gothic',Meiryo,sans-serif;--logo:'Fraunces',Georgia,'Times New Roman',serif}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--paper:#191C18;--surface:#222620;--line:#353A32;--ink:#ECE7DC;--ink-2:#D3CEC2;--muted:#A5A99C;--moss:#ECE7DC;--clay:#E09A76;--on-ink:#191C18}}
:root[data-theme="dark"]{color-scheme:dark;--paper:#191C18;--surface:#222620;--line:#353A32;--ink:#ECE7DC;--ink-2:#D3CEC2;--muted:#A5A99C;--moss:#ECE7DC;--clay:#E09A76;--on-ink:#191C18}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--sans);font-size:16px;line-height:1.8;-webkit-font-smoothing:antialiased}
a{color:var(--ink);text-underline-offset:3px;text-decoration-thickness:1px}
.wrap{max-width:760px;margin:0 auto;padding:0 20px}
header{border-bottom:1px solid var(--line)}
header .wrap{display:flex;align-items:center;justify-content:space-between;gap:12px;padding-block:14px}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--ink)}
.brand svg{width:38px;height:38px;flex-shrink:0}
.brand b{display:block;font-family:var(--logo);font-weight:600;font-size:22px;line-height:1}
.brand small{display:block;font-size:8.5px;font-weight:700;letter-spacing:.2em;color:var(--muted);margin-top:4px}
.stamp-ring{fill:none;stroke:var(--moss)}.mark-line{fill:none;stroke:var(--ink);stroke-linecap:round;stroke-linejoin:round}.leaf{fill:var(--clay)}
.toplink{font-size:13px;color:var(--muted);white-space:nowrap}
.crumbs{font-size:12.5px;color:var(--muted);margin:22px 0 14px}
.crumbs a{color:var(--muted)}
.meta{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;font-size:13px;color:var(--muted)}
.srcbadge{display:inline-flex;align-items:center;gap:7px;font-weight:700;color:var(--c,var(--ink-2))}
.srcbadge::before{content:"";width:15px;height:10px;border-radius:2px;flex-shrink:0;background:var(--flag,var(--c,var(--moss)));box-shadow:0 0 0 1px rgba(0,0,0,.14)}
.kind{display:inline-flex;align-items:center;padding:0 8px;border-radius:5px;font-size:11.5px;font-weight:700;letter-spacing:.06em;line-height:20px;white-space:nowrap;--k:var(--ink);border:1px solid var(--k);color:var(--k);background:color-mix(in srgb,var(--k) 9%,transparent)}
.kind.primary{--k:#2E6B3A}.kind.news{--k:#4B5261}.kind.tech{--k:#1F5E8A}.kind.rumor{--k:#B0532C}.kind.fan{--k:#7A4A93}.kind.voice{--k:#2F7A72}
.kind.rumor,.kind.fan,.kind.voice{border-style:dashed}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .kind.primary{--k:#7FC48C}:root:not([data-theme="light"]) .kind.news{--k:#B6BCC8}:root:not([data-theme="light"]) .kind.tech{--k:#7DB6E0}:root:not([data-theme="light"]) .kind.rumor{--k:#E8946C}:root:not([data-theme="light"]) .kind.fan{--k:#C39AD9}:root:not([data-theme="light"]) .kind.voice{--k:#7CC9BF}}
h1{font-size:clamp(24px,5.4vw,34px);line-height:1.45;margin:14px 0 10px;font-weight:700;letter-spacing:.01em}
.orig{font-size:13.5px;color:var(--muted);margin:0 0 20px}
.summary{font-size:17px;line-height:1.95;margin:0 0 22px}
.newk{margin:0 0 18px;padding:12px 14px;border:1px solid var(--line);border-left:4px solid var(--ink);border-radius:10px}.newk small{display:block;font-size:12px;font-weight:800;letter-spacing:.06em;color:var(--muted);margin-bottom:4px}.newk p{margin:4px 0 0;font-size:15.5px;line-height:1.8;font-weight:700}.newk b{display:inline-block;font-size:11.5px;font-weight:800;margin-right:8px;padding:1px 8px;border:1px solid var(--line);border-radius:999px;vertical-align:2px}
.warn{font-size:13.5px;border:1px dashed var(--clay);color:var(--ink-2);padding:10px 14px;border-radius:10px;margin:0 0 22px}
.cta{display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:2px 8px;min-height:56px;padding:12px 22px;border-radius:999px;background:var(--ink);color:var(--on-ink);font-weight:700;font-size:16px;text-decoration:none;text-align:center}
.cta:hover{color:var(--on-ink);opacity:.9}
.cta small{font-weight:500;opacity:.8;font-size:12.5px;white-space:nowrap}
.voices{margin:18px 0}.voices h2{font-size:15px;margin:0 0 6px;padding-left:8px;border-left:3px solid #2F7A72}.voices ul{margin:0;padding-left:1.2em}.voices li{margin:6px 0;line-height:1.7}.voices li a{font-size:12px;color:var(--muted);white-space:nowrap}
.credit{font-size:12.5px;color:var(--muted);margin:12px 0 0;text-align:center}
.tags{display:flex;flex-wrap:wrap;gap:8px;margin:26px 0 0}
.tags span,.tags a{font-size:12.5px;border:1px solid var(--line);border-radius:999px;padding:2px 12px;background:var(--surface)}
.tags a{color:var(--ink);text-decoration:none;font-weight:700}.tags a::after{content:" →";color:var(--clay)}
.share{display:flex;flex-wrap:wrap;gap:8px;margin:22px 0 0;align-items:center;font-size:13px;color:var(--muted)}
.share a,.share button{font:inherit;font-size:13px;color:var(--ink);border:1px solid var(--line);background:var(--surface);border-radius:999px;padding:4px 14px;text-decoration:none;cursor:pointer}
section{margin:40px 0 0;padding-top:22px;border-top:1px solid var(--line)}
section h2{font-size:18px;margin:0 0 6px}
section .lead{font-size:14px;color:var(--ink-2);margin:0 0 14px}
ul.list{list-style:none;margin:0;padding:0}
ul.list li{padding:12px 0;border-bottom:1px solid var(--line)}
ul.list li:last-child{border-bottom:0}
ul.list .m{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;font-size:12px;color:var(--muted)}
ul.list .kind{font-size:10px;line-height:16px;padding:0 5px}
ul.list a.t{display:block;font-weight:700;font-size:15.5px;line-height:1.6;margin-top:3px;text-decoration:none}
ul.list a.t:hover{text-decoration:underline}
.day{font-size:13px;font-weight:700;color:var(--muted);margin:26px 0 0;letter-spacing:.06em}
.kw{margin:26px 0 0;border:1px solid var(--line);border-radius:16px;background:var(--surface);padding:14px 16px 12px}
.kw-h{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:2px 10px;margin:0 0 4px;font-size:14px;font-weight:700}
.kw-h small{font-size:12px;font-weight:500;color:var(--muted)}
.kw-t{display:block;padding:10px 0;border-top:1px solid var(--line);color:var(--ink);text-decoration:none}
.kw-t b{font-size:15.5px}
.kw-t small{margin-left:8px;font-size:12px;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:0 8px;white-space:nowrap}
.kw-t span{display:block;font-size:14px;line-height:1.75;color:var(--ink-2);margin-top:2px}
.kw-t:hover b{text-decoration:underline;text-underline-offset:3px}
.kw-ph{margin:8px 0 6px;padding-top:10px;border-top:1px solid var(--line);font-size:12.5px;font-weight:700;color:var(--muted)}
.kw-p{display:flex;flex-wrap:wrap;gap:6px}
.kw-p a{font-size:13.5px;border:1px solid var(--line);border-radius:999px;padding:2px 12px;text-decoration:none;background:var(--paper);color:var(--ink)}
.kw-all{display:inline-block;margin-top:10px;font-size:13px;font-weight:700;color:var(--clay)}
.hubbox{display:block;margin:18px 0 0;padding:12px 14px;border:2px solid var(--ink);border-radius:14px;text-decoration:none;color:var(--ink)}
.hubbox small{display:block;font-size:12px;color:var(--clay);font-weight:700;letter-spacing:.08em}
.hubbox b{display:block;font-size:16px;line-height:1.6;margin-top:2px}
.hubbox span{display:block;font-size:13px;color:var(--muted);margin-top:2px}
footer{margin:56px 0 0;border-top:1px solid var(--line);padding:22px 0 40px;font-size:12px;color:var(--muted)}
footer p{margin:6px 0}
@media (max-width:600px){.summary{font-size:16px}.cta{font-size:15px}}
'''


BT_ICON = {'drv': '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 15a8 8 0 0 1 16-1v3H4z"/><path d="M12 14h8M8 19h8"/></svg>', 'news': '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8M8 13h8M8 17h5"/></svg>', 'data': '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 20V11M12 20V4M19 20v-7"/></svg>', 'col': '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4h8l4 4v12H6z"/><path d="M14 4v4h4M9 13h6M9 16.5h4"/></svg>', 'rule': '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="M16 16l4 4"/></svg>'}


def bottom_tabs(canonical):
    """Phone bottom tab bar on every page (owner's choice A, 11 Oct 2026)."""
    path = canonical.replace(SITE, '')
    if re.match(r'^/gp/[^/]+/(data|quali)/', path):  # a race's data page lights データ (data desk's request, 28 Nov 2026)
        cur = 'data'
    else:
      cur = 'drv' if path.startswith(('/drivers/', '/deep/rules/person-')) else 'rule' if path.startswith('/deep/rules/') else ('news' if path.startswith(('/news/', '/gp/', '/teams/')) or path == '/' else ('col' if path.startswith(('/lens/', '/deep/', '/offgrid/', '/columns/')) else ''))
    items = [('news', '/#news', 'ニュース'), ('data', '/#data', 'データ'), ('col', '/columns/', 'コラム'), ('drv', '/drivers/', 'ドライバー'), ('rule', '/deep/rules/', '用語')]
    return ('<nav class="bt" aria-label="サイト内の移動">' + ''.join(
        f'<a href="{u}"' + (' class="on" aria-current="page"' if k == cur else '') + f' data-track="click/bt/{k}">{BT_ICON[k]}{t}</a>' for k, u, t in items) + '</nav>')


BASE_CSS_V = ''  # version of assets/base.css, set in main() once FLAGS is known (owner's OK, 23 Oct 2026)


# Google「優先ソース」ボタン at the end of news, columns, DEEP and STORY pages (owner, 8 Nov 2026).
# Official code from developers.google.com/search/docs/appearance/preferred-sources; the plain link is the fallback.
# Off until f1gridwalk.github.io appears in google.com/preferences/source (owner, 8 Nov 2026: 「一致する結果はありません」).
PS_ON = False
PS_RE = re.compile(re.escape(SITE) + r'/(news|lens|deep|topics)/(?!rules/)[^/]+/$')
PS_HTML = ('<aside class="ps"><p class="ps-k">GOOGLE</p>'
           '<p class="ps-t">Google のトップニュースで、F1グリッドウォークの記事を見つけやすくするには、「優先ソース」に追加してください。</p>'
           '<div google-add-preferred-source-btn data-lang="ja"></div>'
           '<p class="ps-l"><a href="https://www.google.com/preferences/source?q=f1gridwalk.github.io" target="_blank" rel="noopener" data-track="click/preferred-source">ボタンが出ないときは、こちらから追加 →</a></p>'
           '<script async src="https://news.google.com/swg/js/v1/publisher.js"></script>'
           '<style>.ps{margin:28px 0 8px;padding:16px 18px;border:1px solid var(--line);border-radius:14px;background:var(--surface)}'
           '.ps-k{margin:0;font-size:11px;letter-spacing:.14em;color:var(--muted);font-weight:700}'
           '.ps-t{margin:4px 0 12px;font-size:14px;line-height:1.7}.ps-l{margin:10px 0 0;font-size:12.5px}'
           '.ps-l a{color:var(--muted)}</style></aside>')


RETURN_JS = "<script>\n/* また来た人 (owner's OK, 23 Nov 2026): this browser keeps only the date of its last visit; a later day counts once, by the gap */\n(function(){try{var k='gw_last',t=new Date(),z=function(x){return(x<10?'0':'')+x},d=t.getFullYear()+'-'+z(t.getMonth()+1)+'-'+z(t.getDate()),p=localStorage.getItem(k);\nif(p===d)return;localStorage.setItem(k,d);if(!p||!/^\\d{4}-\\d\\d-\\d\\d$/.test(p))return;\nvar g=Math.round((Date.parse(d)-Date.parse(p))/864e5);if(!(g>0))return;var b=g<=1?'1d':g<=7?'7d':'older',n=0;\n(function c(){if(window.goatcounter&&window.goatcounter.count){try{window.goatcounter.count({path:'return/'+b,title:'また来た人（前回から'+(b==='1d'?'1日':b==='7d'?'2〜7日':'8日以上')+'）',event:true,referrer:`site-event`})}catch(e){}return}if(++n<20)setTimeout(c,500)})();}catch(e){}})();\n</script><script>\n/* 1回の訪問で何本読んだか — dictionary pages count too from 29 Nov 2026 (outside review, owner's OK pending, 27 Nov 2026): this tab keeps only the list of reading pages opened in it (sessionStorage); the 1st, 2nd and 3rd count once each */\n(function(){try{var P=location.pathname;if(!/^\\/news\\/(?!daily\\/)[^/]+|^\\/(lens|topics|reaction|storyline|offgrid)\\/[^/]+|^\\/deep\\/rules\\/[^/]+|^\\/deep\\/(?!rules\\/)[^/]+|^\\/gp\\/[^/]+\\/data\\//.test(P))return;var k='gw_reads',L=JSON.parse(sessionStorage.getItem(k)||'[]');if(L.indexOf(P)>=0)return;L.push(P);sessionStorage.setItem(k,JSON.stringify(L.slice(-30)));var m=L.length;if(m>3)return;var n=0;\n(function c(){if(window.goatcounter&&window.goatcounter.count){try{window.goatcounter.count({path:'read/'+m,title:'1回の訪問で'+m+'本目を読んだ',event:true,referrer:`site-event`})}catch(e){}return}if(++n<20)setTimeout(c,500)})();}catch(e){}})();\n</script>"


def page(title, desc, canonical, body, extra_head='', og_type='article', og_image=None, og_size=(1200, 630)):
    og = og_image or OG_IMAGE
    if PS_ON and PS_RE.match(canonical or '') and not re.search(r'/page\d+/$', canonical):
        body = body + PS_HTML
    return f'''<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
{"" if 'name="robots"' in extra_head else '<meta name="robots" content="max-image-preview:large">\n'}<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(canonical)}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="icon" href="/favicon-32.png" sizes="32x32" type="image/png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="alternate" type="application/rss+xml" title="F1 Grid Walk" href="/feed.xml">
<meta name="apple-mobile-web-app-title" content="Grid Walk">
<meta name="application-name" content="Grid Walk">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="F1 Grid Walk">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(canonical)}">
<meta property="og:locale" content="ja_JP">
<meta property="og:image" content="{og}">
<meta property="og:image:width" content="{og_size[0] if og_image else 1200}">
<meta property="og:image:height" content="{og_size[1] if og_image else 630}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{og}">
{extra_head}<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+JP:wght@400;500;700&family=Fraunces:opsz,wght@9..144,600&display=swap">
<link rel="stylesheet" href="/assets/base.css?v={BASE_CSS_V}">
</head>
<body>
<header><div class="wrap">
  <a class="brand" href="/" aria-label="F1 Grid Walk トップへ">{LOGO}<span><b>Grid Walk</b><small>WORLD F1 DESK</small></span></a>
  <a class="toplink" href="/">最新ニュースを見る →</a>
</div></header>
<main class="wrap">
{body}
</main>
<footer><div class="wrap">
  <p><a href="/">F1 Grid Walk</a> — 世界のF1ニュースを、日本語で。　<a href="/feed.xml">RSS</a>　<a href="/about/">運営者情報・編集方針</a></p>
  <p>記事の著作権は各媒体に帰属します。当サイトは見出しの翻訳と独自の短い要約、原文へのリンクを掲載しています。F1 Grid Walk は非公式のファンサイトで、Formula 1 および FIA とは関係ありません。</p>
</div></footer>
{bottom_tabs(canonical)}
<script data-goatcounter="https://gridwalk.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
{RETURN_JS}
<script>
document.addEventListener('click',function(ev){{
  var a=ev.target.closest&&ev.target.closest('[data-track]'); if(!a) return;
  try{{ if(window.goatcounter&&window.goatcounter.count) window.goatcounter.count({{path:a.getAttribute('data-track'),title:a.getAttribute('data-title')||'',event:true,referrer:`site-event`}}); }}catch(e){{}}
}});
var cp=document.getElementById('copy'),cu=(document.querySelector('link[rel=canonical]')||{{}}).href||location.href;
if(cp) cp.addEventListener('click',function(){{
  var done=function(){{cp.textContent='コピーしました';setTimeout(function(){{cp.textContent='リンクをコピー';}},1400);}};
  try{{navigator.clipboard.writeText(cu).then(done,function(){{window.prompt('このURLをコピーしてください',cu);}});}}catch(e){{window.prompt('このURLをコピーしてください',cu);}}
}});
</script>
</body>
</html>
'''


def item_li(a, flag_of):
    k = kind_of(a)
    return (f'<li><div class="m"><span class="kind {k}">{KIND[k]}</span>'
            f'<span class="srcbadge" data-c="{flag_of(a)}">{e(a["source"])}</span>'
            f'<time datetime="{when(a).isoformat(timespec="seconds")}">{e(jst_text(when(a)))}</time></div>'
            f'<a class="t" href="/news/{e(a["id"])}/">{e(a["title"])}</a></li>')


LANG_CODE = lambda k: (k or '').upper()


def short_jst(a):
    d = when(a).astimezone(JST)
    return f'{d.month}/{d.day} {d.hour:02d}:{d.minute:02d}'


def ext(url, text, cls=None):
    c = f' class="{cls}"' if cls else ''
    return f'<a{c} href="{e(url)}" target="_blank" rel="noopener noreferrer">{text}</a>'


def art(a, text, cls=None):
    """Link an article title to our own summary page (the original is linked from there)."""
    c = f' class="{cls}"' if cls else ''
    return f'<a{c} href="/news/{e(a["id"])}/">{text}</a>'


def static_card(a, flag_of):
    k = kind_of(a)
    return (f'<article class="card" data-c="{flag_of(a)}"><div class="card-meta">'
            f'<span class="kind {k}" title="{e(KIND_TIP[k])}">{KIND[k]}</span>'
            f'<span class="srcbadge" data-c="{flag_of(a)}">{e(a["source"])}</span>'
            f'<span class="rg">{e(a.get("region", ""))}</span>'
            f'<time datetime="{when(a).isoformat(timespec="seconds")}">{short_jst(a)}</time></div>'
            f'<h3>{art(a, e(a["title"]))}</h3><p>{e(a.get("summary", ""))}</p>'
            f'<div class="card-foot"><span class="cat">{e(a.get("cat") or "ニュース")}</span>{ext(a["url"], "原文へ ↗")}</div></article>')


def prerender_index(data, flag_of, flag_map_ref=None):
    """Write this week's story, the latest news and the latest tech pieces straight into index.html,
    so the top page can be read without JavaScript. The script replaces these blocks when it runs."""
    flag_map_ref = flag_map_ref or {}
    arts = [src_canon(a) for a in data.get('articles', []) if ID_OK.match(a.get('id', ''))]
    topics = data.get('topics') or {}
    now = RUN_NOW
    groups = {}
    for a in arts:
        if a.get('topic') and (now - when(a)).days < 7:
            groups.setdefault(a['topic'], []).append(a)
    best = None
    for key, items in groups.items():
        n = len({x['source'] for x in items})
        newest = max(when(x) for x in items)
        if n >= 2 and (best is None or n > best[1] or (n == best[1] and newest > best[2])):
            best = (key, n, newest, items)
    hero = []
    top_hub = latest_hub()
    if top_hub:  # 読み解き (formerly 話題のまとめ) replaces 今週の注目 at the top (owner's decision, 12 Oct 2026)
        H = top_hub
        by_id = {x['id']: x for x in arts}
        circ = next((by_id[o['id']].get('circuit') for o in H.get('outlets', []) if by_id.get(o['id'], {}).get('circuit')), '')
        S = H.get('story') or {}
        n_chars = sum(len(x[1]) for x in S.get('body', []) if x[0] == 'p')
        go_sub = f'約{round(n_chars / 100) * 100:,}字 · 約{max(1, round(n_chars / 500))}分で読めます' if n_chars else '共通点・違い・まだ分からないこと'
        hero.append(f'<div class="hubtop" id="hub-top" data-circuit="{e(circ or "")}">'
                    f'<div class="chips"><span class="chip-feature">STORY</span><span class="chip-cat">{e(H.get("gp", ""))} · F1 Grid Walk の独自記事</span></div>'
                    f'<h2 id="hero-title" class="hero-h"><a href="/topics/{e(H["slug"])}/" data-track="click/top/hub">{e(H["title"])}</a></h2>'
                    + (f'<p class="hubtop-sub">{e(H["sub"])}</p>' if H.get('sub') and not S else '')
                    + (f'<p class="hubtop-ans"><b>読み比べて分かったこと</b>{e(H["answer"])}</p>' if H.get('answer') and not S else '')  # the story is the read (owner, 12 Oct 2026)
                    + (f'<p class="hubtop-hook">{e(S["hook"])}</p>' if S.get('hook') else '')  # the story's first line, instead of a word count (owner, 12 Oct 2026)
                    + f'<a class="hubtop-go" href="/topics/{e(H["slug"])}/" data-track="click/top/hub-go"><span>STORY を読む</span><b aria-hidden="true">→</b></a>'
                    + (f'<a class="hubtop-all" href="/topics/" data-track="click/top/hub-all">これまでの STORY（{len(HUBS)}本） →</a>' if len(HUBS) > 1 else '')
                    + '</div>')
    elif best:
        key, n, _, items = best
        info = topics.get(key, {})
        lens = info.get('lens') if isinstance(info.get('lens'), dict) and info['lens'].get('groups') else None
        by_id = {x['id']: x for x in arts}
        lead = next((x for x in items if x.get('featured')), items[0])
        nt = sorted([x for x in items if x.get('kind', 'news') in ('news', 'tech')], key=when)
        pick = next((x for x in items if x.get('featured')), nt[0] if nt else lead)
        media = [x for x in items if x.get('kind') not in ('fan', 'voice')]
        n_media = len({x['source'] for x in media}) or n
        hero.append(f'<div class="chips"><span class="chip-feature">今週の注目</span><span class="chip-cat">世界の{n_media}媒体が報道</span></div>')
        hero.append('<div class="tw-sec" id="tw-facts">'
                    f'<h2 id="hero-title" class="hero-h">{art(pick, e(info.get("title") or pick["title"]))}</h2>'
                    '</div>')
        li = []
        for x in sorted(media, key=when, reverse=True)[:3]:
            k = kind_of(x)
            lz = x.get('lens') or {}
            top = (f'<div class="tl-top"><span class="srcbadge" data-c="{flag_of(x)}">{e(x["source"])}</span>'
                   + (f'<span class="dot rgn">{e(x["region"])}</span>' if x.get('region') else '')
                   + f'<span class="dot">{e(LANG.get(x.get("lang"), LANG_CODE(x.get("lang"))))}</span>'
                   + (f'<span class="dot">{e(lz["type"])}</span>' if lz.get('type') else '') + '</div>')
            angle = ''
            if lz.get('lead') or lz.get('focus'):
                angle = '<div class="tl-angle"><b>主要焦点</b>' + e('／'.join(v for v in (lz.get('lead'), lz.get('focus')) if v)) + '</div>'
            prov = (f'<div class="tl-prov">掲載：<b>{e(x["source"])}</b>　記事提供：<b>{e(x["provider"])}</b></div>' if x.get('provider') else '')
            li.append(f'<li data-c="{flag_of(x)}">' + top
                      + art(x, f'<span class="kind {k}" style="margin-right:6px">{KIND[k]}</span>' + e(x['title']), 'tl-title')
                      + angle + prov + '</li>')
        arts_block = (f'<section class="tw-sec" id="tw-articles"><h2 class="tw-h">世界の記事<small>{n_media}媒体 · {len(media)}本</small></h2>'
                      '<ul class="trend-list tw-list">' + ''.join(li) + '</ul></section>')
        if lens and lens.get('guide'):  # 世界の見方 = only the 総評 guide (owner's decision, 3 Oct 2026)
            cols = []
            for gi, g in enumerate(lens['groups']):
                scope = g.get('scope', 'others')
                fc = flag_map_ref.get(g.get('region') or '', 'xx') if scope in ('country', 'outlet') else 'xx'
                flag = (f'<span class="lens-flag" data-c="{fc}"></span>' if scope in ('country', 'outlet') else '<span class="lens-flag icon"></span>')
                g_arts = [by_id[i] for i in g.get('ids') or [] if i in by_id]
                n_src = len({x['source'] for x in g_arts})
                small = (e(g.get('region')) if scope == 'outlet' and g.get('region') else
                         e(g.get('provider', '')) + '配信' if scope == 'wire' and g.get('provider') else
                         f'{n_src}媒体' if n_src > 1 else '')
                pts = ''.join(f'<li>{e(p)}</li>' for p in (g.get('points') or [])[:3])
                links = ''.join(f'<li data-c="{flag_of(x)}"><span class="srcbadge" data-c="{flag_of(x)}">{e(x["source"])}</span>{art(x, e(x["title"]))}</li>' for x in g_arts)
                cols.append(f'<article class="lens-col" data-c="{fc}"><div class="lens-who">{flag}{e(g.get("label", ""))}'
                            + (f'<small>{small}</small>' if small else '') + '</div>'
                            f'<p class="lens-focus"><small>焦点</small>{e(g.get("focus", ""))}</p>'
                            + (f'<ul class="lens-pts">{pts}</ul>' if pts else '')
                            + (f'<details class="lens-src"><summary>記事を見る</summary><ul>{links}</ul></details>' if links else '')
                            + '</article>')
            hero.append('<section class="tw-sec lens" id="tw-lens"><h2 class="tw-h tw-h-lens"><span class="tw-dot"></span>総評：読みたいことで選ぶ</h2>'
                        '</section>')
    else:
        a = next((x for x in arts if x.get('featured')), arts[0] if arts else None)
        if a:
            hero.append('<div class="chips"><span class="chip-feature">今日の一本</span></div>')
            hero.append(f'<h2 id="hero-title" class="hero-h">{art(a, e(a["title"]))}</h2><p class="hero-sum">{e(a.get("summary", ""))}</p>')
    news = sorted([a for a in arts if a.get('kind', 'news') == 'news'], key=when, reverse=True)[:30]  # 10 → 30 in the HTML Google reads first (owner's OK, 20 Nov 2026)
    tech = sorted([a for a in arts if a.get('kind') == 'tech'], key=when, reverse=True)[:3]
    feed = ('<div class="grid">' + ''.join(static_card(a, flag_of) for a in news) + '</div>'
            '<p class="pre-more"><a href="/news/">すべてのニュースの一覧 →</a>　'
            + (f'<a href="/news/daily/{when(news[0]).astimezone(JST).date().isoformat()}/" data-track="click/top/digest">今日のまとめ</a>　' if news else '') + '<a href="/gp/" data-track="click/top/gp">GPごと</a>　<a href="/teams/" data-track="click/top/teams">チームごと</a></p>') if news else ''
    techh = ('<div class="grid kgrid">' + ''.join(static_card(a, flag_of) for a in tech) + '</div>') if tech else ''

    p = os.path.join(ROOT, 'index.html')
    src = open(p, encoding='utf-8').read()
    out = src
    # the page script shows this site's times too, not the outlets' (owner's OK, 20 Nov 2026)
    st = {a['id']: SITE_PUB[a['id']] for a in arts if a['id'] in SITE_PUB}
    sth = ('<script type="application/json" id="sitetimes">' + json.dumps(st, separators=(',', ':')).replace('</', '<\\/') + '</script>') if st else ''
    # topic -> its 海外メディアの反応 page and STORYLINE, for the top page's one-topic-one-card (27 Nov 2026)
    sl_of = {k: L['slug'] for L in STORYLINES for k in L.get('topics', [])}
    tmeta = {}
    for a in sorted(arts, key=when, reverse=True)[:150]:
        k = a.get('topic')
        if not k or k in tmeta:
            continue
        m = {}
        if k in REACT:
            m['r'] = 1
        if k in sl_of:
            m['s'] = sl_of[k]
        if m:
            tmeta[k] = m
    sth += '<script type="application/json" id="topicmeta">' + json.dumps(tmeta, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/') + '</script>'
    sth += '<script type="application/json" id="srcnames">' + json.dumps(SOURCE_NAMES, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/') + '</script>'  # one outlet, one name (21 Nov 2026)
    for name, block in (('hero', '\n'.join(hero)), ('feed', feed), ('tech', techh), ('sitetimes', sth), ('reactions', wk_card() + gd_top() + react_top()), ('gpdata', gd_box())):
        if not block and name != 'reactions':  # an empty 「いま各国が報じている話題」 is cleared, not left stale
            continue
        pat = re.compile(r'(<!--pre:' + name + r'-->).*?(<!--/pre:' + name + r'-->)', re.S)
        if not pat.search(out):
            print(f'build: marker pre:{name} not found in index.html, skipped')
            continue
        out = pat.sub(lambda m: m.group(1) + block + m.group(2), out, count=1)
    if out != src:
        with open(p, 'w', encoding='utf-8') as f:
            f.write(out)


# ---------------------------------------------------------------------------
# WORLD GRID: one long-form page per race, from lens/<slug>.json
# ---------------------------------------------------------------------------
LENS_CSS = '''
.ans-box{display:block;margin:6px 0 26px;padding:12px 14px;border:2px solid var(--ink);border-radius:14px;background:var(--surface);color:var(--ink);text-decoration:none}
.ans-box small{display:block;font-size:12px;font-weight:700;color:var(--clay);letter-spacing:.06em}
.ans-box b{display:block;font-size:16px;line-height:1.6;margin-top:2px}
.ans-box span{display:block;font-size:14px;line-height:1.7;color:var(--ink-2);margin-top:2px}
.ctag{display:inline-block;font-weight:800;font-size:11px;line-height:1;letter-spacing:.1em;padding:5px 10px;border-radius:999px;margin:0 0 7px;vertical-align:middle;white-space:nowrap}
.ctag-world{background:#E8946C;color:#1F2420}.ctag-deep{background:#8E2F3B;color:#FFFFFF}.ctag-off{background:#2F6B66;color:#FFFFFF}
.ctag-no{display:inline-block;margin:0 0 7px 8px;font-size:12px;font-weight:700;color:var(--muted);letter-spacing:.06em;vertical-align:middle}

.gw-next{margin:30px 0 8px;padding:20px 18px 18px;border-radius:16px;background:var(--surface);border:1px solid var(--line);border-top:4px solid var(--clay)}
.gw-k{margin:0;font:700 12px/1 system-ui;letter-spacing:.2em;color:var(--clay);text-transform:uppercase}
.gw-next h2{margin:8px 0 6px;font-size:21px;line-height:1.4}
.gw-lead{margin:0 0 10px;font-size:14px;color:var(--muted)}
.gw-next ul{list-style:none;margin:0 0 16px;padding:0}
.gw-next li{padding:9px 0;border-top:1px solid var(--line)}
.gw-next li a{display:block;color:var(--ink);text-decoration:none;font-weight:600;font-size:15px;line-height:1.5}
.gw-next li small{color:var(--muted);font-size:12px}
.gw-btn{display:block;text-align:center;background:var(--ink);color:var(--on-ink);text-decoration:none;font-weight:700;font-size:16px;padding:14px 12px;border-radius:12px}
.gw-sub{display:block;text-align:center;margin-top:10px;font-size:14px;color:var(--clay);font-weight:600}
.more-cols{margin:30px 0 8px;padding:20px 18px 18px;border-radius:16px;background:var(--surface);border:1px solid var(--line);border-top:4px solid #E8946C}
.mc-k{margin:0;font:800 12px/1 system-ui;letter-spacing:.2em;color:#C46A3E}
.more-cols h2{margin:8px 0 10px;font-size:22px;line-height:1.4}
.more-cols ul{list-style:none;margin:0 0 16px;padding:0}
.more-cols li{border-top:1px solid var(--line)}
.more-cols li a{display:block;padding:12px 0;color:var(--ink);text-decoration:none}
.more-cols li b{display:block;font-family:'Noto Serif JP','Noto Serif CJK JP','Hiragino Mincho ProN','Yu Mincho',serif;font-weight:900;font-size:17px;line-height:1.5}
.more-cols li a:hover b{text-decoration:underline;text-underline-offset:3px}
.more-cols li small{display:block;margin-top:3px;color:var(--muted);font-size:12px}
.mc-btn{display:block;text-align:center;background:#E8946C;color:#1F2420;text-decoration:none;font-weight:800;font-size:16px;padding:14px 12px;border-radius:12px}
.mc-sub{display:block;text-align:center;margin-top:12px;font-size:13.5px;color:var(--muted);font-weight:600}
.lens-hero{margin:18px 0 0;background:#1F2420;color:#F3EFE6;border-radius:22px;padding:24px 20px 26px;position:relative;overflow:hidden}
.lens-hero::after{content:attr(data-big);position:absolute;right:-10px;bottom:-34px;font-family:Georgia,serif;font-size:128px;font-weight:700;color:rgba(255,255,255,.05);letter-spacing:-4px;pointer-events:none}
.lens-ey{font-size:11px;font-weight:800;letter-spacing:.26em;color:#E8946C}
.lens-hero h1{font-weight:900;font-size:clamp(24px,6.4vw,32px);line-height:1.45;margin:10px 0 12px;letter-spacing:.01em}
.lens-hero h1 em{font-style:normal;color:#E8946C}
.lens-hero .dek{margin:0 0 16px;font-size:14.5px;color:#D3CEC2}
.lens-hero .date{font-size:12px;color:#A5A99C;margin:0 0 14px}
.lens-stats{display:flex;gap:8px;flex-wrap:wrap;position:relative;z-index:1}
.lens-stats div{border:1px solid rgba(255,255,255,.2);border-radius:12px;padding:7px 12px;font-size:12px;color:#D3CEC2;line-height:1.35}
.lens-stats b{display:block;font-size:21px;color:#fff;font-family:Georgia,serif}
.lens-sec{margin:34px 0 0}
.lens-sh{display:flex;align-items:center;gap:10px;margin-bottom:4px}
.lens-sh .no{width:30px;height:30px;flex-shrink:0;border-radius:50%;background:#B0532C;color:#fff;font-weight:800;font-size:13px;display:flex;align-items:center;justify-content:center}
.lens-sh h2{margin:0;font-size:20px;font-weight:900;line-height:1.4}
.lens-lead{font-size:14px;color:var(--muted);margin:2px 0 16px}
.uc{background:var(--surface);border:1px solid var(--line);border-radius:20px;padding:16px 18px 12px;margin-bottom:14px}
.ucn{font-family:Georgia,serif;font-size:13px;font-weight:700;color:#B0532C;letter-spacing:.1em;margin-bottom:6px}
.ucm{display:flex;align-items:center;gap:10px;margin-bottom:8px}
.ucm b{display:block;font-size:14px;line-height:1.25}.ucm small{font-size:11.5px;color:var(--muted)}
.bigflag{width:34px;height:23px;border-radius:4px;background:var(--flag,#999);box-shadow:0 0 0 1px rgba(0,0,0,.15);flex-shrink:0}
.ucm .kind{margin-left:auto}
.uc h3{font-size:19px;line-height:1.5;margin:0 0 8px;font-weight:900}
.uc p{font-size:15px;color:var(--ink-2);margin:0 0 12px;line-height:1.85}
.ucf{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;border-top:1px dashed var(--line);padding-top:10px}
.stamp{font-size:11px;font-weight:800;letter-spacing:.05em;color:#B0532C;border:2px solid #B0532C;border-radius:6px;padding:1px 8px;transform:rotate(-2deg);display:inline-block;background:color-mix(in srgb,#B0532C 8%,transparent)}
.ucf a{font-size:13.5px;font-weight:700}
.ucf .also{flex-basis:100%;font-size:12px;color:var(--muted)}
.lens-note{font-size:12.5px;color:var(--muted);background:color-mix(in srgb,var(--line) 45%,transparent);border-radius:12px;padding:10px 13px;margin:4px 0 0}
.quiz{background:#1F2420;color:#F3EFE6;border-radius:24px;padding:20px 16px 18px}
.qk{font-size:11px;font-weight:800;letter-spacing:.3em;color:#E8946C}
.quiz h3{font-weight:900;font-size:clamp(21px,5.6vw,26px);line-height:1.5;margin:6px 0 6px}
.quiz .qd{font-size:14px;color:#D3CEC2;margin:0 0 14px}
.ev{display:flex;gap:12px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);border-radius:16px;padding:12px;margin-bottom:9px}
.evl{flex-shrink:0;min-width:34px;height:34px;padding:0 6px;border-radius:17px;background:#F3EFE6;color:#1F2420;font-weight:800;font-size:12px;display:flex;align-items:center;justify-content:center}
.ev h4{margin:0 0 4px;font-size:15.5px;line-height:1.55}
.ev p{margin:0 0 6px;font-size:13.5px;color:#C9C4B8;line-height:1.7}
.evs{display:flex;flex-wrap:wrap;gap:4px 12px}
.evs a{display:inline-flex;align-items:center;gap:5px;font-size:12px;font-weight:700;color:#ECE7DC;text-decoration:none}
.evs a::before{content:"";width:14px;height:9px;border-radius:2px;background:var(--flag,#999)}
.evs a:hover{text-decoration:underline}
.vote-q{margin:16px 0 8px;font-size:14px;font-weight:700;text-align:center}
.vote{display:grid;gap:8px}
.vote button{font:inherit;font-size:15px;font-weight:700;line-height:1.5;text-align:left;border:0;border-radius:14px;background:#B0532C;color:#fff;padding:12px 14px;cursor:pointer;display:flex;gap:10px;align-items:flex-start}
.vote button b{font-family:Georgia,serif;font-size:18px;line-height:1.3}
.vote button[aria-pressed="true"]{background:#F3EFE6;color:#1F2420;box-shadow:0 0 0 3px #E8946C inset}
.vote button:disabled{cursor:default}
.vote button:disabled:not([aria-pressed="true"]){opacity:.45}
.vh{text-align:center;font-size:12.5px;color:#C9C4B8;margin-top:8px}
.answer{margin-top:16px;background:var(--surface);border:2px solid var(--ink);border-radius:20px;padding:16px 16px 12px}
.js .answer{display:none}
.js .answer.open{display:block}
.answer h4{margin:0 0 8px;font-size:16px}
.answer h4 .tg{font-size:10.5px;font-weight:700;border:1px solid #86650F;color:#86650F;border-radius:5px;padding:0 6px;margin-left:6px;vertical-align:2px}
.answer ol{margin:0 0 10px;padding-left:1.3em;font-size:15px;line-height:1.85}
.answer ol li{margin-bottom:6px}
.answer .caveat{font-size:12.5px;color:var(--muted);border-top:1px dashed var(--line);padding-top:8px;margin:0}
.sdesk h2{font-size:15px;letter-spacing:.24em;margin:0 0 4px}
.sdesk .lens-lead{margin-bottom:8px}
.sdesk ul{list-style:none;margin:0;padding:0}
.sdesk li{display:flex;flex-wrap:wrap;align-items:center;gap:3px 10px;padding:10px 0;border-bottom:1px solid var(--line);font-size:12px;color:var(--muted)}
.sdesk li a.t{flex-basis:100%;font-size:14.5px;font-weight:700;color:var(--ink);text-decoration:none;line-height:1.55}
.sdesk li a.t:hover{text-decoration:underline}
.sdesk li a.sum{margin-left:auto;font-size:12px;color:var(--muted)}
.col-body{margin:26px 0 0;font-size:16.5px;line-height:1.95;color:var(--ink)}
.col-body h2{font-size:21px;font-weight:900;line-height:1.5;margin:34px 0 10px;padding-left:12px;border-left:4px solid #B0532C}
.col-body p{margin:0 0 16px}
.col-body blockquote{margin:0 0 16px;padding:10px 16px;border-left:3px solid var(--line);background:color-mix(in srgb,var(--line) 30%,transparent);border-radius:0 12px 12px 0;color:var(--ink-2)}
.col-body blockquote p{margin:0}
.col-body .ask{font-weight:800;font-size:17.5px;margin-top:22px}
.lens-list{list-style:none;margin:0;padding:0}
.lens-list li{padding:14px 0;border-bottom:1px solid var(--line)}
.lens-list a{display:block;font-size:17px;font-weight:800;text-decoration:none}
.lens-list small{display:block;color:var(--muted);font-size:12.5px}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .lens-hero,:root:not([data-theme="light"]) .quiz{background:#0F110E;border:1px solid #353A32}}
'''

LENS_JS = '''<script>
document.documentElement.classList.add('js');
(function(){
  var q=document.getElementById('quiz'); if(!q) return;
  var slug=q.getAttribute('data-slug'), ans=document.getElementById('answer'), bs=q.querySelectorAll('.vote button');
  function pick(id, count){
    [].forEach.call(bs,function(b){ b.disabled=true; b.setAttribute('aria-pressed', String(b.getAttribute('data-c')===id)); });
    ans.classList.add('open'); var h=document.getElementById('vote-hint'); if(h) h.textContent='あなたの判定：'+id+'　↓ 証拠が示すこと';
    if(count){ try{ if(window.goatcounter&&window.goatcounter.count) window.goatcounter.count({path:'lens/'+slug+'/vote/'+id,title:'LENS投票 '+slug+' '+id,event:true,referrer:`site-event`}); }catch(e){}
      try{ localStorage.setItem('lens-vote-'+slug,id); }catch(e){} }
  }
  [].forEach.call(bs,function(b){ b.addEventListener('click',function(){ pick(b.getAttribute('data-c'), true); ans.scrollIntoView({behavior:'smooth',block:'start'}); }); });
  try{ var v=localStorage.getItem('lens-vote-'+slug); if(v) pick(v,false); }catch(e){}
})();
</script>'''


def lens_src_link(s, flag_map, region_of, cls=''):
    cc = flag_map.get(s.get('region') or region_of.get(s.get('source'), ''), 'xx')
    c = f' class="{cls}"' if cls else ''
    return (f'<a{c} data-c="{cc}" href="{e(s["url"])}" target="_blank" rel="noopener" '
            f'data-track="click/lens/{e(s.get("source",""))}">{e(s["source"])}</a>')


def lens_issue_blocks(L, slug, flag_map, region_of):
    B = []
    U = L['unreported']
    B.append('<section class="lens-sec"><div class="lens-sh"><span class="no">1</span><h2>日本では見当たらなかった話</h2></div>'
             f'<p class="lens-lead">{e(U.get("lead", "海外の記事にだけ書かれていた話です。"))}</p>')
    for i, it in enumerate(U['items'], 1):
        cc = flag_map.get(it.get('region', ''), 'xx')
        k = it.get('kind', 'news')
        also = ''
        if it.get('also'):
            also = '<span class="also">同じ話を伝えた媒体：' + '、'.join(lens_src_link(x, flag_map, region_of) for x in it['also']) + '</span>'
        B.append(f'<article class="uc">'
                 f'<div class="ucm"><span class="bigflag" data-c="{cc}"></span><div><b>{e(it["source"])}</b><small>{e(it.get("region", ""))} · {e(LANG.get(it.get("lang"), ""))}</small></div>'
                 f'<span class="kind {k}" title="{e(KIND_TIP.get(k, ""))}">{KIND.get(k, "報道")}</span></div>'
                 f'<h3>{e(it["headline"])}</h3><p>{e(it["body"])}</p>'
                 f'<div class="ucf">'
                 f'<a href="{e(it["url"])}" target="_blank" rel="noopener" data-track="click/lens/{e(slug)}/{i}">原文を読む（{e(it["source"])}）↗</a>{also}</div></article>')
    B.append(f'<p class="lens-note">{e(U["note"])}</p></section>')

    M = L['mystery']
    ev = ''
    for x in M['evidence']:
        links = ''.join(lens_src_link(s, flag_map, region_of) for s in x['sources'])
        ev += f'<div class="ev"><div class="evl">{e(x["label"])}</div><div><h4>{e(x["head"])}</h4><p>{e(x["body"])}</p><div class="evs">{links}</div></div></div>'
    ch = ''.join(f'<button type="button" data-c="{e(c["id"])}" aria-pressed="false"><b>{e(c["id"])}</b><span>{e(c["text"])}</span></button>' for c in M['choices'])
    A = M['answer']
    B.append('<section class="lens-sec"><div class="lens-sh"><span class="no">2</span><h2>' + e(M['title']) + '</h2></div>'
             f'<p class="lens-lead">{e(M["lead"])}</p>'
             f'<div class="quiz" id="quiz" data-slug="{e(slug)}"><div class="qk">WHO\'S RIGHT?</div><h3>{M["questionHtml"]}</h3><p class="qd">{e(M["setup"])}</p>'
             f'{ev}<p class="vote-q">あなたの判定は？</p><div class="vote">{ch}</div><p class="vh" id="vote-hint">選ぶと、証拠が示すことが表示されます</p></div>'
             f'<div class="answer" id="answer"><h4>{e(A["title"])}<span class="tg">分析</span></h4><ol>'
             + ''.join(f'<li>{e(p)}</li>' for p in A['points']) + f'</ol><p class="caveat">{e(A["caveat"])}</p></div></section>')

    return B


def site_entrance(arch, slug):
    """Entrance to the rest of the site right after a column's body (owner's OK, 1 Oct 2026)."""
    xs = sorted((a for a in arch['articles'].values() if a.get('kind') not in ('fan', 'voice')),
                key=lambda a: a.get('published', ''), reverse=True)[:3]
    li = ''.join(f'<li><a href="/news/{e(a["id"])}/" data-track="click/lens/{e(slug)}/entrance-news">{e(a["title"])}</a>'
                 f'<small>{e(a["source"])}</small></li>' for a in xs)
    return ('<section class="gw-next"><p class="gw-k">F1 Grid Walk</p>'
            '<h2>世界のF1ニュースを、毎日日本語で</h2>'
            '<p class="gw-lead">海外の記事の要約を、毎日載せています。いま届いているニュース：</p>'
            f'<ul>{li}</ul>'
            f'<a class="gw-btn" href="/" data-track="click/lens/{e(slug)}/entrance-top">今日のF1ニュースを見る →</a>'
            f'<a class="gw-sub" href="/lens/" data-track="click/lens/{e(slug)}/entrance-lens">ほかのコラムを読む</a></section>')



COL_TAG = {'world': 'WORLD GRID', 'deep': 'DEEP GRID', 'off': 'OFF GRID'}


def ctag(kind, no=''):
    """Coloured corner tag for column lists (owner's request, 6 Oct 2026): WORLD GRID orange, DEEP GRID burgundy, OFF GRID teal."""
    return f'<span class="ctag ctag-{kind}">{COL_TAG[kind]}</span>' + (f'<span class="ctag-no">{e(no)}</span>' if no else '')


def lens_kind(L):
    return 'off' if L.get('series') == 'offgrid' else 'world'


ALL_COLS = []  # every published column of the three corners, newest first (filled in build_lenses)


def collect_columns(all_lens):
    """WORLD GRID + OFF GRID (lens JSON) and DEEP GRID issues in one list, newest first (owner, 6 Oct 2026)."""
    global ALL_COLS
    out = []
    for p, s_, L in all_lens:
        out.append({'dt': p, 'kind': lens_kind(L), 'url': f'/lens/{s_}/', 'title': L['title'], 'sub': L.get('gpLabel', 'コラム'), 'no': '',
                    'txt': ' '.join([s_, L.get('gpLabel', ''), L.get('noteTags', ''), L['title']]), 'circuit': L.get('circuit'), 'teams': L.get('teams') or []})
    for D in DEEPS:
        out.append({'dt': datetime.fromisoformat(D['published']), 'kind': 'deep', 'url': f'/deep/{D["slug"]}/', 'title': D['title'], 'sub': '', 'no': deep_no(D),
                    'txt': ' '.join([D['slug'], D['title']]), 'circuit': D.get('circuit'), 'teams': D.get('teams') or []})
    out.sort(key=lambda x: x['dt'], reverse=True)
    ALL_COLS = out
    return out


def col_li(x, track):
    sub = ' · '.join(v for v in (x['sub'], jst_text(x['dt'])) if v)
    return (f'<li><a href="{e(x["url"])}" data-track="{e(track)}">{ctag(x["kind"], x["no"])}<b>{e(x["title"])}</b>'
            f'<small>{e(sub)}</small></a></li>')


def more_columns(cur_url, page='lens', n=8):
    """End of every column page: the newest other columns of all three corners, with corner tags (owner, 6 Oct 2026)."""
    others = [x for x in ALL_COLS if x['url'] != cur_url][:n]
    if not others:
        return f'<!--related:{cur_url}-->'
    k = 'mc' if page == 'lens' else 'md'
    sec = 'more-cols' if page == 'lens' else 'more-deep'
    li = ''.join(col_li(x, f'click/{page}/more{x["url"]}') for x in others)
    return (f'<!--related:{cur_url}--><section class="{sec}"><p class="{k}-k">COLUMNS</p><h2>ほかのコラムを読む</h2>'
            f'<ul>{li}</ul>'
            f'<a class="{k}-btn" href="/columns/" data-track="click/{page}/more-all">すべてのコラムを見る →</a>'
            f'<a class="{k}-sub" href="/" data-track="click/{page}/entrance-top">今日のF1ニュースを見る</a></section>')


ALLCOL_CSS = """
.col-legend{margin:6px 0 18px;font-size:13.5px;line-height:2.1;color:var(--ink-2)}
.col-legend .ctag{margin:0 8px 0 0}
.col-legend a{color:var(--ink);font-weight:700}
.col-list{list-style:none;margin:0;padding:0}
.col-list li{border-top:1px solid var(--line)}
.col-list li a{display:block;padding:14px 0;color:var(--ink);text-decoration:none}
.col-list li b{display:block;font-family:'Noto Serif JP','Noto Serif CJK JP','Hiragino Mincho ProN','Yu Mincho',serif;font-weight:900;font-size:17px;line-height:1.5}
.col-list li a:hover b{text-decoration:underline;text-underline-offset:3px}
.col-list li small{display:block;margin-top:3px;color:var(--muted);font-size:12px}
"""


def build_all_columns():
    """columns/index.html: every column of WORLD GRID, DEEP GRID and OFF GRID, newest first, with corner tags."""
    if not ALL_COLS:
        return []
    items = ''.join(col_li(x, 'click/columns' + x['url']) for x in ALL_COLS)
    body = ('<nav class="crumbs"><a href="/">トップ</a> › すべてのコラム</nav><h1>すべてのコラム</h1>'
            '<p class="lead">F1 Grid Walk のコラムを、新しい順にすべて並べています。</p>'
            + (('<section class="yk-mini"><p class="yk-mh"><b>STORY</b><span>コラムとは別の、F1 Grid Walk 独自の記事</span></p><ul>'
                + ''.join(f'<li><a href="/topics/{e(H["slug"])}/" data-track="click/columns-yk/{e(H["slug"])}">{e(H["title"])}</a></li>' for H in hubs_newest()[:3]) + '</ul>'
                + '<a class="yk-all" href="/topics/">すべての STORY →</a></section>') if HUBS else '')
            + 
            '<p class="col-legend">' + ctag('world') + '<span>世界の見方を、日本語で。 <a href="/lens/">一覧</a></span><br>'
            + ctag('deep') + '<span>ニュースの、その奥へ。 <a href="/deep/">一覧</a></span><br>'
            + ctag('off') + '<span>本筋の外の、F1こぼれ話。 <a href="/offgrid/">一覧</a></span></p>'
            f'<ul class="col-list">{items}</ul>')
    write('columns/index.html', page('F1コラム一覧｜海外報道の読み比べ・深掘り解説・こぼれ話｜F1グリッドウォーク', 'F1グリッドウォークのコラムを新しい順にすべて。海外報道の読み比べ（WORLD GRID）、ニュースの深掘り解説（DEEP GRID）、こぼれ話（OFF GRID）。',
                                     SITE + '/columns/', body, f'<style>{LENS_CSS}{ALLCOL_CSS}{YK_CSS}</style>\n', og_type='website'))
    return [(SITE + '/columns/', ALL_COLS[0]['dt'].isoformat(timespec='seconds'), 'daily', '0.8')]


def build_lenses(arch, flag_map):
    """Render lens/<slug>/index.html for every lens/<slug>.json, plus lens/index.html. Returns sitemap rows."""
    d = os.path.join(ROOT, 'lens')
    if not os.path.isdir(d):
        return []
    region_of = {}
    for a in arch['articles'].values():
        region_of.setdefault(a['source'], a.get('region'))
    lenses = []
    all_lens = []  # (published, slug, L) of every published issue, newest first, for the "other columns" list
    for fn in sorted(os.listdir(d)):
        if fn.endswith('.json'):
            L0 = load(os.path.join('lens', fn))
            if L0 and L0.get('slug') and ID_OK.match(L0['slug']) and not L0.get('draft') and L0.get('published'):
                all_lens.append((datetime.fromisoformat(L0['published']), L0['slug'], L0))
    all_lens.sort(key=lambda x: x[0], reverse=True)
    collect_columns(all_lens)
    for fn in sorted(os.listdir(d)):
        if not fn.endswith('.json'):
            continue
        L = load(os.path.join('lens', fn))
        if not L or not L.get('slug') or not ID_OK.match(L['slug']):
            continue
        if L.get('draft'):
            # drafts are not published: remove any page built earlier
            old = os.path.join(ROOT, 'lens', L['slug'], 'index.html')
            if os.path.exists(old):
                os.remove(old)
                try: os.rmdir(os.path.dirname(old))
                except OSError: pass
            continue
        slug = L['slug']
        url = f'{SITE}/lens/{slug}/'
        # the source desk: every article on the topic we already carry, plus the extra sources used here
        desk, seen = [], set()
        topic_arts = sorted([a for a in arch['articles'].values() if a.get('topic') in (L.get('topics') or [L.get('topic')]) and a.get('kind') not in ('fan', 'voice')], key=when, reverse=True)
        for a in topic_arts:
            desk.append({'source': a['source'], 'region': a.get('region'), 'lang': a.get('lang'), 'title': a['title'], 'url': a['url'], 'page': f'/news/{a["id"]}/'})
        for s in L.get('extraSources', []) + [it for it in L.get('unreported', {}).get('items', [])]:
            desk.append({'source': s['source'], 'region': s.get('region'), 'lang': s.get('lang'), 'title': s.get('headline') or s.get('title'), 'url': s['url']})
        for x in L.get('mystery', {}).get('evidence', []):
            for s in x.get('sources', []):
                if s.get('title'):
                    desk.append({'source': s['source'], 'region': s.get('region'), 'lang': s.get('lang'), 'title': s['title'], 'url': s['url']})
        out = []
        for s in desk:
            if s['url'] in seen:
                continue
            seen.add(s['url']); out.append(s)
        desk = out
        n_src = len({s['source'] for s in desk})
        n_cty = len({(s.get('region') or region_of.get(s['source'])) for s in desk} - {None, ''})
        pub = datetime.fromisoformat(L['published'])

        B = []
        off = L.get('series') == 'offgrid'  # OFF GRID (余談 columns; owner, 3 Oct 2026): same page format, own corner
        sec_name, sec_url = ('OFF GRID', '/offgrid/') if off else ('WORLD GRID', '/lens/')
        B.append(f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="{sec_url}">{sec_name}</a> › {e(L["gpLabel"])}</nav>')
        B.append(f'<div class="lens-hero" data-big="{e(L.get("big", ""))}"><div class="lens-ey">{sec_name} · {e(L["gpLabel"])}</div>'
                 f'<h1>{L["titleHtml"]}</h1><p class="dek">{e(L["dek"])}</p><p class="date">{e(jst_text(pub))} 公開</p>'
                 '</div>')
        if L.get('type') == 'column':
            B.append('<div class="col-body">')
            # 事前の注目点 → 答え合わせ: a 読み解き that answers one of this preview's points (review of 12 Oct 2026)
            answers = {pv['h2']: (H, pv) for H in HUBS.values() for pv in H.get('preview', []) if pv.get('lens') == slug}
            open_h2 = None
            def answer_box(h2):
                if h2 not in answers:
                    return ''
                H, pv = answers[h2]
                d = pv.get('added', '')
                d = f'{int(d[5:7])}/{int(d[8:10])} ' if len(d) >= 10 else ''
                return (f'<a class="ans-box" href="/topics/{e(H["slug"])}/" data-track="click/lens/{e(slug)}/answer">'
                        f'<small>決勝のあとで（{d}追記）</small><b>この注目点は、どうなった？</b>'
                        f'<span>STORY「{e(H["title"])}」 →</span></a>')
            for blk in L['body']:
                k, t = blk[0], blk[1]
                if k == 'h2' and open_h2:
                    B.append(answer_box(open_h2))
                if k == 'h2':
                    open_h2 = t
                if k == 'h2': B.append(f'<h2>{e(t)}</h2>')
                elif k == 'quote': B.append(f'<blockquote><p>{site_links(e(t))}</p></blockquote>')
                elif k == 'bold': B.append(f'<p><strong>{site_links(e(t))}</strong></p>')
                elif k == 'ask': B.append(f'<p class="ask">{site_links(e(t))}</p>')
                else: B.append(f'<p>{site_links(e(t))}</p>')
            if open_h2:
                B.append(answer_box(open_h2))
            B.append('</div>')
            B.append(more_columns(f'/lens/{slug}/'))
            if L.get('note'):
                B.append(f'<p class="lens-note">{e(L["note"])}</p>')
            L.setdefault('unreported', {'items': []}); L.setdefault('mystery', {'evidence': []})
        else:
            B.extend(lens_issue_blocks(L, slug, flag_map, region_of))
            B.append(more_columns(f'/lens/{slug}/'))
        for D in DEEPS:
            if slug in (D.get('lensRelated') or []):
                B.append(deep_card(D, lead='なぜそうなった？を深く読む'))
                break
        B.append(rules_entry('lens'))
        rows = ''
        for s in desk:
            cc = flag_map.get(s.get('region') or region_of.get(s['source'], ''), 'xx')
            extra = f'<a class="sum" href="{e(s["page"])}">要約を読む</a>' if s.get('page') else ''
            rows += (f'<li><span class="srcbadge" data-c="{cc}">{e(s["source"])}</span><span>{e(LANG.get(s.get("lang"), ""))}</span>{extra}'
                     f'<a class="t" href="{e(s["url"])}" target="_blank" rel="noopener" data-track="click/lens/{e(slug)}/desk">{e(s["title"])} ↗</a></li>')
        B.append(f'<section class="lens-sec sdesk"><h2>SOURCE DESK</h2><p class="lens-lead">この記事のもとになった{len(desk)}本の記事（{n_src}媒体）。すべて原文に飛びます。</p><ul>{rows}</ul></section>')
        if L.get('noteUrl'):
            B.append(f'<p class="lens-note" style="margin-top:22px">この回の読みものはnoteでも公開しています → <a href="{e(L["noteUrl"])}" target="_blank" rel="noopener" data-track="click/lens/{e(slug)}/note">noteで読む ↗</a></p>')
        cd_ = sorted({(int(m.group(1)), int(m.group(2))) for t in re.findall(r'【[^】]*訂正】', json.dumps(L, ensure_ascii=False)) for m in [CORR_RE.match(t + 'x')] if m})
        if cd_:  # corrected columns say so at the end and link the corrections page (outside review, 27 Nov 2026)
            B.append('<p class="lens-note" style="margin-top:22px">更新履歴：' + '、'.join(f'{mo}月{d}日に訂正' for mo, d in cd_)
                     + '（<a href="/corrections/" data-track="click/lens/' + e(slug) + '/corrections">訂正の記録</a>）</p>')
        B.append('<p class="credit" style="text-align:left;margin-top:22px">要約と比較は F1 Grid Walk が各記事をもとに独自にまとめたものです。記事の著作権は各媒体に帰属します。</p>')

        title = f'{L["title"]}｜F1グリッドウォーク'
        head = f'<meta property="article:published_time" content="{e(L["published"])}">\n<style>{LENS_CSS}{DEEP_CSS if any(slug in (D.get("lensRelated") or []) for D in DEEPS) else ""}</style>\n'
        ogp = os.path.join(ROOT, 'lens', slug, 'og.png')  # the column's own header image, when present
        ogi = f'{SITE}/lens/{slug}/og.png?v={hashlib.md5(open(ogp, "rb").read()).hexdigest()[:8]}' if os.path.exists(ogp) else None
        head += ld({'@context': 'https://schema.org', '@type': 'Article', 'headline': L['title'], 'description': L['dek'],
                    'datePublished': L['published'], 'dateModified': L.get('updated') or L['published'], 'inLanguage': 'ja',
                    'image': [x for x in (hero_img(f'lens/{slug}', L['title'] + ' ' + L['dek'], TEAMS_ALL), ogi or OG_IMAGE) if x], 'mainEntityOfPage': url, 'author': PUBLISHER, 'publisher': PUBLISHER,
                    'articleSection': sec_name})
        head += ld({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'F1 Grid Walk', 'item': SITE + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': sec_name, 'item': SITE + sec_url},
            {'@type': 'ListItem', 'position': 3, 'name': L['title'], 'item': url}]})
        used = set()
        body_html = link_terms_html('\n'.join(B), used)
        head = MONO_FONT + head + f'<style>{RULES_ENTRY_CSS}{RULES_CSS if used else ""}</style>\n'
        write(f'lens/{slug}/index.html', page(title, L['dek'], url, body_html + term_assets(used) + LENS_JS, head, og_image=ogi, og_size=(1280, 670)))
        lenses.append((pub, slug, L, url))

    lenses.sort(key=lambda x: x[0], reverse=True)
    all_rows = lenses
    offs = [x for x in lenses if x[2].get('series') == 'offgrid']
    lenses = [x for x in lenses if x[2].get('series') != 'offgrid']
    off_rows = build_offgrid(offs)
    # link the newest lens from the top page (inside <!--pre:lens--> in index.html)
    ip = os.path.join(ROOT, 'index.html'); src = open(ip, encoding='utf-8').read()
    blk = ''
    if lenses:
        p0, s0, L0, u0 = lenses[0]
        # top page: LENS and DEEP GRID as two equal rows in one frame (owner's choice E, 3 Oct 2026)
        blk = (f'<a class="duo-row duo-lens" href="/lens/{e(s0)}/" data-track="click/top/lens"><span class="duo-q"><small>WORLD GRID</small><strong>世界の見方を、日本語で。</strong></span>'
               f'<b>{e(L0["title"])}&#8288;<i aria-hidden="true">→</i></b></a>')
    out = re.sub(r'(<!--pre:lens-->).*?(<!--/pre:lens-->)', lambda m: m.group(1) + blk + m.group(2), src, count=1, flags=re.S)
    if out != src:
        open(ip, 'w', encoding='utf-8').write(out)
    if not lenses:
        old = os.path.join(ROOT, 'lens', 'index.html')
        if os.path.exists(old):
            os.remove(old)
        return off_rows + [(u, p.isoformat(timespec='seconds'), None, '0.9') for p, s, L, u in all_rows]
    items = ''.join(f'<li>{ctag("world")}<a href="/lens/{e(s)}/">{e(L["title"])}</a><small>{e(L["gpLabel"])} · {e(jst_text(p))}</small></li>' for p, s, L, u in lenses)
    body = ('<nav class="crumbs"><a href="/">トップ</a> › WORLD GRID</nav><h1>WORLD GRID</h1>'
            '<p class="lead">毎朝7時のコラムと、レース週末の金・土・日に出すグランプリ特別号。世界の媒体の記事を読み比べて、日本語ではあまり語られない話と、見出しだけでは分からないことを届けます。</p>'
            f'<ul class="lens-list">{items}</ul>')
    write('lens/index.html', page('海外F1報道を読み比べるコラム WORLD GRID｜F1グリッドウォーク', 'イタリア、ドイツ、オランダ、スペイン……世界のF1報道を日本語で読み比べるコラム。日本語ではあまり語られない話と、見出しだけでは分からないことを、毎朝のコラムとグランプリ特別号で。',
                                  SITE + '/lens/', body, f'<style>{LENS_CSS}</style>\n', og_type='website'))
    return [(SITE + '/lens/', lenses[0][0].isoformat(timespec='seconds') if lenses else None, 'weekly', '0.8')] + off_rows + \
           [(u, p.isoformat(timespec='seconds'), None, '0.9') for p, s, L, u in all_rows]


OFFGRID_COPY = '本筋の外の、F1こぼれ話。'
OFFGRID_CSS = '''
.og-h{display:inline-block;margin:10px 0 0;padding:6px 16px;border-radius:10px;background:#2F6B66;color:#FFFFFF;letter-spacing:.06em}
.og-copy{margin:10px 0 4px;font-size:15px;color:var(--muted);font-weight:600}
.og-empty{margin:22px 0 0;padding:22px 18px;border:1px dashed var(--line);border-radius:16px;background:var(--surface);color:var(--ink-2);font-size:15px;line-height:1.9}
.og-empty a{color:var(--ink);font-weight:700}
'''


def build_offgrid(offs):
    """offgrid/index.html: the list of OFF GRID 余談 columns (lens JSON with "series": "offgrid").
    The corner exists before its first column, so the page shows a short "coming soon" note when empty."""
    if offs:
        items = ''.join(f'<li>{ctag("off")}<a href="/lens/{e(s)}/">{e(L["title"])}</a><small>{e(L["gpLabel"])} · {e(jst_text(p))}</small></li>' for p, s, L, u in offs)
        lst = f'<ul class="lens-list">{items}</ul>'
    else:
        lst = ('<p class="og-empty">最初のコラムは、まもなくここに載ります。<br>それまでは <a href="/lens/">WORLD GRID</a> と '
               '<a href="/deep/">DEEP GRID</a> のコラムをどうぞ。</p>')
    body = ('<nav class="crumbs"><a href="/">トップ</a> › OFF GRID</nav>'
            '<h1 class="og-h">OFF GRID</h1>'
            f'<p class="og-copy">{OFFGRID_COPY}</p>'
            '<p class="lead">ニュースの本筋からは少し外れるけれど、知るとF1がもっと面白くなる話。サーキットの小さな出来事や、記事の片すみにあった一言を拾います。</p>'
            + lst)
    write('offgrid/index.html', page('F1のこぼれ話コラム OFF GRID｜F1グリッドウォーク', 'グリッドの塗り直し、ドライバーの雨講座、ほうきにまたがったマーシャル……F1ニュースの本筋の外にある、知ると面白いこぼれ話のコラム。',
                                     SITE + '/offgrid/', body, f'<style>{LENS_CSS}{OFFGRID_CSS}</style>\n', og_type='website'))
    return [(SITE + '/offgrid/', offs[0][0].isoformat(timespec='seconds') if offs else None, 'weekly', '0.7')]



# ---------------------------------------------------------------- DEEP GRID
# deep/<slug>.json -> deep/<slug>/index.html, deep/index.html. "ニュースの、その奥へ。"
DEEP_COPY = 'ニュースの、その奥へ。'
DEEPS = []  # published issues, newest first (filled by load_deeps)

DEEP_CSS = '''
.ctag{display:inline-block;font-weight:800;font-size:11px;line-height:1;letter-spacing:.1em;padding:5px 10px;border-radius:999px;margin:0 0 7px;vertical-align:middle;white-space:nowrap}
.ctag-world{background:#E8946C;color:#1F2420}.ctag-deep{background:#8E2F3B;color:#FFFFFF}.ctag-off{background:#2F6B66;color:#FFFFFF}
.ctag-no{display:inline-block;margin:0 0 7px 8px;font-size:12px;font-weight:700;color:var(--muted);letter-spacing:.06em;vertical-align:middle}

.more-deep{margin:30px 0 8px;padding:20px 18px 18px;border-radius:16px;background:var(--surface);border:1px solid var(--line);border-top:4px solid #8E2F3B}
.md-k{margin:0;font:600 12px/1 'Fraunces',Georgia,serif;letter-spacing:.24em;color:#8E2F3B}
.more-deep h2{margin:8px 0 10px;font-size:22px;line-height:1.4}
.more-deep ul{list-style:none;margin:0 0 16px;padding:0}
.more-deep li{border-top:1px solid var(--line)}
.more-deep li a{display:block;padding:12px 0;color:var(--ink);text-decoration:none}
.more-deep li b{display:block;font-family:'Noto Serif JP','Noto Serif CJK JP','Hiragino Mincho ProN','Yu Mincho',serif;font-weight:900;font-size:17px;line-height:1.5}
.more-deep li a:hover b{text-decoration:underline;text-underline-offset:3px}
.more-deep li small{display:block;margin-top:3px;color:var(--muted);font-size:12px}
.md-btn{display:block;text-align:center;background:#8E2F3B;color:#FFFFFF;text-decoration:none;font-weight:800;font-size:16px;padding:14px 12px;border-radius:12px}
.md-sub{display:block;text-align:center;margin-top:12px;font-size:13.5px;color:var(--muted);font-weight:600}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .md-k{color:#D98C96}}
:root[data-theme="dark"] .md-k{color:#D98C96}
.dg{--dgw:700px}
.dg-top{margin:26px 0 0;padding-top:10px;background:linear-gradient(var(--ink),var(--ink)) top/100% 3px no-repeat,linear-gradient(var(--ink),var(--ink)) 0 6px/100% 1px no-repeat}
.dg-label{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:4px 12px;padding-top:8px}
.dg-label b{font-family:var(--logo);font-weight:600;font-size:13px;letter-spacing:.32em;color:var(--ink)}
.dg-label b i{font-style:normal;color:var(--clay);letter-spacing:.12em;margin-left:6px}
.dg-label span{font-size:12px;color:var(--muted);letter-spacing:.12em}
.dg h1{font-size:clamp(26px,6vw,38px);line-height:1.4;margin:18px 0 12px;letter-spacing:.01em}
.dg-dek{font-size:16.5px;line-height:1.95;color:var(--ink-2);margin:0 0 14px}
.dg-meta{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12.5px;color:var(--muted);margin:0 0 12px}
.dg-themes{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 18px}
.dg-themes span{font-size:12px;border:1px solid var(--line);border-radius:999px;padding:1px 11px;color:var(--ink-2)}
.dg-toc{display:flex;gap:8px;overflow-x:auto;padding:2px 0 12px;margin:0 0 6px;border-bottom:1px solid var(--line);scrollbar-width:none}
.dg-toc::-webkit-scrollbar{display:none}
.dg-toc a{flex:0 0 auto;font-size:13px;text-decoration:none;color:var(--ink);border:1px solid var(--line);background:var(--surface);border-radius:999px;padding:4px 13px;white-space:nowrap}
.dg-layer{display:flex;align-items:center;gap:10px;margin:40px 0 14px;font-size:12px;font-weight:700;letter-spacing:.14em;color:var(--muted)}
.dg-layer .g{display:inline-flex;gap:3px}
.dg-layer .g i{width:14px;height:5px;border-radius:2px;background:var(--line)}
.dg-layer .g i.on{background:var(--clay)}
.dg-layer em{font-style:normal;color:var(--ink);font-size:15px;letter-spacing:.04em}
.dg-quick{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:6px 18px 6px 18px;margin:0}
.dg-quick ol{margin:0;padding:0;list-style:none;counter-reset:q}
.dg-quick li{counter-increment:q;position:relative;padding:12px 0 12px 34px;border-bottom:1px solid var(--line);font-size:15.5px;line-height:1.85}
.dg-quick li:last-child{border-bottom:0}
.dg-quick li::before{content:counter(q);position:absolute;left:0;top:13px;width:22px;height:22px;border-radius:50%;background:var(--ink);color:var(--on-ink);font-size:12px;font-weight:700;line-height:22px;text-align:center}
.dg-sec{margin:34px 0 0}
.dg-sec h2{display:flex;gap:12px;align-items:baseline;font-size:20px;line-height:1.5;margin:0 0 12px;padding-top:14px;border-top:1px solid var(--line)}
.dg-sec h2 .n{font-family:var(--logo);font-weight:600;font-size:15px;color:var(--clay);flex-shrink:0}
.dg p{font-size:16.5px;line-height:2;margin:0 0 16px}
.dg blockquote{margin:6px 0 18px;padding:2px 0 2px 16px;border-left:2px solid var(--ink)}
.dg blockquote p{margin:0 0 4px;font-weight:500}
.dg blockquote cite{font-style:normal;font-size:12.5px;color:var(--muted)}
.dg-view{border:1px dashed var(--clay);border-radius:12px;padding:12px 16px;margin:8px 0 16px}
.dg-view p{margin:0;font-size:15.5px}
details.dg-deep{margin:44px 0 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
details.dg-deep>summary{list-style:none;cursor:pointer;padding:16px 0}
details.dg-deep>summary::-webkit-details-marker{display:none}
details.dg-deep .dg-layer{margin:0 0 8px}
.dg-open{display:flex;align-items:center;justify-content:space-between;gap:12px;font-weight:700;font-size:15.5px}
.dg-open::after{content:"＋ 開く";flex-shrink:0;font-size:13px;border:1px solid var(--ink);border-radius:999px;padding:3px 12px}
details[open].dg-deep .dg-open::after{content:"－ 閉じる"}
.dg-deep-sub{display:block;font-size:13px;font-weight:400;color:var(--muted);margin-top:4px}
.dg-tw{overflow-x:auto;margin:4px 0 8px;-webkit-overflow-scrolling:touch}
.dg table{border-collapse:collapse;min-width:100%;font-size:14px;line-height:1.6}
.dg th,.dg td{border-bottom:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
.dg thead th{background:var(--surface);font-size:12.5px;color:var(--ink-2);white-space:nowrap}
.dg tbody th{font-weight:700;white-space:nowrap}
.dg .tnote{font-size:12.5px;color:var(--muted);margin:0 0 16px;line-height:1.7}
.dg dl{margin:0}
.dg dt{font-weight:700;font-size:15px;margin:14px 0 2px}
.dg dd{margin:0;font-size:14.5px;line-height:1.85;color:var(--ink-2)}
.dg-src{font-size:13px;line-height:1.7;padding-left:20px;margin:0}
.dg-src li{margin:0 0 6px}
.dg-src small{color:var(--muted)}
.dg-hist{list-style:none;padding:0;margin:0;font-size:13.5px;color:var(--ink-2)}
.dg-hist time{font-weight:700;margin-right:10px}
.dg-end{margin:36px 0 0;padding-top:14px;border-top:1px solid var(--line)}
.dg-end h2{font-size:15px;letter-spacing:.06em;margin:0 0 8px}
.dg-end .k{font-family:var(--logo);font-weight:600;font-size:11.5px;letter-spacing:.3em;color:var(--clay);display:block;margin-bottom:2px}
.dg-fig{margin:10px 0 18px;padding:14px 14px 10px;background:var(--surface);border:1px solid var(--line);border-radius:14px;--cS:#D3302F;--cM:#E2AE00;--cH:#FBF9F4;--cI:#2E9447;--cW:#2F6FD0;--bar:#9E4E2B;--tS:#FFFFFF;--tM:#1F2420;--tH:#1F2420;--tI:#FFFFFF;--tW:#FFFFFF}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .dg-fig{--cS:#E5544C;--cM:#E9BC2A;--cH:#ECE7DC;--cI:#3FAE5C;--bar:#E09A76;--tS:#191C18;--tM:#191C18;--tH:#191C18;--tI:#191C18;--cW:#6B9BE8;--tW:#191C18}}
:root[data-theme="dark"] .dg-fig{--cS:#E5544C;--cM:#E9BC2A;--cH:#ECE7DC;--cI:#3FAE5C;--bar:#E09A76;--tS:#191C18;--tM:#191C18;--tH:#191C18;--tI:#191C18;--cW:#6B9BE8;--tW:#191C18}
.dg-fig figcaption{font-size:14.5px;font-weight:700;line-height:1.6;margin:0 0 8px}
.dg-fig svg{display:block;width:100%;height:auto;max-width:640px;font-family:var(--sans)}
.dg-fig .lg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12.5px;color:var(--ink-2);margin:0 0 6px}
.dg-fig .lg i{display:inline-block;width:14px;height:10px;border-radius:3px;margin-right:5px;vertical-align:-1px;border:1px solid var(--ink)}
.dg-fig .fn{font-size:12px;color:var(--muted);line-height:1.7;margin:6px 0 0}
.dg-fig .t{fill:var(--ink);font-size:12px}.dg-fig .ts{fill:var(--muted);font-size:10.5px}.dg-fig .tv{fill:var(--ink);font-size:12px;font-weight:700}
.dg-fig .ax{stroke:var(--line);stroke-width:1}.dg-fig .mk{stroke:var(--muted);stroke-width:1;stroke-dasharray:3 3}
.dg-fig .sg:hover rect,.dg-fig .br:hover rect{opacity:.8}
.dg-fig .zs{display:grid;gap:8px;margin:8px 0 0;max-width:640px}
.dg-fig .zs b{display:block;font-size:13px}.dg-fig .zs span{display:block;font-size:12.5px;line-height:1.65;color:var(--ink-2)}
.dg-card{display:block;text-decoration:none;color:var(--ink);background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:12px 16px;margin:8px 0}
.dg-card small{display:block;font-size:11.5px;letter-spacing:.14em;color:var(--muted);font-weight:700}
.dg-card b{display:block;font-size:15.5px;line-height:1.6;margin-top:2px}
.dg-list{list-style:none;margin:0;padding:0}
.dg-list li{padding:16px 0;border-bottom:1px solid var(--line)}
.dg-list a{text-decoration:none}
.dg-list small{display:block;font-family:var(--logo);font-weight:600;letter-spacing:.24em;font-size:12px;color:var(--clay)}
.dg-list b{display:block;font-size:18px;line-height:1.55;margin:4px 0}
.dg-list p{font-size:14px;line-height:1.85;color:var(--ink-2);margin:0}
.dg-from{display:block;margin:22px 0 0;padding:14px 16px 12px;text-decoration:none;color:var(--ink);background:linear-gradient(var(--ink),var(--ink)) top/100% 2px no-repeat,linear-gradient(var(--ink),var(--ink)) 0 5px/100% 1px no-repeat,var(--surface);border-radius:0 0 12px 12px}
.dg-from small{display:block;font-family:var(--logo);font-weight:600;font-size:11.5px;letter-spacing:.28em;color:var(--clay);margin-top:4px}
.dg-from b{display:block;font-size:15.5px;line-height:1.6;margin:2px 0}
.dg-from span{font-size:12.5px;color:var(--muted)}
.dg table.short td{white-space:nowrap}
@media (max-width:600px){.dg p{font-size:16px}.dg-sec h2{font-size:18.5px}
.dg table.stack thead{display:none}
.dg table.stack,.dg table.stack tbody,.dg table.stack tr,.dg table.stack th,.dg table.stack td{display:block;width:100%}
.dg table.stack tr{border-bottom:1px solid var(--line);padding:10px 0}
.dg table.stack th,.dg table.stack td{border:0;padding:2px 0}
.dg table.stack tbody th{font-size:15px;margin-bottom:4px}
.dg table.stack td::before{content:attr(data-h);display:block;font-size:11.5px;font-weight:700;color:var(--muted);letter-spacing:.04em}
.dg table.stack td+td{margin-top:6px}}
.dg-rel-l{list-style:none;margin:0;padding:0}
.dg-rel-l li{border-top:1px solid var(--line)}
.dg-rel-l li:first-child{border-top:0}
.dg-rel-l a{display:block;padding:10px 0;color:var(--ink);text-decoration:none}
.dg-rel-l small{display:block;font-size:12.5px;font-weight:700;color:var(--clay);line-height:1.6}
.dg-rel-l b{display:block;font-size:15.5px;line-height:1.6;margin-top:2px}
.dg-rel-l span{display:block;font-size:12px;color:var(--muted);margin-top:2px}
.dg-rel-l a:hover b{text-decoration:underline;text-underline-offset:3px}
'''


def load_deeps():
    """Read deep/*.json. Drafts are skipped (and any old page removed) unless PREVIEW_DRAFTS=1."""
    global DEEPS
    d = os.path.join(ROOT, 'deep')
    out = []
    if os.path.isdir(d):
        for fn in sorted(os.listdir(d)):
            if not fn.endswith('.json'):
                continue
            D = load(os.path.join('deep', fn))
            if not D or not D.get('slug') or not ID_OK.match(D['slug']):
                continue
            if D.get('draft') and os.environ.get('PREVIEW_DRAFTS') != '1':
                old = os.path.join(d, D['slug'], 'index.html')
                if os.path.exists(old):
                    os.remove(old)
                    try: os.rmdir(os.path.dirname(old))
                    except OSError: pass
                continue
            out.append(D)
    out.sort(key=lambda D: D['published'], reverse=True)
    DEEPS = out
    return out


def deep_no(D):
    if D.get('noLabel'):  # e.g. 前編 / 後編 for a two-part issue (owner's request, 6 Oct 2026)
        return D['noLabel']
    return f'#{int(D.get("no", 0)):02d}'


def deep_for_article(a):
    """The newest DEEP GRID issue on this news article's own topic. A shared team or circuit alone is too loose
    (a Qatar tyre news got the steering issue), so nothing is shown then (outside review, 27 Nov 2026)."""
    if not a.get('topic'):
        return None
    for D in DEEPS:
        if a['topic'] in (D.get('topics') or []):
            return D
    return None


def deep_card(D, cls='dg-from', lead='この話を、もっと深く'):
    return (f'<a class="{cls}" href="/deep/{e(D["slug"])}/" data-track="click/deep/{e(D["slug"])}/from">'
            f'<small>DEEP GRID {deep_no(D)}</small><b>{e(D["title"])}</b><span>{e(lead)} →</span></a>')


def deep_blocks(blocks, used=None):
    out = []
    for b in blocks:
        if 'p' in b:
            out.append('<p>' + (link_terms_html(site_links(e(b["p"])), used) if used is not None else site_links(e(b["p"]))) + '</p>')
        elif 'quote' in b:
            out.append(f'<blockquote><p>「{e(b["quote"])}」</p><cite>— {e(b.get("who", ""))}</cite></blockquote>')
        elif 'view' in b:
            out.append(f'<div class="dg-view"><p>{e(b["view"])}</p></div>')
        elif 'table' in b:
            t = b['table']
            hs = t.get('head', [])
            longest = max(len(c) for r in t['rows'] for c in r[1:])
            cls = 'stack' if len(hs) >= 3 and longest > 12 else ('short' if longest <= 12 else '')
            head = ''.join(f'<th scope="col">{e(h)}</th>' for h in hs)
            rows = ''.join('<tr>' + f'<th scope="row">{e(r[0])}</th>' + ''.join(f'<td data-h="{e(hs[j + 1] if j + 1 < len(hs) else "")}">{e(c)}</td>' for j, c in enumerate(r[1:])) + '</tr>' for r in t['rows'])
            out.append(f'<div class="dg-tw"><table class="{cls}"><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
                       + (f'<p class="tnote">{e(t["note"])}</p>' if t.get('note') else ''))
        elif 'chart' in b:
            out.append(deep_chart(b['chart']))
    return ''.join(out)


TYRE = {'S': ('ソフト', 'S'), 'M': ('ミディアム', 'M'), 'H': ('ハード', 'H'), 'I': ('インターミディエイト', 'I'), 'W': ('フルウェット', 'W'), '?': ('未発表', '?')}


def deep_chart(c):
    """Inline SVG chart for DEEP pages. kind 'stints' (tyre stints per driver) or 'hbar' (horizontal bars)."""
    W, lw = 400, c.get('labelWidth', 96)
    pw = W - lw - 12
    cap = f'<figcaption>{e(c.get("title", ""))}</figcaption>'
    note = f'<p class="fn">{e(c["note"])}</p>' if c.get('note') else ''
    g = []
    if c['kind'] == 'stints':
        laps, rows = c['laps'], c['rows']
        rh, gap, top = 22, 8, 22
        x = lambda lap: lw + (lap - 1) / laps * pw
        H = top + len(rows) * (rh + gap) + 22
        for m in c.get('marks', []):
            mx = x(m['lap'] + 0.5)
            g.append(f'<line class="mk" x1="{mx:.1f}" y1="{top - 4}" x2="{mx:.1f}" y2="{H - 20}"/>'
                     f'<text class="ts" x="{mx:.1f}" y="{top - 8}" text-anchor="middle">{e(m["label"])}</text>')
        for i, r in enumerate(rows):
            y = top + i * (rh + gap)
            g.append(f'<text class="t" x="0" y="{y + rh / 2 + 4:.1f}">{e(r["label"])}</text>')
            for k, a, z in r['stints']:
                x0, x1 = x(a) + 1, x(z + 1) - 1
                name = TYRE[k][0]
                fill = 'url(#dgq)' if k == '?' else f'var(--c{k})'
                txt = '' if x1 - x0 < 13 else f'<text x="{(x0 + x1) / 2:.1f}" y="{y + rh / 2 + 4:.1f}" text-anchor="middle" style="fill:var(--t{k if k != "?" else "H"});font-size:11px;font-weight:700">{TYRE[k][1]}</text>'
                g.append(f'<g class="sg"><title>{e(r["label"])}　{name}　{a}〜{z}周（{z - a + 1}周）</title>'
                         f'<rect x="{x0:.1f}" y="{y}" width="{x1 - x0:.1f}" height="{rh}" rx="4" fill="{fill}" stroke="var(--ink)" stroke-width="{1 if k in "H?" else 0}"/>{txt}</g>')
        for t in c.get('ticks', [1, 10, 20, 30, 40, 50, laps]):
            tx = x(t + 0.5) if t != 1 else x(1)
            g.append(f'<text class="ts" x="{tx:.1f}" y="{H - 6}" text-anchor="middle">{t}</text>')
        g.append(f'<text class="ts" x="{W}" y="{H - 6}" text-anchor="end"></text>')
        used = []
        for r in rows:
            for k, _, _ in r['stints']:
                if k not in used:
                    used.append(k)
        order = [k for k in 'ISMHW?' if k in used]
        lg = '<div class="lg">' + ''.join(
            f'<span><i style="background:{"repeating-linear-gradient(135deg,var(--line) 0 3px,transparent 3px 6px)" if k == "?" else f"var(--c{k})"}"></i>{e(TYRE[k][0])}（{TYRE[k][1]}）</span>' for k in order) + '<span>横軸は周回</span></div>'
        defs = '<defs><pattern id="dgq" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="var(--surface)"/><line x1="0" y1="0" x2="0" y2="6" stroke="var(--muted)" stroke-width="2"/></pattern></defs>'
        svg = f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{e(c.get("title", ""))}">{defs}{"".join(g)}</svg>'
        return f'<figure class="dg-fig">{cap}{lg}{svg}{note}</figure>'
    if c['kind'] == 'hbar':
        rows = c['rows']
        rh, gap, top = 22, 10, 4
        vmax = max(r['v'] for r in rows) or 1
        vw = max(sum(7 if ch.isascii() else 12 for ch in r['text']) for r in rows) + 10
        H = top + len(rows) * (rh + gap)
        for i, r in enumerate(rows):
            y = top + i * (rh + gap)
            bw = max(2, r['v'] / vmax * (pw - vw))
            fill = f'var(--c{r["c"]})' if r.get('c') else 'var(--bar)'
            stroke = ' stroke="var(--ink)" stroke-width="1"' if r.get('c') == 'H' else ''
            g.append(f'<g class="br"><title>{e(r["label"])}　{e(r["text"])}</title>'
                     f'<text class="t" x="0" y="{y + rh / 2 + 4:.1f}">{e(r["label"])}</text>'
                     f'<rect x="{lw}" y="{y}" width="{bw:.1f}" height="{rh}" rx="4" fill="{fill}"{stroke}/>'
                     f'<text class="tv" x="{lw + bw + 6:.1f}" y="{y + rh / 2 + 4:.1f}">{e(r["text"])}</text></g>')
        lg = ''
        if c.get('legend'):
            lg = '<div class="lg">' + ''.join(f'<span><i style="background:var(--c{k})"></i>{e(TYRE[k][0])}</span>' for k in c['legend']) + '</div>'
        svg = f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{e(c.get("title", ""))}">{"".join(g)}</svg>'
        return f'<figure class="dg-fig">{cap}{lg}{svg}{note}</figure>'
    if c['kind'] == 'zones':
        zs = c['zones']
        zw = W / len(zs)
        H = 40
        for i, z in enumerate(zs):
            x0 = i * zw
            g.append(f'<rect x="{x0 + 1:.1f}" y="18" width="{zw - 2:.1f}" height="22" rx="4" fill="var(--c{z["c"]})"/>'
                     f'<text x="{x0 + zw / 2:.1f}" y="33" text-anchor="middle" style="fill:var(--t{z["c"]});font-size:12px;font-weight:700">{e(z["label"])}</text>')
        g.append(f'<text class="ts" x="0" y="11">{e(c.get("left", ""))}</text><text class="ts" x="{W}" y="11" text-anchor="end">{e(c.get("right", ""))}</text>')
        svg = f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{e(c.get("title", ""))}">{"".join(g)}</svg>'
        cols = ''.join(f'<div><b>{e(z["label"])}</b><span>{e(z["sub"])}</span></div>' for z in zs)
        return f'<figure class="dg-fig">{cap}{svg}<div class="zs" style="grid-template-columns:repeat({len(zs)},1fr)">{cols}</div>{note}</figure>'
    return ''


def deep_layer(n, name, title):
    g = ''.join(f'<i class="{"on" if i < n else ""}"></i>' for i in range(3))
    lead = f'{e(name)} · ' if name else ''
    return f'<div class="dg-layer"><span class="g" aria-hidden="true">{g}</span>{lead}<em>{e(title)}</em></div>'


def build_deeps(arch, flag_map):
    """Render deep/<slug>/index.html for every issue in DEEPS, plus deep/index.html. Returns sitemap rows."""
    region_of = {}
    for a in arch['articles'].values():
        region_of.setdefault(a['source'], a.get('region'))
    flag_of = lambda a: flag_map.get(region_of.get(a['source']) or '', 'xx')
    lens = {}
    ld_ = os.path.join(ROOT, 'lens')
    if os.path.isdir(ld_):
        for fn in os.listdir(ld_):
            if fn.endswith('.json'):
                L = load(os.path.join('lens', fn))
                if L and L.get('slug') and not L.get('draft'):
                    lens[L['slug']] = L
    rows = []
    for D in DEEPS:
        slug = D['slug']
        url = f'{SITE}/deep/{slug}/'
        pub = datetime.fromisoformat(D['published'])
        upd = D.get('updated') or D['published']
        text_len = len(''.join(D.get('quick', [])) + json.dumps(D.get('sections', []), ensure_ascii=False))
        mins = max(3, round(text_len / 600))
        B = [f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/deep/">DEEP GRID</a> › {e(deep_no(D))}</nav>',
             '<article class="dg">',
             f'<div class="dg-top"><div class="dg-label"><b>DEEP GRID<i>{e(deep_no(D))}</i></b><span>{DEEP_COPY}</span></div></div>',
             f'<h1>{e(D["title"])}</h1>',
             f'<p class="dg-dek">{e(D["dek"])}</p>',
             f'<p class="dg-meta"><span>{e(jst_text(pub))} 公開</span>'
             + (f'<span>{e(jst_text(datetime.fromisoformat(upd)))} 更新</span>' if D.get('updated') else '')
             + f'<span>本文 約{mins}分</span></p>']
        if D.get('themes'):
            B.append('<div class="dg-themes">' + ''.join(f'<span>{e(t)}</span>' for t in D['themes']) + '</div>')
        B.append('<nav class="dg-toc" aria-label="目次"><a href="#quick">先に結論</a>'
                 + ''.join(f'<a href="#s{i + 1}">{e(s["h"])}</a>' for i, s in enumerate(D.get('sections', [])))
                 + ('<a href="#deep">データと記録</a>' if D.get('deep') else '') + '<a href="#sources">出典</a></nav>')
        used = set()
        B.append(f'<div id="quick">{deep_layer(1, "", "先に結論")}</div>')
        B.append('<div class="dg-quick"><ol>' + ''.join(f'<li>{e(q)}</li>' for q in D.get('quick', [])) + '</ol></div>')
        B.append(deep_layer(2, '', '理由と背景'))
        for i, s in enumerate(D.get('sections', [])):
            B.append(f'<div class="dg-sec" id="s{i + 1}"><h2>{e(s["h"])}</h2>{deep_blocks(s["body"], used)}</div>')
        if D.get('deep'):
            heads = '・'.join(s['h'].split('：')[0] for s in D['deep'][:3])
            B.append(f'<details class="dg-deep" id="deep"><summary>{deep_layer(3, "", "データと記録")}'
                     f'<span class="dg-open"><span>データ・規則・歴史を読む<span class="dg-deep-sub">{e(heads)} ほか</span></span></span></summary>')
            for s in D['deep']:
                B.append(f'<div class="dg-sec"><h2>{e(s["h"])}</h2>{deep_blocks(s["body"], used)}</div>')
            B.append('</details>')
        # 「この話の続きを読む」 straight after the body (review of 12 Oct 2026); then same GP and latest at the end.
        # Links out, by role (review of 12 Oct 2026): ① news that answers this issue's questions (max 2, with why),
        # ② other news from the same Grand Prix, ③ the newest news. ① is shown only when there is a real link.
        allnews = [a for a in sorted(arch['articles'].values(), key=when, reverse=True) if a.get('kind') not in ('fan', 'voice')]
        shown = set()
        direct = []
        for r in (D.get('related') or [])[:2]:
            a = arch['articles'].get(r.get('id', ''))
            if a:
                direct.append((a, r.get('why', '')))
        if not D.get('related'):
            tp = set(D.get('topics') or [])
            direct = [(a, '') for a in allnews if a.get('topic') in tp][:2] if tp else []
        if direct:
            B.append('<div class="dg-end dg-rel"><h2><span class="k">NEXT</span>この話の続きを読む</h2><ul class="dg-rel-l">'
                     + ''.join(f'<li><a href="/news/{e(a["id"])}/" data-track="click/deep/{e(slug)}/related">'
                               + (f'<small>{e(why)}</small>' if why else '') + f'<b>{e(a["title"])}</b><span>{e(a["source"])}</span></a></li>'
                               for a, why in direct) + '</ul></div>')
            shown |= {a['id'] for a, _ in direct}
        # other issues right after データと記録 (owner's request, 3 Oct 2026), like the WORLD GRID pages
        B.append(more_columns(f'/deep/{slug}/', page='deep'))
        if D.get('glossary'):
            B.append('<div class="dg-end"><h2><span class="k">GLOSSARY</span>この号の用語</h2><dl>'
                     + ''.join(f'<dt>{e(t)}</dt><dd>{e(d)}</dd>' for t, d in D['glossary']) + '</dl></div>')
        B.append('<div class="dg-end" id="sources"><h2><span class="k">SOURCES</span>出典</h2><ol class="dg-src">'
                 + ''.join(f'<li><a href="{e(s["url"])}" target="_blank" rel="noopener" data-track="click/deep/{e(slug)}/src">{e(s["name"])}</a> <small>{e(s["title"])}</small></li>' for s in D.get('sources', []))
                 + '</ol><p class="tnote" style="margin-top:10px">発言は原文から訳し、数字は出典で確かめたものだけを使っています。</p></div>')
        if D.get('history'):
            B.append('<div class="dg-end"><h2><span class="k">UPDATES</span>更新履歴</h2><ul class="dg-hist">'
                     + ''.join(f'<li><time>{e(d)}</time>{e(t)}</li>' for d, t in D['history']) + '</ul></div>')
        same_gp = [a for a in allnews if D.get('circuit') and a.get('circuit') == D['circuit'] and a['id'] not in shown][:5]
        if same_gp:
            gp_name = (((load('circuits.json', {}) or {}).get('circuits') or {}).get(D['circuit']) or {}).get('gp', '')
            B.append(f'<div class="dg-end"><h2><span class="k">SAME GP</span>{e(gp_name or "同じグランプリ")}のほかのニュース</h2><ul class="list">'
                     + ''.join(item_li(a, flag_of) for a in same_gp) + '</ul></div>')
            shown |= {a['id'] for a in same_gp}
        latest = [a for a in allnews if a['id'] not in shown][:3]
        if latest:
            B.append('<div class="dg-end"><h2><span class="k">LATEST</span>新着ニュース</h2><ul class="list">'
                     + ''.join(item_li(a, flag_of) for a in latest) + '</ul></div>')
        rel = [lens[s] for s in D.get('lensRelated', []) if s in lens]
        if rel:
            B.append('<div class="dg-end"><h2><span class="k">WORLD GRID</span>世界はどう報じた？</h2>'
                     + ''.join(f'<a class="dg-card" href="/lens/{e(L["slug"])}/"><small>WORLD GRID · {e(L["gpLabel"])}</small><b>{e(L["title"])}</b></a>' for L in rel) + '</div>')
        B.append('<div class="dg-end">' + rules_entry('deep-issue') + '</div>')
        B.append('</article>')
        B.append(term_assets(used))

        head = MONO_FONT + f'<meta property="article:published_time" content="{e(D["published"])}">\n<style>{DEEP_CSS}{RULES_ENTRY_CSS}{RULES_CSS if used else ""}</style>\n'
        head += ld({'@context': 'https://schema.org', '@type': 'Article', 'headline': D['title'], 'description': D['dek'],
                    'datePublished': D['published'], 'dateModified': upd, 'inLanguage': 'ja', 'image': [x for x in (hero_img(f'deep/{slug}', D['title'] + ' ' + D['dek'], TEAMS_ALL), OG_IMAGE) if x],
                    'mainEntityOfPage': url, 'author': PUBLISHER, 'publisher': PUBLISHER, 'articleSection': 'DEEP GRID',
                    'keywords': D.get('themes', [])})
        head += ld({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'F1 Grid Walk', 'item': SITE + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'DEEP GRID', 'item': SITE + '/deep/'},
            {'@type': 'ListItem', 'position': 3, 'name': D['title'], 'item': url}]})
        # the issue's own share image when deep/<slug>/og.png exists (1200x630, placed by the column desk); else the site image
        ogp = os.path.join(ROOT, 'deep', slug, 'og.png')
        ogi = f'{SITE}/deep/{slug}/og.png?v={hashlib.md5(open(ogp, "rb").read()).hexdigest()[:8]}' if os.path.exists(ogp) else None
        write(f'deep/{slug}/index.html', page(f'{D["title"]}｜F1深掘り解説 DEEP GRID｜F1グリッドウォーク', D['dek'], url, '\n'.join(B), head, og_image=ogi, og_size=(1200, 630)))
        rows.append((url, upd, None, '0.9'))

    # top page slot (inside <!--pre:deep--> in index.html)
    ip = os.path.join(ROOT, 'index.html'); src = open(ip, encoding='utf-8').read()
    blk = ''
    if DEEPS:
        D = DEEPS[0]
        # no issue number on the top page (owner's request, 3 Oct 2026)
        blk = (f'<a class="duo-row duo-deep" href="/deep/{e(D["slug"])}/" data-track="click/top/deep"><span class="duo-q"><small>DEEP GRID</small><strong>ニュースの、その奥へ。</strong></span>'
               f'<b>{e(D["title"])}&#8288;<i aria-hidden="true">→</i></b></a>')
    out = re.sub(r'(<!--pre:deep-->).*?(<!--/pre:deep-->)', lambda m: m.group(1) + blk + m.group(2), src, count=1, flags=re.S)
    if out != src:
        open(ip, 'w', encoding='utf-8').write(out)
    if not DEEPS:
        old = os.path.join(ROOT, 'deep', 'index.html')
        if os.path.exists(old):
            os.remove(old)
        return []
    items = ''.join(f'<li><a href="/deep/{e(D["slug"])}/">{ctag("deep", deep_no(D))}<b>{e(D["title"])}</b></a>'
                    f'<p>{e(D["quick"][0] if D.get("quick") else D["dek"])}</p></li>' for D in DEEPS)
    body = ('<nav class="crumbs"><a href="/">トップ</a> › DEEP GRID</nav><div class="dg">'
            f'<div class="dg-top"><div class="dg-label"><b>DEEP GRID</b><span>{DEEP_COPY}</span></div></div>'
            '<h1>DEEP GRID</h1>'
            '<p class="dg-dek">ニュースの続きを、ニュースより深く読む。なぜ起きたのか、技術的に何を意味するのか、過去と何が違うのか。'
            'まず「先に結論」で要点をつかみ、その先は奥へ行くほど深くなる、F1 Grid Walkの深掘り記事です。</p>'
            + rules_entry('deep-index')
            + f'<ul class="dg-list">{items}</ul></div>')
    write('deep/index.html', page('F1深掘り解説 DEEP GRID｜ニュースの「なぜ」を読む｜F1グリッドウォーク',
                                  'グリッド降格はなぜ起きる？ 雨のタイヤはどう違う？ F1ニュースの「なぜ」を、先に結論、そのあと表と数字で深く読む解説記事。パワーユニット、空力、タイヤ、規則まで。',
                                  SITE + '/deep/', body, MONO_FONT + f'<style>{DEEP_CSS}{RULES_ENTRY_CSS}</style>\n', og_type='website'))
    return [(SITE + '/deep/', DEEPS[0].get('updated') or DEEPS[0]['published'], 'weekly', '0.8')] + rows



# ---------------------------------------------------------------- DEEP GRID rulebook (/deep/rules/)
RULES = None  # deep/rules.json when published (or PREVIEW_DRAFTS=1)

RULES_CSS = '''
.rb-search{position:sticky;top:0;z-index:5;background:var(--paper);padding:10px 0 10px;margin:0 0 6px;border-bottom:1px solid var(--line)}
.rb-search input{width:100%;font:inherit;font-size:16px;padding:12px 16px 12px 42px;border:1.5px solid var(--ink);border-radius:999px;background:var(--surface) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='18' height='18' fill='none' stroke='%235B5F57' stroke-width='2'%3E%3Ccircle cx='8' cy='8' r='6'/%3E%3Cpath d='M13 13l4 4'/%3E%3C/svg%3E") 15px center no-repeat;color:var(--ink)}
.rb-cats{display:flex;gap:6px;overflow-x:auto;padding:10px 0 0;scrollbar-width:none}
.rb-cats::-webkit-scrollbar{display:none}
.rb-cats button{flex:0 0 auto;font:inherit;font-size:13px;border:1px solid var(--line);background:var(--surface);color:var(--ink);border-radius:999px;padding:4px 13px;cursor:pointer}
.rb-cats button[aria-pressed="true"]{background:var(--ink);color:var(--on-ink);border-color:var(--ink)}
.rb-count{font-size:12.5px;color:var(--muted);margin:8px 0 0}
.rb-none{display:none;border:1px dashed var(--line);border-radius:12px;padding:14px 16px;margin:14px 0;font-size:14.5px}
.rb-none button{font:inherit;font-size:13px;border:1px solid var(--line);background:var(--surface);border-radius:999px;padding:2px 11px;margin:4px 6px 0 0;cursor:pointer;color:var(--ink)}
details.rb{border-bottom:1px solid var(--line)}
details.rb>summary{list-style:none;cursor:pointer;padding:14px 0;display:block}
details.rb>summary::-webkit-details-marker{display:none}
.rb-t{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
.rb-t b{font-size:17.5px}
.rb-t small{flex-shrink:0;font-size:11.5px;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:0 9px}
.rb-al{display:block;font-size:12px;color:var(--muted);margin:1px 0 4px}
.rb-s{display:block;font-size:15px;line-height:1.8;color:var(--ink-2)}
.rb-s::after{content:"＋ 詳しく";display:inline-block;margin-left:8px;font-size:12px;font-weight:700;color:var(--clay)}
details[open].rb .rb-s::after{content:"－ 閉じる"}
.rb-b{padding:0 0 18px}
.rb-b p{font-size:15.5px;line-height:1.95;margin:0 0 12px}
.rb-h{font-size:12px;font-weight:700;letter-spacing:.1em;color:var(--muted);margin:14px 0 4px}
.rb-rule{display:inline-block;font-size:13px;border-left:3px solid var(--clay);padding:1px 0 1px 10px}
.rb-ex{list-style:none;margin:0;padding:0}
.rb-ex li{padding:4px 0;font-size:14.5px;line-height:1.7}
.rb-ex a::before{content:"→ ";color:var(--clay)}
.rb-see{display:flex;flex-wrap:wrap;gap:6px}
.rb-see a{font-size:13px;border:1px solid var(--line);border-radius:999px;padding:1px 11px;text-decoration:none;background:var(--surface)}
.rb-tool{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:12px 14px;margin:12px 0 4px}
.rb-tool label{display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:14px;padding:5px 0}
.rb-tool select{font:inherit;font-size:14px;padding:5px 8px;border:1px solid var(--line);border-radius:8px;background:var(--paper);color:var(--ink);max-width:62%}
.rb-out{margin:10px 0 0;padding:10px 12px;border-radius:10px;background:var(--ink);color:var(--on-ink);font-weight:700;font-size:15px}
.rb-out small{display:block;font-weight:400;font-size:12px;opacity:.85}
.rb-checked{font-size:12px;color:var(--muted);margin:6px 0 0}
a.term{text-decoration:underline dotted;text-decoration-color:var(--clay);text-underline-offset:4px;color:inherit;cursor:help}
.term-pop{position:absolute;z-index:20;max-width:300px;background:var(--surface);color:var(--ink);border:1px solid var(--ink);border-radius:12px;padding:10px 12px;font-size:14px;line-height:1.7;box-shadow:0 6px 24px rgba(0,0,0,.14)}
.term-pop b{display:block;font-size:14.5px}
.term-pop a{display:inline-block;margin-top:4px;font-size:13px;font-weight:700;color:var(--clay)}
'''

RULES_JS = '''<script>
(function(){
  function norm(s){
    s=(s||'').normalize('NFKC').toLowerCase();
    s=s.replace(/[ァ-ヶ]/g,function(c){return String.fromCharCode(c.charCodeAt(0)-0x60);});
    s=s.replace(/ゔぁ/g,'ば').replace(/ゔぃ/g,'び').replace(/ゔぇ/g,'べ').replace(/ゔぉ/g,'ぼ').replace(/ゔ/g,'ぶ');
    s=s.replace(/[ぁぃぅぇぉゃゅょゎ]/g,function(c){return String.fromCharCode(c.charCodeAt(0)+1);});
    return s.replace(/[\\s・\\-ー=＝っ]/g,'');
  }
  function toks(raw){ return (raw||'').split(/[\\s　、,]+/).map(norm).filter(Boolean); }
  function lev(a,b){ var m=a.length,n=b.length,p=[],i,j; for(j=0;j<=n;j++)p[j]=j; for(i=1;i<=m;i++){ var prev=p[0]; p[0]=i; for(j=1;j<=n;j++){ var tmp=p[j]; p[j]=Math.min(p[j]+1,p[j-1]+1,prev+(a[i-1]===b[j-1]?0:1)); prev=tmp; } } return p[n]; }
  function near(q,name){ var best=lev(q,name),L=q.length,i; if(name.length>L){ for(i=0;i+L<=name.length;i++){ best=Math.min(best,lev(q,name.substr(i,L))); } } return best; }
  var q=document.getElementById('rb-q'); if(!q) return;
  var items=[].slice.call(document.querySelectorAll('.rb-list .rb')), cat='all';
  var cnt=document.getElementById('rb-count'), none=document.getElementById('rb-none'), maybe=document.getElementById('rb-maybe');
  var parent=items.length?items[0].parentNode:null, endMark=items.length?items[items.length-1].nextSibling:null;
  /* what each entry is found by: first its visible text; the other names (kana, English, aliases) come from idx.json, and the
     explanations from search.json only when the names find few entries (two-step search, owner's OK, 21 Nov 2026) */
  function kk(d){ d._k=d._base+' '+(d._x||'')+' '+(d._f||''); }
  items.forEach(function(d,i){ var b=d.querySelector('.rb-t b'); d._i=i; d._t=b?b.textContent:''; d._base=norm(d.textContent); d._names=[norm(d._t)]; d._w=[]; kk(d); });
  var idx=false; function loadIdx(){ if(idx) return; idx=true; fetch('/deep/rules/idx.json').then(function(r){ return r.json(); }).then(function(m){ items.forEach(function(d){ var x=m[d.id]; if(!x) return; d._t=x[0]; d._names=x[1].split('|').map(norm).filter(Boolean); d._w=(x[2]||'').split('|').map(norm).filter(Boolean); d._x=norm([x[1],x[2],x[3]].join(' ')); kk(d); }); if(q.value) run(); }).catch(function(){}); }
  function score(d,j){ var s=0; d._names.forEach(function(nm){ if(nm===j) s=Math.max(s,3); else if(nm.indexOf(j)===0) s=Math.max(s,2); else if(nm.indexOf(j)>=0) s=Math.max(s,1); }); if(!s) d._w.forEach(function(w){ if(w.indexOf(j)>=0||j.indexOf(w)>=0) s=0.5; }); return s; }
  function run(){
    var ts=toks(q.value), j=ts.join(''), n=0;
    items.forEach(function(d){
      var ok=(cat==='all'||d.getAttribute('data-c')===cat)&&ts.every(function(t){ return d._k.indexOf(t)>=0; });
      d.hidden=!ok; if(ok) n++; d._s=ts.length?score(d,j):0;
    });
    var any=false;
    if(!n&&ts.length>1){ any=true; items.forEach(function(d){ var ok=(cat==='all'||d.getAttribute('data-c')===cat)&&ts.some(function(t){ return d._k.indexOf(t)>=0; }); d.hidden=!ok; if(ok) n++; d._s=0; ts.forEach(function(t){ d._s=Math.max(d._s,score(d,t)); }); }); }
    if(parent){ items.slice().sort(function(a,b){ return (a.hidden-b.hidden)||(b._s-a._s)||(a._i-b._i); }).forEach(function(d){ parent.insertBefore(d,endMark); }); }
    if(ts.length&&n<5&&idx&&!full) loadFull();  /* few hits by name: look in the explanations too */
    var db=document.getElementById('rb-deep'); if(db) db.hidden=!(ts.length&&!full);  /* or when the reader asks */
    cnt.textContent=(ts.length||cat!=='all')?n+' / '+items.length+' ENTRIES'+(any&&n?' · どれかの言葉を含む':''):items.length+' ENTRIES';
    none.style.display=n?'none':'block';
    if(!n&&maybe){
      var thr=Math.max(1,Math.floor(j.length/3)), c=[];
      items.forEach(function(d){ var b=99; d._names.forEach(function(nm){ b=Math.min(b,near(j,nm)); }); if(j&&b<=thr) c.push([b,d]); });
      c.sort(function(x,y){ return x[0]-y[0]; });
      maybe.innerHTML=''; c.slice(0,3).forEach(function(x){ var bt=document.createElement('button'); bt.type='button'; bt.textContent=x[1]._t; bt.addEventListener('click',function(){ q.value=bt.textContent; q.dispatchEvent(new Event('input')); go(); }); maybe.appendChild(bt); });
      maybe.parentNode.style.display=c.length?'block':'none';
    }
  }
  q.addEventListener('input',run);
  var cbs=[].slice.call(document.querySelectorAll('.rbx-grid button'));
  function setCat(c){ cat=c; cbs.forEach(function(x){ x.setAttribute('aria-pressed',String(x.getAttribute('data-c')===c)); }); run(); }
  cbs.forEach(function(b){ b.addEventListener('click',function(){ setCat(cat===b.getAttribute('data-c')?'all':b.getAttribute('data-c')); }); });
  /* 検索 button (and Enter): filter, close the keyboard, jump to the best match */
  function go(){ run(); q.blur(); var f=document.querySelector('.rb-list .rb:not([hidden])'); if(q.value&&f){ f.scrollIntoView({behavior:'smooth',block:'start'}); } }
  var gb=document.getElementById('rb-go'); if(gb) gb.addEventListener('click',go);
  q.addEventListener('keydown',function(ev){ if(ev.key==='Enter'){ ev.preventDefault(); go(); } });
  q.addEventListener('search',run);
  [].forEach.call(document.querySelectorAll('.rb-none button'),function(b){ b.addEventListener('click',function(){ q.value=b.textContent; run(); }); });
  /* old links (/deep/rules/#id) go to the entry's own page */
  function openHash(){ var id=location.hash.slice(1); var d=id&&document.getElementById(id); if(d&&d.classList.contains('rb')){ location.replace(d.getAttribute('href')); } }
  window.addEventListener('hashchange',openHash); openHash();
  /* full-text search: the explanations are loaded only when the reader starts searching */
  var full=false; function loadFull(){ if(full) return; full=true; fetch('/deep/rules/search.json').then(function(r){ return r.json(); }).then(function(m){ items.forEach(function(d){ var x=m[d.id]; if(x){ d._f=norm(x); kk(d); } }); run(); }).catch(function(){}); }
  q.addEventListener('focus',loadIdx); q.addEventListener('input',loadIdx);
  var dbt=document.getElementById('rb-deep'); if(dbt) dbt.addEventListener('click',function(){ dbt.textContent='説明文の中を探しています…'; loadFull(); });
  try{ var sp=new URLSearchParams(location.search), p=sp.get('q'), c=sp.get('c'); if(p){ q.value=p; q.dispatchEvent(new Event('input')); } if(c){ setCat(c); } else if(p){ run(); } }catch(e){}
  /* grid penalty calculator */
  var t=document.getElementById('pu-tool');
  if(t){ var sels=[].slice.call(t.querySelectorAll('select')), out=document.getElementById('pu-out');
    function calc(){ var p=0; sels.forEach(function(s){ p+=+s.value; });
      out.innerHTML = p===0 ? '降格なし<small>どの部品も上限の中です。</small>' : (p>15 ? '最後尾からのスタート<small>合計'+p+'グリッド。15を超えるので、数に関係なく最後尾です。</small>' : p+'グリッド降格<small>予選で決まった位置から、'+p+'グリッド後ろに下がります。</small>'); }
    sels.forEach(function(s){ s.addEventListener('change',calc); }); calc(); }
})();
</script>'''

TERM_JS = '''<script>
(function(){
  var data=JSON.parse(document.getElementById('term-data').textContent), pop=null;
  function close(){ if(pop){ pop.remove(); pop=null; } }
  document.addEventListener('click',function(ev){
    var a=ev.target.closest&&ev.target.closest('a.term');
    if(!a){ if(pop&&!(ev.target.closest&&ev.target.closest('.term-pop'))) close(); return; }
    ev.preventDefault(); close();
    var d=data[a.getAttribute('data-term')]; if(!d) return;
    pop=document.createElement('div'); pop.className='term-pop'; pop.setAttribute('role','dialog');
    var b=document.createElement('b'); b.textContent=d[0]; pop.appendChild(b);
    pop.appendChild(document.createTextNode(d[1]));
    var tid=a.getAttribute('data-term')||'';
    var l=document.createElement('a'); l.href=a.getAttribute('href'); l.textContent=tid.indexOf('person-')===0?(d[0]+'の記事をすべて見る →'):'ルールブックで詳しく →'; pop.appendChild(document.createElement('br')); pop.appendChild(l);
    document.body.appendChild(pop);
    var r=a.getBoundingClientRect(), w=Math.min(300,document.documentElement.clientWidth-32);
    pop.style.width=w+'px';
    pop.style.left=Math.max(16,Math.min(r.left+scrollX,document.documentElement.clientWidth-w-16))+'px';
    pop.style.top=(r.bottom+scrollY+8)+'px';
  });
  document.addEventListener('keydown',function(ev){ if(ev.key==='Escape') close(); });
})();
</script>'''


TEAMS_ALL = {}  # teams.json teams, for person pages
PEOPLE = []  # deep/people.json: verified names and titles (shown in the rulebook search as 人物)


def term_lookup():
    """(text to find, anchor id, popover title, popover text) for every rulebook term and person."""
    out = []
    if RULES:
        out += [(t['term'], t['id'], t['term'], t['short']) for t in RULES['terms']]
    out += [(p['name'], 'person-' + p['id'], p['name'], f'{p["role"]}（{p["org"]}）') for p in PEOPLE]
    return out


def load_rules():
    global RULES, PEOPLE
    PEOPLE = (load('deep/people.json', {}) or {}).get('people', [])
    global TEAMS_ALL
    TEAMS_ALL = (load('teams.json', {}) or {}).get('teams', {})
    R = load('deep/rules.json')
    if R and R.get('draft') and os.environ.get('PREVIEW_DRAFTS') != '1':
        old = os.path.join(ROOT, 'deep', 'rules', 'index.html')
        if os.path.exists(old):
            os.remove(old)
            try: os.rmdir(os.path.dirname(old))
            except OSError: pass
        R = None
    RULES = R
    return R


_LT_KATA = '\u30a0-\u30ff'


def _lt_ok(text, i, w):
    """True when w at text[i] is a whole word: a katakana or Latin name must not run on into more
    katakana / letters on either side (レーキ inside ブレーキ, オーバー inside オーバーテイク)."""
    def kind(c):
        if not c:
            return ''
        if re.match(f'[{_LT_KATA}]', c):
            return 'k'
        if re.match(r'[A-Za-z]', c):
            return 'l'
        return ''
    before = text[i - 1] if i > 0 else ''
    after = text[i + len(w)] if i + len(w) < len(text) else ''
    if kind(w[0]) and kind(before) == kind(w[0]):
        return False
    if kind(w[-1]) and kind(after) == kind(w[-1]):
        return False
    return True


_LT_LOOKUP = None


def _lt_lookup():
    """Names to link, longest first: every dictionary name, plus the name without its（…）note
    (ブレーキ（ディスクとキャリパー） is also found as ブレーキ)."""
    global _LT_LOOKUP
    if _LT_LOOKUP is None:
        rows = []
        for word, tid, title, text in term_lookup():
            rows.append((word, tid))
            short = re.sub(r'（.*?）', '', word).strip()
            if short != word and len(short) >= 3:
                rows.append((short, tid))
        _LT_LOOKUP = sorted(rows, key=lambda x: -len(x[0]))
    return _LT_LOOKUP


_MDLINK = re.compile(r'\[([^\]\n]+)\]\((/[^)\s]*)\)')


def body_links(text, used):
    """A body paragraph: rulebook terms linked as usual, plus [text](/site/path/) links to our own pages
    (internal paths only; e.g. to a DEEP). Link text itself is not term-linked, so links never nest."""
    out, pos = [], 0
    for m in _MDLINK.finditer(text):
        out.append(link_terms(e(text[pos:m.start()]), used))
        out.append(f'<a href="{e(m.group(2))}">{e(m.group(1))}</a>')
        pos = m.end()
    out.append(link_terms(e(text[pos:]), used))
    return ''.join(out)


def link_terms(html_text, used):
    """Underline the first appearance of each rulebook term in a paragraph (already HTML-escaped).
    Longer terms win (バーチャルセーフティカー before セーフティカー), a name is linked only as a whole word,
    and a link is never put inside another link."""
    if not RULES:
        return html_text
    taken = []  # (start, end) spans already linked, in the current string
    for word, tid in _lt_lookup():
        if tid in used:
            continue
        w = e(word)
        i = html_text.find(w)
        while i >= 0 and (any(a <= i < b or a < i + len(w) <= b for a, b in taken) or not _lt_ok(html_text, i, w)):
            i = html_text.find(w, i + 1)
        if i >= 0:
            a = f'<a class="term" href="/deep/rules/{tid}/" data-term="{tid}">{w}</a>'
            html_text = html_text[:i] + a + html_text[i + len(w):]
            shift = len(a) - len(w)
            taken = [(x + (shift if x > i else 0), y + (shift if y > i else 0)) for x, y in taken] + [(i, i + len(a))]
            used.add(tid)
    return html_text


SITE_TITLES = None


def site_titles():
    """Title of every page a column may point to, by path (news, columns, DEEP GRID, 読み解き)."""
    global SITE_TITLES
    if SITE_TITLES is None:
        T = {}
        arch = load('news/archive.json', {}) or {}
        for a in (arch.get('articles') or {}).values():
            T[f'/news/{a["id"]}/'] = a.get('title', '')
        d = os.path.join(ROOT, 'lens')
        if os.path.isdir(d):
            for fn in os.listdir(d):
                if fn.endswith('.json'):
                    L = load(os.path.join('lens', fn)) or {}
                    if L.get('slug'):
                        T[f'/lens/{L["slug"]}/'] = L.get('title', '')
        for D in DEEPS:
            T[f'/deep/{D["slug"]}/'] = D.get('title', '')
        for H in HUBS.values():
            T[f'/topics/{H["slug"]}/'] = H.get('title', '')
        SITE_TITLES = T
    return SITE_TITLES


_SITE_URL_RE = r'https://f1gridwalk\.github\.io(/[A-Za-z0-9_\-/]*)'


def site_links(h):
    """Column and DEEP GRID text is also posted to note, where a bare URL is fine. On the site, a URL of
    our own page becomes a link that says where it goes (review of 12 Oct 2026):
    「名前」（URL） → 「名前」 as the link; otherwise the URL → the page title as the link."""
    if 'f1gridwalk.github.io' not in h:
        return h
    T = site_titles()
    def norm(path):
        return path if path.endswith('/') else path + '/'
    def named(m):
        return f'「<a href="{norm(m.group(2))}">{m.group(1)}</a>」'
    h = re.sub(r'「([^「」<>]{1,60})」（\s*' + _SITE_URL_RE + r'\s*）', named, h)
    def bare(m):
        path = norm(m.group(1))
        title = T.get(path) or 'このページ'
        return f'「<a href="{path}">{e(title)}</a>」'
    h = re.sub(r'\s*' + _SITE_URL_RE + r'\s*', bare, h)
    return h


SKIP_TAGS = ('a', 'h1', 'h2', 'h3', 'button', 'script', 'style', 'summary', 'textarea', 'label', 'select', 'time', 'cite')


def link_terms_html(html_text, used):
    """Like link_terms, but for a finished HTML fragment: only touches text outside tags, links, headings and buttons."""
    if not RULES:
        return html_text
    out, depth = [], 0
    for part in re.split(r'(<[^>]+>)', html_text):
        if part.startswith('<'):
            m = re.match(r'<(/?)([a-zA-Z0-9]+)', part)
            if m and m.group(2).lower() in SKIP_TAGS and not part.endswith('/>'):
                depth += -1 if m.group(1) else 1
                depth = max(depth, 0)
            out.append(part)
        else:
            out.append(link_terms(part, used) if depth == 0 and part.strip() else part)
    return ''.join(out)


def term_assets(used):
    if not used or not RULES:
        return ''
    data = {tid: [title, text] for _, tid, title, text in term_lookup() if tid in used}
    return ('<script type="application/json" id="term-data">' + json.dumps(data, ensure_ascii=False).replace('</', '<\\/') + '</script>' + TERM_JS)


PU_TOOL = '''<div class="rb-tool" id="pu-tool"><div class="rb-h" style="margin-top:0">計算してみる：この週末に新しく入れた部品は？</div>
{rows}<div class="rb-out" id="pu-out" aria-live="polite">降格なし</div>
<p class="rb-checked">目安です。実際の降格はFIAが発表します。代役の使用分や、ほかの違反による降格は含みません。</p></div>'''


RULES_ENTRY_CSS = '''
.rbx{--bd:#111311;--bg:#E4E5E2;--tx:#111311;--sub:#4A4D48;--inp:#F7F7F5;--hd:#111311;--hdt:#F7F7F5;--btn:#111311;--btnt:#F2C230;--line:#C9CBC6;background:var(--bg);color:var(--tx);border:2px solid var(--bd);border-radius:22px;overflow:hidden;margin:20px 0 10px;padding-bottom:14px}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .rbx{--bd:#D9DBDD;--bg:#24272A;--tx:#ECEDEE;--sub:#A3A8AD;--inp:#1B1D20;--hd:#ECEDEE;--hdt:#111311;--btn:#F2C230;--btnt:#111311;--line:#3A3E43}}
:root[data-theme="dark"] .rbx{--bd:#D9DBDD;--bg:#24272A;--tx:#ECEDEE;--sub:#A3A8AD;--inp:#1B1D20;--hd:#ECEDEE;--hdt:#111311;--btn:#F2C230;--btnt:#111311;--line:#3A3E43}
.rbx .mono{font-family:'IBM Plex Mono',ui-monospace,Menlo,monospace;letter-spacing:.06em}
.rbx-hd{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 16px;background:var(--hd);color:var(--hdt)}
.rbx-hd b{font-family:'IBM Plex Mono',ui-monospace,Menlo,monospace;font-size:18px;letter-spacing:.2em}
.rbx-hd span{font-size:10.5px}
.rbx p.rbx-lead{margin:12px 16px 0;font-size:14px;font-weight:700;line-height:1.6}
.rbx form,.rbx .rbx-f{display:flex;gap:8px;margin:10px 12px 0}
.rbx input{flex:1;min-width:0;font:inherit;font-size:16px;padding:12px 12px 12px 42px;border:2px solid var(--line);border-radius:999px;background:var(--inp) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='18' height='18' fill='none' stroke='%23777B76' stroke-width='2'%3E%3Ccircle cx='8' cy='8' r='6'/%3E%3Cpath d='M13 13l4 4'/%3E%3C/svg%3E") 14px center no-repeat;color:var(--tx);outline:none}
.rbx input::placeholder{color:var(--sub)}
.rbx-in{position:relative;flex:1;min-width:0;display:flex}
.rbx-in input{padding-right:42px}
.rbx input::-webkit-search-cancel-button{-webkit-appearance:none;appearance:none;display:none}
.rbx .rbx-x{position:absolute;right:8px;top:50%;transform:translateY(-50%);width:30px;height:30px;border:0;border-radius:50%;background:var(--sub);color:var(--inp);font:700 17px/30px sans-serif;text-align:center;padding:0;cursor:pointer}
.rbx .rbx-x[hidden]{display:none}
.rbx input:focus{border-color:#F2C230}
.rbx button.go{flex-shrink:0;font:inherit;font-size:15px;font-weight:700;border:0;border-radius:999px;padding:0 18px;background:var(--btn);color:var(--btnt);cursor:pointer}
.rbx-all{display:inline-block;margin:12px 16px 0;font-size:13.5px;font-weight:700;color:var(--tx);text-decoration:none}
.rbx-all:hover{text-decoration:underline}
.rbx p.rbx-cnt{margin:10px 16px 0;font-size:11px;line-height:1.4;color:var(--sub)}
'''

MONO_FONT = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500;700&display=swap">\n'


RBX_JS = ('<script>(function(){[].forEach.call(document.querySelectorAll(".rbx-in"),function(w){'
          'var i=w.querySelector("input"),x=w.querySelector(".rbx-x");if(!i||!x)return;'
          'function s(){x.hidden=!i.value;}i.addEventListener("input",s);'
          'x.addEventListener("click",function(){i.value="";s();i.dispatchEvent(new Event("input",{bubbles:true}));i.focus();});s();});})();</script>')


def rules_entry(where, on_page=False):
    """The rulebook search box (plan 1: header, one line, search; no fixed categories)."""
    if not RULES:
        return ''
    n = len(RULES['terms']) + len(PEOPLE)
    hd = f'<div class="rbx-hd"><b>RULES</b><span class="mono">{n} ENTRIES · 増えていきます</span></div><p class="rbx-lead">F1の用語・ルール・人物を、言葉で引く辞典。</p>'
    if on_page:
        return (f'<div class="rbx">{hd}<div class="rbx-f" role="search"><span class="rbx-in"><input id="rb-q" type="search" placeholder="例：降格、ハジャー" aria-label="用語とルールを検索" autocomplete="off"><button type="button" class="rbx-x" aria-label="入力を消す" hidden>×</button></span>'
                f'<button type="button" class="go" id="rb-go">検索</button></div><p class="rbx-cnt mono" id="rb-count">{n} ENTRIES</p>'
                f'<button type="button" id="rb-deep" hidden style="font:inherit;font-size:13px;font-weight:700;margin:6px 0 0;padding:7px 12px;border:1px solid var(--line);border-radius:10px;background:none;color:var(--ink);cursor:pointer">説明文の中も探す</button></div>' + RBX_JS)
    return (f'<div class="rbx">{hd}<form action="/deep/rules/" method="get" role="search"><span class="rbx-in"><input type="search" name="q" placeholder="例：降格、ハジャー" aria-label="F1の用語・ルールを調べる"><button type="button" class="rbx-x" aria-label="入力を消す" hidden>×</button></span>'
            f'<button type="submit" class="go" data-track="click/rules-entry/{where}">検索</button></form>'
            f'<a class="rbx-all" href="/deep/rules/" data-track="click/rules-entry/{where}/all">すべての用語を見る →</a></div>' + RBX_JS)


def rb_url(tid):
    """Each rulebook entry has its own page (owner's request, 9 Oct 2026): /deep/rules/<id>/ (people: person-<id>)."""
    return f'/deep/rules/{tid}/'


RBP_CSS = '''
.rbl{display:block;border-bottom:1px solid var(--line);padding:14px 0;color:var(--ink);text-decoration:none}
.rbl:hover .rb-t b{text-decoration:underline;text-underline-offset:3px}
.rbl .rb-s::after{content:"詳しく →"}
.rb-t small{font-size:12px}
.rb-al{font-size:12.5px}
.rbp-eyebrow{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;margin:18px 0 0;font-size:13px;color:var(--muted)}
.rbp-eyebrow a{font-size:12.5px;border:1px solid var(--line);border-radius:999px;padding:1px 11px;text-decoration:none;color:var(--ink);background:var(--surface)}
.rbp h1{margin:10px 0 4px}
.rbp-al{font-size:13.5px;color:var(--muted);margin:0 0 14px}
.rbp-short{font-size:18px;line-height:1.85;font-weight:700;margin:0 0 18px;padding:14px 16px;border-left:4px solid var(--clay);background:var(--surface);border-radius:0 12px 12px 0}
.rbp-body p{font-size:16px;line-height:2;margin:0 0 14px}
.rb-early{margin:4px 0 20px;padding:10px 12px;border:1px solid var(--line);border-radius:12px;background:var(--surface)}.rb-early>small{display:block;font-size:11.5px;font-weight:800;color:var(--clay);margin:0 0 4px}.rb-early-n{display:block;font-size:14.5px;line-height:1.6;font-weight:700;color:var(--ink);text-decoration:none;margin:0 0 8px}.rb-early-n em{display:block;font-style:normal;font-size:11.5px;font-weight:700;color:var(--muted)}.rbp-body .rb-mid{margin:6px 0 18px}.rb-honda{margin:10px 0 4px}
.rbp .rb-h{font-size:12.5px;margin:22px 0 6px}
.rbp-body h2.rbp-sh{font-size:17px;font-weight:800;line-height:1.5;margin:26px 0 8px;padding-left:10px;border-left:3px solid var(--clay)}
.rbp-body h2.rbp-sh:first-child{margin-top:6px}
.rb-srcbox{margin:22px 0 4px}
.rbp .rb-team{margin:10px 0 0}.rbp .rb-team a{font-size:15px;font-weight:700;color:var(--ink)}
.rbp .rb-mate{margin:6px 0 0;font-size:14.5px;color:var(--ink-2)}.rbp .rb-mate a{font-weight:700;color:var(--ink)}
.rb-srcbox summary{cursor:pointer;font-size:12.5px;font-weight:700;letter-spacing:.1em;color:var(--muted);padding:6px 0}
.rbp ul.rb-src{margin:6px 0 0}
.rbp ul.rb-src li{font-size:13px;line-height:1.7;padding:3px 0}
.rbp ul.rb-src a::before{content:none}
.rbp ul.rb-src a{color:var(--ink-2);text-decoration-color:var(--line)}
.rbp ul.rb-src small{display:block;color:var(--muted);font-size:12px}
.rbp .rb-ex li{font-size:15px}
.rb-reads small{display:inline-block;margin-right:6px;font-size:11px;font-weight:800;letter-spacing:.08em;color:var(--muted)}
.rbp .rb-see a{font-size:14px;padding:3px 13px}
.rbp-back{display:inline-block;margin:22px 0 0;font-size:14px;font-weight:700}
.rbp .rb-checked{margin-top:18px}
'''

PU_JS = '''<script>(function(){var t=document.getElementById('pu-tool');if(!t)return;var sels=[].slice.call(t.querySelectorAll('select')),out=document.getElementById('pu-out');
function calc(){var p=0;sels.forEach(function(s){p+=+s.value;});
out.innerHTML=p===0?'降格なし<small>どの部品も上限の中です。</small>':(p>15?'最後尾からのスタート<small>合計'+p+'グリッド。15を超えるので、数に関係なく最後尾です。</small>':p+'グリッド降格<small>予選で決まった位置から、'+p+'グリッド後ろに下がります。</small>');}
sels.forEach(function(s){s.addEventListener('change',calc);});calc();})();</script>'''


def _rb_titles():
    titles = {}
    for D in DEEPS:
        titles[f'/deep/{D["slug"]}/'] = 'DEEP GRID ' + deep_no(D) + ' ' + D['title']
    ldir = os.path.join(ROOT, 'lens')
    for fn in os.listdir(ldir):
        if fn.endswith('.json'):
            L = load(os.path.join('lens', fn))
            if L and L.get('slug') and not L.get('draft'):
                titles[f'/lens/{L["slug"]}/'] = f'{L.get("gpLabel", "コラム")}：{L["title"]}'
    return titles


SEO = None


def _seo(tid):
    global SEO
    if SEO is None:
        SEO = {k: v for k, v in (load('deep/seo.json', {}) or {}).items() if not k.startswith('_')}
    return (SEO.get(tid) or {}).get('title')


def _heads(body):
    """「## 」 headings of a body, without （…）, years and long ones: the questions a page answers, for its search title."""
    out = []
    for x in body or []:
        if isinstance(x, str) and x.startswith('## '):
            h = re.sub(r'（.*?）', '', x[3:]).strip()
            if h and not re.match(r'\d', h):
                out.append(h)
    return out


def term_title(t):
    """Search title of a term page (owner's OK, 13 Nov 2026): the first answered questions after 「意味と」."""
    hs = [h for h in _heads(t.get('body')) if len(h) <= 12 and '、' not in h][:2]
    hook = ('意味と' + '・'.join(hs)) if hs else '意味をやさしく解説'
    return f'{_seo(t["id"]) or t["term"] + "とは｜" + hook}｜F1用語・ルール辞典｜F1グリッドウォーク'


def person_title(p):
    """Search title of a person page (owner's OK, 13 Nov 2026): nickname, what they do, and what the page answers."""
    org = re.sub(r'（.*?）', '', p.get('org', '')).strip()
    nick = next((a for a in p.get('aliases', []) if len(a) <= 3 and re.fullmatch(r'[ァ-ヴー]+', a) and a not in p['name']), '')
    nick = f'（{nick}）' if nick else ''
    hs = _heads(p.get('body'))
    role = p.get('role', '')
    if 'ドライバー' in role and 'エンジニア' not in role:
        hook = ('国籍・生年月日・カーナンバー' if 'プロフィール' in hs else 'プロフィール・経歴') + f'（{org}）'
    else:
        r = re.sub(r'（.*?）', '', role).strip()
        if len(r) > 20 and '兼' in r and len(r.split('兼')[-1]) <= 20:
            r = r.split('兼')[-1]
        r = r if len(r) <= 22 else r[:21] + '…'
        extra = next((h for h in hs if h not in ('経歴', 'プロフィール') and len(h) <= 12 and h[:4] not in r), '')
        hook = f'{r}（{org}）・経歴' + (f'・{extra}' if extra else '')
    return f'{_seo("person-" + p["id"]) or p["name"] + nick + "とは｜" + hook}｜F1人物辞典｜F1グリッドウォーク'


def _rb_page(R, tid, kind, name, cat, al, short, inner, used, ld_term, desc_title, og=None, seo=None, tail=None):
    """One rulebook entry page."""
    url = SITE + rb_url(tid)
    crumbs = ('<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/deep/">DEEP GRID</a> › '
              f'<a href="/deep/rules/">ルールブック</a> › {e(name)}</nav>')
    same = ''
    body = (crumbs + '<div class="dg rbp">'
            f'<div class="dg-top"><div class="dg-label"><b>DEEP GRID<i>RULES</i></b><span>{DEEP_COPY}</span></div></div>'
            f'<p class="rbp-eyebrow"><span>F1用語・ルール辞典</span><a href="/deep/rules/?c={quote(cat)}">{e(cat)}</a></p>'
            f'<h1>{e(name)}</h1>' + (f'<p class="rbp-al">{e(al)}</p>' if al else '')
            + f'<p class="rbp-short">{e(short)}</p>' + inner
            + rules_entry('term')
            + f'<a class="rbp-back" href="/deep/rules/">← ルールブックの一覧へ（{len(R["terms"]) + len(PEOPLE)}項目）</a>'
            + '</div>')
    if used:
        body += term_assets(used)
    crumbs_ld = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'F1 Grid Walk', 'item': SITE + '/'},
        {'@type': 'ListItem', 'position': 2, 'name': 'DEEP GRID', 'item': SITE + '/deep/'},
        {'@type': 'ListItem', 'position': 3, 'name': 'ルールブック', 'item': SITE + '/deep/rules/'},
        {'@type': 'ListItem', 'position': 4, 'name': name, 'item': url}]}
    head = (MONO_FONT + f'<style>{DEEP_CSS}{RULES_CSS}{RULES_ENTRY_CSS}{RBP_CSS}</style>\n' + ld(crumbs_ld) + ld(ld_term))
    desc = re.sub(r'\s+', ' ', seo or short)
    if tail and kind == 'person':  # owner, 3 Dec 2026: the newest news leads the snippet, a short profile follows
        write(f'deep/rules/{tid}/index.html', page(desc_title, tail, url, body, head, og_image=og))
        return  # 'seo': a search snippet that starts with the profile (owner's OK, 29 Nov 2026)
    desc = (desc if len(desc) <= 110 else desc[:108] + '…') + (tail if tail else ' F1人物辞典：経歴と最近の発言を、2026年の報道からまとめています。' if kind == 'person'
                                                              else ' F1の用語とルールを、2026年の規則と今季の実例でやさしく解説。')
    write(f'deep/rules/{tid}/index.html', page(desc_title, desc, url, body, head, og_image=og))


GD_TERMS = {  # term pages that point to the newest race-analysis page, and what to look at there (owner, 25 Nov 2026)
    **dict.fromkeys(['tyre-compounds', 'degradation', 'stint', 'tyre-cliff', 'pit-window', 'undercut', 'overcut', 'starting-tyre', 'used-tyres'], 'タイヤとスティント'),
    **dict.fromkeys(['pit-stop', 'pit-lane', 'pit-loss', 'in-out-lap', 'sc-pit-stop'], 'ピットとタイヤ'),
    **dict.fromkeys(['safety-car', 'safety-car-restart'], 'セーフティカーの前後の順位と差'),
    **dict.fromkeys(['gap-interval', 'lapped-car'], 'トップとの差'),
    **dict.fromkeys(['fastest-lap', 'flying-lap'], 'ラップタイム'),
    'speed-trap': '最大計測速度', 'time-penalty': 'ペナルティのあった周',
}


def latest_gd(max_days=14):
    """The newest race-analysis page within two weeks of its race: (slug, GP name, {katakana surname: code})."""
    best = None
    for slug, x in GPS.items():
        f = os.path.join(ROOT, 'gpdata', f'{slug}.html')
        if os.path.exists(f) and (best is None or x['date'] > best[1]['date']):
            best = (slug, x, f)
    if not best or (RUN_NOW - best[1]['date']).days > max_days:
        return None
    codes = dict((n, a) for a, n in re.findall(r'"a":"([A-Z]{3})","n":"([^"]+)"', open(best[2], encoding='utf-8').read()))
    return best[0], best[1]['gp'], codes


def gd_go(href, small, big, track):
    return (f'<style>{GD_GO_CSS}</style><a class="gd-go" href="{href}" data-track="{track}"><small>{e(small)}</small>'
            f'<b>{e(big)}</b><span>1周ごとの順位、トップとの差、ペース、タイヤ →</span></a>')


def build_rules():
    if not RULES:
        return []
    R = RULES
    url = SITE + '/deep/rules/'
    name = {t['id']: t['term'] for t in R['terms']}
    name.update({'person-' + p['id']: p['name'] for p in PEOPLE})
    by_cat = {}
    for t in sorted(R['terms'], key=lambda t: t['term']):
        by_cat.setdefault(t['cat'], []).append(t)
    titles = _rb_titles()
    items, search, sm, idx = [], {}, [], {}
    term_set = {'@type': 'DefinedTermSet', 'name': R['title'], 'url': url}
    for t in sorted(R['terms'], key=lambda t: (R['cats'].index(t['cat']), t['term'])):
        tid = t['id']
        keys = ' '.join(x['t'] for x in t.get('examples', []))
        search[tid] = ' '.join([re.sub(r'^## ', '', x) for x in t.get('body', [])] + [keys])  # example headlines moved here from data-k (page weight, 20 Nov 2026)
        al = '・'.join([x for x in t.get('aliases', []) if not re.fullmatch(r'[ぁ-ゟー]+', x)][:4])
        idx[tid] = [t['term'], '|'.join([t['term']] + t.get('aliases', [])), '|'.join(t.get('words', [])), '']  # names in idx.json, not in the page (21 Nov 2026)
        items.append(f'<a class="rb rbl" id="{e(tid)}" href="{rb_url(tid)}" data-c="{e(t["cat"])}">'
                     f'<span class="rb-t"><b>{e(t["term"])}</b><small>{e(t["cat"])}</small></span>'
                     + (f'<span class="rb-al">{e(al)}</span>' if al else '') +
                     f'<span class="rb-s">{e(t["short"])}</span></a>')
        # the entry page
        used = {tid}
        # a body line starting with "## " is a small heading (owner's OK, 21 Oct 2026): lets long entries be scanned
        bp = [(f'<h2 class="rbp-sh">{e(p[3:].strip())}</h2>' if p.startswith('## ') else f'<p>{link_terms(e(p), used)}</p>') for p in t['body']]
        # 次の1本: search visitors read the opening and leave (sessions, Dec 2026); right after the first paragraph,
        # 3 related terms and the newest news, so the next page is in reach before the long text
        rel_ = [s for s in (t.get('see') or []) if s in name][:3]
        rel_ += [x['id'] for x in by_cat.get(t['cat'], []) if x['id'] != tid and x['id'] not in rel_][:3 - len(rel_)]
        nw_ = term_news(t, ALLARTS)[:1]
        early = ''
        if rel_ or nw_:
            early = '<div class="rb-early"><small>次の1本</small>'
            for a in nw_:
                d_ = when(a).astimezone(JST)
                early += (f'<a class="rb-early-n" href="/news/{e(a["id"])}/" data-track="click/term-next/{e(tid)}/news">'
                          f'<em>最新ニュース · {d_.month}/{d_.day}</em>{e(a["title"])}</a>')
            if rel_:
                early += '<div class="rb-see">' + ''.join(f'<a href="{rb_url(s)}" data-track="click/term-next/{e(tid)}/term">{e(name.get(s, s))}</a>' for s in rel_) + '</div>'
            early += '</div>'
        i_ = next((i for i, p in enumerate(t['body']) if not p.startswith('## ')), None)
        if i_ is not None and early:
            bp.insert(i_ + 1, early)
        b = '<div class="rbp-body">' + ''.join(bp) + '</div>'
        if t.get('tool') == 'pu':
            opts = '<option value="0">なし・上限内</option><option value="10">初めて超えた（+10）</option><option value="5">2回目以降（+5）</option>'
            rows = ''.join(f'<label>{e(p)}<select aria-label="{e(p)}">{opts}</select></label>' for p in ['エンジン（ICE）', 'ターボ', 'MGU-K', 'バッテリー（ES）', '制御電子機器（CE）'])
            b += PU_TOOL.format(rows=rows) + PU_JS
        if not tid.startswith('circuit-'):  # circuit names come up in many hooks for other reasons
            b += rb_follow_box([x for x in _kw_names([t['term']] + t.get('aliases', [])) if len(x) >= 3], track=f'term/{tid}')
        lg = latest_gd() if tid in GD_TERMS else None
        if lg:
            b += gd_go(f'/gp/{lg[0]}/data/', f'DATA · {lg[1]}の決勝で見る', f'{GD_TERMS[tid]}を図で見る', f'click/term/{tid}/gpdata')
        b += rb_news_box(f'「{t["term"]}」が出てくる最新ニュース', term_news(t, ALLARTS), f'term/{tid}/news')
        if t.get('rule'):
            b += f'<div class="rb-h">規則</div><span class="rb-rule">FIA {e(t["rule"])}</span>'
        b += f'<!--reads:{tid}-->'  # filled by add_term_reads() once every column and STORY is written
        if t.get('examples'):
            b += '<div class="rb-h">今季の実例・関連記事</div><ul class="rb-ex">' + ''.join(f'<li><a href="{e(x["u"])}">{e(x["t"])}</a></li>' for x in t['examples']) + '</ul>'
        if t.get('see'):
            b += '<div class="rb-h">あわせて読む</div><div class="rb-see">' + ''.join(f'<a href="{rb_url(s)}">{e(name.get(s, s))}</a>' for s in t['see'] if s in name) + '</div>'
        others = [x for x in by_cat.get(t['cat'], []) if x['id'] != tid and x['id'] not in (t.get('see') or [])][:12]
        if others:
            b += f'<div class="rb-h">「{e(t["cat"])}」のほかの用語</div><div class="rb-see">' + ''.join(f'<a href="{rb_url(x["id"])}">{e(x["term"])}</a>' for x in others) + '</div>'
        if t.get('src'):  # each entry's own sources, linked, on its page (owner's OK, 21 Oct 2026); "note" says what it supports
            b += (f'<details class="rb-srcbox"><summary>主な出典（{len(t["src"])}件）</summary><ul class="rb-ex rb-src">' + ''.join(
                f'<li><a href="{e(x["url"])}" target="_blank" rel="noopener">{e(x["name"])}：{e(x["title"])} ↗</a>'
                + (f'<small>{e(x["note"])}</small>' if x.get('note') else '') + '</li>' for x in t['src']) + '</ul></details>')
        chk = t.get('checked') or R['checked']
        b += f'<p class="rb-checked">規則の中身は {e(chk)} 時点で確認しています。</p>'
        used.discard(tid)
        ld_term = {'@context': 'https://schema.org', '@type': 'DefinedTerm', 'name': t['term'], 'alternateName': t.get('aliases', [])[:4],
                   'description': t['short'], 'url': SITE + rb_url(tid), 'inDefinedTermSet': term_set, 'inLanguage': 'ja'}
        main = re.sub(r'（.*?）', '', t['term']).strip() or t['term']
        og = rules_og(tid, main + 'とは', t['cat'], t['short'])
        if og:
            ld_term['image'] = og
        _rb_page(R, tid, 'term', t['term'], t['cat'], al, t['short'], b, used, ld_term,
                 term_title(dict(t, id=tid)), og)
        sm.append((SITE + rb_url(tid), chk + 'T09:00:00+09:00', None, '0.6'))
    for p in PEOPLE:
        tid = 'person-' + p['id']
        keys = ' '.join([p['role'], p['org']] + p.get('words', []))
        al = '・'.join([x for x in [p.get('en', '')] + p.get('aliases', []) if x][:3])
        idx[tid] = [p['name'], '|'.join(x for x in [p['name'], p.get('en', ''), p.get('kana', '')] + p.get('aliases', []) if x), '', keys]
        items.append(f'<a class="rb rbl" id="{e(tid)}" href="{rb_url(tid)}" data-c="人物">'
                     f'<span class="rb-t"><b>{e(p["name"])}</b><small>人物</small></span>'
                     + (f'<span class="rb-al">{e(al)}</span>' if al else '') +
                     f'<span class="rb-s">{e(p["short"])}</span></a>')
        # the person's page as a fan's way in (owner's OK, 22 Oct 2026): reading first, then team, news, people around them
        b = f'<div class="rb-h" style="margin-top:0">肩書き</div><span class="rb-rule">{e(p["role"])}（{e(p["org"])}）</span>'
        if p['id'] in HRC_HANDOVER:
            # the HRC presidency change sent 140+ readers a day to these two pages (Yahoo/Bing, 16 Dec 2026) and they
            # asked about the people, not the season: the outgoing president's own words and his successor
            for lb, u, t, sub in HRC_HANDOVER[p['id']]:
                if os.path.exists(os.path.join(ROOT, u.strip('/'), 'index.html')):
                    b += (f'<a class="hubbox rb-honda" href="{u}" data-track="click/person-hrc/{e(p["id"])}/{e(u.strip("/").split("/")[-1])}">'
                          f'<small>{e(lb)}</small><b>{e(t)}</b><span>{e(sub)}</span></a>')
        elif p['id'] in HONDA_PU_PEOPLE and os.path.exists(os.path.join(ROOT, 'storyline', 'aston-honda-2026', 'index.html')):
            # Honda people were the top entry pages for days but few went on (GoatCounter, 10-13 Dec 2026); the year
            # in one place, right under the title (owner's choice, 14 Dec 2026)
            b += (f'<a class="hubbox rb-honda" href="/storyline/aston-honda-2026/" data-track="click/person-honda/{e(p["id"])}">'
                  f'<small>ホンダの1年 · STORYLINE</small><b>アストンマーティン・ホンダの苦戦</b>'
                  f'<span>2026年の報道を、最初から順に読む →</span></a>')
        tk = next((k for k, t in TEAMS_ALL.items() if t.get('name') and t['name'] in p.get('org', '')), None)
        if tk and os.path.exists(os.path.join(ROOT, 'teams', tk, 'index.html')):
            b += f'<p class="rb-team"><a href="/teams/{e(tk)}/" data-track="click/person/{e(p["id"])}/team">{e(TEAMS_ALL[tk]["name"])}の記事を、まとめて読む →</a></p>'
        if tk and p.get('role') == 'ドライバー':
            mates = [x for x in team_people(tk)[0] if x['id'] != p['id']]
            if mates:
                b += ('<p class="rb-mate">チームメイト：' + '、'.join(f'<a href="/deep/rules/person-{e(x["id"])}/" data-track="click/person/{e(p["id"])}/mate">{e(x["name"])} →</a>' for x in mates) + '</p>')
            engs = engineers_of(p)
            if engs:  # the voice on the radio (owner's OK, 23 Oct 2026)
                b += ('<p class="rb-mate">レースエンジニア：' + '、'.join(f'<a href="/deep/rules/person-{e(x["id"])}/" data-track="click/person/{e(p["id"])}/engineer">{e(x["name"])} →</a>' for x in engs) + '</p>')
        if 'エンジニア' in p.get('role', '') and p.get('role') != 'ドライバー':
            drv = [d for d in PEOPLE if d.get('role') == 'ドライバー' and p in engineers_of(d)]
            if drv:
                b += ('<div style="margin:12px 0;padding:12px 14px;border-radius:12px;background:#1F2420;color:#fff">'
                      '<p style="margin:0;font-size:12px;font-weight:800;opacity:.8">担当ドライバー</p>'
                      + ''.join(f'<a style="display:block;color:#fff;font-size:18px;font-weight:900;text-decoration:none;margin-top:4px" href="/deep/rules/person-{e(d["id"])}/" data-track="click/person/{e(p["id"])}/driver">{e(d["name"])}のページ（近況・うわさ）→</a>' for d in drv)
                      + '<a style="display:inline-block;margin-top:8px;color:#FFEE9A;font-size:12.5px;font-weight:700" href="/drivers/engineers/" data-track="click/person/engineers">レースエンジニア一覧 →</a></div>')
        is_drv = 'ドライバー' in p.get('role', '') and 'エンジニア' not in p.get('role', '')
        b += rb_follow_box([p['name']] + [a for a in (p.get('aliases') or []) if len(a) >= 3], ppl_id=p['id'], track=f'person/{p["id"]}')
        lg = latest_gd() if is_drv else None
        code = next((c for n, c in (lg[2].items() if lg else []) if p['name'].endswith(n)), None)
        if code:
            b += gd_go(f'/gp/{lg[0]}/data/?drivers={code}', f'DATA · {lg[1]}の決勝', f'{p["name"]}のレースを図で見る', f'click/person/{p["id"]}/gpdata')
        if is_drv:
            b += driver_fan_block(p)  # fan page for drivers: news first, then the profile (owner, 27 Oct 2026)
        pn_ = [] if is_drv else [a for a in person_news(p, ALLARTS, n=20) if a.get('kind', 'news') in ('news', 'tech')][:5]
        b += rb_news_box(f'{p["name"]}の最新ニュース', pn_, f'person/{p["id"]}/news', cards=3)  # moved up from the bottom (owner's OK, 17 Nov 2026)
        if not is_drv:
            b += f'<!--story1:{tid}-->'  # this person's newest STORY right under the news (filled by add_term_reads, 29 Nov 2026)
        pu = {tid}  # never link the person's own name on their own page (column desk, 24 Oct 2026)
        if p.get('body'):  # longer text, e.g. 「## 経歴」 (column desk request, owner's OK, 24 Oct 2026)
            b += ('<div class="rb-h">プロフィール・経歴</div>' if is_drv else '') + '<div class="rbp-body" style="margin-top:22px">' + ''.join(
                (f'<h2 class="rbp-sh">{e(x[3:].strip())}</h2>' if x.startswith('## ') else f'<p>{body_links(x, pu)}</p>')
                + (f'<!--mid:{tid}-->' if i == next((j for j, y in enumerate(p['body']) if not y.startswith('## ')), -1) else '')
                for i, x in enumerate(p['body'])) + '</div>'
        # 次に読む: search visitors read one page and leave (sessions, 4-5 Dec 2026). At the end of the profile, offer
        # this person's STORY / newest pieces, else their team, driver or teammates (filled by add_term_reads)
        nx = []
        if tk and os.path.exists(os.path.join(ROOT, 'teams', tk, 'index.html')):
            nx.append(('チーム', f'/teams/{tk}/', f'{TEAMS_ALL[tk]["name"]}の記事を、まとめて読む'))
        if 'エンジニア' in p.get('role', '') and p.get('role') != 'ドライバー':
            nx += [('担当ドライバー', f'/deep/rules/person-{d["id"]}/', f'{d["name"]}のページ（近況・うわさ）') for d in PEOPLE
                   if d.get('role') == 'ドライバー' and p in engineers_of(d)][:2]
        if tk and p.get('role') == 'ドライバー':
            nx += [('チームメイト', f'/deep/rules/person-{x["id"]}/', f'{x["name"]}のページ') for x in team_people(tk)[0] if x['id'] != p['id']][:1]
        NEXT_EXTRA[tid] = nx
        b += f'<!--next:{tid}-->'
        if not is_drv:
            b += f'<!--reads:{tid}-->'
        app = [u for u in p.get('appears', []) if u in titles]
        if app:
            b += '<div class="rb-h">登場する記事</div><ul class="rb-ex">' + ''.join(f'<li><a href="{e(u)}">{e(titles[u])}</a></li>' for u in app) + '</ul>'
        b += f'<!--peers:{tid}-->'
        if p.get('sources'):
            b += (f'<details class="rb-srcbox"><summary>出典（肩書きの確認・{len(p["sources"])}件）</summary><ul class="rb-ex rb-src">' + ''.join(
                f'<li><a href="{e(x["url"])}" target="_blank" rel="noopener">{e(x["name"])}：{e(x["title"])} ↗</a></li>' for x in p['sources']) + '</ul></details>')
        b += f'<p class="rb-checked">{e(p.get("checked", ""))} に確認</p>'
        ld_p = {'@context': 'https://schema.org', '@type': 'Person', 'name': p['name'], 'alternateName': p.get('en', ''), 'jobTitle': p['role'],
                'worksFor': {'@type': 'Organization', 'name': p['org']}, 'url': SITE + rb_url(tid), 'description': p['short']}
        og = rules_og(tid, p['name'], '人物', f'{p["role"]}（{p["org"]}）', 'F1人物辞典')
        pu.discard(tid)
        # the newest news about this person goes into the search snippet and the sitemap date, so a search
        # for「名前 ニュース」finds a page that says it is up to date (preview, 3 Dec 2026)
        nms = [x for x in [p['name'], p['name'].split('・')[-1]] + (p.get('aliases') or []) if len(x) >= 2]
        nw = next((a for a in person_news(p, ALLARTS, n=80) if a.get('kind', 'news') in ('news', 'tech') and any(x in a['title'] or x in a.get('summary', '')[:90] for x in nms)), None)  # named in the headline or the first lines
        # a newer rumour whose headline names this person goes in instead, and says it is one: 角田 showed 11/28 in search
        # all through December because every later story was filed as うわさ (owner's OK, 25 Dec 2026)
        ru = next((a for a in person_news(p, ALLARTS, n=80) if a.get('kind') == 'rumor' and a.get('cat') == 'うわさ' and p['id'] in people_in(a['title'])[:1]), None)
        if ru and re.search(r'身長|体重|体格|けが|怪我|負傷|健康|病気|入院', ru['title']):
            ru = None  # never a rumour about someone's body or health; the confirmed news stays
        is_ru = bool(ru and (not nw or when(ru) - when(nw) > timedelta(days=14)))  # confirmed news wins unless it is old
        if is_ru:
            nw = ru
        tail, lm = None, (p.get('checked') or R['checked']) + 'T09:00:00+09:00'
        if nw:  # every person with a headline about them (owner, 3 Dec 2026)
            d = when(nw).astimezone(JST)
            t = re.sub(r'\s+', ' ', nw['title']).strip()
            if is_ru:  # 「決定は週内」 is out of date a week later, but the snippet stays: leave such parts out
                keep = [x for x in t.split(' ') if not re.search(r'週内|今週|来週|数日|近日|明日|今日|きょう|あす|年内', x)]
                t = ' '.join(keep) or t
            sm_ = re.sub(r'\s+', ' ', nw.get('summary', '')).strip()
            sm_ = sm_ if len(sm_) <= 70 else sm_[:68] + '…'
            org_ = re.sub(r'（.*?）', '', p.get('org', '')).strip()
            tail = f'【{"うわさ" if is_ru else "最新ニュース"} {d.month}/{d.day}】{t}。{sm_} ｜{p["name"]}（{org_}）のプロフィールと最新ニュースをまとめています。'
            lm = max(lm, when(nw).astimezone(JST).isoformat(timespec='seconds'))
        _rb_page(R, tid, 'person', p['name'], '人物', al, p['short'], b, pu, ld_p,
                 person_title(p), og, seo=p.get('seo'), tail=tail)
        sm.append((SITE + rb_url(tid), lm, None, '0.5'))
    # remove pages of entries that no longer exist
    rdir = os.path.join(ROOT, 'deep', 'rules')
    keep = set(name) | {'sources'}
    for d in os.listdir(rdir):
        if os.path.isdir(os.path.join(rdir, d)) and d not in keep and os.path.exists(os.path.join(rdir, d, 'index.html')):
            os.remove(os.path.join(rdir, d, 'index.html'))
            try: os.rmdir(os.path.join(rdir, d))
            except OSError: pass
    write('deep/rules/search.json', json.dumps(search, ensure_ascii=False, separators=(',', ':')) + '\n')
    write('deep/rules/idx.json', json.dumps(idx, ensure_ascii=False, separators=(',', ':')) + '\n')
    # logo mini-game: daily rule quiz (owner's choice, 13 Oct 2026). Small file: id, name, cat, short.
    # Entries whose short text gives away the name (or an alias) are left out.
    quiz = []
    for t in R['terms']:
        nm = re.sub(r'（[^）]*）', '', t['term']).strip()
        words = [nm, t['term']] + [a for a in (t.get('aliases') or []) if len(a) >= 2]
        sh = t.get('short') or ''
        if not sh or any(w and w in sh for w in words):
            continue
        quiz.append({'id': t['id'], 'n': nm, 'c': t['cat'], 's': sh})
    write('deep/rules/quiz.json', json.dumps({'terms': quiz}, ensure_ascii=False, separators=(',', ':')) + '\n')
    sugg = ''.join(f'<button type="button">{e(w)}</button>' for w in ['降格', 'DRS', 'ハジャー', '折原', 'ADUO'])
    body = ('<nav class="crumbs"><a href="/">トップ</a> › <a href="/deep/">DEEP GRID</a> › ルールブック</nav><div class="dg">'
            f'<div class="dg-top"><div class="dg-label"><b>DEEP GRID<i>RULES</i></b><span>{DEEP_COPY}</span></div></div>'
            f'<h1>{e(R["title"])}</h1><p class="dg-dek">{e(R["dek"])}</p>'
            + rules_entry('rules', on_page=True)
            + f'<div class="rb-none" id="rb-none">見つかりませんでした。<span style="display:none"><br>もしかして：<span id="rb-maybe"></span></span><br>こんな言葉はどうですか：<br>{sugg}</div>'
            + '<div class="rb-list">' + ''.join(items) + '</div>' +
            f'<p class="rb-checked" style="margin-top:18px">規則の中身は {e(R["checked"])} 時点で確認しています。FIAが規則を変えたときは、ここを直して日付を更新します。</p>'
            f'<div class="dg-end"><h2><span class="k">SOURCES</span>出典</h2><p class="rb-checked">説明は、FIAの規則と各国の報道（{len(R.get("sources", []))}件）で確かめています。 <a href="/deep/rules/sources/">出典の一覧を見る →</a></p></div></div>' + RULES_JS)
    src_body = ('<nav class="crumbs"><a href="/">トップ</a> › <a href="/deep/">DEEP GRID</a> › <a href="/deep/rules/">ルールブック</a> › 出典</nav><div class="dg">'
                f'<h1>ルールブックの出典</h1><p class="dg-dek">F1用語・ルール辞典の説明を確かめるのに使った資料です（{len(R.get("sources", []))}件）。</p>'
                '<ol class="dg-src">' + ''.join(f'<li><a href="{e(s["url"])}" target="_blank" rel="noopener">{e(s["name"])}</a> <small>{e(s["title"])}</small></li>' for s in R.get('sources', []))
                + '</ol><a class="rbp-back" href="/deep/rules/">← ルールブックの一覧へ</a></div>')
    write('deep/rules/sources/index.html', page('ルールブックの出典｜F1用語・ルール辞典｜F1グリッドウォーク', 'F1グリッドウォークのF1用語・ルール辞典で使った資料の一覧。', SITE + '/deep/rules/sources/',
                                                 src_body, f'<meta name="robots" content="noindex,follow">\n<style>{DEEP_CSS}{RBP_CSS}</style>\n', og_type='website'))
    head = MONO_FONT + f'<style>{DEEP_CSS}{RULES_CSS}{RULES_ENTRY_CSS}{RBP_CSS}</style>\n' + ld({
        '@context': 'https://schema.org', '@type': 'DefinedTermSet', 'name': R['title'], 'description': R['dek'], 'url': url, 'inLanguage': 'ja',
        'hasDefinedTerm': [{'@type': 'DefinedTerm', 'name': t['term'], 'url': SITE + rb_url(t['id'])} for t in R['terms']]})
    write('deep/rules/index.html', page('F1用語・ルール辞典 2026｜意味をやさしく解説｜F1グリッドウォーク',
                                         f'グリッド降格、オーバーテイクモード、セーフティカー、タイヤの種類……F1の用語とルールの意味を、2026年の規則と今季の実例でやさしく解説。{len(R["terms"])}語と人物を、言葉を入れて検索できます。', url, body, head, og_type='website'))
    return [(url, R['checked'] + 'T09:00:00+09:00', 'weekly', '0.8')] + sm



def top_rules_slot():
    """Top page: rulebook search box between 最新の記事 and ランキング (owner's request, 3 Oct 2026). Fills <!--pre:rules--> in index.html."""
    ip = os.path.join(ROOT, 'index.html'); src = open(ip, encoding='utf-8').read()
    blk = ('<style>' + RULES_ENTRY_CSS + '</style>' + MONO_FONT + rules_entry('top')) if RULES else ''
    out = re.sub(r'(<!--pre:rules-->).*?(<!--/pre:rules-->)', lambda m: m.group(1) + blk + m.group(2), src, count=1, flags=re.S)
    if out != src:
        open(ip, 'w', encoding='utf-8').write(out)


# ---- per-article share image (owner's request, 8 Oct 2026) -----------------------------------------
# news/<id>/og.png: the headline on the site's paper colour. Needs Pillow and the Noto CJK fonts;
# when either is missing the article simply keeps the site-wide og-image.png.
def _og_font(system, local):
    # the system Noto CJK font, or the Japanese subset kept on the reserve branch (tools/fonts/),
    # copied into .ogfonts/ by the update routine (ROUTINE.md 7b) when the system font is missing
    for f in (system, os.path.join(ROOT, '.ogfonts', local)):
        if os.path.exists(f):
            return f
    return system


OG_SERIF = _og_font('/usr/share/fonts/opentype/noto/NotoSerifCJK-Black.ttc', 'NotoSerifCJK-Black-JP-sub.otf')
OG_SANS = _og_font('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 'NotoSansCJK-Bold-JP-sub.otf')
OG_VER = 'og1'
OG_KC = {'primary': '#2E6B3A', 'news': '#4B5261', 'tech': '#1F5E8A', 'rumor': '#B0532C', 'fan': '#7A4A93', 'voice': '#2F7A72'}
OG_NOSTART = set('、。，．・：；？！」』）】〕〉》ー…‥ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎ々)]}%,.!?')
OG_NOEND = set('「『（【〔〈《([{')
_OG = {}


HERO_DEFAULT = ('#E8002D', '#F2F2F2', '#15151E')


def hero_img(rel_dir, text, teams):
    """Text-free 1200×675 image for Google (Discover asks for big images without text or logos; owner's OK, 20 Nov 2026).
    Team colours of the first team named in the text; drawn once and kept (the shape varies with the folder name).
    The og.png with the headline stays the image for X."""
    path = os.path.join(ROOT, rel_dir, 'hero.jpg')
    if not os.path.exists(path):
        try:
            from PIL import Image, ImageDraw
        except Exception:
            return None
        hits = sorted((text.find(t[f]), k) for k, t in teams.items() for f in ('name', 'en') if t.get(f) and t[f] in text)
        if not hits:  # no team named: the team of the first person named
            byname = {t.get('name'): k for k, t in teams.items()}
            hits = sorted((text.find(n), byname[q.get('org')]) for q in PEOPLE if q.get('org') in byname
                          for n in [q['name']] + [a for a in q.get('aliases', []) if len(a) >= 3] if n in text)
        t = teams.get(hits[0][1], {}) if hits else {}
        c1, c2 = t.get('c1', HERO_DEFAULT[0]), t.get('c2', HERO_DEFAULT[1])
        c3 = t.get('c3') or HERO_DEFAULT[2]
        if sum(int(c3[i:i + 2], 16) for i in (1, 3, 5)) > 300:  # keep the ground dark, so the white line shows
            c3 = HERO_DEFAULT[2]
        h = int(hashlib.md5(rel_dir.encode()).hexdigest(), 16)
        W, H = 1200, 675
        im = Image.new('RGB', (W, H), c3)
        d = ImageDraw.Draw(im, 'RGBA')
        tilt = 160 + h % 220
        off = (h >> 8) % 260
        d.polygon([(0, H - off), (W, H - off - tilt), (W, H - off - tilt + 230), (0, H - off + 230)], fill=c1)
        d.polygon([(0, H - off - 70), (W, H - off - tilt - 70), (W, H - off - tilt - 30), (0, H - off - 30)], fill=c2)
        pts = []
        for i in range(41):  # a racing line through the frame
            x = W * i / 40
            y = H * (0.30 + 0.18 * __import__('math').sin(i / 40 * 3.1 + (h % 7)) + 0.10 * (i / 40))
            pts.append((x, y))
        for wd, al in ((34, 60), (10, 150)):  # draw on its own layer, so the segments do not overlap into stripes
            lay = Image.new('L', (W, H), 0)
            ImageDraw.Draw(lay).line(pts, fill=al, width=wd, joint='curve')
            im.paste(Image.new('RGB', (W, H), 'white'), (0, 0), lay)
        sq, cols, rows = 26, 9, 5  # chequered corner
        for r in range(rows):
            for c in range(cols):
                if (r + c) % 2 == 0:
                    d.rectangle([W - (cols - c) * sq - 40, 40 + r * sq, W - (cols - c - 1) * sq - 40, 40 + (r + 1) * sq], fill=(255, 255, 255, 70))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        im.save(path, 'JPEG', quality=82, optimize=True)
    return f'{SITE}/{rel_dir}/hero.jpg'


def _og_tools():
    if 'ok' not in _OG:
        try:
            from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
            ok = os.path.exists(OG_SERIF) and os.path.exists(OG_SANS) and os.path.exists(os.path.join(ROOT, 'og-image.png'))
            if ok:
                _OG.update(Image=Image, Draw=ImageDraw, Font=ImageFont, Png=PngImagePlugin,
                           logo=Image.open(os.path.join(ROOT, 'og-image.png')).convert('RGB').crop((80, 62, 500, 172)))
            _OG['ok'] = ok
        except Exception:
            _OG['ok'] = False
    return _OG['ok']


def _og_wrap(d, text, font, w):
    lines, cur = [], ''
    for ch in text:
        t = cur + ch
        if not cur or d.textlength(t, font=font) <= w:
            cur = t
            continue
        if (ch in OG_NOSTART or cur[-1] in OG_NOEND) and len(cur) > 1:
            lines.append(cur[:-1])
            cur = cur[-1] + ch
        else:
            lines.append(cur)
            cur = ch
        cur = cur.lstrip('\u3000 ')
    if cur:
        lines.append(cur)
    return [l.rstrip('\u3000 ') for l in lines]


def article_og(a, k):
    """Write news/<id>/og.png when the headline changed; return its URL (or None to use the site image)."""
    src = a['source'] + ('\u3000' + a['region'] if a.get('region') else '')
    stamp = hashlib.sha1('|'.join((OG_VER, a['title'], src, k)).encode()).hexdigest()[:10]
    rel = f'news/{a["id"]}/og.png'
    p = os.path.join(ROOT, rel)
    url = f'{SITE}/{rel}?v={stamp}'
    if not _og_tools():
        # no fonts / PIL here: keep the card image already made, never fall back to the site image (26 Oct 2026)
        return url if os.path.exists(p) else None
    I = _OG['Image']
    try:
        if os.path.exists(p) and I.open(p).text.get('gw') == stamp:
            return url
    except Exception:
        pass
    try:
        F, W, H = _OG['Font'].truetype, 1200, 630
        im = I.new('RGB', (W, H), '#F3EFE6')
        d = _OG['Draw'].Draw(im)
        im.paste(_OG['logo'], (80, 52))
        fs, fk = F(OG_SANS, 26), F(OG_SANS, 22)
        sw = d.textlength(src, font=fs)
        kw = d.textlength(KIND[k], font=fk) + 28
        x = W - 80 - sw
        d.text((x, 92), src, font=fs, fill='#5B5F57')
        kx = x - 18 - kw
        d.rounded_rectangle((kx, 90, kx + kw, 128), radius=8, outline=OG_KC[k], width=2)
        d.text((kx + 14, 94), KIND[k], font=fk, fill=OG_KC[k])
        for size in (68, 62, 56, 50):
            f = F(OG_SERIF, size)
            lines = _og_wrap(d, a['title'], f, 1040)
            lh = int(size * 1.38)
            maxl = 330 // lh
            if len(lines) <= maxl:
                break
        if len(lines) > maxl:
            lines = lines[:maxl]
            l = lines[-1]
            while l and d.textlength(l + '…', font=f) > 1040:
                l = l[:-1]
            lines[-1] = l + '…'
        y0 = 200 + (340 - lh * len(lines)) // 2
        for i, l in enumerate(lines):
            d.text((80, y0 + i * lh), l, font=f, fill='#1F2420')
        d.rectangle((0, 560, W, H), fill='#1F2420')
        fb = F(OG_SANS, 26)
        d.text((80, 577), '世界のF1ニュースを、日本語で。', font=fb, fill='#F3EFE6')
        u = 'f1gridwalk.github.io'
        d.text((W - 80 - d.textlength(u, font=fb), 577), u, font=fb, fill='#E8946C')
        info = _OG['Png'].PngInfo()
        info.add_text('gw', stamp)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        im.quantize(colors=48, method=I.Quantize.MEDIANCUT).save(p, optimize=True, pnginfo=info)
        return url
    except Exception:
        return None


def rules_og(tid, head, tag, sub, right='F1用語・ルール辞典', rel=None, foot='F1の用語とルールを、やさしく。'):
    """deep/rules/<id>/og.png: the entry name and its one-line explanation (owner's request, 9 Oct 2026).
    Also used for STORY cards (rel='topics/<slug>/og.png'), so a shared STORY link shows its own title (2 Nov 2026)."""
    stamp = hashlib.sha1('|'.join(('rb1', head, tag, sub, right, foot)).encode()).hexdigest()[:10]
    rel = rel or f'deep/rules/{tid}/og.png'
    p = os.path.join(ROOT, rel)
    url = f'{SITE}/{rel}?v={stamp}'
    if not _og_tools():
        return url if os.path.exists(p) else None
    I = _OG['Image']
    try:
        if os.path.exists(p) and I.open(p).text.get('gw') == stamp:
            return url
    except Exception:
        pass
    try:
        F, W, H = _OG['Font'].truetype, 1200, 630
        clay = '#9E4E2B'
        im = I.new('RGB', (W, H), '#F3EFE6')
        d = _OG['Draw'].Draw(im)
        im.paste(_OG['logo'], (80, 52))
        fs, fk = F(OG_SANS, 26), F(OG_SANS, 22)
        sw = d.textlength(right, font=fs)
        kw = d.textlength(tag, font=fk) + 28
        x = W - 80 - sw
        d.text((x, 92), right, font=fs, fill='#5B5F57')
        kx = x - 18 - kw
        d.rounded_rectangle((kx, 90, kx + kw, 128), radius=8, outline=clay, width=2)
        d.text((kx + 14, 94), tag, font=fk, fill=clay)
        for size in (76, 68, 60, 52):
            f = F(OG_SERIF, size)
            lines = _og_wrap(d, head, f, 1040)
            if len(lines) <= 2:
                break
        lines = lines[:2]
        lh = int(size * 1.3)
        fsub = F(OG_SANS, 30)
        sl = _og_wrap(d, sub, fsub, 1040)
        if len(sl) > 2:
            l = sl[1]
            while l and d.textlength(l + '…', font=fsub) > 1040:
                l = l[:-1]
            sl = [sl[0], l + '…']
        slh = 46
        total = lh * len(lines) + 22 + slh * len(sl)
        y = 190 + (350 - total) // 2
        for l in lines:
            d.text((80, y), l, font=f, fill='#1F2420')
            y += lh
        y += 22
        d.rectangle((80, y + 4, 86, y + slh * len(sl) - 6), fill=clay)
        for l in sl:
            d.text((104, y), l, font=fsub, fill='#3A3E37')
            y += slh
        d.rectangle((0, 560, W, H), fill='#1F2420')
        fb = F(OG_SANS, 26)
        d.text((80, 577), foot, font=fb, fill='#F3EFE6')
        u = 'f1gridwalk.github.io'
        d.text((W - 80 - d.textlength(u, font=fb), 577), u, font=fb, fill='#E8946C')
        info = _OG['Png'].PngInfo()
        info.add_text('gw', stamp)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        im.quantize(colors=48, method=I.Quantize.MEDIANCUT).save(p, optimize=True, pnginfo=info)
        return url
    except Exception:
        return None


# ---- RSS feed (owner's request, 8 Oct 2026) ---------------------------------------------------------
def rfc822(d):
    d = d.astimezone(timezone.utc)
    return d.strftime('%a, %d %b %Y %H:%M:%S +0000')


def build_feed(allarts):
    """feed.xml: the newest news summaries and columns in one RSS 2.0 feed."""
    items = []
    for a in allarts[:40]:
        items.append((when(a), a['title'], f'{SITE}/news/{a["id"]}/', a.get('summary', ''), KIND[kind_of(a)]))
    for x in ALL_COLS[:20]:
        dt = x['dt'] if x['dt'].tzinfo else x['dt'].replace(tzinfo=JST)
        items.append((dt, x['title'], SITE + x['url'], '', COL_TAG[x['kind']]))
    items.sort(key=lambda t: t[0], reverse=True)
    items = items[:50]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">', '<channel>',
           '<title>F1 Grid Walk（F1グリッドウォーク）</title>', f'<link>{SITE}/</link>',
           '<description>世界のF1ニュースを、日本語の見出しと短い要約で。海外報道の読み比べや深掘りのコラムも。</description>',
           '<language>ja</language>', f'<atom:link href="{SITE}/feed.xml" rel="self" type="application/rss+xml"/>',
           f'<lastBuildDate>{rfc822(items[0][0]) if items else rfc822(RUN_NOW.astimezone(JST))}</lastBuildDate>']
    for dt, title, link, desc, cat in items:
        out.append(f'<item><title>{e(title)}</title><link>{e(link)}</link><guid isPermaLink="true">{e(link)}</guid>'
                   f'<pubDate>{rfc822(dt)}</pubDate><category>{e(cat)}</category>'
                   + (f'<description>{e(desc)}</description>' if desc else '') + '</item>')
    out += ['</channel>', '</rss>']
    write('feed.xml', '\n'.join(out) + '\n')


# ---- related rulebook entries on news pages (owner's request, 9 Oct 2026) ---------------------------
_KW = {}


def _kw_names(names):
    out = []
    for n in names:
        n = (n or '').strip()
        if len(n) < 2 or re.fullmatch(r'[ぁ-ゟー]+', n):
            continue
        if re.fullmatch(r'[A-Za-z0-9 .\-]+', n) and len(n) <= 2:
            continue  # GP, PU, TP … match far too much
        out.append(n)
    return out


_KATA = r'\u30a0-\u30ff'


_KW_RE = {}


def _kw_hit(n, text):
    """Whole-word match: a katakana or Latin name must not run on into more katakana / letters
    (オーバー ≠ オーバーテイク, レーキ ≠ ブレーキ). Patterns are compiled once (thousands of names)."""
    if n not in text:
        return False
    r = _KW_RE.get(n)
    if r is None:
        pre = r'(?<![A-Za-z])' if re.match(r'[A-Za-z]', n) else (f'(?<![{_KATA}])' if re.match(f'[{_KATA}]', n) else '')
        post = r'(?![A-Za-z])' if re.search(r'[A-Za-z]$', n) else (f'(?![{_KATA}])' if re.search(f'[{_KATA}]$', n) else '')
        r = _KW_RE[n] = re.compile(pre + re.escape(n) + post)
    return r.search(text) is not None


def _kw_index(allarts):
    """Entries with their names (main name first), and how common each name is across all news."""
    if _KW:
        return _KW
    ents = []
    if RULES:
        for t in RULES['terms']:
            main = re.sub(r'（.*?）', '', t['term']).strip()
            ents.append({'id': t['id'], 'kind': 'term', 'name': t['term'], 'cat': t['cat'], 'short': t['short'],
                         'main': _kw_names([t['term'], main]), 'alias': _kw_names(t.get('aliases', [])),
                         'ex': {x.get('u', '') for x in t.get('examples', [])}})
    for p in PEOPLE:
        ents.append({'id': 'person-' + p['id'], 'kind': 'person', 'name': p['name'], 'cat': '人物', 'short': p['short'],
                     'main': _kw_names([p['name']]), 'alias': _kw_names(p.get('aliases', []) + [p.get('en', '')]), 'ex': set(p.get('appears', []))})
    texts = [a['title'] + ' ' + a.get('summary', '') for a in allarts]
    df = {}
    for en in ents:
        for n in en['main'] + en['alias']:
            if n not in df:
                df[n] = sum(1 for t in texts if _kw_hit(n, t)) / max(1, len(texts))
    _KW.update(ents=ents, df=df)
    return _KW


def related_entries(a, allarts, n_terms=4, n_people=3):
    K = _kw_index(allarts)
    text = a['title'] + ' ' + a.get('summary', '')
    me = f'/news/{a["id"]}/'
    terms, people = [], []
    for en in K['ents']:
        if me in en['ex']:
            score = 0
        else:
            m = [n for n in en['main'] if _kw_hit(n, text)]
            al = [n for n in en['alias'] if _kw_hit(n, text) and (en['kind'] == 'person' or K['df'].get(n, 1) <= 0.08)]
            if m:
                if en['kind'] == 'term' and min(K['df'][n] for n in m) > 0.2:
                    continue  # very common words (グランプリ …) say little about this article
                score = 1 + min(K['df'][n] for n in m)
            elif al:
                score = 2 + min(K['df'][n] for n in al)
            else:
                continue
        pos = min([text.find(n) for n in en['main'] + en['alias'] if _kw_hit(n, text)] or [9999])
        (people if en['kind'] == 'person' else terms).append((score, pos, en))
    terms.sort(key=lambda x: (x[0], x[1]))
    people.sort(key=lambda x: (x[1], x[0]))
    return [x[2] for x in terms[:n_terms]], [x[2] for x in people[:n_people]]


# ---- topic hubs: one page per story that pulls the outlets together (prototype, owner's review 12 Oct 2026) ----
HUBS = {}


def load_hubs():
    d = os.path.join(ROOT, 'topics')
    if not os.path.isdir(d):
        return {}
    for fn in sorted(os.listdir(d)):
        if fn.endswith('.json'):
            H = load(os.path.join('topics', fn))
            if H and H.get('slug') and (not H.get('draft') or os.environ.get('PREVIEW_DRAFTS') == '1'):
                HUBS[H['slug']] = H
    return HUBS


def hub_for_article(aid):
    for H in HUBS.values():
        if any(o['id'] == aid for o in H.get('outlets', [])):
            return H
    return None


HUB_CSS = '''
.hub-k{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;margin:22px 0 0;font-size:12.5px;color:var(--muted);letter-spacing:.06em}
.hub-k b{font-family:'IBM Plex Mono',ui-monospace,Menlo,monospace;letter-spacing:.24em;color:var(--clay)}
.hub h1{font-size:clamp(25px,6.4vw,34px);line-height:1.45;margin:10px 0 2px}
.hub h1 small{display:block;font-size:.55em;color:var(--muted);font-weight:700;margin-top:4px}
.hub-dek{font-size:16px;line-height:1.95;margin:14px 0 6px}
.hub-meta{font-size:12px;color:var(--muted);margin:0 0 6px}
.hub-meta-after{margin:26px 0 0}
.hub h2{font-size:17px;margin:30px 0 10px;padding-top:16px;border-top:2px solid var(--ink);display:flex;align-items:baseline;gap:10px}
.hub h2 i{font-style:normal;font-family:'IBM Plex Mono',ui-monospace,Menlo,monospace;font-size:11px;letter-spacing:.2em;color:var(--clay)}
.hub ul.dots{margin:0;padding-left:1.2em}.hub ul.dots li{font-size:15.5px;line-height:1.85;margin:4px 0}
.hub-o{border:1px solid var(--line);border-radius:14px;background:var(--surface);padding:12px 14px;margin:10px 0}
.hub-o .h{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;font-size:13px;color:var(--muted)}
.hub-o .ang{display:block;font-weight:700;font-size:15px;color:var(--ink);margin:6px 0 4px}
.hub-o ul{margin:0;padding-left:1.1em}.hub-o li{font-size:14.5px;line-height:1.8;margin:3px 0}
.hub-o .lk{display:flex;flex-wrap:wrap;gap:6px 14px;margin-top:8px;font-size:13px}
.hub-o .nt{font-size:12px;color:var(--muted);margin:6px 0 0}
.hub-ans{margin:16px 0 8px;padding:14px 16px;border:2px solid var(--ink);border-radius:14px;background:var(--surface)}
.hub-ans-k{font-size:12.5px;font-weight:700;color:var(--clay);letter-spacing:.08em;margin:0 0 4px}
.hub-ans p:last-child{margin:0;font-size:16px;line-height:1.95;font-weight:500}
.hub-si{margin:0}.hub-si dt{font-size:14.5px;font-weight:700;margin:10px 0 2px}.hub-si dd{margin:0 0 0 1em;font-size:14px;line-height:1.75;color:var(--ink-2)}
.hub-sub{font-size:13px;font-weight:700;color:var(--muted);margin:12px 0 4px}
.hub-nq{margin:0 0 12px}.hub-nq p{font-size:15px;font-weight:700;margin:0 0 6px}
.hub-src{font-size:14.5px;line-height:1.85;background:var(--surface);border-left:4px solid var(--clay);border-radius:0 10px 10px 0;padding:10px 14px;margin:0}
.hub-d{display:grid;grid-template-columns:auto 1fr;gap:8px 12px;margin:0}
.hub-d dt{font-size:12px;font-weight:700;border:1px solid var(--line);border-radius:999px;padding:1px 10px;height:max-content;white-space:nowrap}
.hub-d dd{margin:0;font-size:14.5px;line-height:1.8}
@media (max-width:520px){.hub-d{grid-template-columns:1fr;gap:2px}.hub-d dd{margin-bottom:10px}.hub-d dt{justify-self:start}}
.hub-q{font-weight:700;font-size:15.5px;margin:0 0 8px}
.hub-tag{display:inline-block;font-size:11px;font-weight:700;color:var(--clay);border:1px dashed var(--clay);border-radius:999px;padding:0 9px;margin-left:6px}
.hub-chips{display:flex;flex-wrap:wrap;gap:6px}
.hub-nq a.hub-nl{display:block;margin:8px 0 0;padding:10px 14px;border:1px solid var(--line);border-left:3px solid var(--clay);border-radius:10px;background:var(--surface);color:var(--ink);text-decoration:none;font-size:15px;font-weight:700;line-height:1.55}
.hub-nq a.hub-nl small{display:block;font-size:11px;font-weight:800;letter-spacing:.08em;color:var(--muted);margin-bottom:2px}
.hub a.hub-gp{display:inline-block;margin:6px 0 14px;font-size:14.5px;font-weight:700;color:var(--ink)}
.hub-chips a{font-size:14px;border:1px solid var(--line);border-radius:999px;padding:3px 13px;background:var(--surface);text-decoration:none;color:var(--ink)}
.hub-todo{font-size:13.5px;color:var(--muted);margin:10px 0 0}
.hub-up{list-style:none;margin:0;padding:0}.hub-up li{display:grid;grid-template-columns:7.5em 1fr;gap:8px;font-size:14px;line-height:1.7;padding:6px 0;border-bottom:1px solid var(--line)}
.hub-up time{color:var(--muted);font-size:12.5px;font-variant-numeric:tabular-nums}
.hub-story{margin:6px 0 0;padding-top:0;border-top:0}
.hub-story h2{margin-bottom:4px}
.hub-by{font-size:12.5px;color:var(--muted);margin:0 0 6px}
.hub-story h3{font-size:16.5px;line-height:1.6;margin:26px 0 8px;padding-left:10px;border-left:4px solid var(--clay)}
.hub-story p{font-size:16px;line-height:2;margin:0 0 14px;color:var(--ink)}
.hub-story p.hub-by{font-size:12.5px;line-height:1.6;color:var(--muted)}
.hub-story .cite{font-size:11.5px;color:var(--muted);white-space:nowrap}
.hub-story .hub-kw{margin:24px 0 0}
.hub-story .kw-h{font-size:14px;line-height:1.5;margin:0 0 4px;color:var(--ink)}
.hub-story .kw-p{margin-top:8px}
.hub-story .hub-kw-n{font-size:12px;line-height:1.6;color:var(--muted);margin:10px 0 0}
.hub-st-src{margin:22px 0 0;padding:12px 14px;border:1px solid var(--line);border-radius:12px;background:var(--surface)}
.hub-st-src .k{font-size:12px;font-weight:700;letter-spacing:.08em;color:var(--muted);margin:0 0 6px}
.hub-st-src ul{list-style:none;margin:0;padding:0}
.hub-st-src li{display:flex;flex-direction:column;gap:1px;font-size:13px;line-height:1.6;padding:6px 0;border-top:1px solid var(--line)}
.hub-st-src li:first-child{border-top:0;padding-top:0}
.hub-st-src li b{font-size:12.5px}.hub-st-src li a{color:var(--ink);word-break:break-word}.hub-st-src li a.sub{font-size:12.5px}
.hub-st-src li small{font-size:11.5px;color:var(--muted)}
.hub-story .hub-st-note{font-size:13px;line-height:1.8;color:var(--muted);border-top:1px dashed var(--line);padding-top:10px;margin-top:18px}
.hub-pv{display:block;padding:12px 14px;border:1px solid var(--line);border-radius:14px;background:var(--surface);color:var(--ink);text-decoration:none}
.hub-pv small{display:block;font-size:12px;font-weight:700;color:var(--clay);letter-spacing:.06em}
.hub-pv b{display:block;font-size:15.5px;line-height:1.6;margin-top:2px}
.hub-pv span{display:block;font-size:13.5px;line-height:1.75;color:var(--ink-2);margin-top:2px}
.hubbox{display:block;margin:18px 0 0;padding:12px 14px;border:2px solid var(--ink);border-radius:14px;text-decoration:none;color:var(--ink)}
.hubbox small{display:block;font-size:12px;color:var(--clay);font-weight:700;letter-spacing:.08em}
.hubbox b{display:block;font-size:16px;line-height:1.6;margin-top:2px}
.hubbox span{display:block;font-size:13px;color:var(--muted);margin-top:2px}
'''


# source tags like （The Race） in a hub story are shown small and quiet, so the story reads as one piece
STORY_CITE = re.compile(r'(（(?:The Race|GPblog|Motorsport\.com|F1公式[^）]{0,20})）)')


def story_links(txt, used, extra):
    """Rulebook links inside a 読み解き paragraph: first the story's own phrase→entry pairs
    (story["terms"], for words the dictionary name does not match, e.g. ピットロス, コースに残る),
    then the usual automatic links outside those."""
    h = e(txt)
    ids = {t['id'] for t in (RULES or {}).get('terms', [])}
    for phrase, tid in sorted(extra or [], key=lambda x: -len(x[0])):
        if tid in used or tid not in ids:
            continue
        ph = e(phrase)
        spans = [(m.start(), m.end()) for m in re.finditer(r'<a [^>]*>.*?</a>', h)]
        i = h.find(ph)
        while i >= 0 and any(a <= i < b for a, b in spans):
            i = h.find(ph, i + 1)
        if i >= 0:
            h = h[:i] + f'<a class="term" href="/deep/rules/{tid}/" data-term="{tid}">{ph}</a>' + h[i + len(ph):]
            used.add(tid)
    return link_terms_html(h, used)


def story_terms_box(html):
    """「この記事に出てくる用語」: every rulebook entry linked in the story, in reading order."""
    info = {t['id']: (t['term'], t['cat'], t['short']) for t in (RULES or {}).get('terms', [])}
    info.update({'person-' + p['id']: (p['name'], '人物', p['short']) for p in PEOPLE})
    seen = []
    for tid in re.findall(r'data-term="([^"]+)"', html):
        if tid in info and tid not in seen:
            seen.append(tid)
    if not seen:
        return ''
    return ('<aside class="kw hub-kw" aria-label="この記事に出てくる用語"><p class="kw-h">この記事に出てくる用語<small>F1 Grid Walk ルールブックより</small></p>'
            + '<div class="kw-p">' + ''.join(f'<a href="{rb_url(t)}" data-track="click/hub-kw/{e(t)}">{e(re.sub(r"（.*?）", "", info[t][0]))}</a>' for t in seen)
            + '</div><p class="hub-kw-n">本文の下線の言葉をタップすると、その場で意味が読めます。</p></aside>')


def hubs_newest():
    """Published 読み解き, newest first (by their latest update, then checked date)."""
    def key(H):
        ups = [u.get('at', '') for u in H.get('updates', [])]
        return (max(ups) if ups else '', H.get('checked', ''))
    return sorted(HUBS.values(), key=key, reverse=True)


STORY_TAGS = {}


def story_tags(H):
    """Who and which team a STORY is about (named in its title, dek or hook), for the filters on /topics/
    and for 「ほかの STORY」 (STORY desk's proposal, owner's OK, 20 Nov 2026). Japanese = a name written in kanji."""
    if H['slug'] in STORY_TAGS:
        return STORY_TAGS[H['slug']]
    S = H.get('story') or {}
    text = ' '.join([H.get('title', ''), H.get('dek', ''), S.get('hook', '')])
    byname = {t.get('name'): k for k, t in TEAMS_ALL.items()}
    ppl = []
    for q in PEOPLE:
        nm = [a for a in [q['name']] + (q.get('aliases') or []) if len(a) >= 3 and not re.fullmatch(r'[A-Za-z .]+', a)]
        pos = [text.find(a) for a in nm if _kw_hit(a, text)]
        if pos:
            ppl.append((min(pos), q))
    ppl = [q for _, q in sorted(ppl, key=lambda x: x[0])]
    teams = []
    for q in ppl:
        k = byname.get(q.get('org'))
        if k and k not in teams:
            teams.append(k)
    for k, t in TEAMS_ALL.items():
        if k not in teams and t.get('name') and t['name'] in text:
            teams.append(k)
    jp = any(re.search(r'[一-龯]', q['name']) for q in ppl)
    STORY_TAGS[H['slug']] = r = {'people': ppl, 'teams': teams, 'jp': jp}
    return r


STORY_FILTER_CSS = (".st-f{display:flex;flex-wrap:wrap;gap:6px;margin:16px 0 4px}.st-f button{border:1px solid var(--line);background:var(--surface);color:var(--ink);"
                    "border-radius:999px;padding:5px 11px;font-size:13px;font-weight:700;cursor:pointer;font-family:inherit}.st-f button i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:5px}"
                    ".st-f button small{margin-left:4px;color:var(--muted);font-weight:600}.st-f button.on{background:var(--ink);color:#fff;border-color:var(--ink)}.st-f button.on small{color:#ddd}"
                    ".st-fl{font-size:11px;font-weight:800;letter-spacing:.1em;color:var(--muted);margin:14px 0 0}")
STORY_FILTER_JS = """<script>(function(){var b=document.querySelectorAll('.st-f button'),li=document.querySelectorAll('#st-list li');
b.forEach(function(x){x.addEventListener('click',function(){var on=!x.classList.contains('on');b.forEach(function(y){y.classList.remove('on')});
if(on)x.classList.add('on');var k=on?x.dataset.k:'',v=on?x.dataset.v:'';li.forEach(function(l){var ok=!k||(k==='jp'?l.dataset.jp:((' '+(l.dataset[k]||'')+' ').indexOf(' '+v+' ')>=0));l.style.display=ok?'':'none'});
try{if(on&&window.goatcounter)goatcounter.count({path:'click/topics/filter/'+(v||k),event:true,referrer:`site-event`})}catch(e){}})})})();</script>"""


def _dot(t):
    c = t.get('c1', '#888')
    return t.get('c2', '#888') if sum(int(c[i:i + 2], 16) for i in (1, 3, 5)) > 600 else c


def story_filters(hs):
    """Team, 日本 and people chips over /topics/ (people with 3+ STORY)."""
    tc, pc, pn, jp = {}, {}, {}, 0
    for H in hs:
        tg = story_tags(H)
        for k in tg['teams']:
            tc[k] = tc.get(k, 0) + 1
        for q in tg['people']:
            pc[q['id']] = pc.get(q['id'], 0) + 1
            pn[q['id']] = q['name'].split('・')[-1]
        jp += 1 if tg['jp'] else 0
    teams = ''.join(f'<button type="button" data-k="t" data-v="{e(k)}"><i style="background:{e(_dot(TEAMS_ALL[k]))}"></i>{e(TEAMS_ALL[k]["name"])}<small>{n}</small></button>'
                    for k, n in sorted(tc.items(), key=lambda x: -x[1]) if k in TEAMS_ALL)
    people = ''.join(f'<button type="button" data-k="p" data-v="{e(i)}">{e(pn[i])}<small>{n}</small></button>'
                     for i, n in sorted(pc.items(), key=lambda x: -x[1]) if n >= 3)
    return (f'<style>{STORY_FILTER_CSS}</style><p class="st-fl">チームで絞る</p><div class="st-f">{teams}'
            + (f'<button type="button" data-k="jp" data-v="jp">日本<small>{jp}</small></button>' if jp else '') + '</div>'
            + (f'<p class="st-fl">人で絞る</p><div class="st-f">{people}</div>' if people else ''))


# Japanese young drivers, top of the ladder first. A STORY about one of them (or about Tsunoda) ends with the
# others, so a reader who came for one young driver can go on to the next (owner's OK to try, 3 Dec 2026).
HRC_HANDOVER = {
    'koji-watanabe': [('STORY · 渡辺社長の言葉', '/topics/watanabe-it-weighed-heavily-on-my-heart/', '「この時に退くのは、心に重くのしかかった」', '退任を決めたときの思いを読む →'),
                      ('次の HRC 社長', '/deep/rules/person-keiichi-yasuda/', '安田啓一', '2027年1月1日付で社長に。どんな人か →')],
    'keiichi-yasuda': [('前の HRC 社長', '/deep/rules/person-koji-watanabe/', '渡辺康治', '2027年1月1日付で退任。どんな人だったか →'),
                       ('STORY · 渡辺社長の言葉', '/topics/watanabe-it-weighed-heavily-on-my-heart/', '「この時に退くのは、心に重くのしかかった」', '退任を決めたときの思いを読む →')],
}
HONDA_PU_PEOPLE = {'koji-watanabe', 'shintaro-orihara', 'tetsushi-kakuda', 'keiichi-yasuda', 'yoichiro-fukao', 'yasuaki-asaki', 'toyoharu-tanabe', 'toshihiro-mibe'}
JP_YOUNG = [('ritomo-miyata', 'F2'), ('hiyu-yamakoshi', 'F3'), ('taito-kato', 'F3'), ('jin-nakamura', 'F3'),
            ('kanato-le', 'F3'), ('kean-nakamura-berta', 'FRヨーロッパ'), ('yuki-sano', 'FRヨーロッパ'),
            ('kota-tsuchihashi', 'フランスF4'), ('ayumu-iwasa', 'スーパーフォーミュラ'), ('kakunoshin-ohta', 'スーパーフォーミュラ'), ('yuto-nomura', 'スーパーフォーミュラ'),
            ('kiyoshi-umegaki', 'SFライツ')]
JPY_CSS = (".jpy{margin:18px 0 26px;padding:14px 16px;border:1px solid var(--line);border-radius:16px;background:var(--surface)}"
           ".jpy p{margin:0 0 10px;font-size:14px;color:var(--ink-2)}.jpy ul{list-style:none;margin:0;padding:0;display:grid;"
           "grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:8px}.jpy a{display:block;min-height:44px;padding:8px 10px;"
           "border:1px solid var(--line);border-radius:12px;color:var(--ink);text-decoration:none}.jpy a b{display:block;font-size:15px}"
           ".jpy a small{font-size:12px;color:var(--muted)}.jpy a:hover b{text-decoration:underline}")


def jp_young_box(H, slug):
    ids = {q['id'] for q in story_tags(H)['people']}
    if not ids & ({i for i, _ in JP_YOUNG} | {'yuki-tsunoda'}):
        return ''
    byid = {p['id']: p for p in PEOPLE}
    li = ''.join(f'<li><a href="{e(rb_url("person-" + i))}" data-track="click/hub-jp/{e(slug)}/{e(i)}">'
                 f'<b>{e(byid[i]["name"])}</b><small>{e(c)}</small></a></li>'
                 for i, c in JP_YOUNG if i in byid and i not in ids)
    return (f'<style>{JPY_CSS}</style><h2><i>JAPAN</i>ほかの日本人の若手</h2><div class="jpy">'
            f'<p>F1をめざす日本人ドライバーたち。名前を押すと、経歴と最新ニュースが読めます。</p><ul>{li}</ul></div>') if li else ''


def hub_li(H, track):
    S = H.get('story') or {}
    line = S.get('hook') or H.get('dek', '')
    tg = story_tags(H)
    who = tg['people'][0]['name'].split('・')[-1] if tg['people'] else ''
    return (f'<li data-p="{e(" ".join(q["id"] for q in tg["people"]))}" data-t="{e(" ".join(tg["teams"]))}"{" data-jp=1" if tg["jp"] else ""}>'
            f'<a class="yk-i" href="/topics/{e(H["slug"])}/" data-track="{e(track)}">'
            f'<small>{(e(who) + " · ") if who else ""}{e(H.get("gp", ""))} · {e(H.get("checked", "").replace("-", "/"))}</small>'
            f'<b>{e(H["title"])}</b><span>{e(line)}</span></a></li>')


YK_CSS = """
.yk-list{list-style:none;margin:0;padding:0}
.yk-list li{border-top:1px solid var(--line)}
.yk-list li:first-child{border-top:0}
.yk-i{display:block;padding:14px 0;color:var(--ink);text-decoration:none}
.yk-i small{display:block;font-size:12px;color:var(--muted);letter-spacing:.04em}
.yk-i b{display:block;font-size:17px;line-height:1.55;margin-top:3px}
.yk-i span{display:block;font-size:14px;line-height:1.8;color:var(--ink-2);margin-top:4px;padding-left:10px;border-left:3px solid var(--clay)}
.yk-i:hover b{text-decoration:underline;text-underline-offset:3px}
.yk-box{margin:18px 0 26px;padding:14px 16px 8px;border:2px solid var(--ink);border-radius:16px;background:var(--surface)}
.yk-box h2{display:flex;align-items:baseline;gap:10px;font-size:18px;margin:0 0 4px}
.yk-box h2 i{font-style:normal;font-size:11px;letter-spacing:.2em;color:var(--clay)}
.yk-box p.yk-lead{font-size:13px;color:var(--muted);margin:0 0 4px}
.yk-all{display:inline-block;margin:8px 0 6px;font-size:14px;font-weight:700;color:var(--clay)}
.yk-mini{margin:14px 0 22px;padding:10px 14px;border:1px solid var(--line);border-radius:12px;background:var(--surface)}
.yk-mh{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 10px;margin:0 0 4px}
.yk-mh b{font-size:12px;letter-spacing:.2em;color:var(--clay)}
.yk-mh span{font-size:12px;color:var(--muted)}
.yk-mini ul{list-style:none;margin:0;padding:0}
.yk-mini li a{display:block;padding:5px 0;font-size:14.5px;font-weight:700;line-height:1.55;color:var(--ink);text-decoration:none}
.yk-mini li a:hover{text-decoration:underline;text-underline-offset:3px}
.yk-mini .yk-all{margin:4px 0 2px;font-size:13px}
"""


def latest_hub():
    """The newest published topic hub (by its latest update, then checked date), shown at the top of the top page."""
    if not HUBS:
        return None
    def key(H):
        ups = [u.get('at', '') for u in H.get('updates', [])]
        return (max(ups) if ups else '', H.get('checked', ''))
    return max(HUBS.values(), key=key)


# making-of records in topics/*.json "updates" (drafts, owner's notes, approvals) stay in the data
# but are not shown to readers (review, 18 Oct 2026). "internal": true/false on an entry overrides the guess.
UPD_INTERNAL = re.compile(r'^F1 Grid Walk：|オーナー|下書き|第\d+稿|注釈|レビュー|原文を確認|読者点検')


# How far STORY readers get: half of the story, its end, the NEXT links (once each per visit; no personal data).
# Owner's OK, 24 Oct 2026 — to see whether readers who leave after one STORY reached the links at the end.
STORY_SCROLL_JS = """<script>
(function(){
  var slug = '__SLUG__';
  function gc(path, title){
    var n = 0;
    (function t(){
      if (window.goatcounter && window.goatcounter.count){ try { window.goatcounter.count({ path:path, title:title, event:true,referrer:`site-event` }); } catch(e){} return; }
      if (++n < 20) setTimeout(t, 500);
    })();
  }
  function top(sel){ var el = document.querySelector(sel); return el ? el.getBoundingClientRect().top : null; }
  var marks = [
    ['half', 'STORY：本文の半分まで見えた', function(){ var a = top('.hub-story .hub-by'), b = top('.hub-story .hub-kw') || top('.hub-nq'); return (a === null || b === null) ? null : (a + b) / 2; }],
    ['end', 'STORY：本文の終わりまで見えた', function(){ var b = top('.hub-story .hub-kw'); return b === null ? top('.hub-nq') : b; }],
    ['next', 'STORY：「次の疑問へ」まで見えた', function(){ return top('.hub-nq'); }]
  ];
  var busy = false;
  function check(){
    busy = false;
    var h = window.innerHeight || document.documentElement.clientHeight;
    marks = marks.filter(function(m){
      var y = m[2]();
      if (y !== null && y < h * 0.8){ gc('scroll/story/' + slug + '/' + m[0], m[1] + '（' + slug + '）'); return false; }
      return true;
    });
    if (!marks.length) window.removeEventListener('scroll', on);
  }
  function on(){ if (!busy){ busy = true; (window.requestAnimationFrame || setTimeout)(check); } }
  window.addEventListener('scroll', on, { passive:true });
})();
</script>"""


# STORY subjects the slug does not spell out (ボノ = Peter Bonnington, Jos is not in the dictionary)
STORY_SEO_NAMES = {'bono-leave-that-to-me': ['ボニントン', 'アントネッリ'],
                   'bono-first-chapter': ['ボニントン', 'アントネッリ'],  # 20 Nov 2026: the dek names Hamilton first
                   'jos-verstappen-setup': ['ヨス・フェルスタッペン'],          # not Max
                   'haas-komatsu-fastest-driver': ['小松礼雄', '平川亮']}


def story_published(H):
    """When a STORY went out: its 「…公開」 update, else the first update, else the checked date."""
    ups = H.get('updates') or []
    pub = [u['at'] for u in ups if '公開' in u.get('t', '') and u.get('at')]
    return (pub or [u['at'] for u in ups if u.get('at')] or [H.get('checked', '')])[0]


def story_seo_title(H):
    """<title> for a STORY: the (often poetic) headline plus who it is about and the GP, so that a reader
    searching 「角田裕毅」 or 「ボルトレート」 finds it (owner's OK, 24 Oct 2026). The visible headline is unchanged.
    Who = people whose dictionary id contains a word of the slug (bortoleto-twenty-years → ボルトレート),
    or STORY_SEO_NAMES. Never guessed from the lead: a lead names other people too."""
    last = {}
    for q in PEOPLE:
        last.setdefault(q['name'].split('・')[-1], []).append(q)
    def short(q):
        n = q['name']
        return n if '・' not in n or len(last[n.split('・')[-1]]) > 1 else n.split('・')[-1]
    names = list(STORY_SEO_NAMES.get(H['slug'], []))
    if not names:
        for tok in H['slug'].split('-'):
            hits = [q for q in PEOPLE if tok in q['id'].split('-') and len(tok) >= 3]
            if len(hits) == 1 and short(hits[0]) not in names:
                names.append(short(hits[0]))
    if not names:  # no name in the slug: the first person named in the title, dek or hook (owner's OK, 20 Nov 2026)
        tg = story_tags(H)
        if tg['people']:
            names.append(short(tg['people'][0]))
    names = [n for n in names if n not in H['title']][:2]
    parts = [H['title'] + ('　' + 'と'.join(names) if names else '')]
    if H.get('gp', '').endswith('GP'):
        parts.append(H['gp'])
    return '｜'.join(parts + ['STORY'])


def reader_updates(updates):
    """What readers see under UPDATES: the news events, corrections and real additions,
    plus one line for when the STORY went out (the approval record, else the last making-of record)."""
    def internal(u):
        return u['internal'] if 'internal' in u else bool(UPD_INTERNAL.search(u.get('t', '')))
    inner = [u for u in updates if internal(u)]
    out = [u for u in updates if not internal(u)]
    if inner:
        pub = [u for u in inner if '公開' in u.get('t', '')]
        out.append({'at': (pub[0] if pub else inner[-1])['at'], 't': 'F1 Grid Walk で STORY を公開'})
    return sorted(out, key=lambda u: u.get('at', ''))


def read_index():
    """url -> (corner label, title) for every STORY, column and DEEP issue."""
    idx = {f'/topics/{H["slug"]}/': ('STORY', H['title']) for H in HUBS.values()}
    for x in ALL_COLS:
        idx[x['url']] = (COL_TAG[x['kind']], x['title'])
    return idx


def story_gp(H):
    """The /gp/ page of the race a STORY is about, if there is one (newest year first)."""
    base = _gp_base(H.get('gp', ''))
    if not base or not base.endswith('GP'):
        return None
    hits = [g for g in GPS.values() if _gp_base(g['gp']) == base]
    return max(hits, key=lambda g: g['date']) if hits else None


TODO_MEMO = re.compile(r'確かめ|確認|追う|材料|？|\?|答え合わせ')


def reader_todo(H):
    """'準備中' lines readers see: only announcements of a later addition, never desk memos (owner's OK, 23 Oct 2026)."""
    out = []
    for t in H.get('todo', []):
        if '追記' in t and not TODO_MEMO.search(t):
            out.append(re.sub(r'追記する。?$', '追記します。', t))
    return ''.join(f'<p class="hub-todo">今後の追記：{e(t)}</p>' for t in out)


def next_html(H, rname):
    """NEXT: each question leads to the rulebook entries and, when one answers it, a STORY / column / DEEP
    (next[].links, chosen by hand: owner's OK, 21 Oct 2026). The race's /gp/ page closes the block."""
    idx = read_index()
    g = story_gp(H)
    def links(n):
        out = []
        for u in n.get('links', []):
            if u in idx and u != f'/topics/{H["slug"]}/':
                lb, t = idx[u]
                out.append(f'<a class="hub-nl" href="{e(u)}" data-track="click/hub-next/{e(H["slug"])}"><small>{e(lb)}</small>{e(t)} →</a>')
        return ''.join(out)
    return ('<h2><i>NEXT</i>次の疑問へ</h2>' + ''.join(
        f'<div class="hub-nq"><p>{e(n["q"])}</p><div class="hub-chips">' + ''.join(f'<a href="{rb_url(r)}" data-track="click/hub-rule/{e(r)}">{e(rname.get(r, r))} →</a>' for r in n.get('rules', []) if r in rname) + '</div>'
        + links(n) + '</div>' for n in H['next'])
        + (f'<a class="hub-gp" href="/gp/{e(g["slug"])}/" data-track="click/hub-gp/{e(g["slug"])}">{e(g["date"].year)} {e(g["gp"])}の記事を、まとめて読む →</a>' if g else '')
        + reader_todo(H))


def hub_box(H):
    n = len(H.get('outlets', []))
    return (f'<a class="hubbox" href="/topics/{e(H["slug"])}/" data-track="click/hub/{e(H["slug"])}"><small>F1 Grid Walk STORY</small>'
            f'<b>{e(H["title"])}</b><span>' + ('読む →' if H.get('story') else f'{n}つの報道の共通点・違い・まだ分からないこと →') + '</span></a>')


def build_hubs(arch, flag_of):
    out = []
    rname = {t['id']: t['term'] for t in (RULES or {}).get('terms', [])}
    for H in HUBS.values():
        slug = H['slug']
        url = f'{SITE}/topics/{slug}/'
        arts = arch['articles']
        b = [f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/topics/">STORY</a></nav><div class="hub">',
             f'<p class="hub-k"><b>STORY</b><span>{e(H.get("gp", ""))}</span></p>',
             f'<h1>{e(H["title"])}' + (f'<small>{e(H["sub"])}</small>' if H.get('sub') and not H.get('story') else '') + '</h1>',
             f'<p class="hub-dek">{e(H["dek"])}</p>']
        if H.get('answer') and not H.get('story'):  # with a story, readers go straight to it (owner's decision, 12 Oct 2026)
            b.append(f'<div class="hub-ans"><p class="hub-ans-k">読み比べて分かったこと</p><p>{e(H["answer"])}</p></div>')
        meta = '<p class="hub-meta">' + e(H.get('checkedNote') or f'{len(H["outlets"])}つの報道の原文を {H.get("checked", "")} に確認しました。媒体の分析と、F1 Grid Walk の整理は分けて書いています。') + '</p>'
        if not H.get('story'):
            b.append(meta)
        S = H.get('story')
        blocked = set((S or {}).get('noLink', []))  # entries that would mislead here, e.g. the F1 sprint page from an F3 story (review, 18 Oct 2026)
        used = set(blocked)
        if S:
            n = sum(len(x[1]) for x in S['body'] if x[0] == 'p')
            sb = [f'<section class="hub-story" aria-label="STORY"><h2><i>STORY</i>レースの、もうひとつの物語</h2>',
                  f'<p class="hub-by">{e(S.get("by", "F1 Grid Walk 編集部"))}</p>']
            for kind, txt in S['body']:
                sb.append(f'<h3>{e(txt)}</h3>' if kind == 'h' else '<p>' + STORY_CITE.sub(r'<span class="cite">\1</span>', story_links(txt, used, S.get('terms'))) + '</p>')
            used -= blocked
            sb.append(story_terms_box(''.join(sb)))  # the story's words, tied to the rulebook (owner, 12 Oct 2026)
            if H.get('next'):  # the next questions straight after the story, before the long source list (owner's OK, 18 Oct 2026)
                sb.append(next_html(H, rname))
            if S.get('sources'):  # sources listed once at the end, not inside the text (owner's decision, 12 Oct 2026)
                sb.append('<div class="hub-st-src"><p class="k">出典</p><ul>' + ''.join(
                    f'<li><b>{e(x["name"])}</b><a href="{e(x["url"])}" target="_blank" rel="noopener">{e(x["title"])} ↗</a>'
                    + ''.join(f'<a class="sub" href="{e(l["url"])}" target="_blank" rel="noopener">{e(l["label"])} ↗</a>' for l in x.get('links', []))
                    + (f'<small>{e(x["note"])}</small>' if x.get('note') else '') + '</li>' for x in S['sources']) + '</ul></div>')
            sb.append('<p class="hub-st-note">' + ('事実の部分は、上の出典にもとづいています。' if S.get('sources') else '事実の部分は、カッコ内の媒体の報道にもとづいています。')
                      + 'それ以外は編集部の読み解きです。以下に、その材料を並べています。</p></section>')
            b.append(''.join(sb))
            pv_links = []
            for pv in H.get('preview', []):
                Lp = load(os.path.join('lens', pv['lens'] + '.json')) or {}
                if Lp.get('slug') and not Lp.get('draft'):
                    pv_links.append(f'<a class="hub-pv" href="/lens/{e(Lp["slug"])}/" data-track="click/hub-preview/{e(Lp["slug"])}">'
                                    f'<small>レース前の見立て</small><b>{e(Lp.get("title", ""))}</b>'
                                    f'<span>決勝前、注目点に「{e(re.sub(r"^.{1,4}つ目：", "", pv["h2"]).replace("「", "『").replace("」", "』"))}」を挙げていました。当時の文章のまま読めます →</span></a>')
            if pv_links:
                b.append('<h2><i>BEFORE</i>決勝前は、こう見ていた</h2>' + ''.join(pv_links))
            jy = jp_young_box(H, slug)
            if jy:
                b.append(jy)
            me = story_tags(H)  # same person first, then same team, then newest (STORY desk's proposal, 20 Nov 2026)
            mp, mt = {q['id'] for q in me['people']}, set(me['teams'])
            pool = [x for x in hubs_newest() if x['slug'] != slug]
            rank = lambda x: (0 if mp & {q['id'] for q in story_tags(x)['people']} else (1 if mt & set(story_tags(x)['teams']) else 2))
            others = sorted(pool, key=rank)[:5]  # sorted() is stable: newest first within each group
            if others:  # the next 読み解き to read, right after this one (owner, 12 Oct 2026)
                b.append('<h2><i>MORE</i>ほかの STORY</h2><ul class="yk-list">' + ''.join(hub_li(x, f'click/hub-more/{x["slug"]}') for x in others) + '</ul>'
                         '<p><a class="yk-all" href="/topics/">すべての STORY →</a></p>')
            b.append(meta.replace('class="hub-meta"', 'class="hub-meta hub-meta-after"'))  # what was checked, shown with the material below the story
        if H.get('common'):
            b.append('<h2><i>COMMON</i>どの報道にも共通する事実</h2><ul class="dots">' + ''.join(f'<li>{e(x)}</li>' for x in H['common']) + '</ul>')
        shown = [o for o in H['outlets'] if arts.get(o['id'])]
        if shown:  # no compared articles → no empty ONLY HERE section (review, 18 Oct 2026)
            b.append('<h2><i>ONLY HERE</i>この記事にしかない情報</h2>' + f'<p class="hub-sub">今回比べた{len(H["outlets"])}本の中で、その記事だけが書いていること</p>')
        for o in shown:
            a = arts.get(o['id'])
            lang = LANG.get(a.get('lang'), '')
            b.append(f'<div class="hub-o"><div class="h"><span class="srcbadge" data-c="{flag_of(a)}">{e(a["source"])}</span><span>{e(a.get("region", ""))} · {e(lang)}</span></div>'
                     f'<span class="ang">{e(o["angle"])}</span><ul>' + ''.join(f'<li>{e(x)}</li>' for x in o['adds']) + '</ul>'
                     + (f'<p class="nt">{e(o["note"])}</p>' if o.get('note') else '') +
                     f'<div class="lk"><a href="/news/{e(a["id"])}/">日本語の要約</a><a href="{e(a["url"])}" target="_blank" rel="noopener" data-track="click/{e(a["id"])}">原文を読む ↗</a>'
                     + ''.join(f'<a href="{e(l["url"])}" target="_blank" rel="noopener">{e(l["label"])} ↗</a>' for l in o.get('links', [])) + '</div></div>')
        if H.get('sourceItems'):
            b.append('<h2><i>SOURCES</i>情報のもとは同じ？</h2><dl class="hub-si">' + ''.join(f'<dt>{e(x["t"])}</dt><dd>{e(x["w"])}</dd>' for x in H['sourceItems']) + '</dl>')
        elif H.get('sources'):
            b.append(f'<h2><i>SOURCES</i>情報のもとは同じ？</h2><p class="hub-src">{e(H["sources"])}</p>')
        if H.get('diffs'):
            b.append('<h2><i>DIFFERENCES</i>報道の違い</h2><dl class="hub-d">' + ''.join(f'<dt>{e(d["k"])}</dt><dd>{e(d["t"])}</dd>' for d in H['diffs']) + '</dl>')
        if H.get('unknownsFillable') or H.get('unknownsLimits'):
            b.append('<h2><i>UNKNOWN</i>まだ分からないこと</h2>')
            if H.get('unknownsFillable'):
                b.append('<p class="hub-sub">資料を足せば分かる可能性があること</p><ul class="dots">' + ''.join(f'<li>{e(x)}</li>' for x in H['unknownsFillable']) + '</ul>')
            if H.get('unknownsLimits'):
                b.append('<p class="hub-sub">公開されている情報では判断できないこと</p><ul class="dots">' + ''.join(f'<li>{e(x)}</li>' for x in H['unknownsLimits']) + '</ul>')
        elif H.get('unknowns'):
            b.append('<h2><i>UNKNOWN</i>まだ分からないこと</h2><ul class="dots">' + ''.join(f'<li>{e(x)}</li>' for x in H['unknowns']) + '</ul>')
        D = H.get('decision')
        if D:
            b.append(f'<h2><i>DECISION</i>その時点で、筋の通った判断だったか<span class="hub-tag">{e(D.get("label", ""))}</span></h2>'
                     f'<p class="hub-q">{e(D["q"])}</p><dl class="hub-d">' + ''.join(f'<dt>{e(r["k"])}</dt><dd>{e(r["t"])}</dd>' for r in D['rows']) + '</dl>')
        if H.get('next'):
            if not H.get('story'):
                b.append(next_html(H, rname))
        elif H.get('rules') or H.get('todo'):
            b.append('<h2><i>NEXT</i>次の疑問へ</h2><div class="hub-chips">' + ''.join(f'<a href="{rb_url(r)}" data-track="click/hub-rule/{e(r)}">{e(rname.get(r, r))}</a>' for r in H.get('rules', []) if r in rname) + '</div>'
                     + reader_todo(H))
        if H.get('updates'):
            def fmt(s):
                try:
                    d = datetime.fromisoformat(s).astimezone(JST); return f'{d.month}/{d.day} {d.hour:02d}:{d.minute:02d}'
                except Exception:
                    return s
            ups = reader_updates(H['updates'])
            if ups:
                b.append('<h2><i>UPDATES</i>この話題の動き</h2><ul class="hub-up">' + ''.join(f'<li><time>{e(fmt(u["at"]))}</time><span>{e(u["t"])}</span></li>' for u in ups) + '</ul>')
        b.append('<p style="margin-top:26px"><a href="/#news">← 最新の記事へ</a></p></div>' + term_assets(used))
        if H.get('story'):
            b.append(STORY_SCROLL_JS.replace('__SLUG__', slug))
        head = MONO_FONT + f'<style>{HUB_CSS}{YK_CSS}</style>\n' + (f'<style>{RULES_CSS}</style>\n' if used else '') + ld({'@context': 'https://schema.org', '@type': 'Article', 'headline': H['title'], 'description': H['dek'][:150],
                                                              'datePublished': story_published(H), 'dateModified': H.get('checked', ''), 'inLanguage': 'ja', 'mainEntityOfPage': url, 'author': PUBLISHER, 'publisher': PUBLISHER,
                                                              'citation': [arts[o['id']]['url'] for o in H['outlets'] if o['id'] in arts]})
        S_ = H.get('story') or {}
        og_h = rules_og(slug, H['title'], 'STORY', S_.get('hook') or H.get('dek', ''), H.get('gp', '') or 'F1グリッドウォーク',
                        rel=f'topics/{slug}/og.png', foot='世界の報道から、ひとつの物語を。')
        head = head.replace('"mainEntityOfPage"', json.dumps('image') + ': ' + json.dumps([x for x in (hero_img(f'topics/{slug}', H['title'] + ' ' + H.get('dek', ''), TEAMS_ALL), og_h) if x]) + ', "mainEntityOfPage"', 1)
        write(f'topics/{slug}/index.html', page((story_seo_title(H) if H.get('story') else f'{H["title"]}｜' + H.get('sub', '')) + '｜F1グリッドウォーク', H['dek'][:118] + '…', url, '\n'.join(b), head, og_image=og_h))
        out.append((url, H.get('checked', '') + 'T09:00:00+09:00', None, '0.7'))
    hs = hubs_newest()
    if hs:  # topics/index.html: every 読み解き, newest first (owner's request, 12 Oct 2026)
        body = ('<nav class="crumbs"><a href="/">トップ</a> › STORY</nav><div class="hub">'
                '<p class="hub-k"><b>F1 GRID WALK</b><span>レースの、もうひとつの物語。</span></p><h1>STORY</h1>'
                '<p class="hub-dek">レースのいちばん心に残った場面を、世界の報道をもとに、F1 Grid Walk が自分の言葉で読み解きます。新しい順に並べています。</p>'
                + story_filters(hs) +
                '<ul class="yk-list" id="st-list">' + ''.join(hub_li(H, f'click/topics/{H["slug"]}') for H in hs) + '</ul>'
                '<p style="margin-top:26px"><a href="/columns/">コラムの一覧へ →</a></p></div>' + STORY_FILTER_JS)
        write('topics/index.html', page('STORY｜レースの、もうひとつの物語｜F1グリッドウォーク独自の記事', 'レースのいちばん心に残った場面を、世界の報道をもとにF1グリッドウォークが読み解く独自記事の一覧です。',
                                        SITE + '/topics/', body, MONO_FONT + f'<style>{HUB_CSS}{YK_CSS}</style>\n', og_type='website'))
        out.append((SITE + '/topics/', hs[0].get('checked', '') + 'T09:00:00+09:00', 'weekly', '0.8'))
    return out


# ---- more ways in: GP pages, team pages, month lists (owner's choice, 14 Oct 2026) -------------------------
GP_EXTRA = {'sepang': ['マレーシアGP', 'マレーシア', 'malaysia']}  # this year's race at Sepang is officially the Bahrain GP
GP_MIN = 5          # a GP page needs at least this many news articles
GPS = {}            # slug -> race info (filled by plan_gps)
GP_OF = {}          # article id -> GP slug

ENT_CSS = """
.tm-ppl{margin:14px 0 6px;padding:10px 14px;border:1px solid var(--line);border-radius:12px;background:var(--surface)}
.tm-ppl p{display:grid;grid-template-columns:5.2em 1fr;align-items:baseline;margin:4px 0;font-size:15px;line-height:1.8}
.tm-ppl span{grid-row:1/9;font-size:12px;font-weight:800;letter-spacing:.06em;color:var(--muted)}
.tm-ppl a{grid-column:2;color:var(--ink);margin:0 0 6px;text-decoration:none}
.tm-ppl a b{font-weight:700;text-decoration:underline;text-underline-offset:3px}
.tm-ppl a small{display:block;font-size:12px;font-weight:400;color:var(--muted);line-height:1.5}
.tm-ppl p.tm-ppl-h{display:block;font-size:12.5px;font-weight:800;letter-spacing:.1em;color:var(--clay);margin:0 0 6px}
.ent-grid li a em{display:block;font-style:normal;font-size:13px;font-weight:700;color:var(--ink-2);margin:2px 0 4px}
.ent-h{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;margin:6px 0 4px}
.ent-k{font-size:12px;font-weight:700;letter-spacing:.18em;color:var(--clay)}
.ent-facts{display:flex;flex-wrap:wrap;gap:6px 10px;margin:0 0 14px;font-size:13.5px;color:var(--ink-2)}
.ent-facts span{border:1px solid var(--line);border-radius:999px;padding:2px 12px;background:var(--surface)}
.ent-map{float:right;width:120px;height:120px;margin:0 0 8px 12px;border:1px solid var(--line);border-radius:14px;background:var(--surface);padding:6px}
.ent-map .u{fill:none;stroke:var(--line);stroke-width:7;stroke-linecap:round;stroke-linejoin:round}
.ent-map .t{fill:none;stroke:var(--ink);stroke-width:2.6;stroke-linecap:round;stroke-linejoin:round}
.ent-map circle{fill:var(--clay)}
.ent-jump{display:flex;flex-wrap:wrap;gap:8px;margin:4px 0 0;clear:both}
.gp-time{list-style:none;padding:0;margin:8px 0 0;display:grid;gap:6px}.gp-time li{display:flex;justify-content:space-between;gap:12px;padding:8px 12px;border:1px solid var(--line);border-radius:10px;background:var(--surface);font-size:15px}.gp-time b{font-weight:700}.gp-time span{font-variant-numeric:tabular-nums;color:var(--ink)}
.ent-jump a{font-size:13px;font-weight:700;border:1px solid var(--line);border-radius:999px;padding:4px 12px;text-decoration:none;color:var(--ink);background:var(--surface)}
.ent-grid{list-style:none;margin:0;padding:0;display:grid;gap:10px}
.ent-grid a{display:block;padding:12px 14px;border:1px solid var(--line);border-radius:14px;background:var(--surface);color:var(--ink);text-decoration:none}
.ent-grid a:hover b{text-decoration:underline;text-underline-offset:3px}
.ent-grid small{display:block;font-size:12px;color:var(--muted)}
.ent-grid b{display:block;font-size:17px;line-height:1.5;margin-top:2px}
.ent-grid span{display:block;font-size:13px;color:var(--ink-2);margin-top:2px}
@media (min-width:600px){.ent-grid.two{grid-template-columns:1fr 1fr}}
.ent-pn{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:26px 0 0;font-size:14px;font-weight:700}
.ent-more{display:flex;flex-wrap:wrap;gap:8px 16px;margin:14px 0 0;font-size:14px;font-weight:700}
.ent-more a{color:var(--clay)}
.mon-nav{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 4px}
.mon-nav a,.mon-nav b{font-size:13.5px;border:1px solid var(--line);border-radius:999px;padding:3px 12px;text-decoration:none;color:var(--ink);background:var(--surface)}
.mon-nav b{background:var(--ink);color:var(--paper);border-color:var(--ink)}
"""


def _gp_base(name):
    return re.sub(r'（[^）]*）', '', name or '').strip()


def plan_gps(allarts, circuits):
    """Which races get a page: this season's calendar races with enough news. Articles go to the race at their
    circuit in the same year (nearest date)."""
    season = load('season.json', {}) or {}
    races = []
    for r in season.get('calendar') or []:
        c = r.get('circuit')
        if not c or c not in circuits or not r.get('date'):
            continue
        d = datetime.fromisoformat(r['date'] + 'T15:00:00+09:00')
        races.append({'slug': f'{c}-{d.year}', 'circuit': c, 'gp': r['gp'], 'round': r.get('round'), 'date': d,
                      'winner': r.get('winner', ''), 'cname': circuits[c].get('name', ''), 'arts': [], 'cols': [], 'hubs': []})
    for a in allarts:
        c = a.get('circuit')
        cand = [x for x in races if x['circuit'] == c and x['date'].year == when(a).year]
        if cand:
            x = min(cand, key=lambda x: abs((x['date'] - when(a)).total_seconds()))
            x['arts'].append(a)
    GPS.clear(); GP_OF.clear()
    wk = season.get('weekend') or {}
    for x in races:
        # this weekend's race gets its page even before 5 news, for 「〇〇GP 日本時間」 early in the week (owner's OK, 23 Nov 2026)
        this_wk = bool(wk.get('sessions')) and wk.get('round') == x.get('round') and wk.get('circuit') == x['circuit']
        if len(x['arts']) >= GP_MIN or this_wk:
            GPS[x['slug']] = x
            for a in x['arts']:
                GP_OF[a['id']] = x['slug']


def _gp_words(x, circuits):
    c = circuits.get(x['circuit'], {})
    w = [x['gp'], _gp_base(x['gp']), c.get('gp', ''), re.sub(r'(市街地コース|インターナショナル|サーキット)', '', c.get('name', '')).strip(), x['circuit']]
    return [v for v in w + GP_EXTRA.get(x['circuit'], []) if v and len(v) >= 3]


def gp_link(a):
    s = GP_OF.get(a['id'])
    return (s, GPS[s]) if s else (None, None)


def _cols_for_gp(x, circuits):
    """Columns of one race weekend: a column with a circuit field belongs to that circuit; others are matched by
    the GP / circuit names in their title, label and tags, within the weekend's dates (nearest race wins)."""
    def hit(col, y):
        if col.get('circuit'):
            return col['circuit'] == y['circuit']
        return any(w in col['txt'] for w in _gp_words(y, circuits))
    out = []
    for col in ALL_COLS:
        dt = col['dt']
        if not (x['date'] - timedelta(days=14) <= dt <= x['date'] + timedelta(days=9)) or not hit(col, x):
            continue
        near = min((y for y in GPS.values() if hit(col, y)), key=lambda y: abs((y['date'] - dt).total_seconds()))
        if near['slug'] == x['slug']:
            out.append(col)
    return out


def _hubs_for(pred):
    return [H for H in hubs_newest() if pred(H)]


def _day_list(arts, flag_of):
    rows, last = [], None
    for a in arts:
        dd = when(a).astimezone(JST)
        key = f'{dd.year}年{dd.month}月{dd.day}日（{"月火水木金土日"[dd.weekday()]}）'
        if key != last:
            if last is not None:
                rows.append('</ul>')
            rows.append(f'<h3 class="day">{key}</h3><ul class="list">')
            last = key
        rows.append(item_li(a, flag_of))
    if last is not None:
        rows.append('</ul>')
    return ''.join(rows)


def _crumbs_ld(items):
    return ld({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': i + 1, 'name': n, 'item': u} for i, (n, u) in enumerate(items)]})


def _map_svg(c):
    if not c or not c.get('path'):
        return ''
    st = c.get('start')
    return ('<svg class="ent-map" viewBox="0 0 100 100" role="img" aria-label="' + e(c.get('name', '')) + 'のコース図">'
            f'<path class="u" d="{c["path"]}"/><path class="t" d="{c["path"]}"/>'
            + (f'<circle cx="{st[0]}" cy="{st[1]}" r="2.6"/>' if st else '') + '</svg>')


READ_COUNT = {}    # person-id -> number of STORY / column / DEEP pieces naming them
READ_CENTRAL = {}  # url -> people a STORY / column / DEEP names in its title or lead
READ_TITLE = {}    # url -> people it names in its title
TERM_LINK = re.compile(r'<a class="term"[^>]*data-term="([^"]+)"')


def add_term_reads(n=5):
    """Rulebook entry pages: 「この言葉が出てくる読み物」— the STORY, DEEP GRID and column pages whose text
    links to that entry, newest first. Most search visitors land on the rulebook; this takes them on to
    the site's own reading (owner's OK, 18 Oct 2026). Replaces the <!--reads:id--> marker build_rules leaves."""
    reads, lead = [], {}
    for H in hubs_newest():
        ups = [u.get('at', '') for u in H.get('updates', [])]
        reads.append((max(ups) if ups else H.get('checked', ''), 'STORY', f'/topics/{H["slug"]}/', H['title']))
        lead[f'/topics/{H["slug"]}/'] = (H['title'], H.get('dek', ''))
    for x in ALL_COLS:
        reads.append((x['dt'].isoformat(), COL_TAG[x['kind']], x['url'], x['title']))
        J = load(('deep/' if x['kind'] == 'deep' else 'lens/') + x['url'].strip('/').split('/')[-1] + '.json') or {}
        lead[x['url']] = (x['title'], J.get('dek', ''))
    reads.sort(key=lambda r: r[0], reverse=True)
    # who a piece is ABOUT: named in its title or lead (owner, 22 Oct 2026 — a passing mention is not "登場")
    def about(text):
        out = set()
        for q in PEOPLE:
            nm = [a for a in [q['name']] + (q.get('aliases') or []) if len(a) >= 3 and not re.fullmatch(r'[A-Za-z .]+', a)]
            if any(_kw_hit(a, text) for a in nm):   # whole word: マイニ ≠ マイニング (column desk, 23 Oct 2026)
                out.add('person-' + q['id'])
        return out
    global READ_CENTRAL, READ_TITLE
    READ_TITLE = {u: about(t) for u, (t, _) in lead.items()}            # named in the title: the piece is about them
    READ_CENTRAL = {u: about(t + ' ' + d) for u, (t, d) in lead.items()}  # named in the title or the lead
    by_term, page_people = {}, {}
    pname = {'person-' + q['id']: q['name'] for q in PEOPLE}
    for dt, label, url, title in reads:
        f = os.path.join(ROOT, url.strip('/'), 'index.html')
        if not os.path.exists(f):
            continue
        with open(f, encoding='utf-8') as fh:
            ids = dict.fromkeys(TERM_LINK.findall(fh.read()))
        for tid in ids:
            by_term.setdefault(tid, []).append((label, url, title))
        page_people[url] = {t for t in ids if t.startswith('person-')}
        for tid in READ_CENTRAL.get(url, ()):  # named in the title or lead but never linked in the text: still theirs
            if (label, url, title) not in by_term.get(tid, []):
                by_term.setdefault(tid, []).append((label, url, title))
                page_people[url].add(tid)
    rdir = os.path.join(ROOT, 'deep', 'rules')
    for d in sorted(os.listdir(rdir)):
        f = os.path.join(rdir, d, 'index.html')
        if not os.path.exists(f):
            continue
        with open(f, encoding='utf-8') as fh:
            h = fh.read()
        mk = f'<!--reads:{d}-->'
        nk = f'<!--next:{d}-->'
        if mk not in h and nk not in h:
            continue
        allr = by_term.get(d, [])
        tier = lambda r: 2 if d in READ_TITLE.get(r[1], ()) else (1 if d in READ_CENTRAL.get(r[1], ()) else 0)
        got = sorted(allr, key=lambda r: -tier(r))[:n] if mk in h else []  # drivers have no reads box: their 次に読む always shows
        sk = f'<!--story1:{d}-->'
        if sk in h:  # search visitors read one page and leave: offer the STORY (read to the end on X) before the long profile
            st1 = next((r for r in sorted(allr, key=lambda r: -tier(r)) if r[0] == 'STORY' and tier(r) >= 1), None)
            if st1 and f'href="{st1[1]}"' in h.split(sk)[0]:
                st1 = None  # already offered higher up in 「この話題を追う」
            h = h.replace(sk, (f'<a class="hubbox" href="{e(st1[1])}" data-track="click/person/{e(d)}/story1"><small>STORY · この人が出てくる話</small>'
                               f'<b>{e(st1[2])}</b><span>関係者の言葉で、出来事を順に読む →</span></a>') if st1 else '')
            if st1:
                got = [r for r in got if r[1] != st1[1]]
        box = ('<div class="rb-h">' + ('この人が出てくる読み物' if d.startswith('person-') else 'この言葉が出てくる読み物') + '</div><ul class="rb-ex rb-reads">' + ''.join(
            f'<li><a href="{e(u)}" data-track="click/rb-reads/{e(d)}"><small>{e(lb)}</small>{e(t)}</a></li>' for lb, u, t in got) + '</ul>') if got else ''
        h = h.replace(mk, box)
        if nk in h:  # only where nothing else follows the profile (no 「この人が出てくる読み物」 box)
            nxt = []
            if not got:
                pid = d[len('person-'):]
                mine = lambda r: any(x in r[1] for x in (pid, pid.split('-')[-1] + '-'))  # the STORY slug names them (kato-..., yamakoshi-...)
                own = sorted([r for r in allr if tier(r) >= 1], key=lambda r: (-mine(r), -tier(r)))
                below = h.split(nk, 1)[1]
                own = [r for r in own if f'href="{r[1]}"' not in below]  # not what 「登場する記事」 lists just below
                nxt = ([r for r in own if r[0] == 'STORY'][:1] + [r for r in own if r[0] != 'STORY'][:2] + NEXT_EXTRA.get(d, []))[:4]
            h = h.replace(nk, ('<div class="rb-h">次に読む</div><ul class="rb-ex rb-reads">' + ''.join(
                f'<li><a href="{e(u)}" data-track="click/person-next/{e(d)}"><small>{e(lb)}</small>{e(t)}</a></li>' for lb, u, t in nxt) + '</ul>') if nxt else '')
        mk2 = f'<!--mid:{d}-->'
        if mk2 in h:  # one card inside the profile, after its first paragraph (owner's choice, 10 Dec 2026)
            pid = d[len('person-'):]
            mine = lambda r: any(x in r[1] for x in (pid, pid.split('-')[-1] + '-'))
            above = h.split(mk2, 1)[0]
            own = [r for r in sorted([r for r in allr if tier(r) >= 1], key=lambda r: (-mine(r), r[0] != 'STORY', -tier(r)))
                   if f'href="{r[1]}"' not in above]
            if own:
                lb, u, t = own[0]
                card = (f'<a class="hubbox rb-mid" href="{e(u)}" data-track="click/person-mid/{e(d)}"><small>{e(lb)} · この人が出てくる話</small>'
                        f'<b>{e(t)}</b><span>続けて読む →</span></a>')
            else:
                ex = [x for x in NEXT_EXTRA.get(d, []) if f'href="{x[1]}"' not in above][:1]
                card = ''.join(f'<a class="hubbox rb-mid" href="{e(u)}" data-track="click/person-mid/{e(d)}"><small>{e(lb)}</small>'
                               f'<b>{e(t)}</b><span>続けて読む →</span></a>' for lb, u, t in ex)
            h = h.replace(mk2, card)
        pk = f'<!--peers:{d}-->'
        if pk in h:
            co = {}
            for ids in page_people.values():
                if d in ids:
                    for o in ids:
                        if o != d:
                            co[o] = co.get(o, 0) + 1
            peers = sorted([(c, o) for o, c in co.items() if c >= 2 and o in pname], key=lambda x: (-x[0], pname[x[1]]))[:6]
            h = h.replace(pk, ('<div class="rb-h">よく一緒に出てくる人物</div><div class="rb-see">' + ''.join(
                f'<a href="/deep/rules/{e(o)}/" data-track="click/person/peer/{e(o)}">{e(pname[o])}</a>' for _, o in peers) + '</div>') if peers else '')
        write(f'deep/rules/{d}/index.html', h)
    READ_COUNT.update({k: len(v) for k, v in by_term.items()})
    return by_term


SHARE_CSS = """
.sk-card{display:block;margin:10px 0 6px;text-decoration:none;color:var(--muted)}.sk-card img{display:block;width:100%;max-width:520px;aspect-ratio:1200/630;object-fit:cover;border:1px solid var(--line);border-radius:14px}.sk-card span{display:block;font-size:12px;margin-top:4px}
.sk-tip{background:#FFF6D6;border:1px solid #E8D58A;border-radius:10px;padding:10px 14px;font-size:14px;line-height:1.7}
.sk{max-width:760px;margin:0 auto;padding:0 0 40px}
.sk h1{font-size:24px;margin:8px 0 6px}
.sk h2{font-size:18px;margin:34px 0 6px;padding-top:18px;border-top:2px solid var(--ink)}
.sk .lead,.sk .note{color:var(--ink-2);font-size:14px;line-height:1.8}
.sk-i{border-top:1px solid var(--line);padding:16px 0}
.sk-i .k{font-size:11px;font-weight:800;letter-spacing:.08em;color:var(--muted)}
.sk-i b{display:block;font-size:16px;line-height:1.5;margin:2px 0 10px}
.sk-box{position:relative;margin:8px 0 0}
.sk-box small{display:block;font-size:12px;font-weight:700;color:var(--muted);margin-bottom:4px}
.sk-box textarea{width:100%;box-sizing:border-box;font:inherit;font-size:15px;line-height:1.7;padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:var(--surface);color:var(--ink);resize:vertical}
.sk-box button{margin-top:6px;font:inherit;font-size:14px;font-weight:700;padding:8px 16px;border-radius:999px;border:1px solid var(--line);background:var(--surface);color:var(--ink);cursor:pointer}
.sk-box button.ok{background:var(--ink);color:var(--paper)}
.sk-w{font-size:12px;color:var(--muted);margin-left:8px}
.sk a.sk-x,.sk a.sk-x:visited{display:inline-block;margin:10px 0 4px;font-size:15px;font-weight:700;padding:10px 18px;border-radius:999px;background:var(--ink);color:var(--paper)!important;text-decoration:none}
"""

SHARE_JS = """<script>
document.querySelectorAll('.sk-box button').forEach(function(b){b.addEventListener('click',function(){
  var t=b.parentNode.querySelector('textarea');t.select();
  var done=function(){b.textContent='コピーしました';b.classList.add('ok');setTimeout(function(){b.textContent='コピー';b.classList.remove('ok')},1600)};
  if(navigator.clipboard){navigator.clipboard.writeText(t.value).then(done,function(){document.execCommand('copy');done()})}else{document.execCommand('copy');done()}
})});
</script>"""


def x_weight(t):
    """X counts most CJK characters as 2 and every link as 23."""
    w = 0
    for part in re.split(r'(https?://\S+)', t):
        if part.startswith('http'):
            w += 23
        else:
            w += sum(1 if ord(c) < 0x1100 else 2 for c in part)
    return w


def build_share_kit(days=7, req_days=4):
    """share/index.html — the owner's copy-and-paste desk (owner's OK, 21 Oct 2026). No AI, no tokens:
    for every STORY / column / DEEP of the last `days` days, a ready X post and a note line, each with the
    utm_source / utm_campaign that GoatCounter already records (same rule as LENS.md / DEEP.md);
    then the newest pages to ask Search Console to index, one URL per box. Not secret (all links are public),
    but noindex, not in the sitemap and not linked from the site."""
    now = RUN_NOW.astimezone(JST)
    since = now - timedelta(days=days)
    items = []
    for H in HUBS.values():
        ups = [u.get('at', '') for u in H.get('updates', [])]
        try:
            dt = datetime.fromisoformat(max(ups)) if ups else datetime.fromisoformat(H.get('checked', '') + 'T12:00:00+09:00')
        except Exception:
            continue
        S = H.get('story') or {}
        items.append((dt, 'STORY', f'/topics/{H["slug"]}/', H['slug'], H['title'], H.get('dek') or S.get('hook', '')))
    for x in ALL_COLS:
        src = ('deep/' if x['kind'] == 'deep' else 'lens/') + x['url'].strip('/').split('/')[-1] + '.json'
        J = load(src) or {}
        items.append((x['dt'], COL_TAG[x['kind']], x['url'], x['url'].strip('/').split('/')[-1], x['title'], J.get('dek', '')))
    for a in ALLARTS:  # 「ファンの声」 too (owner, 6 Nov 2026): its strong headline is made for X
        if a.get('kind') == 'voice':
            items.append((when(a), 'ファンの声', f'/news/{a["id"]}/', a['id'], a['title'], a.get('summary', '')))
    # the day's big news, 2 per day (owner, 13 Nov 2026): the stories the most outlets covered (same topic), 3+ outlets
    tc = __import__('collections').Counter(a.get('topic') for a in ALLARTS if a.get('topic'))
    byday = {}
    for a in ALLARTS:
        if a.get('kind', 'news') != 'news' or when(a) < since or tc.get(a.get('topic'), 0) < 3:
            continue
        byday.setdefault(when(a).date(), {}).setdefault(a['topic'], a)  # newest article of each topic that day
    for d, tops in byday.items():
        for a in sorted(tops.values(), key=lambda a: -tc[a['topic']])[:2]:
            items.append((when(a), 'ニュース', f'/news/{a["id"]}/', a['id'], a['title'], a.get('summary', '')))
    for dd in sorted({when(a).astimezone(JST).date() for a in ALLARTS if when(a) >= since}):  # the day's digest page (20 Nov 2026)
        if os.path.exists(os.path.join(ROOT, 'news', 'daily', dd.isoformat(), 'index.html')):
            lab = f'{dd.month}月{dd.day}日（{"月火水木金土日"[dd.weekday()]}）'
            items.append((datetime(dd.year, dd.month, dd.day, 23, 0, tzinfo=JST), 'まとめ', f'/news/daily/{dd.isoformat()}/', f'daily-{dd.isoformat()}',
                          f'F1ニュースまとめ {lab}', f'{lab}に世界の媒体が報じたF1の主なニュースを、1ページにまとめました。'))
    for d_, gslug, gname in GD_PAGES:  # the race-analysis page (owner, 24 Nov 2026)
        dt_ = (d_ if d_.tzinfo else d_.replace(tzinfo=JST)) + timedelta(days=1)  # a day after the race, so it stays in the kit for a week
        items.append((dt_, 'データ', f'/gp/{gslug}/data/', f'{gslug}-data', f'{gname} 決勝を図で見る',
                      '全員の1周ごとの順位、トップとの差、ペース、タイヤを図にしました。名前を押すと、ドライバーどうしを比べられます。'))
    for d_, gslug, gname in GQ_PAGES:  # the qualifying-analysis page, a little before its race in the kit (29 Nov 2026)
        dt_ = (d_ if d_.tzinfo else d_.replace(tzinfo=JST)) + timedelta(hours=23)
        items.append((dt_, 'データ', f'/gp/{gslug}/quali/', f'{gslug}-quali', f'{gname} 予選を図で見る',
                      '全員のポールとの差、チームメイトどうしの差、区間ごとの強さを図にしました。名前を押すと、その人の数字が開きます。'))
    items = sorted([i for i in items if i[0] >= since], key=lambda i: i[0], reverse=True)
    items.sort(key=lambda i: i[1] != 'データ')  # the race-analysis pages first (owner, 24 Nov 2026); the rest stays newest first

    def box(label, text, x=False):
        w = f'<span class="sk-w">X の文字数 {x_weight(text)}／280</span>' if x else ''
        return (f'<div class="sk-box"><small>{e(label)}</small><textarea rows="{8 if x else 3}" readonly>{e(text)}</textarea>'
                f'<button type="button">コピー</button>{w}</div>')

    blocks = []
    for dt, label, url, slug, title, dek in items:
        full = SITE + url
        xurl = f'{full}?utm_source=x&utm_campaign={slug}'
        nurl = f'{full}?utm_source=note&utm_campaign={slug}'
        head = f'【{label}】{title}'
        lead = re.sub(r'\s+', ' ', dek).strip()
        while lead and x_weight(f'{head}\n\n{lead}\n\n{xurl}') > 270:
            lead = lead[:-2].rstrip('、。 ') + '…'
        xt = f'{head}\n\n{lead}\n\n{xurl}' if lead and lead != '…' else f'{head}\n\n{xurl}'
        ogp = os.path.join(ROOT, url.strip('/'), 'og.png')
        card = (f'<a class="sk-card" href="{e(xurl)}" target="_blank" rel="noopener"><img src="{e(url)}og.png" alt="" loading="lazy"><span>X ではこの画像のカードになります。画像を押すと記事に飛びます。</span></a>'
                if os.path.exists(ogp) else '<p class="note">この記事には専用のカード画像がありません（サイト共通の画像になります）。</p>')
        blocks.append(f'<div class="sk-i"><span class="k">{e(label)} · {e(jst_text(dt))}</span><b>{e(title)}</b>'
                      + card
                      + box('X に投稿（画像は付けずに、この文だけを投稿）', xt, True)
                      + f'<a class="sk-x" href="https://x.com/intent/post?text={urllib.parse.quote(xt)}" target="_blank" rel="noopener">X の投稿画面を開く ↗</a>'
                      + box('note の本文に入れるリンク', f'続きは F1 Grid Walk で → {nurl}')
                      + '</div>')
    req = [SITE + u for dt, lb_, u, _, _, _ in items if dt >= now - timedelta(days=req_days) and lb_ != 'ニュース']
    for g in sorted(GPS.values(), key=lambda g: g['date']):
        if -7 <= (g['date'].date() - now.date()).days <= 10:
            req.insert(0, f'{SITE}/gp/{g["slug"]}/')
    req = list(dict.fromkeys(req))
    body = ('<div class="sk"><h1>共有キット</h1>'
            f'<p class="lead">オーナー用の作業ページです。最近 {days} 日の STORY・コラム・DEEP・ファンの声と、その日の大きなニュースについて、X と note に貼る文と、'
            'Search Console に出すURLを、ビルドのたびに自動で作っています。リンクには計測の印（utm）が付いているので、'
            'どの投稿から何人来たかが GoatCounter の「キャンペーン」に出ます。</p>'
            '<p class="note">サイトのどこからもリンクしておらず、検索にも出しません（中身はすべて公開中の記事のリンクです）。</p>'
            '<p class="sk-tip"><b>X に投稿するときは、画像を付けずに文だけを投稿してください。</b>文の最後のリンクから、X が記事の画像を大きなカードにして出します。そのカードの画像を押すと、記事に飛びます。'
            '画像を自分で付けると、カードが出なくなり、画像を押しても記事に飛ばなくなります。</p>'
            '<p class="sk-tip"><b>投稿におすすめの時間：夕方から夜（18時〜23時ごろ）。</b>これまでのアクセス解析では、X から来る人はこの時間に多くなっています。'
            '「ニュース」は、その日いちばん多くの媒体が報じた話題を、1日2本まで選んでいます。</p>'
            '<h2>X・note に貼る文</h2>' + (''.join(blocks) or '<p class="note">最近の記事はありません。</p>')
            + f'<h2>Search Console に出すURL</h2><p class="note">最近 {req_days} 日に出たページを、新しい順に並べています。開催前後のGPのページがあれば先頭に入ります。'
              '登録済みかどうかは、Search Console の「URL検査」で確かめてから出してください（1日10回ほどまで）。</p>'
            + ''.join(box('URL', u) for u in req) + '</div>' + SHARE_JS)
    write('share/index.html', page('共有キット｜F1グリッドウォーク', 'オーナー用の作業ページ', SITE + '/share/', body,
                                   f'<meta name="robots" content="noindex,nofollow">\n<style>{SHARE_CSS}</style>\n', og_type='website'))


VM_CSS = '''.vm{margin:18px 0}.vm-k{font-weight:800;font-size:13px;letter-spacing:.06em;color:#2F7A72;margin:0 0 6px}.vm-r{padding:10px 0 12px;border-top:1px solid var(--line)}.vm-h{margin:0;font-size:12.5px;color:#2F7A72}.vm-h b{color:var(--ink)}.vm-m{margin-left:8px;font-weight:800;font-size:11px;border:1px solid currentColor;border-radius:4px;padding:0 5px}.vm-s{float:right;font-size:11px}.vm-s a{color:var(--muted)}.vm-t{margin:4px 0 0;font-size:16px;line-height:1.7;font-weight:600}.vm-t.vm-big{font-size:20px;font-weight:800;color:#B0532C}.vm-q{margin:6px 0 0;padding:8px 12px;border-left:4px solid #2F7A72;background:var(--surface);border-radius:0 8px 8px 0}.vm-q p{margin:0;font-size:17px;font-weight:700;line-height:1.6}.vm-q small{display:block;margin-top:2px;font-size:11px;color:var(--muted)}.vm-qbig p{font-size:20px !important;color:#B0532C}.vm-c{margin:6px 0 0;font-size:14.5px;line-height:1.75;color:var(--ink-2,#3A3E37)}.vm-rest ul{margin:4px 0 0;padding-left:1.1em}.vm-rest li{font-size:14px;line-height:1.7;margin:3px 0}.vm-s2{font-size:11px}.vm-s2 a{color:var(--muted)}.vm-ed{margin-top:12px;background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:10px 14px}.vm-ed p{margin:4px 0 0;font-size:14.5px}'''

RELATED_CSS = """<style>
.rel{margin:34px 0 8px;padding-top:16px;border-top:2px solid var(--ink)}
.rel .rel-k{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:12px;font-weight:700;letter-spacing:.14em;color:var(--clay);margin:0}
.rel h2{font-size:20px;margin:2px 0 10px}
.rel a.rel-i{display:block;margin:8px 0 0;padding:10px 14px;border:1px solid var(--line);border-left:3px solid var(--clay);border-radius:10px;background:var(--surface);color:var(--ink);text-decoration:none;font-size:15px;font-weight:700;line-height:1.55}
.rel a.rel-i small{display:block;font-size:11px;font-weight:800;letter-spacing:.08em;color:var(--muted);margin-bottom:2px}
.rel a.rel-t{display:inline-block;margin:12px 0 0;font-size:14.5px;font-weight:700;color:var(--ink)}
.rel .nx{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:6px}
.rel a.nx-c{display:flex;flex-direction:column;justify-content:space-between;min-height:118px;padding:12px 14px;border-radius:14px;color:#fff;text-decoration:none;font-family:'Noto Serif JP','Hiragino Mincho ProN','Yu Mincho',serif;font-weight:900;font-size:15px;line-height:1.45}
.rel a.nx-c:first-child{grid-column:1/-1;min-height:130px;font-size:19px}
.rel a.nx-c small{align-self:flex-start;font-family:system-ui,sans-serif;font-size:10px;font-weight:800;letter-spacing:.08em;padding:3px 8px;border-radius:5px;background:rgba(255,255,255,.2);margin-bottom:8px}
.rel a.nx-c span.go{font-family:system-ui,sans-serif;font-size:12px;font-weight:800;margin-top:8px;opacity:.9}
.rel .nx-STORY{background:#1F2420}.rel a.nx-STORY small{background:#FFEE9A;color:#1F2420}
.rel .nx-DEEP{background:#8E2F3B}.rel .nx-WORLD{background:#B8673F}.rel .nx-OFF{background:#2F6B66}
.rel .nx-p{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.rel .nx-p a{border:1px solid var(--line);border-radius:999px;padding:6px 14px;font-size:13.5px;font-weight:700;text-decoration:none;color:var(--ink);background:var(--surface)}
.rel .nx-p a b{color:var(--clay)}
</style>"""


def page_entities(text, teams):
    """Teams and people a page is about, read from its title and lead (no AI; names from teams.json / people.json)."""
    ents = set()
    for k, t in teams.items():
        names = [t.get('name') or k] + list(t.get('drivers') or [])
        if any(n and n in text for n in names):
            ents.add('team:' + k)
        if t.get('pu') and t['pu'] in text:
            ents.add('pu:' + t['pu'])
    ents |= {'person:' + i for i in people_in(text)}
    return ents


def people_in(text):
    """People named in a text, in the order they appear. Two-kanji surnames (角田, 岩佐, 平川) count when only one
    person has them; before 23 Dec 2026 they were skipped, so Japanese drivers rarely matched."""
    if not hasattr(people_in, 'shared'):
        cnt = {}
        for q in PEOPLE:
            for nm in set([q['name']] + (q.get('aliases') or [])):
                cnt[nm] = cnt.get(nm, 0) + 1
        people_in.shared = {k for k, v in cnt.items() if v > 1}
    found = {}
    for pp in PEOPLE:
        short = [a for a in [pp['name']] + (pp.get('aliases') or [])
                 if (len(a) >= 3 or re.fullmatch(r'[一-龯]{2}', a) and a not in people_in.shared) and not re.fullmatch(r'[A-Za-z ]+', a)]
        hit = [a for a in short if a in text]
        if hit:
            found[pp['id']] = hit
    # a name that only appears inside another person's longer name is not that person (サッシャ in サッシャ・フェネストラズ,
    # reported by the column desk, 16 Dec 2026)
    longer = [a for v in found.values() for a in v]
    at = {}
    for pid, hit in found.items():
        t2 = _strip_longer(text, [b for b in longer if any(a in b and a != b for a in hit) and b not in hit])
        ix = [t2.find(a) for a in hit if a in t2]
        if ix:
            at[pid] = min(ix)
    return sorted(at, key=at.get)


def _strip_longer(text, longs):
    for b in sorted(longs, key=len, reverse=True):
        text = text.replace(b, '\0')
    return text


def add_related(n=3):
    """「この話の続き」at the end of every column and DEEP issue (owner's OK, 22 Oct 2026): STORYs, columns and
    DEEP issues about the same people / teams, best match first, then the team page. A shared person counts 2,
    a shared team or engine maker 1; at least 2 is needed, so a single team name alone does not make a link."""
    teams = (load('teams.json', {}) or {}).get('teams', {})
    pages = []
    for H in HUBS.values():
        S = H.get('story') or {}
        ups = [u.get('at', '') for u in H.get('updates', [])]
        pages.append(('STORY', f'/topics/{H["slug"]}/', H['title'], ' '.join([H['title'], H.get('dek', ''), S.get('hook', '')]), max(ups) if ups else ''))
    for x in ALL_COLS:
        J = load(('deep/' if x['kind'] == 'deep' else 'lens/') + x['url'].strip('/').split('/')[-1] + '.json') or {}
        pages.append((COL_TAG[x['kind']], x['url'], x['title'], ' '.join([x['title'], J.get('dek', ''), J.get('noteTags', '')]), x['dt'].isoformat()))
    ents = {u: page_entities(t, teams) for _, u, _, t, _ in pages}
    # who a page is really about = the people in its headline (23 Dec 2026: only 1 card in 3 under a news story was
    # about the story's own person, because the score counted every name in passing)
    lead = {u: people_in(t2) for _, u, t2, _, _ in pages}
    adate = {f'/news/{a.get("id")}/': a.get('published', '') for a in ((load('news/archive.json', {}) or {}).get('articles') or {}).values()}
    day = lambda t_: datetime.strptime(t_[:10], '%Y-%m-%d')
    atitle = {f'/news/{a.get("id")}/': a.get('title', '') for a in ((load('news/archive.json', {}) or {}).get('articles') or {}).values()}
    txts = {u: t for _, u, _, t, _ in pages}
    targets = [u for _, u, _, _, _ in pages if not u.startswith('/topics/')]
    for a in ((load('news/archive.json', {}) or {}).get('articles') or {}).values():  # news pages (owner, 11 Nov 2026)
        if not ID_OK.match(a.get('id', '')):
            continue
        u = f'/news/{a["id"]}/'
        txts[u] = ' '.join([a.get('title', ''), a.get('summary', '')])
        ents[u] = page_entities(txts[u], teams)
        targets.append(u)
    def w(e_):
        return 2 if e_.startswith('person:') else 1
    for url in targets:
        f = os.path.join(ROOT, url.strip('/'), 'index.html')
        if not os.path.exists(f):
            continue
        with open(f, encoding='utf-8') as fh:
            h = fh.read()
        mk = f'<!--related:{url}-->'
        if mk not in h:
            continue
        mine = ents[url]
        news_lead = people_in(atitle[url])[:2] if url in atitle else []
        scored = []
        for lb2, u2, t2, _, d2 in pages:
            if u2 == url:
                continue
            sc = sum(w(e_) for e_ in mine & ents[u2])
            if news_lead:  # a news story: its own person first (headline over lead), and pieces from the same weeks
                sc = min(sc, 4)
                for i_, (hd, tx) in enumerate(((20, 14), (8, 5))[:len(news_lead)]):
                    sc += hd if news_lead[i_] in lead[u2] else tx if 'person:' + news_lead[i_] in ents[u2] else 0
                gap = abs((day(d2) - day(adate[url])).days) if d2 and adate.get(url) else 999
                sc += 8 if gap <= 10 else 5 if gap <= 30 else 2 if gap <= 60 else 0
            if sc >= 2:
                scored.append((sc, d2, lb2, u2, t2))
        scored.sort(key=lambda r: (r[0], r[1]), reverse=True)
        if len(scored) < n:  # top up with pages sharing one name, newest first (owner, 30 Oct 2026)
            have = {r[3] for r in scored}
            weak = sorted([(1, d2, lb2, u2, t2) for lb2, u2, t2, _, d2 in pages if u2 != url and u2 not in have and mine & ents[u2]],
                          key=lambda r: r[1], reverse=True)
            scored += weak[:n - len(scored)]
        tm = [e_[5:] for e_ in sorted(mine) if e_.startswith('team:')]
        tm = [k for k in tm if os.path.exists(os.path.join(ROOT, 'teams', k, 'index.html'))]
        box = ''
        # 「次に読む」 as big cards, a STORY first when there is one (owner, 30 Oct 2026)
        top = scored[:n]
        st = next((r for r in scored[:6] if r[2] == 'STORY' and (not news_lead or r[0] >= top[0][0] - 8)), None)
        if st and st not in top:
            top = [st] + top[:n - 1]
        top.sort(key=lambda r: r[2] != 'STORY')
        mytxt = txts.get(url, '')
        def pos(pp):
            ix = [mytxt.find(a) for a in [pp['name']] + (pp.get('aliases') or []) if len(a) >= 2 and mytxt.find(a) >= 0]
            return min(ix) if ix else 10 ** 6
        drv = sorted([pp for pp in PEOPLE if 'person:' + pp['id'] in mine and 'ドライバー' in pp.get('role', '') and 'エンジニア' not in pp.get('role', '')], key=pos)[:3]
        if scored or tm or drv:
            box = ('<section class="rel"><p class="rel-k">READ NEXT</p><h2>次に読む</h2><div class="nx">'
                   + ''.join(f'<a class="nx-c nx-{e(lb2.split()[0])}" href="{e(u2)}" data-track="click/rel{e(url)}"><small>{e(lb2)}</small>{e(t2)}<span class="go">読む →</span></a>' for _, _, lb2, u2, t2 in top)
                   + '</div>'
                   + ('<div class="nx-p">' + ''.join(f'<a href="/deep/rules/person-{e(pp["id"])}/" data-track="click/rel-person/{e(pp["id"])}"><b>{e(pp["name"])}</b>のページ（近況・うわさ）→</a>' for pp in drv) + '</div>' if drv else '')
                   + ''.join(f'<a class="rel-t" href="/teams/{e(k)}/" data-track="click/rel-team/{e(k)}">{e(teams[k].get("name", k))}の記事を、まとめて読む →</a><br>' for k in tm[:2])
                   + '</section>' + RELATED_CSS)
        write(url.strip('/') + '/index.html', h.replace(mk, box))


def driver_person(short):
    """people.json entry for a driver's short name in teams.json (drivers first)."""
    c = [p for p in PEOPLE if short == p['name'] or short in (p.get('aliases') or []) or p['name'].endswith('・' + short)]
    c.sort(key=lambda p: p.get('role') != 'ドライバー')
    return c[0] if c else None


MEMBER_GROUPS = [  # (label, pattern) — first match wins (owner's OK, 22 Oct 2026)
    ('reserve', 'リザーブ', r'リザーブ|テストドライバー|テスト兼|サードドライバー|シミュレーター|開発ドライバー'),
    ('mgmt', '代表・経営', r'チーム代表|副チーム代表|チーム副代表|CEO|会長|オーナー|株主|創業者|チェアマン'),
    ('race', 'レース現場', r'レースエンジニア|スポーティングディレクター|トラックサイド|ヘッド・オブ・レーシング|パフォーマンスエンジニア|レーシングディレクター|チーフトラックサイド'),
    ('tech', '技術', r'テクニカル|技術|CTO|チーフデザイナー|パワートレイン|パワーユニット|空力|エアロ|エンジニアリング|パフォーマンス|デザイン|コンサルタント'),  # column desk request, 13 Nov 2026
    ('mgmt', '代表・経営', r'.'),
]


def engineers_of(d):
    """Engineers whose role names this driver (「レースエンジニア（ノリス担当）」, 「…アントネッリのレースエンジニア」)."""
    short = [a for a in [d['name'].split('・')[-1]] + (d.get('aliases') or []) if len(a) >= 3 and not re.fullmatch(r'[A-Za-z .]+', a)]
    return [q for q in PEOPLE if q is not d and 'エンジニア' in q.get('role', '') and q.get('role') != 'ドライバー'
            and any(a in q['role'] for a in short)]


def team_members(k):
    """Everyone in people.json who works for team k, by group, most-read first; principal first."""
    t = TEAMS_ALL.get(k) or {}
    name = t.get('name') or ''
    ds = {x['id'] for x in team_people(k)[0]}
    out = {}
    for p in PEOPLE:
        if not name or not p.get('org', '').startswith(name) or p['id'] in ds or p.get('role') == 'ドライバー':
            continue
        g = next((gk for gk, _, pat in MEMBER_GROUPS if re.search(pat, p.get('role', ''))), 'mgmt')
        out.setdefault(g, []).append(p)
    for g, ps in out.items():
        ps.sort(key=lambda p: (not ('チーム代表' in p['role'] and not p['role'].startswith('副')), -READ_COUNT.get('person-' + p['id'], 0), p['name']))
    return out


def team_people(k):
    """(drivers, principal) for a team key: people.json entries, principal = チーム代表 of that team."""
    t = TEAMS_ALL.get(k) or {}
    ds = [x for x in (driver_person(d) for d in t.get('drivers', [])) if x]
    name = t.get('name') or ''
    pr = [p for p in PEOPLE if name and p.get('org', '').startswith(name) and 'チーム代表' in p.get('role', '') and not p.get('role', '').startswith('副')]
    return ds, (pr[0] if pr else None)


DRV_CSS = """
.drv-more{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 4px}.drv-more a{border:1px solid var(--line);border-radius:999px;padding:6px 14px;font-size:14px;font-weight:800;text-decoration:none;color:var(--ink);background:var(--surface)}
.drv h1{font-size:26px;margin:6px 0 4px}
.drv .lead{color:var(--ink-2);font-size:14.5px;line-height:1.8;margin:0 0 18px}
.drv h2{font-size:18px;margin:30px 0 8px;padding-top:14px;border-top:2px solid var(--ink)}
.drv-hot a{display:block;margin:8px 0 0;padding:10px 14px;border:1px solid var(--line);border-left:3px solid var(--clay);border-radius:10px;background:var(--surface);color:var(--ink);text-decoration:none}
.drv-hot b{display:block;font-size:16px}
.drv-hot span{display:block;font-size:13px;color:var(--ink-2);line-height:1.6;margin-top:2px}
.drv-tm{border-top:1px solid var(--line);padding:12px 0 10px}
.drv-tm .tn{display:flex;align-items:center;gap:8px;font-size:15px;font-weight:800;color:var(--ink);text-decoration:none;margin-bottom:8px;padding:4px 0}
.drv-tm .tn i{display:inline-block;width:18px;height:6px;border-radius:3px}
.drv-tm .ds{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.drv-tm .ds a{display:block;padding:9px 12px;border:1px solid var(--line);border-radius:10px;background:var(--surface);color:var(--ink);text-decoration:none}
.drv-tm .ds b{display:block;font-size:15.5px;line-height:1.4}
.drv-tm .ds small{display:block;font-size:12px;color:var(--muted);margin-top:2px}
"""


def build_drivers(by_term):
    """drivers/index.html — the bottom bar's ドライバー tab (owner's OK, 22 Oct 2026): this season's grid by team,
    each name leading to the person's page (reading first, then news). Built from teams.json + people.json only."""
    T = load('teams.json', {}) or {}
    teams, order = T.get('teams', {}), T.get('order', [])
    find = driver_person
    grid, drivers = [], []
    for k in order:
        t = teams.get(k) or {}
        cards = []
        for d in t.get('drivers', []):
            p = find(d)
            if not p:
                continue
            reads = [r for r in by_term.get('person-' + p['id'], []) if 'person-' + p['id'] in READ_CENTRAL.get(r[1], ())]
            nn = len(person_news(p, ALLARTS))
            drivers.append((p, reads))
            sub = f'読み物 {len(reads)}本' if reads else ('ニュースあり' if nn else '')
            cards.append(f'<a href="{rb_url("person-" + p["id"])}" data-track="click/drivers/{e(p["id"])}"><b>{e(p["name"])}</b>' + (f'<small>{e(sub)}</small>' if sub else '') + '</a>')
        if not cards:
            continue
        tn = f'<i style="background:{e(t.get("c1", "#888"))}"></i>{e(t.get("name", k))}'
        head = (f'<a class="tn" href="/teams/{e(k)}/" data-track="click/drivers/team/{e(k)}">{tn} →</a>' if os.path.exists(os.path.join(ROOT, 'teams', k, 'index.html'))
                else f'<span class="tn">{tn}</span>')
        grid.append(f'<div class="drv-tm">{head}<div class="ds">{"".join(cards)}</div></div>')
    # drivers in the newest reading, newest first (one per driver)
    hot, rank = [], []
    for p, reads in drivers:
        top = [r for r in reads if 'person-' + p['id'] in READ_TITLE.get(r[1], ())]
        if top:
            rank.append((top[0], p))
    order_urls = {}
    for H in hubs_newest():
        ups = [u.get('at', '') for u in H.get('updates', [])]
        order_urls[f'/topics/{H["slug"]}/'] = max(ups) if ups else ''
    for x in ALL_COLS:
        order_urls[x['url']] = x['dt'].isoformat()
    rank.sort(key=lambda r: order_urls.get(r[0][1], ''), reverse=True)
    used_u = set()
    for (lb, u, ttl), p in rank:
        if u in used_u or len(hot) >= 3:
            continue
        used_u.add(u)
        hot.append(f'<a href="{rb_url("person-" + p["id"])}" data-track="click/drivers/hot/{e(p["id"])}"><b>{e(p["name"])}</b><span>{e(lb)}「{e(ttl)}」</span></a>')
    body = ('<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › ドライバー</nav><div class="drv">'
            f'<h1>ドライバー</h1><p class="lead">{e(T.get("season", "2026"))}年のF1を走る{len(drivers)}人を、チームごとに並べています。名前を押すと、その人の STORY・コラム・ニュースをまとめて読めます。</p>'
            + '<p class="drv-more"><a href="/drivers/japan/" data-track="click/drivers/japan">日本人ドライバーのページ →</a><a href="/drivers/engineers/" data-track="click/drivers/engineers">レースエンジニア一覧 →</a><a href="/drivers/bosses/" data-track="click/drivers/bosses">チーム代表・首脳陣の一覧 →</a></p>'
            + (f'<h2>最近の読み物の主役</h2><div class="drv-hot">{"".join(hot)}</div>' if hot else '')
            + '<h2>チームとドライバー</h2>' + ''.join(grid) + '</div>')
    url = SITE + '/drivers/'
    ch_ = write('drivers/index.html', page('F1ドライバー一覧 2026｜チームごとの22人と記事｜F1グリッドウォーク',
                                     f'{T.get("season", "2026")}年のF1ドライバー{len(drivers)}人をチームごとに。名前から、その人のSTORY・コラム・ニュースへ。', url, body,
                                     f'<style>{DRV_CSS}</style>\n', og_type='website'))
    return [(url, lastmod_of(url, ch_), 'daily', '0.7')] + build_engineers(teams, order) + build_bosses(teams, order) + build_japan()


JP_DRIVERS = ['yuki-tsunoda', 'ryo-hirakawa', 'ayumu-iwasa', 'ritomo-miyata', 'kakunoshin-ohta', 'taito-kato', 'hiyu-yamakoshi']
JP_PEOPLE = ['ayao-komatsu', 'shintaro-orihara', 'koji-watanabe', 'kazuki-nakajima']
XP_CSS = '''.xp h1{font-size:26px;margin:6px 0 4px}.xp .lead{color:var(--muted);line-height:1.8}
.xp h2{font-size:18px;margin:26px 0 8px;padding-top:12px;border-top:2px solid var(--ink)}
.xp table{width:100%;border-collapse:collapse;font-size:14.5px}.xp th,.xp td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
.xp th{font-size:12px;color:var(--muted)}.xp td a{font-weight:700;color:var(--ink)}.xp td small{display:block;color:var(--muted);font-size:11.5px}
.xp .tmh td{background:var(--surface);font-weight:800;font-size:13px}.xp .tmh i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.jp-c{border:1px solid var(--line);border-radius:14px;padding:12px 14px;margin:10px 0;background:var(--surface)}
.jp-c h3{margin:0;font-size:18px}.jp-c h3 a{color:var(--ink);text-decoration:none}.jp-c .r{font-size:12.5px;color:var(--muted);margin:2px 0 6px}
.jp-c ul{margin:0;padding:0;list-style:none}.jp-c li{padding:5px 0;border-top:1px dashed var(--line);font-size:14px;line-height:1.55}.jp-c li a{color:var(--ink);font-weight:700;text-decoration:none}
.jp-c li small{color:var(--muted);font-size:11px;margin-left:4px}.jp-c .go{display:inline-block;margin-top:6px;font-size:13px;font-weight:800;color:var(--clay)}
.jp-l{list-style:none;margin:0;padding:0}.jp-l li{padding:7px 0;border-top:1px solid var(--line)}.jp-l a{font-weight:700;color:var(--ink);text-decoration:none}
.jp-l .fk{display:inline-block;font-size:10.5px;font-weight:800;border:1px solid currentColor;border-radius:4px;padding:0 5px;margin-right:6px;color:#2F6B66}
.jp-p{display:flex;flex-wrap:wrap;gap:8px}.jp-p a{border:1px solid var(--line);border-radius:999px;padding:5px 12px;font-size:13.5px;font-weight:700;text-decoration:none;color:var(--ink);background:var(--surface)}'''


def _crumb(name):
    return f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/drivers/">ドライバー</a> › {e(name)}</nav>'


def build_engineers(teams, order):
    """drivers/engineers/ — every driver and the engineers on their radio, team by team (owner's OK, 6 Nov 2026)."""
    rows, n = [], 0
    for k in order:
        t = teams.get(k) or {}
        ds = [driver_person(d) for d in t.get('drivers', [])]
        ds = [d for d in ds if d]
        if not ds:
            continue
        rows.append(f'<tr class="tmh"><td colspan="2"><i style="background:{e(t.get("c1", "#888"))}"></i>{e(t.get("name", k))}</td></tr>')
        for d in ds:
            engs = engineers_of(d)
            n += len(engs)
            cell = ''.join(f'<a href="{rb_url("person-" + x["id"])}" data-track="click/eng/{e(x["id"])}">{e(x["name"])}</a><small>{e(x["role"])}</small>' for x in engs) or '<small>まだ人物辞典にいません</small>'
            rows.append(f'<tr><td><a href="{rb_url("person-" + d["id"])}" data-track="click/eng/drv/{e(d["id"])}">{e(d["name"])}</a></td><td>{cell}</td></tr>')
    body = (_crumb('レースエンジニア一覧') + '<div class="xp"><h1>F1 レースエンジニア一覧 2026</h1>'
            '<p class="lead">無線でドライバーと話すレースエンジニアを、チームとドライバーごとに並べました。名前を押すと、その人の経歴や、担当ドライバーとの話が読めます。中身は人物辞典から自動で作っています。</p>'
            '<table><thead><tr><th>ドライバー</th><th>レースエンジニアなど</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>'
            '<p class="lead" style="margin-top:14px"><a href="/drivers/">← ドライバー一覧</a>　<a href="/drivers/bosses/">チーム代表・首脳陣の一覧 →</a>　<a href="/deep/rules/">用語・人物の辞典 →</a></p></div>')
    url = SITE + '/drivers/engineers/'
    ch_ = write('drivers/engineers/index.html', page('F1レースエンジニア一覧 2026｜ドライバーと担当エンジニア｜F1グリッドウォーク',
          f'2026年のF1、ドライバーごとの担当レースエンジニア（{n}人）。ボニントン、ランビアーゼなど、無線の声の主を一覧に。', url, body,
          f'<style>{XP_CSS}</style>\n', og_type='website'))
    return [(url, lastmod_of(url, ch_), 'weekly', '0.6')]


BOSS_GROUPS = [('チーム代表', ('チーム代表', '副代表')),
               ('技術のトップ', ('テクニカル', 'CTO', '技術', 'デザイナー', '空力', 'エアロ', 'エンジニアリング', 'パフォーマンス', 'デザイン', 'コンサルタント')),
               ('レースの現場', ('スポーティング', 'レーシングディレクター', 'トラックサイド', 'レーシング・オフィサー', 'マネージング・ディレクター')),
               ('経営・そのほか', ())]


def build_bosses(teams, order):
    """drivers/bosses/ — team principals, technical heads and owners, team by team, from people.json
    (owner's OK, 13 Nov 2026; same idea as drivers/engineers/, which brings readers from Google)."""
    rows, n = [], 0
    for k in order:
        t = teams.get(k) or {}
        ppl = [p for p in PEOPLE if p.get('org') == t.get('name') and 'ドライバー' not in p.get('role', '')
               and not re.search(r'レースエンジニア|パフォーマンスエンジニア', p.get('role', ''))]  # race engineers are on drivers/engineers/
        if not ppl:
            continue
        groups = {g: [] for g, _ in BOSS_GROUPS}
        for p in ppl:
            g = next((g for g, keys in BOSS_GROUPS if keys and any(x in p['role'] for x in keys)), '経営・そのほか')
            groups[g].append(p)
        rows.append(f'<tr class="tmh"><td colspan="2"><i style="background:{e(t.get("c1", "#888"))}"></i>{e(t.get("name", k))}</td></tr>')
        for g, _ in BOSS_GROUPS:
            if groups[g]:
                n += len(groups[g])
                cell = ''.join(f'<a href="{rb_url("person-" + x["id"])}" data-track="click/boss/{e(x["id"])}">{e(x["name"])}</a><small>{e(x["role"])}</small>' for x in groups[g])
                rows.append(f'<tr><td>{e(g)}</td><td>{cell}</td></tr>')
    body = (_crumb('チーム代表・首脳陣の一覧') + '<div class="xp"><h1>F1 チーム代表・首脳陣の一覧 2026</h1>'
            '<p class="lead">11チームのチーム代表、技術のトップ、レースの現場を仕切る人、経営者やオーナーなどを、チームごとに並べました。名前を押すと、その人の経歴や最近の発言が読めます。中身は人物辞典から自動で作っています。</p>'
            '<table><thead><tr><th>役割</th><th>名前と肩書き</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>'
            '<p class="lead" style="margin-top:14px"><a href="/drivers/">← ドライバー一覧</a>　<a href="/drivers/engineers/">レースエンジニア一覧 →</a>　<a href="/deep/rules/">用語・人物の辞典 →</a></p></div>')
    url = SITE + '/drivers/bosses/'
    ch_ = write('drivers/bosses/index.html', page('F1チーム代表・首脳陣の一覧 2026｜ウォルフ、小松、バスールほか｜F1グリッドウォーク',
          f'2026年のF1、11チームのチーム代表・テクニカルディレクター・オーナーなど{n}人を、チームごとに一覧に。', url, body,
          f'<style>{XP_CSS}</style>\n', og_type='website'))
    return [(url, lastmod_of(url, ch_), 'weekly', '0.6')]


def build_about():
    """about/ — who runs the site and how its pieces are made (owner's OK, 20 Nov 2026; for Google Discover / E-E-A-T)."""
    secs = [
        ('このサイトについて', [
            'F1 Grid Walk（F1グリッドウォーク）は、世界のF1ニュースを日本語で読めるようにする、非公式のファンサイトです。運営は「F1 Grid Walk 編集部」です。',
            'Formula 1、FIA、各チームとは関係ありません。',
            '更新は毎日です。']),
        ('記事の作り方', [
            '<b>ニュース</b>：海外と日本のF1媒体の記事から、見出しの翻訳と、独自の短い要約を作り、元の記事へのリンクを付けています。翻訳と要約には AI を使っています。どの媒体を読むか、どう要約するかの決まりは編集部が決め、AI はそれに沿って作業します。記事の著作権は、それぞれの媒体にあります。',
            '<b>コラム・STORY・DEEP</b>：複数の報道や公式の発表を読み比べて、背景や意味をまとめた読み物です。AI を使って書いていますが、事実は公式の資料や信頼できる報道で確かめてから載せます。確かめられないことは書かず、推測は推測と分かるように書きます。',
            '<b>用語・人物辞典</b>：F1の用語と、ドライバー、エンジニア、チーム代表などの人物を説明しています。肩書きや経歴は出典を確かめて載せ、各ページに確かめた日と出典を書いています。',
            '<b>ファンの声</b>：公開されている声を、出どころを書いたうえで短く引用・要約しています。']),
        ('制作の流れ', [
            '<table class="ab-t"><tr><th>記事の集め方</th><td>AI が手伝う（読む媒体の一覧は編集部が決める）</td></tr>'
            '<tr><th>翻訳・要約</th><td>AI が手伝う</td></tr>'
            '<tr><th>コラム・STORY の下書き</th><td>AI が手伝う</td></tr>'
            '<tr><th>事実の確認</th><td>公式の資料と、信頼できる報道で確かめる</td></tr>'
            '<tr><th>載せるかどうか</th><td>F1 Grid Walk 編集部が決める</td></tr>'
            '<tr><th>訂正するかどうか</th><td>F1 Grid Walk 編集部が決める</td></tr></table>'
            '<style>.ab-t{width:100%;border-collapse:collapse;font-size:14px;margin-top:4px}.ab-t th,.ab-t td{border-top:1px solid var(--line);padding:9px 6px;text-align:left;vertical-align:top}.ab-t th{width:38%;font-weight:800}</style>']),
        ('間違いの訂正', [
            '間違いが分かったときは、はっきり訂正します。人物辞典の「確認した日」も、そのときに新しくします。',
            'これまでの訂正は、<a href="/corrections/">訂正の記録</a>にまとめています。']),
        ('アクセス解析', [
            'ページがどれくらい読まれたかを知るために、GoatCounter を使っています。Cookie を使わず、個人を特定する情報は集めない仕組みです。',
            'また来てくれた人の数を知るために、ブラウザに「最後に来た日付」だけを残しています（localStorage）。名前やメールなど、個人が分かる情報は残しません。ブラウザの履歴やサイトのデータを消すと、なくなります。',
            '1回の訪問で何本の記事を読んだかを知るために、開いた記事のページの場所だけを、そのタブを閉じるまでブラウザに残しています（sessionStorage）。']),
    ]
    body = ('<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › 運営者情報・編集方針</nav>' + '<div class="xp"><h1>運営者情報・編集方針</h1>'
            + ''.join(f'<h2 class="rbp-sh">{e(h)}</h2>' + ''.join(f'<p class="lead">{x}</p>' for x in ps) for h, ps in secs)
            + '<p class="lead" style="margin-top:18px"><a href="/">← トップへ</a></p></div>')
    url = SITE + '/about/'
    ld = {'@context': 'https://schema.org', '@type': 'AboutPage', 'name': '運営者情報・編集方針', 'url': url, 'publisher': PUBLISHER}
    ch_ = write('about/index.html', page('運営者情報・編集方針｜F1グリッドウォーク',
          'F1 Grid Walk（F1グリッドウォーク）の運営者と、ニュース・コラム・用語辞典の作り方、AI の使い方、訂正の方針。', url, body,
          f'<style>{XP_CSS}</style>\n<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>\n', og_type='website'))
    return [(url, lastmod_of(url, ch_), 'monthly', '0.3')]


CORR_RE = re.compile(r'【(\d{1,2})月(\d{1,2})日\s*訂正】([^【]+)')


def build_corrections():
    """corrections/ — every correction the site has marked in a published text as 【M月D日 訂正】, newest first
    (outside review, owner's OK pending, 27 Nov 2026). Built from the texts themselves, so a new marked correction shows up by itself."""
    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for v in x.values():
                yield from strings(v)
        elif isinstance(x, list):
            for v in x:
                yield from strings(v)
    found = {}
    srcs = [('lens', '/lens/{}/'), ('deep', '/deep/{}/'), ('topics', '/topics/{}/')]
    for d, pat in srcs:
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith('.json'):
                continue
            try:
                J = json.load(open(os.path.join(d, fn), encoding='utf-8'))
            except Exception:
                continue
            if not isinstance(J, dict) or not J.get('title'):
                continue
            slug = J.get('slug') or fn[:-5]
            year = str(J.get('published') or '')[:4] or '2026'
            for t in strings(J):
                for m in CORR_RE.finditer(t):
                    key = (slug, m.group(3).strip())
                    found[key] = {'dt': f'{year}-{int(m.group(1)):02d}-{int(m.group(2)):02d}', 'u': pat.format(slug),
                                  'title': re.sub(r'<[^>]+>', '', J['title']), 'txt': m.group(3).strip()}
    items = sorted(found.values(), key=lambda x: (x['dt'], x['u']), reverse=True)
    li = ''.join(f'<li><time datetime="{x["dt"]}">{int(x["dt"][5:7])}月{int(x["dt"][8:10])}日</time>'
                 f'<a href="{e(x["u"])}" data-track="click/corrections/item">{e(x["title"])}</a><p>{e(x["txt"])}</p></li>' for x in items)
    body = ('<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/about/">運営者情報・編集方針</a> › 訂正の記録</nav>'
            '<div class="xp"><h1>訂正の記録</h1>'
            '<p class="lead">F1 Grid Walk が公開したあとに、事実の間違いを直した記録です。新しい順に並べています。</p>'
            '<p class="lead">直した記事には、本文の中にも「【○月○日 訂正】」と書いて、何をどう直したかを残しています。黙って直すことはしません。</p>'
            + (f'<ul class="corr">{li}</ul>' if items else '<p class="lead">いまのところ、訂正はありません。</p>')
            + '<p class="lead" style="margin-top:18px"><a href="/about/">← 運営者情報・編集方針へ</a></p></div>')
    css = ('.corr{list-style:none;padding:0;margin:14px 0}.corr li{border-top:1px solid var(--line);padding:12px 0}'
           '.corr time{display:block;font-size:12.5px;font-weight:800;color:var(--muted)}.corr a{font-weight:800;line-height:1.6}'
           '.corr p{margin:6px 0 0;font-size:14px;line-height:1.8}')
    url = SITE + '/corrections/'
    ch_ = write('corrections/index.html', page('訂正の記録｜F1グリッドウォーク',
          'F1 Grid Walk（F1グリッドウォーク）が公開後に事実の間違いを直した記録。どの記事を、いつ、どう直したか。', url, body,
          f'<style>{XP_CSS}{css}</style>\n', og_type='website'))
    return [(url, lastmod_of(url, ch_), 'weekly', '0.3')]


def build_japan():
    """drivers/japan/ — Japanese drivers: news, rumours, columns, STORY and fan voices (owner's OK, 6 Nov 2026)."""
    byid = {q['id']: q for q in PEOPLE}
    ppl = [byid[i] for i in JP_DRIVERS if i in byid]
    cards, names = [], []
    for q in ppl:
        nm = [x for x in _kw_names([q['name']] + (q.get('aliases') or [])) if x not in PERSON_STOP and (len(x) >= 3 or re.search(r'[一-龯]', x))]
        names += nm
        hits = person_news(q, ALLARTS, n=4)
        li = ''.join(f'<li><a href="/news/{e(a["id"])}/" data-track="click/japan/news">{e(a["title"])}</a><small>{e(a["source"])} · {when(a).astimezone(JST).month}/{when(a).astimezone(JST).day}</small></li>' for a in hits[:3])
        cards.append(f'<div class="jp-c"><h3><a href="{rb_url("person-" + q["id"])}" data-track="click/japan/{e(q["id"])}">{e(q["name"])}</a></h3>'
                     f'<p class="r">{e(q["role"])}</p>' + (f'<ul>{li}</ul>' if li else '<p class="r">最近のニュースはまだありません。</p>')
                     + f'<a class="go" href="{rb_url("person-" + q["id"])}" data-track="click/japan/{e(q["id"])}/more">近況・うわさを全部見る →</a></div>')
    hit = lambda t: any(_kw_hit(x, t) for x in names)
    sto = [H for H in hubs_newest() if hit(' '.join([H.get('title', ''), H.get('dek', ''), (H.get('story') or {}).get('hook', '')]))][:4]
    cols = [x for x in ALL_COLS if hit(x['title'] + ' ' + x.get('txt', ''))][:10]
    vo = [a for a in ALLARTS if a.get('kind') == 'voice' and hit(' '.join([a['title'], a.get('summary', '')] + [v.get('text', '') for v in a.get('voices') or []]))][:3]
    rd = ''.join(f'<li><span class="fk" style="color:#1F2420">STORY</span><a href="/topics/{e(H["slug"])}/">{e(H["title"])}</a></li>' for H in sto)
    rd += ''.join(f'<li><span class="fk">{e(COL_TAG.get(x["kind"], "コラム"))}</span><a href="{e(x["url"])}">{e(x["title"])}</a></li>' for x in cols)
    rd += ''.join(f'<li><span class="fk" style="color:#2F7A72">ファンの声</span><a href="/news/{e(a["id"])}/">{e(a["title"])}</a></li>' for a in vo)
    jp2 = [byid[i] for i in JP_PEOPLE if i in byid]
    body = (_crumb('日本人ドライバー') + '<div class="xp"><h1>F1と日本人ドライバー 2026</h1>'
            '<p class="lead">角田裕毅、平川亮、岩佐歩夢、そして F2・F3 で上を目指す若手まで。日本人ドライバーの近況、うわさ、コラムを1ページに集めました。毎日自動で新しくなります。</p>'
            + ''.join(cards)
            + (f'<h2>日本人ドライバーの読み物</h2><ul class="jp-l">{rd}</ul>' if rd else '')
            + ('<h2>F1の日本人関係者</h2><div class="jp-p">' + ''.join(f'<a href="{rb_url("person-" + q["id"])}"><b>{e(q["name"])}</b>（{e(re.sub(r"（.*?）", "", q["org"]))}）</a>' for q in jp2) + '</div>' if jp2 else '')
            + '<p class="lead" style="margin-top:14px"><a href="/drivers/">← ドライバー一覧</a></p></div>')
    url = SITE + '/drivers/japan/'
    ch_ = write('drivers/japan/index.html', page('F1 日本人ドライバー 2026｜角田裕毅・平川亮・岩佐歩夢の近況とうわさ｜F1グリッドウォーク',
          'F1の日本人ドライバー（角田裕毅、平川亮、岩佐歩夢、宮田莉朋ほか）の最新ニュース、うわさ、コラムをまとめて。毎日更新。', url, body,
          f'<style>{XP_CSS}</style>\n', og_type='website'))
    return [(url, lastmod_of(url, ch_), 'daily', '0.7')]


def top_rail_slot():
    """Phone top page: the newest STORY and the newest WORLD GRID, DEEP GRID and OFF GRID as big cards
    you swipe sideways (owner chose design B, 25 Oct 2026). Fills <!--pre:rail--> in index.html; on phones
    it replaces the STORY box and the two column rows (the three-headline box was dropped the same night: the news list right below already starts on the first screen), on wider screens it is hidden."""
    def md(d):
        return f'{d.astimezone(JST).month}/{d.astimezone(JST).day}'
    dated = []  # (when, card) — newest first (owner, 26 Oct 2026: tiles in order of update)
    for H in HUBS.values():  # every STORY by its date, not only the newest (owner, 29 Nov 2026: 4 STORYs on one day showed as 1)
        S = H.get('story') or {}
        pub = [u['at'] for u in H.get('updates', []) if u.get('at') and 'STORYを公開' in u.get('t', '')]  # the day it came out, so a later note does not move it up
        ups = pub or [u.get('at', '') for u in H.get('updates', []) if u.get('at')]
        try:
            hd = datetime.fromisoformat(min(pub) if pub else max(ups)) if ups else datetime.fromisoformat(H.get('checked', '2000-01-01') + 'T09:00:00+09:00')
        except Exception:
            hd = datetime(2000, 1, 1, tzinfo=timezone.utc)
        if hd.tzinfo is None:
            hd = hd.replace(tzinfo=JST)
        dated.append((hd, ('story', f'/topics/{H["slug"]}/', 'STORY' + (f' · {H["gp"]}' if H.get('gp', '').endswith('GP') else '') + f' · {md(hd)}',
                           H['title'], S.get('hook') or H.get('dek', ''), 'STORY を読む')))
    # every column kind mixed, newest first, one sideways row (owner, 26 Oct 2026)
    for x in sorted((c for c in ALL_COLS if c['kind'] in ('world', 'deep', 'off')), key=lambda c: c['dt'], reverse=True)[:11]:
        k = x['kind']
        dated.append((x['dt'], (k, x['url'], f'{COL_TAG[k]} · {md(x["dt"])}', x['title'], '', '読む')))
    dated.sort(key=lambda t: t[0], reverse=True)
    cards = [c for _, c in dated][:12]
    blk = ''
    if cards:
        blk = ('<style>.top-rail{display:none}'
               '@media all{.top-rail{display:block;margin:4px 0 6px;order:-5}.top-rail .rl{margin:4px 0 6px;font-weight:800;font-size:13px}'
               '.hero .hero-in,.hero .duo{display:none !important}.hero.dbox{background:none !important;padding:0 2px !important;margin-bottom:8px !important}'
               '.rail{display:flex;gap:10px;overflow-x:auto;scroll-snap-type:x mandatory;padding:2px 0 4px;scrollbar-width:none;-webkit-overflow-scrolling:touch}'
               '.rail::-webkit-scrollbar{display:none}'
               '.rcard{flex:0 0 46%;scroll-snap-align:start;border-radius:10px;padding:8px 10px;min-height:0;display:flex;flex-direction:column;justify-content:space-between;color:#fff;text-decoration:none}'
               '.rc-story{background:#1F2420}.rc-world{background:#B8673F}.rc-deep{background:#8E2F3B}.rc-off{background:#2F6B66}'
               '.rcard small{align-self:flex-start;font-size:8.5px;font-weight:800;letter-spacing:.08em;padding:2px 6px;border-radius:5px;background:rgba(255,255,255,.18)}'
               '.rc-story small{background:var(--hl,#FFEE9A);color:#1F2420}'
               ".rcard b{display:block;font-family:'Noto Serif JP','Hiragino Mincho ProN','Yu Mincho',serif;font-size:13.5px;line-height:1.4;font-weight:900;margin:4px 0 0}"  # full title, no clamp (owner, 14 Nov 2026)
               '.rcard p,.rcard span.go{display:none}.rcard p{margin:0;font-size:12px;line-height:1.55;opacity:.88;display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical;overflow:hidden}'
               '.rcard span.go{font-weight:800;font-size:11.5px;margin-top:6px}'
               '.top-rail{position:relative}.rarr{display:none}.rdots{display:none;gap:6px;justify-content:center;padding:6px 0 4px}.rdots i{width:6px;height:6px;border-radius:3px;background:var(--line);transition:width .2s}.rdots i.on{background:var(--ink);width:16px}}'
               '</style><div class="top-rail" aria-label="コラム"><p class="rl">コラム</p><div class="rail" id="rail">'
               + ''.join(f'<a class="rcard rc-{k}" href="{e(u)}" data-track="click/top/rail/{k}"><div><small>{e(tag)}</small><b>{e(t)}</b>'
                         + (f'<p>{e(d)}</p>' if d else '') + f'</div><span class="go">{e(go)} →</span></a>' for k, u, tag, t, d, go in cards)
               + '</div><button type="button" class="rarr rprev" aria-label="前へ">‹</button><button type="button" class="rarr rnext" aria-label="次へ">›</button><div class="rdots" aria-hidden="true">' + ''.join('<i></i>' for _ in cards) + '</div></div>'
               '<script>(function(){var r=document.getElementById("rail");if(!r)return;var d=r.parentNode.querySelectorAll(".rdots i");'
               'function u(){var w=r.firstElementChild?r.firstElementChild.offsetWidth+12:1,i=Math.round(r.scrollLeft/w);'
               'for(var j=0;j<d.length;j++)d[j].className=j===i?"on":"";}r.addEventListener("scroll",u,{passive:true});u();'
               'var P=r.parentNode;[[".rprev",-1],[".rnext",1]].forEach(function(x){var b=P.querySelector(x[0]);if(b)b.addEventListener("click",function(){r.scrollBy({left:x[1]*r.clientWidth*.9,behavior:"smooth"});});});})();</script>')
    # every column and STORY for the header keyword search (owner, 26 Oct 2026)
    idx = [{'t': x['title'], 'u': x['url'], 'g': COL_TAG.get(x['kind'], 'コラム'), 'k': x.get('txt', '')} for x in ALL_COLS]
    for H_ in hubs_newest():
        idx.append({'t': H_['title'], 'u': f'/topics/{H_["slug"]}/', 'g': 'STORY', 'k': ' '.join([H_['slug'], H_.get('dek', ''), H_.get('gp', '')])})
    # in its own file, read only when someone types in the search box (page weight, owner's OK, 20 Nov 2026; was inline, 158KB)
    write('colidx.json', json.dumps(idx, ensure_ascii=False, separators=(',', ':')))
    ip = os.path.join(ROOT, 'index.html'); src = open(ip, encoding='utf-8').read()
    out = re.sub(r'(<!--pre:rail-->).*?(<!--/pre:rail-->)', lambda m: m.group(1) + blk + m.group(2), src, count=1, flags=re.S)
    if out != src:
        with open(ip, 'w', encoding='utf-8') as fh:
            fh.write(out)


def top_people_slot():
    """Top page: one quiet line under the STORY / column boxes — the people the newest pieces are about,
    and the way to all drivers (owner's OK, 23 Oct 2026). Fills <!--pre:people--> in index.html."""
    pages = []
    for H in hubs_newest():
        ups = [u.get('at', '') for u in H.get('updates', [])]
        pages.append((max(ups) if ups else '', f'/topics/{H["slug"]}/'))
    for x in ALL_COLS:
        pages.append((x['dt'].isoformat(), x['url']))
    pages.sort(reverse=True)
    pname = {'person-' + q['id']: q for q in PEOPLE}
    picks = []
    for _, u in pages:
        for pid in sorted(READ_TITLE.get(u, ())):
            if pid in pname and pid not in picks:
                picks.append(pid)
        if len(picks) >= 4:
            break
    seen_, picks2 = set(), []  # one name once: Lance and Lawrence Stroll are both 「ストロール」 (20 Nov 2026)
    for pid in picks:
        lab = pname[pid]['name'].split('・')[-1]
        if lab not in seen_:
            seen_.add(lab)
            picks2.append(pid)
    picks = picks2[:4]
    blk = ''
    if picks:
        blk = ('<style>.ppl-strip{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 12px;margin:14px 2px 0;font-size:14px;line-height:1.9}'
               '.ppl-strip span{font-size:12px;font-weight:800;letter-spacing:.06em;color:var(--muted)}'
               '.ppl-strip a{font-weight:700;color:var(--ink);text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px}'
               '.ppl-strip a.all{color:var(--clay);text-decoration:none}'
               '@media all{.ppl-strip{flex-wrap:nowrap;overflow-x:auto;white-space:nowrap;scrollbar-width:none;margin-top:4px}.ppl-strip::-webkit-scrollbar{display:none}}</style>'
               '<p class="ppl-strip"><span>いま話題の人</span>'
               + ''.join(f'<a href="/deep/rules/{e(pid)}/" data-track="click/top/people/{e(pid)}">{e(pname[pid]["name"].split("・")[-1])}</a>' for pid in picks)
               + '<a class="all" href="/drivers/" data-track="click/top/people/all">ドライバー一覧 →</a></p>')
    # the strip of ways in, right under the columns (owner chose design B, 20 Nov 2026)
    days_ = sorted(d for d in os.listdir(os.path.join(ROOT, 'news', 'daily')) if re.match(r'\d{4}-\d\d-\d\d$', d)) if os.path.isdir(os.path.join(ROOT, 'news', 'daily')) else []
    ways = [(f'/news/daily/{days_[-1]}/', 'TODAY 今日のF1を3分で →', 'today', True)] if days_ else []
    ways += [('/storyline/', 'STORYLINE', 'storyline', False), ('/lens/', 'WORLD GRID', 'worldgrid', False), ('/deep/', 'DEEP GRID', 'deepgrid', False)]
    strip = ('<style>.ways{display:flex;gap:8px;overflow-x:auto;margin:6px 2px 12px;scrollbar-width:none}.ways::-webkit-scrollbar{display:none}'
             '.ways a{flex:none;border:1px solid var(--line);border-radius:999px;padding:8px 14px;font-weight:800;font-size:14px;color:var(--ink);text-decoration:none;background:var(--surface)}'
             '.ways a.on{background:#1F2420;border-color:#1F2420;color:#fff}</style><nav class="ways" aria-label="読みかた">'
             + ''.join(f'<a{" class=on" if on else ""} href="{u}" data-track="click/top/ways/{k}">{e(t)}</a>' for u, t, k, on in ways) + '</nav>')
    blk = strip + blk
    ip = os.path.join(ROOT, 'index.html'); src = open(ip, encoding='utf-8').read()
    out = re.sub(r'(<!--pre:people-->).*?(<!--/pre:people-->)', lambda m: m.group(1) + blk + m.group(2), src, count=1, flags=re.S)
    if out != src:
        open(ip, 'w', encoding='utf-8').write(out)


GD_PAGES = []  # (race date, gp slug, GP name) of the race-analysis pages, for the top page
GQ_PAGES = []  # the same for the qualifying-analysis pages (29 Nov 2026)
NEXT_EXTRA = {}  # person id -> fallback 「次に読む」 links (team, driver, teammate), 5 Dec 2026
GP_PRACTICE = []  # gp slugs that have a practice-comparison page (4 Dec 2026)
PRACTICE_CARD = ('<a class="gd-go" href="/gp/{slug}/practice/" data-track="{track}"><small>DATA · フリー走行を図で見る</small>'
                 '<b>1周の速さ、ロングランのペース、タイヤ</b><span>予選と決勝に向けて、金曜の数字をドライバーごとに →</span></a>')
GD_GO_CSS = (".gd-go{display:block;margin:14px 0 4px;padding:12px 14px;border:2px solid var(--ink);border-radius:14px;color:var(--ink);text-decoration:none}"
             ".gd-go small{display:block;font-size:11px;font-weight:800;letter-spacing:.12em;color:var(--clay)}.gd-go b{display:block;font-size:16px;line-height:1.5}"
             ".gd-go span{font-size:13px;color:var(--muted)}")


def gd_cards(n=1):  # only the newest one on the top page (owner, 29 Nov 2026)
    """The newest analysis pages, newest GP first and its race before its qualifying (29 Nov 2026): [(date, kind, slug, gp)]."""
    L = [(d, 1, 'data', slug, gp) for d, slug, gp in GD_PAGES] + [(d, 0, 'quali', slug, gp) for d, slug, gp in GQ_PAGES]
    L.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [(t[0], t[2], t[3], t[4]) for t in L[:n]]


def gd_card(kind, slug, gp, track):
    if kind == 'quali':
        return (f'<a class="gd-go" href="/gp/{slug}/quali/" data-track="{track}-quali"><small>DATA · {e(gp)}の予選を図で見る</small>'
                '<b>ポールとの差、チームメイト対決、区間ごとの強さ</b><span>名前を押すと、その人の Q1〜Q3 と区間の数字が開きます →</span></a>')
    return (f'<a class="gd-go" href="/gp/{slug}/data/" data-track="{track}"><small>DATA · {e(gp)}の決勝を図で見る</small>'
            '<b>1周ごとの順位、トップとの差、ペース、タイヤ</b><span>名前を押して、ドライバーどうしを比べられます →</span></a>')


def wk_card():
    """During a race week (4 days before the race until the day after), a card on the top page to that GP's page:
    the Japan-time schedule and the weekend's news (review follow-up, 4 Dec 2026)."""
    w = (load('season.json', {}) or {}).get('weekend') or {}
    ss = {x.get('name'): x.get('start') for x in w.get('sessions', [])}
    if not (w.get('circuit') and ss.get('決勝')):
        return ''
    race = datetime.fromisoformat(ss['決勝'].replace('Z', '+00:00'))
    days = (race.astimezone(JST).date() - RUN_NOW.astimezone(JST).date()).days
    slug = f"{w['circuit']}-{race.year}"
    if not (-1 <= days <= 4) or not os.path.exists(os.path.join(ROOT, 'gp', slug, 'index.html')):
        return ''
    def t(k):
        d = datetime.fromisoformat(ss[k].replace('Z', '+00:00')).astimezone(JST)
        return f'{d.month}/{d.day}（{"月火水木金土日"[d.weekday()]}）{d.hour}:{d.minute:02d}'
    when_ = '　'.join(f'{k} {t(k)}' for k in ('予選', '決勝') if ss.get(k))
    lead = '今週末' if days >= 0 else '決勝のあと'
    pr = PRACTICE_CARD.format(slug=slug, track='click/top/practice') if slug in GP_PRACTICE and days >= 0 and not any(c[2] == slug for c in gd_cards(5)) else ''
    return (f'<style>{GD_GO_CSS}.gd-go+.gd-go{{margin-top:8px}}</style>' + pr + f'<a class="gd-go" href="/gp/{slug}/" data-track="click/top/weekend">'
            f'<small>{lead} · 第{w.get("round", "")}戦 {e(w.get("gp", ""))}</small>'
            f'<b>日本時間の日程と、週末のニュース・コラム</b><span>{when_} →</span></a>')


def gd_top():
    """The top page's links to the newest analysis pages, for ten days after the race (owner's OK, 24 Nov 2026; qualifying added 29 Nov 2026)."""
    today = RUN_NOW.astimezone(JST).date()
    cs = [c for c in gd_cards() if (today - (c[0].date() if hasattr(c[0], 'date') else c[0])).days <= 10]
    if not cs:
        return ''
    return f'<style>{GD_GO_CSS}.gd-go+.gd-go{{margin-top:8px}}</style>' + ''.join(gd_card(k, slug, gp, 'click/top/gpdata') for _, k, slug, gp in cs)


def gd_box():
    """The newest analysis pages at the top of the 「データ」 tab (owner's OK, 24 Nov 2026; qualifying added 29 Nov 2026)."""
    cs = gd_cards()
    if not cs:
        return ''
    return (f'<style>{GD_GO_CSS}#gpdata-box{{margin:0 0 10px;padding:0;border:0}}#gpdata-box .gd-go{{margin:0}}#gpdata-box .gd-go+.gd-go{{margin-top:8px}}</style>'
            + ''.join(gd_card(k, slug, gp, 'click/top/gpdata-tab') for _, k, slug, gp in cs))


def gd_link(a):
    """NEWS -> DATA: a race news page links to that race's analysis page, with the drivers of the story already picked
    (owner's instruction list item 9; topics chosen by hand in gpdata/<slug>.links.json, 24 Nov 2026)."""
    slug = GP_OF.get(a['id'])
    if not slug or a['id'] in DUP_OF or not os.path.exists(os.path.join(ROOT, 'gpdata', f'{slug}.html')):
        return ''
    m = (load(f'gpdata/{slug}.links.json') or {}).get('topics') or {}
    if a.get('topic') not in m:
        return ''
    codes, names, *rest = m[a['topic']]
    lap = rest[0] if rest else None  # the lap the story is about, so the page opens there (owner, 25 Nov 2026)
    q = '&'.join(x for x in [f'drivers={codes}' if codes else '', f'lap={lap}' if lap else ''] if x)
    q = '?' + q if q else ''
    lab = f'{names}の{lap}周目をデータで見る' if names and lap else f'{names}をデータで見る' if names else 'このレースをデータで見る'
    return (f'<p class="ent-more"><a href="/gp/{slug}/data/{q}" data-track="click/news/gpdata">{e(lab)}（順位・ペース・タイヤ）→</a></p>')


def gq_link(a):
    """NEWS -> qualifying DATA: a qualifying news of a GP whose qualifying analysis is out links to it (owner's OK, 30 Nov 2026)."""
    slug = GP_OF.get(a['id'])
    if not slug or a['id'] in DUP_OF or '予選' not in a.get('title', '') or not os.path.exists(os.path.join(ROOT, 'gpdata', f'{slug}-quali.html')):
        return ''
    return f'<p class="ent-more"><a href="/gp/{slug}/quali/" data-track="click/news/gpdata-quali">この予選をデータで見る（ポールとの差・区間・チームメイト）→</a></p>'


def gd_data(path):
    """The data object (const D=...) inside an analysis page made by the data desk, or None."""
    try:
        h = open(path, encoding='utf-8').read()
        i = h.index('const D=') + len('const D=')
        return json.JSONDecoder().raw_decode(h[i:])[0]
    except Exception:
        return None


RES_CSS = ('.res{margin:14px 0}.res table{width:100%;border-collapse:collapse;font-size:13.5px;font-variant-numeric:tabular-nums}'
           '.res caption{text-align:left;font-weight:800;font-size:15px;padding:0 0 6px}.res td:nth-child(3){font-size:12.5px;color:var(--muted)}.res th,.res td{padding:6px 5px;border-bottom:1px solid var(--line);text-align:left}'
           '.res th{font-size:12px;color:var(--muted);font-weight:700}.res td.n,.res th.n{text-align:right}.res .note{font-size:12.5px;color:var(--muted);margin:6px 0 0}')


def res_tables(slug, gp, kinds=('race', 'quali')):
    """Plain HTML result tables (qualifying and race) from the analysis pages' data, so the results read without JS
    and are found by 「〜GP 結果」 searches (owner's OK, 30 Nov 2026). Returns ''. when there is no data."""
    out = ''
    rd = gd_data(os.path.join(ROOT, 'gpdata', f'{slug}.html')) if 'race' in kinds else None
    if rd and rd.get('drivers'):
        ds = sorted(rd['drivers'], key=lambda d: (d.get('f') is None, d.get('f') or 99))
        off = rd.get('off') or {}
        def gap(d):
            o = off.get(d['a']) or {}
            if d.get('f') is None:
                return 'DNF' if any(x is not None for x in (rd.get('lap') or {}).get(d['a'], [])) else 'DNS'
            if d['f'] == 1:
                return '優勝'
            if o.get('lapped'):
                return f'+{o["lapped"]}周'
            return f'+{o["gap"]:.3f}秒' if o.get('gap') is not None else ''
        rows = ''.join(f'<tr><td class="n">{d["f"] if d.get("f") else "—"}</td><td>{e(d["n"])}</td><td>{e(d["t"])}</td>'
                       f'<td class="n">{d.get("g") or "—"}</td><td class="n">{gap(d)}</td></tr>' for d in ds)
        out += (f'<div class="res"><table><caption>{e(gp)} 決勝の結果</caption><thead><tr><th class="n">順位</th><th>ドライバー</th><th>チーム</th>'
                f'<th class="n">グリッド</th><th class="n">差</th></tr></thead><tbody>{rows}</tbody></table>'
                '<p class="note">データ：OpenF1（F1のタイミングをもとにした非公式の公開データ）。差は公式結果の差です。</p></div>')
    qd = gd_data(os.path.join(ROOT, 'gpdata', f'{slug}-quali.html')) if 'quali' in kinds else None
    if qd and qd.get('drivers'):
        ds = sorted(qd['drivers'], key=lambda d: (d.get('p') is None, d.get('p') or 99))
        def best(d):
            v = [x for x in (d.get('q') or []) if x]
            if not v:
                return '—'
            t = min(v)
            return f'{int(t // 60)}:{t - 60 * int(t // 60):06.3f}'
        def part(d):
            q = d.get('q') or []
            return 'Q3' if len(q) > 2 and q[2] else 'Q2' if len(q) > 1 and q[1] else 'Q1'
        rows = ''.join(f'<tr><td class="n">{d.get("p") or "—"}</td><td>{e(d["n"])}</td><td>{e(d["t"])}</td>'
                       f'<td class="n">{best(d)}</td><td>{part(d)}</td></tr>' for d in ds)
        out += (f'<div class="res"><table><caption>{e(gp)} 予選の結果</caption><thead><tr><th class="n">順位</th><th>ドライバー</th><th>チーム</th>'
                f'<th class="n">ベスト</th><th>到達</th></tr></thead><tbody>{rows}</tbody></table>'
                '<p class="note">データ：OpenF1。順位は公式結果と照らし合わせています。グリッド降格などは反映していません。</p></div>')
    return out


# 操作の計測 (owner's instruction list item 16): which parts of the analysis page get used. Each kind counts once a page view.
GD_TRACK_JS = """<script>
(function(){var r=document.querySelector('.gd');if(!r)return;var s=(location.pathname.split('/')[2]||'')+(/\/quali\//.test(location.pathname)?'-quali':/\/practice\//.test(location.pathname)?'-practice':''),done={};
function c(k,t){if(done[k])return;done[k]=1;var n=0;(function go(){if(window.goatcounter&&window.goatcounter.count){try{window.goatcounter.count({path:'gpdata/'+s+'/'+k,title:'データページ '+t,event:true,referrer:`site-event`})}catch(e){}return}if(++n<20)setTimeout(go,500)})()}
if(/[?&]drivers=/.test(location.search))c('open-drivers','選んだ人のリンクで来た');
if(/[?&]lap=/.test(location.search))c('open-lap','周を選んだリンクで来た');
r.addEventListener('click',function(ev){var t=ev.target;if(!t.closest)return;
if(t.closest('.dlist button'))c('dlist','ドライバー一覧から詳細');else if(t.closest('.det .acts'))c('detail','詳細のボタン');else if(t.closest('#paceTabs'))c('pacetyre','代表ペースのタイヤ別');else if(t.closest('.lapw'))c('lapall','周の表の上位5人と全員');else if(t.closest('#gapTabs'))c('gapzoom','差の拡大');else if(t.closest('#gQual'))c('qual','予選・グリッド・決勝の図');else if(t.closest('#lapPlay'))c('play','レースの再生');else if(t.closest('.evb'))c('event','できごとの▼');
else if(t.closest('#gTl'))c('timeline','できごとの帯');else if(t.closest('#lapSpd'))c('speed','再生の速さ');
else if(t.closest('.lapctl')||t.closest('.lp')||(t.closest('#gPos,#gGap')&&!t.closest('.hit')))c('lap','周を選ぶ');
else if(t.closest('.howto summary'))c('howto','この図の見方');
else if(t.closest('summary'))c(/計算方法/.test(t.closest('summary').textContent)?'how':'table',/計算方法/.test(t.closest('summary').textContent)?'データと計算方法':'表で見る');
else if(t.closest('.story'))c('story','DATA STORY');else if(t.closest('.pre button'))c('preset','組み合わせのボタン');
else if(t.closest('.nav'))c('nav','ページ内ナビ');else if(t.closest('.qsum [role=button]'))c('highlight','この予選の数字');else if(t.closest('#qTabs .tab'))c('qtab','総合／Q1／Q2／Q3');else if(t.closest('#gSc .hit'))c('scatter','速度とタイム');else if(t.closest('.acts button[data-m]'))c('compare','2人の比較');else if(t.closest('#selClr'))c('clear','全員に戻す');else if(t.closest('.hi button'))c('highlight','見どころ');
else if(t.closest('.hit'))c('chart','図の名前');else if(t.closest('.tab'))c('tab','切り替え');
else if(t.closest('button')&&/コピー/.test(t.closest('button').textContent))c('copy','リンクをコピー');},true);
r.addEventListener('change',function(ev){if(ev.target.tagName==='SELECT')c('select','比較の選択');else if(ev.target.id==='lapR')c('lap','周を選ぶ');},true);})();
</script>"""


def build_gp_pages(flag_of, circuits):
    if not GPS:
        return []
    sm = []
    order = sorted(GPS.values(), key=lambda x: x['date'])
    for i, x in enumerate(order):
        x['cols'] = _cols_for_gp(x, circuits)
        base = _gp_base(x['gp'])
        x['hubs'] = _hubs_for(lambda H: H.get('gp') and (H['gp'] in (x['gp'], base) or _gp_base(H['gp']) == base))
    for i, x in enumerate(order):
        slug, url = x['slug'], f'{SITE}/gp/{x["slug"]}/'
        y = x['date'].year
        title = f'{y} {x["gp"]}'
        facts = []
        if x.get('round'):
            facts.append(f'第{x["round"]}戦')
        facts.append(f'決勝 {x["date"].month}月{x["date"].day}日')
        facts.append(x['cname'])
        if x.get('winner'):
            facts.append(f'優勝 {x["winner"]}')
        jump = []
        if x['hubs']:
            jump.append('<a href="#gp-story">STORY</a>')
        if x['cols']:
            jump.append(f'<a href="#gp-cols">コラム（{len(x["cols"])}本）</a>')
        jump.append(f'<a href="#gp-news">ニュース（{len(x["arts"])}本）</a>')
        gd_src = os.path.join(ROOT, 'gpdata', f'{slug}.html')  # the data desk's race analysis (owner's OK to preview, 24 Nov 2026)
        has_gd = os.path.exists(gd_src)
        gq_src = os.path.join(ROOT, 'gpdata', f'{slug}-quali.html')  # the data desk's qualifying analysis (29 Nov 2026)
        has_gq = os.path.exists(gq_src)
        gp_src = os.path.join(ROOT, 'gpdata', f'{slug}-practice.html')  # the data desk's practice comparison (4 Dec 2026)
        has_gp = os.path.exists(gp_src)
        if has_gp:
            jump.insert(0, f'<a href="/gp/{slug}/practice/" data-track="click/gp/{slug}/practice-jump">フリー走行をデータで</a>')
        if has_gq:
            jump.insert(0, f'<a href="/gp/{slug}/quali/" data-track="click/gp/{slug}/quali-jump">予選をデータで</a>')
        if has_gd:
            jump.insert(0, f'<a href="/gp/{slug}/data/" data-track="click/gp/{slug}/data-jump">データで見る</a>')
        b = [f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/gp/">GPごとに読む</a> › {e(x["gp"])}</nav>',
             _map_svg(circuits.get(x['circuit'])),
             f'<p class="ent-k">GRAND PRIX {y}</p><h1>{e(title)}</h1>',
             '<p class="ent-facts">' + ''.join(f'<span>{e(f)}</span>' for f in facts) + '</p>',
             f'<p class="lead">{e(x["gp"])}の週末を、F1 Grid Walk で読めるものすべてで振り返るページです。世界のニュースの要約、コラム、STORY を集めています。</p>',
             '<div class="ent-jump">' + ''.join(jump) + '</div>']
        if has_gd:
            b.append(f'<a class="gd-go" href="/gp/{slug}/data/" data-track="click/gp/{slug}/data"><small>DATA · 決勝を図で見る</small>'
                     '<b>1周ごとの順位、トップとの差、ペース、タイヤ</b><span>名前を押して、ドライバーどうしを比べられます →</span></a>')
        if has_gp and not has_gq:  # before qualifying, the practice comparison leads (4 Dec 2026)
            b.append(PRACTICE_CARD.format(slug=slug, track=f'click/gp/{slug}/practice'))
        if has_gq:
            b.append(f'<a class="gd-go" href="/gp/{slug}/quali/" data-track="click/gp/{slug}/quali"><small>DATA · 予選を図で見る</small>'
                     '<b>ポールとの差、チームメイト対決、区間ごとの強さ</b><span>名前を押すと、その人の Q1〜Q3 と区間の数字が開きます →</span></a>')
        if has_gp and has_gq:
            b.append(PRACTICE_CARD.format(slug=slug, track=f'click/gp/{slug}/practice'))
        rt_ = res_tables(slug, x['gp'])
        if rt_:
            b.append(f'<style>{RES_CSS}</style>' + rt_)
        wk = (load('season.json') or {}).get('weekend') or {}
        now_wk = bool(wk.get('sessions') and wk.get('round') == x.get('round') and _gp_base(wk.get('gp', '')) == _gp_base(x['gp']))
        if now_wk:
            # this weekend's timetable in Japan time (owner's OK, 24 Oct 2026: GP pages as the weekend's entrance)
            def jst(t):
                d = datetime.fromisoformat(t.replace('Z', '+00:00')).astimezone(JST)
                return f'{d.month}/{d.day}（{"月火水木金土日"[d.weekday()]}）{d.hour}:{d.minute:02d}'
            b.append('<section id="gp-time"><h2>日程（日本時間）</h2><ul class="gp-time">' + ''.join(
                f'<li><b>{e(ss["name"])}</b><span>{e(jst(ss["start"]))}</span></li>' for ss in wk['sessions']) + '</ul></section>')
        if x['hubs']:
            b.append('<section id="gp-story"><h2>STORY</h2><ul class="yk-list">' + ''.join(hub_li(H, f'click/gp/{slug}/story') for H in x['hubs']) + '</ul></section>')
        if x['cols']:
            b.append('<section id="gp-cols"><h2>コラム</h2><ul class="col-list">' + ''.join(col_li(c, f'click/gp/{slug}/col') for c in x['cols']) + '</ul></section>')
        b.append(f'<section id="gp-news"><h2>ニュース（{len(x["arts"])}本）</h2><p class="lead">新しい順。見出しを押すと、日本語の要約と原文へのリンクがあります。</p>'
                 + _day_list(x['arts'], flag_of) + '</section>')
        pn = []
        if i > 0:
            pv = order[i - 1]
            pn.append(f'<a href="/gp/{pv["slug"]}/" data-track="click/gp/{slug}/prev">← {e(pv["gp"])}</a>')
        else:
            pn.append('<span></span>')
        if i + 1 < len(order):
            nx = order[i + 1]
            pn.append(f'<a href="/gp/{nx["slug"]}/" data-track="click/gp/{slug}/next">{e(nx["gp"])} →</a>')
        b.append('<div class="ent-pn">' + ''.join(pn) + '</div>')
        b.append('<p class="ent-more"><a href="/gp/">ほかのGPを見る</a><a href="/teams/">チームごとに読む</a><a href="/news/">ニュース一覧</a></p>')
        head = (f'<style>{ENT_CSS}{YK_CSS}{ALLCOL_CSS}</style>\n'
                + _crumbs_ld([('F1 Grid Walk', SITE + '/'), ('GPごとに読む', SITE + '/gp/'), (x['gp'], url)]))
        desc = f'{title}（第{x["round"]}戦）のニュース{len(x["arts"])}本の日本語要約と、コラム・STORY をまとめて。' if x.get('round') else f'{title}のニュースとコラムをまとめて。'
        if now_wk:  # the race week: people search 「〇〇GP 日本時間」 (owner's OK, 20 Nov 2026)
            gtitle = f'F1 {title}｜日本時間のスケジュール・' + ('結果・' if x.get('winner') else '') + 'ニュース｜F1グリッドウォーク'
            desc = f'{title}の日本時間のスケジュール（フリー走行・予選・決勝）と、' + desc
        else:
            gtitle = f'F1 {title}｜' + ('結果・' if x.get('winner') else '') + '日程・ニュースまとめ｜F1グリッドウォーク'
        write(f'gp/{slug}/index.html', page(gtitle, desc, url, '\n'.join(b), head.replace('</style>', GD_GO_CSS + '</style>', 1), og_type='website'))
        if has_gd:
            durl = f'{SITE}/gp/{slug}/data/'
            frag = open(gd_src, encoding='utf-8').read()
            dbody = (f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/gp/">GPごとに読む</a> › <a href="/gp/{slug}/">{e(x["gp"])}</a> › データ</nav>'
                     + frag + GD_TRACK_JS + f'<style>{RES_CSS}</style>' + res_tables(slug, x['gp'], ('race',)) + f'<p class="ent-more"><a href="/gp/{slug}/" data-track="click/gpdata/{slug}/gp">{e(x["gp"])}のニュースとコラム</a>'
                     + (f'<a href="/gp/{slug}/quali/" data-track="click/gpdata/{slug}/quali">予選のデータ</a>' if has_gq else '') + '<a href="/gp/">ほかのGPを見る</a></p>')
            dhead = '<style>' + ENT_CSS + '</style>\n' + _crumbs_ld([('F1 Grid Walk', SITE + '/'), ('GPごとに読む', SITE + '/gp/'), (x['gp'], url), ('データ', durl)])
            # Dataset (owner's instruction list item 15): what the page's numbers are and where they come from; no licence is claimed
            dhead += ld({'@context': 'https://schema.org', '@type': 'Dataset', 'name': f'{title} 決勝のラップデータ（図で見る）',
                         'description': f'{title}決勝の全ドライバーについて、1周ごとの順位、トップとの差、ラップタイム、タイヤのスティント、ピットレーン通過時間、レース中の最大計測速度をまとめ、図にしたもの。OpenF1（F1のタイミングをもとにした非公式の公開データ）から取得したファンの非営利の分析です。',
                         'url': durl, 'inLanguage': 'ja', 'isAccessibleForFree': True,
                         'temporalCoverage': x['date'].date().isoformat(),
                         'keywords': ['F1', x['gp'], 'ラップタイム', '順位', 'タイヤ', 'ピットストップ'],
                         'variableMeasured': ['周回ごとの順位', 'トップとの差（秒）', 'ラップタイム（秒）', 'タイヤの種類とスティント', 'ピットレーン通過時間（秒）', '最大計測速度（km/h）'],
                         'creator': {'@type': 'Organization', 'name': 'F1 Grid Walk', 'url': SITE + '/'},
                         'isBasedOn': {'@type': 'WebSite', 'name': 'OpenF1', 'url': 'https://openf1.org/'}})  # OpenF1 is a WebSite, not a nested Dataset: Google checked a nested one for a description (25 Nov 2026)
            og_d = rules_og(f'{slug}-data', f'{x["gp"]} 決勝を図で見る', 'DATA', '1周ごとの順位、トップとの差、ペース、タイヤ。名前を押して、ドライバーどうしを比べられる。',
                            f'{y} {x["gp"]}', rel=f'gp/{slug}/data/og.png', foot='レースを、数字と図で。')
            dch = write(f'gp/{slug}/data/index.html', page(
                f'F1 {title} 決勝のデータ｜1周ごとの順位・ペース・タイヤ・ドライバー比較｜F1グリッドウォーク',
                f'{title}の決勝を図で見るページ。全員の1周ごとの順位、トップとの差、ペース、タイヤの使い方と、選んだドライバーどうしの比較。データはOpenF1（F1のタイミングをもとにした非公式の公開データ）。',
                durl, dbody, dhead, og_type='article', og_image=og_d))
            sm.append((durl, lastmod_of(durl, dch), None, '0.6'))
            GD_PAGES.append((x['date'], slug, x['gp']))
        if has_gq:  # the qualifying analysis page, built like the race one (29 Nov 2026)
            qurl = f'{SITE}/gp/{slug}/quali/'
            qfrag = open(gq_src, encoding='utf-8').read()
            qbody = (f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/gp/">GPごとに読む</a> › <a href="/gp/{slug}/">{e(x["gp"])}</a> › 予選のデータ</nav>'
                     + qfrag + GD_TRACK_JS + f'<style>{RES_CSS}</style>' + res_tables(slug, x['gp'], ('quali',)) + f'<p class="ent-more"><a href="/gp/{slug}/" data-track="click/gpdata/{slug}-quali/gp">{e(x["gp"])}のニュースとコラム</a>'
                     + (f'<a href="/gp/{slug}/data/" data-track="click/gpdata/{slug}-quali/race">決勝のデータ</a>' if has_gd else '') + '<a href="/gp/">ほかのGPを見る</a></p>')
            qhead = '<style>' + ENT_CSS + '</style>\n' + _crumbs_ld([('F1 Grid Walk', SITE + '/'), ('GPごとに読む', SITE + '/gp/'), (x['gp'], url), ('予選のデータ', qurl)])
            qhead += ld({'@context': 'https://schema.org', '@type': 'Dataset', 'name': f'{title} 予選のタイムデータ（図で見る）',
                         'description': f'{title}予選の全ドライバーについて、Q1・Q2・Q3 のタイム、ポールとの差、チームメイトとの差、区間ごとの自己ベスト、理想の1周、最大計測速度をまとめたもの。OpenF1 の公開データから作成。',
                         'url': qurl, 'inLanguage': 'ja', 'isAccessibleForFree': True,
                         'keywords': ['F1', x['gp'], '予選', 'ポールポジション', '区間タイム', 'チームメイト'],
                         'variableMeasured': ['Q1・Q2・Q3 のタイム（秒）', 'ポールとの差（秒）', '区間ごとの自己ベスト（秒）', '理想の1周（秒）', '最大計測速度（km/h）'],
                         'creator': {'@type': 'Organization', 'name': 'F1 Grid Walk', 'url': SITE + '/'},
                         'isBasedOn': {'@type': 'WebSite', 'name': 'OpenF1', 'url': 'https://openf1.org/'}})
            og_q = rules_og(f'{slug}-quali', f'{x["gp"]} 予選を図で見る', 'DATA', 'ポールとの差、チームメイト対決、区間ごとの強さ。名前を押して、その人の数字を見られる。',
                            f'{y} {x["gp"]}', rel=f'gp/{slug}/quali/og.png', foot='予選を、数字と図で。')
            qch = write(f'gp/{slug}/quali/index.html', page(
                f'F1 {title} 予選のデータ｜ポールとの差・チームメイト対決・区間タイム｜F1グリッドウォーク',
                f'{title}の予選を図で見るページ。全員のポールとの差、チームメイトどうしの差、区間ごとの自己ベストと理想の1周、最大計測速度。データはOpenF1（F1のタイミングをもとにした非公式の公開データ）。',
                qurl, qbody, qhead, og_type='article', og_image=og_q))
            sm.append((qurl, lastmod_of(qurl, qch), None, '0.6'))
            GQ_PAGES.append((x['date'], slug, x['gp']))
        if has_gp:  # the practice comparison page, built like the qualifying one (4 Dec 2026)
            purl = f'{SITE}/gp/{slug}/practice/'
            pfrag = open(gp_src, encoding='utf-8').read()
            pbody = (f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/gp/">GPごとに読む</a> › <a href="/gp/{slug}/">{e(x["gp"])}</a> › フリー走行のデータ</nav>'
                     + pfrag + GD_TRACK_JS + f'<p class="ent-more"><a href="/gp/{slug}/" data-track="click/gpdata/{slug}-practice/gp">{e(x["gp"])}の日程とニュース</a>'
                     + (f'<a href="/gp/{slug}/quali/" data-track="click/gpdata/{slug}-practice/quali">予選のデータ</a>' if has_gq else '')
                     + (f'<a href="/gp/{slug}/data/" data-track="click/gpdata/{slug}-practice/race">決勝のデータ</a>' if has_gd else '') + '<a href="/gp/">ほかのGPを見る</a></p>')
            phead = '<style>' + ENT_CSS + '</style>\n' + _crumbs_ld([('F1 Grid Walk', SITE + '/'), ('GPごとに読む', SITE + '/gp/'), (x['gp'], url), ('フリー走行のデータ', purl)])
            phead += ld({'@context': 'https://schema.org', '@type': 'Dataset', 'name': f'{title} フリー走行のタイムデータ（図で見る）',
                         'description': f'{title}のフリー走行について、全ドライバーのベストタイムとタイヤ、ロングランの代表ペース、1周ごとのタイム、走った周回数、最大計測速度をまとめたもの。OpenF1 の公開データから作成。',
                         'url': purl, 'inLanguage': 'ja', 'isAccessibleForFree': True,
                         'keywords': ['F1', x['gp'], 'フリー走行', 'ロングラン', 'タイヤ'],
                         'variableMeasured': ['ベストタイム（秒）', 'ロングランの代表ペース（秒）', '周回数', '最大計測速度（km/h）'],
                         'creator': {'@type': 'Organization', 'name': 'F1 Grid Walk', 'url': SITE + '/'},
                         'isBasedOn': {'@type': 'WebSite', 'name': 'OpenF1', 'url': 'https://openf1.org/'}})
            og_p = rules_og(f'{slug}-practice', f'{x["gp"]} フリー走行を図で見る', 'DATA', '1周の速さ、ロングランのペース、走った周回数。予選と決勝に向けて、金曜の数字を見る。',
                            f'{y} {x["gp"]}', rel=f'gp/{slug}/practice/og.png', foot='フリー走行を、数字と図で。')
            pch = write(f'gp/{slug}/practice/index.html', page(
                f'F1 {title} フリー走行のデータ｜ベストタイム・ロングラン・タイヤ｜F1グリッドウォーク',
                f'{title}のフリー走行を図で見るページ。全員のベストタイムとタイヤ、ロングランのペース、走った周回数、最大計測速度。データはOpenF1（F1のタイミングをもとにした非公式の公開データ）。',
                purl, pbody, phead, og_type='article', og_image=og_p))
            sm.append((purl, lastmod_of(purl, pch), None, '0.6'))
            GP_PRACTICE.append(slug)
        last = max([when(a) for a in x['arts']] + [c['dt'] for c in x['cols']])
        sm.append((url, last.isoformat(timespec='seconds'), None, '0.7'))
    items = ''.join(
        f'<li><a href="/gp/{x["slug"]}/" data-track="click/gp-index/{x["slug"]}"><small>{x["date"].year} · 第{x["round"]}戦 · {x["date"].month}/{x["date"].day}</small>'
        f'<b>{e(x["gp"])}</b><span>ニュース {len(x["arts"])}本' + (f' · コラム {len(x["cols"])}本' if x['cols'] else '') + (f' · STORY {len(x["hubs"])}本' if x['hubs'] else '')
        + (f' · 優勝 {e(x["winner"])}' if x.get('winner') else '') + '</span></a></li>' for x in reversed(order))
    body = ('<nav class="crumbs"><a href="/">トップ</a> › GPごとに読む</nav><p class="ent-k">GRAND PRIX</p><h1>GPごとに読む</h1>'
            '<p class="lead">レースの週末ごとに、ニュース・コラム・STORY をまとめています。新しいレースから順に。</p>'
            f'<ul class="ent-grid">{items}</ul><p class="ent-more"><a href="/teams/">チームごとに読む</a><a href="/news/">ニュース一覧</a></p>')
    write('gp/index.html', page('GPごとのF1ニュースまとめ｜F1グリッドウォーク', 'F1の各グランプリの週末を、世界のニュースの日本語要約とコラムでまとめて読めます。',
                                SITE + '/gp/', body, f'<style>{ENT_CSS}</style>\n', og_type='website'))
    sm.append((SITE + '/gp/', max(u[1] for u in sm), 'daily', '0.7'))
    return sm


def build_team_pages(allarts, flag_of, teams):
    sm, cards = [], []
    for k, t in teams.items():
        arts = [a for a in allarts if k in (a.get('teams') or [])]
        if len(arts) < GP_MIN:
            continue
        name, en = t.get('name') or k, t.get('en') or ''
        cols = [c for c in ALL_COLS if k in (c.get('teams') or []) or ('#' + name) in c.get('txt', '') or name in c['title']]
        def team_hub(H):
            ids = [o.get('id') for o in H.get('outlets', [])]
            hit = sum(1 for i in ids if i in ARCH_IDS and k in (ARCH_IDS[i].get('teams') or []))
            return name in H.get('title', '') or (ids and hit * 2 >= len(ids))
        hubs = _hubs_for(team_hub)
        url = f'{SITE}/teams/{k}/'
        jump = (['<a href="#tm-story">STORY</a>'] if hubs else []) + ([f'<a href="#tm-cols">コラム（{len(cols)}本）</a>'] if cols else []) + [f'<a href="#tm-news">ニュース（{len(arts)}本）</a>']
        b = [f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/teams/">チームごとに読む</a> › {e(name)}</nav>',
             f'<p class="ent-k">{e(en.upper())}</p><h1>{e(name)}のニュース・コラム</h1>',
             f'<p class="lead">{e(name)}に関する世界のF1ニュースの日本語要約と、コラム・STORY を新しい順に集めています。</p>',
             '<div class="ent-jump">' + ''.join(jump) + '</div>']
        ds, pr = team_people(k)
        mem = team_members(k)
        if ds or mem:  # team -> its people (owner's OK, 22 Oct 2026)
            def short_role(r):
                r = re.sub(r'（[^）]*）|\([^)]*\)', '', r).split('。')[0].strip()
                return r if len(r) <= 22 else r[:21] + '…'
            rows = (('<p><span>ドライバー</span>' + ''.join(f'<a href="/deep/rules/person-{e(x["id"])}/" data-track="click/team/{k}/driver"><b>{e(x["name"])} →</b></a>' for x in ds) + '</p>') if ds else '')
            for gk, gl in [('mgmt', '代表・経営'), ('tech', '技術'), ('race', 'レース現場'), ('reserve', 'リザーブ')]:
                if not mem.get(gk):
                    continue
                rows += (f'<p><span>{e(gl)}</span>' + ''.join(f'<a href="/deep/rules/person-{e(x["id"])}/" data-track="click/team/{k}/{gk}"><b>{e(x["name"])} →</b><small>{e(short_role(x["role"]))}</small></a>' for x in mem[gk][:4]) + '</p>')
            b.append(f'<div class="tm-ppl"><p class="tm-ppl-h">主なメンバー</p>{rows}</div>')
        if hubs:
            b.append('<section id="tm-story"><h2>STORY</h2><ul class="yk-list">' + ''.join(hub_li(H, f'click/team/{k}/story') for H in hubs) + '</ul></section>')
        if cols:
            b.append('<section id="tm-cols"><h2>コラム</h2><ul class="col-list">' + ''.join(col_li(c, f'click/team/{k}/col') for c in cols[:20]) + '</ul></section>')
        # the newest 40 here, every one on teams/<k>/news/ (page weight, outside review, owner's OK, 20 Nov 2026)
        TM_N = 40
        b.append(f'<section id="tm-news"><h2>ニュース（{len(arts)}本）</h2>' + (f'<p class="lead">新しい{TM_N}本です。</p>' if len(arts) > TM_N else '') + _day_list(arts[:TM_N], flag_of)
                 + (f'<p class="ent-more"><a href="/teams/{k}/news/" data-track="click/team/{k}/allnews">{e(name)}のニュースをすべて見る（{len(arts)}本）→</a></p>' if len(arts) > TM_N else '') + '</section>')
        if len(arts) > TM_N:
            u_all = f'{SITE}/teams/{k}/news/'
            write(f'teams/{k}/news/index.html', page(f'{name}のF1ニュース一覧（{len(arts)}本）｜F1グリッドウォーク',
                  f'{name}（{en}）に関する世界のF1ニュース{len(arts)}本を、新しい順に。', u_all,
                  f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/teams/">チームごとに読む</a> › <a href="/teams/{k}/">{e(name)}</a> › ニュース一覧</nav>'
                  f'<h1>{e(name)}のニュース（{len(arts)}本）</h1><p class="lead">新しい順です。見出しを押すと、日本語の要約と原文へのリンクがあります。</p>'
                  + _day_list(arts, flag_of) + f'<p class="ent-more"><a href="/teams/{k}/">← {e(name)}のページへ</a></p>',
                  f'<style>{ENT_CSS}</style>\n', og_type='website'))
            sm.append((u_all, when(arts[0]).isoformat(timespec='seconds'), None, '0.4'))
        b.append('<p class="ent-more"><a href="/teams/">ほかのチームを見る</a><a href="/gp/">GPごとに読む</a><a href="/news/">ニュース一覧</a></p>')
        head = f'<style>{ENT_CSS}{YK_CSS}{ALLCOL_CSS}</style>\n' + _crumbs_ld([('F1 Grid Walk', SITE + '/'), ('チームごとに読む', SITE + '/teams/'), (name, url)])
        write(f'teams/{k}/index.html', page(f'{name}F1 {(load("season.json") or {}).get("season", 2026)}｜ドライバー・代表・ニュース（{en}）｜F1グリッドウォーク',
                                            f'{name}（{en}）に関する世界のF1ニュース{len(arts)}本の日本語要約と、コラム・STORY をまとめて。', url, '\n'.join(b), head, og_type='website'))
        sm.append((url, when(arts[0]).isoformat(timespec='seconds'), None, '0.6'))
        cards.append((len(arts), k, name, en, len(cols), arts[0]))
    if not cards:
        return []
    cards.sort(reverse=True)
    items = ''.join(f'<li><a href="/teams/{k}/" data-track="click/team-index/{k}"><small>{e(en)}</small><b>{e(name)}</b>'
                    + (f'<em>{e(" ／ ".join(x["name"].split("・")[-1] for x in team_people(k)[0]))}</em>' if team_people(k)[0] else '')
                    + f'<span>ニュース {n}本' + (f' · コラム {nc}本' if nc else '') + f'<br>最新：{e(la["title"])}</span></a></li>' for n, k, name, en, nc, la in cards)
    body = ('<nav class="crumbs"><a href="/">トップ</a> › チームごとに読む</nav><p class="ent-k">TEAMS</p><h1>チームごとに読む</h1>'
            '<p class="lead">好きなチームのニュースとコラムを、まとめて読めます。記事の多いチームから順に。</p>'
            f'<ul class="ent-grid two">{items}</ul><p class="ent-more"><a href="/gp/">GPごとに読む</a><a href="/news/">ニュース一覧</a></p>')
    write('teams/index.html', page('チームごとのF1ニュース｜F1グリッドウォーク', 'F1の11チームそれぞれのニュースの日本語要約とコラムを、チームごとにまとめて読めます。',
                                   SITE + '/teams/', body, f'<style>{ENT_CSS}</style>\n', og_type='website'))
    sm.append((SITE + '/teams/', max(u[1] for u in sm), 'daily', '0.7'))
    return sm


ARCH_IDS = {}
ALLARTS = []
DUP_OF = {}


SOURCE_NAMES = (load('tools/source-names.json', {}) or {}).get('same', {})  # one outlet, one name (owner's OK, 21 Nov 2026)


def src_canon(a):
    """A copy of the article with the outlet's name as shown and counted (news/archive.json keeps what was written)."""
    n = SOURCE_NAMES.get(a.get('source', ''))
    return dict(a, source=n) if n else a


def norm_src_url(u):
    """The original article's address, so the same article is recognised: https, no #, no tracking parameters, no trailing slash."""
    u = (u or '').strip()
    if not u:
        return ''
    u = re.sub(r'^http://', 'https://', u).split('#')[0]
    u = re.sub(r'([?&])(utm_[a-z]+|fbclid|gclid|mc_cid|mc_eid|ref)=[^&]*', r'\1', u)
    u = re.sub(r'[?&]+$', '', re.sub(r'\?&+', '?', u))
    m = re.match(r'([a-z]+://[^/?#]+)(.*)$', u, re.I)  # only the scheme and host are case-blind; the path is kept as it is
    return ((m.group(1).lower() + m.group(2)) if m else u).rstrip('/')
NEWS_TOP = 100   # /news/ shows the newest articles; every month has its own page


DIGEST_DAYS = 100000  # every day stays, in the sitemap too (outside review, owner's OK, 20 Nov 2026; was 21)
DIGEST_CSS = (".dg-list{list-style:none;margin:18px 0 0;padding:0;counter-reset:dg}.dg-list li{counter-increment:dg;padding:14px 0 14px 40px;border-top:1px solid var(--line);position:relative}"
              ".dg-list li::before{content:counter(dg);position:absolute;left:0;top:14px;width:28px;height:28px;border-radius:50%;background:var(--ink);color:#fff;font-weight:900;font-size:14px;display:flex;align-items:center;justify-content:center}"
              ".dg-list h2{font-size:17px;line-height:1.5;margin:0}.dg-list h2 a{color:var(--ink);text-decoration:none}.dg-list p{margin:6px 0 0;font-size:14.5px;line-height:1.75}"
              ".dg-list small{display:block;margin-top:6px;font-size:12px;color:var(--muted)}.dg-all{font-size:16px;margin:30px 0 4px;padding-top:12px;border-top:2px solid var(--ink)}.dg-nav{display:flex;justify-content:space-between;gap:12px;margin:24px 0 0;font-weight:700}"
              # TOP STORY: the day's first news stands out; the list stays the same (owner's OK, 21 Nov 2026)
              ".dg-list li.dg-top{padding:16px 16px 16px 56px;border:2px solid var(--ink);border-radius:14px;margin-bottom:8px}.dg-list li.dg-top::before{left:16px;top:18px}"
              ".dg-list li.dg-top h2{font-size:21px}.dg-list li.dg-top p{font-size:15.5px}.dg-k{display:block;font-size:11px;font-weight:900;letter-spacing:.16em;color:var(--clay,#a0522d);margin-bottom:4px}"
              ".dg-sub{font-size:11px;font-weight:900;letter-spacing:.16em;color:var(--muted);margin:14px 0 0}")


# STORYLINE (owner's OK to preview, 20 Nov 2026): one page per developing story, built from the news
# already tagged with the same topic. Name and topics are chosen by the site author; everything else is automatic.
# 'published' is when the page first went out (its first commit), for its structured data: add it with a new entry.
# Once resolved (with 'decided' and 'conclusion'), news written before the decision shows the conclusion on top
# (owner's OK, 21 Nov 2026); 'status_box': False turns it off, 'status_skip': topics where it does not fit.
STORYLINES = [
    {'slug': 'ferrari-hamilton-leclerc', 'published': '2026-11-20T16:32:40+09:00', 'name': 'フェラーリ、ハミルトンとルクレールの溝',
     'topics': ['ferrari-hamilton-leclerc-mexico', 'ferrari-hamilton-leclerc-rift', 'ferrari-vegas-collision', 'ferrari-leclerc-internal-sanctions'],
     'dek': 'メキシコGPの接触から始まった、フェラーリの2人の関係をめぐる報道を、最初から順に追います。'},
    {'slug': 'lawson-2027-seat', 'status_box': True, 'published': '2026-11-20T16:32:40+09:00', 'name': 'ローソン、2027年のシート',
     'topics': ['lawson-2027-seat', 'racingbulls-lawson-tsolov-2027', 'tsolov-reserve-2027'],
     'status': 'resolved', 'decided': '2026-11-12',
     'conclusion': 'レーシングブルズは、2027年もローソンとリンドブラッドの2人で戦うと発表した。',
     'dek': '2027年もレーシングブルズに残ることが決まった。そこまでのローソンをめぐる報道を、最初から順に追います。'},
    {'slug': 'cadillac-2027-drivers', 'status_box': True, 'status_skip': ['perez-cadillac-2029', 'cadillac-ugochukwu-2027'], 'published': '2026-11-20T16:32:40+09:00', 'name': 'キャデラック、2027年のドライバー',
     'topics': ['cadillac-2027-drivers-rumor', 'cadillac-2027-lineup', 'cadillac-ugochukwu-2027', 'cadillac-bottas-2027', 'herta-cadillac-seat-comment', 'cadillac-bottas-herta', 'perez-cadillac-2029'],
     'status': 'resolved', 'decided': '2026-11-18',
     'conclusion': 'キャデラックは2027年もボッタスを起用し、ハータの昇格は見送られた。',
     'dek': '2027年もボッタスが走ることになった。そこまでのキャデラックのドライバーをめぐる報道を、最初から順に追います。'},
    {'slug': 'audi-tsunoda-appeal', 'min': 3, 'status_box': True, 'published': '2026-11-23T19:27:00+09:00', 'name': '角田の1点をめぐるアウディの控訴',
     'topics': ['audi-tsunoda-appeal', 'italy-gp-audi-protest', 'audi-tsunoda-monza-appeal'],
     'status': 'resolved', 'decided': '2026-11-27',
     'conclusion': 'FIA国際控訴裁判所はアウディの控訴を退け、イタリアGPでの角田の10位と1点は確定した。',
     'dek': 'アウディの控訴は退けられ、イタリアGPでの角田の10位は確定した。そこまでの報道を、最初から順に追います。'},
    {'slug': 'piastri-mclaren-future', 'published': '2026-11-20T16:32:40+09:00', 'name': 'ピアストリとマクラーレンのこれから',
     'topics': ['piastri-mclaren-future'],
     'dek': 'マネジメント契約の終了と、ノリスとの差。ピアストリをめぐる報道を、最初から順に追います。'},
    {'slug': 'haas-2027-drivers', 'published': '2026-11-20T16:56:41+09:00', 'name': 'ハース、2027年のドライバー',
     'topics': ['haas-ocon-camara-brazil', 'ocon-haas-exit-official', 'bearman-haas-2027', 'haas-bearman-2027', 'haas-camara-vegas', 'haas-camara-2027',
                'haas-2027-seat-doohan-camara', 'haas-komatsu-camara-choice', 'ocon-hirakawa-mexico',
                'haas-bearman-guarantee', 'bearman-2027-delay', 'bearman-haas-contract-2027'],
     'status_box': True, 'status_skip': ['ocon-hirakawa-mexico', 'haas-camara-vegas'],
     'status': 'resolved', 'decided': '2026-11-26',
     'conclusion': 'ハースは2027年、ベアマンとカマラの2人で戦う。ベアマンの残留は11月26日に発表された。',
     'dek': 'オコンが外れてカマラが決まり、最後にベアマンの残留が発表された。ハースの2027年をめぐる報道を、最初から順に追います。'},
    {'slug': 'aston-honda-2026', 'published': '2026-11-20T16:56:41+09:00', 'name': 'アストンマーティン・ホンダの苦戦',
     'topics': ['honda-aston-pu-weakness', 'aston-martin-mexico-double-dnf', 'honda-stroll-battery-retirement', 'honda-alonso-engine-dispute', 'honda-aduo2-reveal',
                'alonso-singapore-honda-drivability', 'honda-pu-struggle', 'newey-honda-progress-2027', 'aston-honda-vegas-straights', 'stroll-honda-power-vegas'],
     'dek': 'パワー不足、リタイア、アロンソとの食い違い。アストンマーティン・ホンダの2026年をめぐる報道を、最初から順に追います。'},
    {'slug': 'f1-v8-engine', 'published': '2026-11-20T16:56:41+09:00', 'name': 'F1のV8エンジン復活案',
     'topics': ['f1-v8-engine-proposal', 'fia-v8-2030', 'f1-v8-engine-2030', 'f1-2030-v8-engine', 'f1-2031-v8-engine'],
     'dek': 'いつから、どんなエンジンになるのか。F1のV8復活案をめぐる報道を、最初から順に追います。'},
    {'slug': 'antonelli-title-2026', 'published': '2026-11-20T16:56:41+09:00', 'name': 'アントネッリ、王座への道',
     'topics': ['antonelli-title-austin', 'antonelli-austin-title-chance', 'antonelli-austin-match-point', 'antonelli-title-mexico', 'antonelli-title-timeline', 'antonelli-champion-2026'],
     'status': 'resolved', 'decided': '2026-11-01',
     'conclusion': 'アントネッリはメキシコシティGPで3位に入り、2026年のワールドチャンピオンになった。オースティンでは決まらず、メキシコに持ち越していた。',
     'dek': 'オースティンでは決まらず、メキシコシティGPで決まった。アントネッリの2026年の王座までの報道を、順に追います。'},
]
SL_BY_TOPIC = {t: x for x in STORYLINES for t in x['topics']}
SL_CSS = (".sl-k{font-size:11px;letter-spacing:.16em;font-weight:800;color:var(--accent,#a0522d)}.sl-stat{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}"
          ".sl-stat span{border:1px solid var(--line);border-radius:999px;padding:4px 11px;font-size:13px;font-weight:700}"
          ".sl-now{border:1px solid var(--line);border-radius:14px;padding:14px 16px;background:var(--surface);margin:16px 0}.sl-now small{font-size:11px;letter-spacing:.12em;font-weight:800;color:var(--muted)}"
          ".sl-now b{display:block;font-size:17px;line-height:1.5;margin:6px 0}.sl-now p{margin:0;font-size:14.5px;line-height:1.8}"
          ".sl-h{font-size:12px;letter-spacing:.16em;font-weight:900;margin:28px 0 8px;padding-top:14px;border-top:2px solid var(--ink)}"
          ".sl-tl{list-style:none;margin:0;padding:0 0 0 14px;border-left:2px solid var(--line)}.sl-tl li{position:relative;padding:0 0 12px 12px}"
          ".sl-tl li::before{content:'';position:absolute;left:-21px;top:6px;width:10px;height:10px;border-radius:50%;background:var(--ink)}"
          ".sl-tl .d{font-size:12px;font-weight:800;color:var(--muted)}.sl-tl a{display:block;color:var(--ink);font-weight:700;line-height:1.55;text-decoration:none}"
          ".sl-tl small{font-size:12px;color:var(--muted)}.sl-kn li{margin:0 0 8px;line-height:1.75}.sl-src{font-size:12px;color:var(--muted)}"
          ".sl-rel{list-style:none;margin:0;padding:0}.sl-rel li{border-top:1px solid var(--line);padding:10px 0}.sl-rel a{color:var(--ink);font-weight:700;text-decoration:none}.sl-rel small{display:block;font-size:12.5px;color:var(--muted);margin-top:2px}"
          ".sl-st.sl-on{background:#2F7A72;color:#fff;border-color:#2F7A72}.sl-st.sl-done{background:#1F2420;color:#fff;border-color:#1F2420}.sl-end{border-color:#1F2420}.sl-dec{display:block;font-size:12px;font-weight:900;letter-spacing:.08em;color:#a0522d;margin:2px 0}"
          ".sl-ppl{display:flex;flex-wrap:wrap;gap:6px}.sl-ppl a{border:1px solid var(--line);border-radius:999px;padding:5px 11px;font-size:13px;font-weight:700;color:var(--ink);text-decoration:none}")


SL_GENERIC = {'f1', 'gp', '2026', '2027', '2028', '2030', '2031', 'vegas', 'lasvegas', 'qatar', 'mexico', 'brazil', 'race', 'team', 'new', 'seat', 'future'}


def storyline_checks(allarts):
    """Keeps STORYLINES fresh (outside review, 28 Nov 2026). Prints only, for whoever runs the build:
    A) a story still followed with no news for 7 days, B) a recent topic whose name shares 2+ words with a story
    but is not in it (3+ words, or 2 words and 2+ news; only for stories still followed), C) a date in the story's dek that has passed while the story is still followed."""
    now = datetime.now(JST)
    used = {t for x in STORYLINES for t in x['topics']}
    recent = {}
    for a in allarts:
        k = a.get('topic')
        if k and k not in used and (now - when(a)).days <= 14:
            recent.setdefault(k, []).append(a)
    out = []
    for x in STORYLINES:
        tp = set(x['topics'])
        arts = [a for a in allarts if a.get('topic') in tp]
        last = max((when(a) for a in arts), default=None)
        if x.get('status') != 'resolved':
            if last and (now - last).days >= 7:
                out.append(f"{x['slug']}: 追いかけ中なのに、最後の記事が{(now - last).days}日前（{last:%m/%d}）")
            for mo, d in re.findall(r'(\d{1,2})月(\d{1,2})日', x.get('dek', '')):
                try:
                    dt = datetime(now.year, int(mo), int(d), tzinfo=JST)
                except ValueError:
                    continue
                if dt.date() < now.date():
                    out.append(f"{x['slug']}: 紹介文の「{mo}月{d}日」が過ぎています")
        if x.get('status') == 'resolved':
            continue
        words = {w for t in tp for w in t.split('-')} - SL_GENERIC
        for k, L in recent.items():
            common = (set(k.split('-')) - SL_GENERIC) & words
            if len(common) >= 3 or (len(common) == 2 and len(L) >= 2):
                out.append(f"{x['slug']}: 入っていない似た話題 {k}（{len(L)}本、共通 {'/'.join(sorted(common))}）")
    out = list(dict.fromkeys(out))
    for o in out:
        print('STORYLINE CHECK:', o)
    return out


def build_storylines(arch, allarts):
    """storyline/<slug>/ and storyline/: TIMELINE of the topic's news, the newest state (the topic summary the
    news run keeps), WHAT WE KNOW / DON'T KNOW only from a STORY that used the same news, related STORY,
    columns and people."""
    W = '月火水木金土日'
    sm, cards = [], []
    for x in STORYLINES:
        arts = sorted([a for a in allarts if a.get('topic') in x['topics'] and a.get('kind', 'news') not in ('fan', 'voice')], key=when)
        if len(arts) < x.get('min', 5):  # 'min': a story set up before it grows (Tsunoda appeal, 23 Nov 2026)
            continue
        ids = {a['id'] for a in arts}
        newest = arts[-1]
        tinfo = (arch.get('topics') or {}).get(newest.get('topic'), {})
        srcs = {a['source'] for a in arts}
        d0, d1 = when(arts[0]).astimezone(JST), when(newest).astimezone(JST)
        b = [f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/storyline/">STORYLINE</a> › {e(x["name"])}</nav><div class="xp">'
             f'<p class="sl-k">STORYLINE</p><h1>{e(x["name"])}</h1><p class="lead">{e(x["dek"])}</p>'
             f'<div class="sl-stat"><span class="sl-st sl-{"done" if x.get("status") == "resolved" else "on"}">{"決着済み" if x.get("status") == "resolved" else "追いかけ中"}</span><span>報道 {len(arts)} 本</span><span>{len(srcs)} 媒体</span><span>{d0.month}/{d0.day} → {d1.month}/{d1.day}</span></div>'
             + (f'<div class="sl-now sl-end"><small>結論' + (f'・{int(x["decided"][5:7])}月{int(x["decided"][8:10])}日に決着' if x.get('decided') else '') + f'</small><p>{e(x["conclusion"])}</p></div>' if x.get('status') == 'resolved' and x.get('conclusion') else '')
             + f'<div class="sl-now"><small>{"最後の動き" if x.get("status") == "resolved" else "いまの状況"}・{d1.month}月{d1.day}日（{W[d1.weekday()]}）までの報道から</small>'
             f'<b><a href="/news/{e(newest["id"])}/" data-track="click/storyline/{x["slug"]}/latest">{e(tinfo.get("title") or newest["title"])}</a></b>'
             f'<p>{e(tinfo.get("summary") or newest.get("summary", ""))}</p></div>']
        # STORY that used these news: its 「共通して言えること」 and 「分からないこと」
        hubs = [H for H in hubs_newest() if ids & {o.get('id') for o in H.get('outlets') or []}]
        # WHAT WE KNOW / DON'T KNOW: only when written by hand in STORYLINES ('known', 'unknown'); a STORY's own
        # notes are about its person, not always about the whole storyline (seen in the preview, 20 Nov 2026)
        if x.get('known'):
            b.append('<h2 class="sl-h">WHAT WE KNOW　分かっていること</h2><ul class="sl-kn">' + ''.join(f'<li>{e(k)}</li>' for k in x['known']) + '</ul>')
        if x.get('unknown'):
            b.append('<h2 class="sl-h">WHAT WE DON\'T KNOW　まだ分からないこと</h2><ul class="sl-kn">' + ''.join(f'<li>{e(k)}</li>' for k in x['unknown']) + '</ul>')
        days = {}
        for a in arts:
            days.setdefault(when(a).astimezone(JST).date(), []).append(a)
        dec = x.get('decided') if x.get('status') == 'resolved' else None
        tl = ''.join(f'<li><span class="d">{d.month}月{d.day}日（{W[d.weekday()]}）</span>'
                     + ('<span class="sl-dec">── ここで決着 ──</span>' if dec == d.isoformat() else '')
                     + ''.join(f'<a href="/news/{e(a["id"])}/" data-track="click/storyline/{x["slug"]}/tl">{e(a["title"])}</a><small>{e(a["source"])}</small>' for a in v) + '</li>'
                     for d, v in sorted(days.items()))
        b.append(f'<h2 class="sl-h">TIMELINE　始まりから今まで</h2><ol class="sl-tl">{tl}</ol>')
        rel = [f'<li><a href="/topics/{e(H["slug"])}/" data-track="click/storyline/{x["slug"]}/story">STORY｜{e(H["title"])}</a></li>' for H in hubs[:3]]
        for f in sorted(__import__('glob').glob(os.path.join(ROOT, 'lens', '*.json')), reverse=True):
            L = load(os.path.relpath(f, ROOT)) or {}
            if L.get('slug') and not L.get('draft') and set(L.get('topics') or [L.get('topic')]) & set(x['topics']):
                rel.append(f'<li><a href="/lens/{e(L["slug"])}/" data-track="click/storyline/{x["slug"]}/lens">コラム｜{e(L.get("title", ""))}</a></li>')
            if len(rel) >= 8:
                break
        if rel:
            b.append('<h2 class="sl-h">RELATED　あわせて読む</h2><ul class="sl-rel">' + ''.join(rel) + '</ul>')
        text = ' '.join(a['title'] for a in arts)
        cnt = []
        for q in PEOPLE:
            n = sum(1 for a in arts if any(_kw_hit(nm, a['title']) for nm in [q['name']] + [al for al in (q.get('aliases') or []) if len(al) >= 3]))
            if n:
                cnt.append((n, q))
        cnt.sort(key=lambda t: -t[0])
        if cnt:
            b.append('<h2 class="sl-h">PEOPLE　この話題の人</h2><div class="sl-ppl">' + ''.join(
                f'<a href="{rb_url("person-" + q["id"])}" data-track="click/storyline/{x["slug"]}/person">{e(q["name"])}</a>' for n, q in cnt[:6]) + '</div>')
        b.append('<p class="lead" style="margin-top:22px"><a href="/storyline/">← STORYLINE の一覧</a></p></div>')
        url = f'{SITE}/storyline/{x["slug"]}/'
        done = x.get('status') == 'resolved'
        # structured data (owner's OK, 20 Nov 2026): the page as an Article naming its people, with the TIMELINE as a list of our news pages
        sl_ld = {'@context': 'https://schema.org', '@type': 'Article', 'headline': x['name'], 'description': x['dek'],
                 'datePublished': x.get('published') or when(newest).isoformat(timespec='seconds'),  # when this page first went out (first commit)
                 'dateModified': max([when(newest)] + ([_iso(x['published'])] if x.get('published') else [])).isoformat(timespec='seconds'),
                 'inLanguage': 'ja', 'image': [i for i in (hero_img(f'storyline/{x["slug"]}', x['name'] + ' ' + x['dek'], TEAMS_ALL), OG_IMAGE) if i],
                 'mainEntityOfPage': url, 'author': PUBLISHER, 'publisher': PUBLISHER,
                 'mentions': [{'@type': 'Person', 'name': q['name'], 'url': SITE + rb_url('person-' + q['id'])} for n, q in cnt[:6]],
                 'hasPart': {'@type': 'ItemList', 'name': 'TIMELINE', 'itemListOrder': 'https://schema.org/ItemListOrderAscending', 'numberOfItems': len(arts),
                             'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'url': f'{SITE}/news/{a["id"]}/', 'name': a['title']} for i, a in enumerate(arts)]}}
        if not sl_ld['mentions']:
            del sl_ld['mentions']
        crumbs = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'トップ', 'item': SITE + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'STORYLINE', 'item': SITE + '/storyline/'},
            {'@type': 'ListItem', 'position': 3, 'name': x['name'], 'item': url}]}
        write(f'storyline/{x["slug"]}/index.html', page(f'{x["name"]}｜' + ('決まるまでの経緯' if done else 'これまでの経緯と最新情報') + '｜STORYLINE｜F1グリッドウォーク',
              (x['dek'] + f' 報道{len(arts)}本、{len(srcs)}媒体。')[:150], url, '\n'.join(b), f'<style>{XP_CSS}{SL_CSS}</style>\n' + ld(crumbs) + ld(sl_ld), og_type='article'))
        sm.append((url, d1.isoformat(timespec='seconds'), 'daily', '0.7'))
        cards.append((d1, x['name'], url, f'<li><a href="/storyline/{x["slug"]}/" data-track="click/storyline/index"><b>{e(x["name"])}</b></a>'
                          f'<small>' + (f'決着 {int(x["decided"][5:7])}/{int(x["decided"][8:10])} · ' if done and x.get('decided') else '') + f'報道 {len(arts)} 本 · 最終更新 {d1.month}/{d1.day}</small></li>', done))
    if cards:
        body = ('<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › STORYLINE</nav><div class="xp"><p class="sl-k">STORYLINE</p><h1>STORYLINE</h1>'
                '<p class="lead">F1の話題を、始まりから今まで1ページで追えるようにしました。新しく動いた順です。</p>'
                '<h2 class="sl-h">追いかけ中</h2><ul class="sl-rel">' + ''.join(c for _, _n, _u, c, dn in sorted(cards, key=lambda t: t[0], reverse=True) if not dn) + '</ul>'
                + ('<h2 class="sl-h">決着済み</h2><ul class="sl-rel">' + ''.join(c for _, _n, _u, c, dn in sorted(cards, key=lambda t: t[0], reverse=True) if dn) + '</ul>' if any(dn for *_, dn in cards) else '') + '</div>')
        idx_ld = {'@context': 'https://schema.org', '@type': 'CollectionPage', 'name': 'STORYLINE', 'url': SITE + '/storyline/', 'inLanguage': 'ja', 'publisher': PUBLISHER,
                  'mainEntity': {'@type': 'ItemList', 'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'url': u_, 'name': n_}
                                                                           for i, (_, n_, u_, _c, _dn) in enumerate(sorted(cards, key=lambda t: t[0], reverse=True))]}}
        idx_crumbs = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'トップ', 'item': SITE + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'STORYLINE', 'item': SITE + '/storyline/'}]}
        write('storyline/index.html', page('STORYLINE｜F1の話題を始まりから決着まで追う｜F1グリッドウォーク',
              'F1の続いている話題と決着した話題を、最初の報道から最新の動き・決着まで時系列で追えるページの一覧。', SITE + '/storyline/', body,
              f'<style>{XP_CSS}{SL_CSS}</style>\n' + ld(idx_crumbs) + ld(idx_ld), og_type='website'))
        sm.append((SITE + '/storyline/', max(c[0] for c in cards).isoformat(timespec='seconds'), 'daily', '0.6'))
    return sm


SEARCH_CSS = (".sr-best{display:block;margin:10px 0 14px;padding:14px 16px;border:1px solid var(--line);border-left:4px solid var(--ink);border-radius:12px;background:var(--paper);color:var(--ink);text-decoration:none}"
              ".sr-best small{display:block;font-size:11.5px;font-weight:800;color:var(--muted)}.sr-best b{display:block;font-size:19px;margin:2px 0 4px}"
              ".sr-best span{display:block;font-size:13.5px;line-height:1.7;color:var(--muted)}.sr-best em{display:block;font-style:normal;font-weight:800;font-size:14px;margin-top:6px}"
              ".sr-f{display:flex;gap:8px;margin:14px 0 6px}.sr-f input{flex:1;min-width:0;font:inherit;font-size:16px;padding:11px 14px;border:1px solid var(--line);border-radius:12px;background:var(--paper);color:var(--ink)}"
              ".sr-f button{font:inherit;font-weight:700;padding:0 18px;border:0;border-radius:12px;background:var(--ink);color:var(--paper);cursor:pointer}"
              ".sr-n{color:var(--muted);font-size:13px;margin:6px 0 14px}.sr-g{margin:22px 0 0}.sr-g h2{font-size:15px;margin:0 0 6px;padding-bottom:6px;border-bottom:1px solid var(--line)}"
              ".sr-g ul{list-style:none;margin:0;padding:0}.sr-g li{padding:10px 0;border-bottom:1px solid var(--line)}.sr-g li:last-child{border-bottom:0}.sr-g h2{border-bottom:0}.sr-g li a{font-weight:700;color:var(--ink);text-decoration:none;line-height:1.5}"
              ".sr-g li a:hover{text-decoration:underline}.sr-g li small{display:block;color:var(--muted);font-size:12px;margin-top:2px}.sr-g li p{margin:3px 0 0;color:var(--muted);font-size:13px;line-height:1.6}"
              ".sr-more{font:inherit;font-size:13px;font-weight:700;margin-top:10px;padding:8px 14px;border:1px solid var(--line);border-radius:10px;background:none;color:var(--ink);cursor:pointer}"
              ".sr-hint{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}.sr-hint a{font-size:13px;padding:6px 12px;border:1px solid var(--line);border-radius:999px;color:var(--ink);text-decoration:none}")

SEARCH_JS = r"""<script>(function(){
var f=document.getElementById('sr-f'),q=document.getElementById('sr-q'),out=document.getElementById('sr-out');if(!f||!q||!out)return;
var D={},N=0;
function esc(t){return String(t).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
/* the same word in hiragana or katakana, full or half width, upper or lower case */
function norm(t){t=String(t||'');try{t=t.normalize('NFKC')}catch(e){}return t.toLowerCase().replace(/[ぁ-ゖ]/g,function(c){return String.fromCharCode(c.charCodeAt(0)+96)}).replace(/[\s・･\-‐－]/g,'');}
function get(k,u){return fetch(u).then(function(r){return r.json()}).then(function(j){j.forEach(function(x){x._n=norm(x.t)+'|'+norm(x.k)+'|'+norm(x.g);});D[k]=j;}).catch(function(){D[k]=[];});}
var ready=Promise.all([get('names','/deep/rules/names.json'),get('cols','/colidx.json'),get('news','/search-index.json')]);
var G=[['names','用語・人物',8,'term'],['line','STORYLINE',8,'storyline'],['cols','STORY・コラム',8,'col'],['news','ニュース',20,'news']];
function render(v){
  if(!v.trim()){out.innerHTML='';return;}
  var ws=v.trim().split(/\s+/).map(norm).filter(Boolean);
  var hit=function(x){return ws.every(function(w){return x._n.indexOf(w)>=0})};
  var names=(D.names||[]).filter(hit),news=(D.news||[]).filter(hit),cols=(D.cols||[]).filter(hit);
  /* a name that is the word itself comes first */
  /* the closest name first: the name itself, then a listed other name, then a name that starts or ends with the word (a surname); people before terms on a tie */
  var w0=norm(v.trim());names.forEach(function(x){var t=norm(x.t),ks=String(x.k||'').split(/\s+/).map(norm);
    x._s=(t===w0?4:ks.indexOf(w0)>=0?3:(t.indexOf(w0)===0||t.slice(-w0.length)===w0)?2:0);if(x._s&&/^人物/.test(x.g))x._s+=.5;});
  names.sort(function(a,b){return b._s-a._s});
  var best=names[0]&&names[0]._s>=2&&!(names[1]&&names[1]._s===names[0]._s)?names[0]:null;
  var R={names:names,line:news.filter(function(x){return x.g==='STORYLINE'}),cols:cols,news:news.filter(function(x){return x.g!=='STORYLINE'})};
  var total=names.length+news.length+cols.length;
  var h='<p class="sr-n">「'+esc(v.trim())+'」の検索結果：'+total+' 件</p>';
  if(best)h+='<a class="sr-best" href="'+esc(best.u)+'" data-track="click/search/best"><small>'+esc(best.g)+'</small><b>'+esc(best.t)+'</b>'+(best.s?'<span>'+esc(best.s)+'</span>':'')+'<em>'+(/^人物/.test(best.g)?'人物ページ':'用語のページ')+' →</em></a>';
  if(!total)h+='<p>見つかりませんでした。言葉を短くするか、カタカナ・ひらがなを変えて試してください。</p>';
  G.forEach(function(g){var L=R[g[0]];if(!L.length)return;
    h+='<div class="sr-g" data-g="'+g[0]+'"><h2>'+g[1]+'（'+L.length+'）</h2><ul>'+L.map(function(x,i){
      return '<li'+(i>=g[2]?' hidden':'')+'><a href="'+esc(x.u)+'" data-track="click/search/'+g[3]+'">'+esc(x.t)+'</a><small>'+esc(x.g)+(x.d?' · '+esc(x.d):'')+'</small>'+(x.s?'<p>'+esc(x.s)+'</p>':'')+'</li>'}).join('')+'</ul>'
      +(L.length>g[2]?'<button type="button" class="sr-more">もっと見る（ほか '+(L.length-g[2])+' 件）</button>':'')+'</div>';});
  out.innerHTML=h;}
out.addEventListener('click',function(e){var b=e.target.closest('.sr-more');if(!b)return;var s=b.parentNode;s.querySelectorAll('li[hidden]').forEach(function(li,i){if(i<30)li.hidden=false;});var left=s.querySelectorAll('li[hidden]').length;if(left)b.textContent='もっと見る（ほか '+left+' 件）';else b.remove();});
function go(v,push){var n=++N;out.innerHTML=v.trim()?'<p class="sr-n">探しています…</p>':'';ready.then(function(){if(n===N)render(v);});
  if(push!==false){try{history.replaceState(null,'',v.trim()?'?q='+encodeURIComponent(v.trim()):location.pathname);}catch(e){}}}
f.addEventListener('submit',function(e){e.preventDefault();q.blur();go(q.value);});
var tm;q.addEventListener('input',function(){clearTimeout(tm);tm=setTimeout(function(){go(q.value)},250);});
var p0='';try{p0=new URLSearchParams(location.search).get('q')||'';}catch(e){}
if(p0){q.value=p0;go(p0,false);}
document.querySelectorAll('.sr-hint a').forEach(function(a){a.addEventListener('click',function(e){e.preventDefault();q.value=a.textContent;go(q.value);});});
})();</script>"""


REACT = {}  # topic -> its news, for topics reported by 3+ outlets in 2+ countries (filled in main)
REACT_CSS = (".rx-k{font-size:11px;font-weight:900;letter-spacing:.16em;color:var(--clay,#a0522d);margin:0}"
             ".rx-meta{color:var(--muted);font-size:13px;margin:6px 0 10px}.rx-regs{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 14px;padding:0;list-style:none}"
             ".rx-regs li{font-size:12.5px;font-weight:700;padding:4px 10px;border:1px solid var(--line);border-radius:999px}"
             ".rx-sum{margin:12px 0 4px;padding:12px 14px;border-left:4px solid var(--ink);background:var(--paper);border-radius:8px;font-size:14.5px;line-height:1.8}"
             ".rx-sum small{display:block;font-size:11px;font-weight:800;letter-spacing:.08em;color:var(--muted);margin-bottom:2px}"
             ".rx-h{font-size:16px;margin:22px 0 4px;padding-top:10px;border-top:2px solid var(--ink)}.rx-note{color:var(--muted);font-size:12.5px;margin:4px 0 0}"
             ".rx-idx{list-style:none;margin:14px 0 0;padding:0}.rx-idx li{padding:12px 0;border-top:1px solid var(--line)}.rx-idx a{font-weight:800;color:var(--ink);text-decoration:none;line-height:1.5}"
             ".rx-idx small{display:block;color:var(--muted);font-size:12px;margin-top:3px}")


def react_topics(arts):
    """Topics that 3+ outlets in 2+ countries reported: one 「海外メディアの反応」 page each (owner's OK to preview, 23 Nov 2026)."""
    by = {}
    for a in arts:
        if a.get('topic'):
            by.setdefault(a['topic'], []).append(a)
    return {k: sorted(v, key=when) for k, v in by.items()
            if len({a['source'] for a in v}) >= 3 and len({a.get('region') for a in v}) >= 2}


def react_line(k):
    v = REACT.get(k) or []
    return len({a['source'] for a in v}), len({a.get('region') for a in v})


def build_reactions(arch, flag_of):
    """/reaction/<topic>/: one news story as each country's media reported it, our Japanese headlines grouped by country,
    each linking to its summary page (owner's OK to preview, 23 Nov 2026). /reaction/ lists them, newest first."""
    sm, rows = [], []
    for k, v in REACT.items():
        t = (arch.get('topics') or {}).get(k) or {}
        title = (t.get('title') or v[0]['title']).replace('　', ' ').strip()
        n, r = react_line(k)
        regs = {}
        for a in v:
            regs.setdefault(a.get('region') or 'その他', []).append(a)
        order = sorted(regs, key=lambda g: (-len(regs[g]), g))
        d0, d1 = when(v[0]).astimezone(JST), when(v[-1]).astimezone(JST)
        span = f'{d0.month}月{d0.day}日' + ('' if d0.date() == d1.date() else f'〜{d1.month}月{d1.day}日')
        url = f'{SITE}/reaction/{k}/'
        sl_ = SL_BY_TOPIC.get(k)
        body = (f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/reaction/">海外メディアの反応</a> › {e(_cut(title, 30))}</nav><div class="xp">'
                f'<p class="rx-k">海外メディアの反応 · WORLD REACTION</p><h1>{e(title)}</h1>'
                f'<p class="rx-meta">{n}媒体・{r}つの国と地域が報じました（{span}）。見出しを押すと、日本語の要約が読めます。</p>'
                '<ul class="rx-regs">' + ''.join(f'<li>{e(g)} {len(regs[g])}</li>' for g in order) + '</ul>'
                + (f'<div class="rx-sum"><small>この話題のあらまし</small>{e(t["summary"])}</div>' if t.get('summary') else '')
                + (f'<p class="ent-more"><a href="/storyline/{sl_["slug"]}/" data-track="click/reaction/storyline">STORYLINE｜{e(sl_["name"])}を最初から追う →</a></p>' if sl_ else '')
                + ''.join(f'<h2 class="rx-h">{e(g)}の' + ('ファンの声' if all(kind_of(a) in ('voice', 'fan') for a in regs[g]) else '報道') + f'（{len(regs[g])}）</h2><ul class="list">' + ''.join(item_li(a, flag_of) for a in regs[g]) + '</ul>' for g in order)
                + '<p class="rx-note">見出しと要約は、F1グリッドウォークが原文を読んで日本語で書いたものです。各ページから原文へ進めます。</p>'
                '<p class="ent-more"><a href="/reaction/">ほかの話題の反応を見る</a><a href="/news/">ニュース一覧</a></p></div>')
        lds = (_crumbs_ld([('トップ', SITE + '/'), ('海外メディアの反応', SITE + '/reaction/'), (title, url)])
               + ld({'@context': 'https://schema.org', '@type': 'CollectionPage', 'name': title, 'url': url, 'inLanguage': 'ja', 'publisher': PUBLISHER,
                     'dateModified': when(v[-1]).isoformat(timespec='seconds'),
                     'mainEntity': {'@type': 'ItemList', 'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'url': f'{SITE}/news/{a["id"]}/', 'name': a['title']} for i, a in enumerate(v)]}}))
        desc = f'{title}。{"・".join(order[:4])}など{n}媒体の報じ方を、日本語の見出しで比べられます。' + (t.get('summary') or '')
        write(f'reaction/{k}/index.html', page(f'{title}｜海外メディアの反応（{n}媒体）｜F1グリッドウォーク', desc[:150], url, body,
                                             f'<style>{XP_CSS}{REACT_CSS}</style>\n' + lds, og_type='article'))
        sm.append((url, when(v[-1]).isoformat(timespec='seconds'), None, '0.6'))
        rows.append((when(v[-1]), f'<li><a href="/reaction/{k}/" data-track="click/reaction/index">{e(title)}</a><small>{n}媒体・{r}つの国と地域 · {"・".join(order[:4])} · 最新 {d1.month}/{d1.day}</small></li>'))
    rows.sort(key=lambda x: x[0], reverse=True)
    body = ('<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › 海外メディアの反応</nav><div class="xp">'
            '<p class="rx-k">WORLD REACTION</p><h1>海外メディアの反応</h1>'
            f'<p class="lead">いくつもの国の媒体が報じた話題を、国ごとの見出しで比べられます。{len(rows)}の話題があります（新しい順）。</p>'
            '<ul class="rx-idx">' + ''.join(r_ for _, r_ in rows) + '</ul></div>')
    write('reaction/index.html', page('海外メディアの反応｜F1の話題を各国の報道で比べる｜F1グリッドウォーク',
                                      'F1の話題を、イギリス・ドイツ・イタリア・オランダ・日本など各国の媒体がどう報じたか、日本語の見出しで比べられる一覧。', SITE + '/reaction/', body,
                                      f'<style>{XP_CSS}{REACT_CSS}</style>\n' + _crumbs_ld([('トップ', SITE + '/'), ('海外メディアの反応', SITE + '/reaction/')]), og_type='website'))
    sm.append((SITE + '/reaction/', max((x[0] for x in rows), default=RUN_NOW).isoformat(timespec='seconds'), None, '0.7'))
    return sm


def react_top():
    """The top page's 「いま各国が報じている話題」: the 3 newest of the last 3 days."""
    recent = sorted(((when(v[-1]), k) for k, v in REACT.items() if (RUN_NOW - when(v[-1])).days < 3), reverse=True)[:3]
    if not recent:
        return ''
    out = []
    for _, k in recent:
        v = REACT[k]
        n, r = react_line(k)
        t = (ARCH_TOPICS.get(k) or {}).get('title') or v[0]['title']
        regs = []
        for a in v:
            if a.get('region') and a['region'] not in regs:
                regs.append(a['region'])
        out.append(f'<li><a href="/reaction/{k}/" data-track="click/top/reaction"><b>{e(t.replace(chr(0x3000), " "))}</b><span>{n}媒体 · {"・".join(regs[:4])} →</span></a></li>')
    return ('<style>.rx-top{margin:10px 0 14px;padding:12px 14px;border:2px solid var(--ink);border-radius:14px}.rx-top p{margin:0 0 6px;font-size:11px;font-weight:900;letter-spacing:.16em;color:var(--clay,#a0522d)}'
            '.rx-top ul{list-style:none;margin:0;padding:0}.rx-top li{border-top:1px solid var(--line)}.rx-top li:first-child{border-top:0}'
            '.rx-top a{display:block;padding:8px 0;color:var(--ink);text-decoration:none}.rx-top b{display:block;font-size:15px;line-height:1.5}.rx-top span{font-size:12px;color:var(--muted)}'
            '.rx-top .rx-all{display:inline-block;margin-top:6px;font-size:13px;font-weight:700}</style>'
            '<section class="rx-top" aria-label="いま各国が報じている話題"><p>いま各国が報じている話題 · WORLD REACTION</p><ul>' + ''.join(out) + '</ul>'
            '<a class="rx-all" href="/reaction/" data-track="click/top/reaction/all">海外メディアの反応をもっと見る →</a></section>')


ARCH_TOPICS = {}


def _cut(t, n):
    return t if len(t) <= n else t[:n - 1] + '…'


def build_search():
    """/search/: one page to look for a word across terms, people, STORYLINE, STORY, columns and every news
    (outside review, owner's OK, 20 Nov 2026). Reads three small files only when opened; results are not indexed."""
    names = []
    for t in (RULES or {}).get('terms', []):
        names.append({'t': t['term'], 'u': rb_url(t['id']), 'g': '用語・' + t.get('cat', ''), 'k': ' '.join(t.get('aliases', [])), 's': _cut(t.get('short') or '', 70)})
    for q in PEOPLE:
        names.append({'t': q['name'], 'u': rb_url('person-' + q['id']), 'g': '人物・' + (q.get('org') or ''),
                      'k': ' '.join([q.get('en', ''), q.get('role', '')] + (q.get('aliases') or [])), 's': _cut(q.get('short') or '', 70)})
    write('deep/rules/names.json', json.dumps(names, ensure_ascii=False, separators=(',', ':')))
    hints = ['角田', 'ハミルトン', 'キャデラック', 'ポールポジション', 'ラスベガス', 'ホンダ']
    body = ('<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › 検索</nav><div class="xp"><h1>サイト内を探す</h1>'
            '<p class="lead">用語・人物、STORYLINE、STORY・コラム、これまでのニュースをまとめて探せます。</p>'
            '<form id="sr-f" class="sr-f" action="/search/" method="get" role="search"><input id="sr-q" name="q" type="search" placeholder="例：角田、ペナルティ、ホンダ" aria-label="探す言葉" autocomplete="off" enterkeyhint="search">'
            '<button type="submit">探す</button></form>'
            '<div class="sr-hint">' + ''.join(f'<a href="#">{e(h)}</a>' for h in hints) + '</div>'
            '<div id="sr-out" aria-live="polite"></div>'
            '<noscript><p>この検索は JavaScript を使います。<a href="/news/">ニュース一覧</a>、<a href="/deep/rules/">用語・人物辞典</a>からも探せます。</p></noscript></div>')
    write('search/index.html', page('サイト内検索｜F1グリッドウォーク', 'F1グリッドウォークの用語・人物、STORYLINE、コラム、これまでのニュースをまとめて探せます。',
                                    SITE + '/search/', body + SEARCH_JS, f'<meta name="robots" content="noindex,follow">\n<style>{XP_CSS}{SEARCH_CSS}</style>\n', og_type='website'))


DIGEST_OFFICIAL = ('formula1.com', 'fia.com')
DIGEST_DECIDED = re.compile(r'決定|発表|正式|契約|残留|加入|離脱|起用|裁定|ペナルティ|失格|降格|優勝|ポール|王者|王座|規則|レギュレーション')


def digest_score(a, dc):
    """How high a news goes in the day's digest (outside review, owner's OK, 20 Nov 2026): how many outlets reported the
    same story still counts (up to 5), but an official source, a decision, a result or a rule counts more, and a
    tech piece a little. Rumours are already left out."""
    sc = min(dc.get(a.get('topic'), 1), 5)
    if any(o in (a.get('url') or '') for o in DIGEST_OFFICIAL):
        sc += 4
    if a.get('cat') in ('決勝', '予選'):
        sc += 3
    if DIGEST_DECIDED.search(a.get('title', '')):
        sc += 2
    if a.get('kind') == 'tech':
        sc += 1
    return sc


def build_daily_digest(allarts, flag_of=None):
    """news/daily/YYYY-MM-DD/ — the day's main F1 news on one page (owner's OK, 20 Nov 2026).
    One summary each is thin; ten together make a page worth reading, finding and sharing.
    The day's news is ranked by how many outlets covered the same story."""
    tc = {}
    for a in allarts:
        if a.get('topic'):
            tc[a['topic']] = tc.get(a['topic'], 0) + 1
    days = {}
    for a in allarts:
        if a.get('kind', 'news') not in ('news', 'tech'):  # no rumours in the day's main news (20 Nov 2026)
            continue
        d = when(a).astimezone(JST).date()
        days.setdefault(d, []).append(a)
    alldays = {}  # every article of the day, for 「この日のすべてのニュース」 (the month pages link here, 20 Nov 2026)
    for a in allarts:
        alldays.setdefault(when(a).astimezone(JST).date(), []).append(a)
    keys = sorted(alldays, reverse=True)[:DIGEST_DAYS]
    sm = []
    W = '月火水木金土日'
    for i, d in enumerate(keys):
        dc = {}  # outlets that day on the same story
        for a in days.get(d, []):
            if a.get('topic'):
                dc[a['topic']] = dc.get(a['topic'], 0) + 1
        seen, picks = set(), []
        for a in sorted(days.get(d, []), key=lambda a: (-digest_score(a, dc), -tc.get(a.get('topic'), 1), -when(a).timestamp())):
            k = a.get('topic') or a['id']
            if k in seen:
                continue
            seen.add(k)
            picks.append(a)
            if len(picks) >= 10:
                break
        if len(picks) < 3:  # a quiet day: no 「主な」 list, only every news of the day
            picks = []
        lab = f'{d.month}月{d.day}日（{W[d.weekday()]}）'
        rows = ''.join(
            ('<li class="dg-top"><span class="dg-k">TOP STORY</span>' if j_ == 0 else '<li>')
            + f'<h2><a href="/news/{e(a["id"])}/" data-track="click/digest/{d.isoformat()}' + ('/top' if j_ == 0 else '') + f'">{e(a["title"])}</a></h2>'
            f'<p>{e(a.get("summary", ""))}</p><small>{e(a["source"])}' + (f'（この日、ほか {dc[a["topic"]] - 1} 本の報道）' if dc.get(a.get('topic'), 1) > 1 else '') + '</small></li>'
            for j_, a in enumerate(picks))
        nav = ['<span></span>', '<span></span>']
        if i + 1 < len(keys):
            nav[0] = f'<a href="/news/daily/{keys[i + 1].isoformat()}/" data-track="click/digest/prev">← {keys[i + 1].month}月{keys[i + 1].day}日</a>'
        if i > 0:
            nav[1] = f'<a href="/news/daily/{keys[i - 1].isoformat()}/" data-track="click/digest/next">{keys[i - 1].month}月{keys[i - 1].day}日 →</a>'
        body = (f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/news/">ニュース一覧</a> › {lab}のまとめ</nav>'
                f'<p class="ent-k">DAILY F1 NEWS</p><h1>{d.year}年{lab}のF1ニュースまとめ</h1>'
                + (f'<p class="lead">この日に世界の媒体が報じたF1ニュースから、主な{len(picks)}本を選びました。多くの媒体が報じた話題や、決定・結果のニュースほど上にあります。その下に、この日のほかのニュースも全部並べています。</p>' if picks
                   else f'<p class="lead">この日に紹介したF1ニュースです。</p>')
                + (f'<ol class="dg-list">{rows}</ol>' if picks else '')
                + (lambda rest: (f'<h2 class="dg-all">この日の{"ほかの" if picks else ""}ニュース（{len(rest)}本）</h2>' + _day_list(rest, flag_of)) if rest and flag_of else '')(
                    sorted([a for a in alldays[d] if a not in picks], key=when, reverse=True))
                + f'<div class="dg-nav">{nav[0]}{nav[1]}</div>'
                '<p class="ent-more"><a href="/news/">ニュース一覧</a><a href="/gp/">GPごとに読む</a><a href="/teams/">チームごとに読む</a></p>')
        url = f'{SITE}/news/daily/{d.isoformat()}/'
        n_all = len(alldays[d])
        top3 = '／'.join(a['title'] for a in (picks or sorted(alldays[d], key=when, reverse=True))[:3])
        og_d = None if not picks else rules_og(f'daily-{d.isoformat()}', f'F1ニュースまとめ {lab}', 'DAILY NEWS', picks[0]['title'], f'主な{len(picks)}本',
                        rel=f'news/daily/{d.isoformat()}/og.png', foot='世界のF1ニュースを、日本語で。') if i < 3 or os.path.exists(os.path.join(ROOT, 'news', 'daily', d.isoformat(), 'og.png')) else None
        write(f'news/daily/{d.isoformat()}/index.html', page(
            (f'F1ニュースまとめ {d.year}年{lab}｜主なニュース{len(picks)}本と全{n_all}本｜F1グリッドウォーク' if picks else f'F1ニュース {d.year}年{lab}｜{n_all}本｜F1グリッドウォーク'),
            (f'{d.year}年{lab}のF1のニュース{n_all}本を日本語で。{top3}')[:150], url, body,
            f'<style>{ENT_CSS}{DIGEST_CSS}</style>\n', og_type='article', og_image=og_d))
        sm.append((url, max(when(a) for a in alldays[d]).isoformat(timespec='seconds'), None, '0.6'))
    return sm


def month_days(arts):
    """A month page lists its days, not every article (page weight, owner's OK, 20 Nov 2026): the day, how many news,
    the two main headlines, and a link to that day's page, which has all of them."""
    W = '月火水木金土日'
    by = {}
    for a in arts:
        by.setdefault(when(a).astimezone(JST).date(), []).append(a)
    rows = []
    for d in sorted(by, reverse=True):
        v = by[d]
        dc = {}
        for a in v:
            if a.get('topic'):
                dc[a['topic']] = dc.get(a['topic'], 0) + 1
        seen, top = set(), []
        for a in sorted([a for a in v if a.get('kind', 'news') in ('news', 'tech')] or v, key=lambda a: (-digest_score(a, dc), -when(a).timestamp())):
            k = a.get('topic') or a['id']
            if k not in seen:
                seen.add(k)
                top.append(a)
            if len(top) >= 2:
                break
        rows.append(f'<li><a class="md-d" href="/news/daily/{d.isoformat()}/" data-track="click/news/month/day"><b>{d.month}月{d.day}日（{W[d.weekday()]}）</b><span>{len(v)}本 →</span></a>'
                    + ''.join(f'<a class="md-t" href="/news/{e(a["id"])}/">{e(a["title"])}</a>' for a in top) + '</li>')
    return ('<style>.md-list{list-style:none;margin:18px 0 0;padding:0}.md-list li{border-top:1px solid var(--line);padding:12px 0}'
            '.md-d{display:flex;justify-content:space-between;color:var(--ink);text-decoration:none;font-size:15.5px}.md-d span{font-weight:800;color:var(--clay,#a0522d)}'
            '.md-t{display:block;margin-top:6px;font-size:14px;line-height:1.6;color:var(--ink)}</style>'
            '<p class="lead">日ごとに、その日のニュースの数と主な見出しを並べています。日付を押すと、その日のニュースが全部読めます。</p>'
            '<ul class="md-list">' + ''.join(rows) + '</ul>')


def build_news_lists(allarts, flag_of):
    months = {}
    for a in allarts:
        d = when(a).astimezone(JST)
        months.setdefault((d.year, d.month), []).append(a)
    keys = sorted(months, reverse=True)
    def nav(cur=None):
        return '<nav class="mon-nav" aria-label="月ごとの一覧">' + ''.join(
            (f'<b>{y}年{m}月（{len(months[(y, m)])}本）</b>' if (y, m) == cur else
             f'<a href="/news/{y}-{m:02d}/" data-track="click/news/month/{y}-{m:02d}">{y}年{m}月（{len(months[(y, m)])}本）</a>') for y, m in keys) + '</nav>'
    ways = ('<p class="ent-more"><a href="/gp/" data-track="click/news/gp">GPごとに読む</a>'
            '<a href="/teams/" data-track="click/news/teams">チームごとに読む</a></p>')
    sm = []
    for (y, m) in keys:
        arts = months[(y, m)]
        url = f'{SITE}/news/{y}-{m:02d}/'
        body = (f'<nav class="crumbs"><a href="/">トップ</a> › <a href="/news/">ニュース一覧</a> › {y}年{m}月</nav>'
                f'<h1>{y}年{m}月のF1ニュース</h1><p class="lead">この月に紹介した世界のF1ニュース {len(arts)} 本。新しい順。</p>'
                + nav((y, m)) + ways + month_days(arts))
        write(f'news/{y}-{m:02d}/index.html', page(f'{y}年{m}月のF1ニュース一覧｜F1グリッドウォーク',
                                                  f'{y}年{m}月に紹介した世界のF1ニュース{len(arts)}本。各国の記事の見出しを日本語にして、要約と原文へのリンクを付けています。',
                                                  url, body, f'<style>{ENT_CSS}</style>\n', og_type='website'))
        sm.append((url, when(arts[0]).isoformat(timespec='seconds'), None, '0.5'))
    top = allarts[:NEWS_TOP]
    lst = ('<nav class="crumbs"><a href="/">トップ</a> › ニュース一覧</nav><h1>ニュース一覧</h1>'
           f'<p class="lead">これまでに紹介した世界のF1ニュースは {len(allarts)} 本。各国の記事の見出しを日本語にして、短い要約と原文へのリンクを付けています。'
           f'ここには新しい {len(top)} 本を並べています。それより前の記事は、月ごとの一覧からどうぞ。</p>'
           '<form class="nl-sr" action="/search/" method="get" role="search" style="display:flex;gap:8px;margin:12px 0">'
           '<input name="q" type="search" placeholder="過去のニュースを探す（例：ホンダ）" aria-label="過去のニュースを探す" style="flex:1;min-width:0;font:inherit;font-size:16px;padding:9px 12px;border:1px solid var(--line);border-radius:10px;background:var(--paper);color:var(--ink)">'
           '<button type="submit" style="font:inherit;font-weight:700;padding:0 16px;border:0;border-radius:10px;background:var(--ink);color:var(--paper)">探す</button></form>'
           + nav() + ways + (f'<p class="ent-more"><a href="/news/daily/{when(allarts[0]).astimezone(JST).date().isoformat()}/" data-track="click/news/digest">今日のF1ニュースまとめ →</a></p>' if allarts else '')
           + '<h2 style="font-size:18px;margin:26px 0 0">新しい記事</h2>' + _day_list(top, flag_of)
           + '<section><h2>月ごとの一覧</h2>' + nav() + '</section>')
    write('news/index.html', page('ニュース一覧｜F1 Grid Walk（F1グリッドウォーク）', '世界のF1ニュースを日本語の見出しと要約で。これまでに紹介した記事の一覧です。',
                                  SITE + '/news/', lst, f'<style>{ENT_CSS}</style>\n', og_type='website'))
    return sm


PERSON_STOP = {'ジョージ', 'マックス', 'ニコ', 'キミ', 'キー', 'Key', 'ブラウン', 'Brown', 'アレックス', 'ルイス', 'シャルル', 'ランド', 'オスカー',
               'カルロス', 'フェルナンド', 'ランス', 'ピエール', 'エステバン', 'オリバー', 'リアム', 'アイザック', 'ガブリエル', 'アンドレア', 'トト', 'セラ', 'ボノ'}


FAN_CSS = '''.fan-stat{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 4px}.fan-stat div{flex:1 1 140px;border:1px solid var(--line);border-radius:12px;padding:8px 12px;background:var(--surface)}.fan-stat small{display:block;font-size:11px;color:var(--muted);font-weight:700}.fan-stat b{font-size:20px}.fan-list{list-style:none;margin:0;padding:0}.fan-list li{padding:7px 0;border-top:1px solid var(--line);line-height:1.55}.fan-list li:first-child{border-top:0}.fan-list a{font-weight:700;text-decoration:none;color:var(--ink)}.fan-list small{display:block;font-size:11.5px;color:var(--muted)}.fan-list .fk{display:inline-block;font-size:10.5px;font-weight:800;border:1px dashed currentColor;border-radius:4px;padding:0 5px;margin-right:6px;color:#B0532C}.fan-note{font-size:12px !important;line-height:1.6 !important;color:var(--muted);margin:6px 0 0 !important}.fan-sns{display:flex;flex-wrap:wrap;gap:8px}.fan-sns a{border:1px solid var(--line);border-radius:999px;padding:4px 12px;font-size:13px;font-weight:700;text-decoration:none;background:var(--surface)}'''


def driver_fan_block(p):
    """A driver's person page as a fan page: season, recent news, rumours, columns/STORY, fan voices, official accounts."""
    out = '<style>' + FAN_CSS + '</style>'
    se = load('season.json', {}) or {}
    names = set([p['name'], p.get('en', '')] + p.get('aliases', []))
    row = next((d for d in se.get('drivers', []) if d.get('name') in names), None)
    wk = se.get('weekend') or {}
    race = next((x for x in wk.get('sessions', []) if x.get('name') == '決勝'), None)
    cells = []
    if row:
        sa = se.get('standingsAfter') or {}
        cells.append(f'<div><small>ランキング（{e(sa.get("gp", ""))}終了時点）</small><b>{row["pos"]}位</b>・{row["pts"]}点</div>')
    if race:
        try:
            cells.append(f'<div><small>次のレース</small><b style="font-size:16px">{e(wk.get("gp", ""))}</b><br>決勝 {e(jst_text(datetime.fromisoformat(race["start"].replace("Z", "+00:00"))))}（日本時間）</div>')
        except Exception:
            pass
    if cells:
        out += '<div class="rb-h">今季の成績</div><div class="fan-stat">' + ''.join(cells) + '</div>'
    hits = person_news(p, ALLARTS, n=60)
    news = [a for a in hits if a.get('kind', 'news') in ('news', 'tech') and a.get('cat') != '素顔'][:8]
    # private-life pieces (素顔) only when this driver is the subject (named in the headline or the opening of the
    # summary), not a passing mention: Russell congratulating Albon is not Russell gossip (review, 3 Dec 2026).
    # Transfer rumours stay as before: a driver named in the summary is usually part of the seat story.
    subj = [x for x in names if x and len(x) >= 2 and x not in PERSON_STOP]
    gos = [a for a in hits if a.get('kind') == 'rumor' and a.get('cat') != '素顔'
           or a.get('cat') == '素顔' and any(x in a.get('title', '') or x in a.get('summary', '')[:60] for x in subj)][:6]
    def li(a, tag=''):
        d = when(a).astimezone(JST)
        return (f'<li>{tag}<a href="/news/{e(a["id"])}/" data-track="click/person/{e(p["id"])}/fan">{e(a["title"])}</a>'
                f'<small>{e(a["source"])} · {d.month}/{d.day}</small></li>')
    if news:
        out += f'<div class="rb-h">{e(p["name"])}の近況</div><ul class="fan-list">' + ''.join(li(a) for a in news) + '</ul>'
    if gos:
        out += ('<div class="rb-h">うわさ・ゴシップ</div><ul class="fan-list">' + ''.join(li(a, '<span class="fk">' + ('素顔' if a.get('cat') == '素顔' else '噂') + '</span>') for a in gos) + '</ul>'
                '<p class="fan-note">報道で出たうわさで、公式には確認されていない話を含みます。どの媒体の報道かは、それぞれのページに書いています。</p>')
    nm_ok = [nm for nm in _kw_names(list(names)) if nm not in PERSON_STOP and nm not in getattr(person_news, 'shared', set()) and (len(nm) >= 3 or re.search(r'[一-龯]', nm))]
    cols = [x for x in ALL_COLS if any(_kw_hit(nm, x['title'] + ' ' + x.get('txt', '')) for nm in nm_ok)][:8]
    sto = [H for H in hubs_newest() if any(_kw_hit(nm, ' '.join([H.get('title', ''), H.get('dek', ''), (H.get('story') or {}).get('hook', '')])) for nm in nm_ok)][:3]
    if cols or sto:
        out += ('<div class="rb-h">コラム・STORY</div><ul class="fan-list">'
                + ''.join(f'<li><span class="fk" style="color:#1F2420">STORY</span><a href="/topics/{e(H["slug"])}/" data-track="click/person/{e(p["id"])}/story">{e(H["title"])}</a></li>' for H in sto)
                + ''.join(f'<li><span class="fk" style="color:#2F6B66">{e(COL_TAG.get(x["kind"], "コラム"))}</span><a href="{e(x["url"])}" data-track="click/person/{e(p["id"])}/col">{e(x["title"])}</a></li>' for x in cols) + '</ul>')
    vo = []
    for a in ALLARTS:
        if a.get('kind') == 'voice':
            t = ' '.join([a.get('title', ''), a.get('summary', '')] + [v.get('text', '') for v in a.get('voices') or []])
            if any(_kw_hit(nm, t) for nm in nm_ok):
                vo.append(a)
    if vo:
        out += '<div class="rb-h">ファンの声</div><ul class="fan-list">' + ''.join(li(a) for a in vo[:3]) + '</ul>'
    sns = p.get('sns') or []
    if sns:
        out += ('<div class="rb-h">公式アカウント</div><div class="fan-sns">'
                + ''.join(f'<a href="{e(x["url"])}" target="_blank" rel="noopener" data-track="click/person/{e(p["id"])}/sns">{e(x["name"])} ↗</a>' for x in sns)
                + '</div><p class="fan-note">本人の投稿がニュースになったときは、「近況」に要約を載せます。</p>')
    return out


SL_ARTS = {}


def _sl_arts():
    if not SL_ARTS:
        for x in STORYLINES:
            SL_ARTS[x['slug']] = [a for a in ALLARTS if a.get('topic') in x['topics'] and a.get('kind', 'news') not in ('fan', 'voice')]
    return SL_ARTS


def story_main_person(H):
    """The person a STORY is about: a word of the slug in their id (bortoleto-twenty-years → bortoleto), else STORY_SEO_NAMES,
    else the first person named. The slug is the surest sign: a dek also names the people around them."""
    for tok in H['slug'].split('-'):
        hits = [q for q in PEOPLE if len(tok) >= 3 and tok in q['id'].split('-')]
        if len(hits) == 1:
            return hits[0]['id']
    for nm in STORY_SEO_NAMES.get(H['slug'], []):
        q = next((q for q in PEOPLE if nm in (q['name'], q['name'].split('・')[-1])), None)
        if q:
            return q['id']
    tg = story_tags(H)
    return tg['people'][0]['id'] if tg['people'] else None


def rb_follow_box(names, ppl_id=None, track=''):
    """「この話題を追う」 on person and term pages (owner's OK, 20 Nov 2026): the STORYLINE where the name comes up
    in 2+ headlines, and the newest STORY about it (person: STORY whose main people include them; term: named in
    the STORY's title, dek or hook). Nothing when there is nothing."""
    names = [n for n in names if n and len(n) >= 2]
    if not names:
        return ''
    sls = []
    for x in STORYLINES:
        arts = _sl_arts().get(x['slug']) or []
        n = sum(1 for a in arts if any(_kw_hit(nm, a['title']) for nm in names))
        if n >= 2 and len(arts) >= 5:
            sls.append((n, x, len(arts)))
    sls.sort(key=lambda t: -t[0])
    sts = []
    for H in hubs_newest():
        if ppl_id:
            hit = story_main_person(H) == ppl_id
        else:
            S_ = H.get('story') or {}
            hit = any(_kw_hit(nm, ' '.join([H.get('title', ''), S_.get('hook', '')])) for nm in names)  # not the dek: it names the background too
        if hit:
            sts.append(H)
        if len(sts) >= 2:
            break
    if not sls and not sts:
        return ''
    out = '<div class="rb-h">この話題を追う</div><ul class="rb-fl">'
    out += ''.join(f'<li><a href="/storyline/{e(x["slug"])}/" data-track="click/{track}/storyline"><small>STORYLINE · {"決着済み · " if x.get("status") == "resolved" else ""}報道{k}本</small><b>{e(x["name"])}</b></a></li>' for _, x, k in sls[:2])
    out += ''.join(f'<li><a href="/topics/{e(H["slug"])}/" data-track="click/{track}/story"><small>STORY · {e(H.get("checked", "").replace("-", "/"))}</small><b>{e(H["title"])}</b></a></li>' for H in sts)
    return out + ('</ul><style>.rb-fl{list-style:none;margin:6px 0 0;padding:0}.rb-fl li{margin:0 0 8px}.rb-fl a{display:block;border:1px solid var(--line);border-radius:12px;'
                  'padding:10px 13px;background:var(--surface);color:var(--ink);text-decoration:none}.rb-fl small{display:block;font-size:11px;font-weight:800;letter-spacing:.06em;color:var(--muted)}'
                  '.rb-fl b{display:block;font-size:15px;line-height:1.5;margin-top:2px}</style>')


NPC_CSS = ('.npcs{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px;margin:4px 0 18px}'
           '.npc{display:block;padding:10px 12px;border:1px solid var(--line);border-left:4px solid var(--clay);border-radius:12px;background:var(--surface);color:var(--ink);text-decoration:none;min-width:0}'
           '.npc small{display:block;font-size:11px;font-weight:800;color:var(--clay)}.npc b{display:block;font-size:16px;line-height:1.45}'
           '.npc span{display:block;font-size:12.5px;line-height:1.55;color:var(--muted);overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}'
           '.npc em{display:block;font-style:normal;font-weight:800;font-size:13px;margin-top:4px}')


def news_person_cards(kp, n=2):
    """Readers come for people (8 in 10 enter on a person page, Dec 2026): on a news page, a card for the people
    it is about, so the way to their page is right under the summary (owner's choice, 18 Dec 2026)."""
    byid = {p['id']: p for p in PEOPLE}
    out = []
    for x in kp:
        p = byid.get(x['id'][len('person-'):])
        if not p:
            continue
        org_ = re.sub(r'（.*?）', '', p.get('org', '')).strip()
        out.append(f'<a class="npc" href="{rb_url(x["id"])}" data-track="click/news/person-top/{e(p["id"])}"><small>この記事の人</small>'
                   f'<b>{e(p["name"])}</b><span>{e(org_) + " · " if org_ else ""}{e(p.get("role", ""))}</span><em>どんな人？ →</em></a>')
        if len(out) >= n:
            break
    return f'<style>{NPC_CSS}</style><div class="npcs">' + ''.join(out) + '</div>' if out else ''


def rb_news_box(title, arts, track, cards=1):
    """「〜の最新ニュース」 near the top of term and non-driver person pages (owner's OK, 17 Nov 2026):
    the rulebook gets most of the readers, so the way from there to the news is made wide."""
    if not arts:
        return ''
    def li(a, lead=False, card=False):
        d = when(a).astimezone(JST)
        if lead:  # the newest one as a card with its first line, so a reader from search sees a reason to go on (owner's OK, 29 Nov 2026)
            sm = re.sub(r'\s+', ' ', a.get('summary', ''))
            sm = sm if len(sm) <= 70 else sm[:68] + '…'
            return (f'<li class="fan-lead"><a href="/news/{e(a["id"])}/" data-track="click/{track}/lead"><small>最新 · {e(a["source"])} · {d.month}/{d.day}</small>'
                    f'<b>{e(a["title"])}</b>' + (f'<span>{e(sm)}</span>' if sm else '') + '<em>記事を読む →</em></a></li>')
        if card:  # the next ones as smaller cards on person pages, where readers do press the news (owner's choice, 18 Dec 2026)
            return (f'<li class="fan-card"><a href="/news/{e(a["id"])}/" data-track="click/{track}/card"><small>{e(a["source"])} · {d.month}/{d.day}</small>'
                    f'<b>{e(a["title"])}</b></a></li>')
        return (f'<li><a href="/news/{e(a["id"])}/" data-track="click/{track}">{e(a["title"])}</a>'
                f'<small>{e(a["source"])} · {d.month}/{d.day}</small></li>')
    lead_css = ('.fan-list li.fan-lead{border:0;padding:0;margin:0 0 6px}.fan-lead a{display:block;padding:12px 14px;border:2px solid var(--ink);border-radius:14px;color:var(--ink);text-decoration:none}'
                '.fan-lead small{display:block;font-size:11.5px;font-weight:800;color:var(--clay);margin:0 0 2px}.fan-lead b{display:block;font-size:16px;line-height:1.55}'
                '.fan-lead span{display:block;font-size:13.5px;line-height:1.7;color:var(--muted);margin-top:4px}.fan-lead em{display:block;font-style:normal;font-weight:800;font-size:13.5px;margin-top:6px}'
                '.fan-list li.fan-card{border:0;padding:0;margin:0 0 6px}.fan-card a{display:block;padding:9px 12px;border:1px solid var(--line);border-radius:12px;background:var(--surface);color:var(--ink);text-decoration:none}'
                '.fan-card small{display:block;font-size:11.5px;color:var(--muted)}.fan-card b{display:block;font-size:15px;line-height:1.55}')
    return (f'<style>{FAN_CSS}{lead_css}</style><div class="rb-h">{e(title)}</div><ul class="fan-list">' + ''.join(li(a, i == 0, 0 < i < cards) for i, a in enumerate(arts)) + '</ul>'
            f'<p class="fan-note"><a href="/#news" data-track="click/{track}/all">ニュースをもっと見る →</a></p>')


def term_news(t, allarts, n=5):
    """Newest news whose title or lead names this term (term or an alias of 3+ letters)."""
    names = [x for x in _kw_names([t['term']] + t.get('aliases', [])) if len(x) >= 3 and not re.fullmatch(r'[ぁ-ゟー]+', x)]
    top, rest = [], []  # named in the title first, then in the lead
    for a in allarts:
        if a.get('kind', 'news') not in ('news', 'tech'):
            continue
        if any(_kw_hit(nm, a['title']) for nm in names):
            top.append(a)
        elif len(rest) < n and any(_kw_hit(nm, a.get('summary', '')) for nm in names):
            rest.append(a)
        if len(top) >= n:
            break
    return (top + rest)[:n]


def person_news(p, allarts, n=8):
    """Newest news that names this person (full name or a surname alias no one else shares)."""
    if not hasattr(person_news, 'shared'):
        cnt = {}
        for q in PEOPLE:
            for nm in set([q['name'], q.get('en', '')] + q.get('aliases', [])):
                cnt[nm] = cnt.get(nm, 0) + 1
        person_news.shared = {k for k, v in cnt.items() if v > 1}
    names = [nm for nm in _kw_names([p['name'], p.get('en', '')] + p.get('aliases', []))
             if nm not in PERSON_STOP and nm not in person_news.shared and (len(nm) >= 3 or re.search(r'[一-龯]', nm))]
    out = []
    for a in allarts:
        text = a['title'] + ' ' + a.get('summary', '')
        if any(_kw_hit(nm, text) for nm in names):
            out.append(a)
            if len(out) >= n:
                break
    return out


def stamp_home_assets():
    """The top page's styles and script live in assets/home.css and assets/home.js, so a returning reader's browser keeps
    them instead of reading 180KB again (owner's OK, 20 Nov 2026). ?v= changes only when the file does."""
    p = os.path.join(ROOT, 'index.html')
    src = open(p, encoding='utf-8').read()
    out = src
    for f in ('home.css', 'home.js'):
        fp = os.path.join(ROOT, 'assets', f)
        if os.path.exists(fp):
            v = hashlib.md5(open(fp, 'rb').read()).hexdigest()[:8]
            out = re.sub(r'/assets/' + re.escape(f) + r'\?v=[0-9a-z]*', f'/assets/{f}?v={v}', out)
    if out != src:
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(out)


def main():
    stamp_home_assets()
    if os.path.exists(os.path.join(ROOT, 'sitemap.xml')):
        with open(os.path.join(ROOT, 'sitemap.xml'), encoding='utf-8') as fh:
            OLD_LASTMOD.update(re.findall(r'<loc>([^<]+)</loc><lastmod>([^<]+)</lastmod>', fh.read()))
    global FLAGS, LOGO, BASE_CSS_V
    FLAGS, flag_map, LOGO = shared_css()
    BASE_CSS_V = hashlib.md5((CSS + FLAGS).encode('utf-8')).hexdigest()[:8]
    write('assets/base.css', CSS + FLAGS)  # shared styles in one cached file instead of inside every page
    data = load('articles.json', {})
    teams = (load('teams.json', {}) or {}).get('teams', {})
    circuits = (load('circuits.json', {}) or {}).get('circuits', {})
    arch = load('news/archive.json', {'articles': {}, 'topics': {}})
    load_rules()
    load_deeps()
    load_hubs()

    # site times (outside review, owner's OK, 20 Nov 2026): sitePublished is set once, siteModified when the content changes
    for a in arch['articles'].values():
        if not a.get('sitePublished'):
            a['sitePublished'] = src_when(a).isoformat(timespec='seconds')
    fresh = []
    for a in data.get('articles', []):
        if not ID_OK.match(a.get('id', '')) or not a.get('url', '').startswith('http'):
            continue
        old_ = arch['articles'].get(a['id'])
        rec = {k: a[k] for k in KEEP if k in a}
        if old_:
            rec['sitePublished'] = old_['sitePublished']
            if {k: old_[k] for k in KEEP if k in old_} != {k: v for k, v in rec.items() if k in KEEP}:
                rec['siteModified'] = RUN_NOW.isoformat(timespec='seconds')
            elif old_.get('siteModified'):
                rec['siteModified'] = old_['siteModified']
        else:
            fresh.append(rec)
        arch['articles'][a['id']] = rec
    # a batch taken in together: same minute, a second apart, in the outlets' order, so lists keep a sensible order
    fresh.sort(key=src_when)
    for i, rec in enumerate(fresh):
        rec['sitePublished'] = (RUN_NOW - timedelta(seconds=len(fresh) - 1 - i)).isoformat(timespec='seconds')
    for a in arch['articles'].values():
        SITE_PUB[a['id']] = a['sitePublished']
        if a.get('siteModified'):
            SITE_MOD[a['id']] = a['siteModified']
    for slug, t in (data.get('topics') or {}).items():
        arch['topics'][slug] = {'title': t.get('title', ''), 'summary': t.get('summary', '')}

    allarts = sorted((src_canon(a) for a in arch['articles'].values()), key=when, reverse=True)
    # the same original article taken in twice (outside review, owner's OK, 20 Nov 2026): the first one taken in is the
    # page; the later one keeps its page (links to it still work) but points to the first and is left out of every list
    first = {}
    for a in sorted(allarts, key=lambda a: (when(a), a['id'])):
        k_ = norm_src_url(a.get('url'))
        if not k_:
            continue
        if k_ in first:
            DUP_OF[a['id']] = first[k_]
        else:
            first[k_] = a['id']
    allpages = allarts
    allarts = [a for a in allarts if a['id'] not in DUP_OF]
    region_of = {}
    for a in allpages:
        region_of.setdefault(a['source'], a.get('region'))
    flag_of = lambda a: flag_map.get(region_of.get(a['source']) or '', 'xx')
    ARCH_IDS.update({a['id']: a for a in allpages})
    ALLARTS[:] = allarts
    REACT.update(react_topics(allarts))  # 海外メディアの反応 (23 Nov 2026)
    ARCH_TOPICS.update(arch.get('topics') or {})
    plan_gps(allarts, circuits)
    team_pages = {k for k in teams if sum(1 for a in allarts if k in (a.get('teams') or [])) >= GP_MIN}

    by_topic = {}
    for a in allarts:
        if a.get('topic'):
            by_topic.setdefault(a['topic'], []).append(a)

    changed = 0
    for i, a in enumerate(allpages):
        k = kind_of(a)
        url = f'{SITE}/news/{DUP_OF.get(a["id"], a["id"])}/'  # a duplicate's canonical is the first page
        d = when(a)
        lang = LANG.get(a.get('lang'), (a.get('lang') or '').upper())
        desc = re.sub(r'\s+', ' ', a.get('summary', ''))
        desc = desc if len(desc) <= 120 else desc[:118] + '…'
        body = [f'<nav class="crumbs" aria-label="現在地"><a href="/">トップ</a> › <a href="/news/">ニュース一覧</a> › {KIND[k]}</nav>',
                '<article>',
                f'<div class="meta"><span class="kind {k}" title="{e(KIND_TIP[k])}">{KIND[k]}</span>'
                f'<span class="srcbadge" data-c="{flag_of(a)}">{e(a["source"])}</span>'
                f'<span>{e(a.get("region", ""))} · {e(lang)}</span>'
                + (f'<span>掲載：{e(a["source"])}　記事提供：{e(a["provider"])}</span>' if a.get('provider') else '')
                + 
                f'<time datetime="{when(a).isoformat(timespec="seconds")}">{e(jst_text(d))}</time>'
                + (f'<span class="srct">原文：{e(jst_text(src_fixed(a)))}</span>' if src_fixed(a) and abs((src_fixed(a) - d).total_seconds()) >= 1800 else '')
                + '</div>',
                f'<h1>{e(a["title"])}</h1>']
        if a.get('orig') and a['orig'] != a['title']:
            body.append(f'<p class="orig">原題：{e(a["orig"])}</p>')
        if k in ('rumor', 'fan', 'voice'):
            body.append('<p class="warn">' + ('報道で出たうわさで、公式には確認されていない話です。' if k == 'rumor'
                        else ('レースやニュースへのファンの反応をまとめたものです。ファンの意見で、事実として確かめた話ではありません。' if k == 'voice' else 'ファン掲示板の話題をまとめた投稿です。未確認の話を含みます。')) + '</p>')
        sl_ = SL_BY_TOPIC.get(a.get('topic'))
        if sl_ and sl_.get('status_box', True) and a.get('topic') not in sl_.get('status_skip', []) and sl_.get('status') == 'resolved' and sl_.get('conclusion') and sl_.get('decided') \
                and d.astimezone(JST).date().isoformat() < sl_['decided']:
            # what came of it, above a report written before the decision; the report itself is left as it was (owner's OK, 21 Nov 2026)
            body.append(f'<aside class="stup"><small>その後・{int(sl_["decided"][5:7])}月{int(sl_["decided"][8:10])}日に決着</small>'
                        f'<p>{e(sl_["conclusion"])}</p><p class="stup-n">この記事は決着の前の報道です。</p>'
                        f'<a href="/storyline/{sl_["slug"]}/" data-track="click/news/status">STORYLINEで最初から追う →</a></aside>')
        if a.get('new'):
            # 今回新しく分かったこと: what this report adds to the earlier ones on the same topic (outside review, 27 Nov 2026)
            body.append('<aside class="newk"><small>今回新しく分かったこと</small>'
                        + (f'<p><b>前回まで</b>{e(a["before"])}</p><p><b>今回</b>{e(a["new"])}</p>' if a.get('before') else f'<p>{e(a["new"])}</p>')
                        + '</aside>')
        nused = set()
        body.append(f'<p class="summary">{link_terms(e(a.get("summary", "")), nused)}</p>')
        kt, kp = related_entries(a, allarts)
        body.append(news_person_cards(kp))  # who this is about, right under the summary (owner's choice, 18 Dec 2026)
        if a.get('topic') in REACT and a['id'] not in DUP_OF:
            n_, r_ = react_line(a['topic'])
            body.append(f'<p class="ent-more"><a href="/reaction/{a["topic"]}/" data-track="click/news/reaction">この話題を各国はどう報じたか（{n_}媒体・{r_}つの国と地域）→</a></p>')
        gdl = gd_link(a) or gq_link(a)
        if gdl:
            body.append(gdl)
        if a.get('voices'):
            # our own digest of fan reactions, laid out like a forum digest (owner, 3 Nov 2026):
            # numbered posts, side label, big type for the most common view — but every line is our paraphrase, no names
            vs = a['voices']
            MOOD = {'賛': '#2F7A72', '否': '#B0532C', '驚': '#8E2F3B', '笑': '#B8873F', '心配': '#4B5261'}
            rows = []
            qs = [v for v in vs if v.get('quote')]
            rest = [v for v in vs if not v.get('quote')]
            def srcl(v):
                return (f'<a href="{e(v["url"])}" target="_blank" rel="noopener" data-track="click/voice/{e(a["id"])}">{e(v.get("src", "出どころ"))}\u00a0↗</a>' if v.get('url') else e(v.get('src', '')))
            # quotes are the stars, each with our own line of context (owner, 6 Nov 2026)
            for i, v in enumerate(qs, 1):
                col = MOOD.get(v.get('mood', ''), '')
                rows.append(f'<div class="vm-r"><p class="vm-h"><b>{i}</b>：{e(v.get("side", ""))}のファン'
                            + (f'<span class="vm-m" style="color:{col}">{e(v["mood"])}</span>' if v.get('mood') else '')
                            + f'<span class="vm-s">{srcl(v)}</span></p>'
                            + f'<blockquote class="vm-q{" vm-qbig" if v.get("big") else ""}"><p>「{e(v["text"])}」</p>'
                            + (f'<small>原文：{e(v["orig"])}</small>' if v.get('orig') else '') + '</blockquote>'
                            + (f'<p class="vm-c">→ {e(v["comment"])}</p>' if v.get('comment') else '') + '</div>')
            if rest:
                rows.append('<div class="vm-rest"><p class="vm-k" style="margin-top:14px">ほかに多かった声</p><ul>'
                            + ''.join(f'<li>{e(v["text"])} <span class="vm-s2">{srcl(v)}</span></li>' for v in rest) + '</ul></div>')
            body.append('<style>' + VM_CSS + '</style><section class="vm"><p class="vm-k">みんなの反応</p>' + ''.join(rows)
                        + (f'<div class="vm-ed"><b>編集部のひとこと</b><p>{e(a["note"])}</p></div>' if a.get('note') else '') + '</section>')
            body.append('<p class="credit">ファンの声は、F1 Grid Walk がニュースのコメント欄や個人のブログ、ファンの反応を伝える記事を読み、言い換えて短くまとめたものです。書き込みをそのまま載せたり、投稿した人の名前を出したりはしていません。</p>')
        else:
            body.append(f'<a class="cta" href="{e(a["url"])}" target="_blank" rel="noopener" data-track="click/{e(a["id"])}" '
                        f'data-title="{e(a["source"] + " | " + a["title"])}">{e(a["source"])}で元の記事を読む\u00a0↗'
                        + (f' <small>（{e(lang)}）</small>' if a.get('lang') != 'ja' else '') + '</a>')
            body.append(f'<p class="credit">要約は F1 Grid Walk が独自にまとめたものです。記事の著作権は {e(a["source"])} に帰属します。</p>')
        if kt or kp:
            kw = '<aside class="kw" aria-label="この記事のキーワード"><p class="kw-h">この記事のキーワード<small>F1 Grid Walk ルールブックより</small></p>'
            kw += ''.join(f'<a class="kw-t" href="{rb_url(x["id"])}" data-track="click/kw/{e(x["id"])}"><b>{e(x["name"])}</b><small>{e(x["cat"])}</small><span>{e(x["short"])}</span></a>' for x in kt)
            if kp:
                kw += '<p class="kw-ph">登場する人物</p><div class="kw-p">' + ''.join(f'<a href="{rb_url(x["id"])}" data-track="click/kw/{e(x["id"])}">{e(x["name"])}</a>' for x in kp) + '</div>'
            kw += '<a class="kw-all" href="/deep/rules/">ルールブックで用語を引く →</a></aside>'
            body.append(kw)
        hb = hub_for_article(a['id'])
        if hb:
            body.append(hub_box(hb))
        dg = deep_for_article(a)
        if dg:
            body.append(deep_card(dg))
        tags = []
        for tk in a.get('teams') or []:
            if tk in teams:
                tn_ = e(teams[tk].get("en") or teams[tk].get("name"))
                tags.append(f'<a href="/teams/{tk}/" data-track="click/tag/team/{tk}">{tn_}</a>' if tk in team_pages else f'<span>{tn_}</span>')
        gs, gx = gp_link(a)
        c = circuits.get(a.get('circuit') or '')
        if gs:
            tags.append(f'<a href="/gp/{gs}/" data-track="click/tag/gp/{gs}">{e(gx["gp"])}</a>')
        elif c:
            tags.append(f'<span>{e(c.get("gp", ""))}</span>')
        if a.get('cat'):
            tags.append(f'<span>{e(a["cat"])}</span>')
        if tags:
            body.append('<div class="tags">' + ''.join(tags) + '</div>')
        share_text = a['title'] + ' | F1 Grid Walk'
        body.append('<div class="share">共有：'
                    f'<a href="https://x.com/intent/tweet?text={quote(share_text)}&url={quote(url)}" target="_blank" rel="noopener" data-track="share/x">X</a>'
                    f'<a href="https://social-plugins.line.me/lineit/share?url={quote(url)}" target="_blank" rel="noopener" data-track="share/line">LINE</a>'
                    f'<a href="https://b.hatena.ne.jp/add?mode=confirm&url={quote(url)}" target="_blank" rel="noopener" data-track="share/hatena">はてブ</a>'
                    '<button type="button" id="copy" data-track="share/copy">リンクをコピー</button></div>')
        body.append('</article>')
        if a.get('topic') in SL_BY_TOPIC:  # the developing story this news belongs to (20 Nov 2026)
            sl_ = SL_BY_TOPIC[a['topic']]
            body.append(f'<p class="ent-more"><a href="/storyline/{sl_["slug"]}/" data-track="click/news/storyline">STORYLINE｜{e(sl_["name"])}を最初から追う →</a></p>')
        body.append(f'<!--related:/news/{a["id"]}/-->')  # 「次に読む」 on news pages too (owner, 11 Nov 2026)

        others = [x for x in by_topic.get(a.get('topic'), []) if x['id'] != a['id']]
        if others:
            t = arch['topics'].get(a['topic'], {})
            body.append('<section><h2>' + e(t.get('title') or 'この話題を報じたほかの媒体') + '</h2>'
                        + (f'<p class="lead">{e(t["summary"])}</p>' if t.get('summary') else '')
                        + f'<p class="lead">ほかに {len(others)} 本の記事があります。</p>'
                        + '<ul class="list">' + ''.join(item_li(x, flag_of) for x in others[:12]) + '</ul></section>')
        shown = {a['id']} | {x['id'] for x in others[:12]}
        tk = next((t for t in (a.get('teams') or []) if t in teams), None)
        if tk:
            same = [x for x in allarts if tk in (x.get('teams') or []) and x['id'] not in shown][:5]
            if same:
                tn = teams[tk].get('name') or teams[tk].get('en')
                body.append(f'<section><h2>{e(tn)}の記事</h2><ul class="list">'
                            + ''.join(item_li(x, flag_of) for x in same) + '</ul>'
                            + (f'<p><a href="/teams/{tk}/" data-track="click/news/team-all/{tk}">{e(tn)}の記事をすべて見る →</a></p>' if tk in team_pages else '')
                            + '</section>')
                shown |= {x['id'] for x in same}
        latest = [x for x in allarts if x['id'] not in shown and x.get('topic') != a.get('topic')][:6]
        if latest:
            body.append('<section><h2>最新の記事</h2><ul class="list">'
                        + ''.join(item_li(x, flag_of) for x in latest)
                        + '</ul><p><a href="/">トップで全部見る →</a>　<a href="/news/">ニュース一覧 →</a></p></section>')
        og_url = article_og(a, k)
        crumbs_ld = json.dumps({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'F1 Grid Walk', 'item': SITE + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'ニュース一覧', 'item': SITE + '/news/'},
            {'@type': 'ListItem', 'position': 3, 'name': a['title'], 'item': url}]}, ensure_ascii=False)
        crumbs_ld = crumbs_ld.replace('</', '<\\/')
        art_ld = {'@context': 'https://schema.org', '@type': 'NewsArticle', 'headline': a['title'], 'description': desc,
                  'datePublished': when(a).isoformat(timespec='seconds'), 'dateModified': mod_when(a).isoformat(timespec='seconds'), 'inLanguage': 'ja',
                  'image': [og_url or OG_IMAGE], 'mainEntityOfPage': url, 'author': PUBLISHER, 'publisher': PUBLISHER,
                  'isBasedOn': {'@type': 'NewsArticle', 'url': a['url'], 'headline': a.get('orig') or a['title'], **({'datePublished': src_fixed(a).isoformat(timespec='seconds')} if src_fixed(a) else {}),
                                'publisher': {'@type': 'Organization', 'name': a['source']}}}
        if nused:
            body.append(term_assets(nused))
        head = ((f'<style>{DEEP_CSS}</style>\n' if dg else '') + (f'<style>{RULES_CSS}</style>\n' if nused else '') + f'<meta property="article:published_time" content="{when(a).isoformat(timespec="seconds")}">\n'
                f'<script type="application/ld+json">{crumbs_ld}</script>\n' + ld(art_ld))
        if a['id'] in DUP_OF:
            head = '<meta name="robots" content="noindex,follow">\n' + head
            body.insert(0, f'<p class="lead" style="border:1px solid var(--line);border-radius:12px;padding:10px 14px">この記事は同じ原文を2度紹介していました。'
                           f'<a href="/news/{e(DUP_OF[a["id"]])}/">はじめに紹介したページはこちら →</a></p>')
        if write(f'news/{a["id"]}/index.html',
                 page(f'{a["title"]}｜F1グリッドウォーク', desc, url, '\n'.join(body), head, og_image=og_url)):
            changed += 1

    # the list pages: the newest articles on /news/, every month on its own page (14 Oct 2026)
    month_sm = build_news_lists(allarts, flag_of)
    month_sm += build_daily_digest(allarts, flag_of)
    month_sm += build_storylines(arch, allarts)
    storyline_checks(allarts)
    month_sm += build_reactions(arch, flag_of)
    build_search()

    # sitemap
    now = RUN_NOW.astimezone(JST).isoformat(timespec='seconds')
    newest_ = when(allarts[0]).isoformat(timespec='seconds') if allarts else now  # when the content changed, not when we built (20 Nov 2026)
    urls = [(SITE + '/', newest_, 'hourly', '1.0'), (SITE + '/news/', newest_, 'hourly', '0.8')]
    urls += [(f'{SITE}/news/{a["id"]}/', mod_when(a).isoformat(timespec='seconds'), None, '0.6') for a in allarts]
    urls += [u for u in build_lenses(arch, flag_map) if u[1]]
    urls += [u for u in build_deeps(arch, flag_map) if u[1]]
    urls += build_all_columns()
    urls += build_rules()
    urls += build_hubs(arch, flag_of)
    by_term = add_term_reads()
    urls += build_drivers(by_term)
    urls += build_about()
    urls += build_corrections()
    top_people_slot()
    top_rail_slot()
    add_related()
    urls += month_sm
    urls += build_gp_pages(flag_of, circuits)
    urls += build_team_pages(allarts, flag_of, teams)
    build_share_kit()  # owner's copy-and-paste page, not in the sitemap
    top_rules_slot()
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lm, cf, pr in urls:
        sm.append(f'  <url><loc>{e(loc)}</loc><lastmod>{lm}</lastmod>' + (f'<changefreq>{cf}</changefreq>' if cf else '') + f'<priority>{pr}</priority></url>')
    sm.append('</urlset>')
    write('sitemap.xml', '\n'.join(sm) + '\n')
    # the same URLs split in two (owner's OK, 24 Oct 2026): Search Console has shown sitemap.xml as
    # 「取得できませんでした」 for weeks although it is valid; new file names give it a fresh fetch
    head_, tail_ = sm[:2], sm[-1:]
    urls_ = [l for l in sm[2:-1] if '<loc>' in l]
    write('sitemap-pages.xml', '\n'.join(head_ + [l for l in urls_ if '/news/' not in l] + tail_) + '\n')
    # sitemap-news.xml in the Google News form: the last 2 days of news only, with title and publication time
    # (owner's OK, 20 Nov 2026); every article stays in sitemap.xml
    gn = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">']
    for a in [a for a in allarts if when(a) >= RUN_NOW - timedelta(days=2) and a.get('kind', 'news') in ('news', 'tech', 'rumor')][:1000]:
        gn.append(f'  <url><loc>{SITE}/news/{e(a["id"])}/</loc><news:news><news:publication><news:name>F1 Grid Walk</news:name><news:language>ja</news:language></news:publication>'
                  f'<news:publication_date>{when(a).isoformat(timespec="seconds")}</news:publication_date><news:title>{e(a["title"])}</news:title></news:news></url>')
    gn.append('</urlset>')
    write('sitemap-news.xml', '\n'.join(gn) + '\n')
    build_feed(allarts)
    # search-index.json: every news (past ones too) and every STORYLINE for the header search on the top page,
    # read only when someone types (outside review, owner's OK, 20 Nov 2026). Title, outlet and date only.
    si = [{'t': x['name'], 'u': f'/storyline/{x["slug"]}/', 'g': 'STORYLINE', 'k': ' '.join(x['topics'])} for x in STORYLINES]
    for a in allarts:
        if a.get('kind', 'news') in ('fan',):
            continue
        d_ = when(a).astimezone(JST)
        # the teams' Japanese names too, so ハース finds a news whose title only says ベアマン (outside review, 27 Nov 2026)
        tj = ' '.join(TEAMS_ALL[k]['name'] for k in (a.get('teams') or []) if k in TEAMS_ALL and TEAMS_ALL[k].get('name'))
        si.append({'t': a['title'], 'u': f'/news/{a["id"]}/', 'g': a.get('source', ''), 'd': f'{d_.year % 100}/{d_.month}/{d_.day}', 'k': (a.get('topic', '') + ' ' + tj).strip()})
    write('search-index.json', json.dumps(si, ensure_ascii=False, separators=(',', ':')))

    # robots.txt: everything may be crawled; say where the sitemap is
    write('robots.txt', f'User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\nSitemap: {SITE}/sitemap-pages.xml\nSitemap: {SITE}/sitemap-news.xml\n')

    # 404 page (GitHub Pages serves /404.html for any missing path)
    nf = ['<div class="nf"><p class="nf-code">404</p><h1>ページが見つかりませんでした</h1>'
          '<p class="lead">アドレスが間違っているか、ページが移動した可能性があります。</p>'
          '<p class="nf-go"><a class="cta" href="/">トップへ戻る</a><a href="/news/">ニュース一覧 →</a><a href="/lens/">コラム →</a></p></div>']
    if allarts:
        nf.append('<section><h2>最新の記事</h2><ul class="list">' + ''.join(item_li(x, flag_of) for x in allarts[:6]) + '</ul></section>')
    nf_html = page('ページが見つかりません｜F1グリッドウォーク', 'お探しのページは見つかりませんでした。', SITE + '/', '\n'.join(nf),
                   '<meta name="robots" content="noindex">\n<style>.nf{padding:28px 0 8px}.nf-code{font:600 64px/1 Fraunces,serif;color:var(--clay);margin:0 0 6px}'
                   '.nf-go{display:flex;flex-wrap:wrap;gap:12px 18px;align-items:center;margin-top:18px}.nf-go .cta{margin:0}</style>\n', og_type='website')
    write('404.html', nf_html.replace(f'<link rel="canonical" href="{SITE}/">\n', ''))

    prerender_index(data, flag_of, flag_map)

    arch['updatedAt'] = data.get('updatedAt', now)
    write('news/archive.json', json.dumps(arch, ensure_ascii=False, indent=1) + '\n')
    print(f'build: {len(allarts)} article pages ({changed} new or changed), news/index.html, sitemap.xml')


if __name__ == '__main__':
    main()
