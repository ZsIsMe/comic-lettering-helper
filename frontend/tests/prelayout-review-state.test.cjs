const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const path = require('node:path')
const test = require('node:test')
const ts = require('typescript')
const { webcrypto } = require('node:crypto')

function deferred() {
  let resolve
  const promise = new Promise(done => { resolve = done })
  return { promise, resolve }
}
function harness(fetch, withHost = false, measure = async () => ({ risks: [], rects: {} }), cryptoProvider = { randomUUID: () => 'operation-1' }) {
  const cache = new Map(), timers = new Map()
  let nextTimer = 0, clock = 0, host, options
  const environment = {
    indexedDB: { open: () => ({}) }, crypto: cryptoProvider, performance: { now: () => 0 }, fetch,
    setTimeout: (callback, delay) => { const id = ++nextTimer; if (withHost && delay === 25) queueMicrotask(callback); else timers.set(id, { callback, delay }); return id },
    clearTimeout: id => timers.delete(id),
    window: { location: { hash: '#/prelayout' }, innerWidth: 1084, innerHeight: 867 },
    requestAnimationFrame: callback => queueMicrotask(callback),
    Date: { now: () => clock += 250 },
    document: { activeElement: null, querySelector: () => options.previewClosed ? null : {
      dataset: { open: 'true' }, scrollWidth: 100, clientWidth: 100, scrollHeight: 100, clientHeight: 100,
      getBoundingClientRect: () => ({ left: 0, top: 0, right: 100, bottom: 100 }),
      querySelector: () => null,
      querySelectorAll: selector => selector === '[data-group-label]' ? [{ dataset: { scale: '1' } }] : selector === '.pl-review-panel' ? Array(4).fill({}) :
        [{ complete: true, naturalWidth: 100, dataset: { previewReady: 'true' }, decode: async () => {} }],
    }, querySelectorAll: selector => selector.includes('.pl-page') ? [{
      dataset: { page: options.current }, getBoundingClientRect: () => ({ x: 0, y: 0, width: 100, height: 100 }),
      querySelector: selector => selector === '[data-layer-pending]' && options.layerPending ? {} : null,
      querySelectorAll: () => [{ complete: true, naturalWidth: 100, dataset: { previewReady: 'true' }, decode: async () => {} }],
    }] : [] },
  }
  function load(file) {
    if (cache.has(file)) return cache.get(file).exports
    const module = { exports: {} }; cache.set(file, module)
    const code = ts.transpileModule(readFileSync(file, 'utf8'), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS } }).outputText
    new Function('require', 'module', 'exports', ...Object.keys(environment), code)(name => {
      assert(name.startsWith('./'))
      return load(path.resolve(path.dirname(file), `${name}.ts`))
    }, module, module.exports, ...Object.values(environment))
    return module.exports
  }
  const { EditorState } = load(path.resolve(__dirname, '../src/prelayout/editor-state.ts'))
  const controller = new EditorState('review-test')
  const item = { _id: 'text-a', text: '甲乙', x: .5, y: .5, 'font-size': 32, orientation: 'vertical', rotation: 0, color: '#000', 'stroke-color': '#fff', 'stroke-weight': 0 }
  const state = { data: { id: 'page-a', width: 100, height: 100, revision: 3, reviewed_revision: 3, sha256: 'sha', clean: null, items: [item], measure: [] },
    undo: [], redo: [], dirty: false, version: 0, error: '', saving: false, conflict: false }
  controller.pages.set('page-a', state)
  if (withHost) {
    const next = structuredClone(state); next.data.id = 'page-b'; controller.pages.set('page-b', next)
    options = { controller, current: 'page-a', project: { id: controller.project, pages: [state.data, next.data] }, range: [1, 2],
      busy: false, fontReady: true, interacting: { current: false }, compare: false, difference: false, showText: true,
      differenceColor: '#ffff00', differenceOpacity: .5, zoom: 1, focus: false, clean: false,
      refreshProject: async () => {}, go: id => { options.current = id } }
    const code = ts.transpileModule(readFileSync(path.resolve(__dirname, '../src/prelayout/usePrelayoutAgent.tsx'), 'utf8'), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText
    const module = { exports: {} }
    new Function('require', 'module', 'exports', ...Object.keys(environment), code)(name => {
      if (name === 'react') return { useEffect: fn => fn(), useLayoutEffect: fn => fn(), useRef: current => ({ current }), useState: initial => [initial, () => {}] }
      if (name === 'react/jsx-runtime') return { jsx: () => null }
      if (name === './webmcp') return { ...load(path.resolve(__dirname, '../src/prelayout/webmcp.ts')), registerPrelayoutTools: value => { host = value; return () => {} } }
      if (name === './layout-review') return { measurePage: measure, candidateRegion: () => [0, 0, 100, 100] }
      if (name === './LayoutReview') return { LayoutReview: () => null }
      return load(path.resolve(__dirname, '../src/prelayout', `${name}.ts`))
    }, module, module.exports, ...Object.values(environment))
    module.exports.usePrelayoutAgent(options)
  }
  return { controller, state, timers, host, options, ...load(path.resolve(__dirname, '../src/prelayout/types.ts')) }
}
const response = data => ({ ok: true, json: async () => data })

