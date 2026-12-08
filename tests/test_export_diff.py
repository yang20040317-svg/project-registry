"""`export` / `diff` 契约测试 —— 两个**对外出口**命令（此前零测试）。

`export` 产出 manifest.json，是**唯一对外出口**（Serena 对账与 Archify IR 都吃这一份）；
`diff` 产出架构演进 + 机器收据。两者都是「**产出给别人读的**」——
这类命令零测试的危险在于：坏了不报错，只是**别人读到的东西悄悄错了**。

收据那条（陷阱 16）单独守：收据号称只由资产集合与计数决定，
那么**改文件名就不该改收据**——否则「过一周再跑，收据没变就说明架构没动」
这条核心用法天然失效（按日期命名是常规做法）。
"""

import json
from pathlib import Path

import pytest


def _both(r):
    return (r.stdout or "") + (r.stderr or "")


def _manifest(tmp, run, dest):
    r = run(["export", "--out", str(dest)], root=tmp)
    assert r.returncode == 0, _both(r)
    return json.loads(Path(dest).read_text(encoding="utf-8"))


# ——— export ———

def test_export_writes_manifest(tmp_project, run):
    r = run(["export"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert (tmp_project / ".project" / "registry" / "manifest.json").exists()


def test_export_reports_counts(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], tmp_project)
    r = run(["export"], root=tmp_project)
    out = _both(r)
    assert "已导出" in out
    assert "1 资产" in out, out
    assert "机器可读出口" in out, out        # 明说这份是给机器吃的


def test_manifest_has_the_contract_shape(tmp_project, run):
    """对外出口的形状就是契约：下游按这些键取值，少一个就静默取空。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], tmp_project)
    run(["export"], root=tmp_project)
    d = json.loads((tmp_project / ".project" / "registry" / "manifest.json")
                   .read_text(encoding="utf-8"))
    for k in ("schema", "project", "type", "scale", "assets",
              "decisions", "openLoops", "positioning", "generated"):
        assert k in d, f"manifest 缺键 {k}：{sorted(d)}"


def test_manifest_asset_fields(tmp_project, run):
    run(["add", "--type", "UI", "--name", "登录页", "--status", "可用",
         "--path", "src/ui/a.ts"], tmp_project)
    run(["export"], root=tmp_project)
    d = json.loads((tmp_project / ".project" / "registry" / "manifest.json")
                   .read_text(encoding="utf-8"))
    a = d["assets"][0]
    for k in ("id", "type", "name", "alias", "path", "status", "deps",
              "decisions", "updated"):
        assert k in a, f"asset 缺字段 {k}：{sorted(a)}"
    assert a["id"] == "UI-001"
    assert a["status"] == "可用"


def test_export_out_creates_missing_dirs(tmp_project, run):
    dest = tmp_project / "deep" / "nested" / "m.json"
    r = run(["export", "--out", str(dest)], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert dest.exists()


def test_export_reports_unwritable_out(tmp_project, run):
    """[守护] 写不了要说出来，不能静默成功——下游会以为拿到了新 manifest。"""
    blocker = tmp_project / "iam-a-file"
    blocker.write_text("x", encoding="utf-8")
    r = run(["export", "--out", str(blocker / "m.json")], root=tmp_project)
    assert r.returncode != 0, "写不了居然报成功"
    assert "写不了" in _both(r), _both(r)


def test_export_outside_project_dies(tmp_path, run):
    r = run(["export"], root=tmp_path)
    assert r.returncode != 0
    assert "init" in _both(r)


# ——— diff ———

def test_diff_writes_md_and_json(tmp_project, run):
    base = tmp_project / "base.json"
    _manifest(tmp_project, run, base)
    run(["add", "--type", "UI", "--name", "乙", "--status", "在建"], tmp_project)
    head = tmp_project / "head.json"
    _manifest(tmp_project, run, head)
    r = run(["diff", str(base), str(head)], root=tmp_project)
    assert r.returncode == 0, _both(r)
    reg = tmp_project / ".project" / "registry"
    assert (reg / "architecture-delta.md").exists()
    assert (reg / "architecture-delta.json").exists()


def test_diff_counts_added(tmp_project, run):
    base = tmp_project / "base.json"
    _manifest(tmp_project, run, base)
    run(["add", "--type", "UI", "--name", "乙", "--status", "在建"], tmp_project)
    head = tmp_project / "head.json"
    _manifest(tmp_project, run, head)
    r = run(["diff", str(base), str(head)], root=tmp_project)
    assert "新增 1" in _both(r), _both(r)
    assert "收据" in _both(r)


def test_diff_identical_manifests_report_zero(tmp_project, run):
    base = tmp_project / "base.json"
    _manifest(tmp_project, run, base)
    r = run(["diff", str(base), str(base)], root=tmp_project)
    out = _both(r)
    assert "新增 0" in out and "移除 0" in out and "变更 0" in out, out


def test_diff_detects_changed_status(tmp_project, run):
    """[守护] 状态变了要算「变更」——只数新增/移除会漏掉最常见的演进。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], tmp_project)
    base = tmp_project / "base.json"
    _manifest(tmp_project, run, base)
    run(["set", "UI-001", "--status", "可用"], root=tmp_project)
    head = tmp_project / "head.json"
    _manifest(tmp_project, run, head)
    r = run(["diff", str(base), str(head)], root=tmp_project)
    assert "变更 1" in _both(r), _both(r)


def test_receipt_is_independent_of_filenames(tmp_project, run):
    """[守护·陷阱 16] 收据只由资产集合与计数决定 —— **改文件名不该改收据**。

    否则「过一周再跑，收据没变就说明架构没动」这条核心用法天然失效
    （`baseline-<日期>.json` 是最常规的命名）。
    """
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], tmp_project)
    b1, h1 = tmp_project / "base.json", tmp_project / "head.json"
    _manifest(tmp_project, run, b1)
    run(["add", "--type", "UI", "--name", "乙", "--status", "在建"], tmp_project)
    _manifest(tmp_project, run, h1)
    r1 = run(["diff", str(b1), str(h1)], root=tmp_project)
    # 先确认收据真的打印了——否则下面 split 拿到整段文本，两个都相等就白过了
    assert "收据" in _both(r1), f"没打印收据：{_both(r1)}"
    rec1 = _both(r1).split("收据")[-1].strip()
    assert rec1 and len(rec1) >= 8, f"收据不像哈希：{rec1!r}"

    # 同样内容，只换文件名（模拟按日期命名）
    b2 = tmp_project / "baseline-2026-10-07.json"
    h2 = tmp_project / "baseline-2026-10-08.json"
    b2.write_text(b1.read_text(encoding="utf-8"), encoding="utf-8")
    h2.write_text(h1.read_text(encoding="utf-8"), encoding="utf-8")
    r2 = run(["diff", str(b2), str(h2)], root=tmp_project)
    rec2 = _both(r2).split("收据")[-1].strip()

    assert rec1 == rec2, (f"收据被文件名污染了：{rec1} vs {rec2}\n"
                          f"（按日期命名是常规做法，这会让收据不可核验）")
