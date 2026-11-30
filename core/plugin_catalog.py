"""内置平台目录：本轮显式装载 Muse 清单，并登记静态占位平台。

不做目录扫描。旧注册表（SUPPORTED_PLATFORMS / ChatGPT / iCloud）仍由
core.registry 管理；本模块只在其上合并目录展示字段。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import importlib
import json
import logging
from pathlib import Path
from typing import Any, Callable, Optional

from .simulation import (
    REGISTER_CAPABILITY,
    SIMULATE_REGISTRATION_CAPABILITY,
    SIMULATION_SCENARIOS,
    is_simulation_enabled,
)

logger = logging.getLogger(__name__)

INTERFACE_VERSION = 1
ALLOWED_STATUS = frozenset({"enabled", "disabled", "placeholder"})
KNOWN_CAPABILITIES = frozenset({REGISTER_CAPABILITY, SIMULATE_REGISTRATION_CAPABILITY})

_ROOT = Path(__file__).resolve().parent.parent
_MUSE_PACKAGE = "platforms.muse"
_MUSE_MANIFEST_PATH = _ROOT / "platforms" / "muse" / "manifest.json"

_PLACEHOLDERS: tuple[dict[str, Any], ...] = (
    {
        "id": "claude",
        "display_name": "Claude",
        "version": "0.0.0",
        "interface_version": INTERFACE_VERSION,
        "status": "placeholder",
        "capabilities": [],
    },
    {
        "id": "grok",
        "display_name": "Grok",
        "version": "0.0.0",
        "interface_version": INTERFACE_VERSION,
        "status": "placeholder",
        "capabilities": [],
    },
)


@dataclass
class CatalogEntry:
    id: str
    display_name: str
    version: str
    interface_version: int
    status: str
    declared_capabilities: list[str] = field(default_factory=list)
    entrypoint_spec: str = ""
    source: str = "builtin"
    compatible: bool = True
    load_ok: bool = True
    diagnostic: str = ""
    simulation_runner: Optional[Callable[..., Any]] = field(default=None, repr=False)

    def effective_capabilities(self, *, simulation_enabled: bool | None = None) -> list[str]:
        if not self.compatible or not self.load_ok or self.status != "enabled":
            return []
        enabled = (
            is_simulation_enabled()
            if simulation_enabled is None
            else bool(simulation_enabled)
        )
        effective: list[str] = []
        for cap in self.declared_capabilities:
            if cap not in KNOWN_CAPABILITIES:
                continue
            if cap == SIMULATE_REGISTRATION_CAPABILITY:
                if enabled and self.simulation_runner is not None:
                    effective.append(cap)
                continue
            effective.append(cap)
        return effective

    def executable(self, *, simulation_enabled: bool | None = None) -> bool:
        return bool(self.effective_capabilities(simulation_enabled=simulation_enabled))

    def to_public_dict(self, *, simulation_enabled: bool | None = None) -> dict[str, Any]:
        effective = self.effective_capabilities(simulation_enabled=simulation_enabled)
        payload: dict[str, Any] = {
            "name": self.id,
            "id": self.id,
            "display_name": self.display_name,
            "version": self.version,
            "status": self.status,
            "capabilities": list(self.declared_capabilities),
            "effective_capabilities": effective,
            "executable": bool(effective),
        }
        if self.diagnostic:
            payload["diagnostic"] = self.diagnostic
        return payload


_entries: dict[str, CatalogEntry] = {}
_diagnostics: list[str] = []
_loaded = False


def get_diagnostics() -> list[str]:
    return list(_diagnostics)


def get_entry(platform_id: str) -> Optional[CatalogEntry]:
    key = str(platform_id or "").strip().lower()
    return _entries.get(key)


def get_capability_entrypoint(platform_id: str, capability: str) -> Optional[Callable[..., Any]]:
    """按已加载的能力检索执行入口，不按平台 ID 写死分支。"""
    entry = get_entry(platform_id)
    if entry is None:
        return None
    if capability not in entry.effective_capabilities():
        return None
    if capability == SIMULATE_REGISTRATION_CAPABILITY:
        return entry.simulation_runner
    return None


def list_catalog() -> list[dict[str, Any]]:
    if not _loaded:
        load_catalog()
    return [entry.to_public_dict() for entry in _entries.values()]


def load_catalog(*, muse_manifest_path: Path | None = None) -> list[str]:
    """显式装载内置定义。可重复调用，后一次覆盖前一次。"""
    global _loaded
    _entries.clear()
    _diagnostics.clear()

    _merge_registry_platforms()
    _load_muse_manifest(Path(muse_manifest_path) if muse_manifest_path else _MUSE_MANIFEST_PATH)
    for raw in _PLACEHOLDERS:
        entry = CatalogEntry(
            id=str(raw["id"]),
            display_name=str(raw["display_name"]),
            version=str(raw["version"]),
            interface_version=int(raw["interface_version"]),
            status=str(raw["status"]),
            declared_capabilities=list(raw.get("capabilities") or []),
            source="placeholder",
        )
        _put_entry(entry)

    _loaded = True
    for message in _diagnostics:
        logger.warning("%s", message)
    return get_diagnostics()


def _put_entry(entry: CatalogEntry) -> None:
    _entries[entry.id] = entry
    if entry.diagnostic:
        _diagnostics.append(f"{entry.id}: {entry.diagnostic}")


def _merge_registry_platforms() -> None:
    try:
        from .registry import list_platforms
    except Exception as exc:  # pragma: no cover - 注册表初始化失败不应阻断目录
        _diagnostics.append(f"registry: 旧注册表读取失败（{type(exc).__name__}），ChatGPT 路径仍由原模块负责")
        return

    for item in list_platforms():
        name = str(item.get("name") or "").strip().lower()
        if not name:
            continue
        _entries[name] = CatalogEntry(
            id=name,
            display_name=str(item.get("display_name") or name),
            version=str(item.get("version") or "1.0.0"),
            interface_version=INTERFACE_VERSION,
            status="enabled",
            declared_capabilities=[REGISTER_CAPABILITY],
            source="registry",
            compatible=True,
            load_ok=True,
        )


def _load_muse_manifest(path: Path) -> None:
    entry = _read_trusted_manifest(
        path=path,
        expected_id="muse",
        trusted_package=_MUSE_PACKAGE,
    )
    _put_entry(entry)


def _read_trusted_manifest(
    *,
    path: Path,
    expected_id: str,
    trusted_package: str,
) -> CatalogEntry:
    fallback = CatalogEntry(
        id=expected_id,
        display_name=expected_id.title(),
        version="0.0.0",
        interface_version=INTERFACE_VERSION,
        status="disabled",
        source="builtin",
        compatible=False,
        load_ok=False,
    )
    try:
        raw_text = path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except FileNotFoundError:
        fallback.diagnostic = "未找到 manifest，已标记为不可执行"
        return fallback
    except Exception as exc:
        fallback.diagnostic = f"manifest 无法解析（{type(exc).__name__}），已标记为不可执行"
        return fallback

    if not isinstance(data, dict):
        fallback.diagnostic = "manifest 必须是对象，已标记为不可执行"
        return fallback

    errors: list[str] = []
    platform_id = str(data.get("id") or "").strip().lower()
    if platform_id != expected_id:
        errors.append(f"id 必须为 {expected_id}")
    display_name = str(data.get("display_name") or "").strip()
    if not display_name:
        errors.append("缺少 display_name")
    version = str(data.get("version") or "").strip()
    if not version:
        errors.append("缺少 version")

    interface_version = data.get("interface_version")
    if not isinstance(interface_version, int) or isinstance(interface_version, bool) or interface_version != INTERFACE_VERSION:
        errors.append("interface_version 仅接受整数 1")

    status = str(data.get("status") or "").strip()
    if status not in ALLOWED_STATUS:
        errors.append("status 必须是 enabled、disabled 或 placeholder")

    capabilities = data.get("capabilities")
    if not isinstance(capabilities, list) or any(not isinstance(item, str) or not item.strip() for item in capabilities):
        errors.append("capabilities 必须是字符串数组")
        capabilities = []
    else:
        capabilities = [item.strip() for item in capabilities]

    entrypoint_spec = str(data.get("entrypoint") or "").strip()
    needs_entrypoint = status == "enabled" and SIMULATE_REGISTRATION_CAPABILITY in capabilities
    if needs_entrypoint and not entrypoint_spec:
        errors.append("可执行插件必须提供 entrypoint")

    if errors:
        fallback.id = platform_id or expected_id
        fallback.display_name = display_name or fallback.display_name
        fallback.version = version or fallback.version
        fallback.status = status if status in ALLOWED_STATUS else "disabled"
        fallback.declared_capabilities = list(capabilities)
        fallback.entrypoint_spec = entrypoint_spec
        fallback.compatible = False
        fallback.load_ok = False
        fallback.diagnostic = "manifest 不兼容：" + "；".join(errors)
        return fallback

    entry = CatalogEntry(
        id=platform_id,
        display_name=display_name,
        version=version,
        interface_version=interface_version,
        status=status,
        declared_capabilities=list(capabilities),
        entrypoint_spec=entrypoint_spec,
        source="builtin",
        compatible=True,
        load_ok=True,
    )

    if needs_entrypoint:
        runner, load_error = _resolve_trusted_entrypoint(trusted_package, entrypoint_spec)
        if runner is None:
            entry.load_ok = False
            entry.simulation_runner = None
            entry.diagnostic = load_error or "入口加载失败，已标记为不可执行"
        else:
            entry.simulation_runner = runner
    return entry


def _resolve_trusted_entrypoint(
    trusted_package: str,
    spec: str,
) -> tuple[Optional[Callable[..., Any]], str]:
    """只从受信任包解析 entrypoint，格式为 plugin:attr。"""
    if ":" not in spec:
        return None, "entrypoint 格式无效，应为 plugin:属性名"
    module_name, _, attr = spec.partition(":")
    module_name = module_name.strip()
    attr = attr.strip()
    if module_name != "plugin" or not attr or "." in attr:
        return None, "entrypoint 只能指向受信任包内的 plugin:属性名"
    try:
        module = importlib.import_module(f"{trusted_package}.{module_name}")
        runner = getattr(module, attr)
    except Exception as exc:
        return None, f"入口加载失败（{type(exc).__name__}）"
    if not callable(runner):
        return None, "入口不是可调用对象"
    return runner, ""


# 启动诊断里可能用到的场景枚举，供外部校验复用。
assert SIMULATION_SCENARIOS
