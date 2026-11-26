"""Validate _manifest.json and webui.json with the pinned MaiBot host validators."""

from pathlib import Path
import json
import os
import sys


PLUGIN_ROOT = Path(__file__).parents[1]


def _add_host_path() -> Path:
    host = Path(os.environ["MAIBOT_APP_ROOT"])
    if str(host) not in sys.path:
        sys.path.insert(0, str(host))
    return host


def test_manifest_loads_on_pinned_host():
    host = _add_host_path()
    from src.plugin_runtime.runner.manifest_validator import ManifestValidator

    manifest = json.loads((PLUGIN_ROOT / "_manifest.json").read_text(encoding="utf-8"))
    validator = ManifestValidator(
        host_version="1.3.18",
        sdk_version="2.19.0",
        project_root=host,
        log_errors=False,
    )
    assert validator.validate(manifest), validator.errors


def test_webui_declaration_loads_on_pinned_host():
    _add_host_path()
    from src.plugin_runtime.webui_schema import load_webui_extension

    extension = load_webui_extension(str(PLUGIN_ROOT))
    assert extension is not None
    assert extension.workspace_title == "微博签到推送"
    assert len(extension.pages) == 1
    assert extension.pages[0].id == "weibo_notify"


def test_plugin_exports_create_plugin_and_passes_host_loader_contract():
    _add_host_path()
    import importlib.util
    from src.plugin_runtime.runner.plugin_loader import PluginLoader

    spec = importlib.util.spec_from_file_location(
        "weibo_notify_loader_check",
        PLUGIN_ROOT / "plugin.py",
        submodule_search_locations=[str(PLUGIN_ROOT)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    assert hasattr(module, "create_plugin"), "plugin.py must export create_plugin()"
    instance = module.create_plugin()
    PluginLoader._validate_sdk_plugin_contract("haipengtian.weibo-notify", instance)
