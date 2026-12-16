import importlib
import pkgutil

PACKAGES = ("beacon.features", "beacon.checks", "beacon.notify")


def load_all() -> list:
    """Import every module of the plugin packages (registers routers, checks, notifiers, jobs, subscribers)."""
    import beacon.models  # noqa: F401  core tables
    mods = []
    for pkg_name in PACKAGES:
        pkg = importlib.import_module(pkg_name)
        for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
            if not info.name.startswith("_"):
                mods.append(importlib.import_module(f"{pkg_name}.{info.name}"))
    return mods
