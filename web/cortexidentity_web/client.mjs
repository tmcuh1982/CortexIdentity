// Invoke only from a deliberate action on the trusted, top-level phone page.
// Options and results belong to the same authenticated HTTPS ceremony.
export async function usePasskey(optionsJSON, ceremony) {
  if (!globalThis.isSecureContext || window.top !== window.self) {
    throw new Error("Secure top-level page required")
  }
  const options = JSON.parse(optionsJSON)
  let credential
  if (ceremony === "enroll") {
    const publicKey = PublicKeyCredential.parseCreationOptionsFromJSON(options)
    credential = await navigator.credentials.create({publicKey})
  } else if (ceremony === "approve") {
    const publicKey = PublicKeyCredential.parseRequestOptionsFromJSON(options)
    credential = await navigator.credentials.get({publicKey})
  } else {
    throw new Error("Unknown ceremony")
  }
  if (!(credential instanceof PublicKeyCredential)) {
    throw new Error("No credential")
  }
  return JSON.stringify(credential.toJSON())
}

async function request(path, body = "{}", signal) {
  const response = await fetch(path, {
    method: "POST", mode: "same-origin", credentials: "same-origin",
    cache: "no-store", redirect: "error", signal, body,
    headers: {"Content-Type": "application/json", "X-Cortex-Request": "1"}
  })
  if (!response.ok) throw new Error("Access denied")
  return response.text()
}

export async function ceremony(action) {
  if (!["login", "confirm", "add", "recover"].includes(action)) throw new Error("Unknown action")
  const options = await request("/" + action + "/options")
  const result = await request("/" + action, await usePasskey(options, "approve"))
  if (action === "add") await request("/enroll", await usePasskey(result, "enroll"))
}

export async function logout() {
  await request("/logout")
}

// Le serveur fournit la référence de la session ayant autorisé cette vue.
export function watch(element, reference) {
  let stopped = false
  let timer
  function clear() {
    stopped = true
    clearTimeout(timer)
    element.hidden = true
    element.replaceChildren()
    window.removeEventListener("pagehide", clear)
    window.removeEventListener("offline", clear)
    document.removeEventListener("visibilitychange", visibility)
  }
  function visibility() {
    if (document.hidden) clear()
  }
  async function poll() {
    if (stopped) return
    const controller = new AbortController()
    timer = setTimeout(() => { clear(); controller.abort() }, 2000)
    try {
      const state = JSON.parse(await request("/status", "{}", controller.signal))
      if (stopped || !reference || state.reference !== reference) return clear()
      clearTimeout(timer)
      element.hidden = false
      timer = setTimeout(poll, 1000)
    } catch {
      clear()
    }
  }
  element.hidden = true
  window.addEventListener("pagehide", clear)
  window.addEventListener("offline", clear)
  document.addEventListener("visibilitychange", visibility)
  if (document.hidden) clear()
  else void poll()
  return clear
}
