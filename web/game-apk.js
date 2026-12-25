// The Android game as players have it: the complete APK, or the two parts that Google Play installs (base.apk and
// config.arm64_v8a.apk), chosen together or inside one .apkm, .xapk or .apks file. The parts hold every file of the
// complete APK, packed the same way, except its manifest and its signature. With those two (originals/, made by
// originals/make.py) the complete APK comes out byte for byte, so every builder can check it and use it as usual.
const DATA = "assets/bin/Data/Managed/Metadata/global-metadata.dat", CODE = "lib/arm64-v8a/libil2cpp.so";
// The checksums (CRC-32) of those two files in 3.7.1.
const REGIONS = { global: { [DATA]: 0xd1b42bda, [CODE]: 0xc7cfb546 }, jp: { [DATA]: 0xc45e8b3b, [CODE]: 0xd49f0120 } };
const NO_GAME = "The game is not in this file. Choose the original 3.7.1 ARM64 APK.";
const ONE_PART = "This is only one part of the game. Choose both parts together (base.apk and the one with arm64_v8a in its name), "
  + "or the whole .apkm, .xapk or .apks file.";

async function original(region) {
  const response = await fetch(new URL(`originals/${region}.bin`, import.meta.url));
  if (!response.ok) throw new Error(`Cannot download originals/${region}.bin (${response.status}). Reload the page and try again.`);
  return response.arrayBuffer();
}

// The files in a ZIP, from the list at its end; none when there is no list.
async function zipFiles(zip) {
  const tail = new DataView(await zip.slice(Math.max(0, zip.size - 65557)).arrayBuffer());
  let end = tail.byteLength - 22;
  while (end >= 0 && tail.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) return [];
  const stop = zip.size - tail.byteLength + end;
  const list = new DataView(await zip.slice(Math.max(0, stop - tail.getUint32(end + 12, true)), stop).arrayBuffer());
  const files = [];
  for (let at = 0; at + 46 <= list.byteLength && list.getUint32(at, true) === 0x02014b50;) {
    const length = list.getUint16(at + 28, true);
    const next = at + 46 + length + list.getUint16(at + 30, true) + list.getUint16(at + 32, true);
    files.push({
      zip, name: new TextDecoder().decode(new Uint8Array(list.buffer, at + 46, Math.min(length, list.byteLength - at - 46))),
      record: list.buffer.slice(at, next), stored: list.getUint16(at + 10, true) === 0, crc: list.getUint32(at + 16, true),
      size: list.getUint32(at + 20, true), unpacked: list.getUint32(at + 24, true), offset: list.getUint32(at + 42, true)
    });
    at = next;
  }
  for (const [i, file] of files.entries()) {
    // A file's bytes end where the next file begins, unless its size is noted in between (flag 8): then read its header.
    file.start = files[i + 1]?.offset - file.size;
    if (file.start >= file.offset + 30 && !(new Uint8Array(file.record)[8] & 8)) continue;
    const head = new DataView(await zip.slice(file.offset, file.offset + 30).arrayBuffer());
    file.start = head.byteLength < 30 ? NaN : file.offset + 30 + head.getUint16(26, true) + head.getUint16(28, true);
  }
  return files;
}

// One file out of a ZIP. An uncompressed one is only referred to, not copied.
async function unzip({ zip, start, size, stored }) {
  const data = zip.slice(start, start + size);
  return stored ? data : new Response(data.stream().pipeThrough(new DecompressionStream("deflate-raw"))).blob();
}

