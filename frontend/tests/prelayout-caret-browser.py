"""Run the isolated prelayout editor in Chromium and WebKit with Playwright and Pillow."""

import functools
import http.server
import io
import json
import math
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright


SAMPLE = '甲乙\n丙丁'
BLANK_LINES = ('', '\n', '\n\n', '行尾\n', '行尾\n\n', '甲\n\n乙')
NATIVE_MODIFIER = 'Meta' if sys.platform == 'darwin' else 'Control'
COPY_MODIFIER = 'Alt' if sys.platform == 'darwin' else 'Control'


class Editor:
    def __init__(self, page):
        self.page = page
        self.node = page.locator('#mount .pl-inline-editor')
        self.item = page.locator('[data-fixture-item="0"]')

    def open(self, text=SAMPLE, orientation='vertical', *, rotation=0, scale=1, click=False):
        if self.node.count():
            self.finish()
        self.orientation, self.rotation, self.scale = orientation, rotation, scale
        self.page.evaluate('([opts, open]) => inlineFixture.prepare(opts, open)', [
            dict(text=text, orientation=orientation, rotation=rotation, scale=scale), not click,
        ])
        if click:
            expect(self.item).to_have_text(text)
            before = self.item.bounding_box()
            self.item.dblclick()
            assert self.item.bounding_box() == before, (orientation, rotation, scale, text)
        self.node.wait_for()
        self.check(text.replace('\r\n', '\n').replace('\r', '\n'))

    def check(self, text, offset=None, anchor=None):
        state = self.page.evaluate('inlineFixture.inspect()')
        assert state and state['text'] == text, (text, state)
        assert self.node.evaluate('''(root, lines) => root.childNodes.length === lines.length
            && lines.every((line, i) => {
                const block = root.childNodes[i]
                if (block.nodeName !== 'DIV' || block.attributes.length) return false
                return line ? block.textContent === line && [...block.childNodes].every(n => n.nodeType === 3
                        || (n.nodeName === 'BR' && n === block.lastChild))
                    : block.innerHTML === '<br>'
            })''', text.split('\n')), state
        if offset is not None:
            assert state['offset'] == offset and state['anchor'] == (offset if anchor is None else anchor), state

    def place(self, start, end=None):
        self.page.evaluate('([a,b]) => inlineFixture.place(a, b ?? a)', [start, end])

    def press(self, *keys):
        for key in keys:
            self.page.keyboard.press(key)

    def native_shortcut(self, key):
        self.press(f'{NATIVE_MODIFIER}+{key}')

    def drag(self, source, destination, modifier=None):
        self.page.evaluate('''() => {
            window.nativeDrop = new Promise(resolve => {
                document.addEventListener('drop', event => resolve(event.isTrusted), { once: true })
                setTimeout(() => resolve(false), 2000)
            })
        }''')
        if modifier:
            self.page.keyboard.down(modifier)
        try:
            mouse = self.page.mouse
            mouse.move(*source)
            mouse.down()
            # macOS requires a short hold before dragging selected text.
            self.page.wait_for_timeout(180)
            mouse.move(*destination, steps=12)
            mouse.move(*destination)
            mouse.up()
        finally:
            if modifier:
                self.page.keyboard.up(modifier)
        assert self.page.evaluate('window.nativeDrop'), (source, destination, modifier)

    def finish(self, key='Escape'):
        self.press(key)
        self.node.wait_for(state='detached')
        return json.loads(self.page.locator('#mount #saved').inner_text())

    def paste(self, text, html=''):
        assert self.node.evaluate('''(root, [text,html]) => {
            const clipboardData = new DataTransfer()
            clipboardData.setData('text/plain', text)
            if (html) clipboardData.setData('text/html', html)
            return !root.dispatchEvent(new ClipboardEvent('paste', {clipboardData,bubbles:true,cancelable:true}))
        }''', [text, html])

    def line_point(self, index, distance):
        line = self.node.locator(':scope > div').nth(index)
        rect = line.bounding_box()
        angle = math.radians(-self.rotation + (90 if self.orientation == 'vertical' else 0))
        axis = (math.cos(angle), math.sin(angle))
        length = line.evaluate('(line, vertical) => vertical ? line.offsetHeight : line.offsetWidth', self.orientation == 'vertical')
        delta = (distance - length / 2) * self.scale
        return (rect['x'] + rect['width'] / 2 + axis[0] * delta,
                rect['y'] + rect['height'] / 2 + axis[1] * delta), axis

    def check_painted_caret(self, line, distance=0):
        # WebKit may return an empty collapsed Range rect in vertical text.
        # Measure the rendered native caret using a distinctive color instead.
        self.node.evaluate("root => root.style.caretColor = '#fa00fa'")
        (x, y), axis = self.line_point(line, distance)
        box = self.item.bounding_box()
        left, top = math.floor(box['x']) - 6, math.floor(box['y']) - 6
        clip = dict(x=left, y=top, width=math.ceil(box['width']) + 14, height=math.ceil(box['height']) + 14)
        offsets = []
        for _ in range(4):  # The native caret blinks.
            image = Image.open(io.BytesIO(self.page.screenshot(caret='initial', clip=clip))).convert('RGB')
            offsets = [(left + i % image.width + .5 - x, top + i // image.width + .5 - y)
                       for i, (r, g, b) in enumerate(image.getdata()) if r > 180 and g < 100 and b > 180]
            if offsets:
                break
            self.page.wait_for_timeout(175)
        assert offsets, ('No painted native caret', self.orientation, self.rotation, self.scale, line)
        dx = sum(x for x, _ in offsets) / len(offsets)
        dy = sum(y for _, y in offsets) / len(offsets)
        assert abs(dx * axis[0] + dy * axis[1]) < 3, (line, distance, dx, dy)
        assert abs(-dx * axis[1] + dy * axis[0]) < 5, (line, distance, dx, dy)


def verify(page):
    page.locator('#run').click()
    dom_checks = page.locator('#result').inner_text()
    assert dom_checks.startswith('PASS'), dom_checks
    editor = Editor(page)
    page.locator('#place').click()  # The manual placement control can be used while no editor is mounted.
    for orientation, rotation, scale in [('horizontal', 0, 1), ('vertical', 0, 1), ('vertical', 28, .75), ('vertical', -17, 1.5)]:
        options = dict(orientation=orientation, rotation=rotation, scale=scale)
        editor.open('甲乙\n\n丙丁', click=True, **options)
        for line, distance, offset in [(0, 5, 0), (0, 67, 2), (1, 5, 3), (2, 5, 4), (2, 67, 6)]:
            point, _ = editor.line_point(line, distance)
            editor.finish()
            page.mouse.dblclick(*point)
            editor.node.wait_for()
            editor.check('甲乙\n\n丙丁', offset)
            if distance == 5:
                editor.check_painted_caret(line)
        if rotation:
            editor.place(2)
            editor.press('Shift+Enter')
            editor.check('甲乙\n\n\n丙丁', 3)
            editor.check_painted_caret(1)

    for orientation in ['horizontal', 'vertical']:
        for text in BLANK_LINES + ('甲\r\n乙\r',):
            editor.open(text, orientation)
            assert editor.finish()['items'] == [text.replace('\r\n', '\n').replace('\r', '\n')]

        for key in ['Enter', 'Shift+Enter']:
            for offset, text in [(0, '\n甲乙\n丙丁'), (1, '甲\n乙\n丙丁'), (2, '甲乙\n\n丙丁')]:
                editor.open(SAMPLE, orientation)
                editor.place(offset)
                editor.press(key)
                editor.check(text, offset + 1)
                editor.check_painted_caret(1)

        editor.open(SAMPLE, orientation)
        editor.place(3)
        editor.press('Backspace')
        editor.check('甲乙丙丁', 2)

        for original in ['\n甲\n', '甲\n', '\n甲']:
            for key in ['Backspace', 'Enter', 'Shift+Enter', 'paste']:
                editor.open(original, orientation)
                editor.native_shortcut('a')
                if key == 'paste':
                    editor.paste('\n乙\n')
                else:
                    editor.press(key)
                text = {'Backspace': '', 'Enter': '\n', 'Shift+Enter': '\n', 'paste': '\n乙\n'}[key]
                editor.check(text, len(text))
                editor.native_shortcut('z')
                editor.check(original)

        # WebKit may retain a trailing caret filler on the line after a merge.
        editor.open('甲\n\n乙', orientation)
        editor.place(0, 3)
        editor.press('Backspace')
        editor.check('乙', 0)
        editor.check_painted_caret(0)
        editor.place(1)
        editor.check_painted_caret(0, 36)
        editor.press('Enter')
        editor.check('乙\n', 2)
        editor.check_painted_caret(1)

        for delete in ['Backspace', 'Delete']:
            editor.open(SAMPLE, orientation)
            editor.native_shortcut('a')
            editor.press(delete)
            editor.check('', 0)
            editor.check_painted_caret(0)
            page.keyboard.insert_text('第一行')
            editor.check('第一行', 3)
            editor.check_painted_caret(0, 108)
            editor.press('Enter')
            editor.check('第一行\n', 4)
            editor.check_painted_caret(1)
            editor.press('Enter')
            editor.check('第一行\n\n', 5)
            editor.check_painted_caret(2)

        for delete, offset in [('Backspace', 1), ('Delete', 0)]:
            editor.open('甲', orientation)
            editor.place(offset)
            editor.press(delete)
            editor.check('', 0)
            editor.check_painted_caret(0)
            editor.native_shortcut('z')
            editor.check('甲')
            editor.place(offset)
            editor.press(delete)
            editor.check('', 0)
            page.keyboard.insert_text('乙')
            editor.press('Enter')
            page.keyboard.insert_text('丙')
            editor.check('乙\n丙', 3)
            editor.native_shortcut('z')
            undone = page.evaluate('inlineFixture.inspect().text')
            assert undone != '乙\n丙', undone
            editor.check(undone)

        editor.open('', orientation)
        page.keyboard.insert_text('甲')
        editor.press('Backspace')
        editor.check('', 0)
        editor.native_shortcut('z')
        editor.check('甲')
        editor.native_shortcut('z')
        editor.check('')

        for text in BLANK_LINES[1:] + ('\r\n乙', '甲\r乙\r\n', '<甲>&\r\n乙'):
            for html in ['', '<b style="color:red">Do not insert</b><img src="x">']:
                editor.open(SAMPLE, orientation)
                editor.native_shortcut('a')
                editor.paste(text, html)
                normalized = text.replace('\r\n', '\n').replace('\r', '\n')
                editor.check(normalized, len(normalized))
                if normalized.endswith('\n'):
                    editor.check_painted_caret(normalized.count('\n'))
                editor.native_shortcut('z')
                editor.check(SAMPLE)

        editor.open(SAMPLE, orientation)
        editor.place(1)
        editor.paste('戊\n\n己\n')
        editor.check('甲戊\n\n己\n乙\n丙丁', 6)
        editor.check_painted_caret(3)
        editor.native_shortcut('z')
        editor.check(SAMPLE)
        editor.paste('', '<b>Do not insert</b>')
        editor.check(SAMPLE)
        assert editor.node.evaluate('''root => ['formatBold', 'formatItalic', 'formatUnderline', 'formatStrikeThrough']
            .every(inputType => !root.dispatchEvent(new InputEvent('beforeinput', {inputType,bubbles:true,cancelable:true})))''')
        editor.place(0, 1)
        for format_key in 'biu':
            editor.native_shortcut(format_key)
        page.keyboard.insert_text('戊')
        editor.check('戊乙\n丙丁')

        editor.open('甲乙\n\n丙丁', orientation)
        (x, y), _ = editor.line_point(1, 5)
        assert editor.node.evaluate(r'''(root, [x,y]) => {
            const dataTransfer = new DataTransfer()
            dataTransfer.setData('text/plain', '戊\r\n')
            dataTransfer.setData('text/html', '<b>Do not insert</b>')
            return !root.dispatchEvent(new DragEvent('drop', {dataTransfer,clientX:x,clientY:y,bubbles:true,cancelable:true}))
        }''', [x, y])
        editor.check('甲乙\n戊\n\n丙丁', 5)

    for fallback in ['undefined', '() => []']:
        editor.open('甲', 'horizontal')
        editor.place(1)
        page.evaluate(f'window.getTargetRanges = InputEvent.prototype.getTargetRanges; InputEvent.prototype.getTargetRanges = {fallback}')
        try:
            editor.press('Backspace')
            editor.check('', 0)
            editor.native_shortcut('z')
            editor.check('甲')
        finally:
            page.evaluate('InputEvent.prototype.getTargetRanges = window.getTargetRanges; delete window.getTargetRanges')

    for start, end, grip, target, modifier, expected, offset in [
        (0, 1, 18, 142, None, '乙丙丁甲', 4),
        (2, 4, 90, 3, None, '丙丁甲乙', 2),
        (0, 3, 18, 54, None, '甲乙丙丁', None),
        (0, 1, 18, 142, COPY_MODIFIER, '甲乙丙丁甲', 5),
    ]:
        original = '甲乙丙丁'
        editor.open(original, 'horizontal')
        editor.place(start, end)
        editor.drag(editor.line_point(0, grip)[0], editor.line_point(0, target)[0], modifier)
        editor.check(expected, offset)
        editor.native_shortcut('z')
        editor.check(original)

    editor.open('甲乙丙丁', 'horizontal')
    page.keyboard.insert_text('戊')
    editor.place(0, 1)
    editor.drag(editor.line_point(0, 18)[0], editor.line_point(0, 178)[0])
    editor.check('乙丙丁戊甲', 5)
    editor.native_shortcut('z')
    editor.check('甲乙丙丁戊')
    editor.native_shortcut('z')
    editor.check('甲乙丙丁')

    for orientation in ['horizontal', 'vertical']:
        for target_line, target_distance, expected, offset in [(0, 3, '乙\n丙甲丁', 3), (1, 70, '甲丁乙\n丙', 5)]:
            editor.open(SAMPLE, orientation)
            editor.place(1, 4)
            editor.drag(editor.line_point(0, 54)[0], editor.line_point(target_line, target_distance)[0])
            editor.check(expected, offset)
            editor.native_shortcut('z')
            editor.check(SAMPLE)

    editor.open(SAMPLE, 'horizontal')
    external = page.evaluate(r'''() => {
        const source = document.createElement('div')
        source.id = 'external-drag-source'
        source.textContent = 'Drag into the editor'
        source.draggable = true
        source.style.cssText = 'position:fixed;left:780px;top:180px;padding:8px'
        source.addEventListener('dragstart', event => {
            event.dataTransfer.setData('text/plain', '戊\r\n')
            event.dataTransfer.setData('text/html', '<b>Do not insert</b>')
            event.dataTransfer.effectAllowed = 'copy'
            // Grabbing the fixture's separate source can blur the editor.
            inlineFixture.prepare({text:'甲乙\n丙丁',orientation:'horizontal'}, true)
        })
        document.body.append(source)
        const rect = source.getBoundingClientRect()
        return [rect.x + rect.width / 2, rect.y + rect.height / 2]
    }''')
    editor.drag(external, editor.line_point(1, 3)[0])
    editor.check('甲乙\n戊\n丙丁', 5)
    editor.native_shortcut('z')
    editor.check(SAMPLE)
    page.locator('#external-drag-source').evaluate('source => source.remove()')

    editor.open('甲乙\n\n丙丁')
    for start, key, target in [(2, 'ArrowDown', 3), (3, 'ArrowUp', 2), (3, 'ArrowDown', 4),
                               (0, 'ArrowLeft', 3), (3, 'ArrowLeft', 4), (4, 'ArrowRight', 3), (3, 'ArrowRight', 0)]:
        for shift in ['', 'Shift+']:
            editor.place(start)
            editor.press(shift + key)
            editor.check('甲乙\n\n丙丁', target, start if shift else target)
            if shift == '' and target in [0, 3, 4]:
                editor.check_painted_caret({0: 0, 3: 1, 4: 2}[target])

    for key in ['Escape', 'Meta+Enter', 'Control+Enter', 'Meta+s']:
        editor.open()
        editor.place(1)
        page.keyboard.insert_text('修改')
        saved = editor.finish(key)
        assert saved['items'] == ['甲修改乙\n丙丁'] and saved['undo'] == 1 and saved['saves'] == (key == 'Meta+s'), saved
        for redo, text in [(False, SAMPLE), (True, '甲修改乙\n丙丁')]:
            page.evaluate('redo => inlineFixture.undo(redo)', redo)
            expect(page.locator('#mount #saved')).to_contain_text(json.dumps([text], ensure_ascii=False))

    editor.open()
    editor.place(1, 4)
    page.locator('#mount').get_by_role('button', name='分割').click()
    editor.node.wait_for(state='detached')
    saved = json.loads(page.locator('#mount #saved').inner_text())
    assert saved['items'] == ['甲丁', '乙\n丙'] and saved['undo'] == 1, saved
    page.evaluate('inlineFixture.undo()')
    expect(page.locator('#mount #saved')).to_contain_text(json.dumps([SAMPLE], ensure_ascii=False))

    editor.open()
    editor.place(1)
    page.evaluate('document.execCommand = () => false')
    editor.press('Shift+Enter')
    editor.check('甲\n乙\n丙丁', 2)
    editor.paste('戊\n己')
    editor.check('甲\n戊\n己乙\n丙丁', 5)
    page.evaluate('delete document.execCommand')
    editor.finish()
    return dom_checks


class FixtureServer(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


if __name__ == '__main__':
    build = Path(__file__).with_name('build-caret-browser.mjs')
    with tempfile.TemporaryDirectory(prefix='prelayout caret-') as directory:
        subprocess.run(['node', str(build), directory], check=True)
        with http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(FixtureServer, directory=directory)) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                with sync_playwright() as playwright:
                    for browser_type in (playwright.chromium, playwright.webkit):
                        browser = browser_type.launch()
                        page = browser.new_page(viewport={'width': 1200, 'height': 940}, device_scale_factor=1)
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        page.goto(f'http://127.0.0.1:{server.server_port}/regression.html')
                        result = verify(page)
                        assert not errors, errors
                        print(f'{browser_type.name} {browser.version}: {result} Native edit, geometry, painted caret, and undo passed.', flush=True)
                        browser.close()
            finally:
                server.shutdown()
