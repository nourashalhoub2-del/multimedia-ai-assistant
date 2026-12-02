import 'package:flutter/widgets.dart';

import '../l10n/app_localizations.dart';

/// Holds the user's interface language choice for the current session.
///
/// `null` means "follow the device language" (falling back to English).
/// Like the Expo app, the choice is not persisted between launches yet.
class LocaleController extends ValueNotifier<Locale?> {
  LocaleController([super.initial]);

  static const List<Locale> supportedLocales =
      AppLocalizations.supportedLocales;

  void select(Locale locale) {
    assert(
      supportedLocales.any((l) => l.languageCode == locale.languageCode),
      'Unsupported locale: $locale',
    );
    value = Locale(locale.languageCode);
  }
}

/// Exposes the [LocaleController] to the widget tree.
class LocaleScope extends InheritedNotifier<LocaleController> {
  const LocaleScope({
    super.key,
    required LocaleController controller,
    required super.child,
  }) : super(notifier: controller);

  static LocaleController of(BuildContext context) {
    final scope = context.dependOnInheritedWidgetOfExactType<LocaleScope>();
    assert(scope != null, 'No LocaleScope found in context');
    return scope!.notifier!;
  }
}

/// Picks a supported locale for the device locale list, defaulting to English.
Locale resolveAppLocale(
  List<Locale>? deviceLocales,
  Iterable<Locale> supported,
) {
  for (final device in deviceLocales ?? const <Locale>[]) {
    for (final candidate in supported) {
      if (candidate.languageCode == device.languageCode) return candidate;
    }
  }
  return const Locale('en');
}
