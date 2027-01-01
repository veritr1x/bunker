// Pack the player's inputs in a standard NRO RomFS. Operate on Blob slices
// so we don't copy the entire APK or keep a second NRO in the worker heap.
const names = new TextEncoder();
const read = async (file, at, size) => new DataView(await file.slice(at, at + size).arrayBuffer());
const align = (n, multiple) => Math.ceil(n / multiple) * multiple;
const end = 0xffffffff;
const profiles = {
  global: {settings: 219900, length: 20495308, crc: 0x7bcbb397, folder: "BunkerGlobal"},
  jp: {settings: 219692, length: 20491492, crc: 0x4b0f8dfa, folder: "BunkerJP"},
};

function crc32(bytes) {
  const table = Uint32Array.from({length: 256}, (_, i) => {
    for (let k = 0; k < 8; k++) i = (i >>> 1) ^ ((i & 1) ? 0xedb88320 : 0);
    return i;
  });
  let result = 0xffffffff;
  for (const byte of bytes) result = table[(result ^ byte) & 255] ^ (result >>> 8);
  return (result ^ 0xffffffff) >>> 0;
}

// Android's frame pacer would wait for a Java Choreographer on Switch. The
// native player paces EGL itself. Only change this one PlayerSettings byte.
// The resulting ZIP is a game data file for the loader, never an installer.
export async function switchApk(apk, region) {
  if (!Object.hasOwn(profiles, region)) throw new Error("Unsupported Switch game region");
  const profile = profiles[region], target = "assets/bin/Data/globalgamemanagers";
  const footer = await read(apk, apk.size - 22, 22);
  if (footer.byteLength !== 22 || footer.getUint32(0, true) !== 0x06054b50 ||
      footer.getUint32(4, true) || footer.getUint16(20, true)) throw new Error("Expected the original APK");
  const count = footer.getUint16(10, true);
  const start = footer.getUint32(16, true), size = footer.getUint32(12, true);
  if (footer.getUint16(8, true) !== count || start + size + 22 !== apk.size)
    throw new Error("Unexpected APK directory");
  const dir = await read(apk, start, size);
  const offsets = [], decoder = new TextDecoder();
  let entry, pos = 0;
  for (let i = 0; i < count; i++) {
    if (pos + 46 > size || dir.getUint32(pos, true) !== 0x02014b50) throw new Error("Invalid APK directory");
    const length = dir.getUint16(pos + 28, true);
    const next = pos + 46 + length + dir.getUint16(pos + 30, true) + dir.getUint16(pos + 32, true);
    if (next > size) throw new Error("Truncated APK directory");
    offsets.push(pos + 42);
    if (decoder.decode(new Uint8Array(dir.buffer, pos + 46, length)) === target) {
      if (entry !== undefined) throw new Error("Duplicate Unity settings");
      entry = pos;
    }
    pos = next;
  }
  if (entry === undefined || pos !== size || dir.getUint16(entry + 10, true) !== 8 ||
      dir.getUint32(entry + 16, true) !== profile.crc || dir.getUint32(entry + 24, true) !== profile.length)
    throw new Error("The Unity settings do not match this game region");
  const localAt = dir.getUint32(entry + 42, true);
  const local = await read(apk, localAt, 30);
  const oldSize = dir.getUint32(entry + 20, true);
  if (local.getUint32(0, true) !== 0x04034b50 || local.getUint16(6, true) !== 0 ||
      local.getUint16(8, true) !== 8 || local.getUint32(14, true) !== profile.crc ||
      local.getUint32(18, true) !== oldSize || local.getUint32(22, true) !== profile.length)
    throw new Error("Unexpected Unity settings header");
  const data = localAt + 30 + local.getUint16(26, true) + local.getUint16(28, true);
  if (data + oldSize > start) throw new Error("Truncated Unity settings");
  const raw = apk.slice(data, data + oldSize).stream().pipeThrough(new DecompressionStream("deflate-raw"));
  const bytes = new Uint8Array(await new Response(raw).arrayBuffer());
  if (bytes.length !== profile.length || crc32(bytes) !== profile.crc || bytes[profile.settings] !== 1)
    throw new Error("Unrecognized Unity settings");
  bytes[profile.settings] = 0;
  const checksum = crc32(bytes);
  // Store the changed file uncompressed. Browser encoders can produce
  // different DEFLATE output. Keep the following entries page-aligned.
  const padding = new DataView(new ArrayBuffer(4 + (oldSize - bytes.length - 4 & 4095)));
  padding.setUint16(0, 0xffff, true);
  padding.setUint16(2, padding.byteLength - 4, true);
  const extra = local.getUint16(28, true) + padding.byteLength;
  if (extra > 65535) throw new Error("Invalid APK alignment");
  const change = padding.byteLength + bytes.length - oldSize;
  local.setUint16(8, 0, true);
  local.setUint16(28, extra, true);
  local.setUint32(14, checksum, true);
  local.setUint32(18, bytes.length, true);
  dir.setUint16(entry + 10, 0, true);
  dir.setUint32(entry + 16, checksum, true);
  dir.setUint32(entry + 20, bytes.length, true);
  for (const at of offsets) {
    const off = dir.getUint32(at, true);
    if (off >= data + oldSize) dir.setUint32(at, off + change, true);
  }
  footer.setUint32(16, start + change, true);
  return new Blob([apk.slice(0, localAt), local, apk.slice(localAt + 30, data),
    padding, bytes, apk.slice(data + oldSize, start), dir, footer]);
}

