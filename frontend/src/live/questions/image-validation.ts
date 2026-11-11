const supported = ["image/png", "image/jpeg", "image/webp"];
export interface ImageInfo { mimeType: string; width: number; height: number }
const ascii = (bytes: Uint8Array, at: number, n: number) => String.fromCharCode(...bytes.slice(at, at + n));
export function inspectImage(bytes: Uint8Array, declaredType: string): ImageInfo {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let width = 0, height = 0, mimeType = "";
  const invalid = () => { throw new Error("图片损坏或格式无法识别，请选择静态PNG、JPEG或WebP。"); };
  if (bytes.length >= 24 && bytes[0] === 137 && ascii(bytes, 1, 7) === "PNG\r\n\u001a\n") {
    mimeType = "image/png";
    for (let at = 8; at + 12 <= bytes.length;) {
      const size = view.getUint32(at), type = ascii(bytes, at + 4, 4);
      if (at + size + 12 > bytes.length) invalid();
      if (type === "acTL") throw new Error("不支持动画PNG，请选择静态图片。");
      if (type === "IHDR" && size === 13) { width = view.getUint32(at + 8); height = view.getUint32(at + 12); }
      at += size + 12;
    }
  } else if (bytes.length >= 12 && ascii(bytes, 0, 4) === "RIFF" && ascii(bytes, 8, 4) === "WEBP") {
    mimeType = "image/webp";
    for (let at = 12; at + 8 <= bytes.length;) {
      const size = view.getUint32(at + 4, true), type = ascii(bytes, at, 4), start = at + 8;
      if (start + size > bytes.length) invalid();
      if (type === "ANIM" || type === "ANMF" || (type === "VP8X" && size >= 10 && (bytes[start]! & 2))) throw new Error("不支持动画WebP，请选择静态图片。");
      const uint24 = (n: number) => bytes[n]! | bytes[n + 1]! << 8 | bytes[n + 2]! << 16;
      if (type === "VP8X" && size >= 10) { width = uint24(start + 4) + 1; height = uint24(start + 7) + 1; }
      if (!width && type === "VP8 " && size >= 10 && ascii(bytes, start + 3, 3) === "\u009d\u0001*") { width = view.getUint16(start + 6, true) & 16383; height = view.getUint16(start + 8, true) & 16383; }
      if (!width && type === "VP8L" && size >= 5 && bytes[start] === 47) { const packed = view.getUint32(start + 1, true); width = (packed & 16383) + 1; height = ((packed >>> 14) & 16383) + 1; }
      at = start + size + (size % 2);
    }
  } else if (bytes.length >= 4 && bytes[0] === 255 && bytes[1] === 216) {
    mimeType = "image/jpeg";
    for (let at = 2; at + 4 <= bytes.length;) {
      if (bytes[at++] !== 255) invalid();
      while (bytes[at] === 255) at++;
      const marker = bytes[at++]!;
      if (marker === 217 || marker === 218) break;
      if (marker === 1 || (marker >= 208 && marker <= 215)) continue;
      const size = view.getUint16(at);
      if (size < 2 || at + size > bytes.length) invalid();
      if ([192, 193, 194, 195, 197, 198, 199, 201, 202, 203, 205, 206, 207].includes(marker) && size >= 7) { height = view.getUint16(at + 3); width = view.getUint16(at + 5); }
      at += size;
    }
  }
  if (!mimeType || mimeType !== declaredType || !width || !height) invalid();
  if (width * height > 25_000_000) throw new Error("图片不能超过2500万像素，请先缩小图片。");
  return { mimeType, width, height };
}
export async function validateImageFile(file: File): Promise<ImageInfo> {
  if (!supported.includes(file.type)) throw new Error("只支持静态PNG、JPEG、WebP图片。");
  if (!file.size) throw new Error("图片文件为空。");
  if (file.size > 5 * 1024 * 1024) throw new Error("单张图片不能超过5MiB。");
  if (!file.name || Array.from(file.name).length > 255) throw new Error("图片文件名须为1–255个字符。");
  const info = inspectImage(new Uint8Array(await file.arrayBuffer()), file.type);
  let bitmap: ImageBitmap;
  try { bitmap = await createImageBitmap(file); } catch { throw new Error("图片无法解码，请重新选择完整有效的图片。"); }
  try { if (bitmap.width * bitmap.height > 25_000_000) throw new Error("图片不能超过2500万像素。"); }
  finally { bitmap.close(); }
  return info;
}
