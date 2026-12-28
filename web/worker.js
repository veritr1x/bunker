// Runs the build in a background thread so the page stays responsive.

let ready = null;
const post = (type, value) => self.postMessage({ type, value });

async function fetchBytes(url, label) {
  const response = await fetch(url, { cache: "no-cache" });  // revalidated: a release must not mix with cached files
  if (!response.ok) throw new Error(`Cannot download ${label} (${response.status})`);
  const total = Number(response.headers.get("Content-Length")) || 0;
  const reader = response.body.getReader();
  const parts = [];
  let received = 0, shown = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value);
    received += value.length;
    if (total && received - shown > total / 20) {
      shown = received;
      post("log", `Downloading ${label}… ${Math.min(100, Math.round((received / total) * 100))}%`);  // The total counts the packed bytes.
    }
  }
  const bytes = new Uint8Array(received);
  let offset = 0;
  for (const part of parts) { bytes.set(part, offset); offset += part.length; }
  return bytes;
}

// A missing pack is a build failure, rather than a silently incomplete APK.
async function fetchNotices(pyodide) {
  const response = await fetch("bundles/notices.json", { cache: "no-cache" });
  if (!response.ok) throw new Error(`Cannot download the notice manifest (${response.status})`);
  const { parts, size } = await response.json();
  if (!Array.isArray(parts) || !parts.length || !Number.isSafeInteger(size) || size <= 0) {
    throw new Error("Invalid notice manifest");
  }
  const FS = pyodide.FS, path = "/bundles/notices.zip";
  FS.mkdirTree("/bundles");
  const stream = FS.open(path, "w");
  let received = 0;
  try {
    for (let i = 0; i < parts.length; i++) {
      const bytes = await fetchBytes("bundles/" + parts[i], `the notices (${i + 1}/${parts.length})`);
      FS.write(stream, bytes, 0, bytes.length);
      received += bytes.length;
    }
    if (received !== size) throw new Error("The notice download is incomplete");
  } finally {
    FS.close(stream);
  }
  return path;
}

// The finished file goes to the page as a Blob built from pieces, so it is never
// held whole twice: browsers can keep a large Blob out of the page's memory.
class Pieces {
  constructor() { this.blob = new Blob([]); this.pending = []; this.size = 0; }
  add(bytes) {
    this.pending.push(bytes);
    this.size += bytes.length;
    if (this.pending.length >= 8) this.fold();
  }
  fold() { this.blob = new Blob([this.blob, ...this.pending], { type: "application/octet-stream" }); this.pending = []; }
  done() { this.fold(); return this.blob; }
}

function writeFile(pyodide, path, bytes) {
  pyodide.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
  pyodide.FS.writeFile(path, bytes);
}

async function setup() {
  post("log", "Loading Python…");
  // The full site already ships the same Python runtime for the desktop
  // and Switch builders. Mobile-only sites can still use the pinned CDN.
  const release = await fetch("version.json", { cache: "no-cache" });
  if (!release.ok) throw new Error("Could not load the builder version.");
  const indexURL = (await release.json()).localMobilePython
    ? new URL("windows/pyodide/", self.location.href).href
    : "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/";
  importScripts(indexURL + "pyodide.js");
  const pyodide = await loadPyodide({ indexURL });
  await pyodide.loadPackage(["pycryptodome", "msgpack", "lz4", "fonttools"]);
  pyodide.setStdout({ batched: (line) => post("log", line) });
  pyodide.setStderr({ batched: (line) => post("log", line) });
  const manifest = await (await fetch("py/manifest.json", { cache: "no-cache" })).json();
  for (const file of manifest) {
    writeFile(pyodide, "/repo/" + file, new Uint8Array(await (await fetch("py/" + file, { cache: "no-cache" })).arrayBuffer()));
  }
  pyodide.runPython("import sys; sys.path.insert(0, '/repo/web'); import webbuild");
  return pyodide;
}

self.onmessage = async ({ data }) => {
  const { platform, game, master, portOffset = 0, appId = null, appName = null } = data;
  try {
    ready = ready || setup();
    const pyodide = await ready;
    const FS = pyodide.FS;
    // Your files are read where they are, without copying them into memory.
    try { FS.unmount("/input"); } catch (_) {}
    FS.mkdirTree("/input");
    FS.mount(FS.filesystems.WORKERFS, { files: [game, master] }, "/input");
    const gamePath = "/input/" + game.name, masterPath = "/input/" + master.name;
    const log = (line) => post("log", line);
    const builder = pyodide.globals.get("webbuild");
    // The APK or IPA comes out in pieces as it is written; it is never a file here.
    const pieces = new Pieces();
    const handOver = (piece) => {
      const buffer = piece.getBuffer("u8");
      pieces.add(buffer.data.slice());
      buffer.release();
      piece.destroy();
    };
    let name;
    if (platform === "android") {
      writeFile(pyodide, "/bundles/android.zip", await fetchBytes("bundles/android.zip", "the launcher"));
      const notices = await fetchNotices(pyodide);
      builder.build_android(gamePath, masterPath, "/bundles/android.zip", handOver, log, portOffset, notices, appId, appName);
      name = "bunker.apk";
    } else {
      writeFile(pyodide, "/bundles/ios-framework.zip", await fetchBytes("bundles/ios-framework.zip", "the launcher"));
      writeFile(pyodide, "/bundles/ios-python.zip", await fetchBytes("bundles/ios-python.zip", "Tools"));
      const notices = await fetchNotices(pyodide);
      builder.build_ios(gamePath, masterPath, "/bundles/ios-framework.zip", "/bundles/ios-python.zip", handOver, log, portOffset, notices, appId, appName);
      name = "bunker.ipa";
    }
    const blob = pieces.done();
    for (const file of FS.readdir("/bundles")) if (file !== "." && file !== "..") FS.unlink("/bundles/" + file);
    self.postMessage({ type: "done", value: { name, blob } });
  } catch (error) {
    const lines = String(error.message || error).split("\n").filter(Boolean);
    // The builder's own errors (ValueError, RuntimeError) are sentences for the page: show only the sentence.
    const own = /^(?:ValueError|RuntimeError): (.+)$/.exec(lines[lines.length - 1] || "");
    post("error", own ? own[1] : lines.slice(-3).join("\n"));
  }
};
