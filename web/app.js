// Page logic: collect the files, run the build in a worker, offer the result.
import {desktopProfiles, identifyInput, pairError} from "./desktop-inputs.js";
import {gameApk} from "./game-apk.js";

const $ = (id) => document.getElementById(id);
let worker;
let url = null;
let parts = [];  // A Windows build's two files: {name, blob, url, started}.
let building = false;  // One build at a time, however fast the button is pressed.
let site;
const fileChecks = new WeakMap();
const gameChecks = new WeakMap();

// The Bunker version this site builds (version.json, written by build_site.py).
fetch("version.json").then((r) => r.ok ? r.json() : null).then((v) => {
  site = v;
  if (site?.switchOnly) {
    document.querySelectorAll("input[name=platform]").forEach(r => {
      r.checked = r.value === "switch";
      r.closest("label").hidden = !r.checked;
    });
    $("switch-option").style.gridColumn = "1 / -1";
    if (site.emulator) $("switch-title").textContent = "SWITCH EMULATOR";
  }
  for (const target of ["windows", "linux", "switch"]) {
    $(target + "-regions").textContent = availableRegions(target)
      .map(region => region === "jp" ? "JP" : "Global").join(" / ");
  }
  for (const target of ["linux", "switch"]) {
    $(target + "-option").hidden = !availableRegions(target).length;
  }
  update();
}).catch(() => {});

const platform = () => document.querySelector("input[name=platform]:checked").value;

// Each optional player is available only for regions with a matching kit.
function availableRegions(target) {
  if (!["windows", "linux", "switch"].includes(target)) return ["global", "jp"];
  return ["global", "jp"].filter(region => {
    const release = region === "jp" ? site?.jp : site;
    if (target === "switch") return !!release?.switchRelease;
    return target === "linux" ? !!release?.linuxRelease : release?.windows === true;
  });
}

// File objects are immutable snapshots. Cache the checks for tab changes and
// always render from the current selection when an older check finishes.
function chosenGame() {  // {file} with the complete game APK, or {error}.
  const files = [...$("game").files];
  if (!files.length) return {};
  if (!gameChecks.has(files[0])) {
    const state = {checking: true};
    gameChecks.set(files[0], state);
    gameApk(files)
      .then(result => Object.assign(state, result), error => { state.error = error.message; })
      .finally(() => { state.checking = false; update(); });
  }
  return gameChecks.get(files[0]);
}

function fileCheck(id) {
  const chosen = id === "game" ? chosenGame() : {file: $(id).files[0]}, {file} = chosen;
  if (!file) return chosen;
  if (!fileChecks.has(file)) {
    const state = {checking: true};
    fileChecks.set(file, state);
    identifyInput(file, id === "game" ? "apk" : "master")
      .then(region => { state.region = region; }, error => { state.error = error.message; })
      .finally(() => { state.checking = false; update(); });
  }
  return fileChecks.get(file);
}

// Android also takes an APK that differs from the original: the build checks the files it changes.
function androidSelection() {
  const game = chosenGame();
  return {game, error: game.error, pending: game.checking};
}

function desktopSelection() {
  const game = fileCheck("game"), master = fileCheck("master");
  const region = game.region || master.region;
  const profile = desktopProfiles[region];
  const regions = availableRegions(platform());
  const release = (region || regions[0]) === "jp" ? site?.jp : site;
  const unavailable = profile && site && !regions.includes(region)
    ? `This builder does not include the ${profile.label} ${({windows: "Windows", linux: "Linux", switch: "Switch"})[platform()]} release.` : "";
  const error = game.error || master.error || pairError(game.region, master.region) || unavailable;
  const pending = game.checking || master.checking;
  const ready = !!(game.region && master.region && !error && regions.includes(region));
  return {game, master, profile, release, ready, error, pending};
}

