"""事务性邮件 outbox。默认仅写本机 .eml，SMTP 需显式配置。"""

import asyncio
import logging
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import urlencode

import aiosmtplib

from peabean.api.core.security import hash_token, now, opaque_token
from peabean.api.models import ActionToken, MailMessage

logger = logging.getLogger(__name__)
LABELS = {"verify": "验证邮箱", "reset": "重置密码", "email": "确认更换邮箱", "restore": "恢复账号"}


async def queue_action(settings, user, purpose: str, *, recipient=None, extra=None):
    token = opaque_token()
    expiry = now() + timedelta(hours=24 if purpose == "verify" else 1)
    await ActionToken.create(
        user=user,
        purpose=purpose,
        token_hash=hash_token(token),
        expires_at=expiry,
        extra={"auth_version": user.auth_version, **(extra or {})},
    )
    url = (
        settings.public_url.rstrip("/")
        + "/api/v1/auth/action?"
        + urlencode({"purpose": purpose, "token": token})
    )
    await MailMessage.create(
        recipient=recipient or user.email,
        subject=f"Peabean · {LABELS[purpose]}",
        body=f"请使用以下链接{LABELS[purpose]}：\n\n{url}\n\n链接到期时间（UTC）：{expiry.isoformat()}\n如果不是你发起的操作，请忽略本邮件。",
    )


async def deliver_mail(settings, storage, *, batch_size=20):
    queued = (
        await MailMessage.filter(status__in=["queued", "failed"], attempts__lt=5)
        .order_by("created_at")
        .limit(batch_size)
    )
    for row in queued:
        if row.next_attempt_at and row.next_attempt_at > now():
            continue
        # 多 worker 同时扫描时仅一个可领取。超时 sending 由维护任务重置。
        claimed = await MailMessage.filter(id=row.id, status=row.status, attempts=row.attempts).update(
            status="sending", attempts=row.attempts + 1, updated_at=now()
        )
        if not claimed:
            continue
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = settings.mail_from, row.recipient, row.subject
        message.set_content(row.body)
        try:
            if settings.mail_backend == "file":
                await asyncio.to_thread((storage.mail_dir / f"{row.id}.eml").write_bytes, message.as_bytes())
            else:
                await aiosmtplib.send(
                    message,
                    hostname=settings.smtp_host,
                    port=settings.smtp_port,
                    username=settings.smtp_username,
                    password=settings.smtp_password.get_secret_value() if settings.smtp_password else None,
                    start_tls=settings.smtp_starttls,
                    use_tls=settings.smtp_use_tls,
                    timeout=15,
                )
        except Exception:
            logger.warning("邮件投递失败 message_id=%s", row.id)
            await MailMessage.filter(id=row.id).update(
                status="failed",
                last_error="delivery_failed",
                next_attempt_at=now() + timedelta(seconds=min(300, 10 * 2**row.attempts)),
            )
        else:
            await MailMessage.filter(id=row.id).update(
                status="sent", last_error="", body="", next_attempt_at=None
            )
