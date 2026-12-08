const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const path = require('node:path')
const test = require('node:test')
const ts = require('typescript')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')

function load(file, overrides = {}) {
  const code = ts.transpileModule(readFileSync(path.resolve(__dirname, `../src/prelayout/${file}`), 'utf8'), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  }).outputText
  const module = { exports: {} }
  new Function('require', 'module', 'exports', code)(name => overrides[name] ?? require(name), module, module.exports)
  return module.exports
}
function layered(overrides = {}) {
  return load('layered-preview.ts', {
    ...overrides,
    react: overrides.react || { ...React, useRef: value => ({ current: value }), useLayoutEffect() {} },
    './preview-cache': { retainPreviews: () => () => {}, ...overrides['./preview-cache'] },
  })
}
const api = load('api.ts')
const page = { id: 'p1', name: '1.jpg', sha256: 'source-v1', clean: 'detections/d1/output/inpainted/1.npz', width: 780, height: 1080 }
const planning = layered({ './api': api, './preview-cache': {} })

test('layer URLs preserve source/overlay identities and bounded native-space regions', () => {
  assert.equal(api.layerUrl('pid', page, 'original'), '/api/prelayout/projects/pid/pages/p1/layers/original?v=source-v1')
  const url = new URL(api.layerUrl('pid', page, 'overlay', { edge: 768, region: { x: 123, y: 234, width: 345, height: 456 } }), 'http://local')
  assert.equal(url.pathname, '/api/prelayout/projects/pid/pages/p1/layers/overlay')
  assert.equal(url.searchParams.get('v'), page.clean)
  assert.deepEqual(['edge', 'x', 'y', 'w', 'h'].map(k => url.searchParams.get(k)), ['768', '123', '234', '345', '456'])
  assert(!url.pathname.endsWith('/preview'))
})

test('normal pages reuse native layers while huge pages keep bounded base and visible tiles', () => {
  assert.deepEqual(planning.baseLayerOptions(page, 1536), {})
  assert.deepEqual(planning.baseLayerOptions(page, 768, false), { edge: 768 })
  assert.deepEqual(planning.baseLayerOptions({ width: 2000, height: 4000 }, 1536), {})
  assert.deepEqual(planning.baseLayerOptions({ width: 2001, height: 4000 }, 1536), { edge: 1536 })
  assert.deepEqual(planning.layerTiles(page, 4, { x: 0, y: 0, width: 500, height: 700 }, true, 2), [])
  const large = { width: 6000, height: 9000 }
  assert.deepEqual(planning.baseLayerOptions(large, 1536), { edge: 1536 })
  assert.deepEqual(planning.layerTiles(large, .1, { x: 0, y: 0, width: 1000, height: 1000 }, true, 1), [])
  assert.deepEqual(planning.layerTiles(large, 2, null, true, 1), [])
  const visible = { x: 5900, y: 8800, width: 100, height: 200 }
  const tiles = planning.layerTiles(large, 2, visible, true, 1)
  assert(tiles.length > 0 && tiles.length < 10)
  for (const tile of tiles) {
    assert.equal(tile.options.edge, 768)
    assert(tile.x >= 0 && tile.y >= 0)
    assert(tile.x + tile.width <= large.width && tile.y + tile.height <= large.height)
    assert.deepEqual(tile.options.region, { x: tile.x, y: tile.y, width: tile.width, height: tile.height })
  }
})

function hookLayers(clean, response) {
  const calls = []
  const hooks = layered( { './api': api, './preview-cache': { usePreview(key) {
    calls.push(key)
    return response(key, calls.length)
  } } })
  return { value: hooks.useLayeredPreview('pid', page, clean, {}), calls }
}
const image = { naturalWidth: 780, naturalHeight: 1080 }
const ready = key => ({ key, image, url: `blob:${key}`, error: '' })

test('a clean scene becomes ready only after both current-generation layers decode', () => {
  assert.equal(hookLayers(true, ready).value.ready, true)
  const old = hookLayers(true, (key, index) => index === 2 ? { ...ready(key), key: 'old-overlay' } : ready(key))
  assert.equal(old.value.ready, false)
  const mismatched = hookLayers(true, (key, index) => index === 2 ? { ...ready(key), image: { naturalWidth: 10, naturalHeight: 10 } } : ready(key))
  assert.equal(mismatched.value.ready, false)
  assert.match(mismatched.value.error, /尺寸/)
  const failed = hookLayers(true, (key, index) => index === 2 ? { url: '', error: 'overlay failed' } : ready(key))
  assert.equal(failed.value.ready, false)
  assert.equal(failed.value.error, 'overlay failed')
  const original = hookLayers(false, ready)
  assert.equal(original.value.ready, true)
  assert.equal(original.value.hasOverlay, false)
  assert.equal(original.calls[0], original.calls[1], 'original-only view shares one cache entry and never requests overlay')
})

function markup(layers, fallback) {
  const { LayeredImage } = load('LayeredImage.tsx', { './layered-preview': { useLayeredPreview: () => layers } })
  return renderToStaticMarkup(React.createElement(LayeredImage, { project: 'pid', page, clean: true, fallback }))
}
test('layer rendering blocks incomplete scenes, exposes retry failures, and marks both ready images', () => {
  const layers = { ready: true, hasOverlay: true, source: { url: 'blob:source' }, overlay: { url: 'blob:overlay' } }
  const html = markup(layers)
  assert.equal((html.match(/<img /g) || []).length, 2)
  assert.equal((html.match(/data-preview-ready="true"/g) || []).length, 2)
  assert.match(html, /data-layer="original"/)
  assert.match(html, /data-layer="overlay"/)
  assert.match(html, /data-background-kind="clean"/)
  const pending = markup({ ...layers, ready: false })
  assert.match(pending, /data-layer-pending/)
  assert(!pending.includes('<img'), 'no original-only scene can masquerade as a clean view')
  const error = markup({ ...layers, ready: false, error: 'overlay failed' })
  assert.match(error, /overlay failed/)
  assert.match(error, /重試圖片/)
  assert(!error.includes('data-background-kind="clean"'))
})

test('preloaded source and repair stay visible together until the detailed pair is ready', () => {
  const preview = { ready: true, hasOverlay: true, source: { url: 'blob:preview-source' }, overlay: { url: 'blob:preview-overlay' } }
  const detailed = { ready: false, hasOverlay: true, source: { url: 'blob:detailed-source' }, overlay: { url: 'blob:detailed-overlay' } }
  const loading = markup(detailed, preview)
  assert.match(loading, /blob:preview-source/)
  assert.match(loading, /blob:preview-overlay/)
  assert.doesNotMatch(loading, /blob:detailed-source/)
  assert.doesNotMatch(markup(detailed, { ...preview, ready: false }), /<img /)
  const upgraded = markup({ ...detailed, ready: true }, preview)
  assert.match(upgraded, /blob:detailed-overlay/)
  assert.doesNotMatch(upgraded, /blob:preview-/)
})

function hookHarness() {
  const slots = []
  let cursor = 0, changed = false, pending = []
  const effect = (callback, dependencies) => {
    const index = cursor++, previous = slots[index]
    if (previous && dependencies && dependencies.every((value, i) => Object.is(value, previous.dependencies?.[i]))) return
    pending.push(() => { previous?.cleanup?.(); slots[index] = { dependencies, cleanup: callback() } })
  }
  return {
    react: { ...React,
      useRef(value) { const index = cursor++; return slots[index] ||= { current: value } },
      useState(initial) {
        const index = cursor++
        slots[index] ||= { value: typeof initial === 'function' ? initial() : initial }
        return [slots[index].value, next => {
          const value = typeof next === 'function' ? next(slots[index].value) : next
          if (!Object.is(value, slots[index].value)) { slots[index].value = value; changed = true }
        }]
      },
      useLayoutEffect: effect, useEffect: effect,
    },
    render(callback) {
      let value, attempts = 0
      do {
        assert(++attempts < 20, 'layout updates must settle before paint')
        cursor = 0; changed = false
        value = callback()
        const effects = pending; pending = []
        for (const run of effects) run()
      } while (changed)
      return value
    },
    unmount() { for (const slot of slots) slot?.cleanup?.(); slots.length = 0; pending = [] },
  }
}

test('resolution upgrades and retries retain one leased scene until both replacement layers are ready', () => {
  const harness = hookHarness(), leases = [], releases = []
  let response = key => ready(key)
  const hooks = layered({ react: harness.react, './api': api, './preview-cache': {
    usePreview(key) { return response(key) },
    retainPreviews(keys) { leases.push(keys); return () => releases.push(keys) },
  } })
  const render = (options, retry = 0, record = page, sources) => harness.render(() => hooks.useLayeredPreview('pid', record, true, options, false, retry, sources))
  const low = render({ edge: 768 })
  assert(low.ready)
  render({ edge: 768 })
  assert.equal(leases.length, 1, 'rerenders must not churn the scene lease')
  response = key => key.includes('/overlay?') ? { url: '', error: '' } : ready(key)
  const upgrading = render({ edge: 1536 })
  assert(upgrading.ready && upgrading.pending)
  assert.equal(upgrading.source.url, low.source.url)
  assert.equal(upgrading.overlay.url, low.overlay.url)
  assert.equal(releases.length, 0, 'the old source must remain leased while only its replacement source has decoded')
  response = key => ready(key)
  const high = render({ edge: 1536 })
  assert(high.ready && !high.pending)
  assert.notEqual(high.source.url, low.source.url)
  assert.notEqual(high.overlay.url, low.overlay.url)
  assert.equal(releases.length, 1)
  response = () => ({ url: '', error: 'retry failed' })
  const retry = render({ edge: 1536 }, 1)
  assert(retry.ready && retry.pending)
  assert.equal(retry.source.url, high.source.url)
  assert.equal(retry.overlay.url, high.overlay.url)
  assert.equal(retry.error, 'retry failed')
  for (const record of [{ ...page, id: 'another-page' }, { ...page, sha256: 'source-v2' }, { ...page, clean: 'repair-v2' }]) {
    response = key => ready(key)
    render({ edge: 1536 })
    response = () => ({ url: '', error: '' })
    assert.equal(render({ edge: 1536 }, 0, record).ready, false, 'another page or revision cannot reuse a completed scene')
    assert.equal(render({ edge: 1536 }).ready, false, 'returning to an unloaded page cannot revive an unleased scene')
  }
  response = key => ready(key)
  render({ edge: 1536 })
  response = () => ({ url: '', error: '' })
  assert.equal(render({ edge: 1536, region: { x: 1, y: 1, width: 10, height: 10 } }).ready, false)
  const local = { original: 'blob:local-source', overlay: 'blob:local-repair' }
  for (const sources of [{ ...local, original: 'blob:local-source-v2' }, { ...local, overlay: 'blob:local-repair-v2' }]) {
    response = key => ready(key)
    render({ edge: 768 }, 0, page, local)
    response = () => ({ url: '', error: '' })
    assert.equal(render({ edge: 768 }, 0, page, sources).ready, false)
  }
  harness.unmount()
  assert.equal(leases.length, releases.length)
})

