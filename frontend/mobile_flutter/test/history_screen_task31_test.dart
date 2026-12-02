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

  @override
  Future<ProactiveAlertBatch> listProactiveAlerts(
    OwnerSession session, {
    int afterSequence = 0,
  }) async => ProactiveAlertBatch(
    alerts: [
      ProactiveAlert(
        sequence: 1,
        type: 'closed_door',
        message: 'Possible closed door detected.',
        timestamp: DateTime.utc(2026, 11, 1, 10, 30),
        announce: true,
      ),
    ],
    nextSequence: 1,
    enabled: true,
  );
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

    expect(find.text('Question: What sign?'), findsOneWidget);
    expect(find.textContaining('Answer: EXIT'), findsOneWidget);
    expect(find.text('Possible closed door detected.'), findsOneWidget);
  });

  testWidgets('History placeholder without active owner session', (
    tester,
  ) async {
    await tester.pumpWidget(_wrap(const HistoryScreen()));
    await tester.pumpAndSettle();
    expect(find.text('No activity yet'), findsOneWidget);
    expect(find.byKey(const Key('history-open-assist')), findsOneWidget);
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
