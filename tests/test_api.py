import re
from datetime import timedelta
from io import BytesIO
from urllib.parse import parse_qs, urlparse

import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from PIL import Image
from pydantic import ValidationError

from peabean.api.core.config import Settings
from peabean.api.core.security import hash_token, now
from peabean.api.infrastructure.mail import deliver_mail
from peabean.api.main import create_app
from peabean.api.models import ActionToken, Asset, Audit, Job, MailMessage, Project, User, Version
from peabean.api.workers.conversion import recover_jobs, run_job
from peabean.api.workers.maintenance import cleanup

PASSWORD = "test-password-123"


def image_bytes():
    image = Image.new("RGBA", (12, 8), (255, 0, 0, 255))
    image.putpixel((0, 0), (255, 255, 255, 0))
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


async def mail_token(email):
    message = await MailMessage.filter(recipient=email).order_by("-created_at").first()
    url = re.search(r"https?://\S+", message.body).group(0)
    return parse_qs(urlparse(url).query)["token"][0]


@pytest_asyncio.fixture
async def api(tmp_path):
    settings = Settings(
        _env_file=None,
        environment="test",
        task_backend="manual",
        data_dir=tmp_path,
        database_url=f"sqlite://{tmp_path}/test.sqlite3",
        secret_key="s" * 48,
    )
    app = create_app(settings)
    async with LifespanManager(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, app


async def account(client, name="alice", *, verified=True, admin=False):
    email = f"{name}@example.com"
    registered = await client.post(
        "/api/v1/auth/register", json={"username": name, "email": email, "password": PASSWORD}
    )
    assert registered.status_code == 201, registered.text
    if verified:
        response = await client.post("/api/v1/auth/verify-email", json={"token": await mail_token(email)})
        assert response.status_code == 200, response.text
    user = await User.get(username=name)
    if admin:
        user.is_admin = True
        await user.save(update_fields=["is_admin"])
    login = await client.post("/api/v1/auth/login", json={"account": name, "password": PASSWORD})
    assert login.status_code == 200, login.text
    tokens = login.json()
    return user, {"Authorization": f"Bearer {tokens['access_token']}"}, tokens


async def project_with_version(client, app, headers, *, title="测试作品"):
    upload = await client.post(
        "/api/v1/assets", headers=headers, files={"file": ("中文 原图.png", image_bytes(), "image/png")}
    )
    assert upload.status_code == 201, upload.text
    project = await client.post("/api/v1/projects", headers=headers, json={"title": title})
    assert project.status_code == 201, project.text
    p = project.json()
    conversion = await client.post(
        f"/api/v1/projects/{p['id']}/conversions",
        headers=headers,
        json={"asset_id": upload.json()["id"], "expected_revision": 0, "options": {"width": 12}},
    )
    assert conversion.status_code == 202, conversion.text
    await run_job(app.state.settings, app.state.storage, conversion.json()["id"])
    job = await Job.get(id=conversion.json()["id"])
    assert job.status == "succeeded", (job.error_code, job.error_message)
    current = (await client.get(f"/api/v1/projects/{p['id']}", headers=headers)).json()
    version = await Version.get(id=current["current_version_id"])
    return current, version, upload.json(), job


async def test_registration_verification_and_private_gate(api):
    client, app = api
    assert (await client.get("/api/v1/projects")).status_code == 401
    user, headers, _ = await account(client, verified=False)
    assert (await client.get("/api/v1/projects", headers=headers)).status_code == 403
    token = await mail_token(user.email)
    assert not await ActionToken.filter(token_hash=token).exists()
    assert await ActionToken.filter(token_hash=hash_token(token)).exists()
    response = await client.get(f"/api/v1/auth/action?purpose=verify&token={token}")
    assert response.status_code == 200
    assert not (await User.get(id=user.id)).email_verified  # 链接预取不消耗 token。
    assert (await client.post("/api/v1/auth/verify-email", json={"token": token})).status_code == 200
    assert (await client.post("/api/v1/auth/verify-email", json={"token": token})).status_code == 400
    assert (await client.get("/api/v1/projects", headers=headers)).status_code == 200


async def test_refresh_rotation_logout_and_swagger(api):
    client, _ = api
    _, headers, tokens = await account(client)
    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    ).status_code == 401
    assert (await client.post("/api/v1/auth/logout", headers=headers)).status_code == 200
    assert (await client.get("/api/v1/users/me", headers=headers)).status_code == 401
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": refreshed.json()["refresh_token"]})
    ).status_code == 401
    swagger = await client.post(
        "/api/v1/auth/token", data={"username": "alice@example.com", "password": PASSWORD}
    )
    assert swagger.status_code == 200


