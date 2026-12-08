"""Offline tests for registry_helper.py. No test reaches the network or runs terraform:
the network is replaced by a fake urlopen and terraform by a small script (TERRAFORM_BIN).
Schemas here are synthetic, written in the shape `terraform providers schema -json` prints.
"""
from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

CLI = Path(__file__).resolve().parent.parent / "registry_helper.py"
_spec = importlib.util.spec_from_file_location("registry_helper", CLI)
rh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rh)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(req, timeout=None):
        raise AssertionError(f"test tried to fetch {getattr(req, 'full_url', req)}")
    monkeypatch.setattr(rh.urllib.request, "urlopen", refuse)


def serve(monkeypatch, routes: dict):
    """Replace the network: full URL -> JSON-able body. Anything unlisted is a 404."""
    calls = []

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=None):
        url = req.full_url
        calls.append(url)
        if url not in routes:
            raise rh.urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return Resp(json.dumps(routes[url]).encode())
    monkeypatch.setattr(rh.urllib.request, "urlopen", fake)
    return calls


def run(cache, capsys, *argv):
    rc = rh.main(["--cache-dir", str(cache), "--format", "json", *argv])
    out = capsys.readouterr().out
    return rc, (json.loads(out) if out.strip() else {})


SCHEMA_BLOCK = {
    "attributes": {
        "id": {"type": "string", "computed": True},
        "name": {"type": "string", "required": True},
        "tags": {"type": ["map", "string"], "optional": True},
        "password": {"type": "string", "optional": True, "sensitive": True},
        "password_wo": {"type": "string", "optional": True, "write_only": True},
        "legacy": {"type": "string", "optional": True, "deprecated": True,
                   "deprecation_message": "Use name instead."},
        "meta": {"computed": True, "nested_type": {
            "nesting_mode": "single",
            "attributes": {"cdn_only": {"type": "bool", "computed": True}}}},
        "settings": {"optional": True, "nested_type": {
            "nesting_mode": "single",
            "attributes": {"ipv4_only": {"type": "bool", "optional": True}}}},
    },
    "block_types": {
        "spec": {"nesting_mode": "list", "min_items": 1, "max_items": 1, "block": {
            "attributes": {"replicas": {"type": "number", "optional": True}},
            "block_types": {"container": {"nesting_mode": "list", "block": {
                "attributes": {"image": {"type": "string", "required": True}}}}}}},
    },
}


def seed_schema(cache: Path, ns: str, name: str, *, legacy=False, version="1.2.3"):
    d = cache / "schemas"
    d.mkdir(parents=True, exist_ok=True)
    body = {"_provider": name, "_namespace": ns, "_version": None if legacy else version,
            "_source": f"registry.terraform.io/{ns}/{name}", "_retrieved_at": rh._now(),
            "resources": {f"{name}_widget": SCHEMA_BLOCK},
            "data_sources": {f"{name}_widgets": {"attributes": {"ids": {
                "type": ["list", "string"], "computed": True}}}}}
    (d / (f"{name}.json" if legacy else f"{ns}__{name}.json")).write_text(json.dumps(body))


# ---------- nested blocks: the black-box finding ----------

def test_nested_blocks_and_their_fields_are_returned(tmp_path, capsys):
    seed_schema(tmp_path, "acme", "acme")
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_widget", "--provider", "acme/acme")
    assert rc == 0
    attrs = {(a["block"], a["name"]): a for a in out["data"]["attributes"]}
    blocks = {(b["block"], b["name"]): b for b in out["data"]["blocks"]}
    assert (None, "spec") in blocks and blocks[(None, "spec")]["required"] is True
    assert ("spec", "container") in blocks
    assert attrs[("spec", "replicas")]["type"] == "number"
    assert attrs[("spec.container", "image")]["required"] is True
    assert attrs[(None, "tags")]["type"] == "map(string)"
    assert attrs[(None, "password")]["sensitive"] is True


def test_nested_attributes_have_a_type_and_children(tmp_path, capsys):
    seed_schema(tmp_path, "acme", "acme")
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_widget", "--provider", "acme/acme")
    attrs = {(a["block"], a["name"]): a for a in out["data"]["attributes"]}
    assert attrs[(None, "settings")]["type"] == "nested single"
    assert ("settings", "ipv4_only") in attrs


