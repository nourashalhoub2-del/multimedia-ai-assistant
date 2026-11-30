import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'camera/local_camera.dart';
import 'l10n/app_localizations.dart';
import 'localization/locale_controller.dart';
import 'navigation/app_shell.dart';
import 'session/owner_session.dart';
import 'settings/app_preferences.dart';
import 'settings/session_permissions.dart';
import 'theme/app_theme.dart';

class ViewSenseApp extends StatefulWidget {
  const ViewSenseApp({
    super.key,
    this.initialLocale,
    this.cameraGateway,
    this.sessionGateway,
    this.preferences,
    this.permissions,
  });

  /// Optional starting locale (used by tests). `null` follows the device.
  final Locale? initialLocale;
  final LocalCameraGateway? cameraGateway;
  final OwnerSessionGateway? sessionGateway;

  /// Injected in tests; otherwise owned by the app.
  final AppPreferences? preferences;
  final SessionPermissions? permissions;

  @override
  State<ViewSenseApp> createState() => _ViewSenseAppState();
}

class _ViewSenseAppState extends State<ViewSenseApp> {
  late final LocaleController _localeController = LocaleController(
    widget.initialLocale,
  );

  late final AppPreferences _preferences =
      widget.preferences ?? AppPreferences();
  late final SessionPermissions _permissions =
      widget.permissions ?? SessionPermissions();

  @override
  void dispose() {
    _localeController.dispose();
    if (widget.preferences == null) _preferences.dispose();
    if (widget.permissions == null) _permissions.dispose();
    super.dispose();
  }

  ThemeMode get _themeMode => switch (_preferences.themeMode) {
        AppThemeMode.system => ThemeMode.system,
        AppThemeMode.light => ThemeMode.light,
        AppThemeMode.dark => ThemeMode.dark,
      };

  @override
  Widget build(BuildContext context) {
    return LocaleScope(
      controller: _localeController,
      child: ListenableBuilder(
        listenable: Listenable.merge([_localeController, _preferences]),
        builder: (context, _) => MaterialApp(
          debugShowCheckedModeBanner: false,
          onGenerateTitle: (context) => AppLocalizations.of(context).appName,
          theme: buildAppTheme(highContrast: _preferences.highContrast),
          darkTheme: buildAppTheme(
            brightness: Brightness.dark,
            highContrast: _preferences.highContrast,
          ),
          themeMode: _themeMode,
          // The chosen text size multiplies (never replaces) the system
          // scale. Normal keeps the phone's own scaler untouched.
          builder: (context, child) {
            final media = MediaQuery.of(context);
            final size = _preferences.textSize;
            if (size == AppTextSize.normal) return child!;
            final system = media.textScaler.scale(16) / 16;
            return MediaQuery(
              data: media.copyWith(
                textScaler: TextScaler.linear(effectiveTextScale(system, size)),
              ),
              child: child!,
            );
          },
          locale: _localeController.value,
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
            preferences: _preferences,
            permissions: _permissions,
          ),
        ),
      ),
    );
  }
}
