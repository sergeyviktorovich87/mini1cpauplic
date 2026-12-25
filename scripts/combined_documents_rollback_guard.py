"""Read-only, fail-closed eligibility check for exact pre-documents alpha11.

Run against a verified backup and again with all application writers stopped.
No data or schema changes; this is not an installer. Required workspace guard
remains independent. Only untouched, exact additive schemas can serve alpha11.
"""
import json, sqlite3, sys
from pathlib import Path

NEW = ("0018_realization_document", "0019_realization_guards", "0020_stamp_assets")
ALPHA11 = {'0010_legacyimport_demo_and_more', '0004_loginwindow', '0012_documentsequence', '0014_alter_invoiceprintmeta_template', '0002_invoice_invoiceline_movement_and_more', '0015_passkeyaccount_passkey_passkeychallenge', '0006_record_guards', '0016_workspace_scope', '0003_scope_guards', '0017_workspaceinvite', '0013_statement_scope', '0007_posted_guards', '0011_invoiceprintmeta_statementdocument', '0001_initial', '0005_catalogitem_invoicedraft_invoicesnapshot_and_more', '0009_alter_legacyimport_digest', '0008_invoicememo_legacyimport_legacyidentity'}
REQUIRED = {"ledger_organization", "ledger_invoice", "ledger_invoicedraft", "django_migrations"}
DOC_TABLES = {"ledger_realizationdocument", "ledger_printasset", "ledger_invoiceprintassets"}
TRIGGERS = {"mini_realization_insert", "mini_realization_update", "mini_realization_delete",
            "printasset_immutable", "printasset_scope", "invoiceprintasset_immutable", "invoiceprintasset_no_delete"}
WORKSPACE_TABLES = {"ledger_workspace", "ledger_workspacemembership", "ledger_platformadministrator",
                    "ledger_workspaceinvite", "ledger_workspaceorganizationoperation"}

def inspect_state(path, *, inspect_documents_only=False):
    p = Path(path)
    if not p.is_file() or p.is_symlink():
        return "unknown"
    try:
        # Never use immutable=1: it can omit committed WAL transactions!
        with sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=4) as c:
            c.execute("PRAGMA query_only=ON")
            c.execute("BEGIN")
            entities = list(c.execute("SELECT type,name FROM sqlite_master"))
            tables = {n for t,n in entities if t == "table"}
            triggers = {n for t,n in entities if t == "trigger"}
            if not REQUIRED | WORKSPACE_TABLES <= tables:
                return "unknown"
            migrations = {x[0] for x in c.execute("SELECT name FROM django_migrations WHERE app='ledger'")}
            if migrations not in (ALPHA11, ALPHA11 | set(NEW)):
                return "unknown"
            subsequent = migrations - ALPHA11
            if subsequent not in (set(), set(NEW)):
                return "unknown"
            if (tables & DOC_TABLES) != (DOC_TABLES if subsequent else set()):
                return "unknown"
            if (triggers & TRIGGERS) != (TRIGGERS if subsequent else set()):
                return "unknown"
            if c.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or c.execute("PRAGMA foreign_key_check").fetchone():
                return "unknown"
            if not inspect_documents_only and c.execute("SELECT EXISTS(SELECT 1 FROM ledger_organization WHERE workspace_id IS NOT NULL)").fetchone()[0]:
                return "protected"
            for table in (set() if inspect_documents_only else WORKSPACE_TABLES) | (DOC_TABLES & tables):
                if c.execute('SELECT EXISTS(SELECT 1 FROM "'+table+'")').fetchone()[0]:
                    return "protected"
            for (raw,) in c.execute("SELECT data FROM ledger_invoicedraft"):
                d = json.loads(raw)
                if type(d) is not dict:
                    return "unknown"
                # A nonempty reference, even if stale or orphaned, is data.
                if type(d.get("print_assets", {})) is not dict:
                    return "unknown"
                if d.get("print_assets"):
                    return "protected"
            return "safe"
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return "unknown"

def safe_to_serve_alpha11(path, *, inspect_documents_only=False):
    return inspect_state(path,inspect_documents_only=inspect_documents_only)=="safe"

if __name__ == "__main__":
    # This optional inspection can only decide whether to STOP a legacy app.
    # It never authorizes rollback; full mode and workspace guard are mandatory.
    inspection=len(sys.argv)==3 and sys.argv[1]=="--inspect-documents-only"
    state=inspect_state(sys.argv[-1],inspect_documents_only=inspection) if len(sys.argv)==2 or inspection else "unknown"
    if state!="safe":
        print("MINI_COMBINED_DOCUMENTS_ROLLBACK_BLOCKED", file=sys.stderr)
        if inspection and state=="protected":
            print("MINI_CONFIRMED_DOCUMENT_STATE",file=sys.stderr)
            sys.exit(3)
        sys.exit(1)
    print("MINI_DOCUMENTS_ONLY_INSPECTION_SAFE" if inspection else "MINI_COMBINED_DOCUMENTS_ROLLBACK_SAFE")
