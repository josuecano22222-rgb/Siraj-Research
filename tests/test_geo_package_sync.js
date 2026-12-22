// The browser side of the offline map package (public/js/siraj-geo.js).
//   node tests/test_geo_package_sync.js
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');

const source = fs.readFileSync('siraj_research/public/js/siraj-geo.js', 'utf8');
const pkg = (version) => ({ etag: `IQ:${version}`, version, polygons: [[0, 'IQ']], places: [] });

/** Run the client with a cached package and one server answer. */
function start({ cached = null, answer }) {
  const loaded = [], asked = [];
  const store = { current: cached && { etag: cached.etag, payload: cached } };
  const request = result => {
    const r = { result };
    setTimeout(() => r.onsuccess && r.onsuccess(), 0);
    return r;
  };
  const transaction = () => {
    const tx = { objectStore: () => ({
      get: key => request(store[key]),
      put: (value, key) => { store[key] = value; setTimeout(() => tx.oncomplete && tx.oncomplete(), 0); return request(); },
    }) };
    return tx;
  };
  const window = { addEventListener() {} };
  vm.runInNewContext(source, {
    window, navigator: { onLine: true }, setTimeout, clearTimeout, encodeURIComponent, Promise, Date,
    console: { warn() {}, info() {} },
    indexedDB: { open: () => request({ transaction, objectStoreNames: { contains: () => true } }) },
    Worker: class { postMessage(message) { if (message.type === 'load') loaded.push(message.package.version); } },
    fetch: async (url) => { asked.push(url); return answer(url); },
  });
  return { window, loaded, asked, store };
}
const json = body => ({ ok: true, status: 200, json: async () => body });
const wait = ms => new Promise(done => setTimeout(done, ms));

(async () => {
  // A first visit downloads, keeps and loads the package. The address needs a login.
  let site = start({ answer: () => json(pkg(1)) });
  assert.equal((await site.window.SirajGeo.ready()).version, 1);
  assert.deepEqual(site.asked, ['/api/method/siraj_research.api.geo_package.current']);
  assert.equal(site.store.current.etag, 'IQ:1');

  // A client that is up to date sends its version and keeps its copy.
  site = start({ cached: pkg(1), answer: () => ({ ok: false, status: 304 }) });
  await site.window.SirajGeo.ready();
  assert.match(site.asked[0], /[?]version=IQ%3A1$/);
  assert.deepEqual(site.loaded, [1]);

  // A slow download holds nobody up: the old copy works until the new one is there.
  site = start({ cached: pkg(1), answer: () => wait(1700).then(() => json(pkg(2))) });
  const began = Date.now();
  assert.equal((await site.window.SirajGeo.ready()).version, 1);
  assert.ok(Date.now() - began < 1650);
  await wait(400);
  assert.deepEqual(site.loaded, [1, 2]);
  assert.equal(site.store.current.etag, 'IQ:2');

  // An empty package (Frappe wraps plain results) or an error does not replace a good one.
  for (const answer of [() => json({ message: { etag: 'none:0', polygons: [], places: [] } }), () => ({ ok: false, status: 500 })]) {
    site = start({ cached: pkg(1), answer });
    assert.equal((await site.window.SirajGeo.ready()).version, 1);
    assert.equal(site.store.current.etag, 'IQ:1');
  }
  console.log('Offline map package: download, reuse, slow network and failures passed.');
  process.exit(0);
})().catch(error => { console.error(error); process.exit(1); });
