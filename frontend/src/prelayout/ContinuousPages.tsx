import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Page, Project } from './types'
import { EditorState } from './editor-state'
import { TextPage } from './TextPage'
import { FitHeightButton } from './FitHeightButton'
import type { TextAdjustment } from './shortcuts'
import type { PagePointer, Selection, VisibleRegion } from './geometry'
import { useLayeredPreview, type LayerSources } from './layered-preview'
import type { LineBreakPreview } from './line-breaks'
type Row = { page: Page; top: number; height: number; scale: number }
type Anchor = { id: string; offset: number; x: number; side: number; viewX: number; viewY: number }
type TurnPlan = {
  version: number; start: number; target: number; width: number;
  documentStart: number; documentTarget: number; documentLeft: number; left: number;
  from: number; to: number; animate: boolean; phase: 'preparing' | 'animating';
}

function PreloadPage({ project, page, clean, sources, turn, onReady }: {
  project: string; page: Page; clean: boolean; sources?: LayerSources; turn?: number; onReady?: (version: number, token: string) => void;
}) {
  const { ready, error } = useLayeredPreview(project, page, clean, { edge: 768 }, false, 0, sources)
  useEffect(() => {
    // A failed request must still let the reader reach the page's retry control.
    if (turn !== undefined && (ready || error)) onReady?.(turn, `image:${page.id}`)
  }, [turn, ready, error, onReady, page.id])
  return null
}

