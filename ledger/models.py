from uuid import uuid4
from django.db import models
from django.conf import settings

class Workspace(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    name = models.CharField(max_length=150)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='owned_workspaces')
    active = models.BooleanField(default=True)
    revision = models.PositiveBigIntegerField(default=0)

class WorkspaceMembership(models.Model):
    workspace = models.ForeignKey(Workspace,on_delete=models.PROTECT,related_name='members')
    user = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='workspace_memberships')
    role = models.CharField(max_length=8,choices=[('owner','Owner'),('member','Member')],default='member')
    active = models.BooleanField(default=True)
    revision = models.PositiveBigIntegerField(default=0)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['workspace','user'],name='workspace_user_unique'),models.CheckConstraint(condition=models.Q(role__in=['owner','member']),name='workspace_role_valid'),models.UniqueConstraint(fields=['workspace'],condition=models.Q(role='owner'),name='workspace_single_owner')]

class PlatformAdministrator(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='mini_platform_administrator')

class Organization(models.Model):
    workspace = models.ForeignKey(Workspace,on_delete=models.PROTECT,null=True,blank=True,related_name='organizations')
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    name = models.CharField(max_length=180)
    revision = models.PositiveBigIntegerField(default=0)

class Membership(models.Model):
    organization = models.ForeignKey(Organization,on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    role = models.CharField(max_length=8,default="viewer",choices=[("owner","Owner"),("editor","Editor"),("viewer","Viewer")])
    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization","user"],name="unique_membership"),models.CheckConstraint(condition=models.Q(role__in=["owner","editor","viewer"]),name="membership_role_valid")]

class Party(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization = models.ForeignKey(Organization,on_delete=models.PROTECT)
    name = models.CharField(max_length=180)
    archived = models.BooleanField(default=False)

class Operation(models.Model):
    organization = models.ForeignKey(Organization,on_delete=models.PROTECT)
    key = models.UUIDField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    request_hash = models.CharField(max_length=64)
    result = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization","key"],name="unique_operation_key")]

class Invoice(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization=models.ForeignKey(Organization,on_delete=models.PROTECT)
    party=models.ForeignKey(Party,on_delete=models.PROTECT)
    buyer_name=models.CharField(max_length=180)
    number=models.PositiveIntegerField()
    year=models.PositiveIntegerField()
    date=models.DateField()
    due=models.DateField()
    contract=models.CharField(max_length=180,blank=True)
    vat=models.CharField(max_length=4)
    total=models.PositiveBigIntegerField()
    vat_total=models.PositiveBigIntegerField()
    status=models.CharField(max_length=8,default="issued")
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=["organization","year","number"],name="unique_invoice_number_year"),
            models.CheckConstraint(condition=models.Q(number__gt=0,number__lte=99999999),name="invoice_number_range"),
            models.CheckConstraint(condition=models.Q(total__gt=0,total__lte=999999999999),name="invoice_total_range"),
            models.CheckConstraint(condition=models.Q(due__gte=models.F("date")),name="invoice_due_valid"),
            models.CheckConstraint(condition=models.Q(vat_total__lte=models.F("total")),name="vat_total_valid"),
            models.CheckConstraint(condition=models.Q(status__in=["issued","void"]),name="invoice_status_valid"),
        ]

class InvoiceLine(models.Model):
    invoice=models.ForeignKey(Invoice,on_delete=models.PROTECT,related_name="lines")
    position=models.PositiveIntegerField()
    name=models.CharField(max_length=240)
    unit=models.CharField(max_length=40)
    qty=models.PositiveBigIntegerField()
    price=models.PositiveBigIntegerField()
    total=models.PositiveBigIntegerField()
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=["invoice","position"],name="unique_line_position"),
            models.CheckConstraint(condition=models.Q(qty__gt=0,qty__lte=999999999),name="invoice_qty_range"),
            models.CheckConstraint(condition=models.Q(price__lte=999999999999,total__lte=999999999999),name="line_amount_range"),
        ]

