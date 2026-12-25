from django.db import migrations

scope="""NOT EXISTS(SELECT 1 FROM ledger_party p WHERE p.id=NEW.party_id AND p.organization_id=NEW.organization_id)
 OR (NEW.invoice_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM ledger_invoice i WHERE i.id=NEW.invoice_id AND i.organization_id=NEW.organization_id AND i.party_id=NEW.party_id))
 OR NEW.year != CAST(strftime('%Y',NEW.date) AS INTEGER)"""
SQL=[
("mini_realization_insert","INSERT",scope+" OR NEW.status!='draft'"),
("mini_realization_update","UPDATE",scope+" OR NEW.organization_id!=OLD.organization_id OR NEW.id!=OLD.id OR OLD.status='prepared'"),
("mini_realization_delete","DELETE","OLD.status='prepared'"),
]
class Migration(migrations.Migration):
 dependencies=[("ledger","0018_realization_document")]
 operations=[migrations.RunSQL(f"CREATE TRIGGER {name} BEFORE {event} ON ledger_realizationdocument FOR EACH ROW WHEN {cond} BEGIN SELECT RAISE(ABORT, 'realization_scope_or_immutable'); END;",f"DROP TRIGGER {name}") for name,event,cond in SQL]
