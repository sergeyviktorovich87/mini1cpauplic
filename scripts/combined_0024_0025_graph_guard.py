"""Read-only 0024/0025 forward-only compatibility guard. Exact known DDL/graph.

Not an installer: caller must stop all writers, hold deploy/updater locks,
verify exact package and image, independently test old executable on the new
graph, and compare fingerprint before/after exact 0024/0025 MigrationExecutor plan.
Never restore a backup over committed data or reverse either migration.
"""
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

NEW=("0024_invoice_line_classification", "0025_realization_signer_defaults")
GRAPHS={
 ("cf87048453d684d7338b375262844e4077fa5f9bce3d3dd26b6df7858a6e258b","31662dfc32e1b223d52d08df9aace8f3743e67fa1ba28033a2653c12db2e5b1c"):0,
 ("1882bb712c71ced61faf85a0f74d64497051caa2e1becdacceec17c4773a519c","095d158177106d6b733a89e634cf17530c064990f85119188e1a00b5edf180d4"):1,
 ("f3fdebd7f6517ed0a541c2176cd384dbd8d80c6580f6c72915355b01fbabc3ad","f10523f6b48ccc8a09faa099bb6590f09c3960157800ab0b2145e8b6282aaf4f"):2,
}
TABLES={"ledger_invoicelineclassification"}
TRIGGERS={"mini_invoice_kind_delete","mini_invoice_kind_insert","mini_invoice_kind_line_delete","mini_invoice_kind_line_insert_conflict","mini_invoice_kind_line_update_conflict","mini_invoice_kind_update"}
PROFILE="ledger_organizationprofile"
PROFILE_DDL='CREATE TABLE "ledger_organizationprofile" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "data" text NOT NULL CHECK ((JSON_VALID("data") OR "data" IS NULL)), "demo" bool NOT NULL, "organization_id" char(32) NOT NULL UNIQUE REFERENCES "ledger_organization" ("id") DEFERRABLE INITIALLY DEFERRED)'
VAT = {"none", "0", "5", "7", "10", "20", "22"}
DIGEST = re.compile(r"[0-9a-f]{64}", re.ASCII)


def require(condition):
    if not condition:
        raise ValueError("unconfirmed invoice classification/defaults state")


def canonical_sha(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=True,
                                     separators=(",", ":")).encode()).hexdigest()


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def emit(h, row):
    body = repr(tuple(row)).encode("utf-8")
    h.update(len(body).to_bytes(8, "big"))
    h.update(body)


def unique_pairs(items):
    result = {}
    for key, value in items:
        require(key not in result)
        result[key] = value
    return result


