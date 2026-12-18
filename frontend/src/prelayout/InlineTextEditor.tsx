import { useId, useLayoutEffect, useRef, useState } from 'react'
import type { Item } from './types'
import type { EditorState } from './editor-state'
import { moveVerticalCaret, resetVerticalCaret } from './caret-navigation'
import { readEditableText } from './editable-text'
import { splitAnnotations, splitTextItem, splitTextParts, type TextBounds } from './split-text'
import { annotationLines, eligible } from './annotation-layout'
import { AnnotationLayer } from './AnnotationLayer'
import { reflowAnnotations, updateAnnotation, withAnnotations, type Annotation } from './annotations'
import { setMeasuredText } from './layout-review'
import { symbolCommands } from './display-runs'

function editableLines(document: Document, text: string) {
  return text.split('\n').map(text => {
    const line = document.createElement('div')
    line.append(text ? document.createTextNode(text) : document.createElement('br'))
    return line
  })
}

function caretAtPoint(node: HTMLElement, { x, y }: { x: number; y: number }) {
  const document = node.ownerDocument as Document & {
    caretPositionFromPoint?: (x: number, y: number) => { offsetNode: Node; offset: number } | null;
  }
  const position = document.caretPositionFromPoint?.(x, y)
  if (position && node.contains(position.offsetNode)) return { node: position.offsetNode, offset: position.offset }
  const range = document.caretRangeFromPoint?.(x, y)
  if (range && node.contains(range.startContainer)) return { node: range.startContainer, offset: range.startOffset }
}

