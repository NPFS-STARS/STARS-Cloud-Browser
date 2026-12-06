"use strict";
const statusNode = document.getElementById("passkey-status");
const report = message => { if (statusNode) statusNode.textContent = message; };
let busy = false;
async function post(path, data = {}) {
  const r = await fetch(path, {method:"POST", credentials:"same-origin", cache:"no-store",
    headers:{"Content-Type":"application/json","X-Stars-Browser-UI":"1"}, body:JSON.stringify(data)});
  const result = await r.json();
  if (!r.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Request rejected");
  return result;
}
async function ceremony(kind) {
  if (busy) return;
  busy = true;
  try {
    if (!window.PublicKeyCredential || !navigator.credentials ||
        !PublicKeyCredential.parseCreationOptionsFromJSON || !PublicKeyCredential.parseRequestOptionsFromJSON)
      throw new Error("Open in a current Chrome browser to use passkeys.");
    const options = await post("/passkeys/" + kind + "/options");
    const credential = kind === "register" ?
      await navigator.credentials.create({publicKey:PublicKeyCredential.parseCreationOptionsFromJSON(options)}) :
      await navigator.credentials.get({publicKey:PublicKeyCredential.parseRequestOptionsFromJSON(options)});
    if (!credential || !credential.toJSON) throw new Error("No credential returned");
    await post("/passkeys/" + kind + "/finish", credential.toJSON());
    if (kind === "register") report("Enrolled. Future sign-ins can use your device passkey.");
    else location.replace("/");
  } catch(e) { report(e.name === "NotAllowedError" ? "Passkey cancelled or unavailable. Retry or use manual recovery." : e.message); }
  finally { busy = false; }
}
const login = document.getElementById("login-passkey");
if (login) {
  login.addEventListener("click", () => ceremony("login"));
  if (window.PublicKeyCredential && document.visibilityState === "visible") ceremony("login");
}
document.getElementById("register-passkey")?.addEventListener("click", () => ceremony("register"));
document.getElementById("revoke-passkeys")?.addEventListener("click", async () => {
  if (!confirm("Revoke every enrolled passkey and its active sessions? Manual pairing will still work.")) return;
  try { await post("/passkeys/revoke"); report("Passkeys revoked."); } catch(e) { report(e.message); }
});
