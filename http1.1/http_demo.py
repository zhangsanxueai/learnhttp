"""
HTTP/1.0 vs HTTP/1.1 对比演示
==============================
运行方式：
  终端1（启动服务器）: python http_demo.py server
  终端2（运行客户端）: python http_demo.py client

重点展示的区别：
  1. 持久连接（Persistent Connection）—— 1.0 每次请求后关闭，1.1 默认复用
  2. Host 头部                      —— 1.0 可选，1.1 必须携带
  3. 分块传输编码（Chunked Transfer）—— 1.1 新增
  4. 管道化（Pipelining）            —— 1.1 支持在同一连接连续发送多个请求
"""

import socket
import sys
import time
import threading

HOST = "127.0.0.1"
PORT = 8888

# ─────────────────────────────────────────────
# 工具函数
# ─────────────────────────────────────────────

def separator(title: str) -> None:
    print(f"\n{'═' * 60}")
    print(f"  {title}")
    print('═' * 60)


def send_raw(sock: socket.socket, data: str) -> str:
    """发送原始 HTTP 报文并返回响应文本。"""
    sock.sendall(data.encode())
    response = b""
    sock.settimeout(3)
    try:
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            response += chunk
    except socket.timeout:
        pass
    return response.decode(errors="replace")


# ─────────────────────────────────────────────
# 服务器
# ─────────────────────────────────────────────

CHUNKED_BODY = ["Hello, ", "this is ", "chunked ", "transfer ", "encoding!"]


def handle_client(conn: socket.socket, addr: tuple) -> None:
    """处理一条 TCP 连接，支持 keep-alive 多次请求。"""
    conn.settimeout(30)
    try:
        while True:
            raw = b""
            try:
                while b"\r\n\r\n" not in raw:
                    data = conn.recv(1024)
                    if not data:
                        return
                    raw += data
            except socket.timeout:
                return

            request_text = raw.decode(errors="replace")
            first_line = request_text.split("\r\n")[0]
            print(f"  [服务器] 收到请求: {first_line!r}  来自 {addr}")

            # 判断请求路径
            path = first_line.split(" ")[1] if len(first_line.split(" ")) > 1 else "/"

            # 是否 keep-alive
            keep_alive = "connection: keep-alive" in request_text.lower()
            http_version = "HTTP/1.1" if "HTTP/1.1" in first_line else "HTTP/1.0"

            if path == "/chunked":
                # ── 分块传输响应 ──────────────────────────────
                header = (
                    "HTTP/1.1 200 OK\r\n"
                    "Content-Type: text/plain\r\n"
                    "Transfer-Encoding: chunked\r\n"
                    "Connection: keep-alive\r\n"
                    "\r\n"
                )
                conn.sendall(header.encode())
                for piece in CHUNKED_BODY:
                    chunk_size = hex(len(piece))[2:]          # 十六进制长度
                    conn.sendall(f"{chunk_size}\r\n{piece}\r\n".encode())
                    time.sleep(0.05)
                conn.sendall(b"0\r\n\r\n")                    # 结束块
            else:
                # ── 普通响应 ──────────────────────────────────
                body = f"Hello from server! path={path}"
                connection_header = (
                    "Connection: keep-alive\r\n" if keep_alive
                    else "Connection: close\r\n"
                )
                response = (
                    f"{http_version} 200 OK\r\n"
                    f"Content-Type: text/plain\r\n"
                    f"Content-Length: {len(body)}\r\n"
                    f"{connection_header}"
                    f"\r\n"
                    f"{body}"
                )
                conn.sendall(response.encode())

            # HTTP/1.0 或明确 Connection: close → 关闭连接
            if not keep_alive and http_version == "HTTP/1.0":
                print("  [服务器] HTTP/1.0 请求，关闭连接")
                return

    finally:
        conn.close()


def run_server() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(10)
    print(f"服务器监听 {HOST}:{PORT}  (Ctrl+C 退出)")
    try:
        while True:
            conn, addr = server.accept()
            t = threading.Thread(target=handle_client, args=(conn, addr), daemon=True)
            t.start()
    except KeyboardInterrupt:
        print("\n服务器已停止。")
    finally:
        server.close()


