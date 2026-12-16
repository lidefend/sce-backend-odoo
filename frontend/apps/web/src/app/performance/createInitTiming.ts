// Diagnostic-only marks for the explicitly armed create form sample.
type CreateInitPhase = 'jsonParsed' | 'decodeStart' | 'decodeEnd' | 'storeStart' | 'storeEnd'
  | 'fieldsStart' | 'fieldsEnd' | 'onchangeStart' | 'onchangeEnd' | 'vueUpdated';

type CreateInitTrace = {
  marks: Partial<Record<CreateInitPhase, number>>;
  traceId?: string;
};

export function markCreateInitTiming(phase: CreateInitPhase, traceId?: string): void {
  if (import.meta.env?.VITE_PERF06_CREATE_INIT_TRACE !== '1' || typeof window === 'undefined') return;
  const diagnostic = (window as Window & { __SC_PERF06_TRACE__?: CreateInitTrace }).__SC_PERF06_TRACE__;
  if (!diagnostic || diagnostic.marks[phase] !== undefined) return;
  diagnostic.marks[phase] = performance.now();
  if (traceId) diagnostic.traceId = traceId;
}
