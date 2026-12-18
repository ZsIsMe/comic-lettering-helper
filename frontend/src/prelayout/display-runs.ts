import type { Item } from './types'
import { displayText } from './display-text'

type DisplayRun = { text: string; upright: boolean; symbol?: true }

// Shape each complete full-width command independently. WebKit otherwise
// splits the backslash from its letters after Han text. Prefer long forms.
const symbolCommand = /＼(?:ｍ[１２]|ｈ[１２]|ｚｚ?|ｘｘ?|ｃｃ?)/
const verticalParts = new RegExp(`([“”]+|${symbolCommand.source})`)
const horizontalParts = new RegExp(`(${symbolCommand.source})`)

export function symbolCommands(text: string) {
  return text.match(new RegExp(symbolCommand.source, 'g')) ?? []
}

export function displayRuns(text: string, orientation: Item['orientation']): DisplayRun[] {
  const displayed = displayText(text) || '\u200b'
  const vertical = orientation === 'vertical'
  return displayed.split(vertical ? verticalParts : horizontalParts).filter(Boolean).map(text =>
    symbolCommand.test(text) ? { text, upright: false, symbol: true } : { text, upright: vertical && /^[“”]+$/.test(text) })
}

export function runStyle(run: DisplayRun) {
  if (run.symbol) return { display: 'inline-block' } as const
  if (run.upright) return { textOrientation: 'upright' } as const
}

/** Shared by hidden measurements; no transformed text is written back to items. */
export function setDisplayText(node: HTMLElement, text: string, orientation: Item['orientation']) {
  const runs = displayRuns(text, orientation)
  if (!runs.some(runStyle)) { node.textContent = runs[0].text; return }
  node.textContent = ''
  for (const run of runs) {
    const style = runStyle(run)
    if (!style) node.appendChild(document.createTextNode(run.text))
    else {
      const span = document.createElement('span')
      Object.assign(span.style, style)
      span.textContent = run.text
      node.appendChild(span)
    }
  }
}