# ─────────────────────────────────────────────
# 客户端演示
# ─────────────────────────────────────────────

def demo_http10() -> None:
    """
    HTTP/1.0 特征：
      • 每个请求都需要新建 TCP 连接（默认 Connection: close）
      • 不强制要求 Host 头部
    """
    separator("演示 1 ── HTTP/1.0  短连接（每请求一连接）")

    for i in range(1, 3):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect((HOST, PORT))
        print(f"\n  ▶ 请求 #{i}：新建 TCP 连接")

        request = (
            f"GET /page{i} HTTP/1.0\r\n"   # 无 Host 头（1.0 可选）
            f"User-Agent: HTTP1.0-Demo\r\n"
            f"\r\n"
        )
        print(f"  → 发送:\n{_indent(request)}")
        response = send_raw(s, request)
        print(f"  ← 响应:\n{_indent(response)}")
        s.close()
        print("  ✗ TCP 连接已关闭（短连接）")

    print("\n  【结论】HTTP/1.0 每次请求都要经历 TCP 三次握手 + 四次挥手，开销大。")


def demo_http11_keepalive() -> None:
    """
    HTTP/1.1 特征：
      • 默认持久连接（Connection: keep-alive）
      • 必须携带 Host 头部（支持虚拟主机）
      • 同一 TCP 连接可复用
    """
    separator("演示 2 ── HTTP/1.1  持久连接（Connection: keep-alive）")

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((HOST, PORT))
    print("  ▶ 建立 1 条 TCP 连接，发送 2 个请求\n")

    for i in range(1, 3):
        request = (
            f"GET /page{i} HTTP/1.1\r\n"
            f"Host: {HOST}\r\n"            # 1.1 必须有 Host
            f"Connection: keep-alive\r\n"
            f"User-Agent: HTTP1.1-Demo\r\n"
            f"\r\n"
        )
        print(f"  ▶ 请求 #{i}（复用同一连接）")
        print(f"  → 发送:\n{_indent(request)}")
        response = send_raw(s, request)
        print(f"  ← 响应:\n{_indent(response)}")

    s.close()
    print("  ✗ 2 个请求完成后，主动关闭连接")
    print("\n  【结论】HTTP/1.1 节省了一次 TCP 握手，延迟更低、吞吐更高。")


def demo_http11_chunked() -> None:
    """
    HTTP/1.1 分块传输编码：
      • 不需要提前知道响应体总长度
      • 服务器边生成边发送，客户端边接收边处理
      • 格式：<十六进制长度>\r\n<数据>\r\n  …  0\r\n\r\n
    """
    separator("演示 3 ── HTTP/1.1  分块传输编码（Transfer-Encoding: chunked）")

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((HOST, PORT))

    request = (
        "GET /chunked HTTP/1.1\r\n"
        f"Host: {HOST}\r\n"
        "Connection: keep-alive\r\n"
        "\r\n"
    )
    print(f"  → 发送:\n{_indent(request)}")
    s.sendall(request.encode())

    # 逐块接收，打印每一个 chunk
    raw = b""
    s.settimeout(3)
    try:
        while True:
            data = s.recv(4096)
            if not data:
                break
            raw += data
    except socket.timeout:
        pass
    s.close()

    full = raw.decode(errors="replace")
    print(f"  ← 完整原始响应:\n{_indent(full)}")
    print("  解析 chunked 体：")
    _parse_chunked(full)
    print("\n  【结论】分块编码让服务器无需缓冲整个响应体，适合流式/动态内容。")


def demo_http11_pipelining() -> None:
    """
    HTTP/1.1 管道化（Pipelining）：
      • 客户端在同一连接上连续发出多个请求，不等待前一个响应
      • 减少往返时延（RTT）
      • 注意：服务器必须按顺序回复（队头阻塞问题由 HTTP/2 多路复用解决）
    """
    separator("演示 4 ── HTTP/1.1  管道化（Pipelining）")

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((HOST, PORT))

    # 一次性发送 3 个请求，不等待响应
    pipeline = ""
    for i in range(1, 4):
        pipeline += (
            f"GET /pipe{i} HTTP/1.1\r\n"
            f"Host: {HOST}\r\n"
            f"Connection: keep-alive\r\n"
            f"\r\n"
        )
    print("  ▶ 一次性发送 3 个请求（管道化）：")
    print(_indent(pipeline))

    s.sendall(pipeline.encode())

    # 等待全部响应
    raw = b""
    s.settimeout(3)
    try:
        while True:
            data = s.recv(8192)
            if not data:
                break
            raw += data
    except socket.timeout:
        pass
    s.close()

    print("  ← 收到的全部响应（3 个响应连续返回）：")
    print(_indent(raw.decode(errors="replace")))
    print("  【结论】管道化进一步减少了 RTT，但服务器仍需顺序响应（队头阻塞）。")


