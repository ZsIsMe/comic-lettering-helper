// npm's existing esbuild dependency builds an isolated fixture with the actual
// InlineTextEditor. Serve the output over localhost and click Run in a browser.
import { build } from 'esbuild'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
const out = process.argv[2] ? pathToFileURL(resolve(process.argv[2]) + sep) : new URL('../../var-test/caret-probe/', import.meta.url)
await mkdir(out, { recursive: true })
await build({ entryPoints: [fileURLToPath(new URL('./prelayout-caret-browser.tsx', import.meta.url))], outfile: fileURLToPath(new URL('regression.js', out)), bundle: true, format: 'esm', jsx: 'automatic' })
await writeFile(new URL('regression.html', out), await readFile(new URL('./prelayout-caret-browser.html', import.meta.url)))
console.log(`Browser fixture: ${fileURLToPath(new URL('regression.html', out))}`)
