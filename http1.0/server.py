"""
HTTP/1.0 示例服务器 — 用原始 socket 实现，展示协议本质。

HTTP/1.0 核心特征：
  1. 每个请求一个 TCP 连接，响应后立即关闭（无持久连接）
  2. 请求行格式：METHOD /path HTTP/1.0\r\n
  3. 头部以 \r\n\r\n 结束，之后是可选的 body

用法：
  python server.py [port]          # 默认监听 8080
  curl http://localhost:8080/      # 测试
"""

import socket
import sys
import threading
from datetime import datetime, timezone


def parse_request(raw: bytes) -> dict:
    """解析原始 HTTP 请求，返回 method / path / headers / body。"""
    header_part, _, body = raw.partition(b"\r\n\r\n")
    lines = header_part.decode("utf-8", errors="replace").split("\r\n")

    request_line = lines[0]  # e.g. "GET / HTTP/1.0"
    parts = request_line.split(" ", 2)
    method = parts[0] if len(parts) > 0 else "GET"
    path = parts[1] if len(parts) > 1 else "/"
    version = parts[2] if len(parts) > 2 else "HTTP/1.0"

    headers = {}
    for line in lines[1:]:
        if ":" in line:
            key, _, value = line.partition(":")
            headers[key.strip().lower()] = value.strip()

    return {
        "method": method,
        "path": path,
        "version": version,
        "headers": headers,
        "body": body,
    }


def build_response(status_code: int, status_text: str, body: str,
                    content_type: str = "text/html; charset=utf-8") -> bytes:
    """构造 HTTP/1.0 响应报文。"""
    body_bytes = body.encode("utf-8")
    now = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")

    response = (
        f"HTTP/1.0 {status_code} {status_text}\r\n"
        f"Date: {now}\r\n"
        f"Server: PythonHTTP/1.0-demo\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body_bytes)}\r\n"
        f"Connection: close\r\n"      # HTTP/1.0 默认就是 close
        f"\r\n"
    )
    return response.encode("utf-8") + body_bytes


# ── 路由处理 ──────────────────────────────────────────────

def handle_index(req: dict) -> bytes:
    html = """\
<!DOCTYPE html>
<html>
<head><title>HTTP/1.0 Demo</title></head>
<body>
  <h1>Hello from HTTP/1.0!</h1>
  <p>这是一个用 Python socket 手写的 HTTP/1.0 服务器。</p>
  <ul>
    <li><a href="/">/</a> — 首页（本页）</li>
    <li><a href="/time">/time</a> — 当前时间（纯文本）</li>
    <li><a href="/echo">/echo</a> — 回显请求头</li>
  </ul>
</body>
</html>"""
    return build_response(200, "OK", html)


def handle_time(req: dict) -> bytes:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return build_response(200, "OK", now, content_type="text/plain; charset=utf-8")


def handle_echo(req: dict) -> bytes:
    """回显客户端发来的请求信息，方便调试。"""
    lines = [
        f"Method:  {req['method']}",
        f"Path:    {req['path']}",
        f"Version: {req['version']}",
        "",
        "Headers:",
    ]
    for k, v in req["headers"].items():
        lines.append(f"  {k}: {v}")
    if req["body"]:
        lines.append("")
        lines.append("Body:")
        lines.append(req["body"].decode("utf-8", errors="replace"))

    text = "\n".join(lines)
    return build_response(200, "OK", text, content_type="text/plain; charset=utf-8")


def handle_not_found(req: dict) -> bytes:
    return build_response(404, "Not Found", "<h1>404 Not Found</h1>")


ROUTES = {
    "/": handle_index,
    "/time": handle_time,
    "/echo": handle_echo,
}


# ── 连接处理 ──────────────────────────────────────────────
def handle_client(client_sock: socket.socket, addr: tuple):
    try:
        # 持续读取，直到收到空行（\r\n\r\n）标志头部结束
        raw = b""
        while b"\r\n\r\n" not in raw:
            chunk = client_sock.recv(4096)
            if not chunk:       # 客户端断开了
                return
            raw += chunk

        req = parse_request(raw)
        print(f"[{addr[0]}:{addr[1]}] {req['method']} {req['path']} {req['version']}")

        handler = ROUTES.get(req["path"], handle_not_found)
        response = handler(req)

        client_sock.sendall(response)
    except Exception as e:
        print(f"Error handling {addr}: {e}")
    finally:
        # HTTP/1.0: 响应完毕，立刻关闭连接
        client_sock.close()


def serve(host: str = "0.0.0.0", port: int = 8080):
    """启动服务器，为每个连接创建一个线程。"""
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((host, port))
    server_sock.listen(5)

    print(f"HTTP/1.0 server listening on http://{host}:{port}")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            client_sock, addr = server_sock.accept()
            t = threading.Thread(target=handle_client, args=(client_sock, addr))
            t.daemon = True
            t.start()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server_sock.close()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8010
    serve(port=port)