function update() {
  const ios = platform() === "ios";
  const windows = platform() === "windows";
  const linux = platform() === "linux";
  const nx = platform() === "switch";
  const desktop = windows || linux || nx;
  const selection = desktop ? desktopSelection() : ios ? {} : androidSelection();
  const {profile, error, pending} = selection;
  const {windows: windowsAvailable, windowsRuntime, windowsFirstLaunch, windowsLocal, linuxRelease, reincompVersion} = selection.release || {};
  $("runtime-choice").hidden = !windows || !windowsLocal;
  $("runtime-mode").disabled = building || !windows || !windowsLocal;
  const bunkerVersion = site?.version;
  if (bunkerVersion) $("bunker-version").textContent = desktop && reincompVersion
    ? "BUILDS REINCOMP " + reincompVersion + " · BUNKER " + bunkerVersion : "BUILDS BUNKER " + bunkerVersion;
  $("archive-help").hidden = nx;
  $("ports").hidden = desktop;
  $("custom-name").hidden = desktop;
  const regions = availableRegions(platform());
  const editions = regions.map(region => region === "jp" ? "Japanese (experimental)" : "Global (English/Korean)");
  const input = ios ? "Decrypted 3.7.1 game IPA" : "Original 3.7.1 ARM64 game: .apk, .apkm, .xapk or .apks";
  $("game-help").textContent = desktop && selection.game.region ? `${profile.label} 3.7.1 ARM64 APK verified.`
    : editions.length ? `${input}. ${editions.join(" or ")}.` : input + ".";
  $("game").accept = ios ? ".ipa" : ".apk,.apkm,.xapk,.apks";
  $("game").multiple = !ios;
  $("master-help").innerHTML = desktop && selection.master.region && !error ? `${profile.label} master data verified.`
    : desktop && profile ? `Choose <code>${profile.masterName}</code>.`
    : regions.length ? "Use " + regions.map(region => {
      const {masterName, label} = desktopProfiles[region];
      return `<code>${masterName}</code> for ${label}`;
    }).join(" or ") + "." : "Choose the matching original master data.";
  const identity = checkIdentity();
  $("build-help").textContent = nx
    ? site?.emulator ? "Build a test NRO in your browser. Copy it and the extracted revision/0 folder to your emulator’s SD card."
      : "Build a Switch homebrew NRO in your browser. Copy it and the extracted revision/0 folder to your SD card. Setup may take several minutes on first launch."
    : linux
    ? `Builds a Linux TAR from your two files. The first start downloads the runtime (${Math.ceil((linuxRelease?.size || 0) / 1048576)} MB). Choose your resource dump when you play.`
    : windows
    ? (windowsLocal && $("runtime-mode").value === "local"
      ? "Downloads the compiler and player files. Save the EXE and PAK together. Your PC compiles the runtime on first launch. This can take hours. Reopen the EXE to resume."
      : windowsRuntime ? "Downloads the ready-to-play runtime and player files. Choose your game resources in the launcher."
      : windowsFirstLaunch ? "Save the EXE and PAK in the same folder. You can then close this tab. The EXE compiles the game on your PC the first time you run it. If interrupted, run the EXE again to resume."
      : windowsAvailable ? "The first Windows build can take hours. Keep this tab open. To resume, choose the same files in this browser. Choose your game resources in the launcher." : "The Windows compiler is not included in this build of the site.")
    : "Takes a few minutes and needs about 2 GB of free memory. A desktop browser works best.";
  const status = $("file-status");
  const message = error || (pending ? "Checking your files on this device…" : "");
  if (status.textContent !== message) status.textContent = message;
  status.classList.toggle("warning", !error);
  $("build").disabled = building || (desktop && !selection.ready) || !!error || !!pending || !($("game").files[0] && $("master").files[0]) || !identity.ok;
  for (const id of ["game", "master"]) {
    const files = [...$(id).files], chip = $(id + "-name"), size = files.reduce((sum, file) => sum + file.size, 0);
    const invalid = !!selection[id]?.error || (id === "master" && !!pairError(selection.game?.region, selection.master?.region));
    $(id).setAttribute("aria-invalid", String(invalid));
    $(id).disabled = building;
    chip.textContent = files.length ? `${files.map(file => file.name).join(" + ")} · ${Math.max(1, Math.round(size / 1048576))} MB` : "NOT CHOSEN";
    chip.classList.toggle("ok", files.length > 0 && !invalid && (!desktop || !!selection[id].region));
  }
}

