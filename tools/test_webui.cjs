const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const zlib = require('node:zlib');

const root = path.resolve(__dirname, '..');
function source(name) {
  return fs.readFileSync(path.join(root, 'web', name), 'utf8');
}
function unpack(name) {
  const header = fs.readFileSync(path.join(root, 'src', name + '_page_gz.h'), 'utf8');
  const bytes = [...header.matchAll(/0x([0-9a-f]{2})/g)].map(m => parseInt(m[1], 16));
  return zlib.gunzipSync(Buffer.from(bytes)).toString('utf8');
}

for (const [name, code] of [['source', source('app.js')], ['gzip', unpack('app')]]) {
  test(name + ': debug unlock and toast behavior', () => {
    const nodes = {}, timers = new Map();
    let next = 1, click;
    nodes.appTitle = {addEventListener(event, fn) {
      assert.equal(event, 'click');
      click = fn;
    }};
    const document = {
      cookie: '',
      getElementById: id => nodes[id] || null,
      createElement: () => ({style: {}}),
      body: {appendChild: node => { nodes[node.id] = node; }}
    };
    const context = vm.createContext({
      document, navigator: {language: 'de'},
      window: {matchMedia: () => ({matches: true})},
      setTimeout(fn, ms) {
        const id = next++;
        timers.set(id, {fn, ms});
        return id;
      },
      clearTimeout: id => timers.delete(id)
    });
    vm.runInContext(code, context);
    let unlocked = false, calls = 0;
    context.bindDebugUnlock(() => unlocked, () => { unlocked = true; calls++; });
    for (let i = 0; i < 7; i++) click();
    assert.equal(calls, 0);
    assert.equal(timers.size, 1);
    assert.equal([...timers.values()][0].ms, 1500);
    [...timers.values()][0].fn();
    timers.clear();
    for (let i = 0; i < 7; i++) click();
    assert.equal(calls, 0);
    click();
    assert.equal(calls, 1);
    assert.equal(timers.size, 0);
    for (let i = 0; i < 8; i++) click();
    assert.equal(calls, 1);

    for (const id of ['heatToast', 'ledToast']) {
      timers.clear();
      context.debugToast(id, 'Griffheizung ä');
      const toast = nodes[id];
      assert.equal(toast.textContent, 'Griffheizung ä');
      assert.equal(toast.style.opacity, '1');
      context.debugToast(id, 'Updated');
      assert.equal(nodes[id], toast);
      assert.equal(timers.size, 1);
      assert.equal([...timers.values()][0].ms, 3000);
      [...timers.values()][0].fn();
      assert.equal(toast.style.opacity, '0');
    }
    delete nodes.appTitle;
    context.bindDebugUnlock(() => false, () => assert.fail('missing title'));
  });
}

for (const name of ['index', 'heat', 'leds']) {
  test(name + ': gzip retains HTML, inline handlers and valid JavaScript', () => {
    const raw = source(name + '.html'), packed = unpack(name);
    const markup = text => text.replace(/<(script|style)>[\s\S]*?<\/\1>/gi, '<$1></$1>');
    assert.equal(markup(raw), markup(packed));
    const scripts = [...packed.matchAll(/<script>([\s\S]*?)<\/script>/g)];
    assert.ok(scripts.length);
    for (const script of scripts) new vm.Script(script[1]);
    assert.equal((packed.match(/bindDebugUnlock\(/g) || []).length, 1);
  });
}
