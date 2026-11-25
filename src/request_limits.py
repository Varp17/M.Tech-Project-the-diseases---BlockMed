"""Count request bytes before multipart parsing or temporary-file spooling."""

from fastapi import HTTPException
from starlette.responses import JSONResponse


class RequestBodyLimitMiddleware:
    def __init__(self, app, max_bytes=11 * 1024 * 1024):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    length = int(value)
                except ValueError:
                    return await JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)(scope, receive, send)
                if length < 0:
                    return await JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)(scope, receive, send)
                if length > self.max_bytes:
                    return await JSONResponse({"detail": "Request exceeds the 11 MiB total body limit"}, status_code=413)(scope, receive, send)
        consumed = 0

        async def bounded_receive():
            nonlocal consumed
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > self.max_bytes:
                    # FastAPI preserves HTTPException from body parsing; raising
                    # it also unwinds and closes Starlette's partial temp files.
                    raise HTTPException(status_code=413, detail="Request exceeds the 11 MiB total body limit")
            return message

        await self.app(scope, bounded_receive, send)
