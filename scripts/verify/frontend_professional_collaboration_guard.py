#!/usr/bin/env python3
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]

def validate(read_text=lambda path: (ROOT / path).read_text(encoding="utf-8")) -> list[str]:
    failures: list[str] = []
    panel = read_text("frontend/apps/web/src/pages/contractForm/NativeCollaborationPanel.vue")
    timeline = read_text("frontend/apps/web/src/pages/contractForm/ProfessionalCollaborationTimeline.vue")
    composer = read_text("frontend/apps/web/src/pages/contractForm/ProfessionalCollaborationComposer.vue")
    attachments = read_text("frontend/apps/web/src/pages/contractForm/ProfessionalAttachmentManager.vue")
    followers = read_text("frontend/apps/web/src/pages/contractForm/ProfessionalFollowerManager.vue")
    model = read_text("frontend/apps/web/src/pages/contractForm/professionalCollaborationModel.ts")
    attachment_runtime = read_text("frontend/apps/web/src/pages/contractForm/useNativeAttachmentRuntime.ts")
    attachment_delete = read_text("frontend/apps/web/src/pages/contractForm/nativeAttachmentDelete.ts")
    chatter_runtime = read_text("frontend/apps/web/src/pages/contractForm/useNativeChatterRuntime.ts")
    collaboration_contract = read_text("frontend/apps/web/src/pages/contractForm/collaborationContract.ts")
    collaboration_realtime = read_text("frontend/apps/web/src/pages/contractForm/collaborationRealtime.ts")
    backend_chatter_sources = [
        read_text("addons/smart_core/app_config_engine/services/view_Parser/parsers Tree Form.py"),
        read_text("addons/smart_core/handlers/load_contract.py"),
        read_text("addons/smart_core/handlers/ui_contract_v2_adapters.py"),
    ]
    backend_user_search_sources = [
        read_text("addons/smart_core/app_config_engine/services/view_Parser/parsers Tree Form.py"),
        read_text("addons/smart_core/core/unified_page_contract_v2_assembler.py"),
        read_text("addons/smart_core/handlers/load_contract.py"),
        read_text("addons/smart_core/handlers/ui_contract_v2.py"),
    ]
    contract_page = read_text("frontend/apps/web/src/pages/ContractFormPage.vue")
    driver_host = read_text("frontend/apps/web/src/pages/contractForm/ContractFormDriverHost.vue")
    canonical_surface = read_text("frontend/apps/web/src/pages/contractForm/CanonicalNativeFormSurface.vue")
    for marker in ('data-professional-collaboration-component="timeline"', "data-collaboration-entry-type", "update-activity", "open-attachment"):
        if marker not in timeline: failures.append(f"collaboration timeline missing {marker}")
    if "<ProfessionalCollaborationTimeline" not in panel or "visibleCollaborationTimeline" not in panel:
        failures.append("native collaboration panel bypasses shared timeline")
    if (
        "data-professional-collaboration-views" not in panel
        or "collaborationTimelineScopeViews" not in panel
        or "<ScTabs" not in panel
        or 'v-if="scopeViews.length && !unavailableMessage"' not in panel
    ):
        failures.append("collaboration views do not consume the declared timeline scopes")
    if (
        ':data-collaboration-scope="item.value"' not in panel
        or ':data-collaboration-scope-count="scopeCount(item.value)"' not in panel
        or "@update:model-value=\"selectScope\"" not in panel
    ):
        failures.append("collaboration scope selection bypasses declared view identity or counts")
    if "<ProfessionalCollaborationComposer" not in panel or 'data-professional-collaboration-component="composer"' not in composer:
        failures.append("native collaboration panel bypasses shared composer")
    if "<ProfessionalAttachmentManager" not in panel or 'data-professional-collaboration-component="attachments"' not in attachments:
        failures.append("native collaboration panel bypasses shared attachment manager")
    if "<ScButton" not in attachments:
        failures.append("attachment settlement bypasses the governed button primitive")
    if "<ScButton" not in panel:
        failures.append("collaboration entry actions bypass the governed button primitive")
    for primitive in ("<ScButton", "<ScInput", "<ScTextarea", "<ScSelect"):
        if primitive not in composer:
            failures.append(f"collaboration composer bypasses governed primitive {primitive}")
    if "<textarea" in composer:
        failures.append("collaboration composer retains a raw textarea bypass")
    if "<ScFileField" not in attachments or 'type="file"' in attachments:
        failures.append("attachment input bypasses the governed file primitive")
    if "<ScButton" not in timeline or ':loading="timelineLoading"' not in timeline:
        failures.append("collaboration timeline does not expose governed loading actions")
    for marker in ('data-professional-collaboration-component="panel"', "data-collaboration-section-heading", ":data-follower-readiness"):
        if marker not in panel: failures.append(f"collaboration panel missing {marker}")
    if 'class="block native-chatter-block"' in panel:
        failures.append("collaboration panel retains the obsolete nested card container")
    if 'style="margin-top:' in timeline:
        failures.append("collaboration timeline retains inline layout ownership")
    if "<ProfessionalFollowerManager" not in panel or 'data-professional-collaboration-component="followers"' not in followers:
        failures.append("native collaboration panel bypasses shared follower manager")
    if "<ScButton" not in followers or "<ScList" not in followers or "<ScInlineState" not in followers:
        failures.append("follower settlement bypasses governed primitives")
    if "follower: input.hasFollowerAuthority ? 'ready' : 'fail_closed'" not in model:
        failures.append("follower readiness must consume explicit authority and fail closed")
    if "contract.actions.follow.enabled === true && response.can_follow === true" not in chatter_runtime or "contract.actions.unfollow.enabled === true && response.can_unfollow === true" not in chatter_runtime:
        failures.append("follower presentation must intersect contract and record authority")
    if "contract?.actions.follow.enabled === true && canFollow.value === true" not in chatter_runtime or "contract?.actions.unfollow.enabled === true && canUnfollow.value === true" not in chatter_runtime:
        failures.append("follower update handler must independently enforce contract and record authority")
    if "@update=\"$emit('update-follower', $event)\"" not in panel:
        failures.append("professional collaboration panel must settle follower updates")
    if "canDownloadCollaborationAttachment(entry)" not in timeline:
        failures.append("collaboration attachment download bypasses the shared authority resolver")
    if "canOpenMessageAttachment(entry, attachment.id)" not in timeline or "messageInfo(entry).attachments" not in timeline:
        failures.append("message attachments must render only through the declared download authority")
    if "entry.attachment?.can_download !== false" in timeline:
        failures.append("collaboration attachment download retains fail-open authority")
    if "attachment?.can_download === true" not in model or "attachment.download_intent === 'file.download'" not in model:
        failures.append("collaboration attachment download authority does not require the exact backend intent")
    if "att.can_download !== true" not in attachment_runtime or "att.download_intent !== 'file.download'" not in attachment_runtime:
        failures.append("attachment open handler must independently reject missing or denied authority")
    if "canDeleteCollaborationAttachment(entry)" not in timeline or "delete-attachment" not in timeline:
        failures.append("attachment deletion presentation must consume explicit backend authority")
    if "entry.attachment?.can_delete === true" not in model or "entry.attachment.delete_intent === 'chatter.attachment.delete'" not in model:
        failures.append("attachment deletion authority must require the exact backend intent")
    if (
        "!canDeleteCollaborationAttachment(entry)" not in attachment_runtime
        or "!params.canDelete(attachmentId)" not in attachment_runtime
        or "await execute(ownsDelete, () => params.canDelete(attachmentId))" not in attachment_runtime
        or "const write = options.write ?? deleteChatterAttachment" not in attachment_delete
        or "if (!ownsWrite() || !operation.current() || !canDispatch() || (version && !previous)) return null;" not in attachment_delete
    ):
        failures.append("attachment delete handler must independently reject missing or denied authority")
    attachment_confirmation = re.search(
        r"await deleteNativeAttachment\(entry, \(owner\) => intentConfirmationRef\.value\?\.confirm\(\{[\s\S]*?\}, owner\)",
        contract_page,
    )
    if not attachment_confirmation or not re.search(
        r"if \(!await requestConfirmation\(request\) \|\| !ownsDelete\(\)\) return;\s+} finally \{[^}]*}\s+const result = await execute\(",
        attachment_runtime,
    ):
        failures.append("attachment deletion must settle through the professional confirmation component")
    upload_authority = (
        r"function validateUpload\(file: File\) \{\s+if \(!params\.canUpload\(\)\)",
        r"async function onAttachmentSelected\([\s\S]*?\|\| !params\.canUpload\(\)\) return;",
        r"await fileToBase64\(file\);\s+if \(!ownsUpload\(\) \|\| !validateUpload\(file\)\) return;\s+const uploaded = await params\.uploadAttachment",
        r"await fileToBase64\(item\.file\);\s+if \(!ownsUpload\(\)\) return false;\s+if \(!stillQueued\(\)\) continue;\s+if \(!validateUpload\(item\.file\)\) \{[^}]*}\s+const uploaded = await params\.uploadAttachment",
    )
    if any(not re.search(pattern, attachment_runtime) for pattern in upload_authority):
        failures.append("attachment upload handlers must independently reject missing or denied authority")
    if "(upload as Record<string, unknown>).intent === 'file.upload'" not in read_text("frontend/apps/web/src/pages/contractForm/collaborationContract.ts"):
        failures.append("attachment upload authority must require the exact backend intent")
    if ':enabled="attachmentUploadEnabled"' not in panel:
        failures.append("attachment upload presentation must consume explicit upload authority")
    if "canUpdateCollaborationActivity(entry, action)" not in chatter_runtime:
        failures.append("activity update handler must independently enforce explicit backend authority")
    if "canReplyCollaborationMessage(entry)" not in timeline:
        failures.append("message reply presentation must consume explicit backend authority")
    # The collaboration panel mode is a contract declaration, never a form render
    # mode: the host must forward the declared panel props and must not re-derive
    # the panel's readonly state from `renderMode` (see the blocked-surface ruling
    # in docs/ops/iterations/frontend_business_entry_acceptance_gap_closure_20261007.md).
    if ':readonly="renderModel.identity.mode' in driver_host:
        failures.append("task Floorplan collaboration must consume the declared panel mode instead of overriding it with the form render mode")
    if "v-bind=\"collaborationPanelProps\"" not in canonical_surface:
        failures.append("canonical native surface must forward the declared collaboration panel props")
    if ':readonly="renderMode === \'readonly\'"' in canonical_surface:
        failures.append("canonical native surface must not derive the collaboration panel mode from the form render mode")
    if "entry.message?.can_reply !== true" not in chatter_runtime or "entry.message.reply_intent !== 'chatter.post'" not in chatter_runtime or "parent_id: replyTarget.value?.id" not in chatter_runtime or "exactReplyAuthorized" not in chatter_runtime:
        failures.append("message reply handler must enforce exact backend authority and preserve the parent relation")
    if "entry.message?.can_reply === true" not in model or "entry.message.reply_intent === 'chatter.post'" not in model:
        failures.append("message reply authority must require the exact backend intent")
    if "@reply=\"$emit('reply', $event)\"" not in panel:
        failures.append("professional collaboration panel must settle the reply action")
    if "canDeleteCollaborationMessage(entry)" not in timeline or "delete-message" not in timeline:
        failures.append("message deletion presentation must consume explicit backend authority")
    if "entry.message?.can_delete === true" not in model or "entry.message.delete_intent === 'chatter.message.delete'" not in model:
        failures.append("message deletion authority must require the exact backend intent")
    if "!canDeleteCollaborationMessage(entry)" not in chatter_runtime or "deleteChatterMessage" not in chatter_runtime:
        failures.append("message delete handler must independently reject missing or denied authority")
    message_confirmation = re.search(
        r"await deleteNativeMessage\(entry, \(owner\) => intentConfirmationRef\.value\?\.confirm\(\{[\s\S]*?\}, owner\)",
        contract_page,
    )
    if not message_confirmation or not re.search(
        r"await confirmMutation\(requestConfirmation, request\);\s+if \(!confirmed \|\| !requests\.isCurrent\(request\)\) return;\s+await deleteChatterMessage",
        chatter_runtime,
    ):
        failures.append("message deletion must settle through the professional confirmation component")
    if "canExecuteCollaborationCreateAction(action, 'activity')" not in chatter_runtime or "if (!exactReplyAuthorized && !canExecuteCollaborationCreateAction(action, activeMode.value)) return;" not in chatter_runtime or "canExecuteCollaborationCreateAction(action, mode)" not in chatter_runtime:
        failures.append("collaboration create handlers must independently enforce the active contract action when opening and executing")
    if "action.payload?.execute_intent === expectedIntent" not in model or "'chatter.activity.schedule'" not in model or "'chatter.post'" not in model:
        failures.append("collaboration create authority must require the exact backend execute intent")
    if "payload.execute_intent === expectedExecuteIntent" not in collaboration_contract:
        failures.append("collaboration create presentation must fail closed without the exact backend execute intent")
    if "intent === 'collaboration.users.search' ? intent : null" not in collaboration_contract:
        failures.append("collaboration user search presentation must require the exact backend intent")
    if "params.userSearchIntent()" not in chatter_runtime or "intent !== 'collaboration.users.search'" not in chatter_runtime:
        failures.append("collaboration user search handler must independently fail closed without exact authority")
    # The declaration layer owns the page size: the backend handler resolves
    # `limit or 20` and caps it at 50 (addons/smart_core/handlers/collaboration_users.py).
    # The API boundary must therefore carry the fail-closed exact intent and must
    # not inject a frontend fallback the contract does not declare; the runtime
    # contract hard lock forbids frontend-invented product parameters.
    if "searchCollaborationUsers({ intent, query" not in chatter_runtime:
        failures.append("collaboration user search must carry the resolved exact intent into the API boundary")
    if "searchCollaborationUsers({ intent, query, limit: 20 })" in chatter_runtime:
        failures.append("collaboration user search must not inject a frontend fallback page size owned by the declaration layer")
    if (
        "if (id > 0 && selected.has(id)) merged.set(id, item);" not in model
        or "incoming.forEach((item) => {" not in model
    ):
        failures.append("collaboration user search candidates must retain selected users and replace stale unselected results")
    if (
        "userOptions.value = mergeCollaborationUserOptions(\n"
        "        userOptions.value,\n"
        "        items,\n"
        "        selectedMentionUserIds.value,\n"
        "      );"
    ) not in chatter_runtime:
        failures.append("collaboration user search runtime must consume the query-scoped candidate merge")
    if "const merged = new Map<number, CollaborationUserOption>();" in chatter_runtime:
        failures.append("collaboration user search runtime must not merge every stale candidate ahead of current search results")
    for declaration in ("intent: contract.intent", "limit: contract.pageSize", "include_audit: contract.includeAudit"):
        if declaration not in chatter_runtime:
            failures.append(f"collaboration timeline request must consume {declaration}")
    if "scope," not in chatter_runtime or "requestedScope || activeTimelineScope.value || contract.defaultScope" not in chatter_runtime:
        failures.append("collaboration timeline request must consume one declared scope with the declared default")
    if (
        "response.scope !== scope" not in chatter_runtime
        or "response.counts_scope !== 'scope'" not in chatter_runtime
        or "state.total = response.counts.total" not in chatter_runtime
    ):
        failures.append("collaboration timeline must validate and retain the authoritative scope response")
    if "include_audit: true" in chatter_runtime:
        failures.append("collaboration timeline must not hard-code include_audit")
    if ':data-user-search-readiness="userSearchEnabled ? \'ready\' : \'fail_closed\'"' not in panel or ':user-search-enabled="userSearchEnabled"' not in panel:
        failures.append("collaboration user search presentation must expose fail-closed readiness")
    if 'v-if="notificationRecipientsEnabled && userSearchEnabled"' not in composer:
        failures.append("collaboration user selectors must stay hidden without backend authority")
    if (
        'v-if="notificationRecipientsEnabled && selectedMentionUsers.length"' not in composer
        or 'v-if="notificationRecipientsEnabled && collaborationUserChoices.length"' not in composer
    ):
        failures.append("note mode must not retain selected or candidate notification recipients")
    if (
        "resolveNativeCollaborationEventsContract" not in contract_page
        or "eventsContract: () => resolveNativeCollaborationEventsContract" not in contract_page
    ):
        failures.append("ContractFormPage must consume the declared collaboration event runtime")
    if "active: () => isComponentActive.value && isFormPageRouteOwner(route.name)" not in contract_page:
        failures.append("collaboration polling must pause outside the active form route")
    if (
        "pollCollaborationEvents({" not in chatter_runtime
        or "last_event_id: requestedCursor" not in chatter_runtime
        or "contract.intervalMs" not in chatter_runtime
    ):
        failures.append("collaboration polling must consume the declared intent, cursor and interval")
    if (
        "document.addEventListener('visibilitychange'" not in chatter_runtime
        or "document.removeEventListener('visibilitychange'" not in chatter_runtime
        or "document.visibilityState === 'hidden'" not in chatter_runtime
    ):
        failures.append("collaboration polling must pause while the page is hidden")
    if "contract?.pauseWhenHidden !== false" not in chatter_runtime:
        failures.append("collaboration polling must honor the declared hidden-page policy")
    if (
        "decodeCollaborationPollResponse" not in chatter_runtime
        or "collaborationPollRefreshesTimeline" not in chatter_runtime
    ):
        failures.append("collaboration polling must decode and match only declared record signals")
    if "eventPollCursor = response.cursor" not in chatter_runtime:
        failures.append("collaboration polling must advance only from the authoritative response cursor")
    if "setTimeout(..., 15000)" in chatter_runtime or "intervalMs: 15000" in chatter_runtime:
        failures.append("collaboration polling must not hard-code a frontend interval")
    if (
        "raw.intent !== 'chatter.events.poll'" not in collaboration_realtime
        or "raw.signal_kind !== 'timeline_refresh'" not in collaboration_realtime
        or "signal.resId === params.recordId" not in collaboration_realtime
    ):
        failures.append("collaboration event runtime must fail closed on exact intent and record identity")
    if "collaborationActionAllowsNotificationRecipients" not in model or "allows_notification_recipients === true" not in model:
        failures.append("notification recipients must require an explicit message capability declaration")
    if "collaborationActionDeclaresField" not in model or "fields.some" not in model:
        failures.append("collaboration fields must be consumed from the declared action payload")
    assignee_control = '<label v-if="activityAssigneeEnabled && userSearchEnabled" class="native-chatter-field">\n        <span>{{ activityAssigneeLabel }}</span>'
    summary_control = '<label class="native-chatter-field">\n        <span>{{ activitySummaryLabel }}</span>'
    if assignee_control not in composer or summary_control not in composer:
        failures.append("user search authority must hide only the activity assignee selector, never the activity summary")
    for source in backend_user_search_sources:
        if "collaboration.users.search" not in source or "user_search_intent" not in source:
            failures.append("backend collaboration projections must supply exact user search authority")
    for source in backend_chatter_sources:
        if source.count("'execute_intent': 'chatter.post'") + source.count('"execute_intent": "chatter.post"') < 2:
            failures.append("backend collaboration projections must supply exact chatter.post authority for message and note")
        if "chatter.activity.schedule" not in source:
            failures.append("backend collaboration projections must supply exact activity schedule authority")
        if source.count("allows_notification_recipients") < 3:
            failures.append("backend collaboration projections must declare recipient capability for message, note, and activity")
        if "'name': 'user_id'" not in source and '"name": "user_id"' not in source:
            failures.append("backend collaboration projections must declare the activity assignee field")
    if "uploadedId" not in chatter_runtime or "item.uploadedId = uploadedId" not in chatter_runtime:
        failures.append("message attachment retries must preserve each completed upload identity")
    if "attachmentLabels = nativeAttachmentLabelsFromContract" not in chatter_runtime:
        failures.append("message attachment upload failures must consume contract labels")
    if "attachment_ids: attachmentIds" not in chatter_runtime:
        failures.append("message and note submissions must carry their confirmed attachment ids")
    if (
        "messageAttachmentFiles, model" not in contract_page
        or "removeMessageAttachment, selectMentionUser, selectMessageAttachment" not in contract_page
    ):
        failures.append("ContractFormPage must forward the message attachment state and listeners into the shared collaboration presentation")
    if "nativeChatterActions.value.find((item) => item.mode === 'activity')" in read_text("frontend/apps/web/src/pages/contractForm/useRecordCollaborationPresentation.ts"):
        failures.append("activity composer authority must not fall back to an unrelated contract action")
    if "entry.activity?.can_complete === true" not in model or "entry.activity?.can_cancel === true" not in model:
        failures.append("activity update authority resolver must fail closed for both actions")
    if "entry.activity?.update_intent !== 'chatter.activity.update'" not in model or "Number(entry.activity.id || entry.id || 0) <= 0" not in model:
        failures.append("activity update authority must require the exact backend intent and activity identity")
    if "confirmAndUpdateNativeActivity" not in contract_page or "actionLabel: '取消计划'" not in contract_page or "updateNativeActivity(entry, action)" not in contract_page:
        failures.append("activity cancellation must settle through the professional confirmation component")
    if "note: action === 'done' ? '计划已完成。' : undefined" not in chatter_runtime:
        failures.append("activity cancellation must not require a mail-post side effect")
    if "activity.status === 'pending' || activity.status === 'overdue'" not in model or "'unknown'" not in model:
        failures.append("activity presentation must consume explicit backend status and fail closed when absent")
    if "deadline < now" in model or "new Date()" in model:
        failures.append("activity presentation must not infer business status from the client clock")
    for forbidden in ("payment.request", "project.project", "action_id", "menu_id", "付款", "项目"):
        if forbidden in model or forbidden in timeline: failures.append(f"collaboration components contain forbidden product special case {forbidden}")
    return failures

def main() -> int:
    failures = validate()
    if failures:
        print("[frontend_professional_collaboration_guard] FAIL")
        for failure in failures: print(f" - {failure}")
        return 1
    print("[frontend_professional_collaboration_guard] PASS components=1 scoped_views=declared follower=backend_authoritative user_search=exact_intent user_candidates=query_scoped realtime=declared_poll attachment_download=exact_intent attachment_delete=confirmed message_delete=confirmed activity_update=exact_intent activity_cancel=confirmed")
    return 0

if __name__ == "__main__": raise SystemExit(main())
