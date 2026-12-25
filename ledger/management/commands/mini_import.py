"""Supervised local import; dry-run is default. No HTTP upload yet."""
import json,stat
from pathlib import Path
from uuid import UUID
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand,CommandError
from django.db import IntegrityError,OperationalError
from ledger.models import LegacyImport
from ledger.importer import MAX_BYTES,preview,apply,check_confirmation,Reject
from scripts.backup import snapshot

class Command(BaseCommand):
    help="Check a selected organization in browser JSON (default), or apply explicitly after a private snapshot."
    def add_arguments(self,p):
        p.add_argument("--file",required=True)
        p.add_argument("--source",required=True)
        p.add_argument("--target",required=True)
        p.add_argument("--owner",required=True)
        p.add_argument("--confirm-digest")
        p.add_argument("--expected-revision",type=int)
        p.add_argument("--backup")
    def handle(self,*args,**opts):
        owner=get_user_model().objects.filter(username=opts["owner"],is_active=True).first()
        if not owner:raise CommandError("Active owner required")
        try:
            target=UUID(opts["target"])
            with Path(opts["file"]).open("rb") as f:raw=f.read(MAX_BYTES+1)
            if opts["confirm_digest"] is None:
                if opts["expected_revision"] is not None or opts["backup"]:raise CommandError("Preview does not accept commit parameters")
                r=preview(raw,opts["source"],owner,target)
                self.stdout.write(json.dumps(r,ensure_ascii=False,sort_keys=True));return
            if opts["expected_revision"] is None or opts["backup"] is None:raise CommandError("Commit requires expected revision and private backup path")
            old=LegacyImport.objects.filter(organization_id=target).first()
            if old:
                # The service repeats only an exact import for the still-authorized owner.
                r=apply(raw,opts["source"],owner,target,opts["expected_revision"],opts["confirm_digest"])
                self.stdout.write(json.dumps(r,ensure_ascii=False,sort_keys=True));return
            check=preview(raw,opts["source"],owner,target)
            check_confirmation(raw,opts["source"],owner,target,opts["expected_revision"],opts["confirm_digest"])
            if check["target_revision"]!=opts["expected_revision"]:raise CommandError("Preview changed; repeat dry-run")
            path=Path(opts["backup"]).absolute()
            parent=path.parent.resolve(strict=True)
            if not parent.is_dir() or stat.S_IMODE(parent.stat().st_mode)&0o077:
                raise CommandError("Backup parent must be private (mode 0700)")
            if path.exists() or path.is_symlink():raise CommandError("Backup path already exists")
            source_db=Path(settings.DATABASES["default"]["NAME"])
            if not source_db.is_file():raise CommandError("File-based DB required")
            snapshot(source_db,path)
            r=apply(raw,opts["source"],owner,target,opts["expected_revision"],opts["confirm_digest"])
            self.stdout.write(json.dumps(r,ensure_ascii=False,sort_keys=True))
        except Reject as e:raise CommandError(e.error)
        except (ValueError,OSError,IntegrityError,OperationalError,RuntimeError) as e:
            # Do not log paths, source fields, or raw database exceptions.
            raise CommandError("Import not confirmed. Transaction is all-or-nothing; check backup and retry the exact confirmed command if response was lost") from None