class InvoiceLineClassification(models.Model):
    """Optional immutable kind at issuance; absent on legacy or unknown lines."""
    line=models.OneToOneField(InvoiceLine,on_delete=models.PROTECT,related_name="classification")
    kind=models.CharField(max_length=8)
    code=models.CharField(max_length=30,blank=True,default="")
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(kind__in=["goods","service"]),name="invoice_line_kind_valid")]

class Movement(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    party=models.ForeignKey(Party,on_delete=models.PROTECT)
    invoice=models.ForeignKey(Invoice,on_delete=models.PROTECT,null=True,blank=True)
    kind=models.CharField(max_length=8)
    date=models.DateField()
    value=models.PositiveBigIntegerField()
    contract=models.CharField(max_length=180,blank=True)
    reference=models.CharField(max_length=180,blank=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=models.Q(value__gt=0,value__lte=999999999999),name="movement_value_range"),
            models.CheckConstraint(condition=models.Q(kind__in=["sale","pay","debit","credit","refund","back"]),name="movement_kind_valid"),
            models.CheckConstraint(condition=models.Q(invoice__isnull=True)|models.Q(kind__in=["sale","pay"]),name="movement_link_kind"),
        ]

class LoginWindow(models.Model):
    fingerprint=models.CharField(max_length=64,primary_key=True)
    window_start=models.DateTimeField()
    attempts=models.PositiveIntegerField(default=0)

class OrganizationProfile(models.Model):
    organization=models.OneToOneField(Organization,on_delete=models.PROTECT)
    data=models.JSONField()
    demo=models.BooleanField(default=True)
    # Defaults for new realization drafts only, never part of invoice/seller snapshots.
    realization_seller_position=models.CharField(max_length=90,blank=True,default="",db_default="")
    realization_seller_name=models.CharField(max_length=90,blank=True,default="",db_default="")
    realization_seller_authority=models.CharField(max_length=190,blank=True,default="",db_default="")

class PartyDetails(models.Model):
    party=models.OneToOneField(Party,on_delete=models.PROTECT)
    data=models.JSONField()

class CatalogItem(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization=models.ForeignKey(Organization,on_delete=models.PROTECT)
    name=models.CharField(max_length=240)
    unit=models.CharField(max_length=40)
    price=models.PositiveBigIntegerField()
    code=models.CharField(max_length=40,blank=True)
    kind=models.CharField(max_length=8)
    archived=models.BooleanField(default=False)
    class Meta:
        constraints=[
          models.CheckConstraint(condition=models.Q(price__lte=999999999999),name="catalog_price_range"),
          models.CheckConstraint(condition=models.Q(kind__in=["goods","service"]),name="catalog_kind_valid"),
        ]

class InvoiceSnapshot(models.Model):
    invoice=models.OneToOneField(Invoice,on_delete=models.PROTECT,related_name="snapshot")
    seller=models.JSONField()
    buyer=models.JSONField()
    demo=models.BooleanField()

class InvoiceDraft(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization=models.ForeignKey(Organization,on_delete=models.PROTECT)
    party=models.ForeignKey(Party,on_delete=models.PROTECT)
    data=models.JSONField()
    issued_invoice=models.OneToOneField(Invoice,on_delete=models.PROTECT,null=True,blank=True)

class InvoiceMemo(models.Model):
    invoice=models.OneToOneField(Invoice,on_delete=models.PROTECT,related_name="memo")
    note=models.CharField(max_length=500,blank=True)

class LegacyImport(models.Model):
    organization=models.OneToOneField(Organization,on_delete=models.PROTECT)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    source_org=models.UUIDField()
    digest=models.CharField(max_length=512)
    source_revision=models.PositiveBigIntegerField()
    demo=models.BooleanField(default=True)
    report=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=["source_org"],condition=models.Q(demo=False),name="one_working_import_per_source")]

class LegacyIdentity(models.Model):
    batch=models.ForeignKey(LegacyImport,on_delete=models.PROTECT)
    kind=models.CharField(max_length=12)
    source_id=models.UUIDField()
    target_id=models.UUIDField()
    extra=models.JSONField(default=dict)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["batch","kind","source_id"],name="legacy_identity_unique")]

class InvoicePrintMeta(models.Model):
    invoice=models.OneToOneField(Invoice,on_delete=models.PROTECT,related_name="print_meta")
    template=models.CharField(max_length=32,default="invoice-v3")

