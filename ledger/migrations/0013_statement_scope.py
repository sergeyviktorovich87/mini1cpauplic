from django.db import migrations
SQL=[
("mini_statement_insert","INSERT","NOT EXISTS(SELECT 1 FROM ledger_party p WHERE p.id=NEW.party_id AND p.organization_id=NEW.organization_id) OR NEW.year != CAST(strftime('%Y', NEW.date) AS INTEGER)"),
("mini_statement_update","UPDATE","NEW.organization_id != OLD.organization_id OR NOT EXISTS(SELECT 1 FROM ledger_party p WHERE p.id=NEW.party_id AND p.organization_id=NEW.organization_id) OR NEW.year != CAST(strftime('%Y',NEW.date) AS INTEGER)"),
]
class Migration(migrations.Migration):
 dependencies=[("ledger","0012_documentsequence")]
 operations=[migrations.RunSQL(f"CREATE TRIGGER {name} BEFORE {event} ON ledger_statementdocument FOR EACH ROW WHEN {cond} BEGIN SELECT RAISE(ABORT, 'statement_scope'); END;",f"DROP TRIGGER {name}") for name,event,cond in SQL]
