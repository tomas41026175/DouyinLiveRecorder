"""重啟錄影程式時：exe 要有自己的主控台（沒有會馬上結束），但不能跳出視窗。"""
import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path

WEB_UI = Path(__file__).resolve().parent.parent / "web_ui.py"


def _load():
    """只取這個函式：整個 web_ui 匯入時會開背景執行緒、讀設定檔。"""
    tree = ast.parse(WEB_UI.read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_own_hidden_console_kw")
    ns = {"os": os}
    exec(compile(ast.Module([fn], []), str(WEB_UI), "exec"), ns)
    return ns["_own_hidden_console_kw"]


class HiddenConsoleTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "主控台視窗只有 Windows 有")
    def test_child_has_a_console_but_no_visible_window(self):
        probe = ("import ctypes, sys; k = ctypes.windll.kernel32; h = k.GetConsoleWindow(); "
                 "sys.exit((1 if k.GetConsoleCP() else 0) + (2 if h and ctypes.windll.user32.IsWindowVisible(h) else 0))")
        self.assertEqual(subprocess.run([sys.executable, "-c", probe], timeout=30, **_load()()).returncode, 1)

    def test_restart_uses_it(self):
        src = WEB_UI.read_text(encoding="utf-8")
        self.assertIn("close_fds=True, **_own_hidden_console_kw())", src)


if __name__ == "__main__":
    unittest.main()
