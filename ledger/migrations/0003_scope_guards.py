from django.db import migrations

def trigger(name, table, event, check):
    return f"""CREATE TRIGGER {name} BEFORE {event} ON {table}
    FOR EACH ROW WHEN {check}
    BEGIN SELECT RAISE(ABORT, 'financial_scope_mismatch'); END;"""

rules=[
 ("invoice_scope_insert","ledger_invoice","INSERT","NOT EXISTS (SELECT 1 FROM ledger_party p WHERE p.id=NEW.party_id AND p.organization_id=NEW.organization_id) OR CAST(strftime('%Y', NEW.date) AS INTEGER) != NEW.year"),
 ("invoice_scope_update","ledger_invoice","UPDATE","NOT EXISTS (SELECT 1 FROM ledger_party p WHERE p.id=NEW.party_id AND p.organization_id=NEW.organization_id) OR CAST(strftime('%Y', NEW.date) AS INTEGER) != NEW.year OR NEW.party_id != OLD.party_id OR NEW.organization_id != OLD.organization_id"),
 ("movement_scope_insert","ledger_movement","INSERT","NEW.invoice_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM ledger_invoice i WHERE i.id=NEW.invoice_id AND i.party_id=NEW.party_id AND i.status='issued' AND i.contract=NEW.contract)"),
 ("movement_scope_update","ledger_movement","UPDATE","NEW.party_id != OLD.party_id OR COALESCE(NEW.invoice_id,'') != COALESCE(OLD.invoice_id,'') OR NEW.invoice_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM ledger_invoice i WHERE i.id=NEW.invoice_id AND i.party_id=NEW.party_id AND i.status='issued' AND i.contract=NEW.contract)"),
 ("party_scope_update","ledger_party","UPDATE","NEW.organization_id != OLD.organization_id"),
]
class Migration(migrations.Migration):
    dependencies=[("ledger","0002_invoice_invoiceline_movement_and_more")]
    operations=[migrations.RunSQL(trigger(*rule),f"DROP TRIGGER {rule[0]}") for rule in rules]
