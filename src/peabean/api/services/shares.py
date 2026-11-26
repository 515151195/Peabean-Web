from datetime import timedelta

from tortoise.transactions import in_transaction

from peabean.api.core.context import ServiceContext
from peabean.api.core.errors import fail
from peabean.api.core.security import hash_token, now, opaque_token
from peabean.api.models import Project, Share, User, Version
from peabean.api.schemas import CopyInput, ShareCreate
from peabean.api.services.access import lock_user, owned_project
from peabean.api.services.artifacts import artifact_response
from peabean.api.services.limits import auth_rate, rate_limit
from peabean.api.services.patterns import public_pattern
from peabean.api.services.projects import copy_into_library


async def create_share(*, project_id: str, body: ShareCreate, context: ServiceContext, user: User):
    await rate_limit(context, "share-create", user.id, limit=30, seconds=3600)
    token = opaque_token()
    async with in_transaction():
        await lock_user(user)
        project = await owned_project(user.id, project_id, lock=True)
        version_id = body.version_id or project.current_version_id
        if not version_id or not await Version.filter(id=version_id, project=project).exists():
            fail(404, "version_not_found", "作品尚无图纸或指定版本不存在")
        if await Share.filter(project=project, revoked=False, expires_at__gt=now()).count() >= 20:
            fail(409, "share_quota", "每个作品最多同时保留 20 条有效分享链接")
        share = await Share.create(
            owner=user,
            project=project,
            version_id=version_id,
            token_hash=hash_token(token),
            expires_at=now() + timedelta(days=body.expires_days),
        )
    return {
        **share_out(share),
        "token": token,
        "url": context.settings.public_url.rstrip("/") + "/api/v1/shared/" + token,
        "message": "链接令牌仅在创建时返回，请妥善保存。分享固定到此版本，不会随作品更新。",
    }


async def list_shares(*, project_id: str, user: User):
    project = await owned_project(user.id, project_id)
    return [share_out(row) for row in await Share.filter(project=project).order_by("-created_at")]


async def revoke_share(*, project_id: str, share_id: str, user: User):
    async with in_transaction():
        await lock_user(user)
        project = await owned_project(user.id, project_id, trash=True)
        if not await Share.filter(id=share_id, project=project, owner=user).update(revoked=True):
            fail(404, "not_found", "分享记录不存在")
    return {"message": "分享链接已撤销"}


async def view_share(*, token: str, context: ServiceContext):
    await auth_rate(context, "share-read", limit=120, seconds=60)
    share, project, version, owner = await active_share(token)
    return {
        "title": project.title,
        "description": project.description,
        "author": owner.nickname,
        "version_number": version.number,
        "expires_at": share.expires_at,
        "pattern": public_pattern(version.pattern),
    }


async def download_shared_file(*, token: str, filename: str, context: ServiceContext):
    await auth_rate(context, "share-download", limit=120, seconds=60)
    _, _, version, _ = await active_share(token)
    return artifact_response(context.storage, version, filename, shared=True)


async def copy_shared(*, token: str, body: CopyInput, context: ServiceContext, user: User):
    await rate_limit(context, "share-copy", user.id, limit=30, seconds=3600)
    share, project, version, _ = await active_share(token)
    return await copy_into_library(
        context, user, version, body, default_title=project.title + "（副本）", share_id=share.id
    )


def share_out(share):
    return {
        "id": share.id,
        "project_id": share.project_id,
        "version_id": share.version_id,
        "expires_at": share.expires_at,
        "revoked": share.revoked,
        "created_at": share.created_at,
    }


async def active_share(token):
    if not 20 <= len(token) <= 100:
        fail(404, "not_found", "分享不存在或已失效")
    share = await Share.get_or_none(token_hash=hash_token(token), revoked=False, expires_at__gt=now())
    if share is None:
        fail(404, "not_found", "分享不存在或已失效")
    owner = await User.get_or_none(id=share.owner_id, is_banned=False, deletion_requested_at=None)
    project = await Project.get_or_none(id=share.project_id, owner_id=share.owner_id, deleted_at=None)
    version = await Version.get_or_none(id=share.version_id, project_id=share.project_id)
    if owner is None or project is None or version is None:
        fail(404, "not_found", "分享不存在或已失效")
    return share, project, version, owner
