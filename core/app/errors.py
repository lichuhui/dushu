"""Typed domain errors for the core service.

The HTTP layer (and any caller) maps these to status codes; messages are safe to surface
to the user and never contain secrets, document bodies or provider diagnostics.
"""

from __future__ import annotations


class DushuError(Exception):
    """Base class for application errors with a stable machine-readable code."""

    code = "dushu_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationError(DushuError):
    code = "validation_error"


class UnauthorizedError(DushuError):
    code = "unauthorized"


class InvalidCredentialsError(UnauthorizedError):
    code = "invalid_credentials"


class SessionInvalidError(UnauthorizedError):
    code = "session_invalid"


class ForbiddenError(DushuError):
    code = "forbidden"


class NotFoundError(DushuError):
    code = "not_found"


class ConflictError(DushuError):
    code = "conflict"


class EncryptionNotConfiguredError(DushuError):
    code = "encryption_not_configured"


class DecryptionError(DushuError):
    code = "decryption_failed"


class KeyProtectionError(DushuError):
    code = "key_protection_error"


class ModelUnavailableError(DushuError):
    code = "model_unavailable"


class ConsentRequiredError(DushuError):
    code = "consent_required"


class CloudRouteDeniedError(DushuError):
    code = "cloud_route_denied"


class InsufficientDiskError(DushuError):
    code = "insufficient_disk"


class SelfTestError(DushuError):
    code = "self_test_failed"


class ModelDownloadError(DushuError):
    code = "model_download_failed"


class DownloadCancelledError(DushuError):
    code = "download_cancelled"


class UnsupportedFormatError(DushuError):
    code = "unsupported_format"


class SecretDetectedError(DushuError):
    code = "secret_detected"


class DocumentTooLargeError(DushuError):
    code = "document_too_large"


class StaleBaseHashError(ConflictError):
    code = "stale_base_hash"


class SourceIntegrityError(DushuError):
    code = "source_integrity_failed"


class JobTerminalError(ConflictError):
    code = "job_terminal"


class InvitationExpiredError(ConflictError):
    code = "invitation_expired"


class InvitationUsedError(ConflictError):
    code = "invitation_used"


class InvitationRevokedError(ConflictError):
    code = "invitation_revoked"


class HostOfflineError(DushuError):
    code = "host_offline"


class LanDisabledError(ForbiddenError):
    code = "lan_disabled"


class DraftAmbiguousError(ConflictError):
    code = "draft_ambiguous"


class TaskTerminalError(ConflictError):
    code = "task_terminal"


class TaskStateError(ConflictError):
    code = "task_state_conflict"


class StaleTaskVersionError(ConflictError):
    code = "stale_task_version"


class TaskAuthorizationError(ForbiddenError):
    code = "task_authorization_required"


class DuplicateTaskEventError(ConflictError):
    code = "duplicate_task_event"


class ReviewClosureError(TaskStateError):
    code = "review_closure_required"


class ConnectorRestrictedError(ForbiddenError):
    code = "connector_restricted"


class BackupMaintenanceError(ConflictError):
    code = "backup_maintenance"
