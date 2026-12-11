"""Published identity and replay facts for the native collection import."""

IMPORT_INTENT = "api.data.import"
IMPORT_KEY_PREFIX = "import:v2:"


def import_idempotency_policy():
    return {
        "schema": "native_import_idempotency.v2",
        "intent": IMPORT_INTENT,
        "phase": "execute",
        "key_param": "idempotency_key",
        "key_prefix": IMPORT_KEY_PREFIX,
        "key_scope": ["actor", "effective_company"],
        "identity": [
            "actor", "effective_company", "business_scope", "native_context", "model",
            "operation", "file_sha256", "file_format", "column_mapping", "effective_parser_options",
        ],
        "claim": "database_unique_commit_with_import",
        "same_identity": "replay_committed_receipt",
        "conflict_reason": "IDEMPOTENCY_CONFLICT",
        "in_flight_reason": "IDEMPOTENCY_IN_FLIGHT",
        "failed_execution": "rollback_and_release_claim",
        "noncommitting_phases": ["describe", "inspect", "validate"],
        "receipt": {
            "replay_field": "idempotent_replay",
            "status_field": "receipt_status",
            "available_status": "available",
            "restricted_status": "restricted",
            "ids_field": "ids",
            "count_field": "imported_count",
            "scope": "current_model_read_access_and_business_scope",
        },
    }
