import type { Item } from './types'
import { displayRuns, runStyle } from './display-runs'

export function DisplayText({ text, orientation }: Pick<Item, 'text' | 'orientation'>) {
  return <>{displayRuns(text, orientation).map((run, index) => {
    const style = runStyle(run)
    return style ? <span key={index} style={style}>{run.text}</span> : run.text
  })}</>
}
