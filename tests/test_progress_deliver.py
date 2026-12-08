"""内容层（progress）/ 交付层（deliver）契约测试 —— 外加 D1/D2/D3 三处修复的守护。

v1.10.0 加了两个维度，但**一条测试都没有**：CI（.github/workflows/test.yml）每次 push
都跑 pytest，却没人守着「rc=4 / rc=5 / 部分不算通过 / 未判不发绿 / 无目标量不发绿」
这几条承诺。改一行静默失效，CI 不会吭声。本文件是审计 01 的驱动脚本转成的。

带 [守护 Dn] 标记的用例，是针对审计发现的四个缺陷加的回归闸门：
  D1 空项目发绿：init 完零资产就报「里程碑 1/3 = 33%」
  D2 模板教「不适用」、解析器不认这个词
  D3 「可用却无事实来源」只在声明了目标量时才扫，且 check 与 progress 口径相反
  D4 就是本文件本身
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
TPL_DELIVERY = SKILL / "references" / "templates" / "delivery.md.tpl"


def _no_tb(r):
    return "Traceback" not in (r.stdout or "") and "Traceback" not in (r.stderr or "")


def _targets(root, mapping):
    fp = root / ".project" / "registry" / "targets.json"
    fp.write_text(json.dumps({"targets": mapping}), encoding="utf-8")


def _delivery(root, md):
    (root / ".project" / "delivery.md").write_text(md, encoding="utf-8")


def _set_milestones(root, items):
    """把 PROJECT.md 里的占位行换成真信号（占位行不带标记，正是 D1 的修复）。"""
    pm = root / ".project" / "PROJECT.md"
    out, n = [], 0
    for ln in pm.read_text(encoding="utf-8").splitlines():
        if ln.strip() == "- （可观察的信号）" and n < len(items):
            out.append(items[n])
            n += 1
        else:
            out.append(ln)
    pm.write_text("\n".join(out) + "\n", encoding="utf-8")


# ───────────────────────── 内容层 · progress ─────────────────────────

def test_progress_no_targets_is_not_green(tmp_project, run):
    """没声明目标量 = 无事实可判，不发绿（沿用本技能「无事实可判」原则）。"""
    r = run(["progress"], root=tmp_project)
    assert r.returncode == 0, r.stderr
    assert "无事实可判" in r.stdout, r.stdout
    assert _no_tb(r)


def test_progress_wip_and_retired_do_not_count(tmp_project, run):
    """登记了 ≠ 完成：构思 / 在建 / 废弃都不进分子。"""
    _targets(tmp_project, {"UI": {"title": "界面", "target": 2}})
    run(["add", "--type", "UI", "--name", "在建的", "--status", "在建"], root=tmp_project)
    run(["add", "--type", "UI", "--name", "废弃的", "--status", "废弃"], root=tmp_project)
    r = run(["progress"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    assert "0/2" in r.stdout, r.stdout


def test_progress_strict_rc4_when_short(tmp_project, run):
    _targets(tmp_project, {"UI": {"title": "界面", "target": 5}})
    run(["add", "--type", "UI", "--name", "x", "--status", "可用",
         "--path", "src/x.ts"], root=tmp_project)
    assert run(["progress", "--strict"], root=tmp_project).returncode == 4


def test_progress_strict_rc0_when_met(tmp_project, run):
    """达标时不许红 —— 天天红等于没闸门（与 audit 同理由）。"""
    _targets(tmp_project, {"UI": {"title": "界面", "target": 1}})
    run(["add", "--type", "UI", "--name", "x", "--status", "可用",
         "--path", "src/x.ts"], root=tmp_project)
    r = run(["progress", "--strict"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)


def test_progress_bad_targets_json_dies_cleanly(tmp_project, run):
    """坏 JSON 要优雅死，不能 Traceback 糊人一脸。"""
    (tmp_project / ".project" / "registry" / "targets.json").write_text(
        "{不是 json", encoding="utf-8")
    r = run(["progress"], root=tmp_project)
    assert r.returncode != 0
    assert _no_tb(r)


def test_fresh_project_has_no_milestone_percentage(tmp_project, run):
    """[守护 D1] 空项目不许发绿。

    模板里三条 `- （可观察的信号）` 曾经**带着 [达成]/[部分]/[未达成] 标记**，
    于是 init 完零资产就报「1/3 = 33%」，而且分母被占位占住、永久虚高。
    这正是本技能存在的理由被自己的模板破了 —— 所以这条必须钉死。
    """
    r = run(["progress"], root=tmp_project)
    assert r.returncode == 0, r.stderr
    assert "33%" not in r.stdout, r.stdout
    assert "一条都没标" in r.stdout, r.stdout


@pytest.mark.parametrize("scale", ["L", "M", "F"])
def test_no_scale_ships_marked_placeholders(tmp_path, run, scale):
    """[守护 D1] L / M / F 三档都不能自带带标记的占位。"""
    r = run(["init", "--name", "demo", "--type", "custom", "--scale", scale],
            root=tmp_path)
    assert r.returncode == 0, r.stderr
    p = run(["progress"], root=tmp_path)
    assert "33%" not in p.stdout, p.stdout


def test_milestone_part_not_counted_plain_not_in_denominator(tmp_project, run):
    """[守护 D1] 刻度：[达成] 进分子，[部分] 不进，未标注不计入分母。"""
    _set_milestones(tmp_project, ["- 甲 [达成]", "- 乙 [部分]", "- 丙"])
    r = run(["progress"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    assert "1/2" in r.stdout, r.stdout            # 丙未标注，不计入分母
    assert "不计入分母" in r.stdout, r.stdout
    assert "另有 1 条部分达成" in r.stdout, r.stdout


def test_nofact_warns_even_without_targets(tmp_project, run):
    """[守护 D3] 防假绿第 2 条不许有开关。

    早期版本只在 targets.json 声明过的前缀里扫，于是**没写目标量的项目**
    （= 新建项目的默认状态）标再多「可用」也一声不吭 —— 纪律在最该管的时候是哑的。
    """
    for i in range(3):
        run(["add", "--type", "UI", "--name", f"n{i}", "--status", "可用"],
            root=tmp_project)
    r = run(["progress"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    assert "没填事实来源" in r.stdout, r.stdout


def test_nofact_recognizes_placeholder_words(tmp_project, run):
    """「—」「无」是人手写的空值占位，不是事实来源。"""
    _targets(tmp_project, {"UI": {"title": "界面", "target": 2}})
    run(["add", "--type", "UI", "--name", "占位的", "--status", "可用",
         "--path", "—"], root=tmp_project)
    r = run(["progress"], root=tmp_project)
    assert "没填事实来源" in r.stdout, r.stdout


# ───────────────────────── 交付层 · deliver ─────────────────────────

def test_deliver_missing_file_is_not_green(tmp_project, run):
    r = run(["deliver"], root=tmp_project)
    assert r.returncode == 0, r.stderr
    assert "无事实可判" in r.stdout, r.stdout


def test_deliver_official_template_parses_12(tmp_project, run):
    """官方模板原样落盘 → 12 条，不多不少（区块引用里的图例不能被算成条目）。"""
    _delivery(tmp_project, TPL_DELIVERY.read_text(encoding="utf-8").replace("{NAME}", "demo"))
    r = run(["deliver"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    assert "（共 12 条）" in r.stdout, r.stdout


def test_deliver_only_yes_counts(tmp_project, run):
    _delivery(tmp_project,
              "| # | 条目 | 事实 | 判定 |\n|---|---|---|---|\n"
              "| 1 | 甲 | x | 是 |\n| 2 | 乙 | x | 部分 |\n"
              "| 3 | 丙 | x | 否 |\n| 4 | 丁 | x | 未判 |\n")
    r = run(["deliver"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    assert "是 1 / 部分 1 / 否 1 / 未判 1" in r.stdout, r.stdout
    assert "1/4" in r.stdout, r.stdout


def test_deliver_strict_rc5_on_fail(tmp_project, run):
    _delivery(tmp_project,
              "| # | 条目 | 事实 | 判定 |\n|---|---|---|---|\n| 1 | 甲 | x | 否 |\n")
    assert run(["deliver", "--strict"], root=tmp_project).returncode == 5


def test_deliver_strict_rc0_without_fail(tmp_project, run):
    _delivery(tmp_project,
              "| # | 条目 | 事实 | 判定 |\n|---|---|---|---|\n| 1 | 甲 | x | 是 |\n")
    assert run(["deliver", "--strict"], root=tmp_project).returncode == 0


def test_deliver_unjudged_is_not_a_failure(tmp_project, run):
    """未判不发绿，但**也不当失败** —— 否则模板原样（12 条全未判）一跑就红。"""
    _delivery(tmp_project, TPL_DELIVERY.read_text(encoding="utf-8").replace("{NAME}", "demo"))
    r = run(["deliver", "--strict"], root=tmp_project)
    assert r.returncode == 0, r.stdout


def test_deliver_na_is_judged_not_unjudged(tmp_project, run):
    """[守护 D2] 模板教用户改判「不适用」，解析器就得认这个词。

    模板明写「『不适用』与『未判』不是一回事：前者是判断过了，后者是没有」，
    早期 DELIVERY_MARKS 却不认它 → 落进「未判」，模板与代码互相打脸，
    且交付完成度被永久压低一条。
    """
    _delivery(tmp_project,
              "| # | 条目 | 事实 | 判定 |\n|---|---|---|---|\n"
              "| 1 | 甲 | x | 是 |\n| 2 | 乙 | 无服务端，理由：纯前端 | 不适用 |\n")
    r = run(["deliver"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    assert "未判 0" in r.stdout, r.stdout          # 不适用 ≠ 未判
    assert "不适用 1" in r.stdout, r.stdout
    assert "1/1" in r.stdout, r.stdout            # 剔除出分母


def test_deliver_na_with_reason_suffix(tmp_project, run):
    """「不适用（理由：…）」也算已判定 —— 判据是判断过了，不是词写得严不严。"""
    _delivery(tmp_project,
              "| # | 条目 | 事实 | 判定 |\n|---|---|---|---|\n"
              "| 1 | 甲 | x | 是 |\n| 2 | 乙 | 纯前端 | 不适用（无服务端） |\n")
    r = run(["deliver"], root=tmp_project)
    assert "未判 0" in r.stdout, r.stdout


def test_deliver_empty_file_is_not_green(tmp_project, run):
    _delivery(tmp_project, "")
    r = run(["deliver"], root=tmp_project)
    assert r.returncode == 0 and "无事实可判" in r.stdout


def test_deliver_crlf(tmp_project, run):
    """CRLF 行尾：\\r 不能被算进判定词。"""
    (tmp_project / ".project" / "delivery.md").write_text(
        "| # | 条目 | 事实 | 判定 |\r\n|---|---|---|---|\r\n| 1 | 甲 | x | 是 |\r\n",
        encoding="utf-8", newline="")
    r = run(["deliver"], root=tmp_project)
    assert r.returncode == 0 and _no_tb(r)
    assert "（共 1 条）" in r.stdout, r.stdout


# ───────────────────────── check 与 progress 同口径 ─────────────────────────

def test_check_warns_done_without_location(tmp_project, run):
    """[守护 D3] 同一事实，两道闸门不许给出相反结论。

    progress 点名「可用却没填事实来源」，check 却 rc=0 零错零警 —— 审计实测过。
    """
    run(["add", "--type", "UI", "--name", "没位置的", "--status", "可用"],
        root=tmp_project)
    r = run(["check"], root=tmp_project)
    assert r.returncode == 0, r.stdout          # 只升 WARN，不进 errs
    assert "没填位置" in r.stdout, r.stdout


def test_check_still_errors_when_declared_path_missing(tmp_project, run):
    """对照：位置**填了但文件不存在**必须红 —— 这条本来就对，别修坏。"""
    run(["add", "--type", "UI", "--name", "x", "--status", "在建",
         "--path", "src/nope.ts"], root=tmp_project)
    r = run(["check"], root=tmp_project)
    assert r.returncode == 1, r.stdout
    assert "位置不存在" in r.stdout, r.stdout


def test_check_green_when_location_landed(tmp_project, run):
    (tmp_project / "src").mkdir()
    (tmp_project / "src" / "a.ts").write_text("// x\n", encoding="utf-8")
    run(["add", "--type", "UI", "--name", "x", "--status", "可用",
         "--path", "src/a.ts"], root=tmp_project)
    r = run(["check"], root=tmp_project)
    assert r.returncode == 0, r.stdout
    assert "没填位置" not in r.stdout, r.stdout


# ───────────────────────── 守卫 ─────────────────────────

def test_new_commands_guarded_without_project(tmp_path):
    """两个新命令在没有 .project 的目录里裸调用，同样要被拦。

    注意：不能走 `run` 夹具 —— 它一律补 --root，而 --root 会绕过 main() 的前置守卫。
    """
    for cmd in ("progress", "deliver"):
        r = subprocess.run(
            [sys.executable, str(SKILL / "scripts" / "registry.py"), cmd],
            cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8")
        assert r.returncode != 0, f"{cmd} 在没有 .project 的目录里竟放行了"
        assert ".project" in r.stderr, r.stderr
