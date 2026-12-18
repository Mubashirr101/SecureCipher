// Two-way format compatibility with the desktop core, driven by tests/test_web_compat.py.
//   node compat.cjs check <dir>   -> decrypt everything Python wrote in <dir>/py.json
//   node compat.cjs make  <dir>   -> write <dir>/js.json for Python to decrypt
const fs = require("fs");
const path = require("path");
globalThis.scrypt = require("../src/vendor/scrypt.js");
require("../src/core.js");
const SC = globalThis.SCCore;
const [mode, dir] = process.argv.slice(2);
const b64 = (s) => Buffer.from(s, "base64");
const blobOf = (buf) => new Blob([buf]);

function assertEq(a, b, what) {
  if (a !== b) { console.error(`FAIL ${what}: ${JSON.stringify(a).slice(0, 80)} != ${JSON.stringify(b).slice(0, 80)}`); process.exit(1); }
  console.log(`ok   ${what}`);
}
async function expectError(p, what) {
  try { await p; } catch (e) { if (e instanceof SC.CryptoError) { console.log(`ok   ${what}`); return; } throw e; }
  console.error(`FAIL ${what}: no error`); process.exit(1);
}

async function check() {
  const v = JSON.parse(fs.readFileSync(path.join(dir, "py.json")));
  assertEq(await SC.decryptText(v.text_key.ct, v.text_key.secret), v.plain, "text: generated key");
  assertEq(await SC.decryptText(v.text_pass.ct, v.text_pass.secret), v.plain, "text: passphrase (scrypt)");
  await expectError(SC.decryptText(v.text_pass.ct, "wrong passphrase"), "text: wrong passphrase rejected");
  assertEq(await SC.decryptText(v.text_v1.ct, v.text_v1.secret), "legacy message", "text: 1.x AES-CBC");

  const bobPriv = await SC.loadPrivateKey(v.rsa.bob_priv_enc, v.rsa.bob_pass);
  const alicePub = await SC.loadPublicKey(v.rsa.alice_pub);
  const r = await SC.rsaDecrypt(v.rsa.msg_signed, bobPriv, alicePub);
  assertEq(r.text, v.plain, "rsa: decrypt python message");
  assertEq(r.signature, "verified", "rsa: verify python signature");
  assertEq(bobPriv.bits, 3072, "rsa: key size from encrypted PKCS#8");
  await expectError(SC.loadPrivateKey(v.rsa.bob_priv_enc, "nope"), "rsa: wrong key passphrase rejected");
  const pkcs1 = await SC.loadPrivateKey(v.rsa.pkcs1_priv);
  const r1 = await SC.rsaDecrypt(v.rsa.v1_msg, pkcs1, await SC.loadPublicKey(v.rsa.pkcs1_pub));
  assertEq(r1.text, "old rsa", "rsa: 1.x message with PKCS#1 key");
  assertEq(r1.signature, "verified", "rsa: 1.x signature");

  for (const f of v.files) {
    const out = await SC.decryptFile(blobOf(b64(f.enc)), f.secret);
    assertEq(Buffer.from(await out.arrayBuffer()).toString("base64"), f.plain, `file: ${f.name}`);
  }
  await expectError(SC.decryptFile(blobOf(b64(v.files[0].enc)), "wrong passphrase"), "file: wrong key rejected");

  for (const s of v.stego) {
    const rgba = new Uint8ClampedArray(b64(s.rgba));
    const payload = SC.stegoExtract(rgba, s.w, s.h);
    assertEq(await SC.stegoOpenPayload(payload, s.password), s.message, `stego: ${s.name}`);
  }
  assertEq(SC.vigenere("Attack at dawn!", "lemon"), "Lxfopv ef rnhr!", "vigenere");
}

async function make() {
  const v = JSON.parse(fs.readFileSync(path.join(dir, "py.json")));
  const plain = "From the browser: héllo 🔒 " + "y".repeat(3000);
  const key = SC.generateKey();
  const out = { plain, key };
  out.text_key = await SC.encryptText(plain, key);
  out.text_pass = await SC.encryptText(plain, "browser passphrase");
  const kp = await SC.generateKeypair(2048, "js key pass");
  out.js_priv_enc = kp.privatePem;
  out.js_pub = kp.publicPem;
  const signer = await SC.loadPrivateKey(kp.privatePem, "js key pass");
  out.rsa_to_bob = await SC.rsaEncrypt(plain, await SC.loadPublicKey(v.rsa.bob_pub), signer);
  const data = Buffer.alloc(2 * SC.FILE_CHUNK + 333);
  for (let i = 0; i < data.length; i++) data[i] = (i * 31 + 7) & 255;
  out.file_plain = data.toString("base64");
  out.file_pass = Buffer.from(await (await SC.encryptFile(blobOf(data), "browser passphrase")).arrayBuffer()).toString("base64");
  out.file_key = Buffer.from(await (await SC.encryptFile(blobOf(data), key)).arrayBuffer()).toString("base64");
  const w = 90, h = 60, rgba = new Uint8ClampedArray(w * h * 4);
  for (let i = 0; i < rgba.length; i++) rgba[i] = (i * 13) & 255;
  SC.stegoEmbed(rgba, w, h, await SC.stegoPayload("hidden by the browser ✓", "stego pass 123"));
  out.stego = { w, h, rgba: Buffer.from(rgba).toString("base64"), password: "stego pass 123", message: "hidden by the browser ✓" };
  fs.writeFileSync(path.join(dir, "js.json"), JSON.stringify(out));
  console.log("ok   wrote js.json");
}

(mode === "check" ? check() : make()).catch((e) => { console.error(e); process.exit(1); });