// The complete APK, as a file that refers to the parts instead of copying them. missing is what the parts lack:
// the manifest as it stands in the APK, the signature, and the manifest's line in the list of files.
function completeApk(base, code, missing) {
  const head = new DataView(missing);
  const manifest = 30 + head.getUint16(26, true) + head.getUint16(28, true) + head.getUint32(18, true);
  const line = missing.byteLength - 46 - "AndroidManifest.xml".length;
  const files = base.filter((file) => file.name !== "AndroidManifest.xml");
  const libraries = files.findIndex((file) => file.name > "lib/");  // The folders are in alphabetical order.
  files.splice(libraries < 0 ? files.length : libraries, 0, ...code.filter((file) => file.name.startsWith("lib/arm64-v8a/")));
  const pieces = [missing.slice(0, manifest)], list = [missing.slice(line)];
  let at = manifest;
  for (const { zip, name, record, stored, size, offset, start } of files) {
    const length = 30 + new DataView(record).getUint16(28, true);
    // Uncompressed files start at a multiple of 4 bytes, libraries at one of 4096.
    const padding = stored ? -(at + length) & (name.endsWith(".so") ? 4095 : 3) : 0;
    let from = offset;
    if (start !== offset + length + padding) {  // Its header with the new padding; the list repeats the rest of it.
      const header = new Uint8Array(length + padding);
      header.set([0x50, 0x4b, 3, 4]);
      header.set(new Uint8Array(record, 6, 24), 4);
      header.set(new Uint8Array(record, 46, length - 30), 30);
      new DataView(header.buffer).setUint16(28, padding, true);
      pieces.push(header);
      from = start;
    }
    const last = pieces[pieces.length - 1];
    if (last.zip === zip && last.to === from) last.to = start + size;  // A few long pieces instead of thousands.
    else pieces.push({ zip, from, to: start + size });
    const moved = record.slice(0);
    new DataView(moved).setUint32(42, at, true);
    list.push(moved);
    at += length + padding + size;
  }
  pieces.push(missing.slice(manifest, line));
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, list.length, true);
  end.setUint16(10, list.length, true);
  end.setUint32(12, list.reduce((sum, item) => sum + item.byteLength, 0), true);
  end.setUint32(16, at + line - manifest, true);
  return new File([...pieces.map((piece) => piece.zip ? piece.zip.slice(piece.from, piece.to) : piece), ...list, end], "game.apk");
}

// The complete game APK from the chosen files, as {file}, or what to do instead, as {error}.
export async function gameApk(chosen, { regions = REGIONS, missing = original } = {}) {
  const apks = [];
  for (const file of chosen) {
    const files = await zipFiles(file);
    if (await file.slice(0, 2).text() !== "PK") return { error: NO_GAME };
    if (!files.length) return { error: `${file.name} is damaged. It was probably cut short while it was downloaded or copied. Get it again and choose the new copy.` };
    const inside = files.some(({ name }) => name === "AndroidManifest.xml") ? [] : files.filter(({ name }) => /\.apk$/i.test(name));
    if (!inside.length) apks.push({ file, files });
    for (const part of inside) {
      const apk = await unzip(part).then((data) => new File([data], part.name), () => null);
      if (apk?.size !== part.unpacked) {
        return { error: `${file.name} could not be unpacked. It may be damaged, or this device is short of free space. Get it again, or unpack it yourself and choose both .apk files at once.` };
      }
      apks.push({ file: apk, files: await zipFiles(apk) });
    }
  }
  const crc = (apk, name) => apk?.files.find((file) => file.name === name)?.crc;
  const base = apks.filter((apk) => crc(apk, DATA) !== undefined), code = apks.filter((apk) => crc(apk, CODE) !== undefined);
  const complete = base.find((apk) => code.includes(apk));
  if (complete) return { file: complete.file };
  if (!base.length && !code.length) return { error: NO_GAME };
  if (!base.length || !code.length) return { error: ONE_PART };
  const region = Object.keys(regions).find((r) => regions[r][DATA] === crc(base[0], DATA) && regions[r][CODE] === crc(code[0], CODE));
  if (!region) return { error: "These parts do not belong together, or they are not from the original version 3.7.1." };
  return { file: completeApk(base[0].files, code[0].files, await missing(region)) };
}
