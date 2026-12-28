"""測試共用：合成商品的執行資料夾與命令呼叫。"""
import contextlib
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "lslabs-geo-for-ecommerce" / "scripts"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "demo"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from gpk import cli


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def call(*argv):
    """執行命令，回傳 (狀態碼, stdout, stderr)。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


class RunCase(unittest.TestCase):
    """每個測試一份 fixtures 的可寫副本。"""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name) / "demo"
        shutil.copytree(FIXTURES, self.run_dir)

    def write(self, name, data):
        path = self.run_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def read(self, name):
        return json.loads((self.run_dir / name).read_text(encoding="utf-8"))

    def gpk(self, *argv, expect=0):
        code, out, err = call(*argv, "--run", self.run_dir)
        self.assertEqual(code, expect, out + err)
        return out + err


def facts():
    return copy.deepcopy(fixture("facts.json"))
