import { verifyDesktopInputs } from "./desktop-inputs.js";
const log = (value) => self.postMessage({ type: "log", value });

self.onmessage = async ({ data }) => {
  try {
    log("Checking the original APK and master data…");
    const {region, label, kit: folder} = await verifyDesktopInputs(data.game, data.master, data.separateSite);
    const response = await fetch(new URL(`./${folder}/kit.json`, import.meta.url));
    if (!response.ok) throw new Error("This builder does not include the " + label + " Windows kit.");
    const kit = await response.json();
    if ((kit.region ?? "global") !== region) throw new Error("The Windows kit does not match this APK.");
    log("Building " + label + " 3.7.1 for Windows…");
    const { compileWindows } = await import(`./${folder}/compiler.mjs`);
    if (data.compileLocally && !kit.firstLaunchCompiler?.exeSHA256) throw Error("No local compiler for this edition.");
    const blob = await compileWindows({ apk: data.game, master: data.master, log, preparedRuntime: data.windowsRuntime,
      compileLocally: data.compileLocally === true, sharedTools: data.sharedTools === true,
      runtimeProgress: value => self.postMessage({ type: "runtime-progress", value }),
      firstLaunch: data.windowsFirstLaunch === true });
    if (!(blob instanceof Blob) || blob.size < 512) throw new Error("The compiler returned an incomplete Windows executable.");
    const header = new DataView(await blob.slice(0, 64).arrayBuffer());
    const position = header.getUint32(60, true);
    if (header.getUint16(0, true) !== 0x5a4d || position > blob.size - 26) throw new Error("Missing Windows executable header.");
    const pe = new DataView(await blob.slice(position, position + 26).arrayBuffer());
    if (pe.getUint32(0, true) !== 0x4550 || pe.getUint16(4, true) !== 0x8664 || pe.getUint16(24, true) !== 0x20b) {
      throw new Error("The compiler did not produce a Windows x64 executable.");
    }
    // The build is the launcher followed by the player package, which ends in a footer giving its lengths.
    // split is where the launcher ends: the page offers the two halves as two files, and the launcher reads
    // the package from the matching .pak beside it.
    const footer = new DataView(await blob.slice(blob.size - 28).arrayBuffer());
    const magic = new TextDecoder().decode(new Uint8Array(footer.buffer, 0, 16));
    const split = blob.size - 28 - footer.getUint32(16, true) - Number(footer.getBigUint64(20, true));
    if (magic !== "BUNKER.WINDOWS.1" || !Number.isSafeInteger(split) || split < 512) throw new Error("The compiler returned no player package.");
    // Launchers before reincomp 0.7.0 only read the package from inside the EXE, so their build stays one file.
    const stem = region === "jp" ? "NierReincarnationJP" : "NierReincarnation";
    const [major, minor] = String(kit.reincompVersion || "0.0.0").split(".").map(Number);
    if (!(major > 0 || minor >= 7)) {
      self.postMessage({ type: "done", value: { name: region === "jp" ? stem + ".exe" : "Nier Reincarnation.exe", blob } });
      return;
    }
    self.postMessage({ type: "done", value: { name: stem + ".exe", blob, split, dataName: stem + ".pak" } });
  } catch (error) {
    self.postMessage({ type: "error", value: error.message || String(error) });
  }
};