// The browser owns this DOM while typing, including its selection and IME range.
// Never reconcile editable children on React renders or during composition.
export function InlineTextEditor({ item, page, controller, point, onFinish, pageWidth, scale, onSplit }: {
  item: Item; page: string; controller: EditorState;
  point: { x: number; y: number }; onFinish: () => void; pageWidth: number; scale: number;
  onSplit: (ids: string[]) => void;
}) {
  const element = useRef<HTMLDivElement>(null)
  const initial = useRef({ item, point, onFinish, pageWidth, onSplit })
  const composing = useRef(false)
  const lifetime = useRef({ generation: 0 })
  const finish = useRef<(cancel?: boolean, focusPage?: boolean) => void>(() => {})
  const changed = useRef<() => void>(() => {})
  const insertQuotes = useRef<() => void>(() => {})
  const split = useRef<() => void>(() => {})
  const savedSelection = useRef<[number, number] | null>(null)
  const [symbols, setSymbols] = useState(() => symbolCommands(item.text).join(''))
  const [canAnnotate, setCanAnnotate] = useState(false)
  const [draftText, setDraftText] = useState(item.text)
  const [note, setNote] = useState<{ start: number; end: number; value: string } | null>(null)
  const annotate = useRef<(type: 'emphasis' | 'ruby') => void>(() => {})
  const applied = useRef<Annotation[] | null>(null)
  const [canSplit, setCanSplit] = useState(false)

  useLayoutEffect(() => {
    const node = element.current!
    const document = node.ownerDocument
    const token = lifetime.current
    const currentGeneration = ++token.generation
    const { item: original, point, onFinish } = initial.current
    const originalText = original.text.replace(/\r\n?/g, '\n')
    const read = () => readEditableText(node).text
    const selectionOffsets = (map?: ReturnType<typeof readEditableText>): [number, number] | null => {
      const selection = document.getSelection()
      if (!selection?.anchorNode || !selection.focusNode || !node.contains(selection.anchorNode) || !node.contains(selection.focusNode)) return null
      map ??= readEditableText(node)
      return [map.offsetAt(selection.anchorNode, selection.anchorOffset), map.offsetAt(selection.focusNode, selection.focusOffset)]
    }
    const validSelection = (offsets: [number, number] | null) => {
      if (!offsets) return false
      const text = read(), start = Math.min(...offsets), end = Math.max(...offsets)
      return start !== end && !!text.slice(start, end).trim() && text.slice(0, start).length + text.slice(end).length > 0
    }
    const inspectSelection = () => {
      const offsets = composing.current ? null : selectionOffsets()
      setCanSplit(validSelection(offsets))
      setCanAnnotate(!!offsets && eligible(read().slice(Math.min(...offsets), Math.max(...offsets))))
    }
    document.addEventListener('selectionchange', inspectSelection)
    let ended = false
    let lastText = original.text
    let hasNativeEdit = false, restoringUndoGroup = false
    node.replaceChildren(...editableLines(document, originalText))
    const session = controller.beginTextDraft(page, () => finish.current())
    finish.current = (cancel = false, focusPage = false) => {
      if (ended) return
      ended = true
      const text = node.isConnected ? read() : lastText
      session.end()
      const state = controller.pages.get(page)
      if (!cancel && (text !== original.text || applied.current) && state?.data.items.some(value => value._id === original._id)) {
        controller.edit(page, state.data.items.map(value => {
          if (value._id !== original._id) return value
          const next = { ...value, text, match_status: 'manual' }
          return applied.current ? withAnnotations(next, applied.current) : next
        }))
      }
      if (focusPage) node.closest<HTMLElement>('.pl-viewport')?.focus({ preventScroll: true })
      onFinish()
    }
    changed.current = () => {
      if (restoringUndoGroup) return
      lastText = read()
      setDraftText(lastText)
      if (!composing.current) setSymbols(symbolCommands(lastText).join(''))
      session.change(lastText !== original.text)
    }
    const recordNativeEdit = (event: Event) => {
      if (event.isTrusted) hasNativeEdit = true
    }
    const navigator = document.defaultView?.navigator
    const separateUndoGroup = (map: ReturnType<typeof readEditableText>) => {
      // WebKit can join a scripted edit to earlier typing. Replaying this
      // editor's native step first closes that group without changing the text.
      if (navigator?.vendor !== 'Apple Computer, Inc.' || !hasNativeEdit || map.text === originalText
        || !document.execCommand || !document.queryCommandEnabled?.('undo')) return map
      restoringUndoGroup = true
      try {
        if (document.execCommand('undo')) document.execCommand('redo')
      } finally {
        restoringUndoGroup = false
      }
      const restored = readEditableText(node)
      if (restored.text === map.text) return restored
      node.replaceChildren(...editableLines(document, map.text))
      return readEditableText(node)
    }
    const selectOffsets = (map: ReturnType<typeof readEditableText>, start: number, end = start) => {
      const anchor = map.pointAt(start), focus = map.pointAt(end)
      document.getSelection()?.setBaseAndExtent(anchor.node, anchor.offset, focus.node, focus.offset)
    }
    const replaceSelection = (
      text: string, command: 'insertText' | 'insertParagraph' | 'insertHTML',
      map: ReturnType<typeof readEditableText>, start: number, end: number,
    ) => {
      const html = command === 'insertHTML' ? document.createElement('div') : null
      html?.append(...editableLines(document, text))
      if (document.execCommand?.(command, false, html?.innerHTML ?? text)) return

      node.replaceChildren(...editableLines(document, map.text.slice(0, start) + text + map.text.slice(end)))
      selectOffsets(readEditableText(node), start + text.length)
      resetVerticalCaret(node)
      changed.current()
    }
    // A trailing empty line already gives the native editor a DIV to retain.
    const needsFirstBlock = (text: string, start: number, end: number) =>
      start === 0 && end === text.length && start !== end && !text.endsWith('\n')
    const replaceWithPlainText = (text: string, map: ReturnType<typeof readEditableText>, start: number, end: number) => {
      // Native insertText preserves undo, but a full replacement beginning
      // with a newline leaves the first BR outside its block.
      const command = needsFirstBlock(map.text, start, end) && text.startsWith('\n') ? 'insertHTML' : 'insertText'
      replaceSelection(text, command, map, start, end)
    }
    const beforeInput = (event: InputEvent) => {
      if (composing.current || event.isComposing) return
      const { inputType } = event
      if (inputType.startsWith('format') || ['insertOrderedList', 'insertUnorderedList', 'insertHorizontalRule', 'insertLink'].includes(inputType)) {
        event.preventDefault()
        return
      }
      const lineBreak = inputType === 'insertLineBreak'
      const paragraph = inputType === 'insertParagraph'
      const deleting = inputType.startsWith('delete')
      if (!lineBreak && !paragraph && !deleting) return
      if (paragraph && document.getSelection()?.isCollapsed) return
      let map = readEditableText(node)
      const offsets = selectionOffsets(map)
      if (!offsets) return
      let start = Math.min(...offsets), end = Math.max(...offsets)
      const collapsedDeletion = deleting && start === end
      if (collapsedDeletion) {
        if (!map.text || map.text.endsWith('\n')) return
        const target = event.getTargetRanges?.()[0]
        if (target) {
          if (!node.contains(target.startContainer) || !node.contains(target.endContainer)) return
          start = map.offsetAt(target.startContainer, target.startOffset)
          end = map.offsetAt(target.endContainer, target.endOffset)
        } else {
          // Without a target range, a directional deletion at the edge of a
          // single code point is the only case we can infer with certainty.
          const towardText = (start === 0 && inputType.endsWith('Forward'))
            || (end === map.text.length && inputType.endsWith('Backward'))
          if (!towardText || [...map.text].length !== 1) return
          start = 0
          end = map.text.length
        }
      }
      const preserveFirstBlock = needsFirstBlock(map.text, start, end)
      if (!lineBreak && !preserveFirstBlock) return
      event.preventDefault()
      if (collapsedDeletion) {
        map = separateUndoGroup(map)
        selectOffsets(map, start, end)
      }
      // Replacing the whole selection natively leaves an unwrapped BR, which
      // the browser later turns into a bare first line or an inline break.
      replaceSelection(deleting ? '' : '\n', preserveFirstBlock ? 'insertHTML' : 'insertParagraph', map, start, end)
    }
    const insertPlainText = (value: string) => {
      if (composing.current || !value) return
      const map = readEditableText(node)
      const offsets = selectionOffsets(map)
      if (!offsets) return
      const start = Math.min(...offsets), end = Math.max(...offsets)
      const text = value.replace(/\r\n?/g, '\n')
      replaceWithPlainText(text, map, start, end)
    }
    const paste = (event: ClipboardEvent) => {
      event.preventDefault()
      insertPlainText(event.clipboardData?.getData('text/plain') || '')
    }
    let dragged: { start: number; end: number; original: string } | undefined
    const dragStart = () => {
      dragged = undefined
      if (composing.current) return
      const map = readEditableText(node), offsets = selectionOffsets(map)
      if (!offsets || offsets[0] === offsets[1]) return
      dragged = { start: Math.min(...offsets), end: Math.max(...offsets), original: map.text }
    }
    const dragEnd = () => { dragged = undefined }
    const mac = /Mac|iPhone|iPad|iPod/.test(navigator?.platform ?? '')
    const copyDrag = (event: DragEvent) => event.dataTransfer?.dropEffect === 'copy' || (mac ? event.altKey : event.ctrlKey)
    const dragOver = (event: DragEvent) => {
      const data = event.dataTransfer
      if (composing.current || !data?.types.includes('text/plain')) return
      event.preventDefault()
      if (dragged) data.dropEffect = copyDrag(event) ? 'copy' : 'move'
    }
    const drop = (event: DragEvent) => {
      event.preventDefault()
      if (composing.current) return
      const caret = caretAtPoint(node, { x: event.clientX, y: event.clientY })
      if (!caret) return
      const map = readEditableText(node)
      const destination = map.offsetAt(caret.node, caret.offset)
      const source = dragged
      dragged = undefined
      if (source && source.original !== map.text) return
      const copy = copyDrag(event)
      const text = source ? map.text.slice(source.start, source.end) : event.dataTransfer?.getData('text/plain')
      if (!text) return
      if (source && !copy && destination >= source.start && destination <= source.end) return
      node.focus({ preventScroll: true })
      if (!source || copy) {
        selectOffsets(map, destination)
        replaceWithPlainText(text.replace(/\r\n?/g, '\n'), map, destination, destination)
        return
      }
      // Rotate the affected span in a single native edit so undo restores the move.
      const before = destination < source.start
      const start = before ? destination : source.start, end = before ? source.end : destination
      const replacement = before ? text + map.text.slice(destination, source.start) : map.text.slice(source.end, destination) + text
      const current = separateUndoGroup(map)
      selectOffsets(current, start, end)
      replaceWithPlainText(replacement, current, start, end)
      selectOffsets(readEditableText(node), before ? destination + text.length : destination)
    }
    // React's onBeforeInput does not expose all native input types.
    node.addEventListener('beforeinput', beforeInput)
    node.addEventListener('input', recordNativeEdit)
    node.addEventListener('paste', paste)
    node.addEventListener('dragstart', dragStart)
    node.addEventListener('dragover', dragOver)
    node.addEventListener('dragend', dragEnd)
    node.addEventListener('drop', drop)
    const measure = (text: string, marks: Annotation[]): TextBounds => {
      const probe = node.cloneNode(false) as HTMLElement
      const computed = getComputedStyle(node)
      probe.removeAttribute('contenteditable'); probe.removeAttribute('role'); probe.removeAttribute('aria-label')
      probe.removeAttribute('id')
      setMeasuredText(probe, withAnnotations({ ...original, text }, marks))
      Object.assign(probe.style, {
        position: 'fixed', left: '-10000px', top: '0', visibility: 'hidden', pointerEvents: 'none', transform: 'none',
        width: 'max-content', height: 'max-content', font: computed.font, fontFamily: computed.fontFamily,
        fontSize: computed.fontSize, fontWeight: computed.fontWeight, lineHeight: computed.lineHeight,
        letterSpacing: computed.letterSpacing, writingMode: computed.writingMode, whiteSpace: 'pre',
        fontVariantLigatures: computed.fontVariantLigatures, fontFeatureSettings: computed.fontFeatureSettings,
      })
      document.body.append(probe)
      const bounds = probe.getBoundingClientRect()
      probe.remove()
      const stroke = Math.max(0, original['stroke-weight']) * 2
      return { width: bounds.width + stroke, height: bounds.height + stroke }
    }
    insertQuotes.current = () => {
      if (ended || composing.current) return
      const offsets = savedSelection.current || selectionOffsets()
      savedSelection.current = null
      if (!offsets) return
      const start = Math.min(...offsets), end = Math.max(...offsets)
      const map = separateUndoGroup(readEditableText(node))
      selectOffsets(map, start, end)
      replaceWithPlainText(`〝${map.text.slice(start, end)}〞`, map, start, end)
      selectOffsets(readEditableText(node), start === end ? start + 1 : end + 2)
      resetVerticalCaret(node)
    }
    annotate.current = type => {
      const offsets = savedSelection.current || selectionOffsets()
      savedSelection.current = null
      if (ended || composing.current || !offsets) return
      const text = read()
      let start = Math.min(...offsets), end = Math.max(...offsets)
      if (!text.slice(start, end).trim()) return
      const marks = reflowAnnotations(original, text)
      if (type === 'emphasis') {
        applied.current = updateAnnotation(marks, start, end)
        finish.current(false, true)
        return
      }
      const existing = marks.find(a => a.type === 'ruby' && a.start < end && a.end > start)
      if (existing?.type === 'ruby') {
        start = existing.start
        end = existing.end
      }
      setDraftText(text)
      setNote({ start, end, value: existing?.type === 'ruby' ? existing.text : '' })
    }
    split.current = () => {
      if (ended || composing.current) return
      const offsets = savedSelection.current || selectionOffsets()
      savedSelection.current = null
      if (!validSelection(offsets)) return
      const text = read(), start = Math.min(...offsets!), end = Math.max(...offsets!)
      const parts = splitTextParts(text, start, end)
      if (!parts) return
      const state = controller.pages.get(page)
      if (!state) return
      const { kept, moved } = splitAnnotations(original, text, parts)
      const result = splitTextItem(state.data.items, original._id, text, start, end, initial.current.pageWidth, {
        remainder: measure(parts.remainder, kept), selected: measure(parts.selectedText, moved),
      })
      if (!result) return
      ended = true; session.end()
      const draftItems = state.data.items.map(value => value._id === original._id ? withAnnotations({ ...value, text, match_status: 'manual' }, reflowAnnotations(value, text)) : value)
      controller.edit(page, result.items, true, undefined, false, draftItems)
      initial.current.onSplit([result.originalId, result.newId])
      node.closest<HTMLElement>('.pl-viewport')?.focus({ preventScroll: true })
      onFinish()
    }
    node.focus({ preventScroll: true })
    // Native hit testing also handles vertical text, scene scaling and rotation.
    const map = readEditableText(node)
    const hit = caretAtPoint(node, point)
    const caret = map.pointAt(hit ? map.offsetAt(hit.node, hit.offset) : map.text.length)
    document.getSelection()?.setPosition(caret.node, caret.offset)
    const finishSession = finish.current
    return () => {
      document.removeEventListener('selectionchange', inspectSelection)
      node.removeEventListener('beforeinput', beforeInput)
      node.removeEventListener('input', recordNativeEdit)
      node.removeEventListener('paste', paste)
      node.removeEventListener('dragstart', dragStart)
      node.removeEventListener('dragover', dragOver)
      node.removeEventListener('dragend', dragEnd)
      node.removeEventListener('drop', drop)
      session.end()
      // React StrictMode replays effects without leaving the editor.
      queueMicrotask(() => { if (token.generation === currentGeneration) finishSession() })
    }
  }, [controller, page])

  // The page clips its contents. Keep the controls inside its visible area
  // even when the selected frame sits against the right or bottom edge.
  const controls = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const panel = controls.current, owner = element.current?.parentElement
    const page = owner?.closest('.pl-page')?.getBoundingClientRect()
    if (!panel || !page || !owner) return
    const viewport = owner.closest('.pl-viewport')?.getBoundingClientRect() || page
    const right = Math.min(page.right, viewport.right) - 4
    const left = Math.max(page.left, viewport.left) + 4
    const top = Math.max(page.top, viewport.top) + 4
    const bottom = Math.min(page.bottom, viewport.bottom) - 4
    const box = panel.getBoundingClientRect()
    const x = box.right > right ? owner.getBoundingClientRect().left - 9 - box.width : box.left
    const dx = Math.max(left, Math.min(x, right - box.width)) - box.left
    const dy = Math.max(top, Math.min(box.top, bottom - box.height)) - box.top
    const base = panel.style.transform
    panel.style.transform += ` translate(${dx / scale}px,${dy / scale}px)`
    return () => { panel.style.transform = base }
  }, [scale, note, draftText, item.rotation])

  const previewMarks = reflowAnnotations(item, draftText)
  const preview = note ? updateAnnotation(previewMarks, note.start, note.end, note.value) : previewMarks
  const lines = annotationLines(draftText, preview)
  const editorId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const commitNote = () => {
    if (JSON.stringify(preview) !== JSON.stringify(previewMarks)) applied.current = preview
    finish.current(false, true)
  }
  return <><div ref={element} id={`pl-edit-${editorId}`} className="pl-inline-editor" contentEditable="true" suppressContentEditableWarning
    role="textbox" aria-label="原位編輯文字" aria-multiline="true" spellCheck={false}
    onPointerDown={event => { event.stopPropagation(); resetVerticalCaret(event.currentTarget) }} onDoubleClick={event => event.stopPropagation()}
    onInput={event => { resetVerticalCaret(event.currentTarget); changed.current() }}
    onCompositionStart={() => { composing.current = true; setCanSplit(false); setCanAnnotate(false) }}
    onCompositionEnd={() => { composing.current = false; changed.current() }}
    onBlur={event => { if (!(event.relatedTarget instanceof Element && event.relatedTarget.closest('.pl-note-entry'))) finish.current() }}
    onKeyDown={event => {
      event.stopPropagation()
      if (composing.current || event.nativeEvent.isComposing || event.keyCode === 229) return
      if (item.orientation === 'vertical' && moveVerticalCaret(event.currentTarget, event.nativeEvent)) {
        event.preventDefault()
        return
      }
      if (event.key === 'Escape' || ((event.metaKey || event.ctrlKey) && (event.key === 'Enter' || event.key.toLowerCase() === 's'))) {
        event.preventDefault(); finish.current(false, true)
        void controller.flush({ localWrite: (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's' })
      }
    }} />
    {lines.length > 0 && <>
      <style>{lines.map((line, i) => line.padding ? `#pl-edit-${editorId}>div:nth-child(${i + 1}){padding-block-start:${line.padding}em}` : '').join('')}</style>
      <AnnotationLayer item={item} lines={lines} editing />
    </>}
    {symbols && <span aria-hidden="true" className="pl-symbol-preview" style={{ bottom: `calc(100% + ${12 / scale}px)`, fontSize: 18 / scale }}>
      {symbolCommands(symbols).map((command, index) => <span key={index} style={{ writingMode: item.orientation === 'vertical' ? 'vertical-rl' : 'horizontal-tb' }}>{command}</span>)}
    </span>}
    {note ? <div ref={controls} className="pl-note-entry" style={{
      right: -9 / scale, top: '50%', fontSize: 13 / scale, transform: `translate(100%, -50%) rotate(${item.rotation}deg)`,
    }} onPointerDown={e => e.stopPropagation()} onDoubleClick={e => e.stopPropagation()} onClick={e => e.stopPropagation()}>
      <input autoFocus value={note.value} aria-label="注釋文字" placeholder="輸入注釋" maxLength={128}
        onChange={e => setNote({ ...note, value: e.target.value })}
        onBlur={e => { if (e.relatedTarget === element.current) setNote(null); else finish.current() }}
        onKeyDown={e => {
          e.stopPropagation()
          if (e.nativeEvent.isComposing || e.keyCode === 229) return
          if (e.key === 'Enter') { e.preventDefault(); commitNote() }
          if (e.key === 'Escape') {
            e.preventDefault()
            const node = element.current!
            node.focus({ preventScroll: true })
            const map = readEditableText(node), a = map.pointAt(note.start), b = map.pointAt(note.end)
            node.ownerDocument.getSelection()?.setBaseAndExtent(a.node, a.offset, b.node, b.offset)
            setNote(null)
          }
        }} />
      <button type="button" onPointerDown={e => e.preventDefault()} onClick={commitNote}>
        {note.value.trim() ? '確定' : previewMarks.some(a => a.type === 'ruby' && a.start < note.end && a.end > note.start) ? '移除' : '取消'}
      </button>
    </div> : <div ref={controls} className="pl-inline-actions" style={{
      fontSize: 12 / scale, gap: 5 / scale,
      right: -9 / scale, top: '50%', transform: `translate(100%, -50%) rotate(${item.rotation}deg) translateY(${37.5 / scale}px)`,
    }} onPointerDown={event => {
      event.stopPropagation(); event.preventDefault()
      savedSelection.current = null
      const selection = window.getSelection(), node = element.current
      if (selection?.anchorNode && selection.focusNode && node?.contains(selection.anchorNode) && node.contains(selection.focusNode)) {
        const map = readEditableText(node)
        savedSelection.current = [map.offsetAt(selection.anchorNode, selection.anchorOffset), map.offsetAt(selection.focusNode, selection.focusOffset)]
      }
    }} onMouseDown={event => {
      // WebKit can send mousedown without pointerdown after a drag.
      event.preventDefault()
    }} onClick={event => event.stopPropagation()}>
      <button type="button" className="pl-split-text" disabled={!canSplit} onClick={() => split.current()}>分割</button>
      <button type="button" className="pl-insert-quotes" title="插入 〝〞，或用引號包住選取文字" onClick={() => insertQuotes.current()}>插入熱情雙</button>
      <button type="button" disabled={!canAnnotate} title="再次選取可取消著重號" onClick={() => annotate.current('emphasis')}>著重號</button>
      <button type="button" disabled={!canAnnotate} title="輸入小字，清空後確認可移除" onClick={() => annotate.current('ruby')}>注釋</button>
    </div>}
  </>
}
