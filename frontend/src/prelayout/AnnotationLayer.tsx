import { useLayoutEffect, useRef } from 'react'
import { positionMarks, type AnnotationLine } from './annotation-layout'
import { setDisplayText } from './display-runs'
import type { Item } from './types'

// The untransformed copy retains the browser's actual advances (including
// kerning and ligatures). The visible marks inherit the frame transform once.
function drawMarks(root: HTMLElement, lines: AnnotationLine[], item: Item, editing: boolean) {
  const owner = root.parentElement!
  const vertical = item.orientation === 'vertical'
  const em = item['font-size']
  const probe = owner.cloneNode(false) as HTMLElement
  probe.removeAttribute('data-item')
  Object.assign(probe.style, { position: 'fixed', left: '0', top: '0', visibility: 'hidden', transform: 'none', pointerEvents: 'none' })
  const copies = lines.map(line => {
    const div = document.createElement('div')
    div.style.paddingBlockStart = line.padding + 'em'
    if (editing) div.textContent = line.text || '\u200b'
    else setDisplayText(div, line.text, item.orientation)
    probe.append(div)
    return div
  })
  document.body.append(probe)
  try {
    const box = probe.getBoundingClientRect(), range = document.createRange()
    const nodes: HTMLElement[] = []
    lines.forEach((line, i) => {
      if (!line.dots.length && !line.notes.length) return
      const div = copies[i], rect = div.getBoundingClientRect()
      const walker = document.createTreeWalker(div, NodeFilter.SHOW_TEXT)
      const points: { node: Node; offset: number }[] = []
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        for (let j = 0; j < (node.textContent || '').length; j++) points.push({ node, offset: j })
      }
      const marks = positionMarks(line, ({ start, end }) => {
        const a = points[start], b = points[end - 1]
        range.setStart(a.node, a.offset)
        range.setEnd(b.node, b.offset + 1)
        const r = range.getBoundingClientRect()
        return vertical ? [r.top - box.top, r.bottom - box.top] : [r.left - box.left, r.right - box.left]
      }, em)
      for (const mark of marks) {
        const span = document.createElement('span')
        span.className = 'pl-' + mark.type
        span.textContent = mark.text
        const across = .625 * em + mark.distance
        const x = vertical ? rect.left - box.left + across : mark.along
        const y = vertical ? mark.along : rect.bottom - box.top - across
        Object.assign(span.style, { left: x + 'px', top: y + 'px', fontSize: mark.size + 'px' })
        nodes.push(span)
      }
    })
    root.replaceChildren(...nodes)
  } finally { probe.remove() }
}

export function AnnotationLayer({ item, lines, editing = false }: { item: Item; lines: AnnotationLine[]; editing?: boolean }) {
  const ref = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    const root = ref.current!
    const draw = () => { if (root.isConnected) drawMarks(root, lines, item, editing) }
    draw()
    document.fonts.addEventListener('loadingdone', draw)
    return () => document.fonts.removeEventListener('loadingdone', draw)
  }, [item, lines, editing])
  return <span ref={ref} className="pl-annotations" aria-hidden="true" />
}
