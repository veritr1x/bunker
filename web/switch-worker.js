import {verifyDesktopInputs} from "./desktop-inputs.js";
import {buildSwitchNro, switchApk} from "./switch-nro.mjs";

async function loadRuntime(release, region, separateSite) {
  if (!release || release.region !== region || ![1, 2].includes(release.format) ||
      !Number.isSafeInteger(release.size) || release.size < 4096 || release.size > (release.format === 2 ? 256 : 100) * 1024 * 1024 ||
      !/^[0-9a-f]{64}$/.test(release.sha256)) throw new Error("Missing Switch runtime for this region.");
  const base = region === "jp" && separateSite ? "../reincomp/" : "./";
  const step = release.format === 2 ? 64 * 1024 * 1024 : release.size;
  const pieces = [];
  for (let at = 0; at < release.size; at += step) {
    const suffix = release.format === 2 ? "." + pieces.length : "";
    const url = new URL(base + "switch/" + region + ".nro" + suffix, import.meta.url);
    const response = await fetch(url, {mode: "same-origin", redirect: "error"});
    if (!response.ok) throw new Error("Could not download the Switch runtime. Try again.");
    const piece = await response.blob();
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

self.onmessage = async ({data}) => {
  const log = value => self.postMessage({type: "log", value});
  try {
    log("Checking your game and master data…");
    const {region, label, kit} = await verifyDesktopInputs(data.game, data.master, data.separateSite);
    log("Loading the " + label + " Switch player…");
    const [runtime, {patchMaster}] = await Promise.all([
      loadRuntime(data.switchRelease, region, data.separateSite), import(`./${kit}/compiler.mjs`)
    ]);
    log("Preparing the game and applying Bunker’s master data patch…");
    const [apk, master] = await Promise.all([switchApk(data.game, region), patchMaster(data.master, region)]);
    log("Packing your NRO…");
    const value = await buildSwitchNro(runtime, apk, master, region);
    self.postMessage({type: "done", value});
  } catch (error) {
    self.postMessage({type: "error", value: error.message || String(error)});
  }
};
