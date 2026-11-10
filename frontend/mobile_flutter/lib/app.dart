import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'camera/local_camera.dart';
import 'l10n/app_localizations.dart';
import 'localization/locale_controller.dart';
import 'navigation/app_shell.dart';
import 'session/owner_session.dart';
import 'theme/app_theme.dart';

class ViewSenseApp extends StatefulWidget {
  const ViewSenseApp({
    super.key,
    this.initialLocale,
    this.cameraGateway,
    this.sessionGateway,
  });

  /// Optional starting locale (used by tests). `null` follows the device.
  final Locale? initialLocale;
  final LocalCameraGateway? cameraGateway;
  final OwnerSessionGateway? sessionGateway;

  @override
  State<ViewSenseApp> createState() => _ViewSenseAppState();
}

class _ViewSenseAppState extends State<ViewSenseApp> {
  late final LocaleController _localeController = LocaleController(
    widget.initialLocale,
  );

  @override
  void dispose() {
    _localeController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return LocaleScope(
      controller: _localeController,
      child: ValueListenableBuilder<Locale?>(
        valueListenable: _localeController,
        builder: (context, locale, _) => MaterialApp(
          debugShowCheckedModeBanner: false,
          onGenerateTitle: (context) => AppLocalizations.of(context).appName,
          theme: buildAppTheme(),
          locale: locale,
          supportedLocales: AppLocalizations.supportedLocales,
          // GlobalMaterialLocalizations / GlobalWidgetsLocalizations provide
          // Arabic framework strings and switch Directionality to RTL.
          localizationsDelegates: const [
            AppLocalizations.delegate,
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
          localeListResolutionCallback: (deviceLocales, supported) =>
              resolveAppLocale(deviceLocales, supported),
          home: AppShell(
            cameraGateway: widget.cameraGateway,
            sessionGateway: widget.sessionGateway,
          ),
        ),
      ),
    );
  }
}
