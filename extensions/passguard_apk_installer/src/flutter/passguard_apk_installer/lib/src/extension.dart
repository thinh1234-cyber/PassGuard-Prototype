import 'package:flet/flet.dart';

import 'apk_installer_service.dart';

class Extension extends FletExtension {
  @override
  FletService? createService(Control control) {
    switch (control.type) {
      case "passguard_apk_installer":
        return ApkInstallerService(control: control);
      default:
        return null;
    }
  }
}
