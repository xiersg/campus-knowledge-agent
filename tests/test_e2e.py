"""端到端测试：以真实子进程启动服务，走真实 TCP 完成注册、导入、对话全链路。"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_ready(base: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(base + "/", timeout=2).close()
            return
        except OSError:
            time.sleep(0.3)
    raise TimeoutError("服务进程在限时内没有就绪")


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self._old_db = os.environ.get("CAMPUS_DB_PATH")
        self._old_key = os.environ.get("OPENAI_API_KEY")
        env = dict(os.environ)
        env["CAMPUS_DB_PATH"] = str(Path(self._dir.name) / "campus.db")
        env["OPENAI_API_KEY"] = ""
        self.port = _free_port()
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "campus_agent", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=PROJECT_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.base = f"http://127.0.0.1:{self.port}"
        _wait_ready(self.base)

    def tearDown(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        if self.proc.stdout:
            self.proc.stdout.close()
        if self._old_db is None:
            os.environ.pop("CAMPUS_DB_PATH", None)
        else:
            os.environ["CAMPUS_DB_PATH"] = self._old_db
        if self._old_key is None:
            os.environ.pop("OPENAI_API_KEY", None)
        else:
            os.environ["OPENAI_API_KEY"] = self._old_key
        self._dir.cleanup()

    def _post(self, path: str, payload: dict, cookie: str = "") -> tuple[dict, str]:
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Cookie": cookie},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            token = response.headers.get("Set-Cookie") or cookie
            return json.loads(response.read().decode("utf-8")), token

    def test_full_chain_over_real_process(self):
        page = urllib.request.urlopen(self.base + "/", timeout=10).read().decode("utf-8")
        self.assertIn("广工资讯", page)
        denied = urllib.request.Request(
            self.base + "/api/chat",
            data=b"{}",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(denied, timeout=20)
        self.assertEqual(caught.exception.code, 401)
        caught.exception.close()

        registered, cookie = self._post(
            "/api/register",
            {"student_no": "3124001001", "password": "secret12", "display_name": "端到端同学"},
        )
        self.assertTrue(registered["ok"])
        imported, _ = self._post("/api/sample", {}, cookie)
        self.assertGreaterEqual(imported["courses"], 1)

        answered, _ = self._post(
            "/api/chat",
            {"session_id": "e2e", "message": "操作系统的老师和课室是什么？"},
            cookie,
        )
        self.assertIn("周老师", answered["reply"])
        self.assertIn("工学2号馆 214", answered["reply"])
        self.assertTrue(answered["traces"], "真实进程的回答应带工具调用痕迹")

        reminded, _ = self._post(
            "/api/chat",
            {"session_id": "e2e-exam", "message": "最近有什么考试？"},
            cookie,
        )
        self.assertIn("考试", reminded["reply"])


if __name__ == "__main__":
    unittest.main()
