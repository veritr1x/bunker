// Page logic: collect the files, run the build in a worker, offer the result.
const $ = (id) => document.getElementById(id);
let worker;
let url = null;
let parts = [];  // A Windows build's two files: {name, blob, url, started}.
let building = false;  // One build at a time, however fast the button is pressed.
let windowsAvailable = false;
let windowsRuntime;
let linuxRelease;
let bunkerVersion, reincompVersion;

// The Bunker version this site builds (version.json, written by build_site.py).
fetch("version.json").then((r) => r.ok ? r.json() : null).then((v) => {
  bunkerVersion = v?.version;
  reincompVersion = v?.reincompVersion;
  windowsAvailable = v?.windows === true;
  windowsRuntime = v?.windowsRuntime;
  linuxRelease = v?.linuxRelease;
  $("linux-option").hidden = !linuxRelease;
  update();
}).catch(() => {});

const platform = () => document.querySelector("input[name=platform]:checked").value;

function update() {
  const ios = platform() === "ios";
  const windows = platform() === "windows";
  const linux = platform() === "linux";
  const desktop = windows || linux;
  if (bunkerVersion) $("bunker-version").textContent = desktop && reincompVersion
    ? "BUILDS REINCOMP " + reincompVersion + " · BUNKER " + bunkerVersion : "BUILDS BUNKER " + bunkerVersion;
  $("ports").hidden = desktop;
  $("custom-name").hidden = desktop;
  $("game-help").textContent = ios ? "Your decrypted 3.7.1 game IPA: Global (English/Korean) or Japanese (experimental)." : desktop ? "Original Global 3.7.1 ARM64 game APK." : "Original 3.7.1 ARM64 APK: Global (English/Korean) or Japanese (experimental).";
  $("game").accept = ios ? ".ipa" : ".apk";
  $("master-help").innerHTML = desktop ? "The original master data, <code>20240404193219.bin.e</code>."
    : `The original master data: <code>20240404193219.bin.e</code> for the Global ${ios ? "IPA" : "APK"}, <code>20240405123139.bin.e</code> for the Japanese ${ios ? "IPA" : "APK"}.`;
  const identity = checkIdentity();
  $("build-help").textContent = linux
    ? `Builds a Linux TAR from your two files. The first start downloads the runtime (${Math.ceil((linuxRelease?.size || 0) / 1048576)} MB). Choose your resource dump when you play.`
    : windows
    ? (windowsRuntime ? "Builds the Windows game in your browser. The first build downloads about 630 MB. Choose your game resources in the launcher." : windowsAvailable ? "The first Windows build can take hours. Keep this tab open. To resume, choose the same files in this browser. Choose your game resources in the launcher." : "The Windows compiler is not included in this build of the site.")
    : "Takes a few minutes and needs about 2 GB of free memory. A desktop browser works best.";
  $("build").disabled = building || (windows && !windowsAvailable) || (linux && !linuxRelease) || !($("game").files[0] && $("master").files[0]) || !identity.ok;
  for (const id of ["game", "master"]) {
    const file = $(id).files[0], chip = $(id + "-name");
    chip.textContent = file ? `${file.name} · ${Math.max(1, Math.round(file.size / 1048576))} MB` : "NOT CHOSEN";
    chip.classList.toggle("ok", !!file);
  }
}

// A second copy's App ID and Name (app_identity.js; the build checks the same rules again).
function checkIdentity() {
  if (["windows", "linux"].includes(platform())) return { ok: true, appId: null, appName: null };
  const ios = platform() === "ios";
  $("app-id-hint").textContent = ios ? "iOS: letters, digits and -, in parts separated by dots."
    : "Android: letters, digits and _, in parts separated by dots, each starting with a letter.";
  const result = checkAppIdentity(platform(), $("app-id").value, $("app-name").value, Number($("port-offset").value || 0));
  for (const [field, id] of [["appId", "app-id"], ["appName", "app-name"], ["portOffset", "port-offset"]]) {
    const message = result.errors[field] || result.warnings[field] || "";
    const box = $(id + "-error");  // Rewritten only when it changes: screen readers announce each change.
    if (box.textContent !== message) box.textContent = message;
    box.classList.toggle("warning", !result.errors[field] && !!message);
    $(id).setAttribute("aria-invalid", result.errors[field] ? "true" : "false");
  }
  return { ok: Object.keys(result.errors).length === 0, appId: result.appId, appName: result.appName };
}

function log(line) {
  const box = $("log");
  box.textContent += line + "\n";
  box.scrollTop = box.scrollHeight;
}

document.querySelectorAll("input[name=platform]").forEach((r) => r.addEventListener("change", () => {
  $("result").style.display = "none";
  update();
}));
$("game").addEventListener("change", update);
$("master").addEventListener("change", update);
for (const id of ["app-id", "app-name", "port-offset"]) $(id).addEventListener("input", update);

