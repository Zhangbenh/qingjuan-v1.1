import { inspectImage } from "../questions/image-validation";
export const MAX_RECOGNITION_IMAGE_BYTES = 10 * 1024 * 1024;
export const MAX_RECOGNITION_TOTAL_BYTES = 50 * 1024 * 1024;
export function validateRecognitionSelection(files: File[]): string {
  if (!files.length || files.length > 10) return "每次请选择1—10张题目图片。";
  if (files.some((f) => !f.size || f.size > MAX_RECOGNITION_IMAGE_BYTES)) return "每张图片须非空且不超过10 MiB。";
  if (files.reduce((sum, f) => sum + f.size, 0) > MAX_RECOGNITION_TOTAL_BYTES) return "本次题图总量不能超过50 MiB。";
  if (files.some((f) => !["image/png", "image/jpeg", "image/webp"].includes(f.type))) return "只支持静态PNG、JPEG、WebP图片。";
  return "";
}
export async function validateRecognitionImages(files: File[]) {
  const error = validateRecognitionSelection(files); if (error) throw new Error(error);
  for (const file of files) inspectImage(new Uint8Array(await file.arrayBuffer()), file.type);
}