async def test_password_reset_revokes_sessions_and_token_replay(api):
    client, _ = api
    user, headers, tokens = await account(client)
    response = await client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    absent = await client.post("/api/v1/auth/forgot-password", json={"email": "absent@example.com"})
    assert response.json() == absent.json()
    token = await mail_token(user.email)
    reset = {"token": token, "new_password": "changed-password-123"}
    assert (await client.post("/api/v1/auth/reset-password", json=reset)).status_code == 200
    assert (await client.get("/api/v1/users/me", headers=headers)).status_code == 401
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    ).status_code == 401
    assert (await client.post("/api/v1/auth/reset-password", json=reset)).status_code == 400
    assert (
        await client.post("/api/v1/auth/login", json={"account": "alice", "password": reset["new_password"]})
    ).status_code == 200


async def test_profile_password_and_email_change(api):
    client, _ = api
    user, headers, _ = await account(client)
    patch = await client.patch(
        "/api/v1/users/me", headers=headers, json={"nickname": "小豆", "bio": "我的拼豆仓库"}
    )
    assert patch.json()["nickname"] == "小豆"
    assert "password_hash" not in patch.json()
    requested = await client.post(
        "/api/v1/users/me/email",
        headers=headers,
        json={"email": "new@example.com", "current_password": PASSWORD},
    )
    assert requested.status_code == 200
    assert (await User.get(id=user.id)).email == "alice@example.com"
    token = await mail_token("new@example.com")
    assert (await client.post("/api/v1/auth/confirm-email-change", json={"token": token})).status_code == 200
    assert (await User.get(id=user.id)).email == "new@example.com"
    assert (await client.get("/api/v1/users/me", headers=headers)).status_code == 401
    login = await client.post("/api/v1/auth/login", json={"account": "new@example.com", "password": PASSWORD})
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    change = await client.post(
        "/api/v1/users/me/password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "new-password-456"},
    )
    assert change.status_code == 200
    assert (await client.get("/api/v1/users/me", headers=headers)).status_code == 401


async def test_duplicate_accounts_and_redacted_validation(api):
    client, _ = api
    await account(client)
    duplicate = await client.post(
        "/api/v1/auth/register",
        json={"username": "ALICE", "email": "other@example.com", "password": PASSWORD},
    )
    assert duplicate.status_code == 409
    invalid = await client.post(
        "/api/v1/auth/register", json={"username": "other", "email": "bad", "password": "secret"}
    )
    assert invalid.status_code == 422
    assert "secret" not in invalid.text
    assert "input" not in invalid.text


async def test_conversion_ownership_and_artifact_counts(api):
    client, app = api
    _, alice, _ = await account(client)
    _, bob, _ = await account(client, "bob")
    project, version, asset, job = await project_with_version(client, app, alice)
    assert version.pattern["source"]["filename"] == "中文 原图.png"
    assert version.pattern["grid"]["width"] == 12
    assert version.pattern["statistics"]["bead_count"] == 95
    for url in (
        f"/api/v1/projects/{project['id']}",
        f"/api/v1/assets/{asset['id']}",
        f"/api/v1/jobs/{job.id}",
        f"/api/v1/projects/{project['id']}/versions/{version.id}",
    ):
        assert (await client.get(url, headers=bob)).status_code == 404
    json_file = await client.get(
        f"/api/v1/projects/{project['id']}/versions/{version.id}/files/pattern.json", headers=alice
    )
    assert json_file.json() == version.pattern
    png = await client.get(
        f"/api/v1/projects/{project['id']}/versions/{version.id}/files/grid.png", headers=alice
    )
    assert png.status_code == 200 and png.content.startswith(b"\x89PNG")
    quota = (await client.get("/api/v1/users/me/quota", headers=alice)).json()
    assert quota["storage_bytes"]["used"] == (await Asset.get(id=asset["id"])).size + version.storage_bytes


