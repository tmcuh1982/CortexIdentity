import {ceremony, usePasskey, watch} from "./client.mjs"
const output = document.querySelector("output")
const view = document.querySelector("section")
class Offline extends Error {}
async function post(path, body = "{}") {
  let response
  try {
    response = await fetch(path, {method:"POST", mode:"same-origin", redirect:"error",
    cache:"no-store", headers:{"X-Cortex-Request":"1","Content-Type":"application/json"}, body})
  } catch { throw new Offline() }
  if (!response.ok) throw Error()
  return response.text()
}
async function display() {
  const state = JSON.parse(await post("/view"))
  view.textContent = state.text
  delete state.text
  const observer = new MutationObserver(async () => {
    if (view.textContent) return
    observer.disconnect()
    output.textContent = "Vue masquée, mesure indisponible."
    try {
      const result = JSON.parse(await post("/masked", JSON.stringify(state.receipt)))
      output.textContent = `Blocage serveur ${result.server} ms · Accusé de masquage ${result.ack} ms`
    } catch { /* coupure ou masquage avant révocation */ }
  })
  observer.observe(view, {childList:true})
  watch(view, state.reference)
}
for (const button of document.querySelectorAll("button")) {
  button.onclick = async () => {
    let step = "Opération"
    output.textContent = "En cours…"
    try {
      if (button.id === "initial") {
        step = "Demande du défi"
        const options = await post("/initial/options")
        step = "Création de la clé sur l’iPhone"
        const proof = await usePasskey(options, "enroll")
        step = "Validation de la clé par le serveur"
        await post("/initial", proof)
      } else if (button.id === "login" || button.id === "confirm") {
        const path = "/" + button.id
        step = "Demande du défi"
        const options = await post(path + "/options")
        step = "Validation sur l’iPhone"
        const proof = await usePasskey(options, "approve")
        step = "Vérification par le serveur"
        await post(path, proof)
      } else if (button.id === "view") {
        await display()
        return
      } else await ceremony(button.id)
      output.textContent = "Opération réussie."
    } catch (error) {
      output.textContent = error instanceof Offline
        ? "Serveur inaccessible. Vérifiez Tailscale et la durée du banc."
        : step + " refusée ou interrompue."
    }
  }
}
