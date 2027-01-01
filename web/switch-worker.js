import {verifyDesktopInputs} from "./desktop-inputs.js";
import {buildSwitchNro, switchApk} from "./switch-nro.mjs";

async function prepareMaster(release, master, region, kit) {
  // Only legacy kits use the desktop patcher. A published template needs
  // the table checksums from the matching Switch source.
  if (!release.master && release.format !== 3) {
    const {patchMaster} = await import(`./${kit}/compiler.mjs`);
    return patchMaster(master, region);
  }
  if (!release.master || release.region !== region ||
      ![release.master.patchedMasterSHA256, release.master.masterTablesSHA256]
        .every(pin => typeof pin === "string" && /^[0-9a-f]{64}$/.test(pin))) {
    throw new Error("Missing master data checksums for this edition.");
  }
  const workerPath = release.master.sharedWorker === true
    ? "./windows/master-worker.js" : "./switch/master/master-worker.js";
  const worker = new Worker(new URL(workerPath, import.meta.url));
  try {
    return await new Promise((resolve, reject) => {
      worker.onmessage = ({data}) => data.error ? reject(new Error(data.error)) : resolve(data.blob);
      worker.onerror = event => reject(new Error(event.message));
      worker.postMessage({master, profile: release.master});
    });
  } finally {
    worker.terminate();
  }
}

async function unpackRuntime(response, size) {
  // Pages stores the game-free template as a single gzip stream. Limit
  // expansion to the exact NRO size before checking its release digest.
  const reader = response.body.pipeThrough(new DecompressionStream("gzip")).getReader();
  const pieces = [];
  let length = 0;
  for (;;) {
    const {done, value} = await reader.read();
    if (done) return new Blob(pieces);
    length += value.byteLength;
    if (length > size) {
      await reader.cancel();
      throw new Error("Invalid Switch runtime size. Refresh the builder.");
    }
    pieces.push(value);
  }
}

async function loadRuntime(release, region, separateSite) {
  if (!release || release.region !== region || ![1, 2, 3].includes(release.format) ||
      !Number.isSafeInteger(release.size) || release.size < 4096 || release.size > (release.format === 1 ? 100 : 256) * 1024 * 1024 ||
      !/^[0-9a-f]{64}$/.test(release.sha256)) throw new Error("Missing Switch runtime for this region.");
  const base = separateSite ? "../reincomp/" : "./";
  const step = release.format === 2 ? 64 * 1024 * 1024 : release.size;
  const pieces = [];
  for (let at = 0; at < release.size; at += step) {
    const suffix = release.format === 3 ? ".pack" : release.format === 2 ? "." + pieces.length : "";
    const url = new URL(base + "switch/" + region + ".nro" + suffix, import.meta.url);
    const response = await fetch(url, {mode: "same-origin", redirect: "error"});
    if (!response.ok) throw new Error("Could not download the Switch runtime. Try again.");
    const piece = release.format === 3 ? await unpackRuntime(response, release.size) : await response.blob();
    if (piece.size !== Math.min(step, release.size - at)) throw new Error("Incomplete Switch runtime. Refresh this page and retry.");
    pieces.push(piece);
  }
  const blob = new Blob(pieces);
  if (blob.size !== release.size) throw new Error("Incomplete Switch runtime. Refresh this page and retry.");
  const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  const hash = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
  if (hash !== release.sha256) throw new Error("Switch runtime verification failed. Refresh the builder.");
  return blob;
}

// Both editions use the same archive as the mobile and desktop builders.
async function loadNotices(pin) {
  // A connection can drop while reading a large part. Retry just that
  // request once. Never retry or ignore a failed manifest or digest check.
  const get = async (name, retry = true) => {
    try {
      const response = await fetch("bundles/" + name, {mode: "same-origin", redirect: "error", cache: "no-cache"});
      if (!response.ok) throw new Error("Could not load the notice pack. Refresh the builder.");
      return await response.blob();
    } catch (error) {
      if (retry && error instanceof TypeError) return get(name, false);
      throw error;
    }
  };
  const manifest = JSON.parse(await (await get("notices.json")).text());
  if (!Number.isSafeInteger(pin.size) || pin.size <= 0 || pin.size > 256 * 1024 * 1024 ||
      manifest.size !== pin.size || manifest.sha256 !== pin.sha256 || !Array.isArray(manifest.parts))
    throw new Error("The notice pack does not match this Switch release. Refresh the builder.");
  const parts = [];
  let size = 0;
  for (const name of manifest.parts) {
    if (!/^notices\.zip(?:\.\d+)?$/.test(name)) throw new Error("Invalid notice pack.");
    const part = await get(name);
    size += part.size;
    if (!part.size || size > pin.size) throw new Error("Invalid notice pack size.");
    parts.push(part);
  }
  if (size !== pin.size) throw new Error("Incomplete notice pack. Refresh the builder.");
  return new Blob(parts);
}

self.onmessage = async ({data}) => {
  const log = value => self.postMessage({type: "log", value});
  try {
    log("Checking your game and master data…");
    const {region, label, kit} = await verifyDesktopInputs(data.game, data.master, data.separateSite);
    log("Loading the " + label + " Switch player…");
    const runtime = await loadRuntime(data.switchRelease, region, data.switchCompanion || data.separateSite);
    log("Preparing the game and applying Bunker’s master data patch…");
    const [apk, master] = await Promise.all([
      switchApk(data.game, region), prepareMaster(data.switchRelease, data.master, region, kit)
    ]);
    let notices;
    if (data.switchRelease.noticePack) {
      log("Loading Bunker notices…");
      notices = await loadNotices(data.switchRelease.noticePack);
    }
    log("Packing your NRO…");
    const value = await buildSwitchNro(runtime, apk, master, region, data.master, notices);
    self.postMessage({type: "done", value});
  } catch (error) {
    self.postMessage({type: "error", value: error.message || String(error)});
  }
};
