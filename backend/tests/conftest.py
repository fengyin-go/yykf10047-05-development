"""测试环境配置：使用独立的临时数据库，避免污染开发库。"""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="workbench-test-")
os.environ.setdefault("WORKBENCH_DB", os.path.join(_tmp, "workbench.sqlite3"))
