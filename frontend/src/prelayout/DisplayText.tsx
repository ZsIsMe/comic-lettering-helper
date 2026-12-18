import { AnnotationLayer } from './AnnotationLayer'
import { reflowAnnotations } from './annotations'
import { annotationLines } from './annotation-layout'
import type { Item } from './types'
import { displayRuns, runStyle } from './display-runs'

function runs(text: string, orientation: Item['orientation']) {
  return displayRuns(text, orientation).map((run, index) => {
    const style = runStyle(run)
    return style ? <span key={index} style={style}>{run.text}</span> : run.text
  })
}

export function DisplayText({ text, orientation, item }: Pick<Item, 'text' | 'orientation'> & { item?: Item }) {
  const lines = item && annotationLines(text, reflowAnnotations(item, text))
  if (!item || !lines?.length) return <>{runs(text, orientation)}</>
  return <>{lines.map((line, i) => <div key={i} style={{ paddingBlockStart: line.padding + 'em' }}>
    {runs(line.text, orientation)}
  </div>)}<AnnotationLayer item={item} lines={lines} /></>
}
