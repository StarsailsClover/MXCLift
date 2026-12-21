// Minimal CDP evaluator for Blockbench: node cdp.mjs <expr-file|-> [--shot out.png] [--port 9222]
import fs from 'node:fs';

const args = process.argv.slice(2);
let exprFile = args[0];
let shot = null, port = 9222;
for (let i = 1; i < args.length; i++) {
  if (args[i] === '--shot') shot = args[++i];
  if (args[i] === '--port') port = args[++i];
}
const expression = fs.readFileSync(exprFile, 'utf8');

const targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
const page = targets.find(t => t.type === 'page');
if (!page) { console.error('no page target'); process.exit(1); }
const ws = new WebSocket(page.webSocketDebuggerUrl);
let id = 0;
const pending = new Map();
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
};
await new Promise(r => ws.onopen = r);
function send(method, params = {}) {
  return new Promise((res) => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
}
const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true, replMode: false });
if (r.result?.exceptionDetails) {
  console.log('EXCEPTION:', JSON.stringify(r.result.exceptionDetails.exception?.description || r.result.exceptionDetails, null, 1).slice(0, 2000));
} else {
  const v = r.result?.result?.value;
  console.log(typeof v === 'string' ? v : JSON.stringify(v, null, 1));
}
if (shot) {
  const s = await send('Page.captureScreenshot', { format: 'png' });
  if (s.result?.data) { fs.writeFileSync(shot, Buffer.from(s.result.data, 'base64')); console.log('shot saved', shot); }
  else console.log('screenshot failed', JSON.stringify(s).slice(0, 300));
}
ws.close();