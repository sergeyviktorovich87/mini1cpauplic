from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[("ledger","0021_realization_paper")]
    operations=[
        migrations.CreateModel(name="RealizationIllustratedCopy",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("template",models.CharField(max_length=32)),
            ("digest",models.CharField(max_length=64)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("paper",models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name="illustrated_copy",to="ledger.realizationpaper")),
            ("stamp",models.ForeignKey(null=True,on_delete=django.db.models.deletion.PROTECT,related_name="+",to="ledger.printasset")),
            ("signature",models.ForeignKey(null=True,on_delete=django.db.models.deletion.PROTECT,related_name="+",to="ledger.printasset")),
        ],options={"constraints":[models.CheckConstraint(condition=models.Q(stamp__isnull=False)|models.Q(signature__isnull=False),name="realization_copy_assets_nonempty")]}),
        migrations.RunSQL("""CREATE TRIGGER mini_realization_copy_insert BEFORE INSERT ON ledger_realizationillustratedcopy FOR EACH ROW WHEN EXISTS(SELECT 1 FROM ledger_realizationillustratedcopy c WHERE c.id=NEW.id OR c.paper_id=NEW.paper_id) OR NEW.template!='realization-copy-v1' OR length(NEW.digest)!=64 OR NEW.digest GLOB '*[^0-9a-f]*' OR NOT EXISTS(SELECT 1 FROM ledger_realizationpaper p JOIN ledger_realizationdocument d ON d.id=p.document_id WHERE p.id=NEW.paper_id AND p.template='realization-paper-v1' AND d.status='prepared' AND json_extract(d.data,'$.demo')=0) OR (NEW.stamp_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM ledger_printasset a JOIN ledger_realizationpaper p ON p.id=NEW.paper_id JOIN ledger_realizationdocument d ON d.id=p.document_id WHERE a.id=NEW.stamp_id AND a.kind='stamp' AND a.organization_id=d.organization_id AND a.active=1)) OR (NEW.signature_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM ledger_printasset a JOIN ledger_realizationpaper p ON p.id=NEW.paper_id JOIN ledger_realizationdocument d ON d.id=p.document_id WHERE a.id=NEW.signature_id AND a.kind='signature' AND a.organization_id=d.organization_id AND a.active=1)) BEGIN SELECT RAISE(ABORT,'realization_copy_scope_or_state'); END;""","DROP TRIGGER mini_realization_copy_insert"),
        migrations.RunSQL("CREATE TRIGGER mini_realization_copy_update BEFORE UPDATE ON ledger_realizationillustratedcopy BEGIN SELECT RAISE(ABORT,'realization_copy_immutable'); END;","DROP TRIGGER mini_realization_copy_update"),
        migrations.RunSQL("CREATE TRIGGER mini_realization_copy_delete BEFORE DELETE ON ledger_realizationillustratedcopy BEGIN SELECT RAISE(ABORT,'realization_copy_immutable'); END;","DROP TRIGGER mini_realization_copy_delete"),
        # REPLACE's implicit deletion does not reliably fire DELETE triggers on
        # SQLite. Guard the primary keys of assets/papers/documents referenced
        # by a graphical copy; ordinary rotation (UPDATE active) stays intact.
        migrations.RunSQL("CREATE TRIGGER mini_realization_copy_asset_reinsert BEFORE INSERT ON ledger_printasset WHEN EXISTS(SELECT 1 FROM ledger_realizationillustratedcopy c WHERE c.stamp_id=NEW.id OR c.signature_id=NEW.id) BEGIN SELECT RAISE(ABORT,'realization_copy_immutable'); END;","DROP TRIGGER mini_realization_copy_asset_reinsert"),
        migrations.RunSQL("CREATE TRIGGER mini_realization_copy_paper_reinsert BEFORE INSERT ON ledger_realizationpaper WHEN EXISTS(SELECT 1 FROM ledger_realizationillustratedcopy c JOIN ledger_realizationpaper p ON p.id=c.paper_id WHERE p.id=NEW.id OR p.document_id=NEW.document_id) BEGIN SELECT RAISE(ABORT,'realization_copy_immutable'); END;","DROP TRIGGER mini_realization_copy_paper_reinsert"),
        migrations.RunSQL("CREATE TRIGGER mini_realization_copy_document_reinsert BEFORE INSERT ON ledger_realizationdocument WHEN EXISTS(SELECT 1 FROM ledger_realizationillustratedcopy c JOIN ledger_realizationpaper p ON p.id=c.paper_id WHERE p.document_id=NEW.id) BEGIN SELECT RAISE(ABORT,'realization_copy_immutable'); END;","DROP TRIGGER mini_realization_copy_document_reinsert"),
    ]