async def test_conversion_idempotency_and_duplicate_worker(api):
    client, app = api
    _, headers, _ = await account(client)
    upload = (
        await client.post(
            "/api/v1/assets", headers=headers, files={"file": ("demo.png", image_bytes(), "image/png")}
        )
    ).json()
    project = (await client.post("/api/v1/projects", headers=headers, json={"title": "一次生成"})).json()
    url = f"/api/v1/projects/{project['id']}/conversions"
    body = {"asset_id": upload["id"], "expected_revision": 0, "options": {"width": 12}}
    request_headers = {**headers, "Idempotency-Key": "same-request"}
    first = await client.post(url, headers=request_headers, json=body)
    second = await client.post(url, headers=request_headers, json=body)
    assert first.status_code == second.status_code == 202
    assert first.json()["id"] == second.json()["id"]
    conflict = await client.post(url, headers=request_headers, json={**body, "options": {"width": 6}})
    assert conflict.status_code == 409
    await run_job(app.state.settings, app.state.storage, first.json()["id"])
    await run_job(app.state.settings, app.state.storage, first.json()["id"])
    assert await Version.filter(project_id=project["id"]).count() == 1


async def test_manual_grid_saves_recompute_and_conflict(api):
    client, app = api
    _, headers, _ = await account(client)
    project, version, _, _ = await project_with_version(client, app, headers)
    cells = [[None for _ in row] for row in version.pattern["grid"]["cells"]]
    cells[0][0] = "H1"
    body = {"expected_revision": project["revision"], "base_version_id": version.id, "cells": cells}
    url = f"/api/v1/projects/{project['id']}/versions"
    saved = await client.post(url, headers=headers, json=body)
    assert saved.status_code == 201, saved.text
    assert saved.json()["version"]["statistics"]["bead_count"] == 1
    assert saved.json()["version"]["statistics"]["materials"][0]["code"] == "H1"
    assert (await client.post(url, headers=headers, json=body)).status_code == 409
    body["expected_revision"] = saved.json()["project"]["revision"]
    body["cells"][0][0] = "NOT_A_COLOR"
    assert (await client.post(url, headers=headers, json=body)).status_code == 422
    assert await Version.filter(project_id=project["id"]).count() == 2


async def test_folder_tags_search_and_delete_to_root(api):
    client, _ = api
    _, headers, _ = await account(client)
    folder = (await client.post("/api/v1/folders", headers=headers, json={"name": "头像"})).json()
    tag = (await client.post("/api/v1/tags", headers=headers, json={"name": "待拼"})).json()
    project = (
        await client.post(
            "/api/v1/projects",
            headers=headers,
            json={"title": "红色头像", "folder_id": folder["id"], "tag_ids": [tag["id"]]},
        )
    ).json()
    patched = await client.patch(
        f"/api/v1/projects/{project['id']}", headers=headers, json={"expected_revision": 0, "favorite": True}
    )
    assert patched.status_code == 200
    rows = (
        await client.get(
            "/api/v1/projects", headers=headers, params={"q": "红色", "favorite": True, "tag_id": tag["id"]}
        )
    ).json()
    assert rows["total"] == 1
    assert (await client.delete(f"/api/v1/folders/{folder['id']}", headers=headers)).status_code == 200
    assert (await client.delete(f"/api/v1/tags/{tag['id']}", headers=headers)).status_code == 200
    current = (await client.get(f"/api/v1/projects/{project['id']}", headers=headers)).json()
    assert current["folder_id"] is None and current["tag_ids"] == []