def demo_host_header() -> None:
    """
    Host 头部：
      HTTP/1.1 强制要求，使同一 IP 可以托管多个域名（虚拟主机）。
    """
    separator("演示 5 ── Host 头部（虚拟主机支持）")

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((HOST, PORT))

    for host in ["www.example.com", "api.example.com"]:
        request = (
            f"GET / HTTP/1.1\r\n"
            f"Host: {host}\r\n"           # 同一 IP，不同域名
            f"Connection: keep-alive\r\n"
            f"\r\n"
        )
        print(f"  ▶ Host: {host}")
        response = send_raw(s, request)
        first_line = response.split("\r\n")[0]
        print(f"  ← {first_line}")
    s.close()
    print("\n  【结论】HTTP/1.1 的 Host 头部让一台服务器可以服务多个域名。")


# ─────────────────────────────────────────────
# 辅助函数
# ─────────────────────────────────────────────

def _indent(text: str, prefix: str = "    ") -> str:
    """给多行文本加缩进，方便阅读。"""
    return "\n".join(prefix + line for line in text.splitlines())


def _parse_chunked(response: str) -> None:
    """简单解析 chunked 响应体，打印每个数据块。"""
    if "\r\n\r\n" not in response:
        return
    body = response.split("\r\n\r\n", 1)[1]
    lines = body.split("\r\n")
    i = 0
    while i < len(lines):
        size_line = lines[i].strip()
        if not size_line:
            i += 1
            continue
        try:
            size = int(size_line, 16)
        except ValueError:
            i += 1
            continue
        if size == 0:
            print("    [终止块] 0  → 传输结束")
            break
        i += 1
        if i < len(lines):
            data = lines[i]
            print(f"    [chunk] 长度={size}  内容={data!r}")
        i += 1


# ─────────────────────────────────────────────
# 总结对比表
# ─────────────────────────────────────────────

def print_summary() -> None:
    separator("HTTP/1.0 vs HTTP/1.1  对比总结")
    rows = [
        ("特性",                "HTTP/1.0",              "HTTP/1.1"),
        ("─" * 22,             "─" * 22,                "─" * 22),
        ("默认连接方式",        "短连接（每次关闭）",    "持久连接（keep-alive）"),
        ("Host 头部",           "可选",                  "必须"),
        ("分块传输编码",        "不支持",                "支持"),
        ("管道化",             "不支持",                "支持（有队头阻塞）"),
        ("缓存控制",           "Pragma / Expires",       "Cache-Control（更丰富）"),
        ("状态码",             "16 个",                  "新增 100/206/409 等"),
        ("虚拟主机",           "不原生支持",             "通过 Host 头部支持"),
    ]
    col = [24, 26, 30]
    for r in rows:
        print("  " + r[0].ljust(col[0]) + r[1].ljust(col[1]) + r[2])


# ─────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────

def run_client() -> None:
    print("\n开始 HTTP/1.0 vs HTTP/1.1 对比演示（请确保服务器已启动）\n")
    time.sleep(0.3)

    demo_http10()
    demo_http11_keepalive()
    demo_http11_chunked()
    demo_http11_pipelining()
    demo_host_header()
    print_summary()
    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法：")
        print("  python http_demo.py server   # 启动服务器")
        print("  python http_demo.py client   # 运行客户端演示")
        sys.exit(1)

    mode = sys.argv[1].lower()
    if mode == "server":
        run_server()
    elif mode == "client":
        run_client()
    else:
        print(f"未知模式: {mode}")
        sys.exit(1)
