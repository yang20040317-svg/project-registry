"""文档同步闸门：对外文档（README / USAGE）不许落后于 SKILL.md。

起因（评价 01 实测）：v1.10–v1.12 新增的六块能力，在 README.md 与 USAGE.md 里
**出现 0 次**，而 SKILL.md 里分别是 13 / 6 / 7 / 5 / 12 / 18 次——
**人读到的技能比 AI 读到的落后三个版本**，这是本技能最忌讳的「两份真相」。

这个闸门守的不是「文档好不好看」，是「三份文档说的是不是同一件事」。
它盯的正是同一类缺陷的第三次复发（D2 是模板与解析器打脸，这里是文档与实现打脸）。
"""

import re
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
REG = (SKILL / "scripts" / "registry.py").read_text(encoding="utf-8")
README = (SKILL / "README.md").read_text(encoding="utf-8")
USAGE = (SKILL / "USAGE.md").read_text(encoding="utf-8")
SKILLMD = (SKILL / "SKILL.md").read_text(encoding="utf-8")

COMMANDS = sorted(set(re.findall(r'add_parser\(\s*"([a-z\-]+)"', REG)))

# v1.10 之后新增的能力。SKILL.md 写了的，对外文档必须也写——否则就是两份真相。
NEW_CAPABILITIES = ["card", "checkout", "checkin", "--gaps", "progress", "deliver"]

# 有退出码的闸门，对外文档要说清「命令 + --strict」，不然人不知道能挂 CI。
STRICT_GATES = ["progress --strict", "deliver --strict", "audit --strict"]


def _section(doc, title):
    """取某个 `## 标题` 段的正文（到下一个 `##` 为止）。"""
    m = re.search(r"^##\s*" + re.escape(title) + r"\s*$(.*?)(?=^##\s|\Z)",
                  doc, re.S | re.M)
    return m.group(1) if m else ""


def test_all_commands_documented():
    """每条注册过的命令都要在 README 里查得到——查不到就是文档落后。"""
    missing = [c for c in COMMANDS if c not in README]
    assert not missing, (
        f"README.md 里查不到这些命令（实现有、文档没有）：{missing}\n"
        f"共 {len(COMMANDS)} 条命令，README 必须全提到。")


def test_all_commands_in_quickref_table():
    """光「文档里出现过这个词」不够——必须真的在《命令速查》表里有一行。

    为什么单列这一条：只看全文子串的话，正文里顺带提一句就能让它变绿，
    而**命令速查表缺一行**恰恰是人最常撞上的那种落后（变异 M3 实测：
    删掉 `card` 那一行，只看全文的断言照样全绿——守护是假的）。
    """
    quickref = _section(README, "命令速查")
    assert quickref.strip(), "README.md 里找不到《命令速查》这一节"
    missing = [c for c in COMMANDS if c not in quickref]
    assert not missing, (
        f"README《命令速查》表里缺这些命令：{missing}\n"
        f"正文里提到过不等于查得到——这张表是给人翻的。")


def test_gaps_flag_documented():
    """`--gaps` 是 `check` 的输出模式，人要在命令速查里找得到它。"""
    assert "check --gaps" in _section(README, "命令速查")


@pytest.mark.parametrize("cap", NEW_CAPABILITIES)
def test_new_capability_in_human_docs(cap):
    """SKILL.md 写了、对外文档没写 = 人读到的技能比 AI 读到的旧。"""
    assert cap in SKILLMD, f"{cap} 连 SKILL.md 里都没有——能力清单本身过时了"
    assert cap in README, f"README.md 没提 {cap}"
    assert cap in USAGE, f"USAGE.md 没提 {cap}"


@pytest.mark.parametrize("gate", STRICT_GATES)
def test_strict_gate_documented(gate):
    """能挂 CI 的闸门，两份对外文档都要给出命令形态（带 --strict）。"""
    assert gate in SKILLMD, f"{gate} 连 SKILL.md 里都没有"
    assert gate in README, f"README.md 没写 {gate}"
    assert gate in USAGE, f"USAGE.md 没写 {gate}"


def test_command_count_is_stable():
    """命令集合本身要有个数底线，防止 add_parser 被误删而上面那条照样绿。"""
    assert len(COMMANDS) >= 24, f"命令数掉到 {len(COMMANDS)}（曾有 24 条）——先确认是不是误删"
