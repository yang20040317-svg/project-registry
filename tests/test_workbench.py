"""工作台 checkout / checkin 契约测试。

双向写回是**有损操作**，所以四道保险每一道都必须有用例守着：
  ① 指纹冲突检测（取出期间源文件被改 → 拒绝）
  ② 只认【可改】区块（【只读】区块改了不回填）
  ③ 走原闸门（状态合法性 / 竖线 / 依赖悬空，复用 set 的校验，不绕过）
  ④ 写前备份 + `--diff` 只预览

外加一条：取出来忘了还 → `check` 要报（工作台不是草稿本，是借条）。
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
REG = SKILL / "scripts" / "registry.py"


def _no_tb(r):
    return "Traceback" not in (r.stdout or "") and "Traceback" not in (r.stderr or "")


def _wb(root, rid):
    return root / ".project" / "registry" / "workbench" / f"{rid}.md"


def _edit_wb(root, rid, old, new):
    f = _wb(root, rid)
    t = f.read_text(encoding="utf-8")
    assert old in t, f"工作台里找不到 {old!r}（改测试夹具）"
    f.write_text(t.replace(old, new, 1), encoding="utf-8")


# ───────────────────────── 正常回路 ─────────────────────────

def test_checkout_writes_workbench(tmp_project, run):
    run(["add", "--type", "UI", "--name", "登录页", "--status", "在建"],
        root=tmp_project)
    r = run(["checkout", "UI-001"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    t = _wb(tmp_project, "UI-001").read_text(encoding="utf-8")
    assert "【可改】注册表行" in t
    assert "【可改】详卡 · 职责" in t
    assert "【只读】参考" in t
    assert "checkout-base" in t          # 指纹块是冲突检测的前提


def test_checkin_writes_back_row_and_card(tmp_project, run):
    run(["add", "--type", "UI", "--name", "登录页", "--status", "在建"],
        root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001", "| 在建 |", "| 可用 |")
    _edit_wb(tmp_project, "UI-001",
             "（一句话：它是什么。动词开头优先）", "承接邮箱与手机两种登录入口。")
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    assert "状态" in r.stdout and "可用" in r.stdout

    # 直接验落盘，不绕 card（card 只报"已填 / 还是占位"，不印正文）
    ent = tmp_project / ".project" / "registry" / "entities" / "UI-001.md"
    assert "承接邮箱与手机两种登录入口" in ent.read_text(encoding="utf-8")
    assert "可用" in run(["list"], root=tmp_project).stdout


def test_checkin_creates_card_when_missing(tmp_project, run):
    run(["add", "--type", "UI", "--name", "登录页", "--status", "在建"],
        root=tmp_project)
    ent = tmp_project / ".project" / "registry" / "entities" / "UI-001.md"
    ent.unlink()
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001",
             "（详卡没开，写了内容回填时自动开）", "承接登录入口。")
    assert run(["checkin", "UI-001"], root=tmp_project).returncode == 0
    assert ent.exists()


# ───────────────────────── 保险 ④：--diff 与备份 ─────────────────────────

def test_diff_does_not_write(tmp_project, run):
    """[守护] 只预览不动手——双向写回的前提是「能先看一眼」。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001", "| 在建 |", "| 可用 |")
    r = run(["checkin", "UI-001", "--diff"], root=tmp_project)
    assert r.returncode == 0
    assert "没写盘" in r.stdout, r.stdout
    assert "在建" in run(["list"], root=tmp_project).stdout   # 真没改
    assert _wb(tmp_project, "UI-001").exists()                # 工作台还在


