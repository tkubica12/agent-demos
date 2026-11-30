export const IMAGE_EXTENSIONS: Record<string, string> = {
  "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp",
};
const PREVIEW_BYTES = 20 * 1024 * 1024;

export const isImageType = (contentType: string) => Object.hasOwn(IMAGE_EXTENSIONS, contentType);

export function formatBytes(bytes: number) {
  const megabytes = bytes / (1024 * 1024);
  return megabytes >= 1 ? `${Number(megabytes.toFixed(1))} MB` : `${Math.max(1, Math.ceil(bytes / 1024))} KB`;
}

export function oversizeMessage(file: { name: string; size: number }, limit?: number) {
  return limit !== undefined && file.size > limit
    ? `${file.name} is too large. Files must be ${formatBytes(limit)} or smaller.` : null;
}

export function previewableImage(file: { contentType: string; size: number }) {
  return isImageType(file.contentType) && file.size <= PREVIEW_BYTES;
}

const pad = (value: number) => String(value).padStart(2, "0");

/** Clipboard images arrive as "image.png"; give them a stable, descriptive attachment name. */
export function clipboardFiles(files: File[], at = new Date()) {
  const stamp = `${at.getFullYear()}${pad(at.getMonth() + 1)}${pad(at.getDate())}-`
    + `${pad(at.getHours())}${pad(at.getMinutes())}${pad(at.getSeconds())}`;
  const generic = files.filter((file) => isImageType(file.type) && /^(image\.[a-z]+)?$/i.test(file.name));
  return files.map((file) => {
    const index = generic.indexOf(file);
    if (index < 0) return file;
    const suffix = generic.length > 1 ? `-${index + 1}` : "";
    return new File([file], `pasted-image-${stamp}${suffix}.${IMAGE_EXTENSIONS[file.type]}`,
      { type: file.type, lastModified: file.lastModified });
  });
}
