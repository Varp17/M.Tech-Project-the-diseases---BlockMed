"""Body limits apply before multipart allocation, including chunked transfers."""
from fastapi import FastAPI, File, UploadFile
from fastapi.testclient import TestClient
from src.request_limits import RequestBodyLimitMiddleware


def bounded_app():
    app = FastAPI()
    app.add_middleware(RequestBodyLimitMiddleware, max_bytes=128)
    calls = []
    @app.post('/upload')
    async def upload(file: UploadFile = File(...)):
        calls.append(True)
        return {'size': len(await file.read())}
    return app, calls


def test_content_length_limit_precedes_multipart_parsing():
    app, calls = bounded_app()
    with TestClient(app) as client:
        response = client.post('/upload', content=b'bad multipart',
                               headers={'Content-Type': 'multipart/form-data', 'Content-Length': '129'})
    assert response.status_code == 413
    assert calls == []


def test_chunked_limit_counts_body_during_multipart_parsing():
    app, calls = bounded_app()
    def chunks():
        yield b'--test\r\nContent-Disposition: form-data; name="file"; filename="x.png"\r\nContent-Type: image/png\r\n\r\n'
        yield b'x' * 80
        yield b'\r\n--test--\r\n'
    with TestClient(app) as client:
        response = client.post('/upload', content=chunks(), headers={'Content-Type': 'multipart/form-data; boundary=test'})
    assert response.status_code == 413
    assert calls == []
