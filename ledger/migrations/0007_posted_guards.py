from django.db import migrations

def trigger(name, table, event, check):
    return f"""CREATE TRIGGER {name} BEFORE {event} ON {table}
    FOR EACH ROW WHEN {check}
    BEGIN SELECT RAISE(ABORT, 'posted_record_immutable'); END;"""

rules=[
 ("issued_invoice_no_rewrite","ledger_invoice","UPDATE","EXISTS(SELECT 1 FROM ledger_invoicesnapshot s WHERE s.invoice_id=OLD.id) AND (NEW.id != OLD.id OR NEW.organization_id != OLD.organization_id OR NEW.party_id != OLD.party_id OR NEW.buyer_name != OLD.buyer_name OR NEW.number != OLD.number OR NEW.year != OLD.year OR NEW.date != OLD.date OR NEW.due != OLD.due OR NEW.contract != OLD.contract OR NEW.vat != OLD.vat OR NEW.total != OLD.total OR NEW.vat_total != OLD.vat_total OR (NEW.status != OLD.status AND (OLD.status != 'issued' OR NEW.status != 'void' OR EXISTS(SELECT 1 FROM ledger_movement m WHERE m.invoice_id=OLD.id))))"),
 ("issued_line_no_insert","ledger_invoiceline","INSERT","EXISTS(SELECT 1 FROM ledger_invoicesnapshot s WHERE s.invoice_id=NEW.invoice_id)"),
 ("issued_line_no_update","ledger_invoiceline","UPDATE","EXISTS(SELECT 1 FROM ledger_invoicesnapshot s WHERE s.invoice_id=OLD.invoice_id OR s.invoice_id=NEW.invoice_id)"),
 ("movement_no_update","ledger_movement","UPDATE","1=1"),
]
class Migration(migrations.Migration):
    dependencies=[("ledger","0006_record_guards")]
    operations=[migrations.RunSQL(trigger(*rule),f"DROP TRIGGER {rule[0]}") for rule in rules]
