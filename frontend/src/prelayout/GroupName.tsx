import { useGroupColor } from './group-context'

export function GroupName({ name, index }: { name: string; index: number }) {
  const color = useGroupColor(index, name)
  return <span className="pl-group-name"><span className="pl-group-square" aria-hidden="true" style={{ color }}>■</span>{name}</span>
}
