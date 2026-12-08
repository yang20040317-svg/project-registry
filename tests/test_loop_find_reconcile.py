"""`loop` / `find` / `reconcile` 契约测试（此前三条全零测试）。

- **`loop`**：开环是「**下次从哪接**」的落点。`close --opens` 写进去、`check` 验归属，
  但 `loop --list/--done` 这条路径此前没人跑过。
- **`find`**：发号前的**查重入口**。它漏报 = 同一个东西拿到两个 ID，
  而「ID 永不回收」意味着那个错**永久留在系统里**。
- **`reconcile`**：代码 as-is vs 注册表的对账，**只提议不裁决**。
  它越界（自动登记）会把未经判断的东西变成资产。
"""

import json
from pathlib import Path

import pytest


def _both(r):
    return (r.stdout or "") + (r.stderr or "")


def _open(tmp, run, item="美术方向未拍板", summary="本轮做了架构校验"):
    """用 close 开一条环（close 需要 --summary）。--no-doctor 只为跑得快。"""
    r = run(["close", "--summary", summary, "--opens", item, "--no-doctor"], root=tmp)
    assert r.returncode == 0, _both(r)
    return r


# ——— find ———

def test_find_hits_by_name(tmp_project, run):
    run(["add", "--type", "UI", "--name", "登录页", "--status", "可用",
         "--path", "src/ui/a.ts"], tmp_project)
    r = run(["find", "登录"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert "命中 1 条" in _both(r), _both(r)
    assert "UI-001" in _both(r)
    assert "登录页" in _both(r)


def test_find_miss_says_how_to_proceed(tmp_project, run):
    """[守护] 未命中必须给出路，不能只回一个空——否则人就直接去 add 了。"""
    r = run(["find", "zzz不存在的东西"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert "未命中" in _both(r), _both(r)
    assert "同职责查" in _both(r), _both(r)     # 提醒仍要人工过一遍


def test_find_type_filter_narrows(tmp_project, run):
    """[守护] --type 是收窄不是装饰：换个类型就该查不到。"""
    run(["add", "--type", "UI", "--name", "登录页", "--status", "可用"], tmp_project)
    hit = run(["find", "登录", "--type", "UI"], root=tmp_project)
    miss = run(["find", "登录", "--type", "API"], root=tmp_project)
    assert "命中 1 条" in _both(hit), _both(hit)
    assert "未命中" in _both(miss), _both(miss)


def test_find_is_case_and_alias_aware(tmp_project, run):
    """别名也要能查到——否则「同一个东西两个名字」这条查重就漏一半。"""
    run(["add", "--type", "UI", "--name", "登录页", "--status", "可用",
         "--alias", "signin"], tmp_project)
    r = run(["find", "signin"], root=tmp_project)
    assert "命中 1 条" in _both(r), _both(r)


# ——— loop ———

def test_loop_empty_says_closed_count(tmp_project, run):
    r = run(["loop", "--list"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert "开环为空" in _both(r), _both(r)
    assert "已闭环 0 条" in _both(r)


def test_loop_lists_opened_item(tmp_project, run):
    _open(tmp_project, run, "美术方向未拍板")
    r = run(["loop", "--list"], root=tmp_project)
    out = _both(r)
    assert "开环 1 条" in out, out
    assert "美术方向未拍板" in out


def test_loop_done_closes_it(tmp_project, run):
    _open(tmp_project, run, "美术方向未拍板")
    r = run(["loop", "--done", "1"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    out = _both(r)
    assert "已闭环" in out, out
    assert "美术方向未拍板" in out


def test_closed_loop_keeps_history(tmp_project, run):
    """[守护] 闭环是**标记**不是删除——历史要留着，否则「上次为什么这么定」就断了。"""
    _open(tmp_project, run, "美术方向未拍板")
    run(["loop", "--done", "1"], root=tmp_project)
    r = run(["loop", "--list"], root=tmp_project)
    out = _both(r)
    assert "开环为空" in out, out
    assert "已闭环 1 条" in out, out      # 数字还在


def test_loop_done_by_keyword(tmp_project, run):
    _open(tmp_project, run, "美术方向未拍板")
    r = run(["loop", "--done", "美术"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert "已闭环" in _both(r), _both(r)


def test_loop_done_missing_item_dies(tmp_project, run):
    """[守护] 闭环必须点名得到——敲错了不能静默什么都不做。"""
    r = run(["loop", "--done", "根本没这条"], root=tmp_project)
    assert r.returncode != 0, "闭环不存在的事项居然成功"
    assert "没找到开环" in _both(r), _both(r)


# ——— reconcile ———

def test_reconcile_reports_counts_and_writes_proposals(tmp_project, run):
    (tmp_project / "src" / "ui").mkdir(parents=True)
    (tmp_project / "src" / "ui" / "orphan.ts").write_text(
        "export const o = 1;\n", encoding="utf-8")
    r = run(["reconcile"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    out = _both(r)
    assert "对账完成" in out, out
    for k in ("未登记", "失效", "命名", "疑重"):
        assert k in out, f"没报「{k}」：{out}"
    assert (tmp_project / ".project" / "registry" / "proposals.md").exists()


def test_reconcile_finds_unregistered_file(tmp_project, run):
    """[守护] 有源码但没登记 → 必须算「未登记」，这是 reconcile 存在的主要理由。"""
    (tmp_project / "src" / "ui").mkdir(parents=True)
    (tmp_project / "src" / "ui" / "orphan.ts").write_text(
        "export const o = 1;\n", encoding="utf-8")
    r = run(["reconcile"], root=tmp_project)
    assert "未登记 1" in _both(r), _both(r)


def test_reconcile_does_not_register_by_default(tmp_project, run):
    """[守护·边界] 默认**只提议不裁决**：不 --write 就不许动 open-loops。"""
    (tmp_project / "src" / "ui").mkdir(parents=True)
    (tmp_project / "src" / "ui" / "orphan.ts").write_text(
        "export const o = 1;\n", encoding="utf-8")
    run(["reconcile"], root=tmp_project)
    r = run(["loop", "--list"], root=tmp_project)
    assert "开环为空" in _both(r), f"没 --write 就写进 open-loops 了：{_both(r)}"


def test_reconcile_write_proposes_into_open_loops(tmp_project, run):
    (tmp_project / "src" / "ui").mkdir(parents=True)
    (tmp_project / "src" / "ui" / "orphan.ts").write_text(
        "export const o = 1;\n", encoding="utf-8")
    r = run(["reconcile", "--write"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    assert "已提议进 open-loops" in _both(r), _both(r)
    l = run(["loop", "--list"], root=tmp_project)
    assert "开环 1 条" in _both(l), _both(l)


def test_reconcile_outside_project_dies(tmp_path, run):
    r = run(["reconcile"], root=tmp_path)
    assert r.returncode != 0
    assert "init" in _both(r)