async def test_other_users_classification_rejected(api):
    client, _ = api
    _, alice, _ = await account(client)
    _, bob, _ = await account(client, "bob")
    folder = (await client.post("/api/v1/folders", headers=alice, json={"name": "私有"})).json()
    tag = (await client.post("/api/v1/tags", headers=alice, json={"name": "私有"})).json()
    assert (
        await client.post("/api/v1/projects", headers=bob, json={"title": "other", "folder_id": folder["id"]})
    ).status_code == 404
    assert (
        await client.post("/api/v1/projects", headers=bob, json={"title": "other", "tag_ids": [tag["id"]]})
    ).status_code == 422


async def test_share_pinned_sanitized_and_revocable(api):
    client, app = api
    _, headers, _ = await account(client)
    _, bob, _ = await account(client, "bob")
    project, version, _, _ = await project_with_version(client, app, headers)
    shared = (await client.post(f"/api/v1/projects/{project['id']}/shares", headers=headers, json={})).json()
    url = "/api/v1/shared/" + shared["token"]
    response = await client.get(url)
    assert response.status_code == 200
    assert response.json()["pattern"]["source"]["filename"] == "shared-pattern"
    assert "sha256" not in response.json()["pattern"]["source"]
    assert (await client.get(url + "/files/comparison.png")).status_code == 404
    public_json = (await client.get(url + "/files/pattern.json")).json()
    assert "sha256" not in public_json["source"]
    copied = await client.post(url + "/copy", headers=bob, json={})
    assert copied.status_code == 201, copied.text
    assert copied.json()["version"]["asset_id"] is None
    assert (
        await client.delete(f"/api/v1/projects/{project['id']}/shares/{shared['id']}", headers=headers)
    ).status_code == 200
    assert (await client.get(url)).status_code == 404


async def test_trash_restore_purge_and_share_stays_revoked(api):
    client, app = api
    user, headers, _ = await account(client)
    project, version, asset, _ = await project_with_version(client, app, headers)
    shared = (await client.post(f"/api/v1/projects/{project['id']}/shares", headers=headers, json={})).json()
    url = f"/api/v1/projects/{project['id']}"
    deleted = await client.request(
        "DELETE", url, headers=headers, json={"expected_revision": project["revision"]}
    )
    assert deleted.status_code == 200
    assert (await client.get(url, headers=headers)).status_code == 404
    assert (await client.get("/api/v1/projects", headers=headers, params={"trash": True})).json()[
        "total"
    ] == 1
    restored = await client.post(
        url + "/restore", headers=headers, json={"expected_revision": deleted.json()["revision"]}
    )
    assert restored.status_code == 200
    assert (await client.get("/api/v1/shared/" + shared["token"])).status_code == 404
    deleted = await client.request(
        "DELETE", url, headers=headers, json={"expected_revision": restored.json()["revision"]}
    )
    assert (
        await client.request(
            "DELETE",
            url + "/permanent",
            headers=headers,
            json={"expected_revision": deleted.json()["revision"]},
        )
    ).status_code == 200
    assert not await Version.filter(id=version.id).exists()
    assert not app.state.storage.path(version.artifacts_key).exists()
    assert (await User.get(id=user.id)).used_bytes == (await Asset.get(id=asset["id"])).size


async def test_delete_current_version_blocked_and_old_version_cleanup(api):
    client, app = api
    _, headers, _ = await account(client)
    project, version, _, _ = await project_with_version(client, app, headers)
    url = f"/api/v1/projects/{project['id']}/versions/{version.id}"
    assert (
        await client.request("DELETE", url, headers=headers, json={"expected_revision": 1})
    ).status_code == 409
    saved = await client.post(
        f"/api/v1/projects/{project['id']}/versions",
        headers=headers,
        json={
            "expected_revision": 1,
            "base_version_id": version.id,
            "cells": version.pattern["grid"]["cells"],
        },
    )
    assert saved.status_code == 201
    assert (
        await client.request("DELETE", url, headers=headers, json={"expected_revision": 2})
    ).status_code == 200
    assert not app.state.storage.path(version.artifacts_key).exists()