$("build").addEventListener("click", () => {
  if (building) return;
  const game = $("game").files[0], master = $("master").files[0];
  if (!game || !master) { log("Choose the game file and the master data first."); return; }
  const expected = platform() === "ios" ? ".ipa" : ".apk";
  if (!game.name.toLowerCase().endsWith(expected)) { log(`Choose the game ${expected} file.`); return; }
  if (game.name === master.name) { log("Choose two different files."); return; }
  const desktop = ["windows", "linux"].includes(platform());
  const portOffset = desktop ? 0 : Number($("port-offset").value || 0);
  if (!Number.isInteger(portOffset) || portOffset < 0 || portOffset > 57455) { log("The port offset must be a whole number from 0 to 57455."); return; }
  const identity = checkIdentity();
  if (!identity.ok) { log("Correct the second-copy settings first."); return; }
  building = true;
  document.querySelectorAll("input[name=platform]").forEach(r => { r.disabled = true; });
  $("build").disabled = true;
  $("result").style.display = "none";
  $("log").textContent = "";
  if (url) URL.revokeObjectURL(url);
  for (const part of parts) URL.revokeObjectURL(part.url);
  url = null;
  parts = [];
  worker = new Worker(desktop ? platform() + "-worker.js" : "worker.js", {
    type: desktop ? "module" : "classic"
  });
  worker.onerror = (event) => endBuild("Build failed: " + event.message);
  worker.onmessage = handleMessage;
  worker.postMessage({ platform: platform(), game, master, portOffset, windowsRuntime, linuxRelease, appId: identity.appId, appName: identity.appName });
});

function endBuild(message) {
  worker.terminate();
  building = false;
  document.querySelectorAll("input[name=platform]").forEach(r => { r.disabled = false; });
  update();
  log(message);
}

function handleMessage({ data }) {
  if (data.type === "log") log(data.value);
  if (data.type === "error") endBuild("Build failed: " + data.value);
  if (data.type === "done") {
    const { name, blob, split, dataName } = data.value;
    const twoFiles = Number.isSafeInteger(split) && split > 0 && split < blob.size && !!dataName;
    $("download").hidden = twoFiles;
    $("windows-files").hidden = !twoFiles;
    if (twoFiles) {
      showParts([{ name, blob: blob.slice(0, split, "application/vnd.microsoft.portable-executable") },
                 { name: dataName, blob: blob.slice(split, blob.size, "application/octet-stream") }]);
    } else {
      url = URL.createObjectURL(blob);
      $("download").href = url;
      $("download").download = name;
      $("download").textContent = `Download ${name} (${Math.round(blob.size / 1048576)} MB)`;
    }
    $("sign-android").hidden = !name.endsWith(".apk");
    $("play-windows").hidden = !name.endsWith(".apk");
    $("install-windows").hidden = !name.endsWith(".exe");
    $("install-linux").hidden = !name.endsWith(".tar");
    $("sign-ios").hidden = !name.endsWith(".ipa");
    $("result").style.display = "block";
    endBuild("Done.");
  }
}

// A Windows build is two files, the launcher and its data. Each download starts from the player's own click,
// and browsers that can write into a chosen folder (Chrome, Edge) also offer to save both there at once.
function showParts(files) {
  parts = files.map((file) => ({ ...file, url: URL.createObjectURL(file.blob), started: false }));
  const megabytes = (blob) => Math.max(1, Math.round(blob.size / 1048576)).toLocaleString("en-US") + " MB";
  for (const [index, id] of ["exe", "data"].entries()) {
    const part = parts[index], link = $("download-" + id);
    $(id + "-name").textContent = part.name;
    $(id + "-size").textContent = (index ? "Your game data" : "The launcher") + " · " + megabytes(part.blob);
    link.href = part.url;
    link.download = part.name;
    link.textContent = index ? "Download data" : "Download EXE";
    link.classList.remove("got");
    link.onclick = () => {
      part.started = true;
      link.classList.add("got");
      link.textContent = "Download again";
      partsStatus();
    };
  }
  $("save-folder").hidden = typeof window.showDirectoryPicker !== "function";
  $("save-folder").disabled = false;
  partsStatus();
}

function partsStatus(text, done) {
  const started = parts.filter((part) => part.started).length;
  $("parts-status").textContent = text || (started === 2 ? "2 of 2 started. When both finish, open the EXE in their folder."
    : started + " of 2 started. You need both files.");
  $("parts-status").classList.toggle("done", done ?? started === 2);
}

$("save-folder").addEventListener("click", async () => {
  let folder;
  try {
    folder = await window.showDirectoryPicker({ id: "bunker-windows-build", mode: "readwrite" });
  } catch (error) {
    if (error.name !== "AbortError") partsStatus("Could not open a folder: " + error.message, false);
    return;
  }
  $("save-folder").disabled = true;
  try {
    for (const [index, part] of parts.entries()) {
      partsStatus(`Saving ${part.name} (${index + 1} of 2) in ${folder.name}…`, false);
      const file = await folder.getFileHandle(part.name, { create: true });
      await part.blob.stream().pipeTo(await file.createWritable());
    }
    partsStatus(`Both files are in ${folder.name}. Open ${parts[0].name} there.`, true);
  } catch (error) {
    partsStatus(`Could not save in ${folder.name}: ${error.message}. Use the two download buttons.`, false);
  } finally {
    $("save-folder").disabled = false;
  }
});

update();
