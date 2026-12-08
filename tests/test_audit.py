"""`audit`（架构校验）契约测试 —— rc=3 是能挂 CI 的那道闸门。

eval-01 硬事实 #1：24 个命令里 9 个零测试，audit 是其中**唯一有 CI 退出码**的那个。
**一道没有用例守着的 CI 闸门，等于在 CI 里放了一盏永远不会红的灯**——
它一旦静默失效（配置写错 / 规则没读进去 / 判定短路），CI 会从此永久绿。

守三件事：
  ① `--strict` 有违规必须 rc=3（且没有 --strict 时只读数不红）
  ② **无事实可判必须说出来**（0 违规 ≠ 架构干净，防假绿第 3 条）
  ③ `--init` 生成的骨架与「已存在则拒覆盖」的出口
"""

import json
from pathlib import Path

import pytest

ARCH_SCHEMA = "project-registry/architecture@1"


def _both(r):
    return (r.stdout or "") + (r.stderr or "")


@pytest.fixture
def arch(tmp_project, run):
    """两层源码：src/ui/a.ts 导入 ../core/b —— 一条天然的跨层依赖。"""
    files = {
        "ui": ("a.ts", 'import { b } from "../core/b";\nexport const a = b;\n'),
        "core": ("b.ts", "export const b = 1;\n"),
    }
    for sub, (name, body) in files.items():
        d = tmp_project / "src" / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(body, encoding="utf-8")
    return tmp_project


def _cfg(tmp, rules, layers=None, name="cfg"):
    """⚠ name 必须区分：同一份夹具里写两份规则时，同名会互相覆盖。"""
    layers = layers or [{"name": "ui", "paths": ["src/ui/**"]},
                        {"name": "core", "paths": ["src/core/**"]}]
    p = tmp / f"cfg-{name}.json"
    p.write_text(json.dumps({"schema": ARCH_SCHEMA, "default": "allow",
                             "layers": layers, "rules": rules,
                             "maxFanout": 8}, ensure_ascii=False), encoding="utf-8")
    return p


# ——— ① rc=3 闸门 ———

def test_strict_exits_3_on_layer_violation(arch, run):
    """[守护·最重要] 有层间违规 + --strict → rc=3。这条红不了，CI 就是永久绿。"""
    cfg = _cfg(arch, [{"from": "ui", "to": "core", "allow": False}])
    r = run(["audit", "--config", str(cfg), "--strict"], root=arch)
    assert r.returncode == 3, f"闸门没红：rc={r.returncode}\n{_both(r)}"
    assert "层间违规 1" in _both(r), _both(r)


def test_without_strict_only_reports(arch, run):
    """[守护] 不带 --strict 时只读数不红——开发中途天天红等于没闸门。"""
    cfg = _cfg(arch, [{"from": "ui", "to": "core", "allow": False}])
    r = run(["audit", "--config", str(cfg)], root=arch)
    assert r.returncode == 0, _both(r)
    assert "层间违规 1" in _both(r), _both(r)


def test_strict_is_rc0_when_no_violation(arch, run):
    cfg = _cfg(arch, [{"from": "ui", "to": "core", "allow": True}])
    r = run(["audit", "--config", str(cfg), "--strict"], root=arch)
    assert r.returncode == 0, _both(r)


def test_rule_order_first_match_wins(arch, run):
    """[守护] 规则按顺序匹配、**第一条命中生效**（骨架注释里明写：先写例外后写总则）。

    同样的两条规则换个顺序，结论必须相反——否则「顺序」这条约定就是空话。
    """
    allow_first = _cfg(arch, [{"from": "ui", "to": "core", "allow": True},
                              {"from": "ui", "to": "*", "allow": False}], name="allow")
    deny_first = _cfg(arch, [{"from": "ui", "to": "*", "allow": False},
                             {"from": "ui", "to": "core", "allow": True}], name="deny")
    a = run(["audit", "--config", str(allow_first), "--strict"], root=arch)
    b = run(["audit", "--config", str(deny_first), "--strict"], root=arch)
    assert a.returncode == 0, f"例外在前应当放行：{_both(a)}"
    assert b.returncode == 3, f"总则在前应当拦下：{_both(b)}"


# ——— ② 防假绿：无事实可判必须说出来 ———

def test_no_facts_is_announced_not_silently_green(arch, run):
    """[守护] 换用 registry 源且没声明依赖 → 不许只给一行「0 违规」的绿。"""
    cfg = _cfg(arch, [{"from": "ui", "to": "core", "allow": False}])
    r = run(["audit", "--config", str(cfg), "--source", "registry"], root=arch)
    assert r.returncode == 0
    assert "无事实可判" in _both(r), f"没说无事实可判：{_both(r)}"
    assert "0 违规 ≠ 架构干净" in _both(r)


