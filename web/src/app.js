/* SecureCipher web app: UI logic. Crypto lives in core.js (window.SCCore). */
(function () {
  "use strict";
  const SC = window.SCCore;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const VERSION = "__VERSION__";
  const isHttp = /^https?:$/.test(location.protocol);
  const isNative = !!window.SCAndroid;

  // ================================================================ platform hooks
  // In the Android app (android/) files and the clipboard go through the native bridge;
  // on the web they use downloads, the share sheet and the clipboard API.
  function androidPlatform(N) {
    const pending = {};
    window.__scNative = (id, status, data) => { const cb = pending[id]; if (cb) { delete pending[id]; cb(status, data); } };
    let reqSeq = 0;
    // an asynchronous native call answered through __scNative: resolves to { status, data }
    const request = (method, ...args) => new Promise((res) => {
      const id = "b" + (++reqSeq);
      pending[id] = (status, data) => res({ status, data: data || "" });
      N[method](id, ...args);
    });
    async function send(blob, name, mode) {
      const id = N.begin(name, blob.type || "application/octet-stream");
      if (!id) throw new Error("Couldn't prepare the file");
      const CHUNK = 768 * 1024;
      for (let o = 0; o < blob.size; o += CHUNK) {
        const part = new Uint8Array(await blob.slice(o, o + CHUNK).arrayBuffer());
        if (!N.append(id, SC.b64encode(part))) throw new Error("Couldn't write the file (is the phone's storage full?)");
      }
      const status = await new Promise((res) => { pending[id] = res; N.finish(id, mode); });
      if (status === "error") throw new Error("Couldn't save the file");
      return status === "ok";
    }
    const guard = (p) => p.catch((e) => { toast(e.message); return false; });
    return {
      saveFile: (b, n) => guard(send(b, n, "save").then((ok) => { if (ok) toast("Saved"); return ok; })),
      canShareFiles: () => true,
      shareFile: (b, n) => guard(send(b, n, "share")),
      canShareText: () => true,
      shareText: async (t) => N.shareText(t),
      copy: async (t) => N.copy(t),
      paste: async () => N.paste(),
      bioStatus: () => { try { return N.bioStatus ? N.bioStatus() : "unsupported"; } catch (e) { return "unsupported"; } },
      bioEnroll: (userId, keyB64) => request("bioEnroll", userId, keyB64),
      bioUnlock: (userId, blobB64) => request("bioUnlock", userId, blobB64),
      bioForget: (userId) => N.bioForget && N.bioForget(userId),
    };
  }
  const Platform = isNative ? androidPlatform(window.SCAndroid) : {
    async saveFile(blob, name) {
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = name; a.rel = "noopener";
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      return true;
    },
    canShareFiles(blob, name) {
      try { return !!(navigator.canShare && navigator.canShare({ files: [new File([blob], name)] })); } catch (e) { return false; }
    },
    async shareFile(blob, name) {
      await navigator.share({ files: [new File([blob], name, { type: blob.type || "application/octet-stream" })] });
    },
    canShareText() { return !!navigator.share; },
    async shareText(text) { await navigator.share({ text }); },
    async copy(text) { await navigator.clipboard.writeText(text); },
    async paste() { return navigator.clipboard.readText(); },
    bioStatus: () => "unsupported",
  };

  // ================================================================ small helpers
  const settings = {
    get(k, d) { try { const v = localStorage.getItem("sc-" + k); return v === null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("sc-" + k, v); } catch (e) { /* storage disabled */ } },
  };

  function toast(msg, ms = 2600) {
    const t = $("#toast");
    t.textContent = msg; t.classList.add("show");
    clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), ms);
  }
  function setStatus(el, msg, kind = "") { el.textContent = msg; el.className = "status " + kind; }
  const errText = (e) => (e instanceof SC.CryptoError ? e.message : "Unexpected error: " + (e && e.message || e));
  function progress(el) {
    const bar = el.firstElementChild;
    return {
      show() { el.classList.remove("hidden"); bar.style.width = "0"; },
      set(f) { bar.style.width = Math.round(Math.min(1, Math.max(0, f)) * 100) + "%"; },
      hide() { el.classList.add("hidden"); },
    };
  }
  async function busy(buttons, fn) {
    buttons.forEach((b) => (b.disabled = true));
    try { return await fn(); } finally { buttons.forEach((b) => (b.disabled = false)); }
  }
  function humanSize(n) {
    const u = ["bytes", "KB", "MB", "GB"];
    let i = 0;
    while (n >= 1024 && i < 3) { n /= 1024; i++; }
    return i ? `${n.toFixed(1)} ${u[i]}` : `${n} bytes`;
  }
  function pickFile(accept = "") {
    return new Promise((resolve) => {
      const inp = document.createElement("input");
      inp.type = "file"; if (accept) inp.accept = accept;
      inp.onchange = () => resolve(inp.files[0] || null);
      inp.click();
    });
  }
  function bindSegmented(seg, onChange) {
    seg.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      $$("button", seg).forEach((x) => x.classList.toggle("on", x === b));
      onChange(b.dataset.v);
    });
  }
  const segValue = (seg) => $("button.on", seg).dataset.v;

  // show/hide password toggles
  document.addEventListener("click", (e) => {
    const eye = e.target.closest(".eye"); if (!eye) return;
    e.preventDefault();
    const inp = eye.parentElement.querySelector("input");
    const show = inp.type === "password";
    inp.type = show ? "text" : "password";
    eye.classList.toggle("shown", show);
    eye.setAttribute("aria-label", show ? "Hide" : "Show");
  });
  const hideSecret = (inp) => { inp.type = "password"; const e = inp.parentElement.querySelector(".eye"); if (e) e.classList.remove("shown"); };
  const showSecret = (inp) => { inp.type = "text"; const e = inp.parentElement.querySelector(".eye"); if (e) e.classList.add("shown"); };

  // clipboard with auto-clear for secrets
  async function copySecret(text, what = "Copied") {
    try { await Platform.copy(text); } catch (e) { toast("Couldn't access the clipboard"); return; }
    const secs = parseInt(settings.get("clip", "30"), 10);
    if (secs > 0) {
      clearTimeout(copySecret._t);
      copySecret._t = setTimeout(() => { Platform.copy("").catch(() => {}); }, secs * 1000);
      toast(`${what}. The clipboard clears in ${secs} s.`);
    } else toast(what);
  }
  async function copyPlain(text) {
    try { await Platform.copy(text); toast("Copied"); } catch (e) { toast("Couldn't access the clipboard"); }
  }

  // ================================================================ dialogs
  const dlg = $("#dlg");
  function dialog({ title, html = "", buttons = [["OK", "primary", true]], onOpen }) {
    return new Promise((resolve) => {
      $("#dlgTitle").textContent = title;
      $("#dlgBody").innerHTML = html;
      const box = $("#dlgBtns");
      box.innerHTML = "";
      for (const [label, cls, value] of buttons) {
        const b = document.createElement("button");
        b.className = "btn " + (cls || ""); b.textContent = label; b.value = String(value);
        b.type = value === "submit" ? "submit" : "button";
        b.onclick = (ev) => {
          if (value === "submit") return;  // handled by form submit
          ev.preventDefault(); close(value);
        };
        box.appendChild(b);
      }
      const form = $("#dlgForm");
      form.onsubmit = (ev) => { ev.preventDefault(); close("submit"); };
      const close = (v) => {
        if (v === "submit" && dialog.validate && !dialog.validate()) return;
        dialog.validate = null;
        dlg.close(); resolve(v);
      };
      dlg.oncancel = (ev) => { ev.preventDefault(); close(false); };
      dlg.showModal();
      if (onOpen) onOpen($("#dlgBody"));
      const first = $("#dlgBody input");
      if (first) first.focus();
    });
  }
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const info = (title, msg) => dialog({ title, html: `<p>${esc(msg).replace(/\n/g, "<br>")}</p>` });
  const confirmDlg = async (title, msg, yes = "Continue", danger = false) =>
    (await dialog({ title, html: `<p>${esc(msg).replace(/\n/g, "<br>")}</p>`,
      buttons: [["Cancel", "ghost", false], [yes, danger ? "danger" : "primary", true]] })) === true;
  async function promptPassword(title, msg) {
    const v = await dialog({
      title, html: `<p>${esc(msg)}</p><div class="secret"><input id="dlgPw" type="password" autocomplete="off"><button class="eye" type="button"></button></div>`,
      buttons: [["Cancel", "ghost", false], ["OK", "primary", "submit"]],
    });
    return v === "submit" ? $("#dlgPw").value : null;
  }

  // ================================================================ QR codes
  // Draws with qrcode-generator and reads with jsQR (both inlined, no network). Text goes in as
  // UTF-8 bytes; the largest QR code holds 2953 bytes at the lowest error correction.
  qrcode.stringToBytes = qrcode.stringToBytesFuncs["UTF-8"];
  const QR_MAX = 2953;
  function qrCanvas(text) {
    const n = SC.utf8(text).length;
    if (!n) throw new Error("There is nothing to show.");
    if (n > QR_MAX) throw new Error(`That is too long for a QR code (${n} bytes; the most is ${QR_MAX}). Save or share it as a file instead.`);
    const q = qrcode(0, n > 2331 ? "L" : "M");
    q.addData(text, "Byte"); q.make();
    const count = q.getModuleCount(), quiet = 4, size = count + quiet * 2;
    const scale = Math.max(2, Math.floor(1000 / size));
    const c = document.createElement("canvas");
    c.width = c.height = size * scale;
    const g = c.getContext("2d");
    g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
    g.fillStyle = "#000";
    for (let r = 0; r < count; r++) for (let col = 0; col < count; col++)
      if (q.isDark(r, col)) g.fillRect((col + quiet) * scale, (r + quiet) * scale, scale, scale);
    c.className = "qr";
    return c;
  }
  async function showQR(title, text, note = "") {
    let canvas;
    try { canvas = qrCanvas(text); } catch (e) { return info("No QR code", e.message); }
    await dialog({
      title, html: (note ? `<p class="${/secret|private|anyone/i.test(note) ? "warn" : "muted"} small">${esc(note)}</p>` : "") + `<div class="qrbox"></div>`,
      buttons: [["Save image", "", "save"], ["Close", "primary", true]],
      onOpen: (body) => $(".qrbox", body).appendChild(canvas),
    }).then(async (v) => {
      if (v === "save") canvas.toBlob((b) => b && Platform.saveFile(b, "securecipher-qr.png").catch((e) => info("Not saved", errText(e))), "image/png");
    });
  }
  function decodeQR(img) {
    const code = jsQR(img.data, img.width, img.height, { inversionAttempts: "attemptBoth" });
    if (!code) return null;
    try { return new TextDecoder("utf-8", { fatal: true }).decode(Uint8Array.from(code.binaryData)); }
    catch (e) { return code.data; }
  }
  async function qrFromImage(file) {
    const bmp = await createImageBitmap(file);
    // big photos are scaled down: jsQR is slow on huge images and doesn't need the detail
    const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    const g = c.getContext("2d", { willReadFrequently: true });
    g.drawImage(bmp, 0, 0, c.width, c.height); bmp.close && bmp.close();
    return decodeQR(g.getImageData(0, 0, c.width, c.height));
  }
  // Scans with the camera (or reads a picture of a QR code). Resolves to the text, or null.
  function scanQR(title = "Scan a QR code") {
    return new Promise((resolve) => {
      let stream = null, timer = 0, done = false, scanned = null;
      const stop = () => {
        done = true; clearTimeout(timer);
        if (stream) stream.getTracks().forEach((t) => t.stop());
        stream = null;
      };
      const camOk = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
      dialog({
        title,
        html: `<div class="qrcam${camOk ? "" : " hidden"}"><video playsinline muted></video><i></i></div>
          <p class="status" id="qrMsg">${camOk ? "Starting the camera…" : "No camera here: choose a picture of the QR code instead."}</p>`,
        buttons: [["Cancel", "ghost", false], ["From a picture…", "", "pic"]],
        onOpen: async (body) => {
          if (!camOk) return;
          const video = $("video", body), msg = $("#qrMsg", body);
          try {
            const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
            if (done) { s.getTracks().forEach((t) => t.stop()); return; }
            stream = s; video.srcObject = s; await video.play();
            setStatus(msg, "Point the camera at the QR code.");
          } catch (e) {
            setStatus(msg, "Couldn't open the camera" + (e && e.name === "NotAllowedError" ? " (permission denied)" : "") + ". Choose a picture instead.", "warn");
            $(".qrcam", body).classList.add("hidden");
            return;
          }
          const c = document.createElement("canvas"), g = c.getContext("2d", { willReadFrequently: true });
          const tick = () => {
            if (done) return;
            if (video.readyState >= 2 && video.videoWidth) {
              const k = Math.min(1, 800 / Math.max(video.videoWidth, video.videoHeight));
              c.width = Math.round(video.videoWidth * k); c.height = Math.round(video.videoHeight * k);
              g.drawImage(video, 0, 0, c.width, c.height);
              const text = decodeQR(g.getImageData(0, 0, c.width, c.height));
              if (text !== null) { scanned = text; stop(); $("#dlgBtns button").click(); return; }
            }
            timer = setTimeout(tick, 120);
          };
          tick();
        },
      }).then(async (v) => {
        stop();
        if (scanned !== null) return resolve(scanned);
        if (v !== "pic") return resolve(null);
        const f = await pickFile("image/*");
        if (!f) return resolve(null);
        try {
          const text = await qrFromImage(f);
          if (text === null) { info("No QR code found", "Couldn't find a readable QR code in that picture."); return resolve(null); }
          resolve(text);
        } catch (e) { info("Couldn't read the picture", errText(e)); resolve(null); }
      });
    });
  }
  // A "QR" button beside a key field: show the key as a QR code, or scan one into the field.
  function qrKeyButton(btn, input, what) {
    btn.onclick = async () => {
      const have = input.value !== "";
      const c = have ? await dialog({ title: "QR code", html: `<p class="muted small">Show this ${what} as a QR code for another phone to scan, or scan one.</p>`,
        buttons: [["Cancel", "ghost", false], ["Scan", "", "scan"], ["Show", "primary", "show"]] }) : "scan";
      if (c === "show") showQR(`Your ${what}`, input.value, `Anyone who sees this code can read your ${what}. Show it only to the person you trust.`);
      else if (c === "scan") {
        const t = await scanQR(`Scan a ${what}`);
        if (t !== null) { input.value = t; input.dispatchEvent(new Event("input")); toast(`${what[0].toUpperCase() + what.slice(1)} scanned`); }
      }
    };
  }

  // ================================================================ navigation & theme
  const pages = ["home", "text", "files", "stego", "vault", "settings"];
  function go(name) {
    if (!pages.includes(name)) name = "home";
    $$(".page").forEach((p) => p.classList.toggle("on", p.id === "page-" + name));
    $$(".nav button").forEach((b) => b.classList.toggle("on", b.dataset.go === name));
    if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
    window.scrollTo(0, 0);
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-go]"); if (b) { e.preventDefault(); go(b.dataset.go); }
  });
  window.addEventListener("hashchange", () => go(location.hash.slice(1)));

  function applyTheme(name) {
    document.documentElement.dataset.theme = name;
    $$("#themeSeg button").forEach((b) => b.classList.toggle("on", b.dataset.v === name));
    const meta = $('meta[name="theme-color"]');
    if (meta) meta.content = name === "light" ? "#04293A" : "#03202D";
  }
  const prefersLight = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
  applyTheme(settings.get("theme", prefersLight ? "light" : "dark"));
  bindSegmented($("#themeSeg"), (v) => { settings.set("theme", v); applyTheme(v); });

  // ================================================================ TEXT
  const T = {
    method: $("#textMethod"), secret: $("#textSecret"), vig: $("#vigKey"), input: $("#textIn"), output: $("#textOut"),
    status: $("#textStatus"), prog: progress($("#textProg")), enc: $("#textEnc"), dec: $("#textDec"),
    pub: null, priv: null,
  };
  bindSegmented(T.method, (v) => {
    $$("#page-text [data-method]").forEach((d) => d.classList.toggle("hidden", d.dataset.method !== v));
    setStatus(T.status, "");
  });
  $("#textGen").onclick = () => { T.secret.value = SC.generateKey(); showSecret(T.secret); toast("New random key generated. Save it somewhere safe."); };
  $("#textPaste").onclick = async () => { try { T.input.value = await Platform.paste(); } catch (e) { toast("Paste with your keyboard: clipboard access was refused"); } };
  $("#textClear").onclick = () => { T.input.value = ""; };
  qrKeyButton($("#textQR"), T.secret, "key");
  $("#textScan").onclick = async () => { const t = await scanQR(); if (t !== null) { T.input.value = t; toast("QR code scanned"); } };
  $("#textQRout").onclick = () => T.output.value ? showQR("Result as a QR code", T.output.value,
    "Another phone can scan this to get the text. Encrypted text is safe to show; a decrypted message is not.") : toast("There is no result yet");
  $("#textSwap").onclick = () => { if (T.output.value) { T.input.value = T.output.value; T.output.value = ""; setStatus(T.status, ""); } };
  $("#textCopy").onclick = () => { if (T.output.value) copyPlain(T.output.value); };
  $("#textShare").onclick = async () => {
    if (!T.output.value) return;
    if (Platform.canShareText()) { try { await Platform.shareText(T.output.value); } catch (e) { /* cancelled */ } }
    else copyPlain(T.output.value);
  };

  const kdfProgress = (p) => (x) => p.set(x);
  async function runText(fn, okMsg, kind = "ok") {
    setStatus(T.status, "Working…");
    T.prog.show();
    try {
      const out = await busy([T.enc, T.dec], fn);
      T.output.value = typeof out === "string" ? out : out.text;
      setStatus(T.status, typeof okMsg === "function" ? okMsg(out)[0] : okMsg, typeof okMsg === "function" ? okMsg(out)[1] : kind);
    } catch (e) {
      T.output.value = "";
      setStatus(T.status, errText(e), "err");
      if (!(e instanceof SC.CryptoError)) console.error(e);
    } finally { T.prog.hide(); }
  }

  T.enc.onclick = () => {
    const text = T.input.value, m = segValue(T.method);
    if (!text) return setStatus(T.status, "Type the text to encrypt first.", "err");
    if (m === "aes") {
      if (!T.secret.value) return setStatus(T.status, "Enter a passphrase or generate a key.", "err");
      return runText(() => SC.encryptText(text, T.secret.value, kdfProgress(T.prog)), "Encrypted with AES-256-GCM.");
    }
    if (m === "rsa") {
      if (!T.pub) return setStatus(T.status, "Load the recipient's public key.", "err");
      return runText(() => SC.rsaEncrypt(text, T.pub, T.priv),
        T.priv ? "Encrypted and signed with your private key." : "Encrypted (not signed: load your private key to sign).");
    }
    try { T.output.value = SC.vigenere(text, T.vig.value); setStatus(T.status, "Encoded with Vigenère (not secure).", "warn"); }
    catch (e) { T.output.value = ""; setStatus(T.status, errText(e), "err"); }
  };
  T.dec.onclick = () => {
    const text = T.input.value, m = segValue(T.method);
    if (!text.trim()) return setStatus(T.status, "Paste the encrypted text into the input box first.", "err");
    if (m === "aes") return runText(() => SC.decryptText(text, T.secret.value, kdfProgress(T.prog)), "Decrypted. The text was not modified.");
    if (m === "rsa") {
      if (!T.priv) return setStatus(T.status, "Load your private key to decrypt.", "err");
      return runText(() => SC.rsaDecrypt(text, T.priv, T.pub), (r) => ({
        "verified": ["Decrypted. ✓ Signature verified: sent by the owner of the loaded public key.", "ok"],
        "not-checked": ["Decrypted. The message is signed: load the sender's public key to verify it.", "warn"],
        "unsigned": ["Decrypted. The message was not signed, so the sender is not proven.", "warn"],
      })[r.signature]);
    }
    try { T.output.value = SC.vigenere(text, T.vig.value, true); setStatus(T.status, "Decoded with Vigenère.", "warn"); }
    catch (e) { T.output.value = ""; setStatus(T.status, errText(e), "err"); }
  };

  function keySlot(el, isPrivate) {
    const name = $(".keyname", el), clear = $(".clear", el);
    const set = (key, label) => {
      if (isPrivate) T.priv = key; else T.pub = key;
      name.textContent = key ? `${label} · RSA ${key.bits}` : "Not loaded";
      name.classList.toggle("ok", !!key);
      clear.classList.toggle("hidden", !key);
    };
    clear.onclick = () => set(null);
    $(".load", el).onclick = async () => {
      const choice = await dialog({
        title: isPrivate ? "Load your private key" : "Load a public key",
        html: `<p class="muted small">Choose a .pem file, or paste the key text.</p><textarea id="pemPaste" rows="5" class="mono" placeholder="-----BEGIN ${isPrivate ? "PRIVATE" : "PUBLIC"} KEY-----"></textarea>`,
        buttons: [["Cancel", "ghost", false], ["Scan QR", "", "scan"], ["Choose file…", "", "file"], ["Use pasted key", "primary", "paste"]],
      });
      let pem = "", label = "pasted key";
      if (choice === "scan") {
        const t = await scanQR(isPrivate ? "Scan a private key" : "Scan a public key");
        if (t === null) return;
        pem = t; label = "scanned key";
      } else if (choice === "file") {
        const f = await pickFile(".pem,.key,.txt,application/x-pem-file,text/plain");
        if (!f) return;
        if (f.size > 1024 * 1024) return info("Not a key", "That file is too large to be a key.");
        pem = await f.text(); label = f.name;
      } else if (choice === "paste") pem = $("#pemPaste") ? $("#pemPaste").value : "";
      else return;
      try {
        let key;
        if (isPrivate) {
          let pw = "";
          if (SC.privateKeyIsEncrypted(pem)) {
            pw = await promptPassword("Key passphrase", "This private key is protected. Enter its passphrase:");
            if (pw === null) return;
          }
          key = await SC.loadPrivateKey(pem, pw);
        } else key = await SC.loadPublicKey(pem);
        set(key, label);
      } catch (e) { info("Could not load key", errText(e)); }
    };
  }
  keySlot($("#slotPub"), false);
  keySlot($("#slotPriv"), true);

  $("#genPair").onclick = async () => {
    const v = await dialog({
      title: "Generate RSA key pair",
      html: `<p class="muted small">Creates a private key (keep it secret) and a public key (share it). People encrypt to you with your public key; only your private key can decrypt.</p>
        <label class="lbl">Key size</label><select id="kpBits"><option value="2048">2048 bits</option><option value="3072" selected>3072 bits</option><option value="4096">4096 bits</option></select>
        <label class="lbl">Private key passphrase (recommended)</label><div class="secret"><input id="kpPw" type="password" autocomplete="off"><button class="eye" type="button"></button></div>
        <div class="secret"><input id="kpPw2" type="password" placeholder="Repeat passphrase" autocomplete="off"><button class="eye" type="button"></button></div>
        <p class="status err" id="kpErr"></p>`,
      buttons: [["Cancel", "ghost", false], ["Generate", "primary", "submit"]],
    });
    dialog.validate = null;
    if (v !== "submit") return;
    const bits = parseInt($("#kpBits").value, 10), pw = $("#kpPw").value, pw2 = $("#kpPw2").value;
    if (pw !== pw2) return info("Not generated", "The passphrases don't match.");
    if (pw && pw.length < 8) return info("Not generated", "Use at least 8 characters for the passphrase, or leave it empty.");
    toast("Generating keys…", 8000);
    let kp;
    try { kp = await SC.generateKeypair(bits, pw); } catch (e) { return info("Key generation failed", errText(e)); }
    toast("Keys generated");
    const pemBlob = (s) => new Blob([s], { type: "application/x-pem-file" });
    for (;;) {
      const c = await dialog({
        title: "Save your new keys",
        html: `<p>Save both files.<br><b>public_key.pem</b>: share this with people who send you messages.<br><b>private_key.pem</b>: keep it secret${pw ? " (protected by your passphrase)" : ""}.</p>`,
        buttons: [["Done", "ghost", "done"], ["Public key QR", "", "qr"], ["Save public key", "", "pub"], ["Save private key", "primary", "priv"]],
      });
      if (c === "qr") await showQR("Your public key", kp.publicPem, "Let someone scan this to send you encrypted messages. A public key is safe to share.");
      else if (c === "pub") await Platform.saveFile(pemBlob(kp.publicPem), "public_key.pem");
      else if (c === "priv") await Platform.saveFile(pemBlob(kp.privatePem), "private_key.pem");
      else break;
    }
  };

  // ================================================================ FILES
  const F = { items: [], result: null, resultName: "", secret: $("#fileSecret"), status: $("#fileStatus"),
    prog: progress($("#fileProg")), enc: $("#fileEnc"), dec: $("#fileDec") };
  const drop = $("#drop");
  const isEnc = (n) => n.toLowerCase().endsWith(SC.ENCRYPTED_SUFFIX);
  function setFiles(items, folder = "") {
    F.items = items; F.folder = folder; F.result = null;
    const n = items.length, one = n === 1 && !folder;
    $("#fileResult").classList.add("hidden");
    $("#fileList").classList.add("hidden"); $("#fileList").innerHTML = "";
    $("#fileName").textContent = !n ? "Tap to choose files" : one ? items[0].name : folder ? folder : `${n} files`;
    const size = humanSize(items.reduce((t, it) => t + it.file.size, 0));
    $("#fileMeta").textContent = !n ? "or drop them here"
      : `${one ? (isEnc(items[0].name) ? "SecureCipher encrypted file" : "File") : folder ? `Folder, ${n} file${n === 1 ? "" : "s"}` : items.slice(0, 3).map((it) => it.name).join(", ") + (n > 3 ? "…" : "")} · ${size} · tap to change`;
    setStatus(F.status, "");
  }
  const setFile = (f) => setFiles(f ? [{ name: f.name, file: f }] : []);
  const fromInput = (inp) => {
    const list = [...inp.files], top = list.length && list[0].webkitRelativePath ? list[0].webkitRelativePath.split("/")[0] : "";
    if (list.length) setFiles(list.map((f) => ({ name: f.webkitRelativePath || f.name, file: f })), top);
    inp.value = "";   // so choosing the same file again works
  };
  $("#fileInput").onchange = (e) => fromInput(e.target);
  if (!isNative && "webkitdirectory" in $("#fileInput") && matchMedia("(pointer: fine)").matches) {
    $("#folderPick").classList.remove("hidden");
    $("#folderPick").onclick = () => {
      const inp = document.createElement("input");
      inp.type = "file"; inp.webkitdirectory = true;
      inp.onchange = () => inp.files.length ? fromInput(inp) : toast("That folder is empty");
      inp.click();
    };
  }
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  async function readEntry(entry, prefix, out) {
    if (entry.isFile) out.push({ name: prefix + entry.name, file: await new Promise((ok, no) => entry.file(ok, no)) });
    else {
      const reader = entry.createReader();
      for (;;) {   // readEntries returns at most 100 at a time
        const some = await new Promise((ok, no) => reader.readEntries(ok, no));
        if (!some.length) break;
        for (const e of some) await readEntry(e, prefix + entry.name + "/", out);
      }
    }
  }
  drop.addEventListener("drop", async (e) => {
    const entries = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
    const plain = [...e.dataTransfer.files].map((f) => ({ name: f.name, file: f }));
    if (!entries.some((x) => x.isDirectory)) { if (plain.length) setFiles(plain); return; }
    try {
      const out = [];
      for (const x of entries) await readEntry(x, "", out);
      if (!out.length) return toast("That folder is empty");
      setFiles(out, entries.length === 1 ? entries[0].name : `${entries.length} items`);
    } catch (err) { setStatus(F.status, "That folder couldn't be read.", "err"); }
  });
  qrKeyButton($("#fileQR"), F.secret, "key");
  $("#fileGen").onclick = () => { F.secret.value = SC.generateKey(); showSecret(F.secret); toast("New random key generated. Save it somewhere safe."); };

  async function runFile(encrypt) {
    if (!F.items.length) return setStatus(F.status, "Choose a file first.", "err");
    if (!F.secret.value) return setStatus(F.status, "Enter the key or passphrase.", "err");
    if (encrypt && F.items.every((it) => isEnc(it.name)) &&
        !await confirmDlg("Already encrypted?", "This looks already encrypted. Encrypt it again?")) return;
    const secret = F.secret.value, items = F.items, single = items.length === 1 && !F.folder;
    if (!encrypt && !single) return decryptSeveral(items, secret);
    $("#fileResult").classList.add("hidden"); $("#fileList").classList.add("hidden");
    F.prog.show();
    const verb = encrypt ? "Encrypt" : "Decrypt";
    setStatus(F.status, SC.parseRawKey(secret) ? `${verb}ing…` : "Deriving key from passphrase…");
    try {
      const onProg = (d, t) => { F.prog.set(t ? d / t : 1); setStatus(F.status, `${verb}ing… ${humanSize(d)} of ${humanSize(t)}`); };
      const onKdf = (x) => F.prog.set(x);
      let name = items[0].name;
      const out = await busy([F.enc, F.dec], async () => {
        if (!encrypt) return SC.decryptFile(items[0].file, secret, onProg, onKdf);
        if (single) return SC.encryptFile(items[0].file, secret, onProg, onKdf);
        SC.checkNewPassphrase(secret);
        name = `${F.folder && !/^\d+ items$/.test(F.folder) ? F.folder : "files-" + new Date().toISOString().slice(0, 10)}.zip`;
        const zip = await SC.zipFiles(items, (d, t) => { F.prog.set(t ? d / t : 1); setStatus(F.status, `Packing… ${humanSize(d)} of ${humanSize(t)}`); });
        return SC.encryptFile(zip, secret, onProg, onKdf);
      });
      F.result = out;
      F.resultName = encrypt ? SC.defaultEncryptedName(name) : SC.defaultDecryptedName(name);
      F.prog.set(1);
      setStatus(F.status, `✓ ${verb}ed${single ? "" : ` ${items.length} file${items.length === 1 ? "" : "s"} into one`}: ${F.resultName} (${humanSize(out.size)}). Save or share it below.`, "ok");
      $("#fileResult").classList.remove("hidden");
      $("#fileShare").classList.toggle("hidden", !Platform.canShareFiles(out, F.resultName));
    } catch (e) {
      F.prog.hide();
      setStatus(F.status, errText(e), "err");
      if (!(e instanceof SC.CryptoError)) console.error(e);
    }
  }
  // Each file is decrypted on its own and gets its own Save button; one bad file doesn't stop the rest.
  async function decryptSeveral(all, secret) {
    const items = F.folder ? all.filter((it) => isEnc(it.name)) : all;
    if (!items.length) return setStatus(F.status, `There are no ${SC.ENCRYPTED_SUFFIX} files in that folder.`, "err");
    const ul = $("#fileList");
    ul.innerHTML = ""; ul.classList.remove("hidden"); $("#fileResult").classList.add("hidden");
    F.prog.show();
    let good = 0;
    await busy([F.enc, F.dec], async () => {
      for (const [i, it] of items.entries()) {
        setStatus(F.status, `Decrypting ${i + 1} of ${items.length}…`);
        const li = document.createElement("li"), name = SC.defaultDecryptedName(it.name.split("/").pop());
        try {
          const out = await SC.decryptFile(it.file, secret, (d, t) => F.prog.set(t ? d / t : 1), (x) => F.prog.set(x));
          li.innerHTML = `<span>${esc(name)}<small>${humanSize(out.size)}</small></span><button class="btn">Save</button>`;
          $("button", li).onclick = () => Platform.saveFile(out, name);
          good++;
        } catch (e) { li.innerHTML = `<span>${esc(it.name)}<small class="err">${esc(errText(e))}</small></span>`; }
        ul.appendChild(li);
      }
    });
    F.prog.set(1);
    setStatus(F.status, `${good === items.length ? "✓ " : ""}Decrypted ${good} of ${items.length} files.` + (good ? " Save them below." : ""), good === items.length ? "ok" : "err");
  }
  F.enc.onclick = () => runFile(true);
  F.dec.onclick = () => runFile(false);
  $("#fileSave").onclick = () => F.result && Platform.saveFile(F.result, F.resultName);
  $("#fileShare").onclick = async () => { if (F.result) try { await Platform.shareFile(F.result, F.resultName); } catch (e) { /* cancelled */ } };

  // ================================================================ STEGO
  const MAX_PIXELS = 40e6;
  bindSegmented($("#stegoMode"), (v) => $$("[data-stego]").forEach((c) => c.classList.toggle("hidden", c.dataset.stego !== v)));

  async function loadPixels(file) {
    let bmp;
    try { bmp = await createImageBitmap(file, { premultiplyAlpha: "none", colorSpaceConversion: "none" }); }
    catch (e) { throw new SC.CryptoError("Could not open this image. Use PNG, JPEG, BMP or WebP."); }
    if (bmp.width * bmp.height > MAX_PIXELS) throw new SC.CryptoError("This image is too large for this device. Use a smaller one.");
    const c = document.createElement("canvas");
    c.width = bmp.width; c.height = bmp.height;
    const ctx = c.getContext("2d", { willReadFrequently: true, colorSpace: "srgb" });
    ctx.drawImage(bmp, 0, 0);
    const img = ctx.getImageData(0, 0, c.width, c.height, { colorSpace: "srgb" });
    bmp.close && bmp.close();
    return { canvas: c, ctx, img };
  }
  function imagePicker(el, onPick) {
    const st = { file: null, w: 0, h: 0 };
    st.set = (f) => $("input", el).onchange({ target: { files: [f], value: "" } });
    $("input", el).onchange = async (e) => {
      const f = e.target.files[0]; if (!f) return;
      try {
        const bmp = await createImageBitmap(f);
        st.file = f; st.w = bmp.width; st.h = bmp.height; bmp.close && bmp.close();
      } catch (err) { return info("Can't use this image", "Could not open this image. Use PNG, JPEG, BMP or WebP."); }
      const img = $("img", el);
      if (img.src) URL.revokeObjectURL(img.src);
      img.src = URL.createObjectURL(f);
      $(".imgname", el).textContent = f.name;
      $(".imgmeta", el).textContent = `${st.w} × ${st.h} px · holds about ${SC.stegoCapacity(st.w, st.h).toLocaleString()} characters`;
      e.target.value = "";
      onPick && onPick();
    };
    return st;
  }
  const S = { msg: $("#stegoMsg"), pw: $("#stegoPw"), count: $("#stegoCount"), prog: progress($("#stegoProg")), result: null, resultName: "" };
  S.cover = imagePicker($("#coverPick"), updateCount);
  S.secret = imagePicker($("#secretPick"));
  function updateCount() {
    const n = new TextEncoder().encode(S.msg.value).length;
    if (!S.cover.file) { S.count.textContent = `${n.toLocaleString()} characters`; S.count.className = "hint"; return; }
    const cap = SC.stegoCapacity(S.cover.w, S.cover.h);
    S.count.textContent = `${n.toLocaleString()} / ${cap.toLocaleString()} characters` + (n > cap ? "  (too long for this image)" : "") +
      (S.pw.value ? "  (a password adds ~35%)" : "");
    S.count.className = n > cap ? "status err" : "hint";
  }
  S.msg.oninput = updateCount; S.pw.oninput = updateCount; updateCount();

  $("#stegoHide").onclick = async () => {
    if (!S.cover.file) return info("No image", "Choose a cover image first.");
    if (!S.msg.value) return info("No message", "Type the message to hide.");
    $("#stegoResult").classList.add("hidden");
    S.prog.show();
    try {
      await busy([$("#stegoHide")], async () => {
        const payload = await SC.stegoPayload(S.msg.value, S.pw.value, (x) => S.prog.set(x * 0.8));
        const { canvas, ctx, img } = await loadPixels(S.cover.file);
        const need = new TextEncoder().encode(payload).length + 16;
        const cap = SC.stegoCapacity(canvas.width, canvas.height);
        if (need > cap) throw new SC.CryptoError(`The image is too small for this message: it holds about ${cap.toLocaleString()} characters, the message needs ${need.toLocaleString()}.`);
        SC.stegoEmbed(img.data, canvas.width, canvas.height, payload);
        ctx.putImageData(img, 0, 0);
        // verify before handing it over: read the pixels back and check the message is intact
        const check = ctx.getImageData(0, 0, canvas.width, canvas.height);
        if (SC.stegoExtract(check.data, canvas.width, canvas.height) !== payload)
          throw new SC.CryptoError("This browser altered the image while saving, so the message would be lost. Try another browser.");
        S.result = await new Promise((res) => canvas.toBlob(res, "image/png"));
        S.resultName = S.cover.file.name.replace(/\.[^.]+$/, "") + "_hidden.png";
      });
      S.prog.set(1);
      $("#stegoResult").classList.remove("hidden");
      $("#stegoShare").classList.toggle("hidden", !Platform.canShareFiles(S.result, S.resultName));
      toast(S.pw.value ? "Message hidden and encrypted" : "Message hidden (no password)");
    } catch (e) { info("Could not hide the message", errText(e)); }
    finally { setTimeout(() => S.prog.hide(), 400); }
  };
  $("#stegoSave").onclick = () => S.result && Platform.saveFile(S.result, S.resultName);
  $("#stegoShare").onclick = async () => { if (S.result) try { await Platform.shareFile(S.result, S.resultName); } catch (e) { /* cancelled */ } };

  $("#stegoReveal").onclick = async () => {
    const st = $("#revealStatus"), out = $("#revealOut"), pr = progress($("#revealProg"));
    if (!S.secret.file) return info("No image", "Choose the image to read.");
    out.value = ""; setStatus(st, "Reading…");
    pr.show();
    try {
      await busy([$("#stegoReveal")], async () => {
        const { canvas, img } = await loadPixels(S.secret.file);
        const payload = SC.stegoExtract(img.data, canvas.width, canvas.height);
        out.value = await SC.stegoOpenPayload(payload, $("#revealPw").value, (x) => pr.set(x));
      });
      setStatus(st, "✓ Hidden message found.", "ok");
    } catch (e) {
      setStatus(st, errText(e), "err");
      if (e instanceof SC.PasswordRequired) $("#revealPw").focus();
    } finally { pr.hide(); }
  };
  $("#revealCopy").onclick = () => $("#revealOut").value && copyPlain($("#revealOut").value);

  // ================================================================ VAULT storage (IndexedDB)
  const DB = {
    db: null,
    open() {
      if (this.db) return Promise.resolve(this.db);
      return new Promise((res, rej) => {
        const r = indexedDB.open("securecipher", 1);
        r.onupgradeneeded = () => {
          const db = r.result;
          const u = db.createObjectStore("users", { keyPath: "id" });
          u.createIndex("uname", "uname", { unique: true });
          const e = db.createObjectStore("entries", { keyPath: "id" });
          e.createIndex("userId", "userId");
        };
        r.onsuccess = () => { this.db = r.result; res(this.db); };
        r.onerror = () => rej(new SC.CryptoError("This browser blocked storage (private mode?), so the vault can't be used."));
      });
    },
    async tx(stores, mode, fn) {
      const db = await this.open();
      return new Promise((res, rej) => {
        const t = db.transaction(stores, mode);
        let out;
        Promise.resolve(fn(t)).then((v) => { out = v; });
        t.oncomplete = () => res(out);
        t.onerror = t.onabort = () => rej(t.error || new Error("storage error"));
      });
    },
    req: (r) => new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); }),
    userByName(name) { return this.tx(["users"], "readonly", (t) => this.req(t.objectStore("users").index("uname").get(name.trim().toLowerCase()))); },
    putUser(u) { return this.tx(["users"], "readwrite", (t) => { t.objectStore("users").put(u); }); },
    entries(userId) { return this.tx(["entries"], "readonly", (t) => this.req(t.objectStore("entries").index("userId").getAll(userId))); },
    putEntry(e) { return this.tx(["entries"], "readwrite", (t) => { t.objectStore("entries").put(e); }); },
    putEntries(list) { return this.tx(["entries"], "readwrite", (t) => { const s = t.objectStore("entries"); list.forEach((e) => s.put(e)); }); },
    deleteEntry(id) { return this.tx(["entries"], "readwrite", (t) => { t.objectStore("entries").delete(id); }); },
    async deleteUser(userId) {
      const ids = (await this.entries(userId)).map((e) => e.id);
      return this.tx(["users", "entries"], "readwrite", (t) => {
        ids.forEach((id) => t.objectStore("entries").delete(id));
        t.objectStore("users").delete(userId);
      });
    },
  };
  const uid = () => SC.b64encode(SC.random(12), true);
  const now = () => Math.floor(Date.now() / 1000);

  const Vault = {
    session: null,
    async create(username, master, onKdf) {
      username = username.trim();
      if (!username) throw new SC.CryptoError("Choose a username.");
      SC.checkMasterPassword(master);
      if (await DB.userByName(username)) throw new SC.CryptoError("That username already exists on this device.");
      const salt = SC.random(16);
      const { auth, wrap } = await SC.splitMaster(master, salt, onKdf);
      const vaultKey = SC.random(32);
      const user = { id: uid(), username, uname: username.toLowerCase(), salt, authHash: await SC.sha256(auth),
        wrappedKey: await SC.seal(wrap, vaultKey, SC.vaultKeyAad(username)), created: now() };
      await DB.putUser(user);
      if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
      return this._open(user, vaultKey);
    },
    async login(username, master, onKdf) {
      const user = await DB.userByName(username || "");
      const { auth, wrap } = await SC.splitMaster(master || " ", user ? user.salt : new Uint8Array(16), onKdf);
      if (!user || !SC.equal(await SC.sha256(auth), user.authHash)) throw new SC.CryptoError("Wrong username or master password.");
      const vaultKey = await SC.open(wrap, user.wrappedKey, SC.vaultKeyAad(user.username));
      if (!vaultKey) throw new SC.CryptoError("The vault is damaged and cannot be unlocked.");
      return this._open(user, vaultKey);
    },
    _open(user, vaultKey) { this.session = { user, key: vaultKey }; settings.set("lastUser", user.username); return this.session; },
    // fingerprint / face unlock (Android app only): the phone's keystore wraps the vault key
    async bioEnable() {
      const s = this.session, r = await Platform.bioEnroll(s.user.id, SC.b64encode(s.key));
      if (r.status !== "ok") return r.status;
      s.user.bio = r.data;
      await DB.putUser(s.user);
      return "ok";
    },
    async bioDisable(user) {
      Platform.bioForget(user.id);
      delete user.bio;
      await DB.putUser(user);
    },
    async bioLogin(username) {
      const user = await DB.userByName(username);
      if (!user || !user.bio) return { status: "none" };
      const r = await Platform.bioUnlock(user.id, user.bio);
      if (r.status === "invalid") { await this.bioDisable(user); return r; }
      if (r.status !== "ok") return r;
      const key = SC.b64decode(r.data);
      if (!key || key.length !== 32) return { status: "error" };
      this._open(user, key);
      return { status: "ok" };
    },
    lock() { if (this.session) { this.session.key.fill(0); this.session = null; } },
    async list() {
      const s = this.session; if (!s) throw new SC.CryptoError("The vault is locked.");
      const rows = await DB.entries(s.user.id);
      const out = [];
      for (const r of rows) {
        const pt = await SC.open(s.key, r.blob, SC.entryAad(s.user.id, r.id));
        let d;
        try { d = pt ? JSON.parse(SC.fromUtf8(pt)) : null; } catch (e) { d = null; }
        out.push(Object.assign({ id: r.id, updated: r.updated }, d || { site: "(damaged entry)", username: "", password: "", notes: "" }));
      }
      return out.sort((a, b) => a.site.toLowerCase().localeCompare(b.site.toLowerCase()) || a.username.localeCompare(b.username));
    },
    async seal(e, userId = this.session.user.id) {
      const data = SC.utf8(JSON.stringify({ site: e.site, username: e.username, password: e.password, notes: e.notes }));
      return { id: e.id, userId, blob: await SC.seal(this.session.key, data, SC.entryAad(userId, e.id)), updated: now() };
    },
    async save(e) {
      if (!e.site.trim()) throw new SC.CryptoError("Enter a website or app name.");
      e.id = e.id || uid();
      const rec = await this.seal(e);
      await DB.putEntry(rec);
      e.updated = rec.updated;
      return e;
    },
    remove(id) { return DB.deleteEntry(id); },
    async changeMaster(old, neu, onKdf) {
      const u = this.session.user;
      await this.login(u.username, old, onKdf);
      SC.checkMasterPassword(neu);
      const salt = SC.random(16);
      const { auth, wrap } = await SC.splitMaster(neu, salt, onKdf);
      Object.assign(u, { salt, authHash: await SC.sha256(auth), wrappedKey: await SC.seal(wrap, this.session.key, SC.vaultKeyAad(u.username)) });
      await DB.putUser(u);
      // login() above replaced the session's account record with the one read before the change;
      // keep the updated one, or a backup exported now would still need the old password
      this.session.user = u;
    },
    async exportBackup() {
      const u = this.session.user, rows = await DB.entries(u.id), b = (x) => SC.b64encode(x);
      return JSON.stringify({
        format: "securecipher-vault-backup", version: 1, created: new Date().toISOString(), app: "SecureCipher web " + VERSION,
        username: u.username, user_id: u.id, salt: b(u.salt), auth_hash: b(u.authHash), wrapped_key: b(u.wrappedKey),
        entries: rows.map((r) => ({ id: r.id, blob: b(r.blob), updated: r.updated })),
      }, null, 1);
    },
  };

  function parseBackup(text) {
    let j;
    try { j = JSON.parse(text); } catch (e) { j = null; }
    const d = (s) => (typeof s === "string" ? SC.b64decode(s) : null);
    if (!j || j.format !== "securecipher-vault-backup" || j.version !== 1) throw new SC.CryptoError("This isn't a SecureCipher vault backup file.");
    const out = { username: String(j.username), userId: String(j.user_id), salt: d(j.salt), authHash: d(j.auth_hash), wrappedKey: d(j.wrapped_key),
      entries: (j.entries || []).map((e) => ({ id: String(e.id), blob: d(e.blob), updated: e.updated | 0 })) };
    if (!out.salt || !out.authHash || !out.wrappedKey || out.entries.some((e) => !e.blob)) throw new SC.CryptoError("The backup file is damaged.");
    return out;
  }
  async function unlockBackup(bk, master, onKdf) {
    const { auth, wrap } = await SC.splitMaster(master, bk.salt, onKdf);
    if (!SC.equal(await SC.sha256(auth), bk.authHash)) throw new SC.CryptoError("Wrong master password for this backup.");
    const key = await SC.open(wrap, bk.wrappedKey, SC.vaultKeyAad(bk.username));
    if (!key) throw new SC.CryptoError("The backup is damaged.");
    return key;
  }

  // ================================================================ VAULT UI
  const V = { list: [], current: null, dirty: false, failures: 0, lockedUntil: 0 };
  const authProg = progress($("#authProg"));
  bindSegmented($("#authMode"), (v) => { $("#unlockForm").classList.toggle("hidden", v !== "unlock"); $("#createForm").classList.toggle("hidden", v !== "create"); });

  function strength(pw) {
    if (!pw) return [0, ""];
    let pool = 0;
    if (/[a-z]/.test(pw)) pool += 26; if (/[A-Z]/.test(pw)) pool += 26; if (/\d/.test(pw)) pool += 10; if (/[^A-Za-z0-9]/.test(pw)) pool += 33;
    let bits = Math.min(pw.length, new Set(pw).size * 2) * Math.log2(Math.max(pool, 2));
    if (COMMON.has(pw.toLowerCase())) bits = 0;
    for (const [lim, s, t] of [[28, 0, "Very weak"], [40, 1, "Weak"], [60, 2, "Fair"], [80, 3, "Strong"]]) if (bits < lim) return [s, t];
    return [4, "Very strong"];
  }
  const COMMON = new Set(["password", "password1", "password123", "123456", "12345678", "123456789", "qwerty", "111111", "abc123",
    "letmein", "iloveyou", "admin", "welcome", "monkey", "dragon", "qwertyuiop", "1234567890", "passw0rd"]);
  function meter(el, pw) {
    const [s, t] = strength(pw), cols = ["var(--danger)", "var(--danger)", "var(--warning)", "var(--success)", "var(--success)"];
    const filled = pw ? Math.max(1, s) : 0;
    $$("i", el).forEach((b, i) => (b.style.background = i < filled ? cols[s] : ""));
    $("span", el).textContent = t;
  }
  function genPassword(len = 20) {
    const a = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*()-_=+[]{};:,.?";
    for (;;) {
      const r = new Uint32Array(len); crypto.getRandomValues(r);
      // rejection sampling keeps every character equally likely
      let pw = "";
      for (let i = 0; pw.length < len; i++) {
        if (i >= len) { crypto.getRandomValues(r); i = 0; }
        if (r[i] < Math.floor(0x100000000 / a.length) * a.length) pw += a[r[i] % a.length];
      }
      if (/[a-z]/.test(pw) && /[A-Z]/.test(pw) && /\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) return pw;
    }
  }
  window.SC_genPassword = genPassword;
  $("#cPw").oninput = () => meter($("#cMeter"), $("#cPw").value);

  // show "Unlock with fingerprint" when the typed vault has it turned on
  async function updateBioButton() {
    const btn = $("#bioBtn");
    if (Platform.bioStatus() !== "ok") return btn.classList.add("hidden");
    const name = $("#uUser").value.trim();
    const user = name ? await DB.userByName(name).catch(() => null) : null;
    btn.classList.toggle("hidden", !(user && user.bio));
  }
  $("#uUser").addEventListener("input", updateBioButton);
  $("#bioBtn").onclick = async () => {
    const msg = $("#unlockMsg");
    const r = await busy([$("#bioBtn"), $("#unlockBtn")], () => Vault.bioLogin($("#uUser").value.trim()));
    if (r.status === "ok") { setStatus(msg, ""); return openVault(); }
    const why = {
      invalid: "Fingerprints or faces on this phone changed, so fingerprint unlock was turned off. Unlock with your master password, then turn it on again (More ▾).",
      lockout: "Too many tries. Unlock with your master password.",
      error: "Fingerprint unlock didn't work. Use your master password.",
    }[r.status];
    if (why) setStatus(msg, why, "err");
    if (r.status === "invalid") updateBioButton();
    $("#uPw").focus();
  };

  $("#unlockForm").onsubmit = async (e) => {
    e.preventDefault();
    const msg = $("#unlockMsg"), wait = V.lockedUntil - Date.now();
    if (wait > 0) return setStatus(msg, `Too many attempts. Try again in ${Math.ceil(wait / 1000)} s.`, "err");
    const user = $("#uUser").value.trim(), pw = $("#uPw").value;
    if (!user || !pw) return setStatus(msg, "Enter your username and master password.", "err");
    setStatus(msg, "Unlocking…"); authProg.show();
    try {
      await busy([$("#unlockBtn"), $("#createBtn")], () => Vault.login(user, pw, (x) => authProg.set(x)));
      V.failures = 0; setStatus(msg, ""); openVault();
    } catch (err) {
      V.failures++;
      let t = errText(err);
      if (V.failures >= 3) { const d = Math.min(2 ** (V.failures - 2), 60); V.lockedUntil = Date.now() + d * 1000; t += ` Wait ${d} s before trying again.`; }
      setStatus(msg, t, "err"); $("#uPw").value = ""; $("#uPw").focus();
    } finally { authProg.hide(); }
  };
  $("#createForm").onsubmit = async (e) => {
    e.preventDefault();
    const msg = $("#createMsg"), user = $("#cUser").value.trim(), pw = $("#cPw").value, pw2 = $("#cPw2").value;
    try {
      if (!user) throw new SC.CryptoError("Choose a username.");
      SC.checkMasterPassword(pw);
      if (pw !== pw2) throw new SC.CryptoError("The two master passwords don't match.");
    } catch (err) { return setStatus(msg, errText(err), "err"); }
    setStatus(msg, "Creating…"); authProg.show();
    try {
      await busy([$("#unlockBtn"), $("#createBtn")], () => Vault.create(user, pw, (x) => authProg.set(x)));
      setStatus(msg, ""); openVault();
      toast("Vault created. Export a backup now and then (More ▾).", 4000);
    } catch (err) { setStatus(msg, errText(err), "err"); }
    finally { authProg.hide(); }
  };
  $("#restoreBtn").onclick = async () => {
    const f = await pickFile(".json,application/json");
    if (!f) return;
    try {
      const bk = parseBackup(await f.text());
      if (await DB.userByName(bk.username))
        throw new SC.CryptoError(`A vault named “${bk.username}” already exists on this device. Unlock it and use More ▾ → Import entries instead.`);
      const pw = await promptPassword("Restore backup", `Enter the master password of “${bk.username}” to check the backup:`);
      if (pw === null) return;
      authProg.show();
      const key = await unlockBackup(bk, pw, (x) => authProg.set(x));
      for (const e of bk.entries) if (!await SC.open(key, e.blob, SC.entryAad(bk.userId, e.id))) throw new SC.CryptoError("The backup is damaged.");
      const sameIds = /^[A-Za-z0-9_-]{16}$/.test(bk.userId);
      if (sameIds) {
        // a backup made by this web app: store it unchanged
        const user = { id: bk.userId, username: bk.username, uname: bk.username.toLowerCase(), salt: bk.salt, authHash: bk.authHash, wrappedKey: bk.wrappedKey, created: now() };
        await DB.putUser(user);
        await DB.putEntries(bk.entries.map((e) => ({ id: e.id, userId: bk.userId, blob: e.blob, updated: e.updated })));
      } else {
        // from another source: same password, entries re-bound to new ids
        const user = { id: uid(), username: bk.username, uname: bk.username.toLowerCase(), salt: bk.salt, authHash: bk.authHash, wrappedKey: bk.wrappedKey, created: now() };
        Vault._open(user, key);
        const recs = [];
        for (const e of bk.entries) {
          const d = JSON.parse(SC.fromUtf8(await SC.open(key, e.blob, SC.entryAad(bk.userId, e.id))));
          recs.push(await Vault.seal(Object.assign(d, { id: uid() }), user.id));
        }
        Vault.lock();
        await DB.putUser(user);
        await DB.putEntries(recs);
      }
      authProg.hide();
      if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
      info("Vault restored", `Restored “${bk.username}” with ${bk.entries.length} entr${bk.entries.length === 1 ? "y" : "ies"}. Unlock it with its master password.`);
      $("#uUser").value = bk.username;
    } catch (err) { authProg.hide(); info("Not restored", errText(err)); }
  };

  function updateBioMenu() {
    const item = $('#vaultMenu [data-act="bio"]');
    const ok = Platform.bioStatus() === "ok" || (Vault.session && Vault.session.user.bio);
    item.classList.toggle("hidden", !ok);
    item.textContent = Vault.session && Vault.session.user.bio ? "Turn off fingerprint unlock for this vault" : "Turn on fingerprint unlock for this vault";
  }
  async function openVault() {
    updateBioMenu();
    $("#vaultAuth").classList.add("hidden");
    $("#vaultView").classList.remove("hidden");
    $("#vaultWho").textContent = `${Vault.session.user.username}'s vault`;
    ["#uPw", "#cPw", "#cPw2"].forEach((s) => ($(s).value = ""));
    meter($("#cMeter"), "");
    V.current = null; V.dirty = false; $("#vaultSearch").value = "";
    lastActivity = Date.now();
    await refreshList();
    showEntry(undefined);
  }
  async function refreshList(selectId) {
    V.list = await Vault.list();
    const q = $("#vaultSearch").value.trim().toLowerCase(), ul = $("#entryList");
    ul.innerHTML = "";
    let shown = 0;
    for (const e of V.list) {
      if (q && !e.site.toLowerCase().includes(q) && !e.username.toLowerCase().includes(q)) continue;
      const li = document.createElement("li");
      li.innerHTML = `<span>${esc(e.site)}</span>${e.username ? `<small>${esc(e.username)}</small>` : ""}`;
      li.dataset.id = e.id;
      li.classList.toggle("on", e.id === (selectId || (V.current && V.current.id)));
      ul.appendChild(li); shown++;
    }
    const n = V.list.length;
    $("#entryCount").textContent = `${n} entr${n === 1 ? "y" : "ies"}` + (q ? ` · ${shown} shown` : "");
  }
  $("#vaultSearch").oninput = () => refreshList();
  async function confirmDiscard() { return !V.dirty || confirmDlg("Unsaved changes", "Discard the changes to this entry?", "Discard", true); }
  $("#entryList").onclick = async (e) => {
    const li = e.target.closest("li"); if (!li) return;
    if (!await confirmDiscard()) return;
    showEntry(V.list.find((x) => x.id === li.dataset.id));
    refreshList();
  };
  function showEntry(e) {
    const grid = $(".vaultgrid");
    if (e === undefined) { V.current = null; grid.classList.remove("editing"); $("#entryDetail").classList.add("hidden"); $("#entryEmpty").classList.remove("hidden"); return; }
    V.current = e;
    $("#eSite").value = e ? e.site : ""; $("#eUser").value = e ? e.username : ""; $("#ePw").value = e ? e.password : "";
    $("#eNotes").value = e ? e.notes || "" : "";
    hideSecret($("#ePw")); meter($("#eMeter"), $("#ePw").value);
    $("#entryTitle").textContent = e ? e.site : "New entry";
    $("#entryUpdated").textContent = e && e.updated ? "Updated " + new Date(e.updated * 1000).toLocaleDateString() : "";
    $("#eDelete").classList.toggle("hidden", !e);
    V.dirty = false;
    grid.classList.add("editing");
    $("#entryDetail").classList.remove("hidden"); $("#entryEmpty").classList.add("hidden");
  }
  ["#eSite", "#eUser", "#ePw", "#eNotes"].forEach((s) => $(s).addEventListener("input", () => { V.dirty = true; }));
  $("#ePw").addEventListener("input", () => meter($("#eMeter"), $("#ePw").value));
  $("#newEntry").onclick = async () => { if (await confirmDiscard()) { showEntry(null); refreshList("-"); $("#eSite").focus(); } };
  $("#entryBack").onclick = async () => { if (await confirmDiscard()) { showEntry(undefined); refreshList(); } };
  $("#eGen").onclick = async () => {
    if ($("#ePw").value && !await confirmDlg("Replace password?", "Replace the current password with a new random one?", "Replace")) return;
    $("#ePw").value = genPassword(); showSecret($("#ePw")); meter($("#eMeter"), $("#ePw").value); V.dirty = true;
  };
  $("#ePwCopy").onclick = () => $("#ePw").value && copySecret($("#ePw").value, "Password copied");
  $("#eUserCopy").onclick = () => $("#eUser").value && copySecret($("#eUser").value, "Username copied");
  $("#eSave").onclick = async () => {
    const e = Object.assign({}, V.current || {}, { site: $("#eSite").value.trim(), username: $("#eUser").value.trim(),
      password: $("#ePw").value, notes: $("#eNotes").value });
    try { const saved = await Vault.save(e); V.dirty = false; await refreshList(saved.id); showEntry(V.list.find((x) => x.id === saved.id)); toast("Saved"); }
    catch (err) { info("Can't save", errText(err)); }
  };
  $("#eDelete").onclick = async () => {
    if (!V.current || !await confirmDlg("Delete entry", `Delete “${V.current.site}” permanently?`, "Delete", true)) return;
    await Vault.remove(V.current.id); V.dirty = false; showEntry(undefined); refreshList();
  };
  function lockVault(force = false) {
    if (!Vault.session) return Promise.resolve(true);
    const go_ = () => {
      Vault.lock(); V.list = []; V.current = null; V.dirty = false;
      $("#entryList").innerHTML = ""; ["#eSite", "#eUser", "#ePw", "#eNotes", "#vaultSearch"].forEach((s) => ($(s).value = ""));
      $("#vaultView").classList.add("hidden"); $("#vaultAuth").classList.remove("hidden"); $("#vaultMenu").classList.add("hidden");
      $("#uUser").value = settings.get("lastUser", ""); updateBioButton();
      $('#authMode [data-v="unlock"]').click();
      return true;
    };
    if (force || !V.dirty) return Promise.resolve(go_());
    return confirmDlg("Unsaved changes", "Lock the vault and discard unsaved changes?", "Lock", true).then((ok) => ok && go_());
  }
  $("#lockBtn").onclick = () => lockVault();
  $("#vaultMenuBtn").onclick = () => $("#vaultMenu").classList.toggle("hidden");
  // password health: weak, reused, old and empty passwords (same rules as core/health.py)
  const OLD_AFTER_DAYS = 365;
  function healthReport(entries, nowSec = Date.now() / 1000) {
    const weak = [], old = [], empty = [], byPw = new Map();
    for (const e of entries) {
      if (!e.password) { empty.push(e.id); continue; }
      if (strength(e.password)[0] <= 1) weak.push(e.id);
      if (e.updated && nowSec - e.updated > OLD_AFTER_DAYS * 86400) old.push(e.id);
      if (!byPw.has(e.password)) byPw.set(e.password, []);
      byPw.get(e.password).push(e.id);
    }
    const reused = [...byPw.values()].filter((ids) => ids.length > 1);
    const issues = new Map();
    for (const [kind, ids] of [["weak", weak], ["reused", reused.flat()], ["old", old], ["empty", empty]])
      for (const i of ids) { if (!issues.has(i)) issues.set(i, []); issues.get(i).push(kind); }
    return { weak, reused, old, empty, issues };
  }
  async function showHealth() {
    const entries = await Vault.list();
    const r = healthReport(entries);
    const byId = new Map(entries.map((e) => [e.id, e]));
    const reuseCount = new Map(r.reused.flatMap((g) => g.map((i) => [i, g.length])));
    const nReused = r.reused.reduce((n, g) => n + g.length, 0);
    const words = { weak: "Weak password", old: "Not changed in over a year", empty: "No password" };
    let html;
    if (!entries.length) html = `<p>Your vault is empty.</p>`;
    else if (!r.issues.size) html = `<p class="ok">✓ All ${entries.length} passwords look good: none are weak, reused or old.</p>`;
    else {
      const parts = [r.weak.length && `${r.weak.length} weak`, nReused && `${nReused} reused`,
        r.old.length && `${r.old.length} older than a year`, r.empty.length && `${r.empty.length} empty`].filter(Boolean);
      const order = [...r.issues.keys()].sort((a, b) => r.issues.get(b).length - r.issues.get(a).length ||
        byId.get(a).site.toLowerCase().localeCompare(byId.get(b).site.toLowerCase()));
      html = `<p>${r.issues.size} of ${entries.length} entries need attention: ${parts.join(", ")}.</p>
        <p class="muted small">Tap one to open it, then use Generate for a new password (and change it on the website too).</p>
        <ul class="entries health">${order.map((i) => {
          const e = byId.get(i);
          const why = r.issues.get(i).map((k) => k === "reused"
            ? `Same password as ${reuseCount.get(i) - 1} other entr${reuseCount.get(i) === 2 ? "y" : "ies"}` : words[k]);
          return `<li data-id="${esc(i)}"><span>${esc(e.site)}${e.username ? ` · ${esc(e.username)}` : ""}</span><small class="warn">${esc(why.join(" · "))}</small></li>`;
        }).join("")}</ul>`;
    }
    let chosen = null;
    await dialog({ title: "Password health", html, buttons: [["Close", "primary", true]],
      onOpen: (body) => { const ul = $("ul", body); if (ul) ul.onclick = (ev) => {
        const li = ev.target.closest("li"); if (!li) return;
        chosen = li.dataset.id; $("#dlgBtns button").click();
      }; } });
    if (chosen !== null && await confirmDiscard()) {
      $("#vaultSearch").value = "";
      await refreshList(chosen);
      showEntry(V.list.find((x) => x.id === chosen));
    }
  }

  // adds entries, skipping those already in this vault (same site, username, password, notes)
  async function addEntries(items) {
    const fp = (e) => JSON.stringify([e.site.trim().toLowerCase(), e.username, e.password, e.notes || ""]);
    const have = new Set((await Vault.list()).map(fp));
    let added = 0, skipped = 0;
    for (const it of items) {
      if (have.has(fp(it))) { skipped++; continue; }
      await Vault.save({ id: null, ...it, site: it.site || "(no name)" }); have.add(fp(it)); added++;
    }
    await refreshList();
    return [added, skipped];
  }
  $("#vaultMenu").onclick = async (e) => {
    const b = e.target.closest("button"); if (!b) return;
    $("#vaultMenu").classList.add("hidden");
    const act = b.dataset.act;
    if (act === "export") {
      const name = `securecipher-vault-${Vault.session.user.username}-${new Date().toISOString().slice(0, 10)}.json`;
      await Platform.saveFile(new Blob([await Vault.exportBackup()], { type: "application/json" }), name);
      settings.set("lastBackup", String(Date.now()));
      info("Backup saved", "The backup is encrypted with your master password. Keep a copy somewhere other than this device: you can restore it here, on another phone, or in SecureCipher on your computer (Password vault → Restore from a backup).");
    } else if (act === "health") {
      await showHealth();
    } else if (act === "csv") {
      const go = await dialog({ title: "Import from another password manager",
        html: `<p>In the other app (Chrome, Firefox, Samsung Pass, Bitwarden, 1Password, LastPass, KeePass, Proton Pass…), export your passwords as a <b>CSV file</b>, then choose it here.</p>
          <p class="warn small">⚠ That file holds every password unencrypted. Delete it (and empty the trash) once the import is done.</p>`,
        buttons: [["Cancel", "ghost", false], ["Choose the CSV file…", "primary", true]] });
      if (go !== true) return;
      const f = await pickFile(".csv,text/csv,text/comma-separated-values,text/plain"); if (!f) return;
      try {
        if (f.size > SC.MAX_CSV_BYTES) throw new SC.CryptoError("That file is too large to be a password export.");
        const { entries, skipped: empty } = SC.parsePasswordCsv(await f.text());
        const [added, dupes] = await addEntries(entries);
        info("Import complete", `Added ${added} entr${added === 1 ? "y" : "ies"}` +
          (dupes ? `; ${dupes} ${dupes === 1 ? "was" : "were"} already here` : "") +
          (empty ? `; skipped ${empty} without a username or password (notes, cards)` : "") +
          `.\n\nNow delete “${f.name}”: it holds your passwords unencrypted.`);
      } catch (err) { info("Not imported", errText(err)); }
    } else if (act === "import") {
      const f = await pickFile(".json,application/json"); if (!f) return;
      try {
        const bk = parseBackup(await f.text());
        const pw = await promptPassword("Import entries", `Enter the master password of the backup “${bk.username}”:`);
        if (pw === null) return;
        toast("Checking the backup…", 6000);
        const key = await unlockBackup(bk, pw);
        // decrypt everything first, so a damaged backup imports nothing
        const items = [];
        for (const e of bk.entries) {
          const pt = await SC.open(key, e.blob, SC.entryAad(bk.userId, e.id));
          if (!pt) throw new SC.CryptoError("The backup is damaged or was modified.");
          const d = JSON.parse(SC.fromUtf8(pt));
          items.push({ id: null, site: String(d.site || "(no name)"), username: String(d.username || ""),
            password: String(d.password || ""), notes: String(d.notes || "") });
        }
        key.fill(0);
        const [added, skipped] = await addEntries(items);
        info("Import complete", `Added ${added} entr${added === 1 ? "y" : "ies"}` +
          (skipped ? `; ${skipped} ${skipped === 1 ? "was" : "were"} already here.` : "."));
      } catch (err) { info("Import failed", errText(err)); }
    } else if (act === "master") {
      const v = await dialog({
        title: "Change master password",
        html: `<div class="secret"><input id="mOld" type="password" placeholder="Current master password"><button class="eye" type="button"></button></div>
          <div class="secret"><input id="mNew" type="password" placeholder="New, at least ${SC.MIN_MASTER_LEN} characters"><button class="eye" type="button"></button></div>
          <div class="secret"><input id="mNew2" type="password" placeholder="Repeat new password"><button class="eye" type="button"></button></div>`,
        buttons: [["Cancel", "ghost", false], ["Change", "primary", "submit"]],
      });
      if (v !== "submit") return;
      if ($("#mNew").value !== $("#mNew2").value) return info("Not changed", "The new passwords don't match.");
      try { toast("Changing…", 6000); await Vault.changeMaster($("#mOld").value, $("#mNew").value); info("Master password changed", "Use the new master password from now on. Older backups still open with the old one."); }
      catch (err) { info("Not changed", errText(err)); }
    } else if (act === "bio") {
      const u = Vault.session.user;
      if (u.bio) {
        await Vault.bioDisable(u);
        toast("Fingerprint unlock turned off");
      } else if (Platform.bioStatus() !== "ok") {
        info("Fingerprint unlock", "Set up a fingerprint or face unlock in your phone's settings first.");
      } else {
        const st = await Vault.bioEnable();
        if (st === "ok") info("Fingerprint unlock is on", "You can now unlock this vault with your fingerprint or face. " +
          "Your master password still works, and is still needed for backups and changing settings. " +
          "If you add or remove a fingerprint, you'll need to turn this on again.");
        else if (st !== "cancel") info("Not turned on", "Fingerprint unlock couldn't be set up on this phone.");
      }
      updateBioMenu();
    } else if (act === "delete") {
      const u = Vault.session.user;
      if (!await confirmDlg("Delete vault", `Permanently delete “${u.username}” and ALL its saved passwords from this device? This cannot be undone.`, "Delete everything", true)) return;
      const pw = await promptPassword("Confirm", "Enter your master password to confirm:");
      if (pw === null) return;
      try { await Vault.login(u.username, pw); if (u.bio) Platform.bioForget(u.id); await DB.deleteUser(u.id); await lockVault(true); info("Vault deleted", "The vault and its entries were deleted from this device."); }
      catch (err) { info("Not deleted", errText(err)); }
    }
  };

  // auto-lock after inactivity (also counts time spent in another app)
  let lastActivity = Date.now();
  ["pointerdown", "keydown", "wheel", "touchstart"].forEach((t) => document.addEventListener(t, () => (lastActivity = Date.now()), { passive: true }));
  function checkIdle() {
    if (!Vault.session) return;
    const mins = parseInt(settings.get("lock", "5"), 10);
    if (mins > 0 && Date.now() - lastActivity > mins * 60000) { lockVault(true); toast("Vault locked after inactivity"); }
  }
  setInterval(checkIdle, 5000);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") checkIdle(); });

  // ================================================================ SETTINGS
  $("#lockMin").value = settings.get("lock", "5");
  $("#clipSec").value = settings.get("clip", "30");
  $("#lockMin").onchange = (e) => settings.set("lock", e.target.value);
  $("#clipSec").onchange = (e) => settings.set("clip", e.target.value);
  $("#aboutTitle").textContent = `About SecureCipher ${VERSION}`;
  $("#navVersion").textContent = `Version ${VERSION}`;
  (async () => {
    const note = $("#storageNote");
    if (navigator.storage && navigator.storage.persisted) {
      const p = await navigator.storage.persisted().catch(() => false);
      note.textContent = p ? "✓ Vault storage is persistent: the browser won't clear it on its own."
        : "The browser may clear app data if storage runs low or (on iPhone) if the app isn't used for a while. Install it to your home screen and export vault backups.";
    }
  })();
  if (isHttp && !isNative) {
    $("#downloadSelf").onclick = () => {
      const a = document.createElement("a");
      a.href = location.pathname.replace(/[^/]*$/, "") + "SecureCipher.html";
      a.download = "SecureCipher.html"; document.body.appendChild(a); a.click(); a.remove();
    };
  } else $("#portableCard").classList.add("hidden");

  // ================================================================ install / offline
  if (isHttp && !isNative) {
    const link = document.createElement("link");
    link.rel = "manifest"; link.href = "manifest.webmanifest";
    document.head.appendChild(link);
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
    let deferred = null;
    window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferred = e; $("#installCard").classList.remove("hidden"); });
    $("#installBtn").onclick = async () => {
      if (deferred) { deferred.prompt(); await deferred.userChoice.catch(() => {}); deferred = null; $("#installCard").classList.add("hidden"); }
      else info("Add to Home Screen", "In Safari, tap the Share button, then “Add to Home Screen”.");
    };
    const standalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone;
    if (!standalone && /iPhone|iPad|iPod/.test(navigator.userAgent)) {
      $("#installText").textContent = "On iPhone: tap Share, then “Add to Home Screen”. It then works offline like an app.";
      $("#installBtn").textContent = "How?";
      $("#installCard").classList.remove("hidden");
    }
  }

  $("#uUser").value = settings.get("lastUser", "");
  updateBioButton();
  go(location.hash.slice(1) || "home");
  // Android back button: close what's open, then go home; false lets the app close.
  function back() {
    if (dlg.open) { dlg.dispatchEvent(new Event("cancel")); return true; }
    if (!$("#vaultMenu").classList.contains("hidden")) { $("#vaultMenu").classList.add("hidden"); return true; }
    const cur = ($(".page.on") || {}).id;
    if (cur === "page-vault" && $(".vaultgrid").classList.contains("editing")) { $("#entryBack").click(); return true; }
    if (cur && cur !== "page-home") { go("home"); return true; }
    return false;
  }

  // Text or a file shared to the Android app ("Share → SecureCipher"), or a file opened with it
  async function incoming() {
    if (!isNative || !window.SCAndroid.incomingTake) return;
    const raw = window.SCAndroid.incomingTake();
    if (!raw) return;
    let inf;
    try { inf = JSON.parse(raw); } catch (e) { return; }
    if (dlg.open) dlg.dispatchEvent(new Event("cancel"));
    if (inf.kind === "text") {
      const t = String(inf.text || ""), armored = t.includes(SC.RSA_BEGIN), sealed = /^\s*SC2:/.test(t);
      go("text");
      if (armored) $('#textMethod [data-v="rsa"]').click();
      else if (segValue(T.method) === "vig" || sealed) $('#textMethod [data-v="aes"]').click();
      T.input.value = t; T.output.value = "";
      setStatus(T.status, armored || sealed ? "Encrypted text received: enter the key and tap Decrypt."
        : "Text received: choose Encrypt or Decrypt.");
      return;
    }
    if (inf.error) {
      return info("Can't open the file", inf.error === "too-large"
        ? "That is too large to open on the phone (512 MB at most)." : "This file couldn't be read.");
    }
    const CHUNK = 3 * 1024 * 1024, got = [];
    for (const [i, one] of inf.files.entries()) {
      const parts = [];
      for (let o = 0; o < one.size; o += CHUNK) {
        const b = SC.b64decode(window.SCAndroid.incomingRead(i, o, CHUNK));
        if (!b || !b.length) { window.SCAndroid.incomingDone(); return info("Can't open the file", "This file couldn't be read."); }
        parts.push(b);
      }
      got.push(new File(parts, one.name || "shared-file", { type: one.mime || "application/octet-stream" }));
    }
    window.SCAndroid.incomingDone();
    if (got.length > 1) {
      go("files");
      setFiles(got.map((f) => ({ name: f.name, file: f })));
      setStatus(F.status, got.every((f) => isEnc(f.name)) ? "Enter the key or passphrase and tap Decrypt."
        : "Enter a key or passphrase and tap Encrypt: the files are packed into one encrypted file.");
      return;
    }
    const file = got[0];
    const encrypted = /\.encrypted$/i.test(file.name);
    if (/^image\//.test(file.type) && !encrypted) {
      const c = await dialog({
        title: "Image received", html: `<p>What do you want to do with <b>${esc(file.name)}</b>?</p>`,
        buttons: [["Encrypt the file", "", "file"], ["Hide a message in it", "", "hide"], ["Read a hidden message", "primary", "reveal"]],
      });
      if (c === "hide" || c === "reveal") {
        go("stego");
        $(`#stegoMode [data-v="${c}"]`).click();
        return (c === "hide" ? S.cover : S.secret).set(file);
      }
      if (c !== "file") return;
    }
    go("files");
    setFile(file);
    setStatus(F.status, encrypted ? "Enter the key or passphrase and tap Decrypt." : "Enter a key or passphrase and tap Encrypt.");
  }
  if (isNative) setTimeout(incoming, 0);

  window.SCApp = { Vault, DB, go, settings, Platform, back, incoming };
  if (isNative) console.info("SecureCipher ready " + VERSION);
})();
