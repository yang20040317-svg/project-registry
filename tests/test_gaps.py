"""`check --gaps` 契约测试：全量缺口清单。

起因很具体：28 条资产的项目，`check` 只点名 **3 个**（WARN 为了不刷屏截断），
而排优先级时最需要的恰恰是「剩下那 25 个是谁」。`--gaps` 补的就是这个缺口。

设计约束：**与 warns 同源，只换输出形态**。不是第二套算法——
两套算法迟早漂移成「一个数两个值」（本技能自己记过的坑）。
"""

from pathlib import Path
import re

import pytest

SKILL = Path(__file__).resolve().parents[1]

ID_RE = re.compile(r"\b([A-Z][A-Z0-9_-]*-\d{2,6})\b")


def _ids_in_gaps(out):
    """从 --gaps 输出里抽 ID。类别标题行含「N 条」，天然不会被误抽。"""
    ids = set()
    for ln in out.splitlines():
        s = ln.strip()
        if not s or s.startswith(("===", "逐条", "单个", "无（")):
            continue
        if " 条" in s:                      # 类别标题行
            continue
        ids.update(ID_RE.findall(s))
    return ids


def _ids_in(text):
    return set(ID_RE.findall(text))


def test_gaps_lists_every_id_not_just_the_sampled_three(tmp_project, run):
    """[守护] 不截断——这是 --gaps 存在的唯一理由。"""
    for i in range(10):
        run(["add", "--type", "UI", "--name", f"页{i}", "--status", "构思"],
            root=tmp_project)
    w = run(["check"], root=tmp_project)
    assert "…" in w.stdout, "WARN 应当仍是截断的（对照）"
    g = run(["check", "--gaps"], root=tmp_project)
    assert g.returncode == 0
    got = _ids_in_gaps(g.stdout)
    want = {f"UI-{i:03d}" for i in range(1, 11)}
    assert want <= got, f"清单漏了：{sorted(want - got)}"


def test_gaps_groups_by_kind(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], root=tmp_project)
    run(["add", "--type", "UI", "--name", "乙", "--status", "可用",
         "--path", "src/nope.ts"], root=tmp_project)
    run(["add", "--type", "UI", "--name", "丙", "--status", "构思"], root=tmp_project)
    g = run(["check", "--gaps"], root=tmp_project)
    for kind in ("标了完成却没填事实来源", "位置指向的文件不存在",
                 "构思未落盘", "详卡没填职责"):
        assert kind in g.stdout, f"{kind} 没分组出来：{g.stdout}"


def test_gaps_and_warns_agree(tmp_project, run):
    """[守护] 同源：WARN 里点名的那几个，必须在清单里也能找到（不许两套算法）。"""
    for i in range(5):
        run(["add", "--type", "UI", "--name", f"页{i}", "--status", "可用"],
            root=tmp_project)
    w = run(["check"], root=tmp_project)
    g = run(["check", "--gaps"], root=tmp_project)
    named = _ids_in(w.stdout)
    got = _ids_in_gaps(g.stdout)
    assert named and named <= got, f"WARN 点名的 {named} 不在清单里：{got}"


def test_gaps_keeps_check_exit_code(tmp_project, run):
    """--gaps 是 check 的**输出模式**，不是新闸门：该红还得红。"""
    run(["add", "--type", "UI", "--name", "乙", "--status", "可用",
         "--path", "src/nope.ts"], root=tmp_project)
    g = run(["check", "--gaps"], root=tmp_project)
    assert g.returncode == 1, g.stdout
    assert "位置指向的文件不存在" in g.stdout


def test_gaps_says_when_nothing_to_do(tmp_project, run):
    g = run(["check", "--gaps"], root=tmp_project)
    assert "没有待补的项" in g.stdout, g.stdout


def test_gaps_reports_missing_card_separately(tmp_project, run):
    """未开卡 ≠ 没填职责：前者连落点都没有，处理方式不一样（card --write）。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "构思"], root=tmp_project)
    ent = tmp_project / ".project" / "registry" / "entities" / "UI-001.md"
    ent.unlink()
    g = run(["check", "--gaps"], root=tmp_project)
    assert "详卡未开卡" in g.stdout, g.stdout
    assert "UI-001" in g.stdout
