import json,collections as C
d=json.load(open('extra_summary.json'))
P=lambda c:' '.join(f"{s}{c[s]*100/max(1,sum(c[x] for x in '春夏秋冬')):.0f}" for s in '春夏秋冬')
G=lambda g:'詩歌' if g in ('詩','短歌・和歌','俳句') else g
print('== 年代')
H=C.defaultdict(C.Counter)
for r in d['era_hits']: H[(r['era'],G(r['genre']))][r['season']]+=r['hits']; H[(r['era'],'全体')][r['season']]+=r['hits']
W=C.Counter()
for r in d['era_works']: W[(r['era'],G(r['genre']))]+=r['works']; W[(r['era'],'全体')]+=r['works']
for e in ['明治','大正','昭和戦前','戦後','不明']:
  for g in ['全体','小説','詩歌','随筆']:
    if sum(H[(e,g)].values())>=300: print(e,g,W[(e,g)],P(H[(e,g)]))
print('== 書き出し/結末')
Q=C.defaultdict(C.Counter)
for r in d['position']: Q[(G(r['genre']),r['part'])][r['season']]+=r['hits']
for g in ['小説','詩歌','随筆']:
  for p in ['書き出し','結末']: print(g,p,P(Q[(g,p)]))
L=C.defaultdict(C.Counter)
for r in d['last_season']: L[G(r['genre'])][r['season']]+=r['works']
for g in ['小説','詩歌']: print('結末の主季節',g,dict(L[g]))
print('== 気分')
M=C.defaultdict(C.Counter); MW=C.Counter()
for r in d['mood_season']:
  for k in (G(r['genre']),'全体'): M[(k,r['mood'])][r['season']]+=r['hits']
for g in ['全体','小説','詩歌']:
  for m in ['孤独・哀しみ','陽気・明るさ','幻想・ふしぎ','不穏・恐れ']: print(g,m,P(M[(g,m)]),sum(M[(g,m)].values()))
print('== 一文')
for r in d['examples'][:400]:
  if r['author'] in ('夏目漱石','芥川竜之介','太宰治','宮沢賢治','北原白秋'): print(r['author'],r['season'],r['word'],r['sentence'][:40],'|',r['title'][:12])
