import { intentRequest } from './intents';
import type { FileDownloadRequest, FileDownloadResponse, FileUploadRequest, FileUploadResponse } from '@sc/schema';

export async function uploadFile(params: FileUploadRequest) {
  return intentRequest<FileUploadResponse>({
    intent: 'file.upload',
    params,
  });
}

export async function downloadFile(params: FileDownloadRequest) {
  return intentRequest<FileDownloadResponse>({
    intent: 'file.download',
    params,
  });
}

export async function fileToBase64(file: File): Promise<{ data: string; mimetype: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = typeof reader.result === 'string' ? reader.result : '';
      const base64 = result.includes(',') ? result.split(',')[1] : result;
      resolve({ data: base64, mimetype: file.type || 'application/octet-stream' });
    };
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

export async function downloadContractReport(
  snapshot: import('../app/contracts/v2/types').ContractV2Snapshot | undefined,
  actionId: string | undefined,
  ids: number[],
  ownsOperation: () => boolean,
) {
  const scene = snapshot?.sceneEnvelope;
  const target = scene?.nativeTarget;
  const rules = snapshot?.actionContract.actionRuleList.filter(row => row.actionId === actionId) ?? [];
  const [rule] = rules;
  const reportId = rule?.target?.report_action_id;
  const statuses = snapshot?.statusContract.buttonStatus.filter(row => row.backendIdentity === rule?.backendIdentity) ?? [];
  const view = snapshot?.pageInfo.viewType;
  const form = view === 'form';
  if (!scene?.identity.key || !target?.actionId || !target.model || snapshot?.pageInfo.model !== target.model
    || !view || rules.length !== 1 || rule.intent !== 'file.download' || !rule.backendIdentity
    || typeof reportId !== 'number' || !Number.isSafeInteger(reportId) || reportId <= 0
    || rule.allowed !== true || rule.enabled !== true || rule.disabled !== false || rule.entitlementEvaluated !== true
    || rule.authorizationAllowed !== true || rule.businessAvailable === false
    || statuses.length !== 1 || statuses[0].visible !== true || statuses[0].disabled !== false
    || !ids.length || ids.some(id => !Number.isSafeInteger(id) || id <= 0) || new Set(ids).size !== ids.length
    || (form ? rule.executionScope !== 'record' || ids.length !== 1 || ids[0] !== snapshot.dataContract.mainData.id
      : rule.executionScope !== 'recordset' || rule.selection !== 'multi')) {
    throw new Error('当前报表动作或记录范围无效，请刷新页面');
  }
  if (!ownsOperation()) return;
  const result = await downloadFile({
    scene_key: scene.identity.key, action_id: target.actionId, menu_id: target.menuId || undefined,
    model: target.model, report_action_id: reportId, view_type: view, res_ids: ids,
  });
  if (!ownsOperation()) return;
  if (result.type !== 'report' || result.report_action_id !== reportId || result.res_model !== target.model
    || !result.datas || result.url || result.res_ids?.length !== ids.length
    || result.res_ids.some((id, i) => id !== ids[i])) {
    throw new Error('报表返回的文件与当前请求不一致');
  }
  return result;
}
