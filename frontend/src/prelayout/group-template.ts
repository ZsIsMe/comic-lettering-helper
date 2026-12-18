import { groupNameKey, parseGroupImport } from './group-import'
import type { Group } from './types'

export function prepareGroupTemplate(value: unknown, previous: Group[]) {
  const parsed = parseGroupImport(value)
  if (!parsed.length) throw new Error('分組範本不可為空。')
  const source = value as { groupList?: Group[]; template?: { groupList: Group[] } }
  const raw = source.groupList ?? source.template!.groupList
  const targets = new Map<string, number>()
  const groupList = parsed.map(({ name, font }, index) => {
    const { color, font_file, aliases = [] } = raw[index]
    if (!font || typeof color !== 'string' || !/^#?[a-f0-9]{6}$/i.test(color) ||
        typeof font_file !== 'string' || !font_file.trim() || !Array.isArray(aliases)) {
      throw new Error(`「${name}」需要字體、字體檔名及六位色碼。`)
    }
    for (const label of [name, ...aliases]) {
      if (typeof label !== 'string' || !label.trim() || targets.has(groupNameKey(label))) throw new Error('分組名稱或別名無效或重複。')
      targets.set(groupNameKey(label), index)
    }
    return { name, font, font_file, color: color.replace(/^#/, '').toUpperCase() }
  })
  const mapping: Record<string, number> = {}
  previous.forEach(({ name }, i) => {
    const target = targets.get(groupNameKey(name))
    if (target !== undefined) mapping[i] = target
  })
  return { groupList, mapping }
}
