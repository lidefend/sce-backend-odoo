import { readFileSync } from 'node:fs';

const schema = JSON.parse(readFileSync('docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json', 'utf8'));
const properties = schema.$defs.recordVersionPolicy.properties.receipt.properties.field_results.properties;
const constants = (entries: Record<string, { const?: unknown }>) => Object.fromEntries(
  Object.entries(entries).flatMap(([key, value]) => 'const' in value ? [[key, value.const]] : []),
);
export const fieldResultsPolicyFixture = { ...constants(properties), reasons: constants(properties.reasons.properties) };