def valid_digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def probe(path):
    p = Path(path)
    require(p.is_file() and not p.is_symlink())
    # No immutable=1: committed WAL data must be visible.
    with sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=4) as c:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        require(c.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                and c.execute("PRAGMA foreign_key_check").fetchone() is None)
        ddl = c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
        graph = c.execute("SELECT app,name FROM django_migrations ORDER BY app,name").fetchall()
        state = (canonical_sha(ddl), canonical_sha(graph))
        require(state in GRAPHS)
        stage=GRAPHS[state]
        protected=False
        for (raw,) in c.execute("SELECT data FROM ledger_invoicedraft"):
            doc=json.loads(raw,object_pairs_hook=unique_pairs)
            require(type(doc) is dict and type(doc.get("lines")) is list)
            for line in doc["lines"]:
                require(type(line) is dict)
                fields=set(line)
                if fields != {"name","unit","qty","price"}:
                    require(stage>=1 and {"name","unit","qty","price","kind"}<=fields and fields<={"name","unit","qty","price","kind","code"} and line.get("kind") in ("goods","service") and type(line.get("code","")) is str and len(line.get("code",""))<=30)
                    protected=True
        if stage>=1:
            if c.execute("SELECT EXISTS(SELECT 1 FROM ledger_invoicelineclassification)").fetchone() != (0,) or c.execute("SELECT EXISTS(SELECT 1 FROM sqlite_sequence WHERE name='ledger_invoicelineclassification')").fetchone() != (0,):
                protected=True
        if stage==2:
            for pos,name,authority in c.execute("SELECT realization_seller_position,realization_seller_name,realization_seller_authority FROM ledger_organizationprofile"):
                require(all(type(v) is str and len(v)<=n for v,n in ((pos,90),(name,90),(authority,190))))
                if any((pos,name,authority)):
                    require(bool(pos and name));protected=True
            # New profile API includes realization_defaults in durable operation receipts.
            # Even clearing saved defaults leaves evidence of newer code writing.
            for (raw,) in c.execute("SELECT result FROM ledger_operation"):
                result=json.loads(raw,object_pairs_hook=unique_pairs)
                require(type(result) is dict)
                if "realization_defaults" in result:protected=True
        for (raw,) in c.execute("SELECT data FROM ledger_invoicedraft WHERE issued_invoice_id IS NULL"):
            d = json.loads(raw, object_pairs_hook=unique_pairs)
            require(type(d) is dict and type(d.get("vat")) is str and d["vat"] in VAT)

        for tpl, digest, status, kind in c.execute("""
            SELECT p.template,p.digest,d.status,d.kind FROM ledger_realizationpaper p
            LEFT JOIN ledger_realizationdocument d ON d.id=p.document_id
        """):
            require(valid_digest(digest) and status == "prepared" and kind in ("act", "upd2"))
            if tpl == "realization-paper-v2":
                require(kind == "upd2")
            else:
                require(tpl == "realization-paper-v1")
        for tpl, digest, parent, kind, status, demo, org, stamp, sk, so, sig, gk, go in c.execute("""
            SELECT c.template,c.digest,p.template,d.kind,d.status,json_extract(d.data,'$.demo'),
                   d.organization_id,c.stamp_id,s.kind,s.organization_id,
                   c.signature_id,g.kind,g.organization_id
            FROM ledger_realizationillustratedcopy c
            LEFT JOIN ledger_realizationpaper p ON c.paper_id=p.id
            LEFT JOIN ledger_realizationdocument d ON p.document_id=d.id
            LEFT JOIN ledger_printasset s ON c.stamp_id=s.id
            LEFT JOIN ledger_printasset g ON c.signature_id=g.id
        """):
            require(valid_digest(digest) and status == "prepared" and demo == 0
                    and (stamp is not None or sig is not None)
                    and (stamp is None or (sk == "stamp" and so == org))
                    and (sig is None or (gk == "signature" and go == org)))
            if tpl == "realization-copy-v2":
                require(kind == "upd2" and parent == "realization-paper-v2")
            else:
                require(tpl == "realization-copy-v1" and parent == "realization-paper-v1")

        h = hashlib.sha256()
        for row in ddl:
            if row[2] not in TABLES and row[1] not in TRIGGERS:
                if row[0]=="table" and row[1]==PROFILE and not protected:
                    row=(*row[:3],PROFILE_DDL)
                emit(h, row)
        for t in sorted(n for kind, n, _, _ in ddl if kind == "table"):
            if t in TABLES and not protected:continue
            emit(h, (t,))
            sql = "SELECT rowid,* FROM " + quote(t)
            params = ()
            if t==PROFILE and not protected:sql="SELECT rowid,id,data,demo,organization_id FROM "+quote(t)
            if t == "django_migrations":
                sql += " WHERE NOT (app='ledger' AND name IN (?,?))"
                params = NEW
            elif t == "sqlite_sequence":
                sql += " WHERE name!='django_migrations'"
            sql += " ORDER BY rowid"
            for row in c.execute(sql, params):
                emit(h, row)
        return (("old","mid","new-compatible")[stage] if not protected else ("new-protected" if stage==2 else "partial-protected"), h.hexdigest())


def main():
    require(len(sys.argv) == 3)
    state, fingerprint = probe(sys.argv[1])
    mode = sys.argv[2]
    if mode == "old-compatible":
        require(state in ("old", "mid", "new-compatible"))
        print("MINI_0024_0025_OLD_COMPATIBLE", state)
    elif mode == "new-schema":
        require(state in ("new-compatible", "new-protected"))
        print("MINI_0024_0025_SCHEMA_OK")
    elif mode == "fingerprint":
        print(fingerprint)
    elif mode == "state":
        print(state)
    else:
        require(False)


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, ValueError, TypeError, UnicodeError, OverflowError):
        print("MINI_0024_0025_STATE_UNCONFIRMED", file=sys.stderr)
        sys.exit(1)
