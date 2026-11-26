"""在事务中使用的所有权、配额与版本检查。统一先锁用户，再锁作品。"""

from peabean.api.core.errors import fail
from peabean.api.models import Folder, Project, Tag, User


async def lock_user(user_or_id):
    identity = user_or_id if isinstance(user_or_id, str) else user_or_id.id
    user = await User.filter(id=identity).select_for_update().first()
    if user is None or user.is_banned or user.deletion_requested_at:
        fail(403, "account_unavailable", "账号不可用")
    if not isinstance(user_or_id, str) and user.auth_version != user_or_id.auth_version:
        fail(401, "credentials_changed", "登录凭据已变化，请重新登录")
    return user


async def owned_project(owner_id, project_id, *, trash=False, lock=False):
    query = Project.filter(id=project_id, owner_id=owner_id)
    if not trash:
        query = query.filter(deleted_at=None)
    if lock:
        query = query.select_for_update()
    row = await query.first()
    if row is None:
        fail(404, "not_found", "作品不存在")
    return row


def check_revision(project, expected):
    if project.revision != expected:
        fail(409, "revision_conflict", f"作品已更新，当前 revision={project.revision}；请重新读取后保存")


async def validate_classification(owner_id, folder_id, tag_ids):
    if folder_id is not None and not await Folder.filter(id=folder_id, owner_id=owner_id).exists():
        fail(404, "folder_not_found", "文件夹不存在")
    unique = list(dict.fromkeys(tag_ids))
    if len(unique) > 20 or await Tag.filter(id__in=unique, owner_id=owner_id).count() != len(unique):
        fail(422, "invalid_tags", "标签不存在、属于其他用户或数量超过 20")
    return unique


def reserve_bytes(user, settings, amount):
    if user.used_bytes + amount > settings.storage_quota_bytes:
        fail(409, "storage_quota", "个人存储空间不足，请清理作品或原图")
    user.used_bytes = max(0, user.used_bytes + amount)


async def project_capacity(user_id, settings):
    if await Project.filter(owner_id=user_id).count() >= settings.max_projects:
        fail(409, "project_quota", "作品数量达到上限；回收站中的作品也计入，请清理后重试")
