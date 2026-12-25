from django.conf import settings
from .models import Membership, Organization, WorkspaceMembership, PlatformAdministrator

def effective_memberships(user):
    if not getattr(user,'is_authenticated',False):return Membership.objects.none()
    q=Membership.objects.filter(user_id=user.pk,user__is_active=True)
    if not settings.WORKSPACES_ENABLED:return q.filter(organization__workspace__isnull=True)
    q=q.filter(organization__workspace__active=True,organization__workspace__members__user_id=user.pk,organization__workspace__members__active=True)
    if platform_admin(user):q=q.filter(organization__workspace__owner_id=user.pk)
    return q

def member_org(user,org_id):
    return Organization.objects.filter(id=org_id,id__in=effective_memberships(user).values('organization_id')).first()

def access(user,org,roles):
    return effective_memberships(user).filter(organization_id=org.pk,role__in=roles).exists()

def effective_workspace_memberships(user):
    if not settings.WORKSPACES_ENABLED or not getattr(user,'is_authenticated',False):return WorkspaceMembership.objects.none()
    q=WorkspaceMembership.objects.filter(user_id=user.pk,user__is_active=True,active=True,workspace__active=True)
    if platform_admin(user):q=q.filter(workspace__owner_id=user.pk)
    return q

def workspace_owner(user,workspace):
    return effective_workspace_memberships(user).filter(workspace_id=workspace.pk,role='owner',workspace__owner_id=user.pk).exists()

def platform_admin(user):
    return bool(settings.WORKSPACES_ENABLED and getattr(user,'is_authenticated',False) and PlatformAdministrator.objects.filter(user_id=user.pk,user__is_active=True).exists())
