"""「位置」列装的是**事实来源**，不只有路径。

起因是一处自相矛盾（实测复现）：SKILL.md 防假绿第 2 条教
「位置列填事实来源（`文件:行号` / 能跑出来的命令）」，
但 check / card / close / checkout 把整串当路径做 exists()——
于是**照文档填 → check 报错 rc=1；不填 → progress 又点名「没填事实来源」**，
两条路都错。`loc_path()` 是那处修复点。

本文件守两件事，缺一不可：
  ① 技能教的写法必须被接受（否则文档与代码继续互相打脸）
  ② 幽灵路径必须照红（否则等于把修闸门改成拆闸门）
"""

from pathlib import Path

import pytest

import registry as R

SKILL = Path(__file__).resolve().parents[1]


@pytest.fixture
def proj(tmp_project, run):
    """带一个真实存在的文件的最小项目。"""
    d = tmp_project / "src" / "rpt"
    d.mkdir(parents=True, exist_ok=True)
    (d / "recon.ts").write_text("export const x = 1;\n", encoding="utf-8")
    return tmp_project


def _add(proj, run, name, loc, status="可用"):
    r = run(["add", "--type", "UI", "--name", name,
             "--status", status, "--path", loc], root=proj)
    assert r.returncode == 0, (r.stdout, r.stderr)
    return r


# ——— ① 纯函数：事实来源 → 可校验路径（None = 不适用，不是通过）———

@pytest.mark.parametrize("loc,want", [
    ("src/a.ts", "src/a.ts"),           # 纯路径
    ("src/a.ts:12", "src/a.ts"),        # 文件:行号
    ("src/a.ts:12-20", "src/a.ts"),     # 文件:行号区间
    ("npm run verify", None),           # 命令
    ("make test", None),                # 命令
    ("pytest -q", None),                # 命令
    ("", None),                         # 空
    ("-", None),                        # 占位
    ("无", None),                        # 占位
    ("N/A", None),                      # 占位
    ("https://x.dev/a", None),          # 网络引用
])
def test_loc_path_parses_fact_source(loc, want):
    """[守护] 解析表：行号是注解要剥掉，命令/占位/URL 不适用。"""
    assert R.loc_path(loc) == want


def test_loc_path_none_means_not_applicable_not_pass():
    """[守护] None 的语义。若误当成「通过」，命令类来源会把幽灵路径闸门整条骗开。"""
    assert R.loc_path("npm run verify") is None
    # 反证：幽灵路径必须仍返回可校验的路径，不能被当成不适用
    assert R.loc_path("src/nope.ts") == "src/nope.ts"


# ——— ② 端到端：技能教的写法不再被误杀 ———

@pytest.mark.parametrize("loc", [
    "src/rpt/recon.ts",
    "src/rpt/recon.ts:12",
    "src/rpt/recon.ts:12-20",
    "npm run verify",
])
def test_documented_forms_pass_check(proj, run, loc):
    """[守护] 文档教的四种事实来源写法，`check` 一律不该判「位置不存在」。"""
    _add(proj, run, "资产源", loc)
    c = run(["check"], root=proj)
    assert c.returncode == 0, c.stdout
    assert "位置不存在" not in c.stdout, c.stdout


@pytest.mark.parametrize("loc", [
    "src/rpt/recon.ts:12",
    "npm run verify",
])
def test_documented_forms_not_counted_as_no_fact(proj, run, loc):
    """填了事实来源，就不该被算进「标了完成却没填来源」。"""
    _add(proj, run, "资产源", loc)
    c = run(["check", "--gaps"], root=proj)
    assert "标了完成却没填事实来源" not in c.stdout, c.stdout


# ——— ③ 闸门不许被修软 ———

