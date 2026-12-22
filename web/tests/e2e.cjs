// End-to-end test of the built web app in a phone-sized Chromium.
//   python web/build.py && node web/tests/e2e.cjs [--shots DIR]
// Serves web/dist on a local port, then drives every feature through the UI.
"use strict";
const { chromium, devices } = require("playwright");
const http = require("http");
const fs = require("fs");
const path = require("path");
const os = require("os");

const DIST = path.join(__dirname, "..", "dist");
const shotsIdx = process.argv.indexOf("--shots");
const SHOTS = shotsIdx > 0 ? process.argv[shotsIdx + 1] : null;
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".webmanifest": "application/manifest+json", ".png": "image/png" };

function serve() {
  const srv = http.createServer((req, res) => {
    let p = decodeURIComponent(req.url.split("?")[0]);
    if (p.endsWith("/")) p += "index.html";
    const f = path.join(DIST, path.normalize(p));
    if (!f.startsWith(DIST) || !fs.existsSync(f)) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { "Content-Type": TYPES[path.extname(f)] || "application/octet-stream" });
    fs.createReadStream(f).pipe(res);
  });
  return new Promise((r) => srv.listen(0, "127.0.0.1", () => r(srv)));
}

// A fake camera that films a QR code: a short Y4M video (grey frames) Chromium plays as the webcam.
const CAMERA_TEXT = "camera-scanned key ✓ " + "x".repeat(40);
function qrVideo(file, text) {
  const qrcode = require("../src/vendor/qrcode-generator.js");
  qrcode.stringToBytes = qrcode.stringToBytesFuncs["UTF-8"];
  const q = qrcode(0, "M"); q.addData(text, "Byte"); q.make();
  const W = 640, H = 480, n = q.getModuleCount(), cell = Math.floor(380 / n);
  const ox = Math.floor((W - n * cell) / 2), oy = Math.floor((H - n * cell) / 2);
  const y = Buffer.alloc(W * H, 235);
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (q.isDark(r, c))
    for (let dy = 0; dy < cell; dy++) y.fill(16, (oy + r * cell + dy) * W + ox + c * cell, (oy + r * cell + dy) * W + ox + (c + 1) * cell);
  const uv = Buffer.alloc((W / 2) * (H / 2) * 2, 128);
  const frames = [Buffer.from(`YUV4MPEG2 W${W} H${H} F10:1 Ip A1:1 C420jpeg\n`)];
  for (let i = 0; i < 10; i++) frames.push(Buffer.from("FRAME\n"), y, uv);
  fs.writeFileSync(file, Buffer.concat(frames));
}

let failures = 0;
const check = (cond, msg) => { console.log((cond ? "  ok   " : "  FAIL ") + msg); if (!cond) failures++; };