async def test_quota_and_invalid_upload_cleanup(api):
    client, app = api
    user, headers, _ = await account(client)
    bad = await client.post(
        "/api/v1/assets", headers=headers, files={"file": ("bad.png", b"not image", "image/png")}
    )
    assert bad.status_code == 422
    assert not await Asset.filter(owner=user).exists()
    app.state.settings.storage_quota_bytes = 1
    full = await client.post(
        "/api/v1/assets", headers=headers, files={"file": ("image.png", image_bytes(), "image/png")}
    )
    assert full.status_code == 409
    assert (await User.get(id=user.id)).used_bytes == 0
    assert not list(app.state.storage.root.rglob("*.image"))


async def test_daily_quota_is_not_reset_by_deleting_project(api):
    client, app = api
    _, headers, _ = await account(client)
    app.state.settings.daily_conversions = 1
    project, _, asset, _ = await project_with_version(client, app, headers)
    deleted = await client.request(
        "DELETE", f"/api/v1/projects/{project['id']}", headers=headers, json={"expected_revision": 1}
    )
    assert (
        await client.request(
            "DELETE",
            f"/api/v1/projects/{project['id']}/permanent",
            headers=headers,
            json={"expected_revision": deleted.json()["revision"]},
        )
    ).status_code == 200
    another = (await client.post("/api/v1/projects", headers=headers, json={"title": "新作品"})).json()
    blocked = await client.post(
        f"/api/v1/projects/{another['id']}/conversions",
        headers=headers,
        json={"expected_revision": 0, "asset_id": asset["id"]},
    )
    assert blocked.status_code == 429


async def test_job_conflict_retry_cancel_and_lease_recovery(api):
    client, app = api
    _, headers, _ = await account(client)
    upload = (
        await client.post(
            "/api/v1/assets", headers=headers, files={"file": ("a.png", image_bytes(), "image/png")}
        )
    ).json()
    project = (await client.post("/api/v1/projects", headers=headers, json={"title": "版本冲突"})).json()
    job = (
        await client.post(
            f"/api/v1/projects/{project['id']}/conversions",
            headers=headers,
            json={"asset_id": upload["id"], "expected_revision": 0},
        )
    ).json()
    await client.patch(
        f"/api/v1/projects/{project['id']}",
        headers=headers,
        json={"expected_revision": 0, "title": "已经改名"},
    )
    await run_job(app.state.settings, app.state.storage, job["id"])
    failed = await Job.get(id=job["id"])
    assert failed.status == "failed" and failed.error_code == "revision_conflict"
    assert (
        await client.post(f"/api/v1/jobs/{job['id']}/retry", headers=headers, json={"expected_revision": 1})
    ).status_code == 202
    await run_job(app.state.settings, app.state.storage, job["id"])
    assert (await Job.get(id=job["id"])).status == "succeeded"
    project = await Project.get(id=project["id"])
    second = (
        await client.post(
            f"/api/v1/projects/{project.id}/conversions",
            headers=headers,
            json={"asset_id": upload["id"], "expected_revision": project.revision},
        )
    ).json()
    await Job.filter(id=second["id"]).update(
        status="running", attempts=1, lease_token="old", lease_expires_at=now() - timedelta(seconds=1)
    )
    await recover_jobs(app.state.settings)
    assert (await Job.get(id=second["id"])).status == "queued"
    assert (await client.post(f"/api/v1/jobs/{second['id']}/cancel", headers=headers)).status_code == 200
    await run_job(app.state.settings, app.state.storage, second["id"])
    assert (await Job.get(id=second["id"])).status == "cancelled"


