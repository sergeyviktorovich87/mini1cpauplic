from django.urls import path
from . import workspace_routes as r
urlpatterns = [
    path("api/v1/workspaces",r.workspaces),
    path("api/v1/workspaces/<uuid:workspace_id>/organizations",r.create_organization),
    path("api/v1/workspaces/<uuid:workspace_id>/members",r.members),
    path("api/v1/workspaces/<uuid:workspace_id>/members/<int:user_id>",r.update_member),
    path("api/v1/workspaces/<uuid:workspace_id>/invites",r.workspace_invites),
    path("api/v1/workspaces/<uuid:workspace_id>/invites/<uuid:invite_id>/revoke",r.workspace_invite_revoke),
    path("api/v1/platform/workspaces",r.platform_workspaces),
    path("api/v1/platform/workspaces/<uuid:workspace_id>",r.platform_workspace_status),
    path("api/v1/platform/workspaces/<uuid:workspace_id>/members",r.platform_workspace_members),
    path("api/v1/platform/invites",r.platform_invites),
    path("api/v1/platform/invites/<uuid:invite_id>/revoke",r.platform_invite_revoke),
    path("api/v1/invitations/preview",r.invitation_preview),
    path("api/v1/invitations/accept",r.invitation_accept),
]
