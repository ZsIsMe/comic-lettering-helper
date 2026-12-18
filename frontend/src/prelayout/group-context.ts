import { createContext, useContext } from 'react'
import { groupColor } from './group-colors'
import type { Group } from './types'

export const GroupContext = createContext<readonly Group[]>([])

export function useGroupColor(index: number | undefined, name: string) {
  const groups = useContext(GroupContext)
  if (index === undefined) return undefined
  const group = groups[index]
  return group?.font_file && (!name || group.name === name) && typeof group.color === 'string' && /^[a-f0-9]{6}$/i.test(group.color)
    ? '#' + group.color : groupColor(index)
}