async def test_avatar_and_file_mail_backend(api):
    client, app = api
    user, headers, _ = await account(client)
    upload = await client.post(
        "/api/v1/users/me/avatar", headers=headers, files={"file": ("avatar.png", image_bytes(), "image/png")}
    )
    assert upload.status_code == 200
    assert (await client.get("/api/v1/users/me/avatar", headers=headers)).status_code == 200
    assert (await client.delete("/api/v1/users/me/avatar", headers=headers)).status_code == 200
    assert (await User.get(id=user.id)).used_bytes == 0
    await deliver_mail(app.state.settings, app.state.storage)
    assert list(app.state.storage.mail_dir.glob("*.eml"))
    assert await MailMessage.filter(status="sent", body="").exists()


async def test_avatar_discards_original_metadata_and_assets_paginate(api):
    client, _ = api
    _, headers, _ = await account(client)
    raw = BytesIO()
    exif = Image.Exif()
    exif[270] = "private image metadata"
    Image.new("RGB", (40, 30), "red").save(raw, format="JPEG", exif=exif)
    uploaded = await client.post(
        "/api/v1/users/me/avatar",
        headers=headers,
        files={"file": ("avatar.jpg", raw.getvalue(), "image/jpeg")},
    )
    assert uploaded.status_code == 200
    avatar = await client.get("/api/v1/users/me/avatar", headers=headers)
    with Image.open(BytesIO(avatar.content)) as image:
        assert not image.getexif()
    await client.post(
        "/api/v1/assets", headers=headers, files={"file": ("test.png", image_bytes(), "image/png")}
    )
    assets = (await client.get("/api/v1/assets?limit=1", headers=headers)).json()
    assert assets["total"] == 1 and len(assets["items"]) == 1


async def test_account_deletion_restore_and_expired_cleanup(api):
    client, app = api
    user, headers, _ = await account(client)
    await project_with_version(client, app, headers)
    deletion = await client.request(
        "DELETE", "/api/v1/users/me", headers=headers, json={"password": PASSWORD}
    )
    assert deletion.status_code == 202
    assert (await client.get("/api/v1/users/me", headers=headers)).status_code == 401
    token = await mail_token(user.email)
    assert (await client.post("/api/v1/auth/restore", json={"token": token})).status_code == 200
    assert (await User.get(id=user.id)).deletion_requested_at is None
    await User.filter(id=user.id).update(deletion_requested_at=now() - timedelta(days=8))
    summary = await cleanup(app.state.settings, app.state.storage)
    assert summary["accounts"] == 1
    assert not await User.filter(id=user.id).exists()
    assert not await Asset.filter(owner_id=user.id).exists()


async def test_admin_limits_ban_and_private_access_audit(api):
    client, app = api
    target, headers, _ = await account(client)
    admin, admin_headers, _ = await account(client, "admin_user", admin=True)
    project, _, _, _ = await project_with_version(client, app, headers)
    assert (await client.get("/api/v1/admin/users", headers=headers)).status_code == 403
    assert (await client.get("/api/v1/admin/users", headers=admin_headers)).status_code == 200
    private_url = f"/api/v1/admin/projects/{project['id']}/private?reason=diagnose_failure"
    assert (await client.get(private_url, headers=admin_headers)).status_code == 403
    assert (await client.get(f"/api/v1/projects/{project['id']}", headers=admin_headers)).status_code == 404
    await User.filter(id=admin.id).update(can_view_private=True)
    assert (await client.get(private_url, headers=admin_headers)).status_code == 200
    assert await Audit.filter(action="inspect_private").exists()
    ban = await client.post(
        f"/api/v1/admin/users/{target.id}/ban",
        headers=admin_headers,
        json={"banned": True, "reason": "test-ban"},
    )
    assert ban.status_code == 200
    assert (await client.get("/api/v1/projects", headers=headers)).status_code == 401
    stats = await client.get("/api/v1/admin/statistics", headers=admin_headers)
    assert stats.status_code == 200 and stats.json()["users"] == 2


