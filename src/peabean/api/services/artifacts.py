import json
import re

from peabean.api.core.downloads import BytesDownload, FileDownload
from peabean.api.core.errors import fail
from peabean.api.services.patterns import public_pattern

FILE_PATTERN = re.compile(
    r"^(?:preview|pixels|comparison|palette|sampled|grid(?:-r\d+-c\d+)?)\.png$|^(?:materials\.csv|pattern\.json|report\.html)$"
)


def artifact_response(storage, version, filename, *, shared=False):
    if not FILE_PATTERN.fullmatch(filename) or (
        shared and filename in {"comparison.png", "sampled.png", "report.html"}
    ):
        fail(404, "not_found", "下载文件不存在")
    if shared and filename == "pattern.json":
        return BytesDownload(
            json.dumps(public_pattern(version.pattern), ensure_ascii=False),
            media_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="pattern.json"',
                "Cache-Control": "no-store",
            },
        )
    path = storage.path(version.artifacts_key) / filename
    if not path.is_file():
        fail(404, "not_found", "下载文件不存在")
    return FileDownload(path, filename=filename, headers={"Cache-Control": "private, no-store"})
