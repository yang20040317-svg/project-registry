"""单资产全景卡（card）+ 详卡下沉到 L/M 档 的契约测试。

起因：ID 有了，但没有「把单个 ID 拎出来看一眼」这个动作。
想知道 MOD-005 到底怎么回事，原先要翻注册表 + 14 张 ADR + 8 个会话 + 开环 + 详卡，五个地方。
`card` 就是把这五处聚成一张——只读，`--write` 只补开缺失的详卡（幂等）。

带 [守护] 标记的用例，是对本次两处改动的回归闸门。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
REG = SKILL / "scripts" / "registry.py"


def _no_tb(r):
    return "Traceback" not in (r.stdout or "") and "Traceback" not in (r.stderr or "")


def _ent(root, rid):
    return root / ".project" / "registry" / "entities" / f"{rid}.md"


def _open_loops(root, rows):
    (root / ".project" / "memory").mkdir(parents=True, exist_ok=True)
    L = ["# 开环 · demo", "",
         "| 事项 | 卡在哪 | 关联资产 | 登记日 |", "|---|---|---|---|"]
    L += [f"| {a} | {b} | {c} | 10-07 |" for a, b, c in rows]
    L += ["", "## 已闭环", "",
          "| 事项 | 卡在哪 | 关联资产 | 登记日 | 闭环日 |", "|---|---|---|---|---|", ""]
    (root / ".project" / "memory" / "open-loops.md").write_text(
        "\n".join(L), encoding="utf-8")


def _decision(root, num, body):
    d = root / ".project" / "memory" / "decisions"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"ADR-{num:03d}-x.md").write_text(body, encoding="utf-8")


def _force_deps(root, rid, deps):
    """直接改表造出 add 会拦下的依赖（未登记 / 已废弃）——写入闸门不许绕过，
    所以只能改表；card 是读命令，正该把它报出来。"""
    idx = root / ".project" / "registry" / "index.md"
    lines = idx.read_text(encoding="utf-8").splitlines()
    for i, ln in enumerate(lines):
        if ln.strip().startswith(f"| {rid} |"):
            c = [x.strip() for x in ln.strip().strip("|").split("|")]
            c[5] = deps
            lines[i] = "| " + " | ".join(c) + " |"
            break
    idx.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ───────────────────────── 详卡下沉到 L / M ─────────────────────────

@pytest.mark.parametrize("scale", ["L", "M", "F"])
def test_entity_card_created_at_every_scale(tmp_path, run, scale):
    """[守护] 详卡不分档位。只有 F 档开卡的话，大多数项目没有地方写
    职责 / 边界 / 事实来源 —— 单资产优化就没有落点。"""
    r = run(["init", "--name", "demo", "--type", "custom", "--scale", scale],
            root=tmp_path)
    assert r.returncode == 0, r.stderr
    run(["add", "--type", "UI", "--name", "登录页", "--status", "构思"],
        root=tmp_path)
    assert _ent(tmp_path, "UI-001").exists(), f"{scale} 档没开详卡"


def test_check_aggregates_card_warn_on_light_scale(tmp_project, run):
    """[守护] L/M 档只给**一条聚合 WARN**，不许逐条刷屏。

    刷屏的闸门等于没有闸门：真实项目 28 条资产会瞬间多 28 行，
    人只会整体忽略掉（与 D3「存量历史账一开闸就逼人绕过」同源）。
    """
    for n in ("甲", "乙"):
        run(["add", "--type", "UI", "--name", n, "--status", "构思"], root=tmp_project)
    r = run(["check"], root=tmp_project)
    assert r.returncode == 0, r.stdout
    assert "2 个资产的详卡还没填职责/边界" in r.stdout, r.stdout
    assert "F 档" not in r.stdout, r.stdout          # 不该冒出 F 档口径
    assert len([l for l in r.stdout.splitlines() if "详卡" in l]) == 1, r.stdout


def test_check_still_itemizes_on_F_scale(tmp_path, run):
    """[守护] F 档维持逐条点名（下沉不许把 F 档的严格度一起降下来）。"""
    run(["init", "--name", "demo", "--type", "custom", "--scale", "F"], root=tmp_path)
    run(["add", "--type", "UI", "--name", "甲", "--status", "构思"], root=tmp_path)
    r = run(["check"], root=tmp_path)
    assert "F 档详卡没填职责/边界" in r.stdout, r.stdout


# ───────────────────────── card：本体与事实来源 ─────────────────────────

def test_card_shows_row_fields(tmp_project, run):
    run(["add", "--type", "UI", "--name", "登录页", "--status", "在建",
         "--path", "src/a.ts"], root=tmp_project)
    r = run(["card", "UI-001"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    for frag in ("UI-001", "登录页", "UI", "在建", "src/a.ts"):
        assert frag in r.stdout, f"{frag} 不在输出里：{r.stdout}"


def test_card_flags_done_without_fact_source(tmp_project, run):
    """[守护] 与 progress / check 同一口径：标了完成却拿不出事实来源。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], root=tmp_project)
    r = run(["card", "UI-001"], root=tmp_project)
    assert "没填位置" in r.stdout, r.stdout
    assert "填不出事实来源就不该标完成" in r.stdout, r.stdout


