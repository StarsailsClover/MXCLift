import json, collections
base = r'%USERPROFILE%\AppData\Roaming\mdl\instances\ysm-trace-1201\bcdebug-output'
a = json.load(open(base + r'\stats-startup-menu.json', encoding='utf-8'))
b = json.load(open(base + r'\stats-ingame.json', encoding='utf-8'))
ka = {(x['className'], x['methodName'], x.get('descriptor', '')): x.get('entryCount', 0) for x in a}
kb = {(x['className'], x['methodName'], x.get('descriptor', '')): x.get('entryCount', 0) for x in b}
print('startup methods', len(ka), 'ingame methods', len(kb))
ta, tb = sum(ka.values()), sum(kb.values())
print('startup total', ta, 'ingame total', tb, 'delta', tb - ta)
d = []
for k, v in kb.items():
    dv = v - ka.get(k, 0)
    if dv > 0: d.append((k, dv, v))
print('methods with delta>0:', len(d), 'delta sum', sum(x[1] for x in d))

pk = collections.Counter(); pkn = collections.Counter()
for (c, m, ds), dv, v in d:
    p = '/'.join(c.split('/')[:6])
    pk[p] += dv; pkn[p] += 1
print('=== delta by package')
for k, v in pk.most_common(25): print(f'{v:12d} {pkn[k]:5d} methods {k}')

print('=== top 60 delta methods')
for (c, m, ds), dv, v in sorted(d, key=lambda x: -x[1])[:60]:
    print(f'{dv:10d} -> {v:10d}  {c.replace("com/elfmcys/ysm/", "")}.{m}{ds[:80]}')

print('=== semaweave delta (all)')
sw = [x for x in d if '/semaweave/' in x[0][0]]
print('semaweave delta methods', len(sw), 'calls', sum(x[1] for x in sw))
for (c, m, ds), dv, v in sorted(sw, key=lambda x: -x[1])[:50]:
    cn = c.split('/semaweave/')[-1]
    print(f'{dv:10d} -> {v:10d}  {cn}.{m}{ds[:100]}')

print('=== generated classes delta')
gen = [x for x in d if '/generated/' in x[0][0]]
print('generated delta methods', len(gen), 'calls', sum(x[1] for x in gen), 'classes', len(set(x[0][0] for x in gen)))
agg = collections.Counter()
for (c, m, ds), dv, v in gen: agg[c.split('/')[-2]] += dv
for k, v in agg.most_common(30): print(f'{v:10d} {k}')

print('=== client/animation + aot delta top 40')
for (c, m, ds), dv, v in sorted([x for x in d if '/client/animation/' in x[0][0] or '/expression/aot/' in x[0][0] or '/expression/interpreter' in x[0][0]], key=lambda x: -x[1])[:40]:
    print(f'{dv:10d} -> {v:10d}  {c.replace("com/elfmcys/ysm/", "")}.{m}{ds[:90]}')