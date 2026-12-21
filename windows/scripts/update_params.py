import json, sys
p = r'%USERPROFILE%\AppData\Roaming\mdl\instances\ysm-trace-1201\instance.json'
j = json.load(open(p, encoding='utf-8'))
for a in j.get('javaagents', []):
    if a.get('name', '').startswith('bcdebug'):
        a['params'] = 'hookProfile=auto,mappingsAuto=true,logFile=true,exportIntervalSec=60,enableHttp=true,httpToken=<token>,classFilters=com.elfmcys.ysm.'
        print('new params:', a['params'])
json.dump(j, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)