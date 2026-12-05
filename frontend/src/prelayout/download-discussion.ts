import { projectPath } from './api'
import { ProjectExportGuard } from './export-guard'

function safeProjectName(name: string): string {
  const safe = Array.from(name).map(char => char.charCodeAt(0) < 32 || '<>:"/\\|?*'.includes(char) ? '_' : char).join('').trim().slice(0, 120)
  return safe || '項目'
}

export function discussionFilename(name: string): string {
  return `${safeProjectName(name)}_疑問記錄.md`
}

async function downloadFile(projectId: string, endpoint: string, filename: string, mediaPattern: RegExp, format: string, assertCurrent?: () => void): Promise<void> {
  const response = await fetch(`${projectPath(projectId)}/export/${endpoint}`, { cache: 'no-store' })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : `導出失敗（${response.status}）`)
  }
  const media = response.headers.get('Content-Type') || ''
  if (!mediaPattern.test(media)) throw new Error(`伺服器未返回 ${format} 文件，請確認應用版本已更新。`)
  const file = await response.blob()
  assertCurrent?.()
  const url = URL.createObjectURL(file)
  const link = document.createElement('a')
  link.href = url; link.download = filename
  document.body.appendChild(link)
  try { link.click() } finally { link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000) }
}

function downloadProject(projectId: string, endpoint: string, filename: string, flush: () => Promise<boolean>, guard: ProjectExportGuard, mediaPattern: RegExp, format: string): Promise<void> {
  return guard.run(flush, assertCurrent => downloadFile(projectId, endpoint, filename, mediaPattern, format, assertCurrent))
}

export function downloadDiscussion(project: { id: string; name: string }, flush: () => Promise<boolean>, guard = new ProjectExportGuard()): Promise<void> {
  return downloadProject(project.id, 'discussion', discussionFilename(project.name), flush, guard, /^text\/(markdown|plain)(;|$)/i, 'Markdown')
}

export function downloadMeo(project: { id: string; name: string }, flush: () => Promise<boolean>, guard: ProjectExportGuard): Promise<void> {
  const filename = `${safeProjectName(project.name)}_Meo.json`
  return downloadProject(project.id, 'bt', filename, flush, guard, /^application\/json(;|$)/i, 'JSON')
}

export function downloadOcr(project: { id: string; name: string }, format: 'lp' | 'meo'): Promise<void> {
  const name = safeProjectName(project.name)
  return format === 'lp'
    ? downloadFile(project.id, 'ocr-lp', `${name}_OCR_LP.txt`, /^text\/plain(;|$)/i, 'LabelPlus TXT')
    : downloadFile(project.id, 'ocr-meo', `${name}_OCR_Meo.json`, /^application\/json(;|$)/i, 'JSON')
}

export function downloadOfflineProject(project: { id: string; name: string }, flush: () => Promise<boolean>, guard: ProjectExportGuard): Promise<void> {
  return downloadProject(project.id, 'offline', `${safeProjectName(project.name)}_離線編輯.zip`, flush, guard, /^application\/zip(;|$)/i, 'ZIP')
}
