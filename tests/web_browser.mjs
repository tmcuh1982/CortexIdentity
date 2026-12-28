// Recette DOM hors ligne dans un profil Chromium éphémère.
import {execFileSync} from "node:child_process"
import {readFileSync, mkdtempSync, writeFileSync, rmSync} from "node:fs"
import {tmpdir} from "node:os"
import {join} from "node:path"
import {pathToFileURL} from "node:url"
import assert from "node:assert/strict"

const directory = mkdtempSync(join(tmpdir(), "identity-browser-"))
try {
  const page = join(directory, "test.html")
  const source = readFileSync(new URL("../web/cortexidentity_web/client.mjs", import.meta.url), "utf8")
  writeFileSync(page, `<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'">
  <body data-result="pending"><script type="module">
  ${source}
  let mode = "live"
  window.fetch = async () => {
    if (mode === "lost") return new Promise(() => {})
    return new Response(JSON.stringify({reference: mode}), {status: mode === "revoked" ? 403 : 200})
  }
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms))
  for (const reason of ["revoked", "lost", "rotated", "offline", "pagehide"]) {
    mode = "live"
    const view = document.body.appendChild(document.createElement("section"))
    view.textContent = "fixture"
    watch(view,"live")
    await pause(100)
    if (view.hidden || !view.textContent) throw Error()
    mode = reason
    if (reason === "offline" || reason === "pagehide") dispatchEvent(new Event(reason))
    else await pause(3200)
    if (!view.hidden || view.textContent) throw Error()
  }
  document.body.dataset.result="passed"
  </script>`)
  const html = execFileSync(process.argv[2], ["--headless", "--disable-background-networking",
    "--host-resolver-rules=MAP * ~NOTFOUND", "--user-data-dir="+join(directory,"profile"),
    "--virtual-time-budget=15000","--dump-dom",pathToFileURL(page).href], {encoding:"utf8",timeout:20000})
  assert.ok(html.includes('data-result="passed"'))
  console.log("5 scénarios DOM validés")
} finally {
  rmSync(directory,{recursive:true,force:true})
}
