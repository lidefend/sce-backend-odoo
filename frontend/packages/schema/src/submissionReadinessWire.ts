function record(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

export function readSubmissionReadinessNotice(contract: unknown) {
  const notice = record(record(record(contract).noticeContract).submissionReadiness);
  const status = text(notice.status);
  if (notice.visible !== true || !status) return null;
  const declaredState = notice.state;
  const state: 'info' | 'success' | 'empty' | 'error' | 'loading' =
    declaredState === 'success' || declaredState === 'empty' || declaredState === 'error' || declaredState === 'loading'
      ? declaredState : 'info';
  return {
    status,
    state,
    statusLabel: text(notice.statusLabel),
    message: text(notice.message),
    nextStep: text(notice.nextStep),
  };
}
