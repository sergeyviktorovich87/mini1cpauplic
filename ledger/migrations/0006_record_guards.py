from django.db import migrations

def trigger(name, table, event, check):
    return f"""CREATE TRIGGER {name} BEFORE {event} ON {table}
    FOR EACH ROW WHEN {check}
    BEGIN SELECT RAISE(ABORT, 'financial_record_scope_or_immutability'); END;"""

rules=[
 ("draft_scope_insert","ledger_invoicedraft","INSERT","NOT EXISTS(SELECT 1 FROM ledger_party p WHERE p.id=NEW.party_id AND p.organization_id=NEW.organization_id) OR NEW.issued_invoice_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM ledger_invoice i WHERE i.id=NEW.issued_invoice_id AND i.organization_id=NEW.organization_id AND i.party_id=NEW.party_id)"),
 ("draft_scope_update","ledger_invoicedraft","UPDATE","NEW.organization_id != OLD.organization_id OR OLD.issued_invoice_id IS NOT NULL OR NOT EXISTS(SELECT 1 FROM ledger_party p WHERE p.id=NEW.party_id AND p.organization_id=NEW.organization_id) OR NEW.issued_invoice_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM ledger_invoice i WHERE i.id=NEW.issued_invoice_id AND i.organization_id=NEW.organization_id AND i.party_id=NEW.party_id)"),
 ("snapshot_no_update","ledger_invoicesnapshot","UPDATE","1=1"),
 ("catalog_no_reassign","ledger_catalogitem","UPDATE","NEW.organization_id != OLD.organization_id"),
]
class Migration(migrations.Migration):
    dependencies=[("ledger","0005_catalogitem_invoicedraft_invoicesnapshot_and_more")]
    operations=[migrations.RunSQL(trigger(*rule),f"DROP TRIGGER {rule[0]}") for rule in rules]
