from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[("ledger","0020_stamp_assets")]
    operations=[
        migrations.CreateModel(name="RealizationPaper",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("template",models.CharField(max_length=32)),
            ("digest",models.CharField(max_length=64)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("document",models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name="paper",to="ledger.realizationdocument"))]),
        migrations.RunSQL(
            """CREATE TRIGGER mini_realization_paper_insert BEFORE INSERT ON ledger_realizationpaper FOR EACH ROW WHEN NEW.template!='realization-paper-v1' OR length(NEW.digest)!=64 OR NEW.digest GLOB '*[^0-9a-f]*' OR NOT EXISTS(SELECT 1 FROM ledger_realizationdocument d WHERE d.id=NEW.document_id AND d.status='prepared') BEGIN SELECT RAISE(ABORT,'paper_state_invalid'); END;""",
            "DROP TRIGGER mini_realization_paper_insert"),
        migrations.RunSQL("CREATE TRIGGER mini_realization_paper_update BEFORE UPDATE ON ledger_realizationpaper BEGIN SELECT RAISE(ABORT,'paper_immutable'); END;","DROP TRIGGER mini_realization_paper_update"),
        migrations.RunSQL("CREATE TRIGGER mini_realization_paper_delete BEFORE DELETE ON ledger_realizationpaper BEGIN SELECT RAISE(ABORT,'paper_immutable'); END;","DROP TRIGGER mini_realization_paper_delete"),
    ]
