"""配置校验守护：拼错字段名不许静默变绿。

背景（v1.12.7）：`eval_rules` 曾用 `cfg.get("rules", []) or []` 静默吞错键名。
把 `rules` 写成 `deny` / `rule` / `forbid`，或干脆删掉，全部报「层间违规 0 /
rc=0」，`--strict` 也绿——CI 从此永久通过，而架构一次都没被检查过。

这组用例在**旧实现下必须至少红一条**，否则就是假守护。改 `rule_defs` 时
先跑本文件，确认正确写法仍报违规、错写法仍然红。
"""

import json

import pytest

ARCH_SCHEMA = "project-registry/architecture@1"
LAYERS = [
    {"name": "ui", "paths": ["src/ui/**"]},
    {"name": "core", "paths": ["src/core/**"]},
]


def _both(r):
    return (r.stdout or "") + (r.stderr or "")


@pytest.fixture
def arch(tmp_path, run):
    """两层源码 + 一条天然跨层依赖：正确规则必然报 1 条违规。"""
    for sub, name, body in (
        ("ui", "a.ts", 'import { b } from "../core/b";\nexport const a = b;\n'),
        ("core", "b.ts", "export const b = 1;\n"),
    ):
        d = tmp_path / "src" / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(body, encoding="utf-8")
    r = run(["init", "--name", "demo", "--type", "custom", "--scale", "L"], root=tmp_path)
    assert r.returncode == 0, _both(r)
    return tmp_path


def _base(rules=None):
    d = {"schema": ARCH_SCHEMA, "default": "allow", "layers": LAYERS,
         "maxFanout": 8}
    if rules is not None:
        d["rules"] = rules
    return d


def _write(tmp, name, obj):
    """文件名必须区分——同一夹具里写多份配置时，同名会互相覆盖。"""
    p = tmp / f"cfg-{name}.json"
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return p


def _audit(arch, run, cfg, strict=False):
    args = ["audit", "--config", str(cfg)]
    if strict:
        args.append("--strict")
    return run(args, root=arch)


# ——— 正向基准：闸门没被修成「永远绿」———

def test_correct_rule_still_violates(arch, run):
    cfg = _write(arch, "good", _base([{"from": "ui", "to": "core", "allow": False}]))
    r = _audit(arch, run, cfg)
    assert r.returncode == 0, _both(r)
    assert "层间违规 1" in _both(r), f"正确规则反而不报了：{_both(r)}"


def test_correct_rule_still_reds_strict(arch, run):
    cfg = _write(arch, "good-strict", _base([{"from": "ui", "to": "core", "allow": False}]))
    r = _audit(arch, run, cfg, strict=True)
    assert r.returncode == 3, f"闸门没红：rc={r.returncode}\n{_both(r)}"


# ——— 反向：错字段名必须当场停，不能静默 0 违规 ———

@pytest.mark.parametrize("wrong_key", ["deny", "rule", "forbid", "rules_singular"])
def test_wrong_rules_key_dies(arch, run, wrong_key):
    """[守护·最重要] 同一意图写错键名 → 必须报错并提示正确写法。"""
    d = _base()
    d[wrong_key] = [{"from": "ui", "to": "core", "allow": False}]
    r = _audit(arch, run, _write(arch, wrong_key, d))
    assert r.returncode != 0, f"错键名 `{wrong_key}` 被静默放过：{_both(r)}"
    assert "rules" in _both(r), f"没提示正确写法：{_both(r)}"


def test_wrong_key_even_with_strict_dies(arch, run):
    """`--strict` 是唯一接 CI 的出口，错配置在这里更不能绿。"""
    d = _base()
    d["deny"] = [{"from": "ui", "to": "core"}]
    r = _audit(arch, run, _write(arch, "deny-strict", d), strict=True)
    assert r.returncode != 0, f"CI 出口被假绿：rc={r.returncode}\n{_both(r)}"


def test_missing_rules_with_allow_default_dies(arch, run):
    """配了层却没规则、默认又放行 = 一次都不会检查。"""
    r = _audit(arch, run, _write(arch, "no-rules", _base()))
    assert r.returncode != 0, f"全放行被静默接受：{_both(r)}"
    assert "rules" in _both(r), _both(r)


def test_unknown_layer_name_dies(arch, run):
    d = _base([{"from": "frontend", "to": "core", "allow": False}])
    r = _audit(arch, run, _write(arch, "bad-layer", d))
    assert r.returncode != 0, f"写错层名被静默放过：{_both(r)}"
    assert "frontend" in _both(r), _both(r)


