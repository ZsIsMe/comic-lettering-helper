const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const path = require('node:path')
const test = require('node:test')
const ts = require('typescript')
const result = { exports: {} }
const code = ts.transpileModule(readFileSync(path.resolve(__dirname, '../src/prelayout/koharu.ts'), 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText
new Function('module', 'exports', code)(result, result.exports)
const { koharuPlan } = result.exports
const groups = [{ name: '黑', font: 'Hei' }, { name: '宋', font: 'Song' }]
function item(id, x = .2, y = .2, extra = {}) {
  return { _id: id, text: '合成文字\n第二行', x, y, 'font-size': 31, rotation: 7, color: '#ffffff',
    'stroke-color': '#000000', 'stroke-weight': 3, orientation: 'vertical', groupId: 0, font: 'Hei', match_status: 'manual', ...extra }
}
function page(items, extra = {}) { return { id: 'p1', name: '01.jpg', width: 1000, height: 1000, revision: 17, items, measure: [], ...extra } }
function det(box = [100, 100, 300, 300], font = 'Song', extra = {}) {
  return { bbox_xyxy: box, strategies: { b: { font_id: font, confidence: 0.01 } }, ...extra }
}
function input(detections, extra = {}) { return { pages: [{ filename: '01.jpg', width: 1000, height: 1000, detections, ...extra }] } }

test('matched font overrides an existing font without changing text, geometry or other style fields', () => {
  const original = page([item('a', .2, .2, { font: 'Custom', metadata: { retained: true } })])
  const snapshot = structuredClone(original)
  const planned = koharuPlan(input([det()]), [original], groups)
  assert.equal(planned.total, 1)
  assert.equal(planned.matched, 1)
  assert.equal(planned.switched, 1)
  assert.deepEqual(planned.changes.get('p1'), [{ ...original.items[0], groupId: 1, font: 'Song' }])
  assert.deepEqual(original, snapshot)
})

test('current center wins over a source box whose text was moved elsewhere', () => {
  const p = page([item('a', .7, .7, { match_source_block_index: 3 })], {
    measure: [{ source_block_index: 3, xyxy_pixel: [100, 100, 300, 300] }],
  })
  const planned = koharuPlan(input([det(undefined, 'Hei'), det([600, 600, 800, 800])]), [p], groups)
  assert.equal(planned.changes.get('p1')[0].font, 'Song')
})

test('overlapping center candidates use original source overlap before current box overlap and center distance', () => {
  const p = page([item('a', .2, .2, { match_source_block_index: 7, xyxy_pixel: [180, 180, 240, 240] })], {
    measure: [{ source_block_index: 7, xyxy_pixel: [100, 100, 250, 250] }],
  })
  const planned = koharuPlan(input([det([180, 180, 240, 240], 'Hei'), det([100, 100, 250, 250])]), [p], groups)
  assert.equal(planned.changes.get('p1')[0].font, 'Song')
})

test('source overlap or current box overlap can match a moved center beyond the nearest-distance limit', () => {
  const p = page([
    item('a', .8, .8, { match_source_block_index: 4 }),
    item('b', .8, .8, { xyxy_pixel: [100, 100, 300, 300] }),
  ], { measure: [{ source_block_index: 4, xyxy_pixel: [100, 100, 300, 300] }] })
  const planned = koharuPlan(input([det()]), [p], groups)
  assert.equal(planned.matched, 2)
  assert.equal(planned.switched, 2)
})

test('same bubble is usable beyond 40 px and the nearest candidate is used inside the bubble', () => {
  const p = page([item('a', .5, .5)])
  const bubble = [100, 100, 900, 900]
  const planned = koharuPlan(input([
    det([100, 100, 200, 200], 'Hei', { bubble_bbox_xyxy: bubble }),
    det([600, 600, 700, 700], 'Song', { bubble_bbox_xyxy: bubble }),
  ]), [p], groups)
  assert.equal(planned.changes.get('p1')[0].font, 'Song')
})

test('nearest boundary permits 40 pixels and keeps farther items unchanged', () => {
  const a = item('a', .34, .2), b = item('b', .341, .2)
  const planned = koharuPlan(input([det()]), [page([a, b])], groups)
  assert.equal(planned.matched, 1)
  assert.deepEqual(planned.changes.get('p1')[1], b)
})

test('B takes priority and A is used only when B is absent', () => {
  assert.equal(koharuPlan(input([det(undefined, 'Hei', { strategies: { a: { font_id: 'Hei' }, b: { font_id: 'Song' } } })]), [page([item('a')])], groups).switched, 1)
  assert.equal(koharuPlan(input([det(undefined, 'Hei', { strategies: { a: { font_id: 'Song' } } })]), [page([item('a')])], groups).switched, 1)
  assert.equal(koharuPlan(input([det(undefined, 'Hei', { strategies: { b: null, a: { font_id: 'Song' } } })]), [page([item('a')])], groups).matched, 0)
})

test('unknown or duplicate target fonts leave the item alone and a same-group font fix does not count as a switch', () => {
  const p = page([item('a')])
  assert.equal(koharuPlan(input([det(undefined, 'Missing')]), [p], groups).changes.size, 0)
  assert.equal(koharuPlan(input([det()]), [p], [...groups, { name: '另一宋', font: 'Song' }]).matched, 0)
  const planned = koharuPlan(input([det(undefined, 'Hei')]), [page([item('a', .2, .2, { font: 'Custom' })])], groups)
  assert.equal(planned.matched, 1)
  assert.equal(planned.switched, 0)
  assert.equal(planned.changes.get('p1')[0].font, 'Hei')
  assert.equal(koharuPlan(input([det(undefined, 'Hei')]), [p], groups).changes.size, 0)
})

test('many items may share a detection, empty pages are valid and absent detections retain all items', () => {
  assert.equal(koharuPlan(input([det()]), [page([item('a'), item('b')])], groups).matched, 2)
  assert.deepEqual(koharuPlan(input([]), [page([])], groups), { changes: new Map(), matched: 0, total: 0, switched: 0 })
  assert.equal(koharuPlan(input([]), [page([item('a')])], groups).changes.size, 0)
})

test('rejects mismatched and duplicate pages and malformed or out-of-image boxes before returning a plan', () => {
  const p = page([item('a')])
  for (const value of [
    {}, input([], { filename: 'other.jpg' }), input([], { width: 2000 }),
    { pages: [...input([]).pages, ...input([]).pages] },
    input([det([100, 100, 100, 300])]), input([det([-1, 1, 30, 30])]),
    input([det([1, 1, 1001, 30])]), input([det([1, 1, NaN, 30])]),
    input([det(undefined, 'Song', { bubble_bbox_xyxy: [0, 0, 0, 0] })]),
  ]) assert.throws(() => koharuPlan(value, [p], groups))
  assert.throws(() => koharuPlan(input([]), [p, p], groups))
})
