"""Prepare and clean the isolated realtime collaboration browser fixture."""

import json
import os


action = str(os.environ.get("SC_ACCEPTANCE_COLLAB_ACTION") or "").strip()
recipient_id = int(os.environ.get("SC_ACCEPTANCE_COLLAB_RECIPIENT_ID") or 0)
message_token = str(os.environ.get("SC_ACCEPTANCE_COLLAB_MESSAGE_TOKEN") or "").strip()
previous_notification_type = str(
    os.environ.get("SC_ACCEPTANCE_COLLAB_PREVIOUS_NOTIFICATION_TYPE") or ""
).strip()
if action not in {"prepare", "cleanup"}:
    raise RuntimeError("ACTION must be prepare or cleanup")
if recipient_id <= 0:
    raise RuntimeError("RECIPIENT_ID is required")
if not message_token.startswith("codex-collaboration-realtime-"):
    raise RuntimeError("MESSAGE_TOKEN must be a realtime acceptance token")

recipient = env["res.users"].sudo().browse(recipient_id).exists()
if not recipient:
    raise RuntimeError("realtime collaboration recipient does not exist")

if action == "prepare":
    previous = recipient.notification_type or "email"
    recipient.write({"notification_type": "inbox"})
    env.flush_all()
    env.cr.commit()
    print(
        "LOCAL_DEV_COLLABORATION_REALTIME_FIXTURE=%s"
        % json.dumps({"previous_notification_type": previous}, separators=(",", ":"))
    )
else:
    messages = env["mail.message"].sudo().search(
        [("body", "ilike", message_token)]
    )
    removed_message_ids = messages.ids
    messages.unlink()
    restore_type = previous_notification_type or "email"
    if restore_type not in {"email", "inbox"}:
        restore_type = "email"
    recipient.write({"notification_type": restore_type})
    env.flush_all()
    env.cr.commit()
    remaining = env["mail.message"].sudo().search_count(
        [("body", "ilike", message_token)]
    )
    if remaining:
        raise AssertionError(
            "realtime collaboration cleanup incomplete: remaining=%s"
            % remaining
        )
    print(
        "LOCAL_DEV_COLLABORATION_REALTIME_CLEANUP=%s"
        % json.dumps(
            {
                "removed_message_ids": removed_message_ids,
                "recipient_notification_type": restore_type,
            },
            separators=(",", ":"),
        )
    )
