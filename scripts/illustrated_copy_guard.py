"""Read-only .31/.32 state guard and pre/post additive migration fingerprint.

Only exact 0022 is recognized. New copies are never safe for an old app.
No schema mutation, data output, repair, reversal or restoration.
"""
import hashlib,json,sqlite3,sys
from pathlib import Path
from paper_rollback_guard import NEW as PAPER, TABLE as PAPER_TABLE, TRIGGERS as PAPER_TRIGGERS, EXPECTED, REQUIRED, DOC_TABLES, WORKSPACE_TABLES, PRIOR_TRIGGERS, OLD_VAT, unique_object

NEW="0022_realization_illustrated_copy"
TABLE="ledger_realizationillustratedcopy"
NEW_DDL_SHA="68e6371a14a8ad2d48c38edcca6b142407c660267705fae20209d4a84a0b5960"
def require(condition):
    if not condition:raise ValueError("unconfirmed illustrated-copy state")
def quote(name):return '"'+name.replace('"','""')+'"'
def emit_hash(h,row):
    # Length-framed Python SQLite value repr is deterministic for this process,
    # including bytes and NULL. Only hash leaves the guard, never a row.
    b=repr(tuple(row)).encode("utf-8")
    h.update(len(b).to_bytes(8,"big"));h.update(b)
def probe(path):
    p=Path(path);require(p.is_file() and not p.is_symlink())
    with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=4) as c:
        c.execute("PRAGMA query_only=ON");c.execute("BEGIN")
        require(c.execute("PRAGMA integrity_check").fetchall()==[("ok",)] and c.execute("PRAGMA foreign_key_check").fetchone() is None)
        entities=c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
        tables={name for kind,name,_,_ in entities if kind=="table"}
        triggers={name for kind,name,_,_ in entities if kind=="trigger"}
        require((REQUIRED|DOC_TABLES|WORKSPACE_TABLES|{PAPER_TABLE})<=tables and (PRIOR_TRIGGERS|PAPER_TRIGGERS)<=triggers)
        old=c.execute("SELECT name FROM django_migrations WHERE app='ledger'").fetchall()
        migrations={x[0] for x in old};require(len(migrations)==len(old))
        base=EXPECTED|{PAPER}
        require(migrations in (base,base|{NEW}))
        new=NEW in migrations
        ddl=[r for r in entities if r[2]==TABLE or r[1].startswith("mini_realization_copy_")]
        if new:
            require(TABLE in tables)
            require(hashlib.sha256(json.dumps(ddl,ensure_ascii=True,separators=(",",":")).encode()).hexdigest()==NEW_DDL_SHA)
            populated=bool(c.execute("SELECT EXISTS(SELECT 1 FROM "+quote(TABLE)+")").fetchone()[0])
        else:
            require(not ddl)
            populated=False
        for (raw,) in c.execute("SELECT data FROM ledger_invoicedraft WHERE issued_invoice_id IS NULL"):
            d=json.loads(raw,object_pairs_hook=unique_object)
            require(type(d)==dict and type(d.get("vat"))==str and d["vat"] in OLD_VAT|{"20"})
        h=hashlib.sha256()
        for row in entities:
            if row not in ddl:emit_hash(h,row)
        for t in sorted(tables-{TABLE}):
            emit_hash(h,(t,))
            sql="SELECT * FROM "+quote(t)
            if t=="django_migrations":
                sql+=" WHERE NOT (app='ledger' AND name=?) ORDER BY rowid";params=(NEW,)
            elif t=="sqlite_sequence":
                # Only this metadata counter can advance for the new migration.
                sql+=" WHERE name NOT IN ('django_migrations',?) ORDER BY rowid";params=(TABLE,)
            else:sql+=" ORDER BY rowid";params=()
            for row in c.execute(sql,params):emit_hash(h,row)
        return ("new-protected" if populated else "new-empty" if new else "old",h.hexdigest())

def main():
    if len(sys.argv)!=3:raise ValueError("usage: illustrated_copy_guard.py DB old-compatible|new-schema|fingerprint")
    state,fp=probe(sys.argv[1]);mode=sys.argv[2]
    if mode=="old-compatible":require(state in ("old","new-empty"));print("MINI_ILLUSTRATED_OLD_COMPATIBLE",state)
    elif mode=="new-schema":require(state in ("new-empty","new-protected"));print("MINI_ILLUSTRATED_SCHEMA_OK")
    elif mode=="fingerprint":print(fp)
    elif mode=="state":print(state)
    else:raise ValueError("invalid mode")

if __name__=="__main__":
    try:main()
    except (OSError,ValueError,TypeError,sqlite3.Error):
        print("MINI_ILLUSTRATED_STATE_UNCONFIRMED",file=sys.stderr);sys.exit(1)
