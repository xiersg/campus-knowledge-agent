"""并发冒烟：注册 → 载入示例课表 → 50 并发对话查询。"""
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, r"D:\PythonProject\campus-knowledge-agent")
os.environ["CAMPUS_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "campus.db")
os.environ["OPENAI_API_KEY"] = ""

from campus_agent.web import make_server


def post(base, path, payload, cookie=None):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 **({"Cookie": cookie} if cookie else {})},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode()), resp.headers.get("Set-Cookie", "")


server = make_server("127.0.0.1", 0)
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_address[1]
base = f"http://127.0.0.1:{port}"
try:
    _, cookie = post(base, "/api/register", {"student_no": "3124000099", "password": "secret12", "display_name": "压测同学"})
    post(base, "/api/sample", {}, cookie)
    questions = ["明天有什么课？", "本周课表", "操作系统课室和老师是谁？", "最近有什么考试？", "分析一下我的成绩"]
    started = time.time()
    errors = []

    def ask(i):
        try:
            body, _ = post(base, "/api/chat", {"session_id": f"load{i % 5}", "message": questions[i % 5]}, cookie)
            return bool(body.get("reply"))
        except Exception as exc:
            errors.append(exc)
            return False

    with ThreadPoolExecutor(max_workers=50) as pool:
        results = list(pool.map(ask, range(50)))
    elapsed = time.time() - started
    print(f"concurrency=50 ok={sum(results)}/50 failed={len(errors)} total={elapsed:.2f}s avg={elapsed/50*1000:.0f}ms/req")
    for exc in errors[:3]:
        print("  error:", exc)
finally:
    server.shutdown()
    server.server_close()
    server.app.close()
