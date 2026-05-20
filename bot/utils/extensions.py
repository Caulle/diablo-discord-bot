from __future__ import annotations

from importlib import import_module
from pkgutil import iter_modules


def discover_extensions(package_name: str) -> list[str]:
    package = import_module(package_name)
    extensions: list[str] = []

    for module_info in iter_modules(package.__path__, prefix=f"{package_name}."):
        if module_info.ispkg:
            extensions.extend(discover_extensions(module_info.name))
            continue

        if module_info.name.endswith(".__init__"):
            continue
        extensions.append(module_info.name)

    return extensions
