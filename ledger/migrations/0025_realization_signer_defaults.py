"""Add optional organization-level seller signer defaults, separate from document snapshots."""
from django.db import migrations,models

class Migration(migrations.Migration):
    # Integrates the independently tested invoice classification migration first.
    dependencies=[("ledger","0024_invoice_line_classification")]
    # SQLite's default AddField may remake the table. Use explicit additive SQL
    # with persistent empty DB defaults so an old app can still insert a profile.
    # Forward-only: removal would discard configured signer defaults.
    operations=[migrations.SeparateDatabaseAndState(
        database_operations=[migrations.RunSQL(sql) for sql in (
            'ALTER TABLE "ledger_organizationprofile" ADD COLUMN "realization_seller_position" varchar(90) DEFAULT \'\' NOT NULL',
            'ALTER TABLE "ledger_organizationprofile" ADD COLUMN "realization_seller_name" varchar(90) DEFAULT \'\' NOT NULL',
            'ALTER TABLE "ledger_organizationprofile" ADD COLUMN "realization_seller_authority" varchar(190) DEFAULT \'\' NOT NULL',
        )],
        state_operations=[
            migrations.AddField(model_name="organizationprofile",name="realization_seller_position",field=models.CharField(max_length=90,blank=True,default="",db_default="")),
            migrations.AddField(model_name="organizationprofile",name="realization_seller_name",field=models.CharField(max_length=90,blank=True,default="",db_default="")),
            migrations.AddField(model_name="organizationprofile",name="realization_seller_authority",field=models.CharField(max_length=190,blank=True,default="",db_default="")),
        ],
    )]
