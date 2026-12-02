import '../api/live_detections.dart';
import '../api/session_data_client.dart';
import '../l10n/app_localizations.dart';
import 'owner_session.dart';

/// "Describe" in one answer, built only from existing owner-only endpoints:
///
/// * `POST /questions` with a scene question (grounded answer service:
///   objects with positions from the newest frame),
/// * `GET /sessions/{id}/observations?current=true` (already available OCR),
/// * `GET /sessions/{id}/appearance` (main colours of the newest frame).
///
/// The "photo" is the newest frame the backend already received from the
/// live stream. Nothing new is captured, uploaded or stored by the app.
class SceneDescriber {
  SceneDescriber({
    required this.ask,
    required this.readText,
    required this.appearance,
    this.enrichmentTimeout = const Duration(milliseconds: 500),
    this.answerTimeout = const Duration(seconds: 6),
  });

  SceneDescriber.fromClient(SessionDataClient client)
    : ask = ((session, question, language) => client
          .askQuestion(session, questionText: question, language: language)
          .then((answer) => answer.evidenceCount > 0 ? answer.answerText : '')),
      readText = ((session) =>
          client.latestObservation(session).then((observation) => observation != null &&
              freshOverlayObservation(observation, DateTime.now()) ? observation.ocrLines : const [])),
      appearance = client.latestAppearance,
      enrichmentTimeout = const Duration(milliseconds: 500),
      answerTimeout = const Duration(seconds: 6);

  final Future<String> Function(
    OwnerSession session,
    String question,
    String language,
  )
  ask;
  final Future<List<LiveOcrLine>> Function(OwnerSession session) readText;
  final Future<SceneAppearance> Function(OwnerSession session) appearance;
  final Duration enrichmentTimeout;
  final Duration answerTimeout;

  /// Returns the spoken/displayed description, or `null` when no part of the
  /// pipeline produced anything (the caller then shows "try again").
  Future<String?> describe(
    OwnerSession session, {
    required AppLocalizations l10n,
    required String language,
    LiveObservation? observation,
    LiveObservation? Function()? observationNow,
    String Function(String label)? labelText,
    List<LiveOcrLine> recentOcrLines = const [],
  }) async {
    Future<T?> optional<T>(Future<T> future, Duration timeout) async {
      try {
        return await future.timeout(timeout);
      } on Object {
        return null;
      }
    }

    final results = await Future.wait<Object?>([
      optional(ask(session, l10n.describeQuestion, language), answerTimeout),
      optional(readText(session), enrichmentTimeout),
      optional(appearance(session), enrichmentTimeout),
    ]);
    var scene = results[0] as String?;
    final current = observationNow?.call() ?? observation;
    if ((scene == null || scene.trim().isEmpty) && current != null &&
        freshOverlayObservation(current, DateTime.now()) && current.detections.isNotEmpty) {
      final labels = current.detections.map((d) {
        // Detector wording alone does not establish whether a door is open.
        final label = const {'closed door', 'open door'}.contains(d.label.trim().toLowerCase()) ? 'door' : d.label;
        return labelText?.call(label) ?? label;
      }).toSet();
      scene = l10n.cameraAnnounceObjectsMessage(labels.join(language == 'ar' ? '، ' : ', '));
    }
    // The newest live frame often has no OCR yet (OCR is slower than boxes):
    // then use the last finished OCR result the caller still holds as current.
    final liveOcr = results[1] as List<LiveOcrLine>? ?? const [];
    return composeSceneDescription(
      l10n,
      sceneAnswer: scene,
      ocrLines: liveOcr.isNotEmpty ? liveOcr : recentOcrLines,
      appearance: results[2] as SceneAppearance?,
    );
  }
}

/// Joins the grounded scene answer, readable text and main colours.
String? composeSceneDescription(
  AppLocalizations l10n, {
  String? sceneAnswer,
  List<LiveOcrLine> ocrLines = const [],
  SceneAppearance? appearance,
}) {
  final parts = <String>[];
  final answer = sceneAnswer?.trim() ?? '';
  if (answer.isNotEmpty) parts.add(_sentence(answer));

  final text = ocrLines
      .where((line) => line.text.trim().length >= 2 && line.confidence >= 0.5)
      .map((line) => line.text.trim())
      .take(6)
      .join(' ');
  if (text.isNotEmpty && !answer.contains(text)) {
    parts.add(_sentence(l10n.cameraAnnounceTextMessage(text)));
  }

  if (appearance != null) {
    final primary = localizedColourName(l10n, appearance.primaryColour);
    final secondary = appearance.secondaryColour;
    parts.add(
      secondary == null || secondary == appearance.primaryColour
          ? l10n.describeOneColour(primary)
          : l10n.describeTwoColours(
              primary,
              localizedColourName(l10n, secondary),
            ),
    );
  }
  return parts.isEmpty ? null : parts.join(' ');
}

String _sentence(String text) =>
    RegExp(r'[.!?۔。؟]$').hasMatch(text) ? text : '$text.';

/// Colour names from the backend palette (English) in the UI language.
String localizedColourName(AppLocalizations l10n, String colour) =>
    switch (colour.trim().toLowerCase()) {
      'black' => l10n.colourBlack,
      'white' => l10n.colourWhite,
      'grey' || 'gray' => l10n.colourGrey,
      'brown' => l10n.colourBrown,
      'pink' => l10n.colourPink,
      'red' => l10n.colourRed,
      'orange' => l10n.colourOrange,
      'yellow' => l10n.colourYellow,
      'green' => l10n.colourGreen,
      'blue' => l10n.colourBlue,
      'purple' => l10n.colourPurple,
      final other => other,
    };
