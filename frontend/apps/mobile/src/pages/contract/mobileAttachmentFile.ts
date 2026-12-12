import type { SelectedAttachmentFile } from './mobileAttachmentUpload';

type AttachmentFile = { name: string; mimetype: string; datas: string };
declare const wx: {
  env: { USER_DATA_PATH: string };
  chooseMessageFile(options: {
    count: number; type: 'all';
    success: (result: { tempFiles: Array<{ path: string; name: string; size: number }> }) => void;
    fail: (error: { errMsg?: string }) => void;
  }): void;
};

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

export function chooseAttachmentFile(types: string[]): Promise<SelectedAttachmentFile | null> {
  // #ifdef H5
  return new Promise((resolve) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = types.join(',');
    input.hidden = true;
    input.addEventListener('cancel', () => { input.remove(); resolve(null); }, { once: true });
    input.addEventListener('change', () => {
      const file = input.files?.[0];
      input.remove();
      resolve(file ? {
        name: file.name, size: file.size, mimetype: file.type,
        readBase64: () => new Promise<string>((done, fail) => {
          const reader = new FileReader();
          reader.onload = () => done(String(reader.result).split(',', 2)[1] || '');
          reader.onerror = reader.onabort = () => fail(new Error('读取文件内容失败，请重新选择。'));
          reader.readAsDataURL(file);
        }),
      } : null);
    }, { once: true });
    document.body.appendChild(input);
    try {
      input.click();
    } catch (error) {
      input.remove();
      throw error;
    }
  });
  // #endif
  // #ifdef MP-WEIXIN
  return new Promise((resolve, reject) => wx.chooseMessageFile({
    count: 1, type: 'all',
    success: (result) => {
      const file = result.tempFiles[0];
      const suffix = file?.name.split('.').pop()?.toLowerCase() || '';
      const mimetype = Object.prototype.hasOwnProperty.call(weixinFileTypes, suffix) ? weixinFileTypes[suffix] : 'application/octet-stream';
      resolve(file ? {
        name: file.name, size: file.size, mimetype,
        readBase64: () => new Promise<string>((done, fail) => uni.getFileSystemManager().readFile({
          filePath: file.path, encoding: 'base64',
          success: (reply) => done(typeof reply.data === 'string' ? reply.data : ''),
          fail: () => fail(new Error('读取文件内容失败，请重新选择。')),
        })),
      } : null);
    },
    fail: (error) => {
      if (error.errMsg?.includes('cancel')) resolve(null);
      else reject(new Error('无法打开微信文件选择器。'));
    },
  }));
  // #endif
  return Promise.resolve(null);
}

const weixinFileTypes: Record<string, string> = {
  jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', gif: 'image/gif', webp: 'image/webp',
  pdf: 'application/pdf', doc: 'application/msword', xls: 'application/vnd.ms-excel', ppt: 'application/vnd.ms-powerpoint',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  txt: 'text/plain', csv: 'text/csv', zip: 'application/zip', mp4: 'video/mp4', mp3: 'audio/mpeg',
};