(async () => {
  const srv = await serve();
  const base = `http://127.0.0.1:${srv.address().port}/`;
  const camFile = path.join(os.tmpdir(), "sc-e2e-qr.y4m");
  qrVideo(camFile, CAMERA_TEXT);
  const browser = await chromium.launch({ args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", `--use-file-for-fake-video-capture=${camFile}`] });
  const ctx = await browser.newContext({ ...devices["Pixel 7"], acceptDownloads: true, permissions: ["clipboard-read", "clipboard-write"] });
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  const requests = [];
  page.on("request", (r) => { if (!r.url().startsWith(base) && !/^(data|blob):/.test(r.url())) requests.push(r.url()); });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "sc-e2e-"));
  const shot = async (name) => { if (SHOTS) { await page.waitForTimeout(300); fs.mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: path.join(SHOTS, name + ".png") }); } };
  const status = (sel) => page.locator(sel).textContent();
  const waitStatus = (sel, re) => page.waitForFunction(([s, r]) => new RegExp(r).test(document.querySelector(s).textContent), [sel, re.source], { timeout: 60000 });
  const download = async (btn) => { const [d] = await Promise.all([page.waitForEvent("download"), page.click(btn)]); const f = path.join(tmp, d.suggestedFilename()); await d.saveAs(f); return f; };

  await page.goto(base);
  await page.waitForSelector("#page-home.on");
  check(await page.title() === "SecureCipher", "app loads");
  await shot("01-home");

  console.log("Text");
  await page.click('.nav [data-go="text"]');
  await page.fill("#textIn", "Meet at the old bridge at 7 — ünïcødé ✓");
  await page.fill("#textSecret", "correct horse battery");
  await page.click("#textEnc");
  await waitStatus("#textStatus", /Encrypted/);
  const ct = await page.inputValue("#textOut");
  check(ct.startsWith("SC2:"), "passphrase encryption gives SC2 text");
  await shot("02-text");
  await page.click("#textSwap");
  await page.click("#textDec");
  await waitStatus("#textStatus", /Decrypted|Wrong/);
  check(await page.inputValue("#textOut") === "Meet at the old bridge at 7 — ünïcødé ✓", "round trip");
  await page.fill("#textSecret", "wrong passphrase");
  await page.click("#textDec");
  await waitStatus("#textStatus", /Wrong/);
  check(await page.inputValue("#textOut") === "", "wrong passphrase is rejected");
  await page.click("#textGen");
  const key = await page.inputValue("#textSecret");
  check(key.length === 44, "generated key is 44 characters");

  console.log("QR codes");
  await page.click("#textQR");
  await page.click('#dlgBtns button[value="show"]');
  await page.waitForSelector("#dlgBody canvas.qr");
  check(/Anyone who sees/.test(await page.textContent("#dlgBody")), "showing a key as QR warns about onlookers");
  await shot("02b-qr-show");
  const qrPng = await download('#dlgBtns button[value="save"]');
  check(fs.readFileSync(qrPng).subarray(1, 4).toString() === "PNG", "QR code saves as a PNG");
  await page.fill("#textSecret", "");
  await page.click("#textQR");   // empty field: goes straight to scanning
  await page.waitForFunction(() => /Point the camera|Couldn't open/.test(document.querySelector("#qrMsg").textContent));
  await shot("02c-qr-scan");
  await page.waitForFunction(() => !document.querySelector("#dlg").open, null, { timeout: 15000 });
  check(await page.inputValue("#textSecret") === CAMERA_TEXT, "camera scan reads a QR code into the key field");
  // from here on the camera is refused, as if the permission was denied
  await page.evaluate(() => { navigator.mediaDevices.getUserMedia = () => Promise.reject(Object.assign(new Error("denied"), { name: "NotAllowedError" })); });
  await page.fill("#textSecret", "");
  await page.click("#textQR");
  await page.waitForFunction(() => /permission denied/.test(document.querySelector("#qrMsg").textContent));
  check(true, "a refused camera falls back to choosing a picture");
  const [qfc] = await Promise.all([page.waitForEvent("filechooser"), page.click('#dlgBtns button[value="pic"]')]);
  await qfc.setFiles(qrPng);
  await page.waitForFunction((k) => document.querySelector("#textSecret").value === k || document.querySelector("#dlg").open && /QR/.test(document.querySelector("#dlgTitle").textContent), key);
  check(await page.inputValue("#textSecret") === key, "scanning a saved QR picture restores the key");
  fs.writeFileSync(path.join(tmp, "noqr.png"), fs.readFileSync(path.join(__dirname, "..", "src", "icons", "favicon-64.png")));
  await page.click("#textScan");
  const [qfc2] = await Promise.all([page.waitForEvent("filechooser"), page.click('#dlgBtns button[value="pic"]')]);
  await qfc2.setFiles(path.join(tmp, "noqr.png"));
  await page.waitForFunction(() => /No QR code found/.test(document.querySelector("#dlgTitle").textContent));
  check(true, "a picture without a QR code says so");
  await page.click("#dlgBtns button");
  await page.evaluate(() => { document.querySelector("#textOut").value = "x".repeat(3000); });
  await page.click("#textQRout");
  await page.waitForFunction(() => /No QR code/.test(document.querySelector("#dlgTitle").textContent));
  check(/too long/.test(await page.textContent("#dlgBody")), "text too long for a QR code is refused clearly");
  await page.click("#dlgBtns button");
  await page.evaluate(() => { document.querySelector("#textOut").value = ""; });

  console.log("RSA");
  await page.click('#textMethod [data-v="rsa"]');
  const kp = await page.evaluate(async () => { const k = await SCCore.generateKeypair(2048, ""); return k; });
  fs.writeFileSync(path.join(tmp, "pub.pem"), kp.publicPem);
  fs.writeFileSync(path.join(tmp, "priv.pem"), kp.privatePem);
  for (const [slot, file] of [["#slotPub", "pub.pem"], ["#slotPriv", "priv.pem"]]) {
    await page.click(`${slot} .load`);
    const [fc] = await Promise.all([page.waitForEvent("filechooser"), page.click('#dlgBtns button[value="file"]')]);
    await fc.setFiles(path.join(tmp, file));
    await page.waitForFunction((s) => document.querySelector(s + " .keyname").textContent.includes("RSA"), slot);
  }
  check(true, "keys load from files");
  await page.fill("#textIn", "rsa secret");
  await page.click("#textEnc");
  await waitStatus("#textStatus", /Encrypted/);
  check((await page.inputValue("#textOut")).includes("BEGIN SECURECIPHER MESSAGE"), "RSA armored output");
  await page.click("#textSwap");
  await page.click("#textDec");
  await waitStatus("#textStatus", /Decrypted|not/);
  check(await page.inputValue("#textOut") === "rsa secret" && /verified/.test(await status("#textStatus")), "RSA decrypt with verified signature");
  await shot("03-rsa");

  console.log("Files");
  await page.click('.nav [data-go="files"]');
  const plain = Buffer.alloc(2.5 * 1024 * 1024);
  for (let i = 0; i < plain.length; i++) plain[i] = (i * 7919) & 255;
  fs.writeFileSync(path.join(tmp, "photo.bin"), plain);
  await page.setInputFiles("#fileInput", path.join(tmp, "photo.bin"));
  await page.fill("#fileSecret", "file passphrase 1");
  await page.click("#fileEnc");
  await waitStatus("#fileStatus", /Encrypted|rror/);
  const encFile = await download("#fileSave");
  check(path.basename(encFile) === "photo.bin.encrypted", "encrypted file name");
  await shot("04-files");
  await page.setInputFiles("#fileInput", encFile);
  await page.click("#fileDec");
  await waitStatus("#fileStatus", /Decrypted|rror|Wrong/);
  const decFile = await download("#fileSave");
  check(Buffer.compare(fs.readFileSync(decFile), plain) === 0, "file round trip (multi-chunk)");

  console.log("Several files");
  const multi = { "one ✓.txt": Buffer.from("first"), "two.bin": plain, "empty": Buffer.alloc(0) };
  await page.setInputFiles("#fileInput", Object.entries(multi).map(([name, buffer]) => ({ name, mimeType: "application/octet-stream", buffer })));
  check(await page.textContent("#fileName") === "3 files", "several files can be chosen");
  await page.click("#fileEnc");
  await waitStatus("#fileStatus", /Encrypted|rror/);
  await shot("04b-several");
  const packed = await download("#fileSave");
  check(/^files-[\d-]+\.zip\.encrypted$/.test(path.basename(packed)), "packed into one encrypted zip");
  const py = require("child_process").spawnSync("python3", ["-c", `
import sys, zipfile
sys.path.insert(0, sys.argv[1])
from securecipher.core import files
files.decrypt_file(sys.argv[2], sys.argv[2] + ".zip", "file passphrase 1")
z = zipfile.ZipFile(sys.argv[2] + ".zip")
assert z.testzip() is None
print(sorted((i.filename, i.file_size) for i in z.infolist()))`, path.join(__dirname, "..", ".."), packed], { encoding: "utf8", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
  check(py.stdout.includes("('one ✓.txt', 5)") && py.stdout.includes(`('two.bin', ${plain.length})`) && py.stdout.includes("('empty', 0)"), "the desktop app opens it and the zip is intact " + py.stderr.slice(-300));
  fs.writeFileSync(path.join(tmp, "bad.encrypted"), "SCF2 damaged");
  await page.setInputFiles("#fileInput", [encFile, path.join(tmp, "bad.encrypted")]);
  await page.click("#fileDec");
  await waitStatus("#fileStatus", /Decrypted \d of/);
  await shot("04c-decrypt-several");
  check(/Decrypted 1 of 2/.test(await status("#fileStatus")) && await page.locator("#fileList .err").count() === 1, "a damaged file doesn't stop the others");
  check(Buffer.compare(fs.readFileSync(await download("#fileList button")), plain) === 0, "each decrypted file can be saved");

  console.log("Steganography");
  await page.click('.nav [data-go="stego"]');
  // a cover image with real detail (and some transparency, which must not break extraction)
  const cover = await page.evaluate(async () => {
    const c = document.createElement("canvas"); c.width = 320; c.height = 200;
    const x = c.getContext("2d"); const g = x.createLinearGradient(0, 0, 320, 200);
    g.addColorStop(0, "#04293A"); g.addColorStop(1, "#ECB365"); x.fillStyle = g; x.fillRect(0, 0, 320, 200);
    x.clearRect(0, 0, 40, 40);
    const b = await new Promise((r) => c.toBlob(r, "image/png"));
    return Array.from(new Uint8Array(await b.arrayBuffer()));
  });
  fs.writeFileSync(path.join(tmp, "cover.png"), Buffer.from(cover));
  await page.setInputFiles("#coverPick input", path.join(tmp, "cover.png"));
  await page.waitForFunction(() => /holds/.test(document.querySelector("#coverPick .imgmeta").textContent));
  await page.fill("#stegoMsg", "hidden in plain sight ✓");
  await page.fill("#stegoPw", "stego pass 1");
  await page.click("#stegoHide");
  await page.waitForSelector("#stegoResult:not(.hidden)", { timeout: 60000 });
  const stegoFile = await download("#stegoSave");
  await shot("05-stego");
  await page.click('#stegoMode [data-v="reveal"]');
  await page.setInputFiles("#secretPick input", stegoFile);
  await page.waitForFunction(() => /holds/.test(document.querySelector("#secretPick .imgmeta").textContent));
  await page.click("#stegoReveal");
  await waitStatus("#revealStatus", /password|found/i);
  check(/password/i.test(await status("#revealStatus")), "asks for password");
  await page.fill("#revealPw", "stego pass 1");
  await page.click("#stegoReveal");
  await waitStatus("#revealStatus", /found|Wrong/);
  check(await page.inputValue("#revealOut") === "hidden in plain sight ✓", "hidden message recovered");

  console.log("Vault");
  await page.click('.nav [data-go="vault"]');
  await page.click('#authMode [data-v="create"]');
  await page.fill("#cUser", "Mubashir");
  await page.fill("#cPw", "short");
  await page.click("#createBtn");
  check(/at least 10/.test(await status("#createMsg")), "short master password rejected");
  await page.fill("#cPw", "a long master password");
  await page.fill("#cPw2", "a long master password");
  await shot("06-vault-create");
  await page.click("#createBtn");
  await page.waitForSelector("#vaultView:not(.hidden)", { timeout: 60000 });
  check(true, "vault created and unlocked");
  await page.click("#newEntry");
  await page.fill("#eSite", "github.com");
  await page.fill("#eUser", "mubashir");
  await page.click("#eGen");
  const pw = await page.inputValue("#ePw");
  check(pw.length === 20, "generated a 20 character password");
  await page.fill("#eNotes", "2FA codes in the drawer");
  await page.click("#eSave");
  await page.waitForFunction(() => document.querySelectorAll("#entryList li").length === 1);
  await shot("07-vault-entry");
  await page.click("#entryBack");
  await page.click("#newEntry");
  await page.fill("#eSite", "bank");
  await page.fill("#ePw", "p");
  await page.click("#eSave");
  await page.waitForFunction(() => document.querySelectorAll("#entryList li").length === 2);
  await page.click("#entryBack");
  await shot("08-vault-list");
  await page.click("#vaultMenuBtn");
  const backup = await download('#vaultMenu [data-act="export"]');
  await page.click('#dlgBtns button');
  const bj = JSON.parse(fs.readFileSync(backup, "utf8"));
  check(bj.format === "securecipher-vault-backup" && bj.entries.length === 2 && !fs.readFileSync(backup, "utf8").includes(pw), "backup is encrypted JSON");

  await page.click("#lockBtn");
  await page.waitForSelector("#vaultAuth:not(.hidden)");
  await page.click('#authMode [data-v="unlock"]');
  await page.fill("#uUser", "mubashir");
  await page.fill("#uPw", "wrong master password");
  await page.click("#unlockBtn");
  await waitStatus("#unlockMsg", /Wrong/);
  check(true, "wrong master password rejected");
  await page.fill("#uPw", "a long master password");
  await page.click("#unlockBtn");
  await page.waitForSelector("#vaultView:not(.hidden)", { timeout: 60000 });
  await page.locator("#entryList li", { hasText: "github.com" }).click();
  check(await page.inputValue("#ePw") === pw && await page.inputValue("#eNotes") === "2FA codes in the drawer", "entry survives lock/unlock");

  // delete the vault, then restore it from the backup
  await page.click("#entryBack");
  await page.click("#vaultMenuBtn");
  await page.click('#vaultMenu [data-act="delete"]');
  await page.click('#dlgBtns button[value="true"]');
  await page.fill("#dlgPw", "a long master password");
  await page.click('#dlgBtns button[value="submit"]');
  await page.waitForSelector("#vaultAuth:not(.hidden)", { timeout: 60000 });
  await page.click('#dlgBtns button');
  check(await page.evaluate(async () => !(await SCApp.DB.userByName("mubashir"))), "vault deleted");
  const [fc] = await Promise.all([page.waitForEvent("filechooser"), page.click("#restoreBtn")]);
  await fc.setFiles(backup);
  await page.fill("#dlgPw", "a long master password");
  await page.click('#dlgBtns button[value="submit"]');
  await page.waitForFunction(() => /restored/i.test(document.querySelector("#dlgTitle").textContent), null, { timeout: 60000 });
  await page.click('#dlgBtns button');
  await page.fill("#uPw", "a long master password");
  await page.click("#unlockBtn");
  await page.waitForSelector("#vaultView:not(.hidden)", { timeout: 60000 });
  check(await page.locator("#entryList li").count() === 2, "restored vault has both entries");

  console.log("Backups from the desktop app");
  const desktopBackup = path.join(__dirname, "..", "..", "tests", "fixtures", "desktop_vault_backup.json");
  const importDesktop = async () => {
    await page.click("#vaultMenuBtn");
    const [fc2] = await Promise.all([page.waitForEvent("filechooser"), page.click('#vaultMenu [data-act="import"]')]);
    await fc2.setFiles(desktopBackup);
    await page.fill("#dlgPw", "fixture master password");
    await page.click('#dlgBtns button[value="submit"]');
    await page.waitForFunction(() => /Import/.test(document.querySelector("#dlgTitle").textContent) && document.querySelector("#dlg").open
      && !document.querySelector("#dlgPw"), null, { timeout: 60000 });
    const msg = await page.textContent("#dlgBody");
    await page.click("#dlgBtns button");
    return msg;
  };
  check(/Added 2 entries\./.test(await importDesktop()), "imports a desktop backup into this vault");
  check(/Added 0 entries; 2 were already here/.test(await importDesktop()), "importing it again adds no duplicates");
  check(await page.locator("#entryList li").count() === 4, "vault now has its own and the desktop entries");

  await page.click("#lockBtn");
  const [fc3] = await Promise.all([page.waitForEvent("filechooser"), page.click("#restoreBtn")]);
  await fc3.setFiles(desktopBackup);
  await page.fill("#dlgPw", "fixture master password");
  await page.click('#dlgBtns button[value="submit"]');
  await page.waitForFunction(() => /restored/i.test(document.querySelector("#dlgTitle").textContent), null, { timeout: 60000 });
  await page.click("#dlgBtns button");
  check(await page.inputValue("#uUser") === "Mubashir PC", "desktop backup restored as its own vault");
  await page.fill("#uPw", "fixture master password");
  await page.click("#unlockBtn");
  await page.waitForSelector("#vaultView:not(.hidden)", { timeout: 60000 });
  await page.locator("#entryList li", { hasText: "github.com" }).click();
  check(await page.inputValue("#ePw") === "PC-made ✓ password" && await page.inputValue("#eNotes") === "from the desktop app",
    "desktop entries open on the phone with the same master password");
  await page.click("#entryBack");

  console.log("Import from other password managers");
  const CSV = path.join(__dirname, "..", "..", "tests", "fixtures", "csv");
  const expected = JSON.parse(fs.readFileSync(path.join(CSV, "expected.json"), "utf8"));
  const parsed = await page.evaluate((files) => Object.fromEntries(Object.entries(files).map(([n, t]) => {
    try { return [n, SCCore.parsePasswordCsv(t)]; } catch (e) { return [n, { error: e.message }]; }
  })), Object.fromEntries(Object.keys(expected).map((n) => [n, fs.readFileSync(path.join(CSV, n), "utf8")])));
  const csvBad = Object.keys(expected).filter((n) => expected[n].error ? !(parsed[n].error || "").includes(expected[n].error)
    : JSON.stringify(parsed[n]) !== JSON.stringify({ entries: expected[n].entries, skipped: expected[n].skipped }));
  check(csvBad.length === 0, "CSV exports read exactly as on the desktop " + csvBad.join(" "));
  const importCsv = async (name) => {
    await page.click("#vaultMenuBtn");
    await page.click('#vaultMenu [data-act="csv"]');
    const [fc] = await Promise.all([page.waitForEvent("filechooser"), page.click('#dlgBtns button[value="true"]')]);
    await fc.setFiles(path.join(CSV, name));
    await page.waitForFunction(() => /Import complete|Not imported/.test(document.querySelector("#dlgTitle").textContent));
    const msg = await page.textContent("#dlgBody");
    await page.click("#dlgBtns button");
    return msg;
  };
  const before = await page.locator("#entryList li").count();
  const csvMsg = await importCsv("bitwarden.csv");
  check(/Added 2 entries; skipped 1 without a username/.test(csvMsg) && /delete “bitwarden\.csv”/.test(csvMsg), "Bitwarden CSV imported, with a reminder to delete it");
  check(/Added 0 entries; 2 were already here/.test(await importCsv("bitwarden.csv")), "importing the CSV again adds no duplicates");
  check(await page.locator("#entryList li").count() === before + 2, "imported entries are listed");
  check(/no password column/.test(await importCsv("not-passwords.csv")), "a CSV that isn't a password export is refused");

  console.log("Password health");
  for (const site of ["weak.example", "reuse-a.example", "reuse-b.example"]) {
    await page.click("#newEntry");
    await page.fill("#eSite", site);
    await page.fill("#ePw", site === "weak.example" ? "abc" : "Xk9#mPq2$vL8&nR4-shared");
    await page.click("#eSave");
    await page.waitForFunction((s) => document.querySelector("#entryTitle").textContent.includes(s) || document.querySelector("#eSite").value === s, site);
    await page.click("#entryBack");
  }
  await page.click("#vaultMenuBtn");
  await page.click('#vaultMenu [data-act="health"]');
  await page.waitForFunction(() => /Password health/.test(document.querySelector("#dlgTitle").textContent));
  const health = await page.textContent("#dlgBody");
  await shot("09b-health");
  check(/need attention/.test(health) && /weak\.example\s*Weak password/.test(health), "health check flags a weak password");
  check(/reuse-a\.example\s*Same password as 1 other entry/.test(health), "health check flags reused passwords");
  await page.locator("#dlgBody li", { hasText: "weak.example" }).click();
  await page.waitForFunction(() => document.querySelector("#eSite").value === "weak.example");
  check(!await page.locator("#dlg").evaluate((d) => d.open), "tapping a flagged entry opens it");
  await page.click("#entryBack");

  console.log("Settings & theme");
  await page.click('#settingsBtn');
  await page.click('#themeSeg [data-v="light"]');
  check(await page.evaluate(() => document.documentElement.dataset.theme) === "light", "light theme");
  await shot("09-settings-light");
  await page.click('.nav [data-go="vault"]');
  await shot("10-vault-light");
  await page.click('#settingsBtn');
  await page.click('#themeSeg [data-v="dark"]');

  // the portable single file works from disk too
  const filePage = await ctx.newPage();
  const fileErrors = [];
  filePage.on("pageerror", (e) => fileErrors.push(String(e)));
  filePage.on("console", (m) => { if (m.type() === "error") fileErrors.push(m.text()); });
  await filePage.goto("file://" + path.join(DIST, "SecureCipher.html"));
  await filePage.waitForSelector("#page-home.on");
  const ok = await filePage.evaluate(async () => SCCore.decryptText(await SCCore.encryptText("x", "8 chars ok"), "8 chars ok"));
  check(ok === "x" && fileErrors.length === 0, "SecureCipher.html works from file:// " + fileErrors.join(" | "));

  // the Android app's native bridge, faked: chunks must reassemble exactly, back() must unwind
  const nPage = await ctx.newPage();
  await nPage.addInitScript(() => {
    const store = {};
    window.__saved = {};
    window.SCAndroid = {
      begin: (name, mime) => { const id = "f" + (Object.keys(store).length + 1); store[id] = { name, mime, parts: [] }; return id; },
      append: (id, b64) => { store[id].parts.push(b64); return true; },
      finish: (id, mode) => { const f = store[id]; window.__saved[f.name] = { mode, mime: f.mime, parts: f.parts }; setTimeout(() => window.__scNative(id, "ok")); },
      shareText: () => {}, copy: (t) => { window.__clip = t; }, paste: () => "pasted",
      // fake keystore: "wraps" the vault key by reversing it; __bioMode simulates the user's answer
      bioStatus: () => "ok",
      bioEnroll: (id, user, keyB64) => setTimeout(() => window.__scNative(id, "ok", btoa(atob(keyB64).split("").reverse().join("")))),
      bioUnlock: (id, user, blob) => setTimeout(() => {
        const mode = window.__bioMode || "ok";
        window.__scNative(id, mode, mode === "ok" ? btoa(atob(blob).split("").reverse().join("")) : "");
      }),
      bioForget: (user) => { window.__forgot = user; },
      // something shared to the app
      incomingTake: () => { const v = window.__incoming || ""; window.__incoming = null; return v ? JSON.stringify(v) : ""; },
      incomingRead: (i, off, len) => { const b = window.__incomingBytes.slice(off, off + len); let s = ""; b.forEach((c) => (s += String.fromCharCode(c))); return btoa(s); },
      incomingDone: () => { window.__incomingDone = true; },
    };
  });
  await nPage.goto(base + "#text");
  const nOk = await nPage.evaluate(async () => {
    const big = new Uint8Array(2 * 1024 * 1024 + 123).map((_, i) => (i * 31) & 255);
    const ok = await SCApp.Platform.saveFile(new Blob([big], { type: "application/octet-stream" }), "x.bin");
    const f = window.__saved["x.bin"];
    const joined = f.parts.map((p) => SCCore.b64decode(p));
    const total = joined.reduce((n, p) => n + p.length, 0);
    const all = new Uint8Array(total); let o = 0; for (const p of joined) { all.set(p, o); o += p.length; }
    return ok && f.parts.length > 1 && SCCore.equal(all, big);
  });
  check(nOk, "native bridge: chunked file save reassembles exactly");
  check(await nPage.evaluate(() => SCApp.back()) === true && await nPage.evaluate(() => location.hash) === "#home", "back() returns to home");
  check(await nPage.evaluate(() => SCApp.back()) === false, "back() on home lets Android close the app");
  check(await nPage.evaluate(() => getComputedStyle(document.querySelector("#portableCard")).display) === "none", "no 'download' card inside the app");

  console.log("Android: fingerprint unlock");
  await nPage.goto(base + "#vault");
  await nPage.click('#authMode [data-v="create"]');
  await nPage.fill("#cUser", "bio-user");
  await nPage.fill("#cPw", "bio master password");
  await nPage.fill("#cPw2", "bio master password");
  await nPage.click("#createBtn");
  await nPage.waitForSelector("#vaultView:not(.hidden)", { timeout: 60000 });
  await nPage.evaluate(() => SCApp.Vault.save({ id: null, site: "bio-site", username: "u", password: "p", notes: "" }));
  await nPage.click("#vaultMenuBtn");
  check(await nPage.textContent('#vaultMenu [data-act="bio"]') === "Turn on fingerprint unlock for this vault", "fingerprint option offered in the app");
  await nPage.click('#vaultMenu [data-act="bio"]');
  await nPage.waitForFunction(() => /is on/.test(document.querySelector("#dlgTitle").textContent));
  await nPage.click("#dlgBtns button");
  check(await nPage.evaluate(async () => !!(await SCApp.DB.userByName("bio-user")).bio), "wrapped vault key stored with the vault");
  await nPage.click("#lockBtn");
  const offered = await nPage.waitForSelector("#bioBtn:not(.hidden)", { timeout: 5000 }).then(() => true, () => false);
  check(await nPage.inputValue("#uUser") === "bio-user" && offered, "after locking, 'Use fingerprint' is offered");
  await nPage.click("#bioBtn");
  await nPage.waitForSelector("#vaultView:not(.hidden)");
  check(await nPage.locator("#entryList li").count() === 1, "fingerprint unlock opens the vault");
  await nPage.click("#lockBtn");
  await nPage.evaluate(() => { window.__bioMode = "cancel"; });
  await nPage.click("#bioBtn");
  await nPage.waitForTimeout(100);
  check(await nPage.isVisible("#vaultAuth") && await nPage.textContent("#unlockMsg") === "", "cancelling leaves the vault locked, quietly");
  await nPage.evaluate(() => { window.__bioMode = "invalid"; });
  await nPage.click("#bioBtn");
  await nPage.waitForFunction(() => /turned off/.test(document.querySelector("#unlockMsg").textContent));
  await nPage.waitForSelector("#bioBtn.hidden", { state: "attached", timeout: 5000 }).catch(() => {});
  check(!await nPage.isVisible("#bioBtn") && await nPage.evaluate(async () => !(await SCApp.DB.userByName("bio-user")).bio),
    "new fingerprint enrolled: fingerprint unlock switches itself off");
  await nPage.fill("#uPw", "bio master password");
  await nPage.click("#unlockBtn");
  await nPage.waitForSelector("#vaultView:not(.hidden)", { timeout: 60000 });
  check(await nPage.locator("#entryList li").count() === 1, "master password still works");

  console.log("Android: share to / open with");
  await nPage.evaluate(() => { window.__incoming = { kind: "text", text: "SC2:AbCd" }; SCApp.incoming(); });
  await nPage.waitForFunction(() => location.hash === "#text");
  check(await nPage.inputValue("#textIn") === "SC2:AbCd" && /Decrypt/.test(await nPage.textContent("#textStatus")), "shared encrypted text opens on the Text page");
  await nPage.evaluate(() => {
    window.__incomingBytes = new Uint8Array(5 * 1024 * 1024 + 7).map((_, i) => i & 255);
    window.__incoming = { kind: "files", files: [{ name: "report.pdf.encrypted", mime: "application/octet-stream", size: window.__incomingBytes.length }] };
    SCApp.incoming();
  });
  await nPage.waitForFunction(() => location.hash === "#files" && /report/.test(document.querySelector("#fileName").textContent));
  check(await nPage.evaluate(() => window.__incomingDone) === true, "opened .encrypted file lands on the Files page (multi-chunk)");
  const png = await nPage.evaluate(async () => {
    const c = document.createElement("canvas"); c.width = 20; c.height = 20;
    const b = await new Promise((r) => c.toBlob(r, "image/png"));
    return Array.from(new Uint8Array(await b.arrayBuffer()));
  });
  await nPage.evaluate((bytes) => {
    window.__incomingBytes = new Uint8Array(bytes);
    window.__incoming = { kind: "files", files: [{ name: "photo.png", mime: "image/png", size: bytes.length }] };
    SCApp.incoming();
  }, png);
  await nPage.waitForFunction(() => /Image received/.test(document.querySelector("#dlgTitle").textContent));
  await nPage.click('#dlgBtns button[value="reveal"]');
  await nPage.waitForFunction(() => location.hash === "#stego" && /photo\.png/.test(document.querySelector("#secretPick .imgname").textContent));
  check(true, "shared image can go straight to 'read a hidden message'");
  await nPage.evaluate(() => {
    window.__incomingBytes = new Uint8Array([1, 2, 3]);
    window.__incoming = { kind: "files", files: [{ name: "a.jpg", mime: "image/jpeg", size: 3 }, { name: "b.jpg", mime: "image/jpeg", size: 3 }] };
    SCApp.incoming();
  });
  await nPage.waitForFunction(() => location.hash === "#files" && document.querySelector("#fileName").textContent === "2 files");
  check(true, "several shared files arrive together");
  await nPage.close();

  // desktop size
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.click('[data-go="home"]');
  await shot("11-desktop-home");

  check(errors.length === 0, "no console errors or CSP violations " + errors.join(" | "));
  check(requests.length === 0, "no requests to other hosts " + requests.join(" "));
  await browser.close();
  srv.close();
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log(failures ? `\n${failures} check(s) failed` : "\nAll checks passed");
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