async def test_maintenance_expired_trash_and_orphans(api):
    client, app = api
    user, headers, _ = await account(client)
    project, _, asset, _ = await project_with_version(client, app, headers)
    await Project.filter(id=project["id"]).update(deleted_at=now() - timedelta(days=31))
    await Asset.filter(id=asset["id"]).update(created_at=now() - timedelta(days=2))
    summary = await cleanup(app.state.settings, app.state.storage)
    assert summary["projects"] == 1 and summary["assets"] == 1
    assert (await User.get(id=user.id)).used_bytes == 0


async def test_health_request_id_and_body_limit(api):
    client, _ = api
    health = await client.get("/health")
    assert health.status_code == 200
    assert len(health.headers["x-request-id"]) == 32
    assert (await client.get("/ready")).status_code == 200
    large = await client.post(
        "/api/v1/auth/login", content=b"", headers={"Content-Length": str(23 * 1024 * 1024)}
    )
    assert large.status_code == 413


def test_production_config_requires_explicit_services_and_secrets():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="local", task_backend="manual")


async def test_openapi_covers_required_routes(api):
    _, app = api
    paths = app.openapi()["paths"]
    for path in (
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/users/me",
        "/api/v1/projects",
        "/api/v1/folders",
        "/api/v1/tags",
        "/api/v1/shared/{token}",
        "/api/v1/admin/statistics",
    ):
        assert path in paths


async def test_parallel_saves_allow_only_one_commit(api):
    import asyncio

    client, app = api
    _, headers, _ = await account(client)
    project, version, _, _ = await project_with_version(client, app, headers)
    body = {"expected_revision": 1, "base_version_id": version.id, "cells": version.pattern["grid"]["cells"]}
    responses = await asyncio.gather(
        *[
            client.post(f"/api/v1/projects/{project['id']}/versions", headers=headers, json=body)
            for _ in range(2)
        ]
    )
    assert sorted(response.status_code for response in responses) == [201, 409]
    assert await Version.filter(project_id=project["id"]).count() == 2
    versions = await Version.filter(project_id=project["id"])
    assert all(app.state.storage.path(row.artifacts_key).is_dir() for row in versions)
    assert not list(app.state.storage.path("staging").iterdir())


async def test_copy_can_be_edited_and_version_numbers_never_reused(api):
    client, app = api
    _, headers, _ = await account(client)
    project, version, _, _ = await project_with_version(client, app, headers)
    copied = await client.post(f"/api/v1/projects/{project['id']}/copy", headers=headers, json={})
    assert copied.status_code == 201
    copy_project = copied.json()["project"]
    copy_version = copied.json()["version"]
    url = f"/api/v1/projects/{copy_project['id']}/versions"
    edited = await client.post(
        url,
        headers=headers,
        json={
            "expected_revision": 1,
            "base_version_id": copy_version["id"],
            "cells": version.pattern["grid"]["cells"],
        },
    )
    assert edited.status_code == 201, edited.text
    assert edited.json()["version"]["number"] == 2
    activated = await client.post(
        url + f"/{copy_version['id']}/activate", headers=headers, json={"expected_revision": 2}
    )
    assert activated.status_code == 200
    deleted = await client.request(
        "DELETE", url + f"/{edited.json()['version']['id']}", headers=headers, json={"expected_revision": 3}
    )
    assert deleted.status_code == 200
    another = await client.post(
        url,
        headers=headers,
        json={
            "expected_revision": 4,
            "base_version_id": copy_version["id"],
            "cells": version.pattern["grid"]["cells"],
        },
    )
    assert another.status_code == 201
    assert another.json()["version"]["number"] == 3


async def test_login_rate_limit_and_session_list(api):
    client, _ = api
    _, headers, _ = await account(client)
    sessions = await client.get("/api/v1/auth/sessions", headers=headers)
    assert len(sessions.json()) == 1
    for _ in range(9):
        assert (
            await client.post("/api/v1/auth/login", json={"account": "alice", "password": "wrong"})
        ).status_code == 401
    assert (
        await client.post("/api/v1/auth/login", json={"account": "alice", "password": "wrong"})
    ).status_code == 429
    revoke = await client.delete("/api/v1/auth/sessions/" + sessions.json()[0]["id"], headers=headers)
    assert revoke.status_code == 200
    assert (await client.get("/api/v1/users/me", headers=headers)).status_code == 401