test('LAN HTTP saves and navigation work without randomUUID and retry the same generated operation ID', async () => {
  const sent = []
  let fail = true
  const { controller, state, host, uid } = harness(async (_url, options) => {
    const payload = JSON.parse(options.body)
    sent.push(payload)
    if (fail) throw new TypeError('connection lost')
    return response({ ...state.data, revision: payload.expected_revision + 1, items: payload.items })
  }, true, undefined, { getRandomValues: values => webcrypto.getRandomValues(values) })
  try {
    assert.match(uid(), /^t_[0-9a-f]{32}$/)
    const before = await host.inspect()
    assert.equal((await host.inspect()).token, before.token)
    controller.edit('page-a', [{ ...state.data.items[0], text: '區網修改' }])
    assert.equal(await controller.flush(), false)
    assert.equal(state.dirty, true)
    fail = false
    assert.equal(await controller.flush(), true)
    const uuidV4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
    assert.match(sent[0].operation_id, uuidV4)
    assert.equal(sent[1].operation_id, sent[0].operation_id)
    assert.equal(state.data.items[0].text, '區網修改')
    controller.edit('page-a', [{ ...state.data.items[0], text: '第二次修改' }])
    assert.equal(await controller.flush(), true)
    assert.match(sent[2].operation_id, uuidV4)
    assert.notEqual(sent[2].operation_id, sent[0].operation_id)
    const inspected = await host.inspect()
    assert.equal((await host.navigate({ token: inspected.token, page_id: 'page-b' })).page_id, 'page-b')
  } finally { controller.dispose() }
})

test('line-break tool reads the current draft without changing editor, preview, undo, completion or saves', async () => {
  const { controller, state, timers, host } = harness(() => assert.fail('Read must not fetch'), true)
  state.data.line_break_suggestions = { 'text-a': { original_text: '甲乙', source_line_count: 2, candidates: [{ line_count: 2, text: '甲\n乙' }] } }
  const before = structuredClone(state), inspected = await host.inspect()
  const result = await host.getLineBreakOptions({ token: inspected.token, item_ids: ['text-a'] })
  assert.equal(result.token, inspected.token); assert.equal(result.project_id, 'review-test'); assert.equal(result.page_id, 'page-a')
  assert.deepEqual(result.items[0].options, [{ label: '匯入原文', text: '甲乙', is_current: true }, { label: '2列版', text: '甲\n乙', is_current: false }])
  assert.deepEqual(state, before); assert.equal(timers.size, 0)
  assert.equal((await host.inspect()).token, inspected.token)
  assert.deepEqual(controller.saveStatus.pending_saves, [])
  controller.dispose()
})

test('line-break tool rejects stale pages and active text drafts rather than finishing edits', async () => {
  const { controller, state, host, options } = harness(() => assert.fail('Read must not fetch'), true)
  const token = (await host.inspect()).token
  options.current = 'page-b'
  await assert.rejects(host.getLineBreakOptions({ token, item_ids: ['text-a'] }), /頁面已變更/)
  options.current = 'page-a'
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  await assert.rejects(host.getLineBreakOptions({ token, item_ids: ['text-a'] }), /頁面已變更/)
  const current = (await host.inspect()).token, before = structuredClone(state)
  controller.beginTextDraft('page-a', () => assert.fail('Read must not finish draft'))
  await assert.rejects(host.getLineBreakOptions({ token: current, item_ids: ['text-a'] }), /完成目前的編輯/)
  assert.deepEqual(state, before)
  controller.dispose()
})

test('batch candidate preview leaves editor data, completion, undo, saves, and token intact', async () => {
  const { controller, state, host } = harness(() => assert.fail('Preview must not write'), true)
  const before = structuredClone(state)
  const inspected = await host.inspect()
  const result = await host.previewCandidates({ token: inspected.token, groups: [{ label: '字級與角度', candidates: [
    { label: 'A', patches: [{ item_id: 'text-a', set: { 'font-size': 30 } }] },
    { label: 'B', patches: [{ item_id: 'text-a', set: { rotation: 12 } }] },
  ] }] })
  assert.equal(result.rendered, true)
  assert.equal(result.preview_status, 'ready')
  assert.equal(result.fits_viewport, true)
  assert.equal(result.panel_count, 4)
  assert.equal(result.token, inspected.token)
  assert.equal(result.reviewed, true)
  assert.deepEqual(result.groups[0].candidates.map(candidate => candidate.label), ['A', 'B'])
  assert.deepEqual(state, before)
  assert.equal((await host.inspect()).token, inspected.token)
  assert.deepEqual(controller.saveStatus.pending_saves, [])
  controller.dispose()
})

test('candidate preview rejects a draft changed while its variants are measured', async () => {
  let harnessResult, measurements = 0
  const measure = async () => {
    if (++measurements === 3) harnessResult.controller.edit('page-a', [{ ...harnessResult.state.data.items[0], x: .6 }])
    return { risks: [], rects: {} }
  }
  harnessResult = harness(() => assert.fail('Preview must not write'), true, measure)
  const { controller, state, host } = harnessResult
  const inspected = await host.inspect()
  await assert.rejects(host.previewCandidates({ token: inspected.token, groups: [{ label: '角度', candidates: [
    { label: 'A', patches: [{ item_id: 'text-a', set: { rotation: 12 } }] },
  ] }] }), /頁面已變更/)
  assert.equal(state.data.items[0].rotation, 0)
  assert.equal(state.data.items[0].x, .6)
  assert.equal(state.undo.length, 1)
  controller.dispose()
})

test('an edit invalidates page completion immediately', () => {
  const { controller, state } = harness(() => assert.fail('Edit should not fetch immediately'))
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  assert.equal(state.data.reviewed_revision, undefined)
  assert.equal(state.dirty, true)
  controller.dispose()
})

test('markReviewed records the current saved revision', async () => {
  const calls = []
  const { controller, state } = harness(async (url, options) => {
    calls.push({ url, body: JSON.parse(options.body) })
    return response({ ...state.data, reviewed_revision: 3 })
  })
  await controller.markReviewed('page-a', true)
  assert.equal(state.data.reviewed_revision, 3)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].body.expected_revision, 3)
  assert.equal(calls[0].body.reviewed, true)
  controller.dispose()
})

test('a concurrent edit never receives an older review response marker', async () => {
  const pending = deferred()
  const { controller, state } = harness(() => pending.promise)
  const marking = controller.markReviewed('page-a', true)
  await Promise.resolve()
  controller.edit('page-a', [{ ...state.data.items[0], text: '甲\n乙' }])
  pending.resolve(response({ ...state.data, reviewed_revision: 3 }))
  await assert.rejects(marking, /保存期間文字已有修改/)
  assert.equal(state.data.reviewed_revision, undefined)
  assert.equal(state.dirty, true)
  assert.equal(state.data.items[0].text, '甲\n乙')
  controller.dispose()
})

test('a concurrent edit during autosave retains the newer local draft', async () => {
  const pending = deferred()
  const { controller, state } = harness(() => pending.promise)
  controller.edit('page-a', [{ ...state.data.items[0], text: '甲\n乙' }])
  const saving = controller.save('page-a')
  controller.edit('page-a', [{ ...state.data.items[0], text: '甲乙' }])
  pending.resolve(response({ ...state.data, revision: 4, items: [{ ...state.data.items[0], text: '甲\n乙' }] }))
  assert.equal(await saving, true)
  assert.equal(state.data.revision, 4)
  assert.equal(state.data.items[0].text, '甲乙')
  assert.equal(state.dirty, true)
  assert.equal(state.data.reviewed_revision, undefined)
  controller.dispose()
})

const settle = async () => { for (let i = 0; i < 30; i++) await Promise.resolve() }
const addSecondPage = (controller, state) => {
  const next = structuredClone(state); next.data.id = 'page-b'; controller.pages.set('page-b', next); return next
}

test('background save registers pending immediately and flush waits for both PATCH and review', async () => {
  const patch = deferred(), review = deferred(), calls = []
  const { controller, state } = harness((url, options) => { calls.push([url, JSON.parse(options.body)]); return url.endsWith('/text') ? patch.promise : review.promise })
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  const task = controller.startSave('page-a', true)
  assert.equal(task.status, 'pending')
  assert.equal(controller.saveStatus.pending_saves[0].page_id, 'page-a')
  assert.equal(controller.dirty, true)
  let flushed = false
  const flushing = controller.flush().then(value => { flushed = true; return value })
  await settle()
  assert.equal(flushed, false)
  patch.resolve(response({ ...state.data, revision: 4 }))
  await settle()
  assert.equal(state.dirty, false)
  assert.equal(controller.dirty, true, 'completion marker remains unsaved')
  assert.equal(flushed, false)
  assert.equal(calls[1][1].expected_revision, 4)
  review.resolve(response({ ...state.data, reviewed_revision: 4 }))
  assert.equal(await flushing, true)
  assert.equal(task.status, 'saved')
  assert.equal(controller.dirty, false)
  controller.dispose()
})

test('flush also joins another page task registered while the first PATCH is pending', async () => {
  const a = deferred(), b = deferred(), review = deferred()
  const { controller, state } = harness(url => url.includes('page-a') ? a.promise : url.endsWith('/text') ? b.promise : review.promise)
  const next = addSecondPage(controller, state)
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  controller.startSave('page-a')
  let done = false
  const flushing = controller.flush().then(value => { done = true; return value })
  await settle()
  controller.edit('page-b', [{ ...next.data.items[0], x: .7 }])
  controller.startSave('page-b', true)
  a.resolve(response({ ...state.data, revision: 4 }))
  await settle(); assert.equal(done, false)
  b.resolve(response({ ...next.data, revision: 4 }))
  await settle(); assert.equal(done, false)
  review.resolve(response({ ...next.data, reviewed_revision: 4 }))
  assert.equal(await flushing, true)
  assert.equal(controller.dirty, false)
  controller.dispose()
})

test('transport failure retains draft and operation ID, and an explicit flush retries it', async () => {
  let attempts = 0
  const calls = []
  const { controller, state } = harness(async (url, options) => {
    calls.push(JSON.parse(options.body))
    if (!attempts++) throw new Error('network unavailable')
    return response({ ...state.data, revision: 4 })
  })
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  const task = controller.startSave('page-a')
  assert.equal(await task.promise, false)
  assert.equal(task.status, 'failed')
  assert.equal(state.dirty, true)
  assert.equal(controller.dirty, true)
  assert.match(controller.saveStatus.save_failures[0].error, /network unavailable/)
  assert.equal(await controller.flush(), true)
  assert.equal(calls[1].operation_id, calls[0].operation_id)
  assert.equal(calls[1].expected_revision, calls[0].expected_revision)
  assert.equal(controller.dirty, false)
  controller.dispose()
})

test('failed completion stays globally dirty even after text is saved and retries on flush', async () => {
  let reviews = 0
  const { controller, state } = harness(async () => {
    if (!reviews++) throw new Error('review disconnected')
    return response({ ...state.data, reviewed_revision: 3 })
  })
  assert.equal(await controller.startSave('page-a', true).promise, false)
  assert.equal(state.dirty, false)
  assert.equal(controller.dirty, true)
  assert.match(state.error, /review disconnected/)
  assert.equal(await controller.flush(), true)
  assert.equal(controller.saveStatus.status, 'saved')
  assert.equal(state.data.reviewed_revision, 3)
  controller.dispose()
})

test('omitting reviewed on a same-version retry preserves the failed completion intent', async () => {
  let attempts = 0
  const { controller, state } = harness(async () => {
    if (!attempts++) throw new Error('review disconnected')
    return response({ ...state.data, reviewed_revision: 3 })
  })
  assert.equal(await controller.startSave('page-a', true).promise, false)
  const retry = controller.startSave('page-a')
  assert.equal(retry.reviewed, true)
  assert.equal(await retry.promise, true)
  assert.equal(state.error, '')
  assert.equal(state.data.reviewed_revision, 3)
  assert.equal(controller.saveStatus.status, 'saved')
  controller.dispose()
})

test('409 blocks retry until explicit conflict resolution, then a fresh reviewed save can succeed', async () => {
  let calls = 0, resolved = false
  const { controller, state } = harness(async (url, options) => {
    calls++
    if (!resolved) return { ok: false, status: 409, json: async () => ({ detail: 'revision conflict' }) }
    if (!options) return response({ ...state.data, revision: 5 })
    const body = JSON.parse(options.body)
    assert.equal(body.expected_revision, url.endsWith('/review') ? 6 : 5)
    return response({ ...state.data, revision: 6, ...(url.endsWith('/review') ? { reviewed_revision: 6 } : {}) })
  })
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  assert.equal(await controller.startSave('page-a', true).promise, false)
  assert.equal(state.conflict, true)
  assert.equal(state.pending.operation_id, 'operation-1')
  assert.equal(state.dirty, true)
  assert.equal(await controller.flush(), false)
  assert.equal(calls, 1)
  assert.equal(controller.saveStatus.save_failures.length, 1)
  resolved = true
  await controller.resolve('page-a', true)
  assert.equal(state.data.items[0].x, .6)
  assert.equal(state.conflict, false)
  assert.equal(await controller.startSave('page-a', true).promise, true)
  assert.equal(state.data.reviewed_revision, 6)
  assert.equal(controller.dirty, false)
  controller.dispose()
})

test('an edit during a background PATCH cannot mark the new draft reviewed, even on retry', async () => {
  const patch = deferred(), calls = []
  const { controller, state } = harness((url) => { calls.push(url); return patch.promise })
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  const task = controller.startSave('page-a', true)
  await settle()
  controller.edit('page-a', [{ ...state.data.items[0], x: .7 }])
  patch.resolve(response({ ...state.data, revision: 4, items: [{ ...state.data.items[0], x: .6 }] }))
  assert.equal(await task.promise, false)
  assert.equal(calls.length, 1)
  assert.equal(state.data.items[0].x, .7)
  assert.equal(state.data.reviewed_revision, undefined)
  assert.equal(await controller.flush(), false)
  assert.equal(calls.length, 1, 'stale review is never retried against the new version')
  assert.equal(controller.saveStatus.save_failures.length, 1)
  assert.throws(() => controller.startSave('page-a'), /明確指定 reviewed/)
  controller.dispose()
})

test('WebMCP nonblocking save navigates while PATCH is unresolved and inspect reports cross-page failure', async () => {
  const patch = deferred()
  const { controller, state, host, options } = harness(() => patch.promise, true)
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  const token = (await host.inspect()).token
  const result = await host.save({ token, reviewed: true, wait: false, next_page_id: 'page-b' })
  assert.equal(options.current, 'page-b')
  assert.equal(result.page_id, 'page-b')
  assert.equal(result.status, 'pending')
  assert.equal(result.saved_page_status, 'pending')
  assert.equal(result.pending_saves[0].page_id, 'page-a')
  patch.resolve({ ok: false, status: 409, json: async () => ({ detail: 'remote changed' }) })
  await settle()
  const failed = await host.inspect()
  assert.equal(failed.status, 'failed')
  assert.equal(failed.save_failures[0].page_id, 'page-a')
  await assert.rejects(host.patch({ token: failed.token, patches: [] }), /保存錯誤或衝突/)
  controller.dispose()
})

test('WebMCP default save waits for PATCH and review, and background completion preserves current token', async () => {
  const patch = deferred(), review = deferred()
  const { controller, state, host } = harness(url => url.endsWith('/text') ? patch.promise : review.promise, true)
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  const initial = await host.inspect()
  let returned = false
  const saving = host.save({ token: initial.token, reviewed: true }).then(value => { returned = true; return value })
  await settle(); assert.equal(returned, false)
  patch.resolve(response({ ...state.data, revision: 4 }))
  await settle(); assert.equal(returned, false)
  review.resolve(response({ ...state.data, reviewed_revision: 4 }))
  const saved = await saving
  assert.equal(saved.status, 'saved')
  assert.equal(saved.token, initial.token)
  assert.equal(saved.reviewed, true)
  controller.dispose()
})

test('WebMCP rejects ambiguous or out-of-range next navigation and requires waiting on final page', async () => {
  const { controller, host, options } = harness(() => assert.fail('invalid calls must not write'), true)
  let token = (await host.inspect()).token
  await assert.rejects(host.save({ token, wait: false, advance: true }), /明確的 next_page_id/)
  await assert.rejects(host.save({ token, advance: true, next_page_id: 'page-b' }), /不可與 next_page_id/)
  await assert.rejects(host.save({ token, wait: false, next_page_id: 'missing' }), /不存在或不在校對範圍/)
  options.current = 'page-b'
  token = (await host.inspect()).token
  await assert.rejects(host.save({ token, wait: false }), /最後一頁必須等待/)
  controller.dispose()
})


test('inspect uses a coherent current snapshot when background PATCH finishes during measurement', async () => {
  const patch = deferred(), measuring = deferred()
  const { controller, state, host } = harness(() => patch.promise, true, () => measuring.promise)
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  const saving = controller.startSave('page-a')
  const inspecting = host.inspect()
  await settle()
  patch.resolve(response({ ...state.data, revision: 4 }))
  assert.equal(await saving.promise, true)
  measuring.resolve({ risks: [], rects: {} })
  const inspected = await inspecting
  assert.equal(inspected.revision, 4)
  assert.equal(inspected.dirty, false)
  assert.equal(inspected.saving, false)
  assert.equal(inspected.status, 'saved')
  controller.dispose()
})

test('inspect uses the new completion marker when background review finishes during measurement', async () => {
  const review = deferred(), measuring = deferred()
  const { controller, state, host } = harness(() => review.promise, true, () => measuring.promise)
  delete state.data.reviewed_revision
  const saving = controller.startSave('page-a', true)
  await settle()
  const inspecting = host.inspect()
  await settle()
  review.resolve(response({ ...state.data, reviewed_revision: 3 }))
  assert.equal(await saving.promise, true)
  measuring.resolve({ risks: [], rects: {} })
  const inspected = await inspecting
  assert.equal(inspected.reviewed, true)
  assert.equal(inspected.saving, false)
  assert.equal(inspected.status, 'saved')
  assert.equal(inspected.pages[0].reviewed, true)
  controller.dispose()
})

test('a snapshot-only save reports newer dirty edits as pending instead of saved', async () => {
  const patch = deferred(), measuring = deferred()
  let measurements = 0
  const { controller, state, host } = harness(() => patch.promise, true, () => ++measurements === 1 ? Promise.resolve({ risks: [], rects: {} }) : measuring.promise)
  controller.edit('page-a', [{ ...state.data.items[0], x: .6 }])
  const token = (await host.inspect()).token
  const saving = host.save({ token, wait: false, next_page_id: 'page-b' })
  await settle()
  controller.edit('page-a', [{ ...state.data.items[0], x: .7 }])
  patch.resolve(response({ ...state.data, revision: 4, items: [{ ...state.data.items[0], x: .6 }] }))
  await settle()
  measuring.resolve({ risks: [], rects: {} })
  const result = await saving
  assert.equal(result.saved_page_version, 1)
  assert.equal(result.saved_page_dirty, true)
  assert.equal(result.saved_page_status, 'pending')
  assert.equal(result.status, 'pending')
  controller.dispose()
})

test('WebMCP readiness waits for the complete layer pair rather than an already decoded original alone', async () => {
  const { controller, host, options } = harness(() => assert.fail('Clean navigation should not save'), true)
  options.layerPending = true
  const firstToken = (await host.inspect()).token
  const pending = await host.navigate({ token: firstToken, page_id: 'page-b' })
  assert.equal(pending.rendered, false)
  options.layerPending = false
  const nextToken = (await host.inspect()).token
  const ready = await host.navigate({ token: nextToken, page_id: 'page-a' })
  assert.equal(ready.rendered, true)
  controller.dispose()
})
