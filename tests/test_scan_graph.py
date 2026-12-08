"""`scan` / `graph` 契约测试 —— modules/05「机制的唯一权威」里两个零测试命令。

eval-01：modules/05 全家（scan / audit / diff / graph）零端到端测试，
而 SKILL.md 称它是**机制的唯一权威**。此前只有 `test_pure.py` 盖了共享的
`_fanout_map` 纯函数——**算法有人守，两个命令本身没人守**。

最小夹具（实测确认）：`src/ui/a.ts` 里 `import "../core/b"` + `src/core/b.ts`
→ 文件 3 / 有效行 4 / 项目内边 1。**不需要先登记资产**。
"""

import json
from pathlib import Path

import pytest


def _both(r):
    return (r.stdout or "") + (r.stderr or "")


@pytest.fixture
def code(tmp_project, run):
    """三层源码：一条跨层导入 + 一个孤立文件。"""
    (tmp_project / "src" / "ui").mkdir(parents=True)
    (tmp_project / "src" / "core").mkdir(parents=True)
    (tmp_project / "src" / "ui" / "a.ts").write_text(
        'import { b } from "../core/b";\nexport const a = b;\n', encoding="utf-8")
    (tmp_project / "src" / "core" / "b.ts").write_text(
        "export const b = 1;\n", encoding="utf-8")
    (tmp_project / "src" / "ui" / "orphan.ts").write_text(
        "export const o = 1;\n", encoding="utf-8")
    return tmp_project


# ——— scan ———

def test_scan_writes_both_outputs(code, run):
    r = run(["scan"], root=code)
    assert r.returncode == 0, _both(r)
    reg = code / ".project" / "registry"
    assert (reg / "imports.json").exists()
    assert (reg / "imports.md").exists()


def test_scan_reports_file_and_edge_counts(code, run):
    """读数必须说出来：文件 / 有效行 / 项目内边。"""
    r = run(["scan"], root=code)
    out = _both(r)
    assert "文件 3" in out, out
    assert "项目内边 1" in out, out      # ui/a.ts → core/b.ts 那条


def test_scan_reports_declared_vs_imported(code, run):
    """漏声明 / 多声明 是 scan 的核心价值：代码说的 vs 注册表说的。"""
    r = run(["scan"], root=code)
    out = _both(r)
    assert "漏声明" in out and "多声明" in out, out


def test_scan_json_has_stats_and_files(code, run):
    """机器可读那份必须带 stats / files，否则下游只能再去解析 md。"""
    run(["scan"], root=code)
    d = json.loads((code / ".project" / "registry" / "imports.json")
                   .read_text(encoding="utf-8"))
    assert "stats" in d and "files" in d
    assert d["stats"]["files"] == 3, d["stats"]
    assert d["schema"] == "project-registry/imports@1"


def test_scan_honors_ext_filter(code, run):
    """--ext 收窄后缀后，扫到的文件数必须跟着变——否则这个参数就是摆设。"""
    r = run(["scan", "--ext", ".ts"], root=code)
    assert r.returncode == 0, _both(r)
    d = json.loads((code / ".project" / "registry" / "imports.json")
                   .read_text(encoding="utf-8"))
    assert d["stats"]["files"] == 3, d["stats"]
    r2 = run(["scan", "--ext", ".py"], root=code)
    d2 = json.loads((code / ".project" / "registry" / "imports.json")
                    .read_text(encoding="utf-8"))
    assert d2["stats"]["files"] == 0, d2["stats"]


def test_scan_outside_project_dies(tmp_path, run):
    r = run(["scan"], root=tmp_path)
    assert r.returncode != 0
    assert "init" in _both(r)


# ——— graph ———

def test_graph_writes_dependencies_md(tmp_project, run):
    r = run(["graph"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert (tmp_project / ".project" / "registry" / "dependencies.md").exists()


def test_graph_reports_three_counts(tmp_project, run):
    """循环依赖 / 上帝资产 / 悬空引用——三项都要报，缺一项就是漏报。"""
    r = run(["graph"], root=tmp_project)
    out = _both(r)
    for k in ("循环依赖", "上帝资产", "悬空引用"):
        assert k in out, f"没报「{k}」：{out}"


def test_graph_shows_declared_dependency(tmp_project, run):
    """登记了依赖就该画出来：A 依赖 B，dependencies.md 里得有 B。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], tmp_project)
    run(["add", "--type", "UI", "--name", "乙", "--status", "可用",
         "--deps", "UI-001"], tmp_project)
    r = run(["graph"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    md = (tmp_project / ".project" / "registry" / "dependencies.md").read_text(
        encoding="utf-8")
    assert "UI-001" in md, md[:400]


def test_graph_detects_cycle(tmp_project, run):
    """[守护] 循环依赖是 graph 存在的理由之一，必须测得出来。

    造法：A 先登记、B 依赖 A，再把 A 的依赖改成 B（顺序反过来 add 会挡）。
    """
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], tmp_project)
    run(["add", "--type", "UI", "--name", "乙", "--status", "可用",
         "--deps", "UI-001"], tmp_project)
    s = run(["set", "UI-001", "--deps", "UI-002"], root=tmp_project)
    assert s.returncode == 0, f"set --deps 失败：{_both(s)}"
    r = run(["graph"], root=tmp_project)
    out = _both(r)
    assert "循环依赖 1" in out, f"环没测出来：{out}"


def test_graph_outside_project_dies(tmp_path, run):
    r = run(["graph"], root=tmp_path)
    assert r.returncode != 0
    assert "init" in _both(r)
