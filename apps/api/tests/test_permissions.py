"""Role and permission matrix unit tests."""

import pytest

from app.domain.roles import ORGANIZATION_ROLES, Permission, has_permission


@pytest.mark.parametrize("role", ["owner", "admin"])
def test_managers_can_manage_organization_and_members(role: str) -> None:
    assert has_permission(role, Permission.ORGANIZATION_READ)
    assert has_permission(role, Permission.ORGANIZATION_MANAGE)
    assert has_permission(role, Permission.MEMBERS_READ)
    assert has_permission(role, Permission.MEMBERS_MANAGE)
    assert has_permission(role, Permission.DOCUMENTS_UPLOAD)
    assert has_permission(role, Permission.DOCUMENTS_READ)
    assert has_permission(role, Permission.DOCUMENTS_DELETE)


@pytest.mark.parametrize("role", ["reviewer", "approver"])
def test_reviewers_and_approvers_can_upload_and_read(role: str) -> None:
    assert has_permission(role, Permission.ORGANIZATION_READ)
    assert has_permission(role, Permission.MEMBERS_READ)
    assert has_permission(role, Permission.DOCUMENTS_UPLOAD)
    assert has_permission(role, Permission.DOCUMENTS_READ)
    assert not has_permission(role, Permission.ORGANIZATION_MANAGE)
    assert not has_permission(role, Permission.MEMBERS_MANAGE)
    assert not has_permission(role, Permission.DOCUMENTS_DELETE)


def test_viewer_is_read_only() -> None:
    assert has_permission("viewer", Permission.ORGANIZATION_READ)
    assert has_permission("viewer", Permission.MEMBERS_READ)
    assert has_permission("viewer", Permission.DOCUMENTS_READ)
    assert not has_permission("viewer", Permission.DOCUMENTS_UPLOAD)
    assert not has_permission("viewer", Permission.ORGANIZATION_MANAGE)
    assert not has_permission("viewer", Permission.MEMBERS_MANAGE)
    assert not has_permission("viewer", Permission.DOCUMENTS_DELETE)


def test_every_defined_role_has_permissions() -> None:
    for role in ORGANIZATION_ROLES:
        assert has_permission(role, Permission.ORGANIZATION_READ)
        assert has_permission(role, Permission.DOCUMENTS_READ)


def test_unknown_role_has_no_permissions() -> None:
    assert not has_permission("intruder", Permission.ORGANIZATION_READ)
    assert not has_permission("", Permission.MEMBERS_READ)
