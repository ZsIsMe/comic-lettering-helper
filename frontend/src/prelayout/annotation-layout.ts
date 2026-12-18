import type { Annotation } from './annotations'

type Cell = { start: number; end: number }
export type AnnotationLine = {
  text: string
  padding: number
  dots: Cell[]
  notes: { cells: Cell[]; chars: string[]; stacked: boolean }[]
}

const segments = (s: string) => typeof Intl.Segmenter === 'function'
  ? Array.from(new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(s), x => x.segment)
  : Array.from(s)

export function noteCharacters(text: string) {
  return segments(text.trim().replace(/[ -~]/g, c => c === ' ' ? '　' : String.fromCharCode(c.charCodeAt(0) + 0xfee0)))
}

export const eligible = (text: string) => Array.from(text).some(c => c.charCodeAt(0) > 255 && !/[\s\p{P}\uff61-\uff9f]/u.test(c))
const near = .7 * .9
const far = .7 / .9

// Each marked column reserves space on its own right (above for horizontal).
// Partition a single reading at line breaks without duplicating its text.
export function annotationLines(text: string, marks: Annotation[]): AnnotationLine[] {
  if (!marks.length) return []
  let offset = 0
  const lines = text.split(/\r\n|\r|\n/).map(value => {
    const base = offset
    const cells: Cell[] = []
    let start = 0
    for (const part of segments(value)) {
      const end = start + part.length
      if (eligible(part)) cells.push({ start, end })
      start = end
    }
    offset += value.length + (text.startsWith('\r\n', base + value.length) ? 2 : 1)
    const line: AnnotationLine = { text: value, dots: [], notes: [], padding: 0 }
    return { base, cells, line }
  })
  for (const mark of marks) {
    const runs = lines.flatMap(({ base, cells, line }) => {
      if (base >= mark.end || base + line.text.length <= mark.start) return []
      const selected = cells.filter(c => base + c.start < mark.end && base + c.end > mark.start)
      return selected.length ? [{ line, selected }] : []
    })
    if (mark.type === 'emphasis') {
      for (const { line, selected } of runs) line.dots.push(...selected)
      continue
    }
    const chars = noteCharacters(mark.text)
    const total = runs.reduce((sum, r) => sum + r.selected.length, 0)
    let count = 0, cursor = 0
    for (const { line, selected } of runs) {
      count += selected.length
      const end = Math.round(chars.length * count / total)
      if (end > cursor) line.notes.push({ cells: selected, chars: chars.slice(cursor, end), stacked: false })
      cursor = end
    }
  }
  return lines.map(({ line }, index) => {
    const dots = new Set(line.dots)
    line.dots = [...dots]
    for (const note of line.notes) note.stacked = note.cells.some(c => dots.has(c))
    if (line.dots.length || line.notes.length) {
      const stacked = line.notes.some(note => note.stacked)
      line.padding = (index ? near + far - 1.25 : near - .5) + (line.notes.length ? .13 : 0) + (stacked ? .3 : 0)
    }
    return line
  })
}

export type MarkPosition = { text: string; along: number; distance: number; size: number; type: 'emphasis' | 'ruby' }

export function positionMarks(line: AnnotationLine, bounds: (cell: Cell) => [number, number], em: number) {
  const result: MarkPosition[] = []
  for (const cell of line.dots) {
    const [lo, hi] = bounds(cell)
    result.push({ text: '·', type: 'emphasis', along: (lo + hi) / 2, distance: near * em, size: em })
  }
  for (const { cells, chars, stacked } of line.notes) {
    const start = bounds(cells[0])[0], end = bounds(cells[cells.length - 1])[1]
    const n = chars.length
    const size = Math.min(em / (2.5 + .33 * n / cells.length), (end - start) / n)
    const gap = (end - start - size * n) / (n + 1)
    chars.forEach((text, i) => {
      const [lo, hi] = n === cells.length ? bounds(cells[i]) : [start, end]
      const along = n === cells.length ? (lo + hi) / 2 : start + gap + size / 2 + i * (size + gap)
      result.push({ text, type: 'ruby', along, size, distance: em * (stacked ? .98 : .7) })
    })
  }
  return result
}
