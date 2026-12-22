/*
 * SecureCipher web core: the same formats as the desktop app (securecipher/core),
 * implemented with the browser's WebCrypto API plus scrypt-js.
 * No DOM access here, so it also runs under Node for the compatibility tests.
 */
(function (root) {
  "use strict";
  const SC = {};
  const subtle = (root.crypto || globalThis.crypto).subtle;
  const te = new TextEncoder();
  const td = new TextDecoder("utf-8", { fatal: true });

  class CryptoError extends Error {}
  class PasswordRequired extends CryptoError {}
  SC.CryptoError = CryptoError;
  SC.PasswordRequired = PasswordRequired;

  // ------------------------------------------------------------------ bytes
  const concat = (...parts) => {
    const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
    let o = 0;
    for (const p of parts) { out.set(p, o); o += p.length; }
    return out;
  };
  const random = (n) => (root.crypto || globalThis.crypto).getRandomValues(new Uint8Array(n));
  const u16 = (n) => new Uint8Array([(n >> 8) & 255, n & 255]);
  const u32 = (n) => new Uint8Array([(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255]);
  const rd16 = (b, o) => (b[o] << 8) | b[o + 1];
  const rd32 = (b, o) => ((b[o] << 24) >>> 0) + (b[o + 1] << 16) + (b[o + 2] << 8) + b[o + 3];
  const equal = (a, b) => {
    if (a.length !== b.length) return false;
    let d = 0;
    for (let i = 0; i < a.length; i++) d |= a[i] ^ b[i];
    return d === 0;
  };

  function b64encode(bytes, urlsafe = false) {
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    const out = btoa(s);
    return urlsafe ? out.replace(/\+/g, "-").replace(/\//g, "_") : out;
  }
  function b64decode(str, urlsafe = false) {
    let s = str;
    if (urlsafe) {
      if (/[+/]/.test(s)) return null;
      s = s.replace(/-/g, "+").replace(/_/g, "/");
    }
    if (!/^[A-Za-z0-9+/]*={0,2}$/.test(s) || s.length % 4 === 1) return null;
    while (s.length % 4) s += "=";
    try {
      const bin = atob(s);
      const out = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
      return out;
    } catch (e) { return null; }
  }
  Object.assign(SC, { concat, random, b64encode, b64decode, equal });

  // ------------------------------------------------------------------ keys (keys.py)
  const KEY_BYTES = 32, SALT_BYTES = 16;
  SC.SCRYPT = { N: 1 << 17, r: 8, p: 1 };
  SC.MIN_PASSPHRASE_LEN = 8;

  SC.generateKey = () => b64encode(random(KEY_BYTES), true);

  SC.parseRawKey = function (secret) {
    const s = secret.trim();
    if (s.length !== 44) return null;
    for (const urlsafe of [true, false]) {
      const raw = b64decode(s, urlsafe);
      if (raw && raw.length === KEY_BYTES) return raw;
    }
    return null;
  };

  SC.deriveKey = async function (passphrase, salt, length = KEY_BYTES, progress) {
    if (!passphrase) throw new CryptoError("The key or passphrase is empty.");
    const scrypt = root.scrypt || globalThis.scrypt;
    const { N, r, p } = SC.SCRYPT;
    const out = await scrypt.scrypt(te.encode(passphrase), salt, N, r, p, length,
      progress ? (x) => { progress(x); } : undefined);
    return new Uint8Array(out);
  };

  SC.checkNewPassphrase = function (secret) {
    if (SC.parseRawKey(secret)) return;
    if (secret.length < SC.MIN_PASSPHRASE_LEN)
      throw new CryptoError(`Use a passphrase of at least ${SC.MIN_PASSPHRASE_LEN} characters, or tap Generate key.`);
  };

  // ------------------------------------------------------------------ AES-GCM helpers
  const gcmKey = (raw) => subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]);
  async function gcmEncrypt(key, nonce, data, aad) {
    const k = key instanceof Uint8Array ? await gcmKey(key) : key;
    return new Uint8Array(await subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: aad }, k, data));
  }
  async function gcmDecrypt(key, nonce, data, aad) {
    const k = key instanceof Uint8Array ? await gcmKey(key) : key;
    try {
      return new Uint8Array(await subtle.decrypt({ name: "AES-GCM", iv: nonce, additionalData: aad }, k, data));
    } catch (e) { return null; }
  }
  SC.seal = async (key, data, aad) => { const n = random(12); return concat(n, await gcmEncrypt(key, n, data, aad)); };
  SC.open = async (key, blob, aad) => gcmDecrypt(key, blob.subarray(0, 12), blob.subarray(12), aad);

  // ------------------------------------------------------------------ text (text.py)
  const TEXT_PREFIX = "SC2:", MODE_KEY = 1, MODE_PASS = 2;
  const TEXT_AAD = te.encode("SecureCipher text v2");
  SC.TEXT_PREFIX = TEXT_PREFIX;

  SC.encryptBytes = async function (data, secret, progress) {
    SC.checkNewPassphrase(secret);
    const raw = SC.parseRawKey(secret);
    let head, key;
    if (raw) { head = new Uint8Array([MODE_KEY]); key = raw; }
    else {
      const salt = random(SALT_BYTES);
      head = concat(new Uint8Array([MODE_PASS]), salt);
      key = await SC.deriveKey(secret, salt, KEY_BYTES, progress);
    }
    const nonce = random(12);
    return concat(head, nonce, await gcmEncrypt(key, nonce, data, concat(TEXT_AAD, head)));
  };

  SC.decryptBytes = async function (blob, secret, progress) {
    if (!secret) throw new CryptoError("Enter the key or passphrase used to encrypt.");
    if (!blob.length) throw new CryptoError("The encrypted data is empty.");
    let head, key;
    if (blob[0] === MODE_KEY) {
      key = SC.parseRawKey(secret);
      if (!key) throw new CryptoError("This text was encrypted with a generated key, not a passphrase.");
      head = blob.subarray(0, 1);
    } else if (blob[0] === MODE_PASS) {
      if (blob.length < 17) throw new CryptoError("The encrypted data is damaged or incomplete.");
      head = blob.subarray(0, 17);
      key = await SC.deriveKey(secret, head.subarray(1), KEY_BYTES, progress);
    } else throw new CryptoError("Unknown encryption format.");
    const rest = blob.subarray(head.length);
    if (rest.length < 28) throw new CryptoError("The encrypted data is damaged or incomplete.");
    const out = await gcmDecrypt(key, rest.subarray(0, 12), rest.subarray(12), concat(TEXT_AAD, head));
    if (!out) throw new CryptoError("Wrong key or passphrase, or the text was modified.");
    return out;
  };

  SC.encryptText = async function (plaintext, secret, progress) {
    if (!plaintext) throw new CryptoError("There is no text to encrypt.");
    return TEXT_PREFIX + b64encode(await SC.encryptBytes(te.encode(plaintext), secret, progress));
  };

  SC.decryptText = async function (ciphertext, secret, progress) {
    const token = ciphertext.replace(/\s+/g, "");
    if (!token) throw new CryptoError("There is no text to decrypt.");
    let data;
    if (token.startsWith(TEXT_PREFIX)) {
      const blob = b64decode(token.slice(TEXT_PREFIX.length));
      if (!blob) throw new CryptoError("The encrypted text is not valid (bad base64).");
      data = await SC.decryptBytes(blob, secret, progress);
    } else data = await decryptTextV1(token, secret);
    try { return td.decode(data); } catch (e) { throw new CryptoError("Decrypted data is not text."); }
  };

  async function decryptTextV1(token, secret) {
    const key = SC.parseRawKey(secret);
    if (!key) throw new CryptoError("Wrong key: SecureCipher 1.x text needs the generated AES key.");
    const blob = b64decode(token);
    if (!blob || blob.length < 32 || blob.length % 16) throw new CryptoError("The encrypted text is not valid.");
    try {
      const k = await subtle.importKey("raw", key, "AES-CBC", false, ["decrypt"]);
      return new Uint8Array(await subtle.decrypt({ name: "AES-CBC", iv: blob.subarray(0, 16) }, k, blob.subarray(16)));
    } catch (e) { throw new CryptoError("Wrong key, or the text is damaged."); }
  }

  SC.vigenere = function (text, key, decrypt = false) {
    const shifts = [...key.toLowerCase()].filter((c) => c >= "a" && c <= "z").map((c) => c.charCodeAt(0) - 97);
    if (!shifts.length) throw new CryptoError("The Vigenère key must contain at least one letter (A-Z).");
    let i = 0, out = "";
    for (const ch of text) {
      const lower = ch >= "a" && ch <= "z", upper = ch >= "A" && ch <= "Z";
      if (lower || upper) {
        const base = upper ? 65 : 97;
        let s = shifts[i % shifts.length];
        if (decrypt) s = -s;
        out += String.fromCharCode(((ch.charCodeAt(0) - base + s) % 26 + 26) % 26 + base);
        i++;
      } else out += ch;
    }
    return out;
  };

  // ------------------------------------------------------------------ DER / PEM
  function derRead(buf, pos = 0) {
    const tag = buf[pos];
    let len = buf[pos + 1], hdr = 2;
    if (len & 0x80) {
      const n = len & 0x7f;
      if (n < 1 || n > 4) throw new CryptoError("Bad key encoding.");
      len = 0;
      for (let i = 0; i < n; i++) len = len * 256 + buf[pos + 2 + i];
      hdr = 2 + n;
    }
    const start = pos + hdr, end = start + len;
    if (end > buf.length) throw new CryptoError("Bad key encoding.");
    return { tag, start, end, value: buf.subarray(start, end), next: end };
  }
  function derChildren(buf, node) {
    const out = [];
    let p = node.start;
    while (p < node.end) { const c = derRead(buf, p); out.push(c); p = c.next; }
    return out;
  }
  function derLen(n) {
    if (n < 128) return new Uint8Array([n]);
    const b = [];
    while (n > 0) { b.unshift(n & 255); n = Math.floor(n / 256); }
    return new Uint8Array([0x80 | b.length, ...b]);
  }
  const der = (tag, ...parts) => { const body = concat(...parts); return concat(new Uint8Array([tag]), derLen(body.length), body); };
  const derSeq = (...p) => der(0x30, ...p);
  const derOid = (bytes) => der(0x06, new Uint8Array(bytes));
  const derOctets = (b) => der(0x04, b);
  const derInt = (n) => {
    const b = [];
    do { b.unshift(n & 255); n = Math.floor(n / 256); } while (n > 0);
    if (b[0] & 0x80) b.unshift(0);
    return der(0x02, new Uint8Array(b));
  };
  const derNull = () => new Uint8Array([0x05, 0x00]);

  const OID = {
    rsa: [0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x01, 0x01, 0x01],
    pbes2: [0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x01, 0x05, 0x0d],
    pbkdf2: [0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x01, 0x05, 0x0c],
    hmacSha1: [0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x02, 0x07],
    hmacSha256: [0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x02, 0x09],
    aes128cbc: [0x60, 0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x01, 0x02],
    aes256cbc: [0x60, 0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x01, 0x2a],
  };
  const oidIs = (node, oid) => equal(node.value, new Uint8Array(oid));
  const rsaAlgId = () => derSeq(derOid(OID.rsa), derNull());

  function pemBlocks(text) {
    const re = /-----BEGIN ([A-Z0-9 ]+)-----([\s\S]*?)-----END \1-----/g;
    const out = [];
    let m;
    while ((m = re.exec(text))) {
      if (/Proc-Type:.*ENCRYPTED/.test(m[2]))
        throw new CryptoError("This key uses old-style OpenSSL encryption, which isn't supported. Re-export it as PKCS#8.");
      const body = b64decode(m[2].replace(/^[A-Za-z-]+:.*$/gm, "").replace(/\s+/g, ""));
      if (!body) throw new CryptoError("The key file is damaged.");
      out.push({ label: m[1], der: body });
    }
    return out;
  }
  const toPem = (label, bytes) =>
    `-----BEGIN ${label}-----\n${b64encode(bytes).match(/.{1,64}/g).join("\n")}\n-----END ${label}-----\n`;

  // ------------------------------------------------------------------ RSA (rsa.py)
  const RSA_MAGIC = te.encode("SCR2"), FLAG_SIGNED = 1;
  SC.RSA_BEGIN = "-----BEGIN SECURECIPHER MESSAGE-----";
  SC.RSA_END = "-----END SECURECIPHER MESSAGE-----";
  SC.RSA_DEFAULT_BITS = 3072;
  SC.PKCS8_PBKDF2_ITERATIONS = 600000;

  SC.privateKeyIsEncrypted = (pem) => /ENCRYPTED/.test(pem);

  async function makeRsaKey(pkcs8OrSpki, isPrivate) {
    const fmt = isPrivate ? "pkcs8" : "spki";
    try {
      const oaep = await subtle.importKey(fmt, pkcs8OrSpki, { name: "RSA-OAEP", hash: "SHA-256" }, true,
        isPrivate ? ["decrypt"] : ["encrypt"]);
      const pss = await subtle.importKey(fmt, pkcs8OrSpki, { name: "RSA-PSS", hash: "SHA-256" }, false,
        isPrivate ? ["sign"] : ["verify"]);
      const jwk = await subtle.exportKey("jwk", oaep);
      const nBytes = b64decode(jwk.n, true);
      let bits = nBytes.length * 8;
      for (let b = nBytes[0]; !(b & 0x80) && bits > 0; b <<= 1) bits--;
      return { oaep, pss, bits, private: isPrivate };
    } catch (e) {
      throw new CryptoError(isPrivate ? "This file is not a valid RSA private key." : "This file is not a valid RSA public key.");
    }
  }

  SC.loadPublicKey = async function (pemText) {
    const blocks = pemBlocks(pemText);
    if (!blocks.length) throw new CryptoError("This file is not a valid public key (PEM).");
    const b = blocks[0];
    if (/PRIVATE KEY/.test(b.label))
      throw new CryptoError("This is a private key. Choose the public key file (keep your private key to yourself).");
    if (b.label === "PUBLIC KEY") return makeRsaKey(b.der, false);
    if (b.label === "RSA PUBLIC KEY") return makeRsaKey(derSeq(rsaAlgId(), der(0x03, new Uint8Array([0]), b.der)), false);
    throw new CryptoError("This file is not a valid public key (PEM).");
  };

  SC.loadPrivateKey = async function (pemText, passphrase = "") {
    const blocks = pemBlocks(pemText);
    if (!blocks.length) throw new CryptoError("This file is not a valid private key (PEM).");
    const b = blocks[0];
    if (b.label === "PRIVATE KEY") return makeRsaKey(b.der, true);
    if (b.label === "RSA PRIVATE KEY")  // PKCS#1, e.g. keys made by SecureCipher 1.x
      return makeRsaKey(derSeq(derInt(0), rsaAlgId(), derOctets(b.der)), true);
    if (b.label === "ENCRYPTED PRIVATE KEY") {
      if (!passphrase) throw new CryptoError("This private key is protected: enter its passphrase.");
      return makeRsaKey(await decryptPkcs8(b.der, passphrase), true);
    }
    if (/PUBLIC KEY/.test(b.label)) throw new CryptoError("This is a public key. Load your private key here.");
    throw new CryptoError("This file is not a valid private key (PEM).");
  };

  async function decryptPkcs8(buf, passphrase) {
    try {
      const top = derRead(buf);
      const [algId, encData] = derChildren(buf, top);
      const [algOid, params] = derChildren(buf, algId);
      if (!oidIs(algOid, OID.pbes2)) throw new CryptoError("Unsupported private key encryption.");
      const [kdf, enc] = derChildren(buf, params);
      const [kdfOid, kdfParams] = derChildren(buf, kdf);
      if (!oidIs(kdfOid, OID.pbkdf2)) throw new CryptoError("Unsupported private key encryption (only PBKDF2).");
      const kp = derChildren(buf, kdfParams);
      const salt = kp[0].value;
      let iterations = 0;
      for (const x of kp[1].value) iterations = iterations * 256 + x;
      let hash = "SHA-1";
      for (const extra of kp.slice(2)) {
        if (extra.tag === 0x30) {
          const prf = derChildren(buf, extra)[0];
          if (oidIs(prf, OID.hmacSha256)) hash = "SHA-256";
          else if (!oidIs(prf, OID.hmacSha1)) throw new CryptoError("Unsupported private key encryption (PRF).");
        }
      }
      const [encOid, iv] = derChildren(buf, enc);
      const keyLen = oidIs(encOid, OID.aes256cbc) ? 32 : oidIs(encOid, OID.aes128cbc) ? 16 : 0;
      if (!keyLen) throw new CryptoError("Unsupported private key encryption (cipher).");
      if (iterations > 10000000) throw new CryptoError("Unsupported private key encryption (cost).");
      const base = await subtle.importKey("raw", te.encode(passphrase), "PBKDF2", false, ["deriveBits"]);
      const bits = await subtle.deriveBits({ name: "PBKDF2", salt, iterations, hash }, base, keyLen * 8);
      const k = await subtle.importKey("raw", bits, "AES-CBC", false, ["decrypt"]);
      try {
        return new Uint8Array(await subtle.decrypt({ name: "AES-CBC", iv: iv.value }, k, encData.value));
      } catch (e) { throw new CryptoError("Wrong passphrase for this private key."); }
    } catch (e) {
      if (e instanceof CryptoError) throw e;
      throw new CryptoError("This file is not a valid private key (PEM).");
    }
  }

  async function encryptPkcs8(pkcs8, passphrase) {
    const salt = random(16), iv = random(16), iterations = SC.PKCS8_PBKDF2_ITERATIONS;
    const base = await subtle.importKey("raw", te.encode(passphrase), "PBKDF2", false, ["deriveBits"]);
    const bits = await subtle.deriveBits({ name: "PBKDF2", salt, iterations, hash: "SHA-256" }, base, 256);
    const k = await subtle.importKey("raw", bits, "AES-CBC", false, ["encrypt"]);
    const ct = new Uint8Array(await subtle.encrypt({ name: "AES-CBC", iv }, k, pkcs8));
    const algId = derSeq(derOid(OID.pbes2), derSeq(
      derSeq(derOid(OID.pbkdf2), derSeq(derOctets(salt), derInt(iterations), derSeq(derOid(OID.hmacSha256), derNull()))),
      derSeq(derOid(OID.aes256cbc), derOctets(iv))));
    return derSeq(algId, derOctets(ct));
  }

  SC.generateKeypair = async function (bits = SC.RSA_DEFAULT_BITS, passphrase = "") {
    const kp = await subtle.generateKey({ name: "RSA-OAEP", modulusLength: bits, publicExponent: new Uint8Array([1, 0, 1]),
      hash: "SHA-256" }, true, ["encrypt", "decrypt"]);
    const pkcs8 = new Uint8Array(await subtle.exportKey("pkcs8", kp.privateKey));
    const spki = new Uint8Array(await subtle.exportKey("spki", kp.publicKey));
    const priv = passphrase ? toPem("ENCRYPTED PRIVATE KEY", await encryptPkcs8(pkcs8, passphrase))
      : toPem("PRIVATE KEY", pkcs8);
    return { privatePem: priv, publicPem: toPem("PUBLIC KEY", spki) };
  };

  const pssSalt = (bits) => Math.ceil((bits - 1) / 8) - 32 - 2;  // PSS.MAX_LENGTH with SHA-256

  SC.rsaEncrypt = async function (plaintext, recipient, signer = null) {
    if (!plaintext) throw new CryptoError("There is no text to encrypt.");
    if (!recipient) throw new CryptoError("Load the recipient's public key first.");
    const aesKey = random(32), nonce = random(12);
    const wrapped = new Uint8Array(await subtle.encrypt({ name: "RSA-OAEP" }, recipient.oaep, aesKey));
    const head = concat(RSA_MAGIC, new Uint8Array([signer ? FLAG_SIGNED : 0]), u16(wrapped.length), wrapped, nonce);
    let body = concat(head, await gcmEncrypt(aesKey, nonce, te.encode(plaintext), head));
    if (signer) {
      const sig = new Uint8Array(await subtle.sign({ name: "RSA-PSS", saltLength: pssSalt(signer.bits) }, signer.pss, body));
      body = concat(body, sig, u16(sig.length));
    }
    return [SC.RSA_BEGIN, ...b64encode(body).match(/.{1,64}/g), SC.RSA_END].join("\n");
  };

  SC.rsaDecrypt = async function (message, recipient, sender = null) {
    if (!recipient) throw new CryptoError("Load your private key first.");
    const msg = message.trim();
    if (!msg) throw new CryptoError("There is no text to decrypt.");
    if (msg.startsWith("Ciphertext:")) return rsaDecryptV1(msg, recipient, sender);
    const m = msg.match(/-----BEGIN SECURECIPHER MESSAGE-----([\s\S]*?)-----END SECURECIPHER MESSAGE-----/);
    const blob = b64decode((m ? m[1] : msg).replace(/\s+/g, ""));
    if (!blob || blob.length < 7 || !equal(blob.subarray(0, 4), RSA_MAGIC))
      throw new CryptoError("This is not a SecureCipher RSA message.");
    const flags = blob[4], wlen = rd16(blob, 5), headEnd = 7 + wlen + 12;
    if (blob.length < headEnd + 16) throw new CryptoError("The message is damaged or incomplete.");
    let body = blob, status = "unsigned";
    if (flags & FLAG_SIGNED) {
      if (blob.length < headEnd + 18) throw new CryptoError("The message is damaged or incomplete.");
      const slen = rd16(blob, blob.length - 2);
      const sig = blob.subarray(blob.length - 2 - slen, blob.length - 2);
      body = blob.subarray(0, blob.length - 2 - slen);
      if (body.length < headEnd + 16) throw new CryptoError("The message is damaged or incomplete.");
      if (sender) {
        const ok = await subtle.verify({ name: "RSA-PSS", saltLength: pssSalt(sender.bits) }, sender.pss, sig, body);
        if (!ok) throw new CryptoError("Signature check FAILED: the message was not signed by this sender's key, or it was modified.");
        status = "verified";
      } else status = "not-checked";
    }
    const head = body.subarray(0, headEnd);
    let data = null;
    try {
      const aesKey = new Uint8Array(await subtle.decrypt({ name: "RSA-OAEP" }, recipient.oaep, head.subarray(7, 7 + wlen)));
      data = await gcmDecrypt(aesKey, head.subarray(7 + wlen), body.subarray(headEnd), head);
    } catch (e) { data = null; }
    if (!data) throw new CryptoError("This message was not encrypted for your private key, or it was modified.");
    return { text: new TextDecoder().decode(data), signature: status };
  };

  async function rsaDecryptV1(msg, recipient, sender) {
    const f = {};
    for (const m of msg.matchAll(/^(Ciphertext|Signature):\s*(\S+)\s*$/gm)) f[m[1]] = m[2];
    const ct = f.Ciphertext && b64decode(f.Ciphertext);
    const sig = f.Signature ? b64decode(f.Signature) : null;
    if (!ct || (f.Signature && !sig)) throw new CryptoError("This SecureCipher 1.x message is damaged.");
    let status = "unsigned";
    if (sig) {
      if (sender) {
        if (!await subtle.verify({ name: "RSA-PSS", saltLength: pssSalt(sender.bits) }, sender.pss, sig, ct))
          throw new CryptoError("Signature check FAILED for this message.");
        status = "verified";
      } else status = "not-checked";
    }
    try {
      const data = await subtle.decrypt({ name: "RSA-OAEP" }, recipient.oaep, ct);
      return { text: new TextDecoder().decode(data), signature: status };
    } catch (e) { throw new CryptoError("This message was not encrypted for your private key."); }
  }

  // ------------------------------------------------------------------ files (files.py)
  const FILE_MAGIC = te.encode("SCF2");
  const CHUNK = 1024 * 1024, TAG = 16, HEADER_LEN = 4 + 1 + SALT_BYTES + 7 + 4;
  SC.ENCRYPTED_SUFFIX = ".encrypted";
  SC.FILE_CHUNK = CHUNK;
  SC.defaultEncryptedName = (n) => n + SC.ENCRYPTED_SUFFIX;
  SC.defaultDecryptedName = (n) => n.toLowerCase().endsWith(SC.ENCRYPTED_SUFFIX) ? n.slice(0, -SC.ENCRYPTED_SUFFIX.length) : n + ".decrypted";

  const fileNonce = (prefix, counter, last) => concat(prefix, u32(counter), new Uint8Array([last ? 1 : 0]));
  const readSlice = async (blob, start, end) => new Uint8Array(await blob.slice(start, end).arrayBuffer());

  /** Encrypt a Blob/File. Returns a Blob. progress(done, total) per chunk. */
  SC.encryptFile = async function (file, secret, progress, keyProgress) {
    SC.checkNewPassphrase(secret);
    const raw = SC.parseRawKey(secret);
    let mode, salt, key;
    if (raw) { mode = MODE_KEY; salt = new Uint8Array(SALT_BYTES); key = raw; }
    else { mode = MODE_PASS; salt = random(SALT_BYTES); key = await SC.deriveKey(secret, salt, KEY_BYTES, keyProgress); }
    const prefix = random(7);
    const header = concat(FILE_MAGIC, new Uint8Array([mode]), salt, prefix, u32(CHUNK));
    const k = await gcmKey(key);
    const total = file.size, n = Math.max(1, Math.ceil(total / CHUNK)), parts = [header];
    for (let i = 0; i < n; i++) {
      const pt = await readSlice(file, i * CHUNK, Math.min(total, (i + 1) * CHUNK));
      parts.push(await gcmEncrypt(k, fileNonce(prefix, i, i === n - 1), pt, header));
      if (progress) progress(Math.min(total, (i + 1) * CHUNK), total);
    }
    return new Blob(parts, { type: "application/octet-stream" });
  };

  SC.decryptFile = async function (file, secret, progress, keyProgress) {
    if (!secret) throw new CryptoError("Enter the key or passphrase used to encrypt this file.");
    const header = await readSlice(file, 0, HEADER_LEN);
    if (header.length < 4 || !equal(header.subarray(0, 4), FILE_MAGIC)) return decryptFernetFile(file, secret, progress);
    if (header.length < HEADER_LEN) throw new CryptoError("The file is damaged (header too short).");
    const mode = header[4], salt = header.subarray(5, 21), prefix = header.subarray(21, 28);
    const chunkSize = rd32(header, 28);
    let key;
    if (mode === MODE_KEY) {
      key = SC.parseRawKey(secret);
      if (!key) throw new CryptoError("This file was encrypted with a generated key, not a passphrase.");
    } else if (mode === MODE_PASS) key = await SC.deriveKey(secret, salt, KEY_BYTES, keyProgress);
    else throw new CryptoError("Unknown file format version.");
    if (chunkSize < 1 || chunkSize > 64 * 1024 * 1024) throw new CryptoError("The file is damaged (bad chunk size).");
    const k = await gcmKey(key);
    const size = chunkSize + TAG, total = file.size - HEADER_LEN;
    if (total < TAG) throw new CryptoError("The file is damaged or truncated.");
    const n = Math.max(1, Math.ceil(total / size)), parts = [];
    for (let i = 0; i < n; i++) {
      const start = HEADER_LEN + i * size;
      const ct = await readSlice(file, start, Math.min(file.size, start + size));
      if (ct.length < TAG) throw new CryptoError("The file is damaged or truncated.");
      const pt = await gcmDecrypt(k, fileNonce(prefix, i, i === n - 1), ct, header);
      if (!pt) throw new CryptoError(i === 0 ? "Wrong key or passphrase." : "The file is damaged, truncated or was modified.");
      parts.push(pt);
      if (progress) progress(Math.min(total, (i + 1) * size), total);
    }
    return new Blob(parts, { type: "application/octet-stream" });
  };

  // ------------------------------------------------------------------ several files -> one .zip
  const CRC = new Uint32Array(256).map((_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n; });
  const uniqueName = (name, used) => {
    let out = name;
    const cut = name.lastIndexOf(".") > name.lastIndexOf("/") + 1 ? name.lastIndexOf(".") : name.length;
    for (let n = 2; used.has(out.toLowerCase()); n++) out = `${name.slice(0, cut)} (${n})${name.slice(cut)}`;
    used.add(out.toLowerCase());
    return out;
  };
  /** Pack [{ name, file }] into an uncompressed .zip Blob. The files stay on disk: only checksums are computed. */
  SC.zipFiles = async function (items, progress) {
    const total = items.reduce((n, it) => n + it.file.size, 0);
    if (total > 0xf0000000 || items.length > 65000) throw new CryptoError("That is too much for one encrypted file here (4 GB or 65,000 files at most). Use the desktop app, or choose fewer files.");
    const parts = [], central = [], used = new Set();
    let offset = 0, done = 0;
    const le = (...f) => { // [value, bytes] pairs, little endian
      const out = [];
      for (const [v, n] of f) for (let i = 0; i < n; i++) out.push((v >>> (8 * i)) & 255);
      return new Uint8Array(out);
    };
    for (const { name, file } of items) {
      const nm = te.encode(uniqueName(name.replace(/\\/g, "/").replace(/^\/+/, "") || "file", used));
      let crc = 0xffffffff;
      for (let o = 0; o < file.size; o += CHUNK) {
        const b = await readSlice(file, o, Math.min(file.size, o + CHUNK));
        for (let i = 0; i < b.length; i++) crc = CRC[(crc ^ b[i]) & 255] ^ (crc >>> 8);
        done += b.length;
        if (progress) progress(done, total);
      }
      crc = (crc ^ 0xffffffff) >>> 0;
      const t = new Date(file.lastModified || Date.now()), y = Math.min(2107, Math.max(1980, t.getFullYear()));
      const time = (t.getHours() << 11) | (t.getMinutes() << 5) | (t.getSeconds() >> 1);
      const date = ((y - 1980) << 9) | ((t.getMonth() + 1) << 5) | t.getDate();
      // version 2.0, UTF-8 names, stored
      const meta = le([20, 2], [0x800, 2], [0, 2], [time, 2], [date, 2], [crc, 4], [file.size, 4], [file.size, 4], [nm.length, 2], [0, 2]);
      parts.push(le([0x04034b50, 4]), meta, nm, file);
      central.push(le([0x02014b50, 4], [20, 2]), meta, le([0, 2], [0, 2], [0, 2], [0, 4], [offset, 4]), nm);
      offset += 30 + nm.length + file.size;
    }
    const dir = new Blob(central);
    return new Blob([...parts, dir, le([0x06054b50, 4], [0, 2], [0, 2], [items.length, 2], [items.length, 2], [dir.size, 4], [offset, 4], [0, 2])],
      { type: "application/zip" });
  };

  async function decryptFernetFile(file, secret, progress) {
    const fkey = b64decode(secret.trim(), true);
    if (!fkey || fkey.length !== 32)
      throw new CryptoError("This file isn't in SecureCipher 2 format. If it came from SecureCipher 1.x, enter the Fernet key it was encrypted with.");
    const tokenText = new TextDecoder().decode(await readSlice(file, 0, file.size)).trim();
    const tok = b64decode(tokenText, true);
    const bad = () => new CryptoError("Wrong key, or this is not an encrypted SecureCipher file.");
    if (!tok || tok.length < 57 || tok[0] !== 0x80 || (tok.length - 57) % 16) throw bad();
    const mac = await subtle.importKey("raw", fkey.subarray(0, 16), { name: "HMAC", hash: "SHA-256" }, false, ["verify"]);
    if (!await subtle.verify("HMAC", mac, tok.subarray(tok.length - 32), tok.subarray(0, tok.length - 32))) throw bad();
    const k = await subtle.importKey("raw", fkey.subarray(16), "AES-CBC", false, ["decrypt"]);
    try {
      const pt = await subtle.decrypt({ name: "AES-CBC", iv: tok.subarray(9, 25) }, k, tok.subarray(25, tok.length - 32));
      if (progress) progress(file.size, file.size);
      return new Blob([pt], { type: "application/octet-stream" });
    } catch (e) { throw bad(); }
  }

  // ------------------------------------------------------------------ steganography (stego.py / stegano LSB)
  /** Characters an image of w x h pixels can hold (same estimate as the desktop app). */
  SC.stegoCapacity = (w, h) => Math.max(Math.floor((w * h * 3) / 8) - 16, 0);

  /** Hide text in RGBA pixel data (modified in place). Alpha is forced to opaque. */
  SC.stegoEmbed = function (rgba, width, height, payload) {
    const msg = te.encode(payload);
    const bytes = concat(te.encode(`${msg.length}:`), msg);
    const nbits = bytes.length * 8, padded = Math.ceil(nbits / 3) * 3;
    if (padded > width * height * 3) throw new CryptoError("The image is too small for this message.");
    for (let p = 0; p < width * height; p++) rgba[p * 4 + 3] = 255;
    for (let i = 0; i < padded; i++) {
      const bit = i < nbits ? (bytes[i >> 3] >> (7 - (i & 7))) & 1 : 0;
      const px = Math.floor(i / 3), c = px * 4 + (i % 3);
      rgba[c] = (rgba[c] & 0xfe) | bit;
    }
  };

  /** Read a hidden message from RGBA pixel data, or return null. */
  SC.stegoExtract = function (rgba, width, height) {
    const total = width * height * 3;
    let byte = 0, count = 0, limit = null, prefix = "", prefixLen = 0;
    const bytes = [];
    for (let i = 0; i < total; i++) {
      const px = Math.floor(i / 3);
      byte |= (rgba[px * 4 + (i % 3)] & 1) << (7 - count);
      if (++count === 8) {
        bytes.push(byte);
        if (limit === null) {
          if (byte === 58) {  // ':'
            if (!/^\d+$/.test(prefix)) return null;
            limit = parseInt(prefix, 10);
            prefixLen = prefix.length + 1;
          } else {
            prefix += String.fromCharCode(byte);
            if (prefix.length > 12) return null;
          }
        }
        byte = 0; count = 0;
        if (limit !== null && bytes.length - prefixLen === limit) {
          try { return td.decode(new Uint8Array(bytes.slice(prefixLen))); } catch (e) { return null; }
        }
        if (limit !== null && bytes.length - prefixLen > limit) return null;
      }
    }
    return null;
  };

  SC.stegoPayload = async (message, password, progress) => {
    if (!message) throw new CryptoError("Enter the message to hide.");
    return password ? SC.encryptText(message, password, progress) : message;
  };

  SC.stegoOpenPayload = async (payload, password, progress) => {
    if (payload === null || payload === "") throw new CryptoError("No hidden message was found in this image.");
    if (payload.startsWith(TEXT_PREFIX)) {
      if (!password) throw new PasswordRequired("This hidden message is encrypted. Enter its password.");
      return SC.decryptText(payload, password, progress);
    }
    return payload;
  };

  // ------------------------------------------------------------------ vault crypto (vault.py)
  SC.MIN_MASTER_LEN = 10;
  SC.checkMasterPassword = (pw) => {
    if (pw.length < SC.MIN_MASTER_LEN) throw new CryptoError(`The master password must be at least ${SC.MIN_MASTER_LEN} characters.`);
    if (pw.trim() !== pw) throw new CryptoError("The master password must not start or end with a space.");
  };
  SC.vaultKeyAad = (username) => te.encode("vault-key:" + username.toLowerCase());
  SC.entryAad = (userId, entryId) => te.encode(`entry:${userId}:${entryId}`);
  SC.splitMaster = async (master, salt, progress) => {
    const k = await SC.deriveKey(master, salt, 64, progress);
    return { auth: k.subarray(0, 32), wrap: k.subarray(32) };
  };
  SC.sha256 = async (b) => new Uint8Array(await subtle.digest("SHA-256", b));
  SC.utf8 = (s) => te.encode(s);
  SC.fromUtf8 = (b) => new TextDecoder().decode(b);

  // ------------------------------------------------------------------ CSV import (importers.py)
  // Same rules as the desktop app; tests/fixtures/csv holds the shared test files.
  SC.MAX_CSV_BYTES = 20 * 1024 * 1024;
  function csvRows(text) {
    const rows = []; let row = [], field = "", i = 0, quoted = false;
    while (i < text.length) {
      const c = text[i];
      if (quoted) {
        if (c === '"') { if (text[i + 1] === '"') { field += '"'; i += 2; continue; } quoted = false; i++; continue; }
        field += c; i++; continue;
      }
      if (c === '"' && field === "") { quoted = true; i++; continue; }
      if (c === ",") { row.push(field); field = ""; i++; continue; }
      if (c === "\r" || c === "\n") {
        row.push(field); rows.push(row); row = []; field = "";
        i += c === "\r" && text[i + 1] === "\n" ? 2 : 1; continue;
      }
      field += c; i++;
    }
    if (field !== "" || row.length) { row.push(field); rows.push(row); }
    return rows;
  }
  const COLS = {
    site: ["name", "title", "account"],
    url: ["url", "login_uri", "web site", "website", "uri", "login_url", "hostname"],
    user: ["username", "login_username", "login name", "user name", "user", "login", "username1"],
    email: ["email", "e-mail", "username2"],
    password: ["password", "login_password", "pass"],
    notes: ["notes", "note", "extra", "comments", "comment"],
    totp: ["totp", "login_totp", "otpauth", "otp", "otpsecret"],
  };
  const NOT_A_URL = new Set(["http://sn", "http://", "https://"]);
  const hostOf = (url) => {
    let h = "";
    try { h = new URL(url.includes("://") ? url : "https://" + url).hostname; } catch (e) { h = ""; }
    return h.startsWith("www.") ? h.slice(4) : h;
  };
  SC.parsePasswordCsv = (text) => {
    if (te.encode(text).length > SC.MAX_CSV_BYTES) throw new CryptoError("That file is too large to be a password export.");
    if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
    const rows = csvRows(text).filter((r) => r.some((c) => c.trim()));
    if (!rows.length) throw new CryptoError("That file is empty.");
    const header = rows[0].map((h) => h.trim().toLowerCase());
    const idx = {};
    for (const [k, names] of Object.entries(COLS)) {
      idx[k] = null;
      for (const n of names) if (header.includes(n)) { idx[k] = header.indexOf(n); break; }
    }
    if (idx.password === null) throw new CryptoError("This doesn't look like a password export: it has no password column. " +
      "Export your passwords as CSV from the other app, and choose that file.");
    const get = (row, k) => (idx[k] === null || idx[k] >= row.length ? "" : row[idx[k]].replace(/\r\n?/g, "\n"));
    const entries = []; let skipped = 0;
    for (const row of rows.slice(1)) {
      const username = get(row, "user").trim() || get(row, "email").trim();
      const password = get(row, "password");
      if (!username && !password) { skipped++; continue; }
      let url = get(row, "url").trim();
      if (NOT_A_URL.has(url.toLowerCase())) url = "";
      const site = get(row, "site").trim() || hostOf(url) || url || "(no name)";
      const notes = [get(row, "notes").trim()];
      if (url) notes.push("URL: " + url);
      const totp = get(row, "totp").trim();
      if (totp) notes.push("TOTP secret: " + totp);
      entries.push({ site, username, password, notes: notes.filter(Boolean).join("\n") });
    }
    return { entries, skipped };
  };

  root.SCCore = SC;
})(typeof window !== "undefined" ? window : globalThis);