def test_card_flags_ghost_path(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用",
         "--path", "src/nope.ts"], root=tmp_project)
    r = run(["card", "UI-001"], root=tmp_project)
    assert "文件不存在" in r.stdout, r.stdout
    assert "幽灵引用" in r.stdout, r.stdout


def test_card_marks_landed_path(tmp_project, run):
    (tmp_project / "src").mkdir()
    (tmp_project / "src" / "a.ts").write_text("// a\n", encoding="utf-8")
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用",
         "--path", "src/a.ts"], root=tmp_project)
    r = run(["card", "UI-001"], root=tmp_project)
    assert "✓ 存在" in r.stdout, r.stdout
    assert "幽灵引用" not in r.stdout, r.stdout


# ───────────────────────── card：依赖 ─────────────────────────

def test_card_shows_reverse_deps(tmp_project, run):
    """入向依赖是 card 的核心增量——注册表那一行只写了出向。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], root=tmp_project)
    run(["add", "--type", "UI", "--name", "乙", "--status", "构思",
         "--deps", "UI-001"], root=tmp_project)
    r = run(["card", "UI-001"], root=tmp_project)
    assert "← UI-002" in r.stdout, r.stdout


def test_card_flags_unregistered_and_retired_deps(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], root=tmp_project)
    run(["add", "--type", "UI", "--name", "乙", "--status", "废弃"], root=tmp_project)
    _force_deps(tmp_project, "UI-001", "UI-999, UI-002")
    r = run(["card", "UI-001"], root=tmp_project)
    assert "UI-999（未登记）" in r.stdout, r.stdout
    assert "依赖链断了" in r.stdout, r.stdout
    assert "依赖了未登记的 UI-999" in r.stdout, r.stdout


# ───────────────────────── card：记忆层 / 开环 ─────────────────────────

def test_card_collects_mentions_with_line_numbers(tmp_project, run):
    """[守护] 这就是「翻五个文件」的解药：决策卡里提到它的地方要给 文件:行号。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], root=tmp_project)
    _decision(tmp_project, 1, "# ADR-001\n\n- 关联资产：UI-001\n\n正文无关。\n")
    r = run(["card", "UI-001"], root=tmp_project)
    assert "ADR-001" in r.stdout, r.stdout
    assert "提及" in r.stdout, r.stdout
    assert ":3" in r.stdout, r.stdout           # 第 3 行提到它（1=标题 2=空行）
    assert "关联资产" in r.stdout, r.stdout      # 且带上原文，能直接看上下文


def test_card_shows_own_open_loops(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], root=tmp_project)
    _open_loops(tmp_project, [("卡住的事", "等 M1", "UI-001"),
                              ("别人的事", "等 M2", "UI-002")])
    r = run(["card", "UI-001"], root=tmp_project)
    assert "卡住的事" in r.stdout, r.stdout
    assert "别人的事" not in r.stdout, r.stdout     # 不属于它的不许混进来


def test_card_says_when_memory_is_silent(tmp_project, run):
    """「记忆层没有」要明说——沉默和「查过了，没有」不是一回事。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], root=tmp_project)
    r = run(["card", "UI-001"], root=tmp_project)
    assert "记忆层里没有" in r.stdout, r.stdout


# ───────────────────────── card：--write 与错误处理 ─────────────────────────

def test_card_write_creates_missing_card(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用",
         "--path", "src/a.ts"], root=tmp_project)
    _ent(tmp_project, "UI-001").unlink()
    r = run(["card", "UI-001", "--write"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    assert "已补开" in r.stdout, r.stdout
    assert _ent(tmp_project, "UI-001").exists()


def test_card_write_is_idempotent(tmp_project, run):
    """[守护] 补开不许覆盖——人写了内容再跑一次 --write，内容必须还在。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], root=tmp_project)
    _ent(tmp_project, "UI-001").write_text("# 我手写的\n", encoding="utf-8")
    run(["card", "UI-001", "--write"], root=tmp_project)
    assert "我手写的" in _ent(tmp_project, "UI-001").read_text(encoding="utf-8")


def test_card_without_write_does_not_create(tmp_project, run):
    """只读是 B 的前提：不带 --write 就不许碰磁盘。"""
    run(["add", "--type", "UI", "--name", "甲", "--status", "可用"], root=tmp_project)
    _ent(tmp_project, "UI-001").unlink()
    r = run(["card", "UI-001"], root=tmp_project)
    assert not _ent(tmp_project, "UI-001").exists()
    assert "未开卡" in r.stdout, r.stdout


def test_card_unknown_id_dies_with_candidates(tmp_project, run):
    run(["add", "--type", "UI", "--name", "甲", "--status", "构思"], root=tmp_project)
    r = run(["card", "UI-999"], root=tmp_project)
    assert r.returncode != 0
    assert "没有 UI-999" in r.stderr, r.stderr
    assert "UI-001" in r.stderr, r.stderr          # 给候选，别只说"没有"


def test_card_guarded_without_project(tmp_path):
    r = subprocess.run([sys.executable, str(REG), "card", "UI-001"],
                       cwd=str(tmp_path), capture_output=True, text=True,
                       encoding="utf-8")
    assert r.returncode != 0
    assert ".project" in r.stderr, r.stderr
