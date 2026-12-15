// Pin both originals independently of the kit. The desktop target depends on
// the guest ABI, even if the user renamed the APK or switched platforms.
export const desktopProfiles = {
  global: {
    label: "Global", kit: "windows", masterName: "20240404193219.bin.e",
    apk: { size: 263571029, hash: "9ded0797ee607b6892b531ba3a02f4c4510774f5fe098ccada78ccff881c9209" },
    master: { size: 7801104, hash: "60555788242de9a0580b0d86f6d109d67bd9cabd16d7bcda9b9a99745f270778" }
  },
  jp: {
    label: "Japanese", kit: "windows-jp", masterName: "20240405123139.bin.e",
    apk: { size: 254131762, hash: "25b6326c610290dd1f581fc3b41e60efb1126172aae45804d5345caa0b653609" },
    master: { size: 7584512, hash: "13730fb40bafaeace7a4eedb3dc9029200bac3ccdc334035bb6d2aebc2209b69" }
  }
};

export async function identifyInput(file, kind) {
  const label = kind === "apk" ? "3.7.1 ARM64 APK" : "master data";
  const matches = Object.entries(desktopProfiles).filter(([, p]) => file instanceof Blob && file.size === p[kind].size);
  if (!matches.length) throw new Error("Choose the original Global or Japanese " + label + ".");
  const bytes = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  const hash = Array.from(new Uint8Array(bytes), (value) => value.toString(16).padStart(2, "0")).join("");
  const region = matches.find(([, p]) => hash === p[kind].hash)?.[0];
  if (!region) throw new Error("The " + label + " differs from the original release. Choose an unmodified copy.");
  return region;
}

export function pairError(apk, master) {
  if (!apk || !master || apk === master) return "";
  const profile = desktopProfiles[apk];
  return profile.label + " APK detected. Choose " + profile.masterName + " for this APK.";
}

export async function verifyDesktopInputs(game, master, separateSite = false) {
  const dataRegion = await identifyInput(master, "master");
  const region = await identifyInput(game, "apk");
  const error = pairError(region, dataRegion);
  if (error) throw new Error(error);
  const profile = desktopProfiles[region];
  // Both project sites share an origin. Never accept an arbitrary URL from a manifest.
  const kit = region === "jp" && separateSite ? "../reincomp/windows-jp" : profile.kit;
  return { region, ...profile, kit };
}
