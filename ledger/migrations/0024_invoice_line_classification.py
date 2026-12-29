from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[("ledger","0023_upd_footer_template")]
    operations=[
        migrations.CreateModel(name="InvoiceLineClassification",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("kind",models.CharField(max_length=8)),
            ("code",models.CharField(blank=True,default="",max_length=30)),
            ("line",models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name="classification",to="ledger.invoiceline")),
        ],options={"constraints":[models.CheckConstraint(condition=models.Q(kind__in=["goods","service"]),name="invoice_line_kind_valid")]}),
        migrations.RunSQL("""CREATE TRIGGER mini_invoice_kind_insert BEFORE INSERT ON ledger_invoicelineclassification FOR EACH ROW WHEN EXISTS(SELECT 1 FROM ledger_invoicelineclassification c WHERE c.id=NEW.id OR c.line_id=NEW.line_id) OR length(NEW.code)>30 OR NOT EXISTS(SELECT 1 FROM ledger_invoiceline l WHERE l.id=NEW.line_id AND NOT EXISTS(SELECT 1 FROM ledger_invoicesnapshot s WHERE s.invoice_id=l.invoice_id)) BEGIN SELECT RAISE(ABORT,'invoice_line_kind_immutable'); END;"""),
        migrations.RunSQL("CREATE TRIGGER mini_invoice_kind_update BEFORE UPDATE ON ledger_invoicelineclassification BEGIN SELECT RAISE(ABORT,'invoice_line_kind_immutable'); END;"),
        migrations.RunSQL("CREATE TRIGGER mini_invoice_kind_delete BEFORE DELETE ON ledger_invoicelineclassification BEGIN SELECT RAISE(ABORT,'invoice_line_kind_immutable'); END;"),
        migrations.RunSQL("""CREATE TRIGGER mini_invoice_kind_line_insert_conflict BEFORE INSERT ON ledger_invoiceline FOR EACH ROW WHEN EXISTS(SELECT 1 FROM ledger_invoiceline l JOIN ledger_invoicelineclassification c ON c.line_id=l.id WHERE l.id=NEW.id OR l.rowid=NEW.rowid OR (l.invoice_id=NEW.invoice_id AND l.position=NEW.position)) BEGIN SELECT RAISE(ABORT,'invoice_line_kind_immutable'); END;"""),
        # OR REPLACE can implicitly delete a classified row with recursive triggers OFF.
        # Protect the source classification and every target conflict, including rowid alias.
        migrations.RunSQL("""CREATE TRIGGER mini_invoice_kind_line_update_conflict BEFORE UPDATE ON ledger_invoiceline FOR EACH ROW WHEN EXISTS(SELECT 1 FROM ledger_invoiceline l JOIN ledger_invoicelineclassification c ON c.line_id=l.id WHERE l.id=OLD.id OR l.id=NEW.id OR l.rowid=NEW.rowid OR (l.invoice_id=NEW.invoice_id AND l.position=NEW.position)) BEGIN SELECT RAISE(ABORT,'invoice_line_kind_immutable'); END;"""),
        migrations.RunSQL("CREATE TRIGGER mini_invoice_kind_line_delete BEFORE DELETE ON ledger_invoiceline FOR EACH ROW WHEN EXISTS(SELECT 1 FROM ledger_invoicelineclassification c WHERE c.line_id=OLD.id) BEGIN SELECT RAISE(ABORT,'invoice_line_kind_immutable'); END;"),

    ]
