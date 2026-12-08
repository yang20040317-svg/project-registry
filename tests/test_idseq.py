"""`idseq`（发号游标）契约测试 —— 「ID 永不回收」这条底线的执行端。

eval-01 硬事实 #1：24 个命令里 9 个零测试，`idseq` 是其中写着底线执行端的那个。
**底线的执行端没有机器守夜人，那条底线就只是一句文档承诺**——本文件补的就是守夜人。

⚠ 一处测量更正：`cmd_idseq` **本体 65 行**。eval-01 报的 695 行是「该 def 到下一个
`def cmd_*` 的区间」，中间夹着 viz 等私有 helper，不是它的实现体量。
（教训同陷阱 36：报数之前先量，别拿区间当实现。）

守两条底线：
  ① 游标**不能下调到现存最大号以下**（下调 = 号会被复用 = 违反永不回收）
  ② 删行不回退游标
以及一条诚实性：`下调（相对游标）`必须回显警告，不能静默。
"""

import json
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]


def _both(r):
    """die() 走 stderr、正常输出走 stdout——断言消息时不赌在哪一边。"""
    return (r.stdout or "") + (r.stderr or "")


def _add(proj, run, name, *extra):
    r = run(["add", "--type", "UI", "--name", name, *extra], root=proj)
    assert r.returncode == 0, _both(r)
    return r


def _seq_file(proj):
    return proj / ".project" / "registry" / ".idseq.json"


# ——— 显示 ———

def test_empty_project_says_cursor_empty(tmp_project, run):
    r = run(["idseq"], root=tmp_project)
    assert r.returncode == 0
    assert "游标为空" in _both(r), _both(r)


def test_shows_cursor_live_and_next(tmp_project, run):
    """三列必须有值：游标 / 现存最大 / 下一个。下一个 = max(游标, 现存最大)+1。"""
    for n in ("甲", "乙", "丙"):
        _add(tmp_project, run, n, "--status", "可用")
    r = run(["idseq"], root=tmp_project)
    out = _both(r)
    assert "UI" in out
    assert "UI-004" in out, out          # 3 已发出 → 下一个 004
    assert "删行不会让它回退" in out, out


def test_next_id_respects_manually_raised_cursor(tmp_project, run):
    """游标被显式上调后，下一次 add 必须跟着走——否则 --set 就是个摆设。"""
    _add(tmp_project, run, "甲", "--status", "可用", "--path", "src/x.ts")
    s = run(["idseq", "--set", "UI", "5"], root=tmp_project)
    assert s.returncode == 0, _both(s)
    a = run(["add", "--type", "UI", "--name", "乙", "--status", "可用",
             "--path", "src/y.ts"], root=tmp_project)
    assert a.returncode == 0, _both(a)
    assert "UI-006" in _both(a), _both(a)


# ——— --set 的三种写法（帮助里明写 UI 3 / UI:3 / UI=3）———

