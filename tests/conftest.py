"""pytest 公共夹具：使用随程序分发的真实行政区划数据，构造隔离的临时数据库。"""
from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

# 测试隔离：把 APPDATA / LOCALAPPDATA / STAMPALBUM_HOME 指向临时目录，避免测试写入
# 用户真实的设置文件、瓦片缓存或备份目录（v3.1 起配置只落在程序目录 home_root）。
_TEST_HOME = tempfile.mkdtemp(prefix="stampalbum_tests_")
os.environ["APPDATA"] = _TEST_HOME
os.environ["LOCALAPPDATA"] = _TEST_HOME
os.environ["STAMPALBUM_HOME"] = tempfile.mkdtemp(prefix="stampalbum_home_")

ROOT = Path(__file__).resolve().parents[1]
PC_DIR = ROOT / "pc"
if str(PC_DIR) not in sys.path:
    sys.path.insert(0, str(PC_DIR))

from app import db, repo  # noqa: E402


def make_png(color=(31, 122, 92), size=(64, 64)) -> bytes:
    from PIL import Image
    image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture()
def empty_db(tmp_path):
    path = tmp_path / "empty.db"
    db.migrate(path)
    return str(path)


@pytest.fixture()
def seeded_db(tmp_path):
    path = tmp_path / "seeded.db"
    db.migrate(path)
    conn = db.connect(path)
    try:
        ids = []
        for province, city, county, name in [
            ("江西省", "南昌市", "东湖区", "公园邮政所"),
            ("江西省", "南昌市", "西湖区", "西湖邮政所"),
            ("浙江省", "杭州市", "西湖区", "断桥邮政所"),
        ]:
            ids.append(repo.add_office(conn, province, city, county, name))
        repo.save_postmark(conn, ids[0], 1, "首枚", 1, "纪念戳")
        repo.save_postmark(conn, ids[1], 1, "", 0, "")
        repo.add_image(conn, ids[0], make_png())
        repo.log_event(conn, "update", "初始化测试数据")
    finally:
        conn.close()
    return str(path)


@pytest.fixture()
def real_copy(tmp_path):
    source = ROOT / "data" / "Post.db"
    if not source.exists():
        pytest.skip("缺少真实数据库样本")
    target = tmp_path / "real.db"
    shutil.copy(source, target)
    db.migrate(target)
    return str(target)