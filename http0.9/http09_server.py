"""
HTTP/0.9 服务器 —— 从零手搓，学习 HTTP 协议的本质

HTTP/0.9 (1991) 是 Tim Berners-Lee 发明的最原始的 HTTP 版本。
整个协议简单到令人发指：

  请求格式:  GET /path\r\n        （一行，没有请求头，没有版本号）
  响应格式:  <直接返回 HTML 内容>   （没有状态码，没有响应头）
  连接:      响应完立即关闭          （没有 keep-alive）

就这么多。下面我们用 Python 的 socket 模块，一步一步把它实现出来。
"""

import socket
import os

# ============================================================
# 配置
# ============================================================
HOST = "0.0.0.0"  # 监听所有网络接口（127.0.0.1 则只监听本机）
PORT = 8009       # 端口号，用 8009 避免和常见服务冲突
WEB_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "www")

# ============================================================
# 第一步：创建 Socket
# ============================================================
# socket.socket() 创建一个"套接字"——可以理解为一个网络通信的端点。
#
# AF_INET   = 使用 IPv4 地址族（如 127.0.0.1）
# SOCK_STREAM = 使用 TCP 协议（面向连接、可靠传输）
#
# HTTP 建立在 TCP 之上。TCP 保证数据按序、完整地到达，
# 这样 HTTP 才能放心地在上面传输文本。
server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

# SO_REUSEADDR: 允许重用处于 TIME_WAIT 状态的地址。
# 没有这行的话，你 Ctrl+C 停掉服务器后，短时间内重启会报 "Address already in use"。
server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

# ============================================================
# 第二步：绑定地址 + 开始监听
# ============================================================
# bind() 把 socket 绑定到一个具体的 (IP, 端口) 上。
# 相当于告诉操作系统："发往这个地址+端口的数据包，请交给我处理。"
server_socket.bind((HOST, PORT))

# listen(backlog) 开始监听连接请求。
# backlog=5 表示内核最多排队 5 个等待 accept 的连接。
# 超过的连接会被拒绝。对于学习用途，5 足够了。
server_socket.listen(5)

print(f"=" * 60)
print(f"  HTTP/0.9 服务器已启动!")
print(f"  监听地址: {HOST}:{PORT}")
print(f"  网页目录: {WEB_ROOT}")
print(f"=" * 60)
print(f"\n测试方法:")
print(f"  1. telnet localhost {PORT}  然后输入: GET /index.html")
print(f"  2. curl http://localhost:{PORT}/index.html")
print(f"\n等待连接...\n")

# ============================================================
# 第三步：主循环 —— 接受连接、处理请求
# ============================================================
# 这是一个单线程、阻塞式的服务器：
# - accept() 会阻塞，直到有客户端连接进来
# - 每次只能处理一个请求，处理完才能接下一个
# （真正的服务器会用多线程/异步，但学习阶段单线程最清晰）
while True:
    try:
        # accept() 返回两个东西：
        #   client_socket: 一个新的 socket，专门用来和这个客户端通信
        #   client_address: 客户端的 (IP, 端口) 元组
        client_socket, client_address = server_socket.accept()
        print(f"[连接] 客户端 {client_address[0]}:{client_address[1]} 已连接")

        # --------------------------------------------------------
        # 第四步：接收并解析请求
        # --------------------------------------------------------
        # recv(1024) 从 socket 读取最多 1024 字节的数据。
        # HTTP/0.9 的请求只有一行（如 "GET /index.html\r\n"），1024 绰绰有余。
        raw_request = client_socket.recv(1024)

        # 打印原始字节，让你看到网络上实际传输的数据
        print(f"[原始请求] {raw_request}")

        # 把字节解码成字符串，去掉首尾空白
        request_text = raw_request.decode("utf-8", errors="replace").strip()
        print(f"[解析请求] \"{request_text}\"")

        # HTTP/0.9 的请求格式: GET /path
        # 我们按空格拆分，取第一个词（方法）和第二个词（路径）
        parts = request_text.split()

        if len(parts) < 2 or parts[0] != "GET":
            # HTTP/0.9 只支持 GET，其他的一律忽略
            print(f"[错误] 无效请求，忽略")
            client_socket.close()
            continue

        method = parts[0]  # 永远是 "GET"
        path = parts[1]    # 例如 "/index.html"

        # 如果请求的是 "/"，默认返回 index.html
        if path == "/":
            path = "/index.html"

        print(f"[解析结果] 方法={method}, 路径={path}")

        # --------------------------------------------------------
        # 第五步：读取文件，发送响应
        # --------------------------------------------------------
        # 安全检查：防止 "../" 路径穿越攻击
        # 例如 GET /../../etc/passwd 不应该被允许
        safe_path = os.path.normpath(path).lstrip("/")
        file_path = os.path.join(WEB_ROOT, safe_path)
        real_path = os.path.realpath(file_path)

        if not real_path.startswith(os.path.realpath(WEB_ROOT)):
            print(f"[安全] 路径穿越被阻止: {path}")
            response = b"<html><body><h1>403 Forbidden</h1></body></html>"
        elif os.path.isfile(real_path):
            # 文件存在，读取并发送
            with open(real_path, "rb") as f:
                response = f.read()
            print(f"[响应] 发送文件: {real_path} ({len(response)} 字节)")
        else:
            # 文件不存在
            # 注意：真正的 HTTP/0.9 没有 404 状态码的概念，
            # 但我们可以返回一段提示 HTML，因为响应就是纯 HTML。
            response = b"<html><body><h1>File Not Found</h1></body></html>"
            print(f"[响应] 文件不存在: {real_path}")

        # HTTP/0.9 的响应：直接发送 HTML 内容，没有任何头部！
        # 这就是 HTTP/0.9 和后续版本最大的区别：
        #   HTTP/1.0+ 会先发 "HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n\r\n"
        #   HTTP/0.9  什么都不加，直接就是 HTML。
        client_socket.sendall(response)
        print(f"[完成] 响应已发送，关闭连接\n")

        # HTTP/0.9 没有 keep-alive，每次响应完必须关闭连接。
        # 客户端通过"连接关闭"来判断响应结束。
        client_socket.close()

    except KeyboardInterrupt:
        print("\n\n服务器已停止。")
        break
    except Exception as e:
        print(f"[异常] {e}")
        try:
            client_socket.close()
        except:
            pass

# 清理
server_socket.close()
