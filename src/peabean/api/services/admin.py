from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from peabean.api.core.errors import fail
from peabean.api.core.security import now
from peabean.api.models import Asset, Audit, Job, MailMessage, Project, Session, Share, User, Version
from peabean.api.schemas import BanInput
from peabean.api.schemas.responses import job_out, page, project_out
from peabean.api.services.access import lock_user


async def list_users(*, user: User, q: str, offset: int, limit: int):
    query = User.all()
    if q:
        query = query.filter(Q(username__icontains=q) | Q(email__icontains=q))
    rows = await query.order_by("-created_at").offset(offset).limit(limit)
    return page(
        [
            {
                "id": row.id,
                "username": row.username,
                "email": row.email,
                "email_verified": row.email_verified,
                "is_admin": row.is_admin,
                "is_banned": row.is_banned,
                "deletion_requested_at": row.deletion_requested_at,
                "used_bytes": row.used_bytes,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        await query.count(),
        offset,
        limit,
    )


async def ban_user(*, user_id: str, body: BanInput, user: User):
    if user_id == user.id:
        fail(400, "cannot_ban_self", "不能封禁自己")
    async with in_transaction():
        await lock_user(user)
        target = await User.filter(id=user_id).select_for_update().first()
        if target is None:
            fail(404, "not_found", "账号不存在")
        if target.is_admin:
            fail(403, "admin_account", "管理员账号只能通过受信任的管理命令调整")
        target.is_banned, target.auth_version = body.banned, target.auth_version + 1
        await target.save(update_fields=["is_banned", "auth_version"])
        await Session.filter(user=target).update(revoked=True)
        if body.banned:
            await Share.filter(owner=target).update(revoked=True)
            await Job.filter(owner=target, status__in=["queued", "running"]).update(
                status="cancelled", error_code="account_banned", error_message="账号已封禁", updated_at=now()
            )
        await Audit.create(
            actor_id=user.id,
            action="ban" if body.banned else "unban",
            target_id=target.id,
            reason=body.reason,
        )
    return {"message": "账号状态已更新"}


async def jobs(*, user: User, status: str | None, offset: int, limit: int):
    query = Job.all()
    if status:
        query = query.filter(status=status)
    return page(
        [
            {**job_out(row), "owner_id": row.owner_id}
            for row in await query.order_by("-created_at").offset(offset).limit(limit)
        ],
        await query.count(),
        offset,
        limit,
    )


async def statistics(*, user: User):
    return {
        "users": await User.all().count(),
        "projects": await Project.filter(deleted_at=None).count(),
        "trashed_projects": await Project.filter(deleted_at__not_isnull=True).count(),
        "assets": await Asset.all().count(),
        "versions": await Version.all().count(),
        "jobs": {
            status: await Job.filter(status=status).count()
            for status in ("queued", "running", "succeeded", "failed", "cancelled")
        },
        "mail_failed": await MailMessage.filter(status="failed").count(),
        "accounted_storage_bytes": sum(await User.all().values_list("used_bytes", flat=True)),
    }


async def audit(*, user: User, offset: int, limit: int):
    rows = await Audit.all().order_by("-created_at").offset(offset).limit(limit)
    return page(
        [
            {
                "id": row.id,
                "actor_id": row.actor_id,
                "action": row.action,
                "target_id": row.target_id,
                "reason": row.reason,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        await Audit.all().count(),
        offset,
        limit,
    )


async def inspect_private(*, project_id: str, user: User, reason: str):
    if not user.can_view_private:
        fail(403, "private_access_required", "当前管理员未被授予私有内容访问权限")
    project = await Project.get_or_none(id=project_id)
    if project is None:
        fail(404, "not_found", "作品不存在")
    await Audit.create(actor_id=user.id, action="inspect_private", target_id=project.id, reason=reason)
    version = (
        await Version.get_or_none(id=project.current_version_id, project=project)
        if project.current_version_id
        else None
    )
    return {"project": project_out(project), "pattern": version.pattern if version else None}
