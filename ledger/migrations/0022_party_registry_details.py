from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[("ledger","0021_realization_paper")]
    operations=[
        migrations.CreateModel(name="PartyRegistryDetails",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("inn",models.CharField(max_length=12)),
            ("kpp",models.CharField(max_length=9,blank=True)),
            ("data",models.JSONField()),
            ("party",models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name="registry_details",to="ledger.party"))
        ])
    ]
