import json, sys, collections
p = r'%USERPROFILE%\AppData\Roaming\mdl\instances\ysm-trace-1201\bcdebug-output\bcdebug-method-stats.json'
s = json.load(open(p, encoding='utf-8'))

print('=== internal/expression subpackages')
sub = collections.Counter(); subc = collections.Counter()
for x in s:
    c = x['className']
    if '/internal/expression/' in c:
        k = c.split('/internal/expression/')[1].rsplit('/', 1)[0] if '/' in c.split('/internal/expression/')[1] else '(root)'
        sub[k] += 1; subc[k] += x.get('entryCount', 0)
for k in sorted(sub, key=lambda k: -subc[k])[:20]:
    print(f'{sub[k]:4d} classes {subc[k]:12d} calls  {k}')

print('=== semaweave classes with calls')
sw = [x for x in s if '/semaweave/' in x['className']]
print('semaweave methods:', len(sw), 'calls:', sum(x.get('entryCount', 0) for x in sw), 'classes:', len(set(x['className'] for x in sw)))
for x in sorted(sw, key=lambda x: -x.get('entryCount', 0))[:50]:
    cn = x['className'].split('/semaweave/')[-1]
    print(f"{x.get('entryCount',0):8d} {cn}.{x['methodName']}{x.get('descriptor','')[:110]}")

print('=== semaweave classes no calls:', len(set(x['className'] for x in sw)) , 'with calls:', len(set(x['className'] for x in sw if x.get('entryCount',0)>0)))

print('=== generated classes')
gen = [x for x in s if '/generated/' in x['className']]
print('generated methods', len(gen), 'calls', sum(x.get('entryCount',0) for x in gen), 'classes', len(set(x['className'] for x in gen)))
for x in sorted(gen, key=lambda x: -x.get('entryCount',0))[:30]:
    cn = x['className'].split('/semaweave/')[-1]
    print(f"{x.get('entryCount',0):8d} {cn}.{x['methodName']}{x.get('descriptor','')[:110]}")

print('=== AOT / interpreter driver classes')
for x in sorted([y for y in s if ('/expression/aot/' in y['className'] or '/expression/host/' in y['className'] or '/expression/inventory/' in y['className'] or '/expression/frontend/' in y['className'])], key=lambda x: -x.get('entryCount',0))[:45]:
    cn = x['className'].replace('com/elfmcys/ysm/', '')
    print(f"{x.get('entryCount',0):8d} {cn}.{x['methodName']}{x.get('descriptor','')[:100]}")