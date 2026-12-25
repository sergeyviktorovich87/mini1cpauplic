"""One-time invitation capability. Raw tokens are never persisted."""
from uuid import uuid4
from django.conf import settings
from django.db import models

class WorkspaceInvite(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    workspace = models.ForeignKey("ledger.Workspace", null=True, blank=True,
                                  on_delete=models.PROTECT, related_name="invitations")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="+")
    digest = models.CharField(max_length=64, unique=True, editable=False)
    request_id = models.UUIDField(editable=False)
    # null workspace = platform invitation to start a new independently owned account.
    grants = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        app_label = "ledger"
        indexes = [models.Index(fields=["workspace", "expires_at"], name="workspace_invite_expiry")]
        constraints = [
            models.UniqueConstraint(fields=["invited_by","request_id"], name="workspace_invite_request_unique"),
            models.CheckConstraint(
                condition=models.Q(consumed_at__isnull=True) | models.Q(revoked_at__isnull=True),
                name="workspace_invite_single_status"),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("created_at")),
                name="workspace_invite_valid_expiry"),
        ]

class WorkspaceOrganizationOperation(models.Model):
    """Deduplicate a create-organization request even after the organization is renamed."""
    workspace = models.ForeignKey("ledger.Workspace", on_delete=models.PROTECT, related_name="+")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    organization = models.ForeignKey("ledger.Organization", on_delete=models.PROTECT, related_name="+")
    key = models.UUIDField(editable=False)
    request_hash = models.CharField(max_length=64, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        app_label = "ledger"
        constraints = [models.UniqueConstraint(fields=["workspace","key"], name="workspace_org_request_unique")]