def test_checkin_makes_backup(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001", "| 在建 |", "| 可用 |")
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert ".bak-checkin-" in r.stdout, r.stdout
    baks = list(tmp_project.glob(".project.bak-checkin-*"))
    assert baks, "写前没备份"


def test_checkin_keep_flag_preserves_workbench(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001", "| 在建 |", "| 可用 |")
    run(["checkin", "UI-001", "--keep"], root=tmp_project)
    assert _wb(tmp_project, "UI-001").exists()


# ───────────────────────── 保险 ①：冲突检测 ─────────────────────────

def test_checkin_refuses_when_source_changed(tmp_project, run):
    """[守护] 取出期间源文件被改 → 拒绝。**静默覆盖别人的改动比报错糟得多。**"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    run(["set", "UI-001", "--status", "可用"], root=tmp_project)   # 外部改了
    _edit_wb(tmp_project, "UI-001", "| 在建 |", "| 冻结 |")
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert r.returncode != 0
    assert "checkout 之后被改过" in r.stderr, r.stderr
    assert "冻结" not in run(["list"], root=tmp_project).stdout   # 没被覆盖


def test_checkin_refuses_when_card_changed(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    ent = tmp_project / ".project" / "registry" / "entities" / "UI-001.md"
    ent.write_text(ent.read_text(encoding="utf-8") + "\n- 别人补了一行\n",
                   encoding="utf-8")
    _edit_wb(tmp_project, "UI-001",
             "（一句话：它是什么。动词开头优先）", "我改的职责")
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert r.returncode != 0
    assert "详卡" in r.stderr, r.stderr


def test_force_skips_conflict_but_not_validation(tmp_project, run):
    """[守护] `--force` 跳过的只是**冲突检测**，不是**校验**。两者混了就是假闸门。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001", "| 在建 |", "| 差不多好了 |")
    r = run(["checkin", "UI-001", "--force"], root=tmp_project)
    assert r.returncode != 0, "--force 把校验也跳过了"
    assert "状态必须是" in r.stderr, r.stderr


def test_force_overwrites_stale_workbench(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    assert run(["checkout", "UI-001"], root=tmp_project).returncode != 0  # 默认拒绝
    assert run(["checkout", "UI-001", "--force"], root=tmp_project).returncode == 0


# ───────────────────────── 保险 ② / ③：区块与闸门 ─────────────────────────

def test_readonly_section_is_not_written_back(tmp_project, run):
    """[守护] 【只读】区块改了不回填——否则参考信息会被误当成事实写进去。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001",
             "- 入向依赖（谁依赖它）：无", "- 入向依赖（谁依赖它）：UI-999 乱改的")
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert r.returncode == 0
    assert "没有改动" in r.stdout, r.stdout


def test_checkin_rejects_id_change(tmp_project, run):
    """[守护] ID 永不回收是本技能底线，工作台也不能绕过。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001", "| UI-001 |", "| UI-002 |")
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert r.returncode != 0
    assert "ID 列不许改" in r.stderr, r.stderr


def test_checkin_rejects_column_reorder(tmp_project, run):
    """[守护] 列序错了还照位置写 = 把语义名写进状态列，是静默错列。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001",
             "| ID | 语义名 | 别名 | 位置 | 状态 | 依赖 | 决策 | 更新 |",
             "| ID | 状态 | 语义名 | 别名 | 位置 | 依赖 | 决策 | 更新 |")
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert r.returncode != 0
    assert "列序不对" in r.stderr, r.stderr


def test_checkin_rejects_malformed_row(tmp_project, run):
    """[守护] 竖线会撑破 markdown 表格。

    实测：表格里的竖线**必然先触发列数校验**（多一个 `|` 就多一列），
    所以 `guard_fields` 是第二道而不是第一道。断言只绑"拒写"，不绑哪一道拦的——
    绑了具体那一道，就等于把实现细节写进测试。
    """
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001", "| 甲 |", "| 甲|乙 |")
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert r.returncode != 0
    assert ("竖线" in r.stderr) or ("列" in r.stderr), r.stderr
    assert "甲" in run(["list"], root=tmp_project).stdout      # 原样没被写坏


def test_checkin_gates_dangling_deps(tmp_project, run):
    """[守护] 依赖闸门不许被工作台绕过。

    ⚠ `gate_deps` 走的是 **stdout + rc=2**（不是 `die()` 的 stderr + rc=1），
    这是它既有的约定（SKILL.md:54/182 写明写入那道门 rc=2）。断言别只查 stderr。
    """
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001", "| 在建 |  |", "| 在建 | UI-999 |")
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert r.returncode != 0
    assert "UI-999" in (r.stdout + r.stderr), r.stdout + r.stderr


def test_checkin_allow_dangling_deps_passes_through(tmp_project, run):
    """例外出口要真的能用（且回显），否则闸门只能靠 --force 绕过。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    run(["checkout", "UI-001"], root=tmp_project)
    _edit_wb(tmp_project, "UI-001", "| 在建 |  |", "| 在建 | UI-999 |")
    r = run(["checkin", "UI-001", "--allow-dangling-deps"], root=tmp_project)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "已放行" in r.stdout, r.stdout


# ───────────────────────── 悬挂工作台 ─────────────────────────

def test_check_warns_unreturned_workbench(tmp_project, run):
    """[守护] 取出来忘了还是这套机制最容易出的洞：改动永远不落地，还毫无迹象。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    before = run(["check"], root=tmp_project)
    assert "工作台" not in before.stdout
    run(["checkout", "UI-001"], root=tmp_project)
    r = run(["check"], root=tmp_project)
    assert r.returncode == 0
    assert "工作台文件还没回填" in r.stdout, r.stdout


def test_checkin_without_checkout_dies(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "在建"], root=tmp_project)
    r = run(["checkin", "UI-001"], root=tmp_project)
    assert r.returncode != 0
    assert "checkout" in r.stderr, r.stderr


def test_workbench_commands_guarded_without_project(tmp_path):
    for cmd in ("checkout", "checkin"):
        r = subprocess.run([sys.executable, str(REG), cmd, "UI-001"],
                           cwd=str(tmp_path), capture_output=True, text=True,
                           encoding="utf-8")
        assert r.returncode != 0
        assert ".project" in r.stderr, r.stderr
