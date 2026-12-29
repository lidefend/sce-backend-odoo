import {
  batchUpdateRecords,
  exportRecordsCsv,
  importRecords,
  listRecordsRaw,
  readRecord,
  saveSearchFavorite,
  unlinkRecord,
} from '../../api/data';

export const batchUpdateActionViewRecords = batchUpdateRecords;
export const exportActionViewRecords = exportRecordsCsv;
export const importActionViewRecords = importRecords;
export const listActionViewRecordsRaw = listRecordsRaw;
export const saveActionViewSearchFavorite = saveSearchFavorite;
export const unlinkActionViewRecord = unlinkRecord;

export async function readAnalysisRecordLabels(model: string, ids: number[], context: Record<string, unknown>) {
  const labels: Record<number, string> = {};
  if (!ids.length) return labels;
  if (!model) throw new Error('ANALYSIS_MODEL_MISSING');
  const { records } = await readRecord({ model, ids, fields: ['id', 'display_name'], context });
  const expected = new Set(ids);
  for (const row of records ?? []) {
    const id = Number(row.id);
    const name = typeof row.display_name === 'string' ? row.display_name.trim() : '';
    if (!expected.delete(id) || !name || name === String(id) || name === '#' + id || name === model + ',' + id) {
      throw new Error('ANALYSIS_RECORD_LABEL_INVALID');
    }
    labels[id] = name;
  }
  if (expected.size) throw new Error('ANALYSIS_RECORD_LABEL_MISSING');
  return labels;
}
