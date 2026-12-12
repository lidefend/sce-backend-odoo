import {
  createRecord,
  defaultRecord,
  listRecords,
  readRecord,
  unlinkRecord,
  writeRecord,
} from '../../api/data';

export interface CreateDefaultGetRequest {
  model: string;
  fields: string[];
  context: Record<string, unknown>;
}

export type TakeCreateDefaultsRead = (request: CreateDefaultGetRequest) => Promise<{ record?: Record<string, unknown> }> | undefined;

export const createContractFormRecord = createRecord;
export const defaultContractFormRecord = defaultRecord;
export const listContractFormRecords = listRecords;
export const readContractFormRecord = readRecord;
export const writeContractFormRecord = writeRecord;
export const unlinkContractFormRecord = unlinkRecord;
