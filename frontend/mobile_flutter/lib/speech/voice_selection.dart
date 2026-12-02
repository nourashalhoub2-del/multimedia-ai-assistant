/// Picks the most natural on-device TTS voice (round 2, A7). Pure Dart.
///
/// Android voice maps look like {name: en-us-x-tpf-network, locale: en-US,
/// quality: 400, network_required: 1}. Higher score = more natural:
/// Google / network / neural / WaveNet / high quality first; "local",
/// "compact" and low quality last. Only voices of the asked language count.
class TtsVoiceOption {
  const TtsVoiceOption({required this.name, required this.locale, required this.score, this.networkRequired = false});

  final String name;
  final String locale;
  final int score;
  final bool networkRequired;

  Map<String, String> get asMap => {'name': name, 'locale': locale};

  /// Short, readable label for Settings ("en-US · tpf · online, high quality").
  String get label {
    final tags = <String>[
      if (name.contains('network') || name.contains('online')) 'online',
      if (score >= 6) 'high quality',
      if (name.contains('local')) 'on device',
    ];
    final parts = name.split(RegExp('[-_#]'));
    final id = parts.length >= 4 ? parts[3] : name;
    return [locale, id, if (tags.isNotEmpty) tags.join(', ')].join(' · ');
  }
}

String _languageOf(String locale) => locale.toLowerCase().split(RegExp('[-_]')).first;

int voiceScore(Map<Object?, Object?> voice) {
  final name = '${voice['name'] ?? ''}'.toLowerCase();
  final locale = '${voice['locale'] ?? ''}'.toLowerCase().replaceAll('_', '-');
  var score = 0;
  if (name.contains('network') || name.contains('online')) score += 3;
  if (name.contains('neural') || name.contains('wavenet') || name.contains('studio')) score += 3;
  if (name.contains('google') || name.contains('-x-')) score += 1; // Google engine voice ids
  final quality = int.tryParse('${voice['quality'] ?? ''}');
  if (quality != null) {
    if (quality >= 500) {
      score += 3;
    } else if (quality >= 400) {
      score += 2;
    } else if (quality < 300) {
      score -= 2;
    }
  }
  if (name.contains('local')) score -= 1;
  if (name.contains('compact') || name.contains('low')) score -= 2;
  if (locale == 'en-us' || locale == 'en-gb') score += 1;
  if (name.contains('legacy') || name.contains('notinstalled')) score -= 5;
  return score;
}

/// Voices of [languageCode] ('en' or 'ar'), most natural first.
List<TtsVoiceOption> rankVoices(Object? voices, String languageCode) {
  if (voices is! List) return const [];
  final wanted = _languageOf(languageCode);
  final seen = <String>{};
  final options = <TtsVoiceOption>[];
  for (final voice in voices) {
    if (voice is! Map) continue;
    final name = voice['name'];
    final locale = voice['locale'];
    if (name is! String || locale is! String) continue;
    if (_languageOf(locale) != wanted || !seen.add(name)) continue;
    options.add(TtsVoiceOption(name: name, locale: locale.replaceAll('_', '-'), score: voiceScore(voice),
        networkRequired: voice['network_required'] == true || '${voice['network_required']}' == '1' ||
            '${voice['network_required']}'.toLowerCase() == 'true' ||
            name.toLowerCase().contains('network') || name.toLowerCase().contains('online')));
  }
  options.sort((a, b) {
    final byScore = b.score.compareTo(a.score);
    return byScore != 0 ? byScore : a.name.compareTo(b.name);
  });
  return options;
}

/// Automatic speech starts locally when possible; explicit selections still win.
TtsVoiceOption automaticVoice(List<TtsVoiceOption> ranked) =>
    ranked.firstWhere((voice) => !voice.networkRequired, orElse: () => ranked.first);

/// Splits an answer into sentences, so TTS pauses briefly between them
/// instead of reading one long run-on. Keeps the punctuation.
List<String> speechSentences(String text) {
  final parts = RegExp(r'[^.!?؟\n]+[.!?؟]*').allMatches(text)
      .map((m) => m.group(0)!.trim())
      .where((s) => s.isNotEmpty)
      .toList();
  return parts.isEmpty ? [text.trim()] : parts;
}

/// Sample sentence for the "Test voice" button.
String voiceSample(String languageCode) => _languageOf(languageCode) == 'ar'
    ? 'مرحباً. هكذا سأقرأ لك الإجابات.'
    : 'Hello. This is how I will read your answers.';

/// Preserve sentence context for prosody while bounding each engine request.
List<String> speechChunks(String text, {int maxCharacters = 350}) {
  final chunks = <String>[];
  var current = '';
  for (final word in text.trim().split(RegExp(r'\s+'))) {
    if (word.isEmpty) continue;
    if (current.isNotEmpty && current.length + 1 + word.length > maxCharacters) {
      chunks.add(current);
      current = '';
    }
    current = current.isEmpty ? word : '$current $word';
  }
  if (current.isNotEmpty) chunks.add(current);
  return chunks;
}
