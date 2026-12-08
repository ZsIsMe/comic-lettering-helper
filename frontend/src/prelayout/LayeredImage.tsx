import { useEffect, useState, type CSSProperties } from 'react'
import type { LayerOptions } from './api'
import { useLayeredPreview, type LayerSources } from './layered-preview'
import type { Page } from './types'

export function LayeredImage({ project, page, clean, options = {}, interacting = false, className = 'pl-background', style,
  errorScale = 1, tile = false, sources, fallback }: { project: string; page: Page; clean: boolean; options?: LayerOptions; interacting?: boolean;
  fallback?: ReturnType<typeof useLayeredPreview>;
  className?: string; style?: CSSProperties; errorScale?: number; tile?: boolean; sources?: LayerSources }) {
  const [retry, setRetry] = useState(0)
  const layers = useLayeredPreview(project, page, clean, options, interacting, retry, sources)
  const displayed = layers.ready || !fallback?.ready ? layers : fallback
  const pending = layers.pending ?? !layers.ready
  const [started, setStarted] = useState(false)
  useEffect(() => { const timer = setTimeout(() => setStarted(true), 1000); return () => clearTimeout(timer) }, [])
  return <>
    {pending && <span data-layer-pending hidden />}
    {displayed.ready && <>
      <img className={className} data-layer="original" data-tile={tile || undefined} data-preview-ready="true" data-background-kind={displayed.hasOverlay ? 'clean' : 'original'} src={displayed.source.url} draggable={false} alt={page.name} width={page.width} height={page.height} style={style} />
      {displayed.hasOverlay && <img className={`${className} pl-repair-layer`} data-layer="overlay" data-tile={tile || undefined} data-preview-ready="true" src={displayed.overlay.url} draggable={false} alt="" width={page.width} height={page.height} style={style} />}
    </>}
    {(pending && ((!displayed.ready && started) || layers.error)) && <div className="pl-image-error" data-preview-ready="false" style={{ transform: `scale(${errorScale})`, transformOrigin: 'top left' }}>
      {layers.error || '圖片載入中…'} {layers.error && <button onClick={event => { event.stopPropagation(); setRetry(value => value + 1) }}>重試圖片</button>}
    </div>}
  </>
}