test('decoded cache pairs paint on remount and stale failures clear when the requested key changes', async () => {
  const globals = { fetch: global.fetch, Image: global.Image, location: global.location }
  let fetched = 0, resolveNext
  global.location = { search: '' }
  global.Image = class { naturalWidth = 768; naturalHeight = 1024; decode() { return Promise.resolve() } }
  global.fetch = async key => {
    fetched++
    if (key === 'fail') throw new Error('fetch failed')
    if (key === 'pending') await new Promise(resolve => { resolveNext = resolve })
    return { ok: true, blob: async () => new Blob(['preview']) }
  }
  const first = hookHarness(), second = hookHarness()
  const cache = load('preview-cache.ts', { react: first.react, './local-preview': {} })
  const flush = () => new Promise(resolve => setImmediate(resolve))
  try {
    first.render(() => [cache.usePreview('source'), cache.usePreview('overlay')])
    await flush()
    const primed = first.render(() => [cache.usePreview('source'), cache.usePreview('overlay')])
    assert(primed.every(value => value.image && value.url))
    const release = cache.retainPreviews(['source', 'overlay'])
    first.unmount()
    assert.equal(cache.cacheStats().active, 2)
    const remounted = first.render(() => [cache.usePreview('source'), cache.usePreview('overlay')])
    assert(remounted.every(value => value.image && value.url), 'layout effects must publish decoded cache entries before the remount paints')
    assert.equal(fetched, 2)
    first.unmount(); release()
    assert.equal(cache.cacheStats().active, 0)
    assert(cache.cacheStats().decodedBytes <= cache.cacheStats().budget)

    const failedCache = load('preview-cache.ts', { react: second.react, './local-preview': {} })
    second.render(() => failedCache.usePreview('fail'))
    await flush()
    assert.match(second.render(() => failedCache.usePreview('fail')).error, /fetch failed/)
    const pending = second.render(() => failedCache.usePreview('pending'))
    assert.equal(pending.error, '', 'a previous image failure cannot terminate the next request or retry')
    resolveNext(); await flush()
    assert(second.render(() => failedCache.usePreview('pending')).image)
  } finally {
    first.unmount(); second.unmount()
    for (const [key, value] of Object.entries(globals)) {
      if (value === undefined) delete global[key]
      else global[key] = value
    }
  }
})

class Canvas {
  constructor() { this.width = 0; this.height = 0; this.data = new Uint8ClampedArray(); this.context = new Context(this) }
  getContext() { return this.context }
  allocate() { if (this.data.length !== this.width * this.height * 4) this.data = new Uint8ClampedArray(this.width * this.height * 4) }
}
class Context {
  constructor(canvas) { this.canvas = canvas; this.globalCompositeOperation = 'source-over' }
  drawImage(source) {
    this.canvas.allocate()
    const pixels = source.data
    for (let p = 0; p < pixels.length; p += 4) {
      const a = pixels[p + 3] / 255, b = this.canvas.data[p + 3] / 255, out = a + b * (1 - a)
      for (let c = 0; c < 3; c++) this.canvas.data[p + c] = out ? Math.round((pixels[p + c] * a + this.canvas.data[p + c] * b * (1 - a)) / out) : 0
      this.canvas.data[p + 3] = Math.round(out * 255)
    }
  }
  getImageData() { return { data: this.canvas.data.slice() } }
  putImageData(image) { this.canvas.data = image.data.slice() }
  fillRect() {
    const color = this.fillStyle.replace('#', '')
    for (let p = 0; p < this.canvas.data.length; p += 4) for (let c = 0; c < 3; c++) this.canvas.data[p + c] = parseInt(color.slice(c * 2, c * 2 + 2), 16)
  }
}

test('difference highlights actual alpha-composited changes, not overlay coverage', () => {
  const before = { naturalWidth: 4, naturalHeight: 1, data: new Uint8ClampedArray([100,100,100,255, 100,100,100,255, 100,100,100,255, 100,100,100,255]) }
  const patch = { naturalWidth: 4, naturalHeight: 1, data: new Uint8ClampedArray([0,0,0,0, 100,100,100,255, 0,0,0,128, 101,100,100,255]) }
  const effects = [], target = new Canvas(); let refs = 0
  const fakeReact = { ...React, memo: value => value, useRef(value) { return { current: refs++ === 0 ? target : value } }, useState(value) { return [value, () => {}] }, useEffect(effect) { effects.push(effect) } }
  const difference = load('difference-mask.ts')
  const { DifferenceOverlay } = load('DifferenceOverlay.tsx', {
    react: fakeReact,
    './difference-mask': difference,
    './layered-preview': { baseLayerOptions: () => ({}), useLayeredPreview: () => ({ ready: true, key: 'same-generation', source: { image: before }, overlay: { image: patch } }) },
  })
  const previousDocument = global.document, previousImageData = global.ImageData
  global.document = { createElement: () => new Canvas() }
  global.ImageData = class { constructor(w, h) { this.data = new Uint8ClampedArray(w * h * 4) } }
  try {
    DifferenceOverlay({ project: 'pid', page, edge: 768, interacting: false, color: '#12ab34', opacity: .5 })
    for (const effect of effects) effect()
    assert.deepEqual([target.data[3], target.data[7], target.data[15]], [0, 0, 0])
    assert(target.data[11] > 0, 'a half-transparent black repair changes the source and must highlight')
    assert.deepEqual([...target.data.slice(8, 11)], [0x12, 0xab, 0x34])
  } finally { global.document = previousDocument; global.ImageData = previousImageData }
})

