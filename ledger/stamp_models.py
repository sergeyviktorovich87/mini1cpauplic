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