class StatementDocument(models.Model):
    """Saved structured act, not a stored PDF or revision ledger."""
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization=models.ForeignKey(Organization,on_delete=models.PROTECT)
    party=models.ForeignKey(Party,on_delete=models.PROTECT)
    number=models.PositiveIntegerField()
    date=models.DateField()
    year=models.PositiveIntegerField()
    data=models.JSONField()
    template=models.CharField(max_length=32,default="statement-v1")
    class Meta:
        constraints=[
          models.UniqueConstraint(fields=["organization","year","number"],name="statement_unique_year_number"),
          models.CheckConstraint(condition=models.Q(number__gt=0,number__lte=99999999),name="statement_num_range"),
        ]

class DocumentSequence(models.Model):
    organization=models.ForeignKey(Organization,on_delete=models.PROTECT)
    kind=models.CharField(max_length=16)
    year=models.PositiveIntegerField()
    high_water=models.PositiveIntegerField(default=0)
    class Meta:
        constraints=[
          models.UniqueConstraint(fields=["organization","kind","year"],name="document_seq_unique"),
          models.CheckConstraint(condition=models.Q(kind__in=["invoice","statement"]),name="document_seq_kind"),
          models.CheckConstraint(condition=models.Q(high_water__lte=99999999),name="document_seq_range"),
        ]

class PasskeyAccount(models.Model):
    user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    handle=models.UUIDField(default=uuid4,unique=True,editable=False)

class Passkey(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    account=models.ForeignKey(PasskeyAccount,on_delete=models.CASCADE)
    credential_id=models.BinaryField(unique=True)
    public_key=models.BinaryField()
    sign_count=models.PositiveBigIntegerField(default=0)
    label=models.CharField(max_length=80)
    created_at=models.DateTimeField(auto_now_add=True)
    last_used=models.DateTimeField(null=True)
    revoked=models.BooleanField(default=False)

class PasskeyChallenge(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    session_digest=models.CharField(max_length=64,db_index=True)
    account=models.ForeignKey(PasskeyAccount,on_delete=models.CASCADE,null=True)
    challenge=models.BinaryField()
    purpose=models.CharField(max_length=8)
    expires_at=models.DateTimeField(db_index=True)

from .workspace_invite_model import WorkspaceInvite, WorkspaceOrganizationOperation

class RealizationDocument(models.Model):
    """Structured unsigned print preparation; never posts ledger movements."""
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization=models.ForeignKey(Organization,on_delete=models.PROTECT)
    party=models.ForeignKey(Party,on_delete=models.PROTECT)
    invoice=models.ForeignKey(Invoice,on_delete=models.PROTECT,null=True,blank=True)
    kind=models.CharField(max_length=8)
    status=models.CharField(max_length=8,default="draft")
    number=models.PositiveIntegerField(null=True)
    date=models.DateField()
    year=models.PositiveIntegerField()
    data=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)
    finalized_at=models.DateTimeField(null=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=models.Q(kind__in=["act","upd2"]),name="realization_kind_valid"),
            models.CheckConstraint(condition=models.Q(number__isnull=True)|models.Q(number__gt=0,number__lte=99999999),name="realization_number_range"),
            models.CheckConstraint(condition=models.Q(status="draft",number__isnull=True,finalized_at__isnull=True)|models.Q(status="prepared",number__isnull=False,finalized_at__isnull=False),name="realization_state_valid"),
            models.UniqueConstraint(fields=["organization","kind","year","number"],name="realization_unique_number"),
            models.UniqueConstraint(fields=["invoice"],condition=models.Q(invoice__isnull=False,status="prepared"),name="realization_invoice_once"),
        ]
from .stamp_models import PrintAsset, InvoicePrintAssets

class RealizationPaper(models.Model):
    """The prepared document is already immutable; only the chosen paper
    template and reproducibility digest need a separate frozen record."""
    document=models.OneToOneField(RealizationDocument,on_delete=models.PROTECT,related_name="paper")
    template=models.CharField(max_length=32)
    digest=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)