test('local review reuses native layers and requests bounded native-coordinate crops for huge pages', () => {
  const cases = []
  const { LayoutReview } = load('LayoutReview.tsx', {
    antd: { Modal: ({ children }) => React.createElement('div', null, children) },
    './LayeredImage': { LayeredImage: props => { cases.push(props); return React.createElement('span') } },
    './layered-preview': planning,
    './layout-review': { textStyle: () => ({}) },
    './layout-review.css': {},
    './DisplayText': { DisplayText: ({ text }) => text },
  })
  for (const dimensions of [{ width: 780, height: 1080 }, { width: 6000, height: 9000 }]) {
    cases.length = 0
    const record = { ...page, ...dimensions, items: [{ _id: 'text', text: 'test', x: .5, y: .5 }] }
    renderToStaticMarkup(React.createElement(LayoutReview, { project: 'pid', before: record, after: record,
      regions: [[100, 200, 400, 500]], view: 'detail', includeOriginal: true, clean: true, onClose() {} }))
    assert.equal(cases.length, 3)
    assert.deepEqual(cases.map(value => value.clean), [false, true, true])
    for (const value of cases) {
      if (dimensions.width === 780) {
        assert.deepEqual(value.options, {})
        assert.equal(value.style.left, -100)
        assert.equal(value.style.top, -200)
        assert.equal(value.style.width, 780)
      } else {
        assert.deepEqual(value.options, { edge: 3072, region: { x: 100, y: 200, width: 300, height: 300 } })
        assert.equal(value.style.left, 0)
        assert.equal(value.style.top, 0)
        assert.equal(value.style.width, 300)
      }
    }
  }
})

test('offline layer sources use only selected local files for clean and original views', () => {
  const calls = []
  const hooks = layered( {
    './api': { layerUrl() { assert.fail('Offline images must not request server assets') } },
    './preview-cache': { usePreview(key, frozen, local) { calls.push(local); return ready(key) } },
  })
  const sources = { original: 'blob:offline-original', overlay: 'blob:offline-uploaded-clean' }
  const clean = hooks.useLayeredPreview('offline', page, true, {}, false, 0, sources)
  assert.deepEqual(calls.map(value => value.url), [sources.original, sources.overlay]); assert.equal(clean.ready, true)
  calls.length = 0
  const original = hooks.useLayeredPreview('offline', page, false, {}, false, 0, sources)
  assert.deepEqual(calls.map(value => value.url), [sources.original, sources.original]); assert.equal(original.hasOverlay, false)
})


test('large offline layers have bounded local previews and native-coordinate detail crops', () => {
  const calls = []
  const hooks = layered( {
    './api': { layerUrl() { assert.fail('Offline images must not request server assets') } },
    './preview-cache': { usePreview(key, frozen, local) { calls.push({ key, local }); return ready(key) } },
  })
  const large = { ...page, width: 8000, height: 16000 }
  const sources = { original: 'blob:large-original', overlay: 'blob:large-repair' }
  hooks.useLayeredPreview('offline', large, true, planning.baseLayerOptions(large, 1536), false, 0, sources)
  assert.equal(calls[0].local.edge, 1536)
  assert.equal(calls[0].local.width, 8000)
  const originalKey = calls[0].key
  calls.length = 0
  const tile = planning.layerTiles(large, 1, { x: 1000, y: 2000, width: 1000, height: 1000 }, true, 1)[0]
  hooks.useLayeredPreview('offline', large, true, tile.options, false, 0, sources)
  assert.deepEqual(calls[0].local.region, tile.options.region)
  assert.notEqual(calls[0].key, originalKey, 'Crops cannot collide with a base preview in the cache')
  assert.equal(calls[0].local.edge, 768)
})
