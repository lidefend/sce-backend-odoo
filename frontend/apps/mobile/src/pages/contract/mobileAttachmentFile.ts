type AttachmentFile = { name: string; mimetype: string; datas: string };
declare const wx: { env: { USER_DATA_PATH: string } };

const documentTypes = ['doc', 'xls', 'ppt', 'pdf', 'docx', 'xlsx', 'pptx'] as const;
const imageExtensions = new Map([
  ['image/jpeg', 'jpg'], ['image/png', 'png'], ['image/gif', 'gif'], ['image/webp', 'webp'],
]);

let previewPath = '';
let previewOwner: object | undefined;

export function attachmentFileActionLabel() {
  // #ifdef MP-WEIXIN
  return '预览';
  // #endif
  return '下载';
}

export function attachmentFileOpensNativeViewer() {
  // #ifdef MP-WEIXIN
  return true;
  // #endif
  return false;
}

export function clearAttachmentFilePreview() {
  // #ifdef MP-WEIXIN
  if (previewPath) uni.getFileSystemManager().unlink({ filePath: previewPath, fail: () => undefined });
  previewPath = '';
  previewOwner = undefined;
  // #endif
}

export async function deliverAttachmentFile(file: AttachmentFile, owns: () => boolean) {
  if (!owns()) return;
  // #ifdef H5
  const bytes = Uint8Array.from(atob(file.datas), char => char.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: file.mimetype }));
  const link = document.createElement('a');
  link.href = url;
  link.download = file.name;
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }
  // #endif
  // #ifdef MP-WEIXIN
  const suffix = file.name.split('.').pop()?.toLowerCase();
  const documentType = documentTypes.find(type => type === suffix);
  const imageExtension = imageExtensions.get(file.mimetype.toLowerCase());
  const extension = imageExtension || documentType;
  if (!extension) throw new Error('微信小程序暂不支持预览此文件，请在 Web 端下载。');
  clearAttachmentFilePreview();
  const owner = {};
  previewOwner = owner;
  const filePath = `${wx.env.USER_DATA_PATH}/sce-attachment-${Date.now()}-${Math.random().toString(36).slice(2)}.${extension}`;
  const filesystem = uni.getFileSystemManager();
  try {
    await new Promise<void>((resolve, reject) => filesystem.writeFile({
      filePath, data: file.datas, encoding: 'base64', success: () => resolve(), fail: reject,
    }));
    if (previewOwner !== owner || !owns()) {
      filesystem.unlink({ filePath, fail: () => undefined });
      return;
    }
    previewPath = filePath;
    await new Promise<void>((resolve, reject) => {
      if (imageExtension) uni.previewImage({ urls: [filePath], success: () => resolve(), fail: reject });
      else uni.openDocument({ filePath, fileType: documentType, showMenu: true, success: () => resolve(), fail: reject });
    });
  } catch {
    if (previewOwner === owner) clearAttachmentFilePreview();
    throw new Error('无法在微信小程序中打开附件，请在 Web 端下载。');
  }
  // #endif
}
