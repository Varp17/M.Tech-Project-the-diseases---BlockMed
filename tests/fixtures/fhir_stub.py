"""Loopback-only FHIR software fixture; contains no patient data or remote writes."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/fhir/metadata":
            result = {"resourceType": "CapabilityStatement", "status": "active", "kind": "instance",
                      "date": "2026-11-19", "fhirVersion": "4.0.1", "format": ["json"],
                      "rest": [{"mode": "server", "resource": [{"type": "DiagnosticReport", "interaction": [{"code": "read"}]}]}]}
        elif self.path == "/fhir/DiagnosticReport/software-fixture":
            result = {"resourceType": "DiagnosticReport", "id": "software-fixture", "status": "preliminary",
                      "code": {"text": "Software fixture; no patient data"}, "conclusion": "Test fixture only"}
        else:
            self.send_error(404)
            return
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/fhir+json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
