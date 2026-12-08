import type { ReactNode } from 'react'
import { PageTurnButton, type PageRange } from './PageNavigation'
import type { Page } from './types'
import './floating-page-navigation.css'

export function FloatingPageNavigation({ pages, current, range, onGo, children }: {
  pages: Page[]; current: string; range: PageRange; onGo: (id: string, direction?: -1 | 1) => void; children?: ReactNode;
}) {
  return <>
    {children && <nav className="pl-floating-next-project" aria-label="篇章導覽">{children}</nav>}
    <nav className="pl-floating-page-navigation" aria-label="快速翻頁">
      <PageTurnButton pages={pages} current={current} range={range} direction={-1} onGo={onGo} vertical />
      <PageTurnButton pages={pages} current={current} range={range} direction={1} onGo={onGo} vertical />
    </nav>
  </>
}
