import test from "node:test"
import assert from "node:assert/strict"
import {usePasskey} from "./passkeys.mjs"

test("Only explicit enrollment and approval in a secure top-level context", async () => {
  class FakeCredential {
    static parseCreationOptionsFromJSON(o) { return o }
    static parseRequestOptionsFromJSON(o) { return o }
    constructor(kind) { this.kind = kind }
    toJSON() { return {kind: this.kind} }
  }
  globalThis.PublicKeyCredential = FakeCredential
  globalThis.window = {top: globalThis, self: globalThis}
  Object.defineProperty(globalThis, "navigator", {value: {credentials: {
    create: () => new FakeCredential("created"),
    get: () => new FakeCredential("approved")
  }}})
  globalThis.isSecureContext = false
  await assert.rejects(usePasskey("{}", "approve"))
  globalThis.isSecureContext = true
  assert.equal(JSON.parse(await usePasskey("{}", "enroll")).kind, "created")
  assert.equal(JSON.parse(await usePasskey("{}", "approve")).kind, "approved")
  await assert.rejects(usePasskey("{}", "unknown"))
  window.top = {}
  await assert.rejects(usePasskey("{}", "approve"))
})
