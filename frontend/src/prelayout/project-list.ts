import type { Project } from './types'

const nameOrder = new Intl.Collator('zh-Hant', { numeric: true, sensitivity: 'base' })

export function projectList(projects: Project[], query: string) {
  const keyword = query.trim().toLocaleLowerCase()
  return projects.filter(project => project.name.toLocaleLowerCase().includes(keyword))
    .sort((a, b) => nameOrder.compare(a.name, b.name) || a.id.localeCompare(b.id))
}

export function nextProjectInList(projects: Project[], current: Project, query: string) {
  const listed = projectList([...projects.filter(project => project.id !== current.id), current], query)
  const index = listed.findIndex(project => project.id === current.id)
  return index < 0 ? undefined : listed[index + 1]
}
