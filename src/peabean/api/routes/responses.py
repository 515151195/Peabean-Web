"""将服务结果转换为 HTTP 下载响应，其余字典交给 FastAPI 序列化。"""

from fastapi.responses import FileResponse, Response

from peabean.api.core.downloads import BytesDownload, FileDownload


def to_response(result):
    if isinstance(result, FileDownload):
        return FileResponse(
            result.path, filename=result.filename, media_type=result.media_type, headers=result.headers
        )
    if isinstance(result, BytesDownload):
        return Response(result.content, media_type=result.media_type, headers=result.headers)
    return result