def test_block_option_selects_one_level_and_rejects_unknown(tmp_path, capsys):
    seed_schema(tmp_path, "acme", "acme")
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_widget", "--provider", "acme/acme",
                  "--block", "spec.container")
    assert rc == 0 and [a["name"] for a in out["data"]["attributes"]] == ["image"]
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_widget", "--provider", "acme/acme",
                  "--block", "nope")
    assert rc == 2 and "spec.container" in out["error"]["message"]


def test_data_sources_are_inspectable_and_the_wrong_kind_is_named(tmp_path, capsys):
    seed_schema(tmp_path, "acme", "acme")
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_widgets", "--provider", "acme/acme",
                  "--data-source")
    assert rc == 0 and out["data"]["attributes"][0]["name"] == "ids"
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_widgets", "--provider", "acme/acme")
    assert rc == 1 and "--data-source" in out["error"]["message"]


# ---------- schema cache keyed by namespace ----------

def test_same_name_providers_do_not_overwrite_each_other(tmp_path, capsys):
    seed_schema(tmp_path, "bpg", "proxmox")
    seed_schema(tmp_path, "telmate", "proxmox", version="2.9.14")
    rc, out = run(tmp_path, capsys, "inspect-resource", "proxmox_widget", "--provider",
                  "telmate/proxmox")
    assert rc == 0 and out["data"]["provider_version"] == "2.9.14"
    rc, out = run(tmp_path, capsys, "inspect-resource", "proxmox_widget")
    assert rc == 2 and "bpg__proxmox" in out["error"]["message"]  # ambiguous: says so


def test_provider_inferred_from_any_cached_prefix(tmp_path, capsys):
    seed_schema(tmp_path, "hetznercloud", "hcloud")
    rc, out = run(tmp_path, capsys, "inspect-resource", "hcloud_widget")
    assert rc == 0 and "hetznercloud/hcloud" in out["data"]["provider"]


def test_legacy_cache_file_still_works_with_a_version_warning(tmp_path, capsys):
    seed_schema(tmp_path, "hashicorp", "random", legacy=True)
    rc, out = run(tmp_path, capsys, "inspect-resource", "random_widget")
    assert rc == 0 and any("version" in w for w in out["warnings"])


def test_missing_schema_names_the_refresh_command(tmp_path, capsys):
    rc, out = run(tmp_path, capsys, "inspect-resource", "linode_instance")
    msg = out["error"]["message"]
    assert rc == 1 and "refresh-schema --provider hashicorp/linode" in msg
    assert "<" not in msg  # no placeholder an agent could paste into a shell