def test_no_facts_flag_is_in_json(arch, run):
    """JSON 是给 CI / 脚本读的，no_facts 必须落进 payload 而不只是打印。"""
    cfg = _cfg(arch, [{"from": "ui", "to": "core", "allow": False}])
    run(["audit", "--config", str(cfg), "--source", "registry"], root=arch)
    j = arch / ".project" / "registry" / "architecture-audit.json"
    d = json.loads(j.read_text(encoding="utf-8"))
    assert d["no_facts"] is True, d
    assert d["no_facts_reason"], "给了 no_facts 却不给理由"
    assert d["schema"] == "project-registry/audit@1"


# ——— 产物 ———

def test_writes_md_and_json(arch, run):
    cfg = _cfg(arch, [{"from": "ui", "to": "core", "allow": False}])
    run(["audit", "--config", str(cfg)], root=arch)
    reg = arch / ".project" / "registry"
    assert (reg / "architecture-audit.md").exists()
    assert (reg / "architecture-audit.json").exists()


def test_json_payload_has_stats_and_findings(arch, run):
    cfg = _cfg(arch, [{"from": "ui", "to": "core", "allow": False}])
    run(["audit", "--config", str(cfg)], root=arch)
    j = arch / ".project" / "registry" / "architecture-audit.json"
    d = json.loads(j.read_text(encoding="utf-8"))
    assert "stats" in d and "findings" in d
    assert any(f["kind"] == "layer" for f in d["findings"]), d["findings"]


# ——— ③ --init 骨架与出口 ———

def test_init_writes_config_skeleton(tmp_project, run):
    r = run(["audit", "--init"], root=tmp_project)
    assert r.returncode == 0, _both(r)
    fp = tmp_project / ".project" / "architecture.json"
    assert fp.exists(), _both(r)
    cfg = json.loads(fp.read_text(encoding="utf-8"))
    assert cfg["schema"] == ARCH_SCHEMA
    assert cfg["rules"] == [{"from": "*", "to": "*", "allow": True}]


def test_init_refuses_to_overwrite(tmp_project, run):
    """[守护] 骨架里可能已有手填的层与规则，覆盖等于静默毁掉配置。"""
    assert run(["audit", "--init"], root=tmp_project).returncode == 0
    fp = tmp_project / ".project" / "architecture.json"
    fp.write_text('{"schema":"x","手填":"别丢"}', encoding="utf-8")
    r = run(["audit", "--init"], root=tmp_project)
    assert r.returncode != 0, "覆盖已有配置居然放行"
    assert "--force" in _both(r), _both(r)
    assert "别丢" in fp.read_text(encoding="utf-8"), "配置被覆盖了"


def test_init_force_overwrites(tmp_project, run):
    assert run(["audit", "--init"], root=tmp_project).returncode == 0
    r = run(["audit", "--init", "--force"], root=tmp_project)
    assert r.returncode == 0, _both(r)


def test_init_lists_layers_from_source_dirs(tmp_project, run):
    for sub in ("ui", "core"):
        d = tmp_project / "src" / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / "x.ts").write_text("export const x = 1;\n", encoding="utf-8")
    r = run(["audit", "--init"], root=tmp_project)
    cfg = json.loads((tmp_project / ".project" / "architecture.json")
                     .read_text(encoding="utf-8"))
    names = {l["name"] for l in cfg["layers"]}
    assert {"ui", "core"} <= names, f"层没从源码目录列出来：{names}\n{_both(r)}"


# ——— 入参与配置闸门 ———

def test_broken_config_dies(tmp_project, run):
    bad = tmp_project / "bad.json"
    bad.write_text("{这不是 json", encoding="utf-8")
    r = run(["audit", "--config", str(bad)], root=tmp_project)
    assert r.returncode != 0, "坏配置居然没炸"
    assert "读取失败" in _both(r), _both(r)


def test_missing_config_says_general_checkup_only(tmp_project, run):
    """没配置时不假装做了架构校验——明说只做了通用体检。"""
    r = run(["audit"], root=tmp_project)
    assert r.returncode == 0
    assert "只做了通用体检" in _both(r), _both(r)
    assert "--init" in _both(r)


def test_audit_outside_project_dies(tmp_path, run):
    r = run(["audit"], root=tmp_path)
    assert r.returncode != 0
    assert "init" in _both(r)