def test_ghost_path_still_red(proj, run):
    """[守护·最重要] 真不存在的路径照红。这条红不了，上面几条就是白送。"""
    _add(proj, run, "幽灵资产", "src/nope.ts")
    c = run(["check"], root=proj)
    assert c.returncode == 1, c.stdout
    assert "位置不存在" in c.stdout, c.stdout
    assert "src/nope.ts" in c.stdout


def test_ghost_path_with_line_number_still_red(proj, run):
    """[守护] 剥掉行号注解后，路径本身不存在照样红——注解不能成为免检金牌。"""
    _add(proj, run, "幽灵资产", "src/nope.ts:12")
    c = run(["check"], root=proj)
    assert c.returncode == 1, c.stdout
    assert "位置不存在" in c.stdout, c.stdout


def test_ghost_path_still_in_gaps(proj, run):
    _add(proj, run, "幽灵资产", "src/nope.ts")
    g = run(["check", "--gaps"], root=proj)
    assert "位置指向的文件不存在" in g.stdout, g.stdout


# ——— ④ 四道出口口径一致（不许一个数两个值）———

def test_check_and_card_agree(proj, run):
    """[守护] check 判红 / 判绿的，card 必须说同一句话。"""
    _add(proj, run, "真路径", "src/rpt/recon.ts")
    _add(proj, run, "幽灵路", "src/nope.ts")
    c = run(["check"], root=proj)
    assert c.returncode == 1
    ok = run(["card", "UI-001"], root=proj)
    bad = run(["card", "UI-002"], root=proj)
    assert "✓ 存在" in ok.stdout, ok.stdout
    assert "✗ 文件不存在" in bad.stdout, bad.stdout


def test_card_marks_command_as_not_applicable(proj, run):
    """命令类来源要显示「不适用」，不能显示成「✗ 文件不存在」——那是谎。"""
    _add(proj, run, "命令源", "npm run verify")
    c = run(["card", "UI-001"], root=proj)
    assert "命令" in c.stdout, c.stdout
    assert "✗ 文件不存在" not in c.stdout, c.stdout


def test_checkout_workbench_marks_command_source(proj, run):
    """[守护] checkout 生成的 workbench 是给人填的，不能拿「文件不存在」误导人。"""
    _add(proj, run, "命令源", "npm run verify")
    o = run(["checkout", "UI-001"], root=proj)
    assert o.returncode == 0, (o.stdout, o.stderr)
    wb = R._wb_path(proj / ".project", "UI-001")
    assert wb.exists(), f"workbench 没生成：{wb}"
    txt = wb.read_text(encoding="utf-8")
    assert "事实来源" in txt
    assert "文件不存在" not in txt, txt


def test_checkout_workbench_keeps_ghost_visible(proj, run):
    """[守护] 反过来：幽灵路径在 workbench 里必须仍然看得见。"""
    _add(proj, run, "幽灵资产", "src/nope.ts")
    o = run(["checkout", "UI-001"], root=proj)
    assert o.returncode == 0, (o.stdout, o.stderr)
    wb = R._wb_path(proj / ".project", "UI-001")
    assert "文件不存在" in wb.read_text(encoding="utf-8")


# ——— ⑤ 占位词：没填 ≠ 填错（与 progress 同口径）———

@pytest.mark.parametrize("placeholder", ["-", "—", "无", "N/A"])
def test_placeholder_is_missing_source_not_ghost_path(proj, run, placeholder):
    """[守护] 占位词是「没填」，不该被判成「填了个不存在的路径」而升 ERROR。

    早期版本把它当路径 → rc=1 报「位置不存在」，与 progress 的口径相反
    （progress 用 blank_field 判空）。同一事实两道闸门给出相反结论，是本项目
    自己记过的坑。现在统一走 loc_path。
    """
    _add(proj, run, "占位资产", placeholder)
    c = run(["check"], root=proj)
    assert f"位置不存在：{placeholder}" not in c.stdout, c.stdout
    g = run(["check", "--gaps"], root=proj)
    assert "标了完成却没填事实来源" in g.stdout, g.stdout