function bucket(bytes) {
  let hash = 123456789;
  for (const b of bytes) hash = ((hash >>> 5) | (hash << 27)) ^ b;
  return (hash >>> 0) % 3;
}

// Exactly one root, three files. Same order and alignment as build_romfs.
export function switchRomfs(apk, master, region) {
  if (!Object.hasOwn(profiles, region)) throw new Error("Unknown Switch build");
  const files = [["base.apk", apk], ["master.bin", master], ["region.txt", new Blob([region + "\n"])]];
  const header = new DataView(new ArrayBuffer(512));
  const parts = [header];
  const directories = new Uint32Array([0, end, end, 0, end, end, 0, end, 0]);
  const hashes = new Uint32Array([end, end, end]);
  const entries = [];
  let data = 0, cursor = 0;
  for (const [name, file] of files) {
    if (!(file instanceof Blob) || !file.size) throw new Error("Missing " + name);
    const encoded = names.encode(name), slot = bucket(encoded);
    const entry = new DataView(new ArrayBuffer(32 + align(encoded.length, 4)));
    const offset = align(data, 16);
    parts.push(new Uint8Array(offset - data), file);
    data = offset + file.size;
    entry.setUint32(4, entries.length === files.length - 1 ? end : cursor + entry.byteLength, true);
    entry.setBigUint64(8, BigInt(offset), true);
    entry.setBigUint64(16, BigInt(file.size), true);
    entry.setUint32(24, hashes[slot], true);
    entry.setUint32(28, encoded.length, true);
    new Uint8Array(entry.buffer, 32).set(encoded);
    hashes[slot] = cursor;
    entries.push(entry);
    cursor += entry.byteLength;
  }
  const table = 512 + align(data, 4);
  [80, table, 12, table + 12, 24, table + 36, 12, table + 48, cursor, 512]
    .forEach((value, i) => header.setBigUint64(8 * i, BigInt(value), true));
  return new Blob([...parts, new Uint8Array(align(data, 4) - data), directories, hashes, ...entries]);
}

