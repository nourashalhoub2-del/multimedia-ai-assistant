// Round 2 (A1, A2, A3): top bar alignment, landscape layouts, safe areas, and
// the Easy mode Ask button at every text size, in English and Arabic.
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/app.dart';
import 'package:viewsense_flutter/camera/local_camera.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/settings/app_preferences.dart';
import 'package:viewsense_flutter/theme/app_colors.dart';
import 'package:viewsense_flutter/widgets/app_logo.dart';
import 'package:viewsense_flutter/widgets/detection_overlay.dart';

import 'helpers.dart';

class _Camera implements LocalCameraSession {
  @override
  double get aspectRatio => 4 / 3;
  @override
  Widget buildPreview() => const ColoredBox(color: Colors.black);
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
  Future<OwnerSession> replaceConsent(OwnerSession session, SessionConsent consent) async =>
      session.withConsent(consent);
  @override
  Future<void> end(OwnerSession session) async {}
}

const _portrait = Size(390, 844);
const _landscape = Size(844, 390);
const _smallLandscape = Size(640, 360);

Future<void> _pump(
  WidgetTester tester, {
  required Size size,
  required Locale locale,
  required AppTextSize textSize,
  required bool easy,
  EdgeInsets inset = EdgeInsets.zero,
}) async {
  tester.view.devicePixelRatio = 3.0;
  tester.view.physicalSize = size * 3.0;
  tester.view.padding = FakeViewPadding(
    left: inset.left * 3, top: inset.top * 3, right: inset.right * 3, bottom: inset.bottom * 3);
  tester.platformDispatcher.textScaleFactorTestValue = 1.0;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
  final preferences = AppPreferences()
    ..setTextSize(textSize)
    ..setEasyMode(easy)
    ..setSpeakAnswers(false);
  addTearDown(preferences.dispose);
  await tester.pumpWidget(const SizedBox());
  await tester.pumpWidget(ViewSenseApp(
    initialLocale: locale,
    preferences: preferences,
    cameraGateway: _Cameras(),
    sessionGateway: _Sessions(),
  ));
  await tester.pumpAndSettle();
}

Future<void> pumpForDebug(WidgetTester t, Size s, Locale l, AppTextSize ts, bool e) =>
    _pump(t, size: s, locale: l, textSize: ts, easy: e);

void _noOverflow(WidgetTester tester, String where) {
  expect(tester.takeException(), isNull, reason: 'layout overflow: $where');
  for (final element in find.byType(RichText).evaluate()) {
    final paragraph = element.renderObject! as RenderParagraph;
    if (!paragraph.hasSize || paragraph.size.isEmpty) continue;
    final needed = paragraph.getMaxIntrinsicHeight(paragraph.size.width);
    expect(paragraph.size.height + 0.5, greaterThanOrEqualTo(needed),
        reason: '"${paragraph.text.toPlainText()}" clipped: $where');
  }
}

/// Distance of [rect] from the screen's end edge (right in English, left in Arabic).
double _endGap(Rect rect, Size screen, bool rtl) => rtl ? rect.left : screen.width - rect.right;

