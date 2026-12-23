import unittest
from pathlib import Path
from scripts.verify.frontend_professional_collaboration_guard import validate

ROOT = Path(__file__).resolve().parents[2]
class ProfessionalCollaborationGuardTests(unittest.TestCase):
    def test_current_sources_pass(self): self.assertEqual(validate(), [])
    def test_missing_timeline_identity_fails(self):
        def read_text(path): return (ROOT / path).read_text(encoding="utf-8").replace('data-professional-collaboration-component="timeline"', 'data-marker-removed')
        self.assertTrue(any("timeline missing" in item for item in validate(read_text)))
    def test_collaboration_views_must_consume_contract_scopes(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("NativeCollaborationPanel.vue"):
                return value.replace("collaborationTimelineScopeViews", "unscopedTimelineViews")
            return value
        self.assertTrue(any("declared timeline scopes" in item for item in validate(read_text)))
    def test_collaboration_realtime_must_consume_contract_interval(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("contract.intervalMs", "15000")
            return value
        self.assertTrue(any("declared intent, cursor and interval" in item for item in validate(read_text)))
    def test_collaboration_realtime_must_pause_when_hidden(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace(
                    "document.addEventListener('visibilitychange'",
                    "document.addEventListener('unrelated-event'",
                )
            return value
        self.assertTrue(any("pause while the page is hidden" in item for item in validate(read_text)))
    def test_collaboration_realtime_must_match_record_identity(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("collaborationRealtime.ts"):
                return value.replace("signal.resId === params.recordId", "true")
            return value
        self.assertTrue(any("exact intent and record identity" in item for item in validate(read_text)))
    def test_collaboration_timeline_must_send_an_explicit_scope(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("        scope,\n", "", 1)
            return value
        self.assertTrue(any("one declared scope" in item for item in validate(read_text)))
    def test_collaboration_timeline_must_retain_authoritative_scope_counts(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("state.total = response.counts.total;", "state.total = null;")
            return value
        self.assertTrue(any("authoritative scope response" in item for item in validate(read_text)))
    def test_follower_readiness_cannot_fail_open(self):
        def read_text(path): return (ROOT / path).read_text(encoding="utf-8").replace("follower: input.hasFollowerAuthority ? 'ready' : 'fail_closed'", "follower: 'ready'")
        self.assertTrue(any("follower readiness" in item for item in validate(read_text)))
    def test_follower_update_cannot_bypass_record_authority(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace(" && canFollow.value === true", "", 1)
            return value
        self.assertTrue(any("follower update handler" in item for item in validate(read_text)))
    def test_follower_projection_cannot_bypass_contract_authority(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("contract.actions.follow.enabled === true && ", "", 1)
            return value
        self.assertTrue(any("follower presentation" in item for item in validate(read_text)))
    def test_raw_composer_textarea_fails(self):
        def read_text(path): return (ROOT / path).read_text(encoding="utf-8").replace("<ScTextarea", "<textarea")
        self.assertTrue(any("raw textarea" in item for item in validate(read_text)))
    def test_raw_attachment_input_fails(self):
        def read_text(path): return (ROOT / path).read_text(encoding="utf-8").replace("<ScFileField", '<input type="file"')
        self.assertTrue(any("file primitive" in item for item in validate(read_text)))
    def test_attachment_download_fail_open_fails(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("ProfessionalCollaborationTimeline.vue"):
                return value.replace("canDownloadCollaborationAttachment(entry)", "entry.attachment?.can_download !== false")
            return value
        self.assertTrue(any("fail-open authority" in item for item in validate(read_text)))
    def test_attachment_open_handler_cannot_bypass_authority(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeAttachmentRuntime.ts"):
                return value.replace(" || att.can_download !== true", "")
            return value
        self.assertTrue(any("independently reject" in item for item in validate(read_text)))
    def test_attachment_download_cannot_accept_an_unrelated_intent(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("professionalCollaborationModel.ts"):
                return value.replace("attachment.download_intent === 'file.download'", "Boolean(attachment.download_intent)")
            return value
        self.assertTrue(any("exact backend intent" in item for item in validate(read_text)))
    def test_message_attachment_cannot_bypass_download_authority(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("ProfessionalCollaborationTimeline.vue"):
                return value.replace(
                    "canOpenMessageAttachment(entry, attachment.id)",
                    "Boolean(attachment.id)",
                )
            return value
        self.assertTrue(any("message attachments" in item for item in validate(read_text)))
    def test_attachment_delete_cannot_use_a_non_authoritative_intent(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("professionalCollaborationModel.ts"):
                return value.replace("entry.attachment.delete_intent === 'chatter.attachment.delete'", "Boolean(entry.attachment.delete_intent)")
            return value
        self.assertTrue(any("exact backend intent" in item for item in validate(read_text)))
    def test_attachment_delete_handler_cannot_bypass_authority(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeAttachmentRuntime.ts"):
                return value.replace(" || !canDeleteCollaborationAttachment(entry)", "")
            return value
        self.assertTrue(any("delete handler" in item for item in validate(read_text)))
    def test_attachment_delete_requires_live_authority_at_dispatch(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("nativeAttachmentDelete.ts"):
                return value.replace("if (!ownsWrite() || !operation.current() || !canDispatch() || (version && !previous)) return null;",
                                     "if (!ownsWrite() || !operation.current() || (version && !previous)) return null;")
            return value
        self.assertTrue(any("delete handler" in item for item in validate(read_text)))
    def test_deletion_cannot_bypass_owned_professional_confirmation(self):
        for filename, marker in (
            ("ContractFormPage.vue", "deleteNativeAttachment(entry, (owner) => intentConfirmationRef.value?.confirm"),
            ("ContractFormPage.vue", "deleteNativeMessage(entry, (owner) => intentConfirmationRef.value?.confirm"),
            ("useNativeAttachmentRuntime.ts", "!await requestConfirmation(request) || !ownsDelete()"),
            ("useNativeChatterRuntime.ts", "!confirmed || !requests.isCurrent(request)"),
        ):
            with self.subTest(filename=filename, marker=marker):
                def read_text(path):
                    value = (ROOT / path).read_text(encoding="utf-8")
                    if not path.endswith(filename):
                        return value
                    self.assertIn(marker, value)
                    return value.replace(marker, "false")
                self.assertTrue(any("professional confirmation" in item for item in validate(read_text)))

    def test_attachment_upload_handler_cannot_bypass_authority(self):
        for marker in ("|| !params.canUpload()", "!validateUpload(file)", "!validateUpload(item.file)"):
            with self.subTest(marker=marker):
                def read_text(path):
                    value = (ROOT / path).read_text(encoding="utf-8")
                    if path.endswith("useNativeAttachmentRuntime.ts"):
                        self.assertIn(marker, value)
                        return value.replace(marker, "" if marker.startswith("||") else "false")
                    return value
                self.assertTrue(any("upload handlers" in item for item in validate(read_text)))

    def test_attachment_upload_cannot_accept_an_unrelated_intent(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("collaborationContract.ts"):
                return value.replace("(upload as Record<string, unknown>).intent === 'file.upload'", "Boolean((upload as Record<string, unknown>).intent)")
            return value
        self.assertTrue(any("upload authority" in item for item in validate(read_text)))
    def test_attachment_upload_control_cannot_use_aggregate_authority(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("NativeCollaborationPanel.vue"):
                return value.replace(':enabled="attachmentUploadEnabled"', ':enabled="hasAttachments"')
            return value
        self.assertTrue(any("upload presentation" in item for item in validate(read_text)))
    def test_activity_update_handler_cannot_bypass_authority(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace(" || !canUpdateCollaborationActivity(entry, action)", "")
            return value
        self.assertTrue(any("activity update handler" in item for item in validate(read_text)))
    def test_message_reply_cannot_fail_open(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("ProfessionalCollaborationTimeline.vue"):
                return value.replace("canReplyCollaborationMessage(entry)", "true")
            return value
        self.assertTrue(any("reply presentation" in item for item in validate(read_text)))
    def test_message_reply_handler_must_preserve_parent(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("parent_id: replyTarget.value?.id,", "")
            return value
        self.assertTrue(any("preserve the parent" in item for item in validate(read_text)))
    def test_task_floorplan_cannot_force_collaboration_readonly(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("ContractFormDriverHost.vue"):
                return value.replace(
                    "<NativeCollaborationPanel",
                    "<NativeCollaborationPanel :readonly=\"renderModel.identity.mode === 'readonly'\"",
                    1,
                )
            return value
        self.assertTrue(any("consume the declared panel mode" in item for item in validate(read_text)))
    def test_canonical_native_surface_must_not_derive_panel_mode_from_render_mode(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("CanonicalNativeFormSurface.vue"):
                return value.replace(
                    "<NativeCollaborationPanel",
                    "<NativeCollaborationPanel :readonly=\"renderMode === 'readonly'\"",
                    1,
                )
            return value
        self.assertTrue(any("must not derive the collaboration panel mode" in item for item in validate(read_text)))
    def test_canonical_native_surface_must_forward_declared_panel_props(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("CanonicalNativeFormSurface.vue"):
                return value.replace('v-bind="collaborationPanelProps"', "", 1)
            return value
        self.assertTrue(any("must forward the declared collaboration panel props" in item for item in validate(read_text)))
    def test_activity_update_missing_authority_cannot_fail_open(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("professionalCollaborationModel.ts"):
                return value.replace("entry.activity?.can_complete === true", "entry.activity?.can_complete !== false")
            return value
        self.assertTrue(any("both actions" in item for item in validate(read_text)))
    def test_collaboration_create_handler_cannot_bypass_authority(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("if (!exactReplyAuthorized && !canExecuteCollaborationCreateAction(action, activeMode.value)) return;", "")
            return value
        self.assertTrue(any("create handlers" in item for item in validate(read_text)))
    def test_collaboration_user_search_cannot_accept_unrelated_intent(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("collaborationContract.ts"):
                return value.replace("intent === 'collaboration.users.search' ? intent : null", "intent ? intent : null")
            return value
        self.assertTrue(any("user search presentation" in item for item in validate(read_text)))
    def test_collaboration_user_search_handler_cannot_fail_open(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("intent !== 'collaboration.users.search'", "!intent")
            return value
        self.assertTrue(any("user search handler" in item for item in validate(read_text)))
    def test_collaboration_user_search_cannot_reinject_an_undeclared_page_size(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("searchCollaborationUsers({ intent, query })", "searchCollaborationUsers({ intent, query, limit: 20 })")
            return value
        self.assertTrue(any("frontend fallback page size" in item for item in validate(read_text)))
    def test_collaboration_user_search_boundary_must_pass_the_resolved_intent(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("searchCollaborationUsers({ intent, query })", "searchCollaborationUsers({ intent: 'collaboration.users.search', query })")
            return value
        self.assertTrue(any("resolved exact intent" in item for item in validate(read_text)))
    def test_collaboration_user_search_results_cannot_be_hidden_by_stale_candidates(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace(
                    "userOptions.value = mergeCollaborationUserOptions(\n"
                    "        userOptions.value,\n"
                    "        items,\n"
                    "        selectedMentionUserIds.value,\n"
                    "      );",
                    "const merged = new Map<number, CollaborationUserOption>();\n"
                    "      userOptions.value.forEach((item) => merged.set(item.id, item));\n"
                    "      items.forEach((item) => merged.set(item.id, item));\n"
                    "      userOptions.value = Array.from(merged.values());",
                )
            return value
        self.assertTrue(any("query-scoped candidate merge" in item for item in validate(read_text)))
    def test_collaboration_user_search_must_retain_selected_recipients(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("professionalCollaborationModel.ts"):
                return value.replace("if (id > 0 && selected.has(id)) merged.set(id, item);", "if (id > 0) merged.set(id, item);")
            return value
        self.assertTrue(any("retain selected users" in item for item in validate(read_text)))
    def test_collaboration_user_search_projection_is_required(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("load_contract.py"):
                return value.replace('collaboration["user_search_intent"] = "collaboration.users.search"', "")
            return value
        self.assertTrue(any("user search authority" in item for item in validate(read_text)))
    def test_note_mode_cannot_show_notification_recipients(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("ProfessionalCollaborationComposer.vue"):
                return value.replace(
                    'v-if="notificationRecipientsEnabled && selectedMentionUsers.length"',
                    'v-if="selectedMentionUsers.length"',
                    1,
                )
            return value
        self.assertTrue(any("note mode" in item for item in validate(read_text)))
    def test_message_attachment_retry_must_keep_completed_upload_ids(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useNativeChatterRuntime.ts"):
                return value.replace("item.uploadedId = uploadedId;", "")
            return value
        self.assertTrue(any("retries must preserve" in item for item in validate(read_text)))
    def test_missing_user_search_authority_cannot_hide_activity_summary(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("ProfessionalCollaborationComposer.vue"):
                return value.replace(
                    '<label class="native-chatter-field">\n        <span>{{ activitySummaryLabel }}</span>',
                    '<label v-if="userSearchEnabled" class="native-chatter-field">\n        <span>{{ activitySummaryLabel }}</span>',
                )
            return value
        self.assertTrue(any("never the activity summary" in item for item in validate(read_text)))
    def test_activity_action_cannot_fall_back_to_another_contract_row(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("useRecordCollaborationPresentation.ts"):
                return value.replace(")) || null);", ")) || nativeChatterActions.value.find((item) => item.mode === 'activity') || null);", 1)
            return value
        self.assertTrue(any("must not fall back" in item for item in validate(read_text)))
    def test_activity_status_cannot_be_inferred_from_client_clock(self):
        def read_text(path):
            value = (ROOT / path).read_text(encoding="utf-8")
            if path.endswith("professionalCollaborationModel.ts"):
                return value.replace("const activity = entry.activity || {};", "const activity = entry.activity || {};\n  const now = new Date();", 1)
            return value
        self.assertTrue(any("client clock" in item for item in validate(read_text)))
if __name__ == "__main__": unittest.main()
