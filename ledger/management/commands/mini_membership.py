from django.conf import settings
from uuid import UUID
from django.core.management.base import BaseCommand,CommandError
from django.contrib.auth import get_user_model
from django.db import transaction
from ledger.models import Organization,Membership

class Command(BaseCommand):
    help="Explicitly grant/revoke one organization role for an existing active user. Run only as service administrator."
    def add_arguments(self,p):
        p.add_argument("--organization",required=True)
        p.add_argument("--username",required=True)
        p.add_argument("--role",choices=["owner","editor","viewer","revoke"],required=True)
    def handle(self,*args,**opts):
        try:oid=UUID(opts["organization"])
        except (ValueError,TypeError):raise CommandError("Invalid organization UUID")
        with transaction.atomic():
            if settings.WORKSPACES_ENABLED or Organization.objects.filter(workspace__isnull=False).exists():raise CommandError('Legacy command disabled once workspace mapping exists')
            org=Organization.objects.filter(id=oid).first()
            u=get_user_model().objects.filter(username=opts["username"]).first()
            if not org or not u or (not u.is_active and opts["role"]!="revoke"):raise CommandError("Organization and user required")
            old=Membership.objects.filter(organization=org,user=u).first()
            role=opts["role"]
            if old and old.role=="owner" and role!="owner" and not Membership.objects.filter(organization=org,role="owner",user__is_active=True).exclude(user=u).exists():
                raise CommandError("Cannot remove the final active owner")
            if role=="revoke":
                if old:old.delete()
            else:Membership.objects.update_or_create(organization=org,user=u,defaults={"role":role})
            org.revision+=1;org.save(update_fields=["revision"])
        self.stdout.write("MINI_ROLE_UPDATED")
