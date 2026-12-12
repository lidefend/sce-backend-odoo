import { exportActionViewRecords } from './actionViewDataRuntime';

type ColumnOption = {
  name: string;
  label?: string;
  defaultVisible?: boolean;
  valueField?: string;
  exportField?: string;
};

type ExportField = { field: string; label: string };

function visibleExportFields(
  columns: string[],
  options: ColumnOption[],
  visibility: Record<string, boolean>,
  labels: Record<string, string>,
): ExportField[] {
  const optionByName = new Map(options.map((option) => [option.name, option]));
  const seenFields = new Set<string>();
  return columns.reduce<ExportField[]>((rows, key) => {
    const option = optionByName.get(key);
    const field = String(option?.exportField || option?.valueField || key).trim();
    const visible = typeof visibility[key] === 'boolean'
      ? visibility[key]
      : option?.defaultVisible !== false;
    if (!visible || !field || field === 'id' || field.includes('@@') || seenFields.has(field)) return rows;
    seenFields.add(field);
    rows.push({ field, label: String(option?.label || labels[key] || labels[field] || field).trim() || field });
    return rows;
  }, []);
}

export function downloadBase64(filename: string, mimeType: string, contentB64: string): void {
  if (!contentB64) return;
  const binary = atob(contentB64);
  const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: mimeType || 'text/csv' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename || 'export.csv';
  link.click();
  URL.revokeObjectURL(url);
}

export async function executeActionViewSelectionExport(options: {
  model: string;
  ids: number[];
  columns: string[];
  columnOptions: ColumnOption[];
  visibility: Record<string, boolean>;
  columnLabels: Record<string, string>;
  context: Record<string, unknown>;
  setBusy: (busy: boolean) => void;
  ownsOperation: () => boolean;
  onSuccess: (count: number) => void;
  onFailure: (error: unknown) => void;
}): Promise<void> {
  if (!options.ownsOperation() || !options.ids.length) return;
  options.setBusy(true);
  try {
    const exportFields = visibleExportFields(
      options.columns,
      options.columnOptions,
      options.visibility,
      options.columnLabels,
    );
    const fields = exportFields.map((item) => item.field);
    if (!fields.length) throw new Error('当前选择没有可导出的字段');
    const result = await exportActionViewRecords({
      model: options.model,
      ids: options.ids,
      fields,
      columnLabels: Object.fromEntries(exportFields.map((item) => [item.field, item.label])),
      context: options.context,
    });
    if (!options.ownsOperation()) return;
    downloadBase64(result.file_name, result.mime_type, result.content_b64);
    options.onSuccess(Number(result.count || 0));
  } catch (error) {
    options.onFailure(error);
  } finally {
    options.setBusy(false);
  }
}
