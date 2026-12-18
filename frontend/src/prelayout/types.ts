import type { Annotation } from './annotations'

export type Item = {
  customStyles?: { annotations?: Annotation[]; [key: string]: unknown };
  _id: string; text: string; x: number; y: number; 'font-size': number; rotation: number;
  orientation: 'vertical' | 'horizontal'; color: string; 'stroke-color': string; 'stroke-weight': number;
  font?: string; xyxy_pixel?: number[]; index?: number; groupId?: number; match_status?: string; need_inpaint?: boolean;
  [key: string]: unknown;
}
export type Page = { id: string; name: string; width: number; height: number; revision: number; reviewed_revision?: number; sha256: string; clean: string | null; clean_kind?: 'uploaded' | 'inpainted' }
export type Measure = { xyxy_pixel?: number[]; center_normalized?: number[]; font_size?: number; orientation?: string; text_color?: string; text_has_stroke?: boolean; [key: string]: unknown }
export type CharacterBox = { bbox: number[]; width: number; height: number; estimated_font_size?: number; calculated_font_size?: number; source_block_index: number; line_index: number; character_index: number }
export type PageData = Page & { items: Item[]; measure: Measure[]; character_boxes?: CharacterBox[];
  line_break_suggestions?: Record<string, { original_text: string; source_line_count: number; candidates: { line_count: number; text: string }[] }> }
export type Group = { name: string; font?: string; [key: string]: unknown }
export type Project = { id: string; name: string; updated_at: string; revision: number; pages: Page[]; detection_id: string | null; template?: { groupList?: Group[]; [key: string]: unknown } }
export type Availability = { methods: Record<string, boolean>; assets: Record<string, boolean>; display_font_available?: boolean; display_font_custom?: boolean; font_version?: string; runtime: boolean; device?: string; gpu_owner: string | null }
export type Detection = { id: string; state: string; device?: string; message?: string; options?: { method?: string }; progress?: { completed: number; total: number; stage: string } }
export function uuid(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  // LAN HTTP pages still provide getRandomValues, while randomUUID requires a secure context.
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}
export const uid = () => `t_${uuid().replaceAll('-', '')}`
export const activeDetection = (task: Detection | null) => !!task && ['queued', 'validating', 'detecting', 'aligning', 'measuring', 'previewing', 'calibrating', 'publishing', 'cancelling', 'recovery_required'].includes(task.state)
