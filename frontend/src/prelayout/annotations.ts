import type { Item } from './types'

export type Annotation = { start: number; end: number } & ({ type: 'emphasis' } | { type: 'ruby'; text: string })

// Offsets follow the native editor (UTF-16, exclusive end), not glyph counts.
export function annotations(item: Item): Annotation[] {
  if (!Array.isArray(item.customStyles?.annotations)) return []
  return item.customStyles.annotations.filter(a => a && Number.isInteger(a.start) && Number.isInteger(a.end)
    && a.start >= 0 && a.start < a.end && a.end <= item.text.length
    && (a.type === 'emphasis' || (a.type === 'ruby' && typeof a.text === 'string' && a.text.trim())))
}

export function withAnnotations(item: Item, marks: Annotation[]) {
  const result = { ...item }
  const styles = { ...item.customStyles }
  if (marks.length) styles.annotations = marks
  else delete styles.annotations
  if (Object.keys(styles).length) result.customStyles = styles
  else delete result.customStyles
  return result
}

export function updateAnnotation(marks: Annotation[], start: number, end: number, note?: string): Annotation[] {
  const emphasis = note === undefined
  const result: Annotation[] = []
  let covered = start
  for (const a of [...marks].sort((a, b) => a.start - b.start)) {
    if ((a.type === 'emphasis') !== emphasis || a.end <= start || a.start >= end) {
      result.push(a)
      continue
    }
    if (a.type === 'emphasis') {
      if (a.start <= covered) covered = Math.max(covered, a.end)
      if (a.start < start) result.push({ ...a, end: start })
      if (a.end > end) result.push({ ...a, start: end })
    }
  }
  if (emphasis && covered < end) result.push({ type: 'emphasis', start, end })
  if (note?.trim()) result.push({ type: 'ruby', start, end, text: note.trim() })
  return result
}

export function reflowAnnotations(item: Item, text: string): Annotation[] {
  const marks = annotations(item), before = item.text
  if (!marks.length || before === text) return marks
  if (before.replace(/[\r\n]/g, '') === text.replace(/[\r\n]/g, '')) {
    const positions = (s: string) => Array.from(s.matchAll(/[^\r\n]/g), m => m.index)
    const from = positions(before), to = positions(text)
    return marks.flatMap(a => {
      const first = from.findIndex(i => i >= a.start)
      let last = from.length - 1
      while (last >= 0 && from[last] >= a.end) last--
      return first < 0 || last < first ? [] : [{ ...a, start: to[first], end: to[last] + 1 }]
    })
  }
  let left = 0, oldEnd = before.length, newEnd = text.length
  while (left < oldEnd && left < newEnd && before[left] === text[left]) left++
  while (oldEnd > left && newEnd > left && before[oldEnd - 1] === text[newEnd - 1]) { oldEnd--; newEnd-- }
  const delta = newEnd - oldEnd
  return marks.flatMap(a => {
    if (a.end <= left) return [a]
    if (a.start >= oldEnd) return [{ ...a, start: a.start + delta, end: a.end + delta }]
    // Surrounding quotes or edits on both sides leave the original word intact.
    if (a.start >= left && a.end <= oldEnd) {
      const word = before.slice(a.start, a.end), changed = text.slice(left, newEnd)
      const hit = changed.indexOf(word)
      if (hit >= 0 && hit === changed.lastIndexOf(word)) {
        return [{ ...a, start: left + hit, end: left + hit + word.length }]
      }
    }
    const start = Math.min(a.start, left), end = a.end >= oldEnd ? a.end + delta : newEnd
    return start < end && text.slice(start, end).trim() ? [{ ...a, start, end }] : []
  })
}

export function reconcileAnnotations(before: Item[], after: Item[]) {
  if (!before.some(item => item.customStyles?.annotations)) return after
  const previous = new Map(before.map(item => [item._id, item]))
  return after.map(item => {
    const old = previous.get(item._id)
    if (!old?.customStyles?.annotations || old.text === item.text || JSON.stringify(old.customStyles.annotations) !== JSON.stringify(item.customStyles?.annotations)) return item
    return withAnnotations(item, reflowAnnotations(old, item.text))
  })
}
