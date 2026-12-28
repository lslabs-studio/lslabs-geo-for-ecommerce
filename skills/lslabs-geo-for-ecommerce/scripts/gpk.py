"""入口：python scripts/gpk.py <命令>。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# 入口檔與套件同名。直接執行時本檔是 __main__，套件目錄會優先於 gpk.py 被載入。
from gpk.cli import main

if __name__ == "__main__":
    sys.exit(main())