class RealizationIllustratedCopy(models.Model):
    """Separate immutable graphical copy; neither signature nor original paper."""
    paper=models.OneToOneField(RealizationPaper,on_delete=models.PROTECT,related_name="illustrated_copy")
    stamp=models.ForeignKey(PrintAsset,on_delete=models.PROTECT,null=True,related_name="+")
    signature=models.ForeignKey(PrintAsset,on_delete=models.PROTECT,null=True,related_name="+")
    template=models.CharField(max_length=32)
    digest=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(stamp__isnull=False)|models.Q(signature__isnull=False),name="realization_copy_assets_nonempty")]

# Bank evidence: immutable, no financial movement is created by import.
class BankAccount(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization=models.ForeignKey(Organization,on_delete=models.PROTECT)
    account=models.CharField(max_length=20)
    bic=models.CharField(max_length=9)
    bank=models.CharField(max_length=110)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['organization','account'],name='bank_unique_org_account')]

class BankStatementImport(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    account=models.ForeignKey(BankAccount,on_delete=models.PROTECT)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    start=models.DateField()
    end=models.DateField()
    opening=models.PositiveBigIntegerField()
    closing=models.PositiveBigIntegerField()
    incoming=models.PositiveBigIntegerField()
    outgoing=models.PositiveBigIntegerField()
    file_hash=models.CharField(max_length=64)
    content_hash=models.CharField(max_length=64)
    count=models.PositiveIntegerField()
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['account','file_hash'],name='bank_unique_raw_import'),models.UniqueConstraint(fields=['account','content_hash'],name='bank_unique_normalized_import'),models.CheckConstraint(condition=models.Q(start__lte=models.F('end')),name='bank_import_period'),models.CheckConstraint(condition=models.Q(closing=models.F('opening')+models.F('incoming')-models.F('outgoing')),name='bank_import_balance')]

class BankOperation(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    account=models.ForeignKey(BankAccount,on_delete=models.PROTECT)
    date=models.DateField()
    document_date=models.DateField()
    direction=models.CharField(max_length=3)
    amount=models.PositiveBigIntegerField()
    number=models.CharField(max_length=100)
    doc_type=models.CharField(max_length=80)
    payer=models.JSONField()
    receiver=models.JSONField()
    purpose=models.TextField()
    fingerprint=models.CharField(max_length=64)
    occurrence=models.PositiveIntegerField()
    class Meta:
        constraints=[models.UniqueConstraint(fields=['account','fingerprint','occurrence'],name='bank_unique_operation_occurrence'),models.CheckConstraint(condition=models.Q(direction__in=['in','out'],amount__gt=0,occurrence__gt=0),name='bank_operation_valid')]
        indexes=[models.Index(fields=['account','date'],name='bank_account_date')]

class BankStatementItem(models.Model):
    import_record=models.ForeignKey(BankStatementImport,on_delete=models.PROTECT)
    operation=models.ForeignKey(BankOperation,on_delete=models.PROTECT)
    ordinal=models.PositiveIntegerField()
    class Meta:
        constraints=[models.UniqueConstraint(fields=['import_record','ordinal'],name='bank_unique_import_ordinal'),models.UniqueConstraint(fields=['import_record','operation'],name='bank_unique_import_operation')]

class BankReconciliationReview(models.Model):
    """Immutable explicitly confirmed reconciliation inputs, NOT posted finance."""
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization=models.ForeignKey(Organization,on_delete=models.PROTECT)
    party=models.ForeignKey(Party,on_delete=models.PROTECT)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    baseline=models.DateField()
    start=models.DateField()
    end=models.DateField()
    source_digest=models.CharField(max_length=64)
    preview_digest=models.CharField(max_length=64)
    ready_revision=models.PositiveBigIntegerField()
    evidence=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(baseline__lte=models.F('start'),start__lte=models.F('end')),name='bank_review_period')]

class BankReconciliationSnapshot(models.Model):
    """Frozen structured calculation; not issued/signed act or financial movement."""
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    review=models.OneToOneField(BankReconciliationReview,on_delete=models.PROTECT)
    digest=models.CharField(max_length=64)
    data_digest=models.CharField(max_length=64)
    data=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)
