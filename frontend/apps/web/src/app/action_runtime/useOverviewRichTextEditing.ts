import { computed, onScopeDispose, ref, watch } from 'vue';
import {
  buildOverviewRichTextPatchIdempotencyKey, fetchOverviewRichTextBlock, patchOverviewRichText,
} from '../../api/overviewRichTextPatch';
import { createContextRequestOwner, onContextEpochChange } from '../contextEpoch';
import {
  applyOverviewRichTextResult, beginOverviewRichTextSession, describeOverviewRichTextSuccess,
  isOverviewRichTextDirty, markOverviewRichTextError, markOverviewRichTextSaving, overviewRichTextLength,
  OVERVIEW_RICH_TEXT_SESSION_CONFLICT, OVERVIEW_RICH_TEXT_SESSION_SAVING, projectOverviewRichTextBlockData,
  readOverviewRichTextBlock, updateOverviewRichTextDraft, validateOverviewRichTextDraft, type OverviewRichTextSession,
} from '../presentation/overviewRichTextPatch';

const RELOAD_FAILED = '未能读取最新内容，请重新加载。';
const WRITE_ACCESS_ERRORS = new Set(['PERMISSION_DENIED', 'AUTH_REQUIRED', 'CAPABILITY_DISABLED', 'PROJECT_NOT_FOUND']);

function reasonCode(error: unknown): string {
  const candidate = error && typeof error === 'object' ? error as Record<string, unknown> : {};
  const code = candidate.reasonCode ?? candidate.reason_code ?? candidate.code;
  return typeof code === 'string' && code.trim() ? code.trim() : 'NETWORK_ERROR';
}

