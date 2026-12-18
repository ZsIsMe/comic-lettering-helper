import { useLayoutEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import { Button } from 'antd'
import { CloseOutlined, DragOutlined } from '@ant-design/icons'
import './floating-toolbar.css'

type Position = { x: number; y: number }

export function FloatingToolbar({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  const panel = useRef<HTMLDivElement>(null)
  const drag = useRef<{ pointer: number; x: number; y: number; origin: Position } | null>(null)
  const [position, setPosition] = useState<Position>(() => ({ x: Math.max(8, window.innerWidth - 400), y: 150 }))

  function constrain(value: Position): Position {
    const rect = panel.current?.getBoundingClientRect()
    return {
      x: Math.max(8, Math.min(value.x, window.innerWidth - (rect?.width ?? 380) - 8)),
      y: Math.max(8, Math.min(value.y, window.innerHeight - (rect?.height ?? 40) - 8)),
    }
  }

  useLayoutEffect(() => {
    const fit = () => setPosition(value => {
      const next = constrain(value)
      return next.x === value.x && next.y === value.y ? value : next
    })
    fit()
    window.addEventListener('resize', fit)
    const observer = new ResizeObserver(fit)
    if (panel.current) observer.observe(panel.current)
    return () => { window.removeEventListener('resize', fit); observer.disconnect() }
  }, [])

  function startDrag(event: PointerEvent<HTMLDivElement>) {
    if (!event.isPrimary || event.button !== 0 || (event.target as Element).closest('button')) return
    event.preventDefault()
    drag.current = { pointer: event.pointerId, x: event.clientX, y: event.clientY, origin: position }
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  function stopDrag(event: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointer !== event.pointerId) return
    drag.current = null
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId)
  }

  return <div ref={panel} className="pl-floating-toolbar" role="dialog" aria-modal="false" aria-label="懸浮工具欄"
    style={{ left: position.x, top: position.y }}>
    <div className="pl-floating-toolbar-header" tabIndex={0} aria-label="拖動懸浮工具欄，可用方向鍵移動"
      onPointerDown={startDrag}
      onPointerMove={event => {
        const active = drag.current
        if (active?.pointer === event.pointerId) setPosition(constrain({ x: active.origin.x + event.clientX - active.x, y: active.origin.y + event.clientY - active.y }))
      }}
      onPointerUp={stopDrag} onPointerCancel={stopDrag} onLostPointerCapture={() => { drag.current = null }}
      onKeyDown={event => {
        if (event.target !== event.currentTarget) return
        const movement: Record<string, Position> = { ArrowLeft: { x: -10, y: 0 }, ArrowRight: { x: 10, y: 0 }, ArrowUp: { x: 0, y: -10 }, ArrowDown: { x: 0, y: 10 } }
        const delta = movement[event.key]
        if (!delta) return
        event.preventDefault()
        setPosition(value => constrain({ x: value.x + delta.x, y: value.y + delta.y }))
      }}>
      <DragOutlined aria-hidden="true" /><strong>懸浮工具欄</strong>
      <Button type="text" size="small" icon={<CloseOutlined />} aria-label="關閉懸浮工具欄" title="關閉懸浮工具欄" onMouseDown={event => event.preventDefault()} onClick={onClose} />
    </div>
    <div className="pl-floating-toolbar-body">{children}</div>
  </div>
}