export function ContinuousPages({ project, controller, selection, textPreview, onSelect, onAdjust, zoom, fitHeight, onFitHeightChange, showFitHeightControl, currentPage, compare, clean, difference, differenceColor, differenceOpacity, showText, showMeasure, jump, onCurrent, onMeasure, onZoom, onPointer, onFontWheel, onInteractionChange, imageSources }: {
  project: Project; controller: EditorState; selection: Selection; onSelect: (value: Selection) => void;
  onAdjust?: (adjustment: TextAdjustment) => boolean;
  textPreview?: LineBreakPreview | null;
  imageSources?: (page: Page) => LayerSources;
  fitHeight: boolean; onFitHeightChange: (value: boolean) => void; showFitHeightControl: boolean; currentPage: string;
  zoom: number; compare: boolean; clean: boolean; difference: boolean; differenceColor: string; differenceOpacity: number; showText: boolean; showMeasure: boolean; jump: { id: string; version: number; x?: number; y?: number; direction?: -1 | 1 } | null;
  onCurrent: (id: string) => void; onMeasure: (index: number, page: string) => void; onZoom: (value: number) => void;
  onPointer: (pointer: PagePointer | null) => void;
  onFontWheel: (event: WheelEvent) => boolean; onInteractionChange: (value: boolean) => void;
}) {
  const viewport = useRef<HTMLDivElement>(null)
  const turnFrame = useRef(0)
  const [readyTurn, setReadyTurn] = useState(0)
  const [turnPlan, setTurnPlan] = useState<TurnPlan | null>(null)
  const activeTurn = useRef<TurnPlan | null>(null)
  const turnReadiness = useRef<{ version: number; pending: Set<string> } | null>(null)
  // iPadOS also uses a desktop user agent. Its document must scroll vertically
  // for Safari to collapse its browser controls while reading.
  const [documentScroll] = useState(() => /iPad|iPhone|iPod/.test(navigator.userAgent)
    || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1))
  const topInset = useCallback((element: HTMLDivElement) => {
    if (!documentScroll) return 0
    const controls = element.closest('.pl-workspace')?.querySelector<HTMLElement>('.pl-top-controls')
    const service = document.querySelector<HTMLElement>('.app-statusbar')
    return (controls?.getBoundingClientRect().height || 0) + (service?.getBoundingClientRect().height || 0)
  }, [documentScroll])
  const readPosition = useCallback((element: HTMLDivElement) => ({
    top: documentScroll ? topInset(element) - element.getBoundingClientRect().top : element.scrollTop,
    left: element.scrollLeft,
  }), [documentScroll, topInset])
  const viewHeight = useCallback((element: HTMLDivElement) => documentScroll ? Math.max(1, (window.visualViewport?.height ?? window.innerHeight) - topInset(element)) : element.clientHeight, [documentScroll, topInset])
  const moveViewport = useCallback((element: HTMLDivElement, top: number, left?: number) => {
    if (documentScroll) window.scrollTo(window.scrollX, window.scrollY + element.getBoundingClientRect().top + top - topInset(element))
    else element.scrollTop = top
    if (left !== undefined) element.scrollLeft = left
  }, [documentScroll, topInset])
  const [area, setArea] = useState({ top: 0, left: 0, width: 900, height: 800 })
  const [fitSize, setFitSize] = useState({ width: 900, height: 800 })
  const measuredArea = useRef({ top: area.top, left: area.left, width: area.width })
  measuredArea.current = { top: area.top, left: area.left, width: area.width }
  const [interacting, setInteracting] = useState<string | null>(null)
  const interactionChanged = useCallback((id: string | null) => { setInteracting(id); onInteractionChange(id !== null) }, [onInteractionChange])
  const [settled, setSettled] = useState(false)
  const scrollFrame = useRef(0), lastJump = useRef(0)
  const idle = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const restored = useRef(false), previousRows = useRef<Row[]>([])
  const previousViewportWidth = useRef(area.width)
  const previousWide = useRef(0), previousCompare = useRef(compare), previousFitHeight = useRef(fitHeight)
  const imageTop = fitHeight ? 0 : 28
  const anchor = useRef<Anchor | null>(null)
  useLayoutEffect(() => {
    if (documentScroll) window.scrollTo(0, 0)
  }, [documentScroll])
  const groupNames = useMemo(() => (project.template?.groupList || []).map(group => group.name), [project.template?.groupList])
  // Browser controls resize the visible viewport during a finger scroll. Keep
  // the fitted image size until the reader enables it again or changes width.
  const fitPageHeight = fitHeight ? fitSize.height : null
  const rows = useMemo(() => {
    let top = 24
    const width = Math.max(180, (area.width - 48 - (compare ? 20 : 0)) / (compare ? 2 : 1))
    return project.pages.map(page => {
      const scale = fitPageHeight === null ? width / page.width * zoom : fitPageHeight / page.height
      const row = { page, top, height: page.height * scale + 40, scale }
      top += row.height
      return row
    })
  }, [project.pages, area.width, compare, zoom, fitPageHeight])
  const wide = rows.reduce((width, row) => Math.max(width, row.page.width * row.scale * (compare ? 2 : 1) + (compare ? 20 : 0) + 48), area.width)
  const currentCallback = useRef(onCurrent); currentCallback.current = onCurrent
  const zoomCallback = useRef(onZoom); zoomCallback.current = onZoom
  const fontWheelCallback = useRef(onFontWheel); fontWheelCallback.current = onFontWheel
  const context = useRef({ rows, wide, compare, zoom, fitHeight, interacting }); context.current = { rows, wide, compare, zoom, fitHeight, interacting }
  const idleLater = useCallback(() => {
    setSettled(false)
    clearTimeout(idle.current)
    idle.current = setTimeout(() => setSettled(true), 250)
  }, [])
  const syncPosition = useCallback((measure = false) => {
    const element = viewport.current
    if (!element) return
    const { top, left } = readPosition(element)
    if (measure) {
      const width = element.clientWidth, height = viewHeight(element)
      setArea(value => value.top === top && value.left === left && value.width === width && value.height === height
        ? value : { top, left, width, height })
    } else setArea(value => value.top === top && value.left === left ? value : { ...value, top, left })
    const row = context.current.rows.find(row => row.top + row.height > top + 30) || context.current.rows.at(-1)
    if (row) {
      currentCallback.current(row.page.id)
      try { localStorage.setItem(`pl-position-${project.id}`, JSON.stringify({ id: row.page.id, offset: (top - row.top) / row.scale, left })) } catch { /* Optional scroll preference. */ }
    }
    idleLater()
  }, [project.id, readPosition, viewHeight, idleLater])
  const finishTurn = useCallback((version: number) => {
    if (activeTurn.current?.version !== version) return
    cancelAnimationFrame(turnFrame.current)
    turnFrame.current = 0
    activeTurn.current = null
    turnReadiness.current = null
    setTurnPlan(null)
    syncPosition(true)
  }, [syncPosition])
  const interruptTurn = useCallback(() => {
    const turn = activeTurn.current
    if (!turn) return
    lastJump.current = turn.version
    finishTurn(turn.version)
  }, [finishTurn])
  const previewReady = useCallback((version: number, token: string) => {
    const readiness = turnReadiness.current
    if (readiness?.version !== version || !readiness.pending.delete(token)) return
    if (!readiness.pending.size) setReadyTurn(version)
  }, [])
  useEffect(() => {
    const element = viewport.current!
    const workspace = element.closest<HTMLElement>('.pl-workspace')
    const measure = () => {
      const width = element.clientWidth
      if (activeTurn.current) {
        if (width === activeTurn.current.width) return
        interruptTurn()
      }
      if (documentScroll) {
        const inset = `${topInset(element)}px`
        if (workspace?.style.getPropertyValue('--pl-document-top-inset') !== inset) workspace?.style.setProperty('--pl-document-top-inset', inset)
      }
      const height = viewHeight(element)
      if (context.current.fitHeight) setFitSize(value => {
        if (width === value.width && (documentScroll || height === value.height)) return value
        return { width, height }
      })
      const { top, left } = readPosition(element)
      setArea(value => value.top === top && value.left === left && value.width === width && value.height === height
        ? value : { top, left, width, height })
    }
    const resize = new ResizeObserver(measure)
    resize.observe(element)
    if (documentScroll) {
      const controls = workspace?.querySelector('.pl-top-controls'), service = document.querySelector('.app-statusbar')
      if (workspace) resize.observe(workspace)
      if (controls) resize.observe(controls)
      if (service) resize.observe(service)
    }
    window.addEventListener('resize', measure)
    window.visualViewport?.addEventListener('resize', measure)
    const wheel = (event: WheelEvent) => {
      interruptTurn()
      if (event.defaultPrevented) return
      if (event.altKey) {
        if (fontWheelCallback.current(event)) event.preventDefault()
        return
      }
      if (!event.ctrlKey && !event.metaKey) return
      event.preventDefault()
      const { rows, wide, compare, zoom, interacting } = context.current
      if (interacting) return
      const bounds = element.getBoundingClientRect(), viewY = event.clientY - (documentScroll ? topInset(element) : bounds.top), viewX = event.clientX - bounds.left
      const position = readPosition(element)
      const row = rows.find(row => row.top + row.height > position.top + viewY)
      if (row) {
        const width = row.page.width * row.scale, left = (wide - width * (compare ? 2 : 1) - (compare ? 20 : 0)) / 2
        const side = compare && element.scrollLeft + viewX > left + width + 10 ? 1 : 0
        anchor.current = { id: row.page.id, offset: (position.top + viewY - row.top - (context.current.fitHeight ? 0 : 28)) / row.scale,
          x: (element.scrollLeft + viewX - left - side * (width + 20)) / row.scale, side, viewX, viewY }
      }
      zoomCallback.current(Math.max(.5, Math.min(3, zoom * (event.deltaY > 0 ? .9 : 1.1))))
    }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => { resize.disconnect(); window.removeEventListener('resize', measure); window.visualViewport?.removeEventListener('resize', measure); element.removeEventListener('wheel', wheel); cancelAnimationFrame(scrollFrame.current); clearTimeout(idle.current) }
  }, [documentScroll, readPosition, viewHeight, topInset, interruptTurn])
  useLayoutEffect(() => {
    const element = viewport.current
    if (!element) return
    // Metadata updates can replace page objects while every row stays in place.
    // Only a geometry change may reposition a reader who is already scrolling.
    const geometryChanged = previousCompare.current !== compare || previousFitHeight.current !== fitHeight
      || previousWide.current !== wide || previousRows.current.length !== rows.length
      || previousRows.current.some((row, index) => {
        const next = rows[index]
        return row.page.id !== next.page.id || row.top !== next.top || row.height !== next.height || row.scale !== next.scale
      })
    if (geometryChanged && activeTurn.current) {
      const position = readPosition(element)
      interruptTurn()
      measuredArea.current = { ...position, width: previousViewportWidth.current }
    }
    // Wait for the actual viewport width before restoring an original-space anchor.
    if (!restored.current && area.width === element.clientWidth) {
      restored.current = true
      try {
        const saved = JSON.parse(localStorage.getItem(`pl-position-${project.id}`) || 'null')
        const row = rows.find(row => row.page.id === saved?.id)
        if (row) {
          moveViewport(element, row.top + saved.offset * row.scale, Math.max(0, saved.left || 0))
          currentCallback.current(row.page.id)
        }
      } catch { /* Local preferences never replace project data. */ }
    } else if (restored.current && previousRows.current.length && geometryChanged) {
      // The browser may clamp scrollTop as soon as the new track is laid out.
      // area still holds the last position measured against previousRows.
      const oldPosition = measuredArea.current
      const old = previousRows.current.find(row => row.top + row.height > oldPosition.top) || previousRows.current.at(-1)
      let target = anchor.current
      if (!target && old) {
        const width = old.page.width * old.scale, sides = previousCompare.current ? 2 : 1
        const left = (previousWide.current - width * sides - (sides === 2 ? 20 : 0)) / 2
        target = { id: old.page.id, offset: (oldPosition.top - old.top - (previousFitHeight.current ? 0 : 28)) / old.scale,
          x: (oldPosition.left + previousViewportWidth.current / 2 - left) / old.scale, side: 0, viewX: element.clientWidth / 2, viewY: 0 }
      }
      const row = rows.find(row => row.page.id === target?.id)
      if (row && target) {
        const width = row.page.width * row.scale, left = (wide - width * (compare ? 2 : 1) - (compare ? 20 : 0)) / 2
        moveViewport(element, row.top + imageTop + target.offset * row.scale - target.viewY,
          left + (compare ? target.side : 0) * (width + 20) + target.x * row.scale - target.viewX)
        currentCallback.current(row.page.id)
      }
    }
    previousViewportWidth.current = area.width
    previousRows.current = rows; previousWide.current = wide; previousCompare.current = compare; previousFitHeight.current = fitHeight; anchor.current = null
    if (!activeTurn.current) {
      setArea(value => ({ ...value, ...readPosition(element) }))
      idleLater()
    }
  }, [rows, wide, compare, project.id, area.width, moveViewport, readPosition, imageTop, fitHeight, idleLater, interruptTurn])
  useLayoutEffect(() => {
    if (!jump || jump.version === lastJump.current || activeTurn.current?.version === jump.version) return
    const element = viewport.current
    const row = rows.find(row => row.page.id === jump.id)
    if (!element || !row) return
    cancelAnimationFrame(turnFrame.current)
    cancelAnimationFrame(scrollFrame.current)
    clearTimeout(idle.current)
    turnFrame.current = 0
    scrollFrame.current = 0
    activeTurn.current = null
    turnReadiness.current = null
    const height = viewHeight(element)
    const start = readPosition(element).top
    const target = Math.max(row.top, row.top + (jump.y === undefined ? 0 : imageTop + jump.y * row.page.height * row.scale - height / 2))
    if (jump.x !== undefined) {
      const width = row.page.width * row.scale
      const left = (wide - width * (compare ? 2 : 1) - (compare ? 20 : 0)) / 2
      element.scrollLeft = Math.max(0, left + jump.x * width - element.clientWidth / 2)
    }
    if (!jump.direction) {
      lastJump.current = jump.version
      setTurnPlan(null)
      moveViewport(element, target)
      syncPosition(true)
      return
    }
    const animate = Math.abs(target - start) <= 2 * height && Math.abs(target - start) > 1
      && !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const routeHeight = Math.max(height, window.innerHeight, document.documentElement.clientHeight)
    const plan: TurnPlan = {
      version: jump.version, start, target, width: element.clientWidth,
      documentStart: window.scrollY, documentTarget: window.scrollY + target - start, documentLeft: window.scrollX, left: element.scrollLeft,
      from: animate ? Math.min(start, target) : target,
      to: (animate ? Math.max(start, target) : target) + routeHeight,
      animate, phase: 'preparing',
    }
    const path = rows.filter(row => row.top + row.height > plan.from && row.top < plan.to)
    turnReadiness.current = { version: plan.version, pending: new Set(path.flatMap(row => [`image:${row.page.id}`, `text:${row.page.id}`])) }
    activeTurn.current = plan
    setTurnPlan(plan)
    setSettled(false)
    for (const { page } of path) {
      void controller.load(page.id).catch(() => {}).then(() => previewReady(plan.version, `text:${page.id}`))
    }
    if (!path.length) setReadyTurn(plan.version)
  }, [jump, rows, wide, compare, controller, moveViewport, readPosition, viewHeight, imageTop, previewReady, syncPosition])
  useEffect(() => {
    if (!turnPlan || turnPlan.phase !== 'preparing' || readyTurn !== turnPlan.version) return
    if (activeTurn.current?.version !== turnPlan.version) return
    const prepared = { ...turnPlan, phase: 'animating' as const }
    activeTurn.current = prepared
    setTurnPlan(prepared)
  }, [turnPlan, readyTurn])
  useEffect(() => {
    if (!turnPlan || turnPlan.phase !== 'animating') return
    if (activeTurn.current?.version !== turnPlan.version) return
    const element = viewport.current
    if (!element) return
    const plan = turnPlan
    lastJump.current = plan.version
    // Every layout read is complete before the first frame. Scroll callbacks
    // leave React and the prepared image scene untouched until this turn ends.
    const write = documentScroll
      ? (top: number) => window.scrollTo(plan.documentLeft, top)
      : (top: number) => { element.scrollTop = top }
    const start = documentScroll ? plan.documentStart : plan.start
    const target = documentScroll ? plan.documentTarget : plan.target
    if (!plan.animate) {
      write(target)
      finishTurn(plan.version)
      return
    }
    const started = performance.now()
    function advance(now: number) {
      if (activeTurn.current?.version !== plan.version) return
      const t = Math.min(1, Math.max(0, (now - started) / 440))
      const progress = t * t * (3 - 2 * t)
      write(start + (target - start) * progress)
      if (t < 1) turnFrame.current = requestAnimationFrame(advance)
      else finishTurn(plan.version)
    }
    turnFrame.current = requestAnimationFrame(advance)
    return () => { cancelAnimationFrame(turnFrame.current); turnFrame.current = 0 }
  }, [turnPlan, documentScroll, finishTurn])
  useEffect(() => () => {
    cancelAnimationFrame(turnFrame.current)
    activeTurn.current = null
    turnReadiness.current = null
  }, [])
  const scroll = useCallback(() => {
    if (activeTurn.current || scrollFrame.current) return
    scrollFrame.current = requestAnimationFrame(() => {
      scrollFrame.current = 0
      if (!activeTurn.current) syncPosition()
    })
  }, [syncPosition])
  useEffect(() => {
    if (!documentScroll) return
    window.addEventListener('scroll', scroll, { passive: true })
    return () => window.removeEventListener('scroll', scroll)
  }, [documentScroll, scroll])
  // Keep every page along the upcoming route mounted, including turns at a
  // reduced zoom where multiple new pages can enter the viewport together.
  const pathRows = turnPlan ? rows.filter(row => row.top + row.height > turnPlan.from && row.top < turnPlan.to) : []
  const pathIds = new Set(pathRows.map(row => row.page.id))
  const visible = rows.filter(row => pathIds.has(row.page.id) || row.page.id === interacting || (selection.ids.length > 0 && row.page.id === selection.page) || (row.top + row.height > area.top - area.height && row.top < area.top + area.height * 2))
  const last = rows.at(-1)
  const firstOnscreen = rows.findIndex(row => row.top + row.height > area.top)
  const afterScreen = rows.findIndex(row => row.top >= area.top + area.height)
  const nearby = firstOnscreen < 0 ? [] : rows.slice(Math.max(0, firstOnscreen - 2), afterScreen < 0 ? rows.length : afterScreen + 4)
  for (const row of pathRows) if (!nearby.includes(row)) nearby.push(row)
  // Reserve the full page-turn distance even while Safari or the app toolbar is
  // expanding. A shorter track can clamp the document to an earlier page.
  const trackHeight = documentScroll && last
    ? `calc(${last.top + 24}px + max(${last.height}px, 100lvh))`
    : (last ? last.top + Math.max(last.height, area.height) : 200) + 24
  return <div className={`pl-viewport${documentScroll ? ' pl-viewport--document' : ''}${fitHeight ? ' pl-viewport--fit-height' : ''}`} ref={viewport} onScroll={scroll} onPointerDownCapture={interruptTurn} aria-label="連續漫畫頁面" tabIndex={0}>
    <div className="pl-page-track" style={{ height: trackHeight, width: wide }}>
      {visible.map(row => {
        const onscreen = row.top + row.height > area.top && row.top < area.top + area.height
        const edge = !settled || !onscreen ? 768 : Math.max(row.page.width, row.page.height) * row.scale * Math.min(devicePixelRatio, 1.5) > 1536 ? 3072 : 1536
        const width = row.page.width * row.scale, left = (wide - width * (compare ? 2 : 1) - (compare ? 20 : 0)) / 2
        const region = (side: number): VisibleRegion | null => {
          const viewLeft = turnPlan?.left ?? area.left, viewWidth = turnPlan?.width ?? area.width
          const viewTop = turnPlan?.from ?? area.top, viewBottom = turnPlan?.to ?? area.top + area.height
          const x = Math.max(0, (viewLeft - left - side * (width + 20)) / row.scale), y = Math.max(0, (viewTop - row.top - imageTop) / row.scale)
          const right = Math.min(row.page.width, (viewLeft + viewWidth - left - side * (width + 20)) / row.scale), bottom = Math.min(row.page.height, (viewBottom - row.top - imageTop) / row.scale)
          return right > x && bottom > y ? { x, y, width: right - x, height: bottom - y } : null
        }
        const common = { sources: imageSources?.(row.page), project: project.id, page: row.page, scale: row.scale, edge, controller, selection, onSelect, onAdjust, onInteracting: interactionChanged, onMeasure, onPointer, detailed: settled && !turnPlan, interacting: !!interacting || turnPlan?.phase === 'animating', groupNames, differenceColor, differenceOpacity }
        return <section className="pl-page-row" key={row.page.id} style={{ top: row.top, height: row.height, width: wide }}>
          <div className="pl-page-caption">{row.page.name}{compare ? ` · 左：預排版\u3000右：${showMeasure && controller.pages.get(row.page.id)?.data.measure.length ? '原圖與偵測框' : '原圖'}` : clean && !row.page.clean ? ' · 原圖（尚無去字預覽）' : clean && row.page.clean_kind === 'inpainted' ? ' · inpainted 預覽' : clean ? ' · 去字圖' : ' · 原圖'}</div>
          <div className="pl-page-pair">
            <TextPage key="editor" {...common} textPreview={textPreview?.page === row.page.id ? textPreview : null} clean={clean} difference={difference} showText={showText} showMeasure={!compare && showMeasure} region={region(0)} />
            {compare && <TextPage key="source" {...common} clean={false} difference={false} readonly showMeasure={showMeasure} region={region(1)} />}
          </div>
        </section>
      })}
      {/* Keep in-flight previews alive as a neighbouring page enters the editor. */}
      {nearby.map(({ page }) =>
        <PreloadPage key={page.id} project={project.id} page={page} clean={clean} sources={imageSources?.(page)}
          turn={pathIds.has(page.id) ? turnPlan?.version : undefined} onReady={previewReady} />)}
    </div>
    {showFitHeightControl && <FitHeightButton active={fitHeight} onClick={() => {
      const element = viewport.current
      if (!fitHeight && element) setFitSize({ width: element.clientWidth, height: viewHeight(element) })
      const row = rows.find(row => row.page.id === currentPage)
      if (row) anchor.current = { id: row.page.id, offset: 0, x: row.page.width / 2, side: 0, viewX: area.width / 2, viewY: fitHeight ? 28 : 0 }
      onFitHeightChange(!fitHeight)
    }} />}
  </div>
}