def test_damaged_schema_file_is_an_error_not_a_traceback(tmp_path, capsys):
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas" / "acme__acme.json").write_text("{bad")
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_widget", "--provider", "acme/acme")
    assert rc == 1 and "damaged" in out["error"]["message"]


# ---------- refresh-schema, with a fake terraform ----------

def fake_terraform(tmp_path, *, fail_with=None):
    schema = {"provider_schemas": {"registry.terraform.io/hetznercloud/hcloud": {
        "resource_schemas": {"hcloud_widget": {"block": SCHEMA_BLOCK}},
        "data_source_schemas": {}}}}
    payload = tmp_path / "schema_payload.json"
    payload.write_text(json.dumps(schema))
    lock = ('provider "registry.terraform.io/hetznercloud/hcloud" {\n'
            '  version     = "1.71.0"\n}\n')
    script = tmp_path / "fake_terraform.py"
    script.write_text(
        f"#!{sys.executable}\nimport sys, pathlib\n"
        f"fail = {fail_with!r}\n"
        "if fail:\n    sys.stderr.write(fail)\n    sys.exit(1)\n"
        "if sys.argv[1] == 'init':\n"
        f"    pathlib.Path('.terraform.lock.hcl').write_text({lock!r})\n"
        "elif sys.argv[1:3] == ['providers', 'schema']:\n"
        f"    print(open({str(payload)!r}).read())\n")
    script.chmod(0o755)
    return script


def test_refresh_schema_keys_by_namespace_and_records_the_version(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("TERRAFORM_BIN", str(fake_terraform(tmp_path)))
    rc, out = run(tmp_path / "c", capsys, "refresh-schema", "--provider", "hetznercloud/hcloud")
    assert rc == 0 and out["data"]["version"] == "1.71.0"
    assert (tmp_path / "c" / "schemas" / "hetznercloud__hcloud.json").exists()
    rc, out = run(tmp_path / "c", capsys, "inspect-resource", "hcloud_widget")
    assert rc == 0 and out["data"]["provider_version"] == "1.71.0"


def test_refresh_schema_keeps_terraforms_hint(tmp_path, capsys, monkeypatch):
    msg = ("╷\n│ Error: Failed to query available provider packages\n│ \n"
           + "│ provider registry lookup detail line\n" * 60
           + "│ Did you intend to use hetznercloud/hcloud? If so, you must specify that source\n╵\n")
    monkeypatch.setenv("TERRAFORM_BIN", str(fake_terraform(tmp_path, fail_with=msg)))
    rc, out = run(tmp_path / "c", capsys, "refresh-schema", "--provider", "hcloud")
    assert rc == 3 and "Did you intend to use hetznercloud/hcloud?" in out["error"]["message"]


def test_refresh_schema_refuses_offline_and_needs_a_provider(tmp_path, capsys):
    rc, out = run(tmp_path, capsys, "--offline", "refresh-schema", "--provider", "aws")
    assert rc == 2 and "offline" in out["error"]["message"]
    with pytest.raises(SystemExit) as e:
        rh.main(["--cache-dir", str(tmp_path), "refresh-schema"])
    assert e.value.code == 2


# ---------- module cache and validation ----------

MOD = {"id": "acme/net/aws/1.0.0", "version": "1.0.0", "source": "https://example.invalid/x",
       "description": "A network.", "versions": ["1.0.0", "0.9.0"], "submodules": [],
       "root": {"inputs": [{"name": "cidr", "type": "string", "required": True}],
                "outputs": [{"name": "vpc_id"}]}}
MOD_URL = "https://registry.terraform.io/v1/modules/acme/net/aws"


@pytest.mark.parametrize("bad", ["{trunc", "", "{}", "[1, 2]", '{"body": [1]}'])
def test_corrupt_module_cache_is_refetched(tmp_path, capsys, monkeypatch, bad):
    (tmp_path / rh._cache_key("v1/modules/acme/net/aws", {})).write_text(bad)
    serve(monkeypatch, {MOD_URL: MOD})
    rc, out = run(tmp_path, capsys, "inspect-module", "acme/net/aws")
    assert rc == 0 and out["data"]["inputs"][0]["name"] == "cidr"


def test_corrupt_cache_offline_is_a_clean_miss(tmp_path, capsys):
    (tmp_path / rh._cache_key("v1/modules/acme/net/aws", {})).write_text("{trunc")
    rc, out = run(tmp_path, capsys, "--offline", "inspect-module", "acme/net/aws")
    assert rc == 1 and out["ok"] is False


def test_non_string_retrieved_at_is_not_a_crash(tmp_path, capsys):
    (tmp_path / rh._cache_key("v1/modules/acme/net/aws", {})).write_text(
        json.dumps({"retrieved_at": 12345, "body": MOD}))
    rc, out = run(tmp_path, capsys, "--offline", "inspect-module", "acme/net/aws")
    assert rc == 0 and out["ok"]


def test_search_cache_keys_do_not_collide():
    keys = {rh._cache_key("v1/modules/search", {"q": q, "limit": "1"})
            for q in ("vpc network", "vpc-network", "vpc/network", "VPC", "vpc")}
    assert len(keys) == 5
    assert len({k.lower() for k in keys}) == 5  # also distinct on a case-insensitive disk


@pytest.mark.parametrize("argv, needle", [
    (["inspect-module", "acme/net/aws", "--fields", "bogus"], "--fields"),
    (["inspect-module", "acme/net/aws", "--fields", ""], "--fields"),
    (["inspect-module", "acme/net/aws", "--filter", "name="], "--filter"),
    (["inspect-module", "acme/net/aws", "--filter", "type~x"], "--filter"),
    (["inspect-module", "acme/net/aws", "--filter", ""], "--filter"),
    (["inspect-module", "acme/net/aws/1.0.0?x=1"], "not a version"),
    (["inspect-module", "acme/net/aws/v1.0.0"], "drop the leading"),
    (["search", ""], "query"),
    (["search", "x", "--limit", "0"], "--limit"),
    (["search", "x", "--limit", "100000"], "--limit"),
])
def test_usage_errors_before_any_fetch(tmp_path, capsys, argv, needle):
    rc, out = run(tmp_path, capsys, *argv)  # no_network: a fetch would fail the test
    assert rc == 2 and needle in out["error"]["message"]


def test_cache_dir_that_is_a_file_is_a_usage_error(tmp_path, capsys):
    f = tmp_path / "file"
    f.write_text("x")
    rc, out = run(f, capsys, "search", "vpc")
    assert rc == 2 and "--cache-dir" in out["error"]["message"]


def test_unwritable_cache_still_answers(tmp_path, capsys, monkeypatch):
    serve(monkeypatch, {MOD_URL: MOD})
    monkeypatch.setattr(rh.tempfile, "mkstemp", lambda **k: (_ for _ in ()).throw(OSError("ro")))
    rc, out = run(tmp_path, capsys, "inspect-module", "acme/net/aws")
    assert rc == 0 and any("could not write the cache" in w for w in out["warnings"])


def test_global_flags_after_the_subcommand(tmp_path, capsys, monkeypatch):
    serve(monkeypatch, {MOD_URL: MOD})
    rc = rh.main(["--cache-dir", str(tmp_path), "inspect-module", "acme/net/aws",
                  "--fields", "versions", "--format", "json"])
    assert rc == 0 and json.loads(capsys.readouterr().out)["data"]["versions"] == ["1.0.0", "0.9.0"]


def test_text_output_lists_versions_and_meta(tmp_path, capsys, monkeypatch):
    serve(monkeypatch, {MOD_URL: MOD})
    rh.main(["--cache-dir", str(tmp_path), "inspect-module", "acme/net/aws",
             "--fields", "versions,meta"])
    text = capsys.readouterr().out
    assert "versions: 1.0.0, 0.9.0" in text and "A network." in text


def test_counts_report_shown_and_total(tmp_path, capsys, monkeypatch):
    serve(monkeypatch, {MOD_URL: MOD})
    rc, out = run(tmp_path, capsys, "inspect-module", "acme/net/aws", "--filter", "zzz")
    c = out["data"]["counts"]
    assert (c["inputs"], c["inputs_total"], c["outputs_total"]) == (0, 1, 1)


def test_offline_and_refresh_together_is_a_usage_error(tmp_path, capsys):
    rc, out = run(tmp_path, capsys, "--offline", "--refresh", "search", "vpc")
    assert rc == 2


# ---------- second black-box round (2026-12-08) ----------

def seed_raw(cache: Path, ns: str, name: str, resources: dict, **extra):
    d = cache / "schemas"
    d.mkdir(parents=True, exist_ok=True)
    body = {"_provider": name, "_namespace": ns, "_version": "1.0.0",
            "_source": f"registry.terraform.io/{ns}/{name}", "_retrieved_at": rh._now(),
            "resources": resources, "data_sources": {}, **extra}
    (d / f"{ns}__{name}.json").write_text(json.dumps(body))


def test_deprecated_resource_says_so_with_its_message(tmp_path, capsys):
    seed_raw(tmp_path, "acme", "acme", {"acme_card": {
        "deprecated": True, "deprecation_message": "This resource no longer works.",
        "attributes": {"id": {"type": "string", "computed": True}}}})
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_card", "--provider", "acme/acme")
    assert rc == 0 and out["warnings"][0] == ("this resource is deprecated: "
                                              "This resource no longer works.")


def test_write_only_and_attribute_deprecation_message(tmp_path, capsys):
    seed_schema(tmp_path, "acme", "acme")
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_widget", "--provider", "acme/acme")
    attrs = {(a["block"], a["name"]): a for a in out["data"]["attributes"]}
    assert attrs[(None, "password_wo")]["write_only"] is True
    assert attrs[(None, "password")]["write_only"] is False
    assert attrs[(None, "legacy")]["deprecation_message"] == "Use name instead."
    assert any("write-only" in w for w in out["warnings"])


def test_block_selects_a_nested_attribute(tmp_path, capsys):
    seed_schema(tmp_path, "acme", "acme")
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_widget", "--provider", "acme/acme",
                  "--block", "meta")
    assert rc == 0 and [a["name"] for a in out["data"]["attributes"]] == ["cdn_only"]


def test_unknown_block_on_a_big_resource_names_close_ones_not_all(tmp_path, capsys):
    many = {f"b{i:02d}": {"nesting_mode": "list", "block": {}} for i in range(60)}
    seed_raw(tmp_path, "acme", "acme", {"acme_big": {"block_types": many}})
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_big", "--provider", "acme/acme",
                  "--block", "b0")
    msg = out["error"]["message"]
    assert rc == 2 and "60 blocks" in msg and len(msg) < 400