async def test_failed_grid_save_releases_staging_and_quota(api):
    client, app = api
    user, headers, _ = await account(client)
    project, version, _, _ = await project_with_version(client, app, headers)
    before = (await User.get(id=user.id)).used_bytes
    app.state.settings.max_versions = 1
    response = await client.post(
        f"/api/v1/projects/{project['id']}/versions",
        headers=headers,
        json={
            "expected_revision": 1,
            "base_version_id": version.id,
            "cells": version.pattern["grid"]["cells"],
        },
    )
    assert response.status_code == 409
    assert (await User.get(id=user.id)).used_bytes == before
    assert await Version.filter(project_id=project["id"]).count() == 1
    assert not list(app.state.storage.path("staging").iterdir())


async def test_arq_compute_process_uses_unchanged_algorithm(api):
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    client, app = api
    _, headers, _ = await account(client)
    upload = (
        await client.post(
            "/api/v1/assets", headers=headers, files={"file": ("test.png", image_bytes(), "image/png")}
        )
    ).json()
    project = (await client.post("/api/v1/projects", headers=headers, json={"title": "进程转换"})).json()
    job = (
        await client.post(
            f"/api/v1/projects/{project['id']}/conversions",
            headers=headers,
            json={"expected_revision": 0, "asset_id": upload["id"], "options": {"width": 12}},
        )
    ).json()
    with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as executor:
        await run_job(app.state.settings, app.state.storage, job["id"], executor=executor)
    assert (await Job.get(id=job["id"])).status == "succeeded"


async def test_local_worker_automatically_sends_mail_and_converts(tmp_path):
    import asyncio
    from email import policy
    from email.parser import BytesParser

    settings = Settings(
        _env_file=None,
        environment="test",
        task_backend="local",
        data_dir=tmp_path,
        database_url=f"sqlite://{tmp_path}/local.sqlite3",
        secret_key="s" * 48,
    )
    app = create_app(settings)
    async with LifespanManager(app):
        async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
            r = await client.post(
                "/api/v1/auth/register",
                json={"username": "local_user", "email": "local@example.com", "password": PASSWORD},
            )
            assert r.status_code == 201
            for _ in range(60):
                files = list(app.state.storage.mail_dir.glob("*.eml"))
                if files:
                    break
                await asyncio.sleep(0.1)
            assert files
            message = BytesParser(policy=policy.default).parsebytes(files[0].read_bytes())
            link = re.search(
                r"https?://\S+", message.get_body(preferencelist=("plain",)).get_content()
            ).group(0)
            token = parse_qs(urlparse(link).query)["token"][0]
            assert (await client.post("/api/v1/auth/verify-email", json={"token": token})).status_code == 200
            login = await client.post(
                "/api/v1/auth/login", json={"account": "local_user", "password": PASSWORD}
            )
            headers = {"Authorization": "Bearer " + login.json()["access_token"]}
            upload = (
                await client.post(
                    "/api/v1/assets", headers=headers, files={"file": ("a.png", image_bytes(), "image/png")}
                )
            ).json()
            project = (
                await client.post("/api/v1/projects", headers=headers, json={"title": "自动后台"})
            ).json()
            job = (
                await client.post(
                    f"/api/v1/projects/{project['id']}/conversions",
                    headers=headers,
                    json={"expected_revision": 0, "asset_id": upload["id"], "options": {"width": 12}},
                )
            ).json()
            for _ in range(60):
                current = await Job.get(id=job["id"])
                if current.status in {"succeeded", "failed"}:
                    break
                await asyncio.sleep(0.1)
            assert current.status == "succeeded", current.error_message
