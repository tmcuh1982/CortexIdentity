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
