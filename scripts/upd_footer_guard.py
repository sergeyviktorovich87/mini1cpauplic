"""Read-only 0023 forward-only compatibility guard. Only exact known DDL/graph.

Not an installer: caller must stop all writers, hold deploy/updater locks,
verify exact package and image, independently test old executable on the new
graph, and compare fingerprint before/after sole 0023 MigrationExecutor plan.
Never restore a backup over committed data or reverse 0023.
"""
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

NEW = "0023_upd_footer_template"
PRE_DDL = "3f6c89877c23087a201ac54b4db1c02fc0dba58266a5a2ff98ad2d87b73a96e8"
POST_DDL = "cf87048453d684d7338b375262844e4077fa5f9bce3d3dd26b6df7858a6e258b"
PRE_GRAPH = "c295fd6405bb40c75629de59179e71ed30d00b4c503c1f029584523ebc15a307"
POST_GRAPH = "31662dfc32e1b223d52d08df9aace8f3743e67fa1ba28033a2653c12db2e5b1c"
TARGETS = {
    "mini_realization_paper_insert",
    "mini_realization_copy_insert",
    "mini_realization_prepared_insert_conflict",
    "mini_realization_prepared_update_conflict",
}
VAT = {"none", "0", "5", "7", "10", "20", "22"}
DIGEST = re.compile(r"[0-9a-f]{64}", re.ASCII)


def require(condition):
    if not condition:
        raise ValueError("unconfirmed UPD footer state")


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
        require(state in {(PRE_DDL, PRE_GRAPH), (POST_DDL, POST_GRAPH)})
        post = state[0] == POST_DDL
        for (raw,) in c.execute("SELECT data FROM ledger_invoicedraft WHERE issued_invoice_id IS NULL"):
            d = json.loads(raw, object_pairs_hook=unique_pairs)
            require(type(d) is dict and type(d.get("vat")) is str and d["vat"] in VAT)

        has_v2 = False
        for tpl, digest, status, kind in c.execute("""
            SELECT p.template,p.digest,d.status,d.kind FROM ledger_realizationpaper p
            LEFT JOIN ledger_realizationdocument d ON d.id=p.document_id
        """):
            require(valid_digest(digest) and status == "prepared" and kind in ("act", "upd2"))
            if tpl == "realization-paper-v2":
                require(post and kind == "upd2")
                has_v2 = True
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
                require(post and kind == "upd2" and parent == "realization-paper-v2")
                has_v2 = True
            else:
                require(tpl == "realization-copy-v1" and parent == "realization-paper-v1")

        h = hashlib.sha256()
        for row in ddl:
            if row[0] != "trigger" or row[1] not in TARGETS:
                emit(h, row)
        for t in sorted(n for kind, n, _, _ in ddl if kind == "table"):
            emit(h, (t,))
            sql = "SELECT rowid,* FROM " + quote(t)
            params = ()
            if t == "django_migrations":
                sql += " WHERE NOT (app='ledger' AND name=?)"
                params = (NEW,)
            elif t == "sqlite_sequence":
                sql += " WHERE name!='django_migrations'"
            sql += " ORDER BY rowid"
            for row in c.execute(sql, params):
                emit(h, row)
        return ("new-protected" if has_v2 else "new-compatible" if post else "old", h.hexdigest())


def main():
    require(len(sys.argv) == 3)
    state, fingerprint = probe(sys.argv[1])
    mode = sys.argv[2]
    if mode == "old-compatible":
        require(state in ("old", "new-compatible"))
        print("MINI_UPD_FOOTER_OLD_COMPATIBLE", state)
    elif mode == "new-schema":
        require(state in ("new-compatible", "new-protected"))
        print("MINI_UPD_FOOTER_SCHEMA_OK")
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
        print("MINI_UPD_FOOTER_STATE_UNCONFIRMED", file=sys.stderr)
        sys.exit(1)