@pytest.mark.parametrize("bad", [
    {"attributes": {"x": None}},
    {"attributes": {"x": {"type": "string", "description": 5}}, "block_types": {"b": None}},
    {"block_types": {"b": {"nesting_mode": "list", "min_items": "one", "block": {}}}},
    {"attributes": "nope"},
])
def test_wrong_inner_types_are_a_damaged_cache_not_a_traceback(tmp_path, capsys, bad):
    seed_raw(tmp_path, "acme", "acme", {"acme_x": bad})
    rc, out = run(tmp_path, capsys, "inspect-resource", "acme_x", "--provider", "acme/acme")
    assert rc == 1 and "damaged" in out["error"]["message"]


def test_old_schema_and_refresh_flag_warn(tmp_path, capsys):
    seed_raw(tmp_path, "acme", "acme", {"acme_x": {}})
    path = tmp_path / "schemas" / "acme__acme.json"
    body = json.loads(path.read_text())
    body["_retrieved_at"] = "2024-01-01T00:00:00Z"
    path.write_text(json.dumps(body))
    rc, out = run(tmp_path, capsys, "--refresh", "inspect-resource", "acme_x", "--provider",
                  "acme/acme")
    assert rc == 0
    assert any("days old" in w for w in out["warnings"])
    assert any("--refresh does not apply" in w for w in out["warnings"])


