import { useEffect, useState } from 'react'
import { Modal } from 'antd'
import { LayeredImage } from './LayeredImage'
import { baseLayerOptions } from './layered-preview'
import { candidateSheetScales, textStyle, type TextRect } from './layout-review'
import type { Item, PageData } from './types'
import './layout-review.css'
import { DisplayText } from './DisplayText'

type View = 'before' | 'original' | 'edited' | 'detail'
type Props = {
  reviewId?: string; project: string; before: PageData; after: PageData; regions: number[][]; view: View
  includeOriginal: boolean; region?: number; clean?: boolean; onClose: () => void
}

function ReviewPanel({ project, page, region, scale, mode, cleanBackground, title, compact = false }: { project: string; page: PageData; region: number[]; scale: number; mode: Exclude<View, 'detail'>; cleanBackground: boolean; title?: string; compact?: boolean }) {
  const [x1, y1, x2, y2] = region
  const width = x2 - x1, height = y2 - y1
  const clean = mode !== 'original' && cleanBackground && !!page.clean
  const bounded = baseLayerOptions(page, 3072).edge !== undefined
  const options = bounded ? { edge: 3072, region: { x: x1, y: y1, width, height } } : {}
  const label = title ?? (mode === 'before' ? '修改前' : mode === 'edited' ? '修改後' : '原圖')
  return <section className="pl-review-panel" aria-label={label} style={compact ? { width: width * scale } : undefined}>
    <h3>{label}</h3>
    <div className="pl-review-crop" style={{ width: width * scale, height: height * scale }}>
      <div className="pl-review-scene pl-shell" style={{ width, height, transform: `scale(${scale})` }}>
        <LayeredImage project={project} page={page} clean={clean} className="pl-review-image" options={options} errorScale={1 / scale} style={{ left: bounded ? 0 : -x1, top: bounded ? 0 : -y1, width: bounded ? width : page.width, height: bounded ? height : page.height, right: 'auto', bottom: 'auto' }} />
        {mode !== 'original' && page.items.map((item: Item) => <div key={item._id} className="pl-text pl-review-text" style={{ ...textStyle(item, page), left: item.x * page.width - x1, top: item.y * page.height - y1 }}>{<DisplayText item={item} text={item.text} orientation={item.orientation} />}</div>)}
      </div>
    </div>
    {!compact && <p>{x1}, {y1} → {x2}, {y2} · 原圖像素</p>}
  </section>
}

export type CandidateReviewGroup = { label: string; region: TextRect; candidates: { label: string; page: PageData; risks: string[]; new_risks: string[] }[] }
export type CandidateReviewData = { reviewId: string; pageId: string; version: number; before: PageData; groups: CandidateReviewGroup[] }

export function CandidateReview({ reviewId, project, before, groups, onClose }: CandidateReviewData & { project: string; onClose: () => void }) {
  const [viewport, setViewport] = useState(() => ({ width: window.innerWidth, height: window.innerHeight }))
  const [opened, setOpened] = useState(false)
  useEffect(() => {
    const resize = () => setViewport({ width: window.innerWidth, height: window.innerHeight })
    window.addEventListener('resize', resize)
    return () => window.removeEventListener('resize', resize)
  }, [])
  const width = Math.max(1, viewport.width * .96 - 48)
  const height = Math.max(1, viewport.height - 136)
  const scales = candidateSheetScales(groups, width, height)
  return <Modal className={`pl-review-modal pl-candidate-modal pl-review-${reviewId}`} open onCancel={onClose} footer={null}
    width="96vw" style={{ top: 12 }} title="排版候選接觸表" destroyOnHidden afterOpenChange={setOpened}>
    <div className="pl-candidate-sheet" data-preview-id={reviewId} data-open={opened}>
      {groups.map((group, index) => <section className="pl-candidate-group" key={group.label} data-group-label={group.label} data-scale={scales[index]}>
        <h2>{group.label}</h2>
        <div className="pl-candidate-panels">
          <ReviewPanel project={project} page={before} region={group.region} scale={scales[index]} mode="original" cleanBackground={false} compact />
          <ReviewPanel project={project} page={before} region={group.region} scale={scales[index]} mode="edited" cleanBackground title="現況" compact />
          {group.candidates.map(candidate => <ReviewPanel key={candidate.label} project={project} page={candidate.page} region={group.region}
            scale={scales[index]} mode="edited" cleanBackground title={candidate.label} compact />)}
        </div>
      </section>)}
    </div>
  </Modal>
}

export function LayoutReview({ reviewId, project, before, after, regions, view, includeOriginal, region = 0, clean = true, onClose }: Props) {
  const [selected, setSelected] = useState(region)
  useEffect(() => setSelected(region), [region, regions])
  const modes: Exclude<View, 'detail'>[] = view === 'detail' ? includeOriginal ? ['original', 'before', 'edited'] : ['before', 'edited'] : [view]
  const raw = regions[Math.max(0, Math.min(selected, regions.length - 1))]
  const box = raw && [Math.max(0, Math.floor(raw[0])), Math.max(0, Math.floor(raw[1])), Math.min(after.width, Math.ceil(raw[2])), Math.min(after.height, Math.ceil(raw[3]))]
  const valid = box && box.length === 4 && box.every(Number.isFinite) && box[2] > box[0] && box[3] > box[1]
  const width = valid ? box[2] - box[0] : 1, height = valid ? box[3] - box[1] : 1
  const availableWidth = typeof window === 'undefined' ? 1000 : Math.min(window.innerWidth * .92, 1400)
  const availableHeight = typeof window === 'undefined' ? 700 : window.innerHeight * .68
  const scale = Math.min(1.5, Math.max(.1, (availableWidth - modes.length * 32 - 48) / modes.length / width), Math.max(.1, availableHeight / height))
  return <Modal className={`pl-review-modal pl-review-${reviewId}`} open onCancel={onClose} footer={null} width="min(96vw, 1480px)" title="局部排版對比" destroyOnHidden>
    {regions.length > 1 && <div className="pl-review-nav">
      <button type="button" disabled={selected <= 0} onClick={() => setSelected(value => value - 1)}>上一區</button>
      <span>區域 {selected + 1}／{regions.length}</span>
      <button type="button" disabled={selected >= regions.length - 1} onClick={() => setSelected(value => value + 1)}>下一區</button>
    </div>}
    {valid ? <div className="pl-review-panels">{modes.map(mode => <ReviewPanel key={mode} project={project} page={mode === 'before' ? before : after} region={box} scale={scale} mode={mode} cleanBackground={clean} />)}</div> : <p>目前沒有可對比的修改區域。</p>}
  </Modal>
}
