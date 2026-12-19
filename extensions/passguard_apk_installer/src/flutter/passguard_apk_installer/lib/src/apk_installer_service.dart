import 'package:flet/flet.dart';
import 'package:flutter/services.dart';

class ApkInstallerService extends FletService {
  ApkInstallerService({required super.control});

  static const MethodChannel _channel =
      MethodChannel('com.thinh1234.passguard/apk_installer');

  @override
  void init() {
    super.init();
    control.addInvokeMethodListener(_invokeMethod);
  }

  Future<dynamic> _invokeMethod(String name, dynamic args) async {
    switch (name) {
      case "install_apk":
        final path = (args as Map?)?["path"]?.toString();
        if (path == null || path.isEmpty) {
          throw ArgumentError("Missing APK path.");
        }
        return _channel.invokeMethod<String>('installApk', {'path': path});
      default:
        throw Exception("Unknown ApkInstaller method: $name");
    }
  }

  @override
  void dispose() {
    control.removeInvokeMethodListener(_invokeMethod);
    super.dispose();
  }
}