def test_bad_default_dies(arch, run):
    d = _base([{"from": "ui", "to": "core", "allow": False}])
    d["default"] = "denny"
    r = _audit(arch, run, _write(arch, "bad-default", d))
    assert r.returncode != 0, f"拼错 default 被静默当成 allow：{_both(r)}"


def test_string_allow_dies(arch, run):
    """`\"false\"` 是字符串，bool() 会当 True——必须拦。"""
    d = _base([{"from": "ui", "to": "core", "allow": "false"}])
    r = _audit(arch, run, _write(arch, "str-allow", d))
    assert r.returncode != 0, f"字符串 allow 被静默当真：{_both(r)}"


def test_rules_not_list_dies(arch, run):
    d = _base("not-a-list")
    r = _audit(arch, run, _write(arch, "not-list", d))
    assert r.returncode != 0, _both(r)


def test_rule_entry_not_object_dies(arch, run):
    d = _base(["ui->core"])
    r = _audit(arch, run, _write(arch, "bad-entry", d))
    assert r.returncode != 0, _both(r)


# ——— 合法配置不能被误伤 ———

def test_skeleton_note_is_allowed(arch, run):
    """`audit --init` 生成的骨架带 `_note` 注释，不能因为多一个键就拒。"""
    d = _base([{"from": "*", "to": "*", "allow": True}])
    d["_note"] = "随便写的注释"
    r = _audit(arch, run, _write(arch, "skeleton", d))
    assert r.returncode == 0, f"合法骨架被误伤：{_both(r)}"


def test_deny_default_without_rules_is_allowed(arch, run):
    """没有 rules 但默认拒绝 = 明确白名单，不是假绿。"""
    d = _base()
    d["default"] = "deny"
    r = _audit(arch, run, _write(arch, "deny-only", d))
    assert r.returncode == 0, f"合法白名单被误伤：{_both(r)}"


def test_asset_id_token_is_allowed(arch, run):
    """规则 token 可以是资产 ID（`API-001`），不能只认层名。"""
    r = run(["add", "--type", "API", "--name", "接口"], root=arch)
    assert r.returncode == 0, _both(r)
    d = _base([{"from": "API-001", "to": "core", "allow": False}])
    r = _audit(arch, run, _write(arch, "asset-token", d))
    assert r.returncode == 0, f"资产 ID 被误判成错层名：{_both(r)}"


def test_glob_token_is_allowed(arch, run):
    d = _base([{"from": "src/**", "to": "**/core/**", "allow": False}])
    r = _audit(arch, run, _write(arch, "glob-token", d))
    assert r.returncode == 0, f"glob 被误判成错层名：{_both(r)}"


# ——— 披露：不要让用户把「没检查」读成「检查通过」———

def test_report_shows_rule_count(arch, run):
    cfg = _write(arch, "disclosure", _base([{"from": "ui", "to": "core", "allow": False}]))
    assert _audit(arch, run, cfg).returncode == 0
    md = (arch / ".project" / "registry" / "architecture-audit.md").read_text(encoding="utf-8")
    assert "规则 1 条" in md, "报告没说有几条规则在守"


def _install_cfg(arch, obj):
    fp = arch / ".project" / "architecture.json"
    fp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return fp


def test_viz_reports_rule_count(arch, run):
    """终端是给人看的第一个出口，不能只报违规数。"""
    _install_cfg(arch, _base([{"from": "ui", "to": "core", "allow": False}]))
    r = run(["viz"], root=arch)
    assert "规则 1 条" in _both(r), _both(r)


def test_viz_zero_rules_warns(arch, run):
    """[守护] 规则 0 条时必须说「0 违规 ≠ 干净」，不能静默给绿。"""
    d = _base([])
    d["default"] = "deny"
    _install_cfg(arch, d)
    r = run(["viz"], root=arch)
    assert "规则 0 条" in _both(r), _both(r)
    assert "0 违规 ≠ 干净" in _both(r), _both(r)


def test_viz_html_and_json_disclose_rule_count(arch, run):
    """页面和机器出口都要报同一个数，避免三处三个读数。"""
    _install_cfg(arch, _base([{"from": "ui", "to": "core", "allow": False}]))
    assert run(["viz"], root=arch).returncode == 0
    html = (arch / ".project" / "registry" / "architecture.html").read_text(encoding="utf-8")
    assert '<span class="k">规则</span>' in html, "架构图没有规则徽章"
    assert run(["audit", "--source", "registry"], root=arch).returncode == 0
    d = json.loads((arch / ".project" / "registry" / "architecture-audit.json")
                   .read_text(encoding="utf-8"))
    assert d["rules_count"] == 1, d
