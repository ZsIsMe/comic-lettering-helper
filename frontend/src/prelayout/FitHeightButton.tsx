import { ColumnHeightOutlined } from '@ant-design/icons'
import { Button } from 'antd'
import './fit-height-button.css'

export function FitHeightButton({ active, onClick }: { active: boolean; onClick: () => void }) {
  const label = active ? '恢復縮放' : '適合螢幕高度'
  return <Button className="pl-fit-height-button" icon={<ColumnHeightOutlined aria-hidden="true" />}
    type={active ? 'primary' : 'default'} aria-pressed={active} onClick={onClick}>{label}</Button>
}
