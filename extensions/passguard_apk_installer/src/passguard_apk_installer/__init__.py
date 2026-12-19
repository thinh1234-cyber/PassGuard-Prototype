import flet as ft


@ft.control("passguard_apk_installer")
class ApkInstaller(ft.Service):
    """Flet service that invokes Android's native Package Installer via FileProvider."""

    async def install_apk(self, path: str) -> str:
        result = await self._invoke_method("install_apk", {"path": path})
        return str(result or "")