void main() {
  for (final orientation in ['portrait', 'landscape']) {
    final size = orientation == 'portrait' ? _portrait : _landscape;
    // A status bar in portrait; a display cutout on the left in landscape.
    final inset = orientation == 'portrait'
        ? const EdgeInsets.only(top: 24)
        : const EdgeInsets.only(left: 32);
    for (final locale in const [Locale('en'), Locale('ar')]) {
      final rtl = locale.languageCode == 'ar';
      for (final textSize in const [AppTextSize.normal, AppTextSize.extraLarge]) {
        for (final easy in [false, true]) {
          final where = '$orientation, ${locale.languageCode}, ${textSize.name}, easy=$easy';

          testWidgets('start screen: aligned help, logo never covered ($where)', (tester) async {
            await _pump(tester, size: size, locale: locale, textSize: textSize, easy: easy, inset: inset);
            _noOverflow(tester, 'start $where');
            final help = tester.getRect(find.byKey(const Key('assist-help')));
            expect(_endGap(help, size, rtl), closeTo(AppSpace.m + (rtl ? inset.left : inset.right), 1),
                reason: '? flush to the end edge');
            final logo = tester.getRect(find.byType(AppLogo));
            final start = tester.getRect(find.byKey(const Key('camera-start')));
            expect(logo.overlaps(start), isFalse, reason: 'Start must not cover the logo');
            expect(logo.top, greaterThanOrEqualTo(inset.top));
            expect(logo.bottom, lessThanOrEqualTo(size.height));
            expect(start.bottom, lessThanOrEqualTo(size.height));
            if (orientation == 'landscape') {
              expect(find.byKey(const Key('assist-start-landscape')), findsOneWidget);
              expect(find.byKey(const Key('nav-rail')), findsOneWidget);
              expect(find.byType(NavigationBar), findsNothing);
            } else {
              expect(find.byType(NavigationBar), findsOneWidget);
            }
          });

          testWidgets('session: ⋮ and ? at the end edge, controls clear ($where)', (tester) async {
            await _pump(tester, size: size, locale: locale, textSize: textSize, easy: easy, inset: inset);
            await startAssist(tester);
            _noOverflow(tester, 'session $where');
            final chip = tester.getRect(find.byKey(const Key('camera-local-indicator')));
            final help = tester.getRect(find.byKey(const Key('assist-help')));
            final menu = tester.getRect(find.byKey(const Key('camera-menu')));
            // The camera area: the whole screen in portrait; beside the rail
            // (which takes the cutout on its side) in landscape.
            var bodyLeft = 0.0;
            var bodyRight = size.width;
            if (orientation == 'landscape') {
              final rail = tester.getRect(find.byKey(const Key('nav-rail')));
              if (rtl) {
                bodyRight = rail.left - 1;
                bodyLeft = inset.left; // the cutout is on the camera's end side
              } else {
                bodyLeft = rail.right + 1;
              }
            }
            final chipGap = rtl ? bodyRight - chip.right : chip.left - bodyLeft;
            final helpGap = rtl ? help.left - bodyLeft : bodyRight - help.right;
            expect(chipGap, closeTo(AppSpace.m, 1), reason: 'Live chip margin');
            expect(helpGap, closeTo(AppSpace.m, 1), reason: '? has the same margin at the end');
            final sameRow = (menu.center.dy - help.center.dy).abs() < 1;
            expect(
              sameRow
                  ? (rtl ? menu.left >= help.right - 0.5 : menu.right <= help.left + 0.5)
                  : menu.bottom <= help.top + 0.5,
              isTrue,
              reason: '⋮ sits before ? (or above it when labels wrap)',
            );
            expect(_endGap(menu, size, rtl), lessThanOrEqualTo(_endGap(help, size, rtl) + 300),
                reason: '⋮ is at the end side, not in the middle');
            expect(rtl ? menu.center.dx < size.width / 2 : menu.center.dx > size.width / 2, isTrue,
                reason: '⋮ is on the end half');
            if (!easy) {
              // One row: the chip, ⋮ and ? are vertically centred together.
              expect(help.center.dy, closeTo(chip.center.dy, 1));
              expect(menu.center.dy, closeTo(chip.center.dy, 1));
            }
            expect(help.top, lessThan(size.height / 3), reason: '? stays at the top');
            final controls = tester.getRect(find.byKey(const Key('assist-controls')));
            expect(controls.overlaps(help), isFalse);
            expect(controls.overlaps(menu), isFalse);
            // Stop is on screen, or (landscape at Extra large text, where the
            // panel scrolls) can be scrolled fully into view.
            final stopFinder = find.byKey(const Key('camera-stop'));
            await tester.ensureVisible(stopFinder);
            await tester.pumpAndSettle();
            final stop = tester.getRect(stopFinder);
            expect(stop.bottom, lessThanOrEqualTo(size.height + 0.5));
            expect(stop.top, greaterThanOrEqualTo(help.bottom - 0.5), reason: 'Stop is never under the top bar');
            expect(stop.height, greaterThanOrEqualTo(48));
            if (easy) {
              await tester.ensureVisible(find.byKey(const Key('voice-ask-easy')));
              await tester.pumpAndSettle();
              final askButton = tester.getRect(find.byKey(const Key('voice-ask-easy')));
              final label = find.byKey(const Key('voice-ask-label'));
              expect(tester.getRect(label).center.dx, closeTo(askButton.center.dx, 1),
                  reason: 'Ask label centred on the Ask button');
              final paragraph = tester.renderObject<RenderParagraph>(
                  find.descendant(of: label, matching: find.byType(RichText)));
              expect(paragraph.didExceedMaxLines, isFalse, reason: 'Ask label not cut');
              for (final key in ['camera-read-text', 'camera-describe']) {
                final r = tester.getRect(find.byKey(Key(key)));
                expect(r.left, greaterThanOrEqualTo(controls.left - 0.5), reason: key);
                expect(r.right, lessThanOrEqualTo(controls.right + 0.5), reason: key);
              }
            }
          });
        }
      }
    }
  }

  testWidgets('small landscape phone at Extra large text in Easy mode still fits', (tester) async {
    for (final locale in const [Locale('en'), Locale('ar')]) {
      await _pump(tester, size: _smallLandscape, locale: locale, textSize: AppTextSize.extraLarge, easy: true);
      _noOverflow(tester, 'start ${locale.languageCode}');
      await startAssist(tester);
      _noOverflow(tester, 'session ${locale.languageCode}');
      final stop = find.byKey(const Key('camera-stop'));
      await tester.ensureVisible(stop);
      await tester.pumpAndSettle();
      expect(tester.getRect(stop).bottom, lessThanOrEqualTo(_smallLandscape.height + 0.5));
      await tester.tap(stop);
      await tester.pumpAndSettle();
    }
  });

  group('detection box labels stay inside the safe area (A2b)', () {
    const viewport = Size(844, 390);
    const label = Size(90, 22);
    const statusBar = EdgeInsets.only(top: 24, left: 32);

    test('a box touching the top gets its label inside the box, below the status bar', () {
      final rect = detectionLabelRect(const Rect.fromLTWH(10, 0, 200, 150), label, viewport, statusBar);
      expect(rect.top, 24);
      expect(rect.left, 32, reason: 'not under the cutout');
    });

    test('a box lower down keeps its label above it', () {
      final rect = detectionLabelRect(const Rect.fromLTWH(100, 120, 200, 150), label, viewport, statusBar);
      expect(rect.bottom, 120);
      expect(rect.left, 100);
    });

    test('labels never leave the screen at the right or bottom', () {
      final rect = detectionLabelRect(const Rect.fromLTWH(800, 380, 40, 10), label, viewport, statusBar);
      expect(rect.right, lessThanOrEqualTo(viewport.width));
      expect(rect.bottom, lessThanOrEqualTo(viewport.height));
    });
  });
}
