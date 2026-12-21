import json, sys, collections, os
p = sys.argv[1] if len(sys.argv) > 1 else r'%USERPROFILE%\AppData\Roaming\mdl\instances\ysm-trace-1201\bcdebug-output\bcdebug-method-stats.json'
s = json.load(open(p, encoding='utf-8'))
print('total methods', len(s))
tot = sum(x.get('entryCount', 0) for x in s)
print('total entryCount', tot)
cls = collections.Counter()
for x in s:
    cls[x['className']] += x.get('entryCount', 0)
print('distinct classes', len(cls))
pk = collections.Counter()
for c, n in cls.items():
    parts = c.split('/')
    pk['/'.join(parts[:5])] += 1
print('--- packages (class count)')
for k, v in pk.most_common(30):
    print(f'{v:5d} {k}')
print('--- top 40 methods by entryCount')
for x in sorted(s, key=lambda x: -x.get('entryCount', 0))[:40]:
    print(f"{x.get('entryCount',0):10d} {x.get('avgNanos',0):8.0f}ns {x['className'].split('/')[-1]}.{x['methodName']}{x.get('descriptor','')[:90]}")
print('--- semaweave classes (entryCount>0), top 60')
sw = [x for x in s if '.semaweave.' in x['className']]
print('semaweave methods:', len(sw), 'calls:', sum(x.get('entryCount', 0) for x in sw))
for x in sorted(sw, key=lambda x: -x.get('entryCount', 0))[:60]:
    cn = x['className'].split('internal.expression.')[-1]
    print(f"{x.get('entryCount',0):10d} {x.get('avgNanos',0):8.0f}ns {cn}.{x['methodName']}{x.get('descriptor','')[:80]}")