import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/screens/history_screen.dart';
import 'package:viewsense_flutter/session/active_owner_session.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

class _FakeSessionDataClient extends SessionDataClient {
  _FakeSessionDataClient(this._frames, this._history);

  final List<FramePreview> _frames;
  final List<HistoryEntry> _history;

  @override
  Future<List<FramePreview>> listFrames(
    OwnerSession session, {
    int limit = 20,
    String? cursor,
  }) async => _frames;

  @override
  Future<List<HistoryEntry>> listHistory(
    OwnerSession session, {
    int limit = 20,
    String? cursor,
  }) async => _history;
}

Widget _wrap(Widget child, {OwnerSession? session}) {
  final listenable = ValueNotifier<OwnerSession?>(session);
  return MaterialApp(
    localizationsDelegates: AppLocalizations.localizationsDelegates,
    supportedLocales: AppLocalizations.supportedLocales,
    home: ActiveOwnerSessionScope(
      sessionListenable: listenable,
      child: Scaffold(body: child),
    ),
  );
}

void main() {
  testWidgets('History shows parsed API data when owner session active', (
    tester,
  ) async {
    final owner = OwnerSession(
      sessionId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      accessToken: 'vs_owner_token_abcdefghijklmnopqrst',
      expiresAt: DateTime.utc(2026, 12, 1),
      consent: const SessionConsent(
        camera: true,
        microphone: false,
        liveStream: false,
      ),
    );
    final client = _FakeSessionDataClient(
      [
        FramePreview(
          frameId: 'f1',
          capturedAt: DateTime.utc(2026, 11, 1),
          ocrPreview: const ['EXIT'],
          detectionPreview: const ['door'],
          qualityScore: 0.8,
        ),
      ],
      [
        HistoryEntry(
          answerId: 'a1',
          sessionId: owner.sessionId,
          questionText: 'What sign?',
          answerText: 'EXIT',
          language: 'en',
          createdAt: DateTime.utc(2026, 11, 1),
          uncertaintyLevel: 'low',
        ),
      ],
    );

    await tester.pumpWidget(
      _wrap(HistoryScreen(dataClient: client), session: owner),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Refresh from backend'));
    await tester.pumpAndSettle();

    expect(find.text('EXIT'), findsWidgets);
    expect(find.text('What sign?'), findsOneWidget);
  });

  testWidgets('History placeholder without active owner session', (
    tester,
  ) async {
    await tester.pumpWidget(_wrap(const HistoryScreen()));
    await tester.pumpAndSettle();
    expect(find.textContaining('Assist'), findsOneWidget);
  });

  testWidgets('History shows error when API returns unauthorized', (
    tester,
  ) async {
    final owner = OwnerSession(
      sessionId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      accessToken: 'vs_owner_token_abcdefghijklmnopqrst',
      expiresAt: DateTime.utc(2026, 12, 1),
      consent: const SessionConsent(
        camera: true,
        microphone: false,
        liveStream: false,
      ),
    );
    final client = _FailingSessionDataClient();
    await tester.pumpWidget(
      _wrap(HistoryScreen(dataClient: client), session: owner),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Refresh from backend'));
    await tester.pumpAndSettle();
    expect(find.textContaining('rejected'), findsOneWidget);
  });
}

class _FailingSessionDataClient extends SessionDataClient {
  @override
  Future<List<FramePreview>> listFrames(
    OwnerSession session, {
    int limit = 20,
    String? cursor,
  }) async {
    throw const SessionDataException(SessionDataFailure.unauthorized);
  }

  @override
  Future<List<HistoryEntry>> listHistory(
    OwnerSession session, {
    int limit = 20,
    String? cursor,
  }) async {
    throw const SessionDataException(SessionDataFailure.unauthorized);
  }
}
