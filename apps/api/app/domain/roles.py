"""Domain roles and permissions (no database or framework imports)."""

from enum import StrEnum

ORGANIZATION_ROLES = ("owner", "admin", "reviewer", "approver", "viewer")
INVITABLE_ROLES = ("admin", "reviewer", "approver", "viewer")


class Permission(StrEnum):
    ORGANIZATION_READ = "organization.read"
    ORGANIZATION_MANAGE = "organization.manage"
    MEMBERS_READ = "members.read"
    MEMBERS_MANAGE = "members.manage"
    DOCUMENTS_UPLOAD = "documents.upload"
    DOCUMENTS_READ = "documents.read"
    DOCUMENTS_EDIT = "documents.edit"
    DOCUMENTS_SUBMIT = "documents.submit"
    DOCUMENTS_DECIDE = "documents.decide"
    DOCUMENTS_PROCESS = "documents.process"
    DOCUMENTS_DELETE = "documents.delete"
    AUDIT_READ = "audit.read"
    INTEGRATIONS_READ = "integrations.read"
    INTEGRATIONS_MANAGE = "integrations.manage"


_ALL_ORGANIZATION_PERMISSIONS = frozenset(
    {
        Permission.ORGANIZATION_READ,
        Permission.ORGANIZATION_MANAGE,
        Permission.MEMBERS_READ,
        Permission.MEMBERS_MANAGE,
        Permission.DOCUMENTS_UPLOAD,
        Permission.DOCUMENTS_READ,
        Permission.DOCUMENTS_EDIT,
        Permission.DOCUMENTS_SUBMIT,
        Permission.DOCUMENTS_DECIDE,
        Permission.DOCUMENTS_PROCESS,
        Permission.DOCUMENTS_DELETE,
        Permission.AUDIT_READ,
        Permission.INTEGRATIONS_READ,
        Permission.INTEGRATIONS_MANAGE,
    }
)

ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "owner": _ALL_ORGANIZATION_PERMISSIONS,
    "admin": _ALL_ORGANIZATION_PERMISSIONS,
    "reviewer": frozenset(
        {
            Permission.ORGANIZATION_READ,
            Permission.MEMBERS_READ,
            Permission.DOCUMENTS_UPLOAD,
            Permission.DOCUMENTS_READ,
            Permission.DOCUMENTS_EDIT,
            Permission.DOCUMENTS_SUBMIT,
            Permission.DOCUMENTS_PROCESS,
            Permission.AUDIT_READ,
        }
    ),
    "approver": frozenset(
        {
            Permission.ORGANIZATION_READ,
            Permission.MEMBERS_READ,
            Permission.DOCUMENTS_UPLOAD,
            Permission.DOCUMENTS_READ,
            Permission.DOCUMENTS_DECIDE,
            Permission.DOCUMENTS_PROCESS,
            Permission.AUDIT_READ,
        }
    ),
    "viewer": frozenset(
        {
            Permission.ORGANIZATION_READ,
            Permission.MEMBERS_READ,
            Permission.DOCUMENTS_READ,
        }
    ),
}


def has_permission(role: str, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())
