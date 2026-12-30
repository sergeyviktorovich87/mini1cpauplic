from uuid import uuid4
from django.db import models

class PrintAsset(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization=models.ForeignKey("ledger.Organization",on_delete=models.PROTECT)
    kind=models.CharField(max_length=9)
    digest=models.CharField(max_length=64)
    png=models.BinaryField(editable=False)
    active=models.BooleanField(default=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=models.Q(kind__in=["stamp","signature"]),name="printasset_kind"),
            models.UniqueConstraint(fields=["organization","kind","digest"],name="printasset_dedup"),
            models.UniqueConstraint(fields=["organization","kind"],condition=models.Q(active=True),name="printasset_active"),
        ]

class InvoicePrintAssets(models.Model):
    invoice=models.OneToOneField("ledger.Invoice",on_delete=models.PROTECT,related_name="print_assets")
    stamp=models.ForeignKey(PrintAsset,on_delete=models.PROTECT,null=True,related_name="+")
    signature=models.ForeignKey(PrintAsset,on_delete=models.PROTECT,null=True,related_name="+")
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(stamp__isnull=False)|models.Q(signature__isnull=False),name="invoice_printassets_nonempty")]

class PrintLayoutVersion(models.Model):
    """Non-routed prototype: versioned geometry. No existing documents linked."""
    id=models.UUIDField(primary_key=True,default=uuid4,editable=False)
    organization=models.ForeignKey("ledger.Organization",on_delete=models.PROTECT)
    form=models.CharField(max_length=16)
    geometry=models.CharField(max_length=32)
    payload=models.JSONField()
    digest=models.CharField(max_length=64)
    created_by=models.ForeignKey("auth.User",on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)
    active=models.BooleanField(default=False)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=models.Q(form__in=["invoice","act-copy","upd2-copy"]),name="printlayout_form"),
            models.UniqueConstraint(fields=["organization","form","digest"],name="printlayout_dedup"),
            models.UniqueConstraint(fields=["organization","form"],condition=models.Q(active=True),name="printlayout_active"),
        ]

class InvoiceLayoutSnapshot(models.Model):
    assets=models.OneToOneField("ledger.InvoicePrintAssets",on_delete=models.PROTECT,related_name="layout_snapshot")
    layout=models.ForeignKey(PrintLayoutVersion,on_delete=models.PROTECT)
    extra_page=models.BooleanField()
    renderer=models.CharField(max_length=32)

class CopyLayoutSnapshot(models.Model):
    copy=models.OneToOneField("ledger.RealizationIllustratedCopy",on_delete=models.PROTECT,related_name="layout_snapshot")
    layout=models.ForeignKey(PrintLayoutVersion,on_delete=models.PROTECT)
    extra_page=models.BooleanField()
    renderer=models.CharField(max_length=32)