export function useOverviewRichTextEditing(options: {
  dataset: () => unknown;
  blockIdentity: () => string;
  patch?: typeof patchOverviewRichText;
  fetchBlock?: typeof fetchOverviewRichTextBlock;
}) {
  const incoming = computed(() => projectOverviewRichTextBlockData(options.dataset()));
  const view = ref(incoming.value);
  const session = ref<OverviewRichTextSession | null>(null);
  const savedMessage = ref('');
  const reloadRequired = ref(false);
  const reloading = ref(false);
  const reloadError = ref('');
  const reviewBaseline = ref(false);
  const writeBlocked = ref(false);
  const canEdit = computed(() => view.value.canEdit && !writeBlocked.value);
  const phase = computed(() => session.value ? 'editing' : savedMessage.value ? 'saved' : 'idle');
  const owner = createContextRequestOwner(() => ({
    block: options.blockIdentity(),
    project: view.value.projectId,
  }));

  function resetEditor() {
    owner.invalidate();
    session.value = null;
    savedMessage.value = '';
    reloadRequired.value = false;
    reloadError.value = '';
    reloading.value = false;
    reviewBaseline.value = false;
  }

  const stopContextListener = onContextEpochChange(() => {
    resetEditor();
    writeBlocked.value = false;
    view.value = projectOverviewRichTextBlockData(null);
  });
  onScopeDispose(() => {
    owner.dispose();
    stopContextListener();
  });

  watch([options.blockIdentity, incoming], ([identity, next], [previousIdentity, previous]) => {
    if (identity !== previousIdentity || next.projectId !== previous.projectId || !next.validBaseline) {
      resetEditor();
      writeBlocked.value = false;
      view.value = next;
      return;
    }
    if (next.digest === previous.digest && next.content === previous.content && next.canEdit === previous.canEdit
      && next.patchIntent === previous.patchIntent && next.maxLength === previous.maxLength) {
      if (next.canEdit) writeBlocked.value = false;
      return;
    }
    view.value = next;
    writeBlocked.value = false;
    if (reloading.value && next.digest !== previous.digest) {
      owner.invalidate('read');
      reloading.value = false;
      reloadRequired.value = false;
      reloadError.value = '';
    }
    if (!next.canEdit) {
      resetEditor();
      return;
    }
    if (session.value && session.value.expectedDigest !== next.digest) {
      owner.invalidate();
      reloading.value = false;
      session.value = markOverviewRichTextError(session.value, 'BASELINE_MISMATCH');
    }
  }, { flush: 'sync' });

  const saving = computed(() => session.value?.state === OVERVIEW_RICH_TEXT_SESSION_SAVING);
  const conflicting = computed(() => session.value?.state === OVERVIEW_RICH_TEXT_SESSION_CONFLICT);
  const draft = computed({
    get: () => session.value?.draft || '',
    set: (value: string) => {
      if (session.value && !saving.value && !reloading.value) {
        session.value = updateOverviewRichTextDraft(session.value, value);
      }
    },
  });
  const characterCount = computed(() => overviewRichTextLength(draft.value));
  const canSubmit = computed(() => Boolean(
    session.value && !saving.value && !conflicting.value && !reloading.value && canEdit.value
    && session.value.expectedDigest === view.value.digest && isOverviewRichTextDirty(session.value)
    && validateOverviewRichTextDraft(draft.value, view.value.maxLength).ok
  ));

  function beginEdit() {
    if (!canEdit.value || phase.value !== 'idle') return;
    resetEditor();
    session.value = beginOverviewRichTextSession(view.value);
  }

  async function submitDraft() {
    const current = session.value;
    const patchIntent = view.value.patchIntent;
    if (!current || !canSubmit.value || !patchIntent) return;
    const key = current.idempotencyKey || buildOverviewRichTextPatchIdempotencyKey(current.projectId);
    const submitted = markOverviewRichTextSaving(current, key);
    session.value = submitted;
    const ticket = owner.begin('save');
    try {
      const result = await (options.patch ?? patchOverviewRichText)({
        projectId: submitted.projectId, patchIntent,
        expectedOverviewDigest: submitted.expectedDigest, newOverviewHtml: submitted.draft, idempotencyKey: key,
      });
      if (!owner.isCurrent(ticket)) return;
      const settled = applyOverviewRichTextResult(result, submitted);
      if (!settled) {
        const code = result?.success === false && result.reason_code ? result.reason_code : 'INVALID_PATCH_RESULT';
        if (WRITE_ACCESS_ERRORS.has(code)) writeBlocked.value = true;
        session.value = markOverviewRichTextError(submitted, code);
        return;
      }
      savedMessage.value = describeOverviewRichTextSuccess(result);
      session.value = null;
      reviewBaseline.value = false;
      if (settled.kind === 'saved') {
        view.value = { ...view.value, content: settled.content, digest: settled.digest };
        return;
      }
      reloadRequired.value = true;
      await reloadBaseline();
    } catch (error) {
      if (!owner.isCurrent(ticket)) return;
      const code = reasonCode(error);
      if (WRITE_ACCESS_ERRORS.has(code)) writeBlocked.value = true;
      session.value = markOverviewRichTextError(submitted, code);
    }
  }

  async function reloadBaseline() {
    const current = conflicting.value ? session.value : null;
    if (reloading.value || (!current && !reloadRequired.value) || !view.value.projectId) return;
    const projectId = current?.projectId ?? view.value.projectId;
    const ticket = owner.begin('read');
    reloading.value = true;
    reloadError.value = '';
    try {
      const fresh = current && view.value.validBaseline && view.value.digest !== current.expectedDigest
        ? view.value
        : readOverviewRichTextBlock(await (options.fetchBlock ?? fetchOverviewRichTextBlock)(projectId), projectId);
      if (!owner.isCurrent(ticket)) return;
      if (!fresh) throw new Error(RELOAD_FAILED);
      view.value = fresh;
      reloadRequired.value = false;
      if (!current) return;
      if (!fresh.canEdit) {
        resetEditor();
        return;
      }
      session.value = updateOverviewRichTextDraft(beginOverviewRichTextSession(fresh), current.draft);
      reviewBaseline.value = true;
    } catch {
      if (owner.isCurrent(ticket)) reloadError.value = RELOAD_FAILED;
    } finally {
      if (owner.isCurrent(ticket)) reloading.value = false;
    }
  }

  return {
    view, canEdit, session, draft, characterCount, phase, savedMessage, reloadRequired, reloadError,
    reloading, saving, conflicting, reviewBaseline, canSubmit, beginEdit, resetEditor,
    submitDraft, reloadBaseline,
  };
}
