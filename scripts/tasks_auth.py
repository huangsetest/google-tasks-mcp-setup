#!/usr/bin/env python3
"""Google Tasks OAuth 授权（单进程，避免 PKCE code_verifier 跨进程丢失）。

用法:
    python tasks_auth.py --client-secret PATH --token-out PATH [--email ADDR] [--port 8088]

关键设计:
    - 收 code 与 fetch_token 在同一个 Flow 对象、同一个进程内完成
    - 回调用 HTTPServer.handle_request() 同步阻塞，不用线程，避免 shutdown 死锁
"""

import argparse
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from google_auth_oauthlib.flow import Flow

SCOPES = [
    "https://www.googleapis.com/auth/tasks",
    "https://www.googleapis.com/auth/tasks.readonly",
]


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--client-secret", required=True, help="Desktop app 的 client_secret JSON")
    p.add_argument("--token-out", required=True, help="token.json 输出路径")
    p.add_argument("--email", default="", help="login_hint，可留空")
    p.add_argument("--port", type=int, default=8088)
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument("--url-file", default="", help="授权 URL 落盘路径，默认写到系统临时目录")
    return p.parse_args()


def main():
    args = parse_args()

    if not os.path.isfile(args.client_secret):
        print("ERROR: client secret not found:", args.client_secret, flush=True)
        return 2

    os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"

    flow = Flow.from_client_secrets_file(args.client_secret, scopes=SCOPES)
    flow.redirect_uri = f"http://localhost:{args.port}/oauth2callback"

    kwargs = {"access_type": "offline", "prompt": "consent"}
    if args.email:
        kwargs["login_hint"] = args.email

    auth_url, _ = flow.authorization_url(**kwargs)

    url_file = args.url_file or os.path.join(
        os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp",
        "gtasks_auth_url.txt",
    )
    with open(url_file, "w", encoding="utf-8") as f:
        f.write(auth_url)
    print("URL_FILE", url_file, flush=True)
    print("URL_WRITTEN", flush=True)

    state = {"code": None, "error": None}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            if "code" in q:
                state["code"] = q["code"][0]
                body = b"OK - authorization complete. You may close this tab."
            elif "error" in q:
                state["error"] = q["error"][0]
                body = b"DENIED"
            else:
                body = b"waiting for authorization code"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("localhost", args.port), Handler)
    srv.timeout = 1

    deadline = time.time() + args.timeout
    while time.time() < deadline and not state["code"] and not state["error"]:
        srv.handle_request()

    srv.server_close()

    if state["error"]:
        print("DENIED", state["error"], flush=True)
        return 3
    if not state["code"]:
        print("TIMEOUT", flush=True)
        return 4

    try:
        flow.fetch_token(code=state["code"])
    except Exception as e:
        print("EXCHANGE_FAILED", type(e).__name__, str(e)[:300], flush=True)
        return 5

    creds = flow.credentials

    out_dir = os.path.dirname(os.path.abspath(args.token_out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(args.token_out, "w", encoding="utf-8") as f:
        f.write(creds.to_json())

    try:
        os.chmod(args.token_out, 0o600)
    except OSError:
        pass

    print("TOKEN_SAVED", flush=True)
    print("SCOPES", ",".join(creds.scopes or []), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
