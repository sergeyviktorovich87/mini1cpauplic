from uuid import uuid4
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [
        ("ledger", "0016_workspace_scope"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="WorkspaceInvite",
            fields=[
                ("id", models.UUIDField(default=uuid4, editable=False, primary_key=True, serialize=False)),
                ("digest", models.CharField(editable=False, max_length=64, unique=True)),
                ("request_id", models.UUIDField(editable=False)),
                ("grants", models.JSONField(default=list)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField()),
                ("consumed_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("invited_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("workspace", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="invitations", to="ledger.workspace")),
            ],
            options={
                "indexes": [models.Index(fields=["workspace", "expires_at"], name="workspace_invite_expiry")],
                "constraints": [
                    models.UniqueConstraint(fields=["invited_by","request_id"], name="workspace_invite_request_unique"),
                    models.CheckConstraint(condition=models.Q(consumed_at__isnull=True) | models.Q(revoked_at__isnull=True), name="workspace_invite_single_status"),
                    models.CheckConstraint(condition=models.Q(expires_at__gt=models.F("created_at")), name="workspace_invite_valid_expiry"),
                ],
            },
        ),
        migrations.CreateModel(
            name="WorkspaceOrganizationOperation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.UUIDField(editable=False)),
                ("request_hash", models.CharField(editable=False, max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("workspace", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="ledger.workspace")),
                ("actor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="ledger.organization")),
            ],
            options={"constraints":[models.UniqueConstraint(fields=["workspace","key"], name="workspace_org_request_unique")]},
        ),
    ]