@pytest.mark.parametrize("form", ["UI 3", "UI:3", "UI=3"])
def test_set_accepts_three_forms(tmp_project, run, form):
    r = run(["idseq", "--set", *form.split()], root=tmp_project) if " " in form \
        else run(["idseq", "--set", form], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert "游标已设 UI = 3" in _both(r), _both(r)
    assert "UI-004" in _both(r)


def test_set_writes_json_cursor_file(tmp_project, run):
    run(["idseq", "--set", "UI", "7"], root=tmp_project)
    sp = _seq_file(tmp_project)
    assert sp.exists(), f"游标文件没落盘：{sp}"
    assert json.loads(sp.read_text(encoding="utf-8"))["UI"] == 7


# ——— 底线 ①：不许下调到现存最大号以下 ———

def test_cannot_lower_below_live_max(tmp_project, run):
    """[守护·最重要] 下调会让已发出的号被复用——「ID 永不回收」唯一的执行端就在这里。"""
    for n in ("甲", "乙", "丙"):
        _add(tmp_project, run, n, "--status", "可用")
    r = run(["idseq", "--set", "UI", "1"], root=tmp_project)
    assert r.returncode != 0, f"下调到现存最大号以下居然放行了：{_both(r)}"
    assert "不能下调" in _both(r), _both(r)
    assert "现存最大号是 3" in _both(r), _both(r)
    # 且不能污染游标文件
    assert _seq_file(tmp_project).read_text(encoding="utf-8").count('"UI"') == 1
    assert json.loads(_seq_file(tmp_project).read_text(encoding="utf-8"))["UI"] == 3


def test_can_raise_above_live_max(tmp_project, run):
    """对照：上调是允许的（保号场景），只给提示不拦。"""
    _add(tmp_project, run, "甲", "--status", "可用", "--path", "src/x.ts")
    r = run(["idseq", "--set", "UI", "9"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert "只在确认某号真实发过" in _both(r), _both(r)


def test_lowering_relative_to_cursor_warns(tmp_project, run):
    """[守护] 游标 10 → 7（仍在现存最大 0 之上）：允许，但必须回显「这是下调」。

    下调是修正被污染游标的唯一路径（一条笔误 UI-999 就能永久抬到 1000），
    但它会释放号——所以**必须说出来**，不能静默。
    """
    run(["idseq", "--set", "UI", "10"], root=tmp_project)
    r = run(["idseq", "--set", "UI", "7"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert "这是下调" in _both(r), _both(r)
    assert "10" in _both(r) and "7" in _both(r)


# ——— 底线 ②：删行不回退 ———

def test_deleting_a_row_does_not_rewind_cursor(tmp_project, run):
    """[守护] 删掉最大号那一行后，游标仍停在 3——否则删了再建就会重号。"""
    for n in ("甲", "乙", "丙"):
        _add(tmp_project, run, n, "--status", "可用")
    idx = tmp_project / ".project" / "registry" / "index.md"
    keep = [l for l in idx.read_text(encoding="utf-8").splitlines()
            if "UI-003" not in l]
    idx.write_text("\n".join(keep) + "\n", encoding="utf-8")
    r = run(["idseq"], root=tmp_project)
    out = _both(r)
    assert r.returncode == 0
    assert "UI-004" in out, f"游标回退了：{out}"   # 仍应是 004 而非 003
    assert json.loads(_seq_file(tmp_project).read_text(encoding="utf-8"))["UI"] == 3


# ——— 入参闸门 ———

@pytest.mark.parametrize("args,msg", [
    (["--set", "TOOLONGPREFIX", "3"], "前缀不合法"),   # 超过 6 位
    (["--set", "1UI", "3"], "前缀不合法"),             # 数字开头
    (["--set", "UI", "1000000"], "号不能超过"),        # > MAX_ID 999999
    (["--set", "UI", "abc"], "--set 格式"),
    (["--set", "UI"], "--set 格式"),
])
def test_set_rejects_bad_input(tmp_project, run, args, msg):
    r = run(["idseq", *args], root=tmp_project)
    assert r.returncode != 0, f"{args} 居然被接受：{_both(r)}"
    assert msg in _both(r), f"缺提示「{msg}」：{_both(r)}"


def test_single_char_prefix_is_accepted_but_message_says_two(tmp_project, run):
    """现状记录（不是期望）：`PREFIX_RE = ^[A-Z][A-Z0-9_-]{0,5}$` 允许 **1–6** 位，
    而 `add` / `idseq` 两处 die 提示都写「**2–6** 位」——**文案与正则不齐**。

    两个命令用的是同一个正则，所以**跨闸门是一致的**，只有提示语偏了；
    这里锁的是行为（1 位放行），等哪天决定收紧正则，这条会红，正好提醒同步文案。
    """
    r = run(["idseq", "--set", "U", "3"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert "游标已设 U = 3" in _both(r)


def test_idseq_outside_project_dies(tmp_path, run):
    r = run(["idseq"], root=tmp_path)
    assert r.returncode != 0
    assert "init" in _both(r)
