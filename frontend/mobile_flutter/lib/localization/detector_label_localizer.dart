import 'dart:convert';

import 'package:flutter/services.dart';

class DetectorLabelLocalizer {
  DetectorLabelLocalizer({AssetBundle? bundle}) : _bundle = bundle ?? rootBundle;

  DetectorLabelLocalizer.fromMap(Map<String, String> labels)
    : _bundle = rootBundle,
      _arabic = _normalise(labels);

  final AssetBundle _bundle;
  Map<String, String> _arabic = const {};

  Map<String, String> get arabicLabels => _arabic;

  Future<void> load() async {
    final raw = await _bundle.loadString('assets/labels_ar.json');
    final decoded = jsonDecode(raw);
    if (decoded is! Map<String, dynamic>) return;
    _arabic = _normalise(
      decoded.map((key, value) => MapEntry(key, value.toString())),
    );
  }

  String translate(String label, String languageCode) {
    final display = label.trim();
    if (!languageCode.toLowerCase().startsWith('ar')) return display;
    return _arabic[display.toLowerCase()] ?? display;
  }

  static Map<String, String> _normalise(Map<String, String> labels) =>
      Map.unmodifiable({
        for (final entry in labels.entries)
          entry.key.trim().toLowerCase(): entry.value.trim(),
      });
}
