import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Button, Tooltip } from 'antd'
import {
  alignSelection,
  selectionFontSizeSummary,
  unifySelectionFontSize,
  type AlignmentOperation,
  type FontSizeUnifyMode,
} from './alignment'
import type { EditorState } from './editor-state'
import type { Selection } from './geometry'
import { measurePage } from './layout-review'

type IconKey = AlignmentOperation | 'font-max' | 'font-min'

function ToolIcon({ kind }: { kind: IconKey }): ReactNode {
  const common = { width: 15, height: 15, viewBox: '0 0 16 16', fill: 'none', 'aria-hidden': true as const }
  switch (kind) {
    case 'left':
      return <svg {...common}><line x1="2.25" y1="2" x2="2.25" y2="14" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /><rect x="4.5" y="3.5" width="9" height="3.2" rx="0.8" fill="currentColor" /><rect x="4.5" y="9.3" width="6" height="3.2" rx="0.8" fill="currentColor" /></svg>
    case 'center-x':
      return <svg {...common}><line x1="8" y1="2" x2="8" y2="14" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" /><rect x="3" y="3.5" width="10" height="3.2" rx="0.8" fill="currentColor" /><rect x="4.75" y="9.3" width="6.5" height="3.2" rx="0.8" fill="currentColor" /></svg>
    case 'right':
      return <svg {...common}><line x1="13.75" y1="2" x2="13.75" y2="14" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /><rect x="2.5" y="3.5" width="9" height="3.2" rx="0.8" fill="currentColor" /><rect x="5.5" y="9.3" width="6" height="3.2" rx="0.8" fill="currentColor" /></svg>
    case 'top':
      return <svg {...common}><line x1="2" y1="2.25" x2="14" y2="2.25" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /><rect x="3.5" y="4.5" width="3.2" height="9" rx="0.8" fill="currentColor" /><rect x="9.3" y="4.5" width="3.2" height="6" rx="0.8" fill="currentColor" /></svg>
    case 'center-y':
      return <svg {...common}><line x1="2" y1="8" x2="14" y2="8" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" /><rect x="3.5" y="3" width="3.2" height="10" rx="0.8" fill="currentColor" /><rect x="9.3" y="4.75" width="3.2" height="6.5" rx="0.8" fill="currentColor" /></svg>
    case 'bottom':
      return <svg {...common}><line x1="2" y1="13.75" x2="14" y2="13.75" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /><rect x="3.5" y="2.5" width="3.2" height="9" rx="0.8" fill="currentColor" /><rect x="9.3" y="5.5" width="3.2" height="6" rx="0.8" fill="currentColor" /></svg>
    case 'gap-x':
      return <svg {...common}><line x1="2.25" y1="2.5" x2="2.25" y2="13.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /><line x1="13.75" y1="2.5" x2="13.75" y2="13.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /><rect x="6" y="4.25" width="4" height="7.5" rx="0.9" fill="currentColor" /></svg>
    case 'gap-y':
      return <svg {...common}><line x1="2.5" y1="2.25" x2="13.5" y2="2.25" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /><line x1="2.5" y1="13.75" x2="13.5" y2="13.75" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /><rect x="4.25" y="6" width="7.5" height="4" rx="0.9" fill="currentColor" /></svg>
    case 'centers-x':
      return <svg {...common}><line x1="3" y1="2" x2="3" y2="14" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" /><line x1="8" y1="2" x2="8" y2="14" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" /><line x1="13" y1="2" x2="13" y2="14" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" /><rect x="1.6" y="5" width="2.8" height="6" rx="0.6" fill="currentColor" /><rect x="6.6" y="4" width="2.8" height="8" rx="0.6" fill="currentColor" /><rect x="11.6" y="5.5" width="2.8" height="5" rx="0.6" fill="currentColor" /></svg>
    case 'centers-y':
      return <svg {...common}><line x1="2" y1="3" x2="14" y2="3" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" /><line x1="2" y1="8" x2="14" y2="8" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" /><line x1="2" y1="13" x2="14" y2="13" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" /><rect x="5" y="1.6" width="6" height="2.8" rx="0.6" fill="currentColor" /><rect x="4" y="6.6" width="8" height="2.8" rx="0.6" fill="currentColor" /><rect x="5.5" y="11.6" width="5" height="2.8" rx="0.6" fill="currentColor" /></svg>
    case 'font-max':
      return <svg {...common}><path d="M2 13L5.2 3.5h1.2L9.6 13M3.2 10h5.2" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round" /><line x1="10.2" y1="2.5" x2="14.5" y2="2.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" /><path d="M12.35 12.5V5.2M10.4 7.1L12.35 5.1 14.3 7.1" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
    case 'font-min':
      return <svg {...common}><path d="M2.6 13L5.1 6h1l2.5 7M3.5 10.7h4.2" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round" /><line x1="10.2" y1="13.5" x2="14.5" y2="13.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" /><path d="M12.35 3.5v7.3M10.4 8.9l1.95 2 1.95-2" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
  }
}

const alignment: [AlignmentOperation, string][] = [
  ['left', '靠左對齊'],
  ['center-x', '水平置中對齊'],
  ['right', '靠右對齊'],
  ['top', '靠上對齊'],
  ['center-y', '垂直置中對齊'],
  ['bottom', '靠下對齊'],
]

