// Take the phone screenshots with demo data, for the README and the F-Droid listing:
//   python web/build.py && node packaging/screenshots.cjs
"use strict";
const { chromium, devices } = require("playwright");
const http = require("http"), fs = require("fs"), path = require("path");
const ROOT = path.join(__dirname, ".."), DIST = path.join(ROOT, "web", "dist");
const OUT = path.join(ROOT, "fastlane", "metadata", "android", "en-US", "images", "phoneScreenshots");

const ENTRIES = [["github.com", "alex.morgan", "vQ7#xLm2!RtW9zKp4&Ds", "Recovery codes are in the drawer"],
  ["mail.example.com", "alex@example.com", "Tn5$hYb8@QcE3uJr6*Fw", ""], ["bank.example.com", "alexmorgan", "summer2019", ""],
  ["shop.example.com", "alex@example.com", "summer2019", ""], ["Home Wi-Fi", "", "Zk4!pGv7#MsX2aNd9%Lh", ""],
  ["streaming.example", "alex@example.com", "sunshine", ""], ["work.example.org", "a.morgan", "Bd6&wRf3$KyT8eHq5!Vj", ""]];

(async () => {
  const srv = http.createServer((q, r) => { r.writeHead(200, { "Content-Type": "text/html" }); r.end(fs.readFileSync(path.join(DIST, "index.html"))); });
  await new Promise((ok) => srv.listen(0, "127.0.0.1", ok));
  const browser = await chromium.launch();
  const page = await (await browser.newContext({ ...devices["Pixel 7"], colorScheme: "dark" })).newPage();
  // look like the Android app, not a web page
  await page.addInitScript(() => { window.SCAndroid = { bioStatus: () => "ok", incomingTake: () => "", copy() {}, paste: () => "" }; });
  fs.mkdirSync(OUT, { recursive: true });
  const shot = async (n) => {
    await page.evaluate(() => { document.querySelector("#toast").style.visibility = "hidden"; document.activeElement.blur(); });
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(OUT, n + ".png") }); console.log(n);
  };
  const ok = (sel) => page.waitForFunction((s) => /✓|Encrypted/.test(document.querySelector(s).textContent), sel);
  await page.goto(`http://127.0.0.1:${srv.address().port}/`);
  await shot("1-home");

  await page.click('.nav [data-go="text"]');
  await page.fill("#textIn", "Meet me at the old bridge at seven. Bring the blue folder.");
  await page.fill("#textSecret", "four random words together");
  await page.click("#textEnc"); await ok("#textStatus");
  await page.evaluate(() => scrollTo(0, 0)); await shot("2-text");

  await page.click('.nav [data-go="files"]');
  const pic = Buffer.alloc(2_400_000, 7);
  await page.setInputFiles("#fileInput", [1, 2, 3, 4, 5, 6].map((i) => ({ name: `IMG_000${i}.jpg`, mimeType: "image/jpeg", buffer: pic })));
  await page.fill("#fileSecret", "four random words together");
  await page.click("#fileEnc"); await ok("#fileStatus");
  await page.evaluate(() => scrollTo(0, 0)); await shot("3-files");

  await page.click('.nav [data-go="vault"]');
  await page.click('#authMode [data-v="create"]');
  await page.fill("#cUser", "Alex"); await page.fill("#cPw", "correct horse battery staple"); await page.fill("#cPw2", "correct horse battery staple");
  await page.click("#createBtn");
  await page.waitForSelector("#vaultView:not(.hidden)", { timeout: 60000 });
  await page.evaluate(async (list) => { for (const [site, username, password, notes] of list) await SCApp.Vault.save({ id: null, site, username, password, notes }); }, ENTRIES);
  await page.click("#newEntry"); await page.click("#entryBack");
  await page.fill("#vaultSearch", " "); await page.fill("#vaultSearch", "");
  await page.waitForFunction((n) => document.querySelectorAll("#entryList li").length === n, ENTRIES.length);
  await shot("4-vault");
  await page.locator("#entryList li", { hasText: "github.com" }).click();
  await shot("5-entry");
  await page.click("#entryBack");
  await page.click("#vaultMenuBtn"); await page.click('#vaultMenu [data-act="health"]');
  await page.waitForSelector("#dlg[open]"); await shot("6-health");
  await page.click("#dlgBtns button");

  await page.click('.nav [data-go="text"]');
  await page.fill("#textSecret", ""); await page.click("#textGen");
  await page.click("#textQR"); await page.click('#dlgBtns button[value="show"]');
  await page.waitForSelector("canvas.qr"); await shot("7-qr");
  await browser.close(); srv.close();
})().catch((e) => { console.error(e); process.exit(1); });
