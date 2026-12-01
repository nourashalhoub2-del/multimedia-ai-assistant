import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/app.dart';
import 'package:viewsense_flutter/camera/local_camera.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/settings/app_preferences.dart';
import 'package:viewsense_flutter/widgets/proactive_alert_banner.dart';
import 'package:viewsense_flutter/widgets/screen_layout.dart';

import 'helpers.dart';

class _Camera implements LocalCameraSession {
  @override
  double get aspectRatio => 4 / 3;
  @override
  Widget buildPreview() =>
      const ColoredBox(key: Key('fake-camera-preview'), color: Colors.black);
  @override
  Future<void> initialize() async {}
  @override
  Future<void> dispose() async {}
}

class _Cameras implements LocalCameraGateway {
  @override
  Future<LocalCameraSession> createRearSession() async => _Camera();
}

class _Sessions implements OwnerSessionGateway {
  @override
  Future<OwnerSession> create(SessionConsent consent) async => OwnerSession(
    sessionId: 'session-1',
    accessToken: 'kept-in-memory',
    expiresAt: DateTime.now().toUtc().add(const Duration(hours: 1)),
    consent: consent,
  );
  @override
  Future<OwnerSession> replaceConsent(
    OwnerSession session,
    SessionConsent consent,
  ) async => session.withConsent(consent);
  @override
  Future<void> end(OwnerSession session) async {}
}

const _phones = {'small phone': Size(320, 640), 'phone': Size(390, 844)};

Future<AppPreferences> _pump(
  WidgetTester tester, {
  required Size size,
  required double system,
  required Locale locale,
  required AppTextSize textSize,
  bool easy = false,
}) async {
  tester.view.devicePixelRatio = 3.0;
  tester.view.physicalSize = size * 3.0;
  tester.platformDispatcher.textScaleFactorTestValue = system;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
  // Speech off: these tests are about layout (no TTS plugin under test).
  final preferences = AppPreferences()
    ..setTextSize(textSize)
    ..setEasyMode(easy)
    ..setSpeakAnswers(false);
  addTearDown(preferences.dispose);
  // A fresh app each time (several sizes may be pumped in one test).
  await tester.pumpWidget(const SizedBox());
  await tester.pumpWidget(
    ViewSenseApp(
      initialLocale: locale,
      preferences: preferences,
      cameraGateway: _Cameras(),
      sessionGateway: _Sessions(),
    ),
  );
  await tester.pumpAndSettle();
  return preferences;
}

/// Fails on layout overflow, on text whose box is shorter than its lines,
/// and on text cut without an ellipsis (an ellipsized label keeps its full
/// text in the semantics tree).
void expectTextFits(WidgetTester tester, String where) {
  expect(tester.takeException(), isNull, reason: 'layout overflow: $where');
  for (final element in find.byType(RichText, skipOffstage: true).evaluate()) {
    final paragraph = element.renderObject! as RenderParagraph;
    if (!paragraph.hasSize || paragraph.size.isEmpty) continue;
    final text = paragraph.text.toPlainText();
    if (text.trim().isEmpty) continue;
    if (paragraph.didExceedMaxLines) {
      expect(
        paragraph.overflow,
        TextOverflow.ellipsis,
        reason: '"$text" is cut without an ellipsis: $where',
      );
    }
    final needed = paragraph.getMaxIntrinsicHeight(paragraph.size.width);
    expect(
      paragraph.size.height + 0.5,
      greaterThanOrEqualTo(needed),
      reason:
          '"$text" is vertically clipped '
          '(${paragraph.size.height} < $needed): $where',
    );
  }
}

double _scaleAt(WidgetTester tester, Finder finder) =>
    tester.renderObject<RenderParagraph>(finder).textScaler.scale(10) / 10;