// A full player already contains the immutable original Bunker web app.
// Keep the directory tree, file hashes, siblings and data intact. Replace
// only the *root* input slots. Only the small metadata tables need
// to be copied, even for an APK hundreds of megabytes in size.
async function fillInputs(rom, apk, master, region, originalMaster, notices) {
  if (!Object.hasOwn(profiles, region)) throw new Error("Unknown Switch build");
  const slots = new Map([["base.apk", apk], ["master.bin", master],
    ["region.txt", new Blob([region + "\n"])]]);
  const invalid = () => { throw new Error("Invalid or already filled Switch template"); };
  const header = await read(rom, 0, 80);
  if (header.byteLength !== 80) invalid();
  const h = Array.from({length: 10}, (_, i) => Number(header.getBigUint64(8 * i, true)));
  if (h[0] !== 80 || h[9] !== 512 || !h.every(Number.isSafeInteger) ||
      h[1] < h[9] || h[7] + h[8] !== rom.size || h[8] > 8 * 1024 * 1024) invalid();
  for (const i of [1, 3, 5]) if (!h[i + 1] || h[i] + h[i + 1] !== h[i + 2]) invalid();
  const table = await read(rom, h[7], h[8]);
  const parts = [], seen = new Set();
  const decoder = new TextDecoder("utf-8", {fatal: true});
  let cursor = h[1] - h[9], noticePin;
  for (let at = 0; at < table.byteLength;) {
    if (at + 32 > table.byteLength) invalid();
    const length = table.getUint32(at + 28, true);
    const start = Number(table.getBigUint64(at + 8, true));
    const size = Number(table.getBigUint64(at + 16, true));
    if (!length || at + 32 + length > table.byteLength || h[9] + start + size > h[1]) invalid();
    const name = decoder.decode(new Uint8Array(table.buffer, at + 32, length));
    // Older full players have no original-master slot. New players need
    // the unchanged file as well as the active patch for Content editors.
    const root = table.getUint32(at, true) === 0;
    if (root && name === "original-master.bin.e") slots.set(name, originalMaster);
    if (root && name === "notices.zip") slots.set(name, notices);
    if (root && name === "notice-pack.json") {
      if (noticePin !== undefined || size > 256) invalid();
      noticePin = JSON.parse(await rom.slice(h[9] + start, h[9] + start + size).text());
    }
    if (root && slots.has(name)) {
      const file = slots.get(name);
      const marker = "BUNKER_NX_INPUT/" + name + "\n";
      if (seen.has(name) || size !== marker.length ||
          await rom.slice(h[9] + start, h[9] + start + size).text() !== marker) invalid();
      if (!(file instanceof Blob) || !file.size) throw new Error("Missing " + name);
      seen.add(name);
      const offset = align(cursor, 16);
      parts.push(new Uint8Array(offset - cursor), file);
      table.setBigUint64(at + 8, BigInt(offset), true);
      table.setBigUint64(at + 16, BigInt(file.size), true);
      cursor = offset + file.size;
    }
    at += 32 + align(length, 4);
  }
  if (slots.size !== seen.size) invalid();
  // Check the actual bytes against the pin in the verified NRO, including
  // when the site and its cached notice parts are from different releases.
  if (seen.has("notices.zip") || noticePin !== undefined || notices) {
    if (!seen.has("notices.zip") || noticePin?.size !== notices.size) invalid();
    const digest = await crypto.subtle.digest("SHA-256", await notices.arrayBuffer());
    const sha = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
    if (sha !== noticePin.sha256) throw new Error("Notice pack verification failed. Refresh the builder.");
  }
  const padding = align(cursor, 4) - cursor;
  const delta = h[9] + cursor + padding - h[1];
  for (const i of [1, 3, 5, 7]) header.setBigUint64(8 * i, BigInt(h[i] + delta), true);
  return new Blob([header, rom.slice(80, h[1]), ...parts, new Uint8Array(padding),
    rom.slice(h[1], h[7]), table]);
}

export async function buildSwitchNro(runtime, gameData, master, region, originalMaster, notices) {
  const head = await read(runtime, 0, 128);
  if (head.byteLength !== 128 || head.getUint32(16, true) !== 0x304f524e)
    throw new Error("Invalid Switch runtime");
  const start = head.getUint32(24, true);
  const assets = await read(runtime, start, 56);
  if (start < 128 || start % 4096 || assets.byteLength !== 56 || assets.getUint32(0, true) !== 0x54455341 ||
      assets.getUint32(4, true) !== 0)
    throw new Error("Expected a Switch runtime without game data");
  const current = Number(assets.getBigUint64(40, true));
  const size = Number(assets.getBigUint64(48, true));
  if (!!current !== !!size || (current && (current < 56 || start + current + size !== runtime.size)))
    throw new Error("Invalid Switch runtime assets");
  const prefix = current ? start + current : runtime.size;
  const romfs = current ? await fillInputs(runtime.slice(prefix), gameData, master, region, originalMaster, notices) :
    switchRomfs(gameData, master, region);
  const offset = align(prefix, 16);
  assets.setBigUint64(40, BigInt(offset - start), true);
  assets.setBigUint64(48, BigInt(romfs.size), true);
  const blob = new Blob([runtime.slice(0, start), assets, runtime.slice(start + 56, prefix),
    new Uint8Array(offset - prefix), romfs], {type: "application/octet-stream"});
  return {blob, name: profiles[region].folder + ".nro"};
}
