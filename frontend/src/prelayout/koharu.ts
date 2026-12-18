import type { Group, Item, PageData } from './types'

type Box = [number, number, number, number]
type Detection = { box: Box; bubble: Box | null; font: string | null }
type FontPage = { width: number; height: number; detections: Detection[] }

function object(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}
function validBox(value: unknown, width: number, height: number): value is Box {
  return Array.isArray(value) && value.length === 4 && value.every(v => typeof v === 'number' && Number.isFinite(v)) &&
    value[0] >= 0 && value[1] >= 0 && value[2] <= width && value[3] <= height && value[2] > value[0] && value[3] > value[1]
}
function box(value: unknown, width: number, height: number): Box {
  if (!validBox(value, width, height)) throw new Error('Koharu 文字框或氣泡座標無效。')
  return value
}
function area(b: Box) { return Math.max(0, b[2] - b[0]) * Math.max(0, b[3] - b[1]) }
function iou(a: Box | null, b: Box) {
  if (!a) return 0
  const intersection = area([Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])])
  return intersection / Math.max(1, area(a) + area(b) - intersection)
}
function contains(b: Box | null, x: number, y: number) { return !!b && b[0] <= x && x < b[2] && b[1] <= y && y < b[3] }
function borderDistance(b: Box, x: number, y: number) { return Math.hypot(Math.max(b[0] - x, 0, x - b[2]), Math.max(b[1] - y, 0, y - b[3])) }
function scoreHigher(a: number[], b: number[]) {
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] > b[i]
  return false
}

/** Build an undoable editor batch. This function never mutates the supplied pages or writes files. */
export function koharuPlan(value: unknown, pages: PageData[], groups: Group[]): { changes: Map<string, Item[]>; matched: number; total: number; switched: number } {
  if (!object(value) || !Array.isArray(value.pages)) throw new Error('Koharu JSON 缺少 pages。')
  const input = new Map<string, FontPage>()
  for (const page of value.pages) {
    if (!object(page) || typeof page.filename !== 'string' || !page.filename || input.has(page.filename) ||
      typeof page.width !== 'number' || typeof page.height !== 'number' || !Number.isInteger(page.width) || !Number.isInteger(page.height) ||
      page.width <= 0 || page.height <= 0 || !Array.isArray(page.detections)) throw new Error('Koharu 頁名、尺寸或偵測資料無效。')
    const { width, height } = page
    const detections = page.detections.map((detection: unknown): Detection => {
      if (!object(detection)) throw new Error('Koharu 偵測資料無效。')
      const strategies = object(detection.strategies) ? detection.strategies : {}
      const primary = Object.hasOwn(strategies, 'b') ? strategies.b : strategies.a
      const font = object(primary) && typeof primary.font_id === 'string' && primary.font_id.trim() ? primary.font_id : null
      return {
        box: box(detection.bbox_xyxy, width, height),
        bubble: detection.bubble_bbox_xyxy == null ? null : box(detection.bubble_bbox_xyxy, width, height),
        font,
      }
    })
    input.set(page.filename, { width, height, detections })
  }
  if (new Set(pages.map(page => page.name)).size !== pages.length || new Set(pages.map(page => page.id)).size !== pages.length ||
    pages.length !== input.size || pages.some(page => !input.has(page.name))) throw new Error('Koharu 頁名須與目前項目完全一致且不可重複。')
  // Validate all pages before preparing edits, including pages without any text.
  for (const page of pages) {
    const target = input.get(page.name)!
    if (page.width !== target.width || page.height !== target.height) throw new Error(`「${page.name}」尺寸與 Koharu 不一致。`)
  }
  const destinations = new Map<string, number | null>()
  groups.forEach((group, index) => {
    if (group.font) destinations.set(group.font, destinations.has(group.font) ? null : index)
  })
  const changes = new Map<string, Item[]>()
  let total = 0, matched = 0, switched = 0
  for (const page of pages) {
    const target = input.get(page.name)!
    const sources = new Map<unknown, Box>()
    for (const measure of page.measure) {
      if (typeof measure.source_block_index === 'number' && Number.isInteger(measure.source_block_index) && validBox(measure.xyxy_pixel, page.width, page.height)) {
        sources.set(measure.source_block_index, measure.xyxy_pixel)
      }
    }
    let changed = false
    const items = page.items.map(item => {
      total++
      const x = item.x * page.width, y = item.y * page.height
      if (!Number.isFinite(x) || !Number.isFinite(y)) return item
      const original = sources.get(item.match_source_block_index) ?? null
      const current = validBox(item.xyxy_pixel, page.width, page.height) ? item.xyxy_pixel : null
      let best: Detection | null = null, bestScore: number[] = []
      for (const detection of target.detections) {
        const originalIou = iou(original, detection.box), currentIou = iou(current, detection.box)
        const distance = borderDistance(detection.box, x, y)
        const centered = contains(detection.box, x, y)
        const overlapping = originalIou >= .45 || currentIou >= .3
        const inBubble = contains(detection.bubble, x, y)
        if (!centered && !overlapping && !inBubble && distance > 40) continue
        const centerDistance = Math.hypot((detection.box[0] + detection.box[2]) / 2 - x, (detection.box[1] + detection.box[3]) / 2 - y)
        const score = centered ? [3, originalIou, currentIou, -centerDistance, 0]
          : overlapping ? [2, originalIou, currentIou, -distance, -centerDistance]
            : [inBubble ? 1 : 0, -distance, -centerDistance, originalIou, currentIou]
        if (!best || scoreHigher(score, bestScore)) { best = detection; bestScore = score }
      }
      if (!best?.font) return item
      const groupId = destinations.get(best.font)
      if (groupId == null) return item
      matched++
      if (groupId !== item.groupId) switched++
      if (groupId === item.groupId && best.font === item.font) return item
      changed = true
      return { ...item, groupId, font: best.font }
    })
    if (changed) changes.set(page.id, items)
  }
  return { changes, total, matched, switched }
}
