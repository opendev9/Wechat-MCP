"""Local exact-build acceptance; unsupported pairs and schema drift fail closed."""
import plistlib

import pytest

from tests.support.schemas import account_case
from wechat_bridge.adapters import wechat_4_1
from wechat_bridge.core.errors import BridgeError


@pytest.mark.parametrize("version,build,accepted", [
    ("4.2.0", "270350", True),
    ("4.2.1", "270604", True),
    ("4.2.0", "270604", False),
    ("4.2.0", "270349", False),
    ("4.2.0", "270351", False),
    ("4.1.15", "270350", False),
    ("4.2.0", "270135", False),
    ("4.2.1", "270350", False),
])
def test_installed_exact_pair(tmp_path, monkeypatch, version, build, accepted):
    cfg = account_case(tmp_path)
    info = tmp_path / "Info.plist"
    info.write_bytes(plistlib.dumps({"CFBundleShortVersionString": version, "CFBundleVersion": build}))
    monkeypatch.setattr(wechat_4_1, "INFO_PLIST", info)
    if accepted:
        adapter = wechat_4_1.open_adapter(cfg)
        assert adapter.build == build
        assert list(adapter.conversations())
    else:
        with pytest.raises(BridgeError, match="unsupported_build"):
            wechat_4_1.open_adapter(cfg)


def test_new_build_still_rejects_incompatible_schema(tmp_path):
    cfg = account_case(tmp_path, changes={
        "contact/contact.db": "ALTER TABLE contact RENAME COLUMN username TO unknown_column",
    })
    with pytest.raises(BridgeError, match="unsupported_schema"):
        wechat_4_1.open_adapter(cfg, build="270350")


@pytest.mark.parametrize("missing,partial_allowed", [
    ("message/message_1.db", True),
    ("session/session.db", False),
])
def test_missing_key_scope(tmp_path, monkeypatch, missing, partial_allowed):
    from dataclasses import replace

    cfg = account_case(tmp_path)
    manifest = wechat_4_1.load_manifest(cfg.state_dir / "keys.json")
    remaining = tuple(entry for entry in manifest.entries if entry.relative_path != missing)
    monkeypatch.setattr(wechat_4_1, "load_manifest", lambda path: replace(manifest, entries=remaining))
    with pytest.raises(BridgeError, match="key_coverage_incomplete"):
        wechat_4_1.open_adapter(cfg, build="270604")
    if partial_allowed:
        adapter = wechat_4_1.open_adapter(cfg, build="270604", allow_missing_message_shards=True)
        assert not adapter.coverage.ready
        assert missing not in adapter._dbs
        assert all(schema.relative_path != missing for schema in adapter.schemas)
        assert list(adapter.conversations())
    else:
        with pytest.raises(BridgeError, match="key_coverage_incomplete"):
            wechat_4_1.open_adapter(cfg, build="270604", allow_missing_message_shards=True)
