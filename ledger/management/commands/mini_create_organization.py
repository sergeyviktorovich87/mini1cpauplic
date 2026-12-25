from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.contrib.auth import get_user_model
from django.db import transaction
from ledger.models import Organization,Membership

class Command(BaseCommand):
    help="Create a new empty organization for an existing active user (no implicit global access)."
    def add_arguments(self,p):
        p.add_argument("--name",required=True)
        p.add_argument("--owner",required=True)
    def handle(self,*args,**opts):
        name=opts["name"].strip()
        if not name or len(name)>150 or any(ord(c)<32 for c in name):raise CommandError("Invalid organization name")
        with transaction.atomic():
            if settings.WORKSPACES_ENABLED or Organization.objects.filter(workspace__isnull=False).exists():raise CommandError('Legacy command disabled once workspace mapping exists')
            u=get_user_model().objects.filter(username=opts["owner"],is_active=True).first()
            if not u:raise CommandError("Active user required; create via Django management first")
            org=Organization.objects.create(name=name)
            Membership.objects.create(organization=org,user=u,role="owner")
        self.stdout.write(str(org.id))