void main() {
  test('Normal keeps the phone scale; Large and Extra large are distinct and capped', () {
    for (final system in [1.0, 1.3]) {
      expect(effectiveTextScale(system, AppTextSize.normal), system);
      expect(
        effectiveTextScale(system, AppTextSize.large),
        closeTo(system * 1.25, 1e-9),
      );
    }
    expect(effectiveTextScale(1.0, AppTextSize.extraLarge), 1.5);
    expect(
      effectiveTextScale(1.3, AppTextSize.extraLarge),
      closeTo(1.95, 1e-9),
    );
    expect(effectiveTextScale(1.5, AppTextSize.extraLarge), kMaxAppTextScale);
    expect(
      effectiveTextScale(2.2, AppTextSize.large),
      2.2,
      reason: 'phone setting kept',
    );
  });

  for (final entry in _phones.entries) {
    for (final system in [1.0, 1.3]) {
      for (final locale in const [Locale('en'), Locale('ar')]) {
        for (final textSize in AppTextSize.values) {
          final where =
              '${entry.key}, system $system, ${locale.languageCode}, ${textSize.name}';
          testWidgets('every screen fits: $where', (tester) async {
            await _pump(
              tester,
              size: entry.value,
              system: system,
              locale: locale,
              textSize: textSize,
            );
            final l10n = lookupAppLocalizations(locale);

            // The chosen size really applies (Normal = phone scale).
            expect(
              _scaleAt(tester, find.text(l10n.startLine)),
              closeTo(effectiveTextScale(system, textSize), 1e-6),
            );
            expectTextFits(tester, 'Assist start, $where');

            await tester.tap(find.byKey(const Key('camera-start')));
            await tester.pumpAndSettle();
            expectTextFits(tester, 'permission sheet, $where');
            await tickConsent(tester);
            await confirmConsent(tester);
            expect(find.byKey(const Key('assist-controls')), findsOneWidget);
            expectTextFits(tester, 'Assist running, $where');

            await tester.tap(find.byKey(const Key('camera-describe')));
            await tester.pumpAndSettle();
            expect(find.byKey(const Key('assist-answer-card')), findsOneWidget);
            expectTextFits(tester, 'answer card, $where');
            // Controls stay on screen with the card open.
            final stop = tester.getRect(find.byKey(const Key('camera-stop')));
            expect(stop.bottom, lessThanOrEqualTo(entry.value.height));
            expect(stop.height, greaterThanOrEqualTo(48));

            await tapTab(tester, 'nav-history');
            expectTextFits(tester, 'History, $where');

            await tapTab(tester, 'nav-settings');
            expectTextFits(tester, 'Settings, $where');
            await openMoreSettings(tester);
            expectTextFits(tester, 'More settings, $where');
            await scrollAndTap(
              tester,
              find.byKey(const Key('settings-advanced')),
            );
            expectTextFits(tester, 'Settings advanced, $where');

            await scrollAndTap(
              tester,
              find.byKey(const Key('settings-help-row')),
            );
            expectTextFits(tester, 'Help, $where');
          });
        }
      }
    }
  }

  testWidgets(
    'Large is measurably bigger than Normal, Extra large bigger still',
    (tester) async {
      final heights = <AppTextSize, double>{};
      final scales = <AppTextSize, double>{};
      for (final textSize in AppTextSize.values) {
        await _pump(
          tester,
          size: const Size(390, 844),
          system: 1.0,
          locale: const Locale('en'),
          textSize: textSize,
        );
        await tapTab(tester, 'nav-settings');
        final preview = find.text(
          'Preview: this is how text looks in ViewSense.',
        );
        await tester.ensureVisible(preview);
        await tester.pumpAndSettle();
        scales[textSize] = _scaleAt(tester, preview);
        heights[textSize] = tester
            .getSize(
              find.descendant(
                of: find.byType(ScreenHeading),
                matching: find.text('Settings'),
              ),
            )
            .height;
      }
      expect(scales[AppTextSize.normal], 1.0);
      expect(scales[AppTextSize.large], 1.25);
      expect(scales[AppTextSize.extraLarge], 1.5);
      expect(
        heights[AppTextSize.large]!,
        greaterThan(heights[AppTextSize.normal]! * 1.15),
      );
      expect(
        heights[AppTextSize.extraLarge]!,
        greaterThan(heights[AppTextSize.large]! * 1.1),
      );
    },
  );

  testWidgets('Settings preview follows the chosen size live', (tester) async {
    final preferences = await _pump(
      tester,
      size: const Size(390, 844),
      system: 1.0,
      locale: const Locale('en'),
      textSize: AppTextSize.normal,
    );
    await tapTab(tester, 'nav-settings');
    final preview = find.text('Preview: this is how text looks in ViewSense.');
    await tester.ensureVisible(preview);
    await tester.pumpAndSettle();
    expect(_scaleAt(tester, preview), 1.0);
    await scrollAndTap(tester, find.byKey(const Key('text-size-large')));
    expect(preferences.textSize, AppTextSize.large);
    expect(_scaleAt(tester, preview), 1.25);
  });

  for (final locale in const [Locale('en'), Locale('ar')]) {
    testWidgets(
      'easy mode: text size applies, the huge Ask button keeps its size (${locale.languageCode})',
      (tester) async {
        final askHeights = <AppTextSize, double>{};
        for (final textSize in AppTextSize.values) {
          await _pump(
            tester,
            size: const Size(390, 844),
            system: 1.3,
            locale: locale,
            textSize: textSize,
            easy: true,
          );
          final l10n = lookupAppLocalizations(locale);
          expect(
            _scaleAt(tester, find.text(l10n.startLine)),
            closeTo(effectiveTextScale(1.3, textSize), 1e-6),
          );
          await startAssist(tester);
          expectTextFits(tester, 'easy Assist ${textSize.name}');
          askHeights[textSize] = tester
              .getSize(find.byKey(const Key('voice-hold-to-ask')))
              .height;
        }
        for (final textSize in AppTextSize.values) {
          expect(
            askHeights[textSize]!,
            greaterThanOrEqualTo(askHeights[AppTextSize.normal]! - 0.5),
            reason: 'Ask keeps at least its size at ${textSize.name}',
          );
        }
      },
    );
  }

  for (final locale in const [Locale('en'), Locale('ar')]) {
    for (final scale in [1.0, 1.625, 2.0]) {
      testWidgets(
        'warning banner fits at text scale $scale (${locale.languageCode})',
        (tester) async {
          tester.view.devicePixelRatio = 3.0;
          tester.view.physicalSize = const Size(320, 640) * 3.0;
          addTearDown(tester.view.reset);
          await tester.pumpWidget(
            MaterialApp(
              locale: locale,
              localizationsDelegates: AppLocalizations.localizationsDelegates,
              supportedLocales: AppLocalizations.supportedLocales,
              home: MediaQuery.withClampedTextScaling(
                minScaleFactor: scale,
                maxScaleFactor: scale,
                child: Scaffold(
                  body: Padding(
                    padding: const EdgeInsets.all(16),
                    child: ProactiveAlertBanner(
                      alert: ProactiveAlert(
                        sequence: 1,
                        type: 'closed_door',
                        value: 'door',
                        message: 'Possible closed door detected.',
                        timestamp: DateTime.now(),
                        announce: true,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          );
          await tester.pumpAndSettle();
          expectTextFits(tester, 'banner $scale ${locale.languageCode}');
          final banner = find.byKey(const Key('automatic-warning-banner'));
          final icon = tester.getRect(
            find.descendant(of: banner, matching: find.byType(Icon)),
          );
          final box = tester.getRect(banner);
          expect(
            (icon.center.dy - box.center.dy).abs(),
            lessThan(1),
            reason: 'icon vertically centred',
          );
          final rtl = locale.languageCode == 'ar';
          expect(
            rtl
                ? icon.center.dx > box.center.dx
                : icon.center.dx < box.center.dx,
            isTrue,
            reason: 'icon on the start side',
          );
        },
      );
    }
  }
}