// A second copy's App ID and Name (app_identity.js; the build checks the same rules again).
function checkIdentity() {
  if (["windows", "linux", "switch"].includes(platform())) return { ok: true, appId: null, appName: null };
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
for (const id of ["game", "master"]) $(id).addEventListener("change", () => {
  $("result").style.display = "none";
  update();
});
for (const id of ["app-id", "app-name", "port-offset"]) $(id).addEventListener("input", update);
$("runtime-mode").addEventListener("change", () => {
  $("result").style.display = "none";
  update();
});

$("build").addEventListener("click", () => {
  if (building) return;
  const ios = platform() === "ios", game = ios ? $("game").files[0] : chosenGame().file, master = $("master").files[0];
  if (!game || !master) { log("Choose the game file and the master data first."); return; }
  const desktop = ["windows", "linux", "switch"].includes(platform());
  const selection = desktop ? desktopSelection() : {};
  if (desktop && !selection.ready) return;
  const {windowsRuntime, windowsFirstLaunch, linuxRelease, switchRelease} = selection.release || {};
  const switchPlayer = switchRelease && site?.switchProfiles
    ? {...switchRelease, master: site.switchProfiles[selection.game.region]} : switchRelease;
  if (ios && !game.name.toLowerCase().endsWith(".ipa")) { log("Choose the game .ipa file."); return; }
  if (!desktop && game.name === master.name) { log("Choose two different files."); return; }
  const portOffset = desktop ? 0 : Number($("port-offset").value || 0);
  if (!Number.isInteger(portOffset) || portOffset < 0 || portOffset > 57455) { log("The port offset must be a whole number from 0 to 57455."); return; }
  const identity = checkIdentity();
  if (!identity.ok) { log("Correct the second-copy settings first."); return; }
  building = true;
  document.querySelectorAll("input[name=platform]").forEach(r => { r.disabled = true; });
  update();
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
  worker.postMessage({ platform: platform(), game, master, portOffset, windowsRuntime, windowsFirstLaunch, linuxRelease, switchRelease: switchPlayer,
    compileLocally: platform() === "windows" && selection.release?.windowsLocal === true && $("runtime-mode").value === "local",
    sharedTools: site?.jp?.separateSite === true,
    separateSite: selection.release?.separateSite === true, switchCompanion: site?.switchCompanion === true,
    appId: identity.appId, appName: identity.appName });
});

function endBuild(message) {
  $("runtime-progress").hidden = true;
  worker.terminate();
  building = false;
  document.querySelectorAll("input[name=platform]").forEach(r => { r.disabled = false; });
  update();
  log(message);
}

function handleMessage({ data }) {
  if (data.type === "runtime-progress") {
    const {received, total} = data.value;
    const mib = bytes => (bytes / 1048576).toFixed(1);
    $("runtime-meter").max = total;
    $("runtime-meter").value = received;
    $("runtime-count").textContent = 'Windows runtime · ' + Math.floor(100 * received / total) + '% · ' + mib(received) + ' / ' + mib(total) + ' MiB';
    $("runtime-progress").hidden = false;
  }
  if (data.type === "log") {
    $("runtime-progress").hidden = true;
    log(data.value);
  }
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
    $("install-switch").hidden = !name.endsWith(".nro");
    if (name.endsWith(".nro")) {
      $("switch-install-type").textContent = site?.emulator
        ? "Start this test NRO in your emulator with access to localhost."
        : "Start the NRO in full-memory homebrew mode.";
      const folder = "sdmc:/switch/" + name.slice(0, -4) + "/";
      $("switch-nro-path").textContent = folder + name;
      $("switch-assets-path").textContent = folder + "revision/0/list.bin";
    }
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