@pytest.mark.parametrize("argv", [["inspect-resource"], ["search", "vpc", "--limit", "abc"],
                                  ["bogus"]])
def test_usage_errors_are_json_under_format_json(tmp_path, argv):
    import subprocess
    proc = subprocess.run([sys.executable, str(CLI), "--cache-dir", str(tmp_path),
                           "--format", "json", *argv], capture_output=True, text=True, check=False)
    out = json.loads(proc.stdout)
    assert proc.returncode == 2 and out["ok"] is False and out["error"]["code"] == 2


def test_refresh_schema_uses_its_own_plugin_dir_and_strips_colour(tmp_path, capsys, monkeypatch):
    env_log = tmp_path / "env.txt"
    script = tmp_path / "tf.py"
    script.write_text(
        f"#!{sys.executable}\nimport os, sys\n"
        f"open({str(env_log)!r}, 'w').write(os.environ.get('TF_PLUGIN_CACHE_DIR', ''))\n"
        "sys.stderr.write('\\x1b[31mError:\\x1b[0m no such provider')\nsys.exit(1)\n")
    script.chmod(0o755)
    monkeypatch.setenv("TERRAFORM_BIN", str(script))
    rc, out = run(tmp_path / "c", capsys, "refresh-schema", "--provider", "hashicorp/null")
    assert rc == 3 and "\x1b" not in out["error"]["message"]
    assert env_log.read_text() == str(tmp_path / "c" / "plugins")


def test_parallel_refresh_schema_runs_do_not_overlap(tmp_path):
    """The fake terraform fails if another copy is inside `init` at the same time."""
    import subprocess
    marker = tmp_path / "busy"
    schema = {"provider_schemas": {"registry.terraform.io/hashicorp/null": {
        "resource_schemas": {}, "data_source_schemas": {}}}}
    script = tmp_path / "tf.py"
    script.write_text(
        f"#!{sys.executable}\nimport os, sys, time, json\n"
        f"m = {str(marker)!r}\n"
        "if sys.argv[1] == 'init':\n"
        "    if os.path.exists(m):\n        sys.stderr.write('overlap'); sys.exit(1)\n"
        "    open(m, 'w').close(); time.sleep(0.3); os.remove(m)\n"
        f"else:\n    print(json.dumps({schema!r}))\n")
    script.chmod(0o755)
    env = {**__import__("os").environ, "TERRAFORM_BIN": str(script)}
    procs = [subprocess.Popen([sys.executable, str(CLI), "--cache-dir", str(tmp_path / "c"),
                               "refresh-schema", "--provider", "hashicorp/null"], env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for _ in range(4)]
    codes = [p.wait(timeout=60) for p in procs]
    assert codes == [0, 0, 0, 0], [p.stderr.read() for p in procs]
