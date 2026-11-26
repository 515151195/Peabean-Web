def user_out(user):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "nickname": user.nickname,
        "bio": user.bio,
        "avatar_url": "/api/v1/users/me/avatar" if user.avatar_key else None,
        "email_verified": user.email_verified,
        "is_admin": user.is_admin,
        "created_at": user.created_at,
    }


def project_out(project):
    return {
        "id": project.id,
        "title": project.title,
        "description": project.description,
        "folder_id": project.folder_id,
        "tag_ids": project.tag_ids,
        "favorite": project.favorite,
        "revision": project.revision,
        "current_version_id": project.current_version_id,
        "deleted_at": project.deleted_at,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
    }


def version_out(version):
    return {
        "id": version.id,
        "project_id": version.project_id,
        "number": version.number,
        "kind": version.kind,
        "asset_id": version.asset_id,
        "created_at": version.created_at,
        "grid": {k: version.pattern["grid"][k] for k in ("width", "height")},
        "statistics": version.pattern["statistics"],
        "settings": version.pattern["settings"],
    }


def job_out(job):
    return {
        key: getattr(job, key)
        for key in (
            "id",
            "project_id",
            "asset_id",
            "base_revision",
            "status",
            "progress",
            "attempts",
            "result_version_id",
            "error_code",
            "error_message",
            "created_at",
            "updated_at",
        )
    }


def page(items, total, offset, limit):
    return {"items": items, "total": total, "offset": offset, "limit": limit}