const distribution: [AlignmentOperation, string, string][] = [
  ['gap-x', '水平等間距', '固定左右兩端，使框間空隙相同'],
  ['gap-y', '垂直等間距', '固定上下兩端，使框間空隙相同'],
  ['centers-x', '水平中心等距', '固定左右兩端，使中心距離相同'],
  ['centers-y', '垂直中心等距', '固定上下兩端，使中心距離相同'],
]

function formatFontSize(value: number): string {
  return Number.isInteger(value) ? String(value) : String(Math.round(value * 10) / 10)
}

export function AlignmentControls({ controller, selection, pageLabel, disabled = false, onApplied }: {
  controller: EditorState; selection: Selection; pageLabel: string; disabled?: boolean; onApplied?: () => void
}) {
  const [pending, setPending] = useState(false), [notice, setNotice] = useState('')
  const latest = useRef({ selection, disabled }), mounted = useRef(true)
  useLayoutEffect(() => { latest.current = { selection, disabled } }, [selection, disabled])
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  useEffect(() => { setNotice('') }, [selection])

  async function runAlign(operation: AlignmentOperation) {
    if (pending || disabled) return
    setPending(true); setNotice('')
    try {
      const result = await alignSelection(controller, () => latest.current.selection, operation, measurePage,
        () => mounted.current && !latest.current.disabled)
      if (!mounted.current) return
      if (result === 'applied') { onApplied?.(); setNotice('已對齊') }
      else setNotice(result === 'stale' ? '量測期間已變更，請重試' : '位置已符合')
    } catch (error) { if (mounted.current) setNotice((error as Error).message) }
    finally { if (mounted.current) setPending(false) }
  }

  function runFontSize(mode: FontSizeUnifyMode) {
    if (pending || disabled) return
    setNotice('')
    try {
      const result = unifySelectionFontSize(controller, latest.current.selection, mode)
      if (result.status === 'applied') {
        onApplied?.()
        setNotice(`已統一字級 ${formatFontSize(result.target)}`)
      } else {
        setNotice(`字級已皆為 ${formatFontSize(result.target)}`)
      }
    } catch (error) { setNotice((error as Error).message) }
  }

  const fontSummary = selectionFontSizeSummary(controller, selection)
  const canUnifyFont = !disabled && !pending && fontSummary.count >= 2 && fontSummary.min !== null && fontSummary.max !== null
  const maxTooltip = fontSummary.count >= 2 && fontSummary.max !== null
    ? `統一為最大字級（${formatFontSize(fontSummary.max)}）· 已選 ${fontSummary.count} 框（支援跨頁）`
    : '統一為最大字級 · 至少 2 框（支援跨頁）'
  const minTooltip = fontSummary.count >= 2 && fontSummary.min !== null
    ? `統一為最小字級（${formatFontSize(fontSummary.min)}）· 已選 ${fontSummary.count} 框（支援跨頁）`
    : '統一為最小字級 · 至少 2 框（支援跨頁）'

  return <div className="pl-alignment-controls" role="group" aria-label="對齊、間距與字級統一">
    <div className="pl-alignment-group" role="group" aria-label="對齊">
      {alignment.map(([operation, label]) => {
        const tooltip = `${label} · 至少 2 框（僅作用於${pageLabel}，目前 ${selection.ids.length} 框）`
        return <Tooltip key={operation} title={tooltip}>
          <Button size="small" className="pl-icon-btn" aria-label={label}
            disabled={disabled || pending || selection.ids.length < 2}
            onMouseDown={event => event.preventDefault()} onClick={() => void runAlign(operation)}
            icon={<ToolIcon kind={operation} />} />
        </Tooltip>
      })}
    </div>
    <span className="pl-alignment-sep" aria-hidden="true" />
    <div className="pl-alignment-group" role="group" aria-label="間距分佈">
      {distribution.map(([operation, label, desc]) => {
        const tooltip = `${label} · 至少 3 框（${desc}；僅作用於${pageLabel}，目前 ${selection.ids.length} 框）`
        return <Tooltip key={operation} title={tooltip}>
          <Button size="small" className="pl-icon-btn" aria-label={label}
            disabled={disabled || pending || selection.ids.length < 3}
            onMouseDown={event => event.preventDefault()} onClick={() => void runAlign(operation)}
            icon={<ToolIcon kind={operation} />} />
        </Tooltip>
      })}
    </div>
    <span className="pl-alignment-sep" aria-hidden="true" />
    <div className="pl-alignment-group" role="group" aria-label="統一多選字級">
      <Tooltip title={maxTooltip}>
        <Button size="small" className="pl-icon-btn" aria-label="統一為最大字級"
          disabled={!canUnifyFont}
          onMouseDown={event => event.preventDefault()} onClick={() => runFontSize('max')}
          icon={<ToolIcon kind="font-max" />} />
      </Tooltip>
      <Tooltip title={minTooltip}>
        <Button size="small" className="pl-icon-btn" aria-label="統一為最小字級"
          disabled={!canUnifyFont}
          onMouseDown={event => event.preventDefault()} onClick={() => runFontSize('min')}
          icon={<ToolIcon kind="font-min" />} />
      </Tooltip>
    </div>
    {(pending || notice) && <span className="pl-alignment-notice" role="status">{pending ? '量測中…' : notice}</span>}
  </div>
}
