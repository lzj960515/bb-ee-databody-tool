const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function startup() {
  const nodes = new Map();
  const documentEvents = {}, windowEvents = {};
  function element() {
    return {style: {}, children: [], textContent: '', setAttribute() {},
      appendChild(child) {this.children.push(child);}};
  }
  for (const id of ['workspace', 'diagnostic-button']) nodes.set(id, element());
  const timers = new Map();
  let nextTimer = 1;
  const window = {
    Promise,
    addEventListener(name, callback) {windowEvents[name] = callback;},
    getComputedStyle() {return {getPropertyValue() {return '#f3f5f9';}};},
  };
  const document = {
    body: null, documentElement: {},
    getElementById(id) {return nodes.get(id);},
    createElement: element,
    querySelectorAll() {return [];},
    addEventListener(name, callback) {documentEvents[name] = callback;},
  };
  const context = {window, document, Promise, Error, navigator: {userAgent: 'test browser'},
    setTimeout(callback, ms) {const id = nextTimer++; timers.set(id, {callback, ms}); return id;},
    clearTimeout(id) {timers.delete(id);},
  };
  vm.runInNewContext(fs.readFileSync('frontend/startup.js', 'utf8'), context);
  return {api: window.DataBodyStartup, window, document, windowEvents, nodes, timers,
    domReady() {document.body = element(); documentEvents.DOMContentLoaded();}};
}

test('业务脚本或样式在 body 之前载入失败，DOM 就绪后仍显示原因和恢复入口', async () => {
  const app = startup();
  app.windowEvents.error({target: {src: 'file:///frontend/app.js'}});
  app.domReady();
  const section = app.nodes.get('workspace').children[0];
  assert.equal(section.children[0].textContent, '工具未能完成载入');
  assert.match(section.children[1].textContent, /资源加载失败：app.js/);
  assert.match(section.children[2].textContent, /浏览器兼容模式/);
  assert.equal(app.timers.size, 0);
});

test('本地桥一直不就绪时结束等待并显示诊断入口', () => {
  const app = startup();
  app.domReady();
  const timer = [...app.timers.values()].find(timer => timer.ms === 20000);
  timer.callback();
  const section = app.nodes.get('workspace').children[0];
  assert.match(section.children[1].textContent, /等待超过 20 秒/);
  assert.equal(section.children[3].textContent, '查看并复制诊断信息');
});

test('页面成功和样式就绪后才确认启动，并清除启动等待', async () => {
  const app = startup();
  app.window.pywebview = {api: {frontend_ready: async () => ({ok: true})}};
  app.domReady();
  await app.api.ready();
  assert.equal(app.timers.size, 0);
  app.window.getComputedStyle = () => ({getPropertyValue: () => ''});
  assert.throws(() => app.api.ready(), /页面样式未能载入/);
});

test('检查请求不返回时按期限失败，迟到的响应不能改为成功', async () => {
  const app = startup();
  let finish;
  const waiting = app.api.withTimeout(new Promise(resolve => {finish = resolve;}), 30000, '检查更新超时');
  [...app.timers.values()][0].callback();
  await assert.rejects(waiting, /检查更新超时/);
  finish('late success');
  await assert.rejects(waiting, /检查更新超时/);
});
