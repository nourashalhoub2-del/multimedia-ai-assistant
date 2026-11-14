import 'dart:math';

/// One queued text question when the network/API is temporarily unavailable (Task 62).
class PendingQuestion {
  PendingQuestion({
    required this.clientRequestId,
    required this.questionText,
    required this.language,
    required this.enqueuedAt,
  });

  final String clientRequestId;
  final String questionText;
  final String language;
  final DateTime enqueuedAt;
}

/// Bounded in-memory queue — not durable across app restarts.
class PendingQuestionQueue {
  PendingQuestionQueue({this.maxSize = 8});

  final int maxSize;
  final _items = <PendingQuestion>[];
  static final _random = Random.secure();

  bool get isEmpty => _items.isEmpty;
  int get length => _items.length;

  PendingQuestion enqueue({
    required String questionText,
    required String language,
  }) {
    if (_items.length >= maxSize) {
      _items.removeAt(0);
    }
    final item = PendingQuestion(
      clientRequestId: _newClientRequestId(),
      questionText: questionText.trim(),
      language: language.trim().toLowerCase(),
      enqueuedAt: DateTime.now().toUtc(),
    );
    _items.add(item);
    return item;
  }

  PendingQuestion? peek() => _items.isEmpty ? null : _items.first;

  void removeFirst() {
    if (_items.isNotEmpty) _items.removeAt(0);
  }

  void clear() => _items.clear();

  static String _newClientRequestId() {
    final bytes = List<int>.generate(16, (_) => _random.nextInt(256));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    String hex(int v) => v.toRadixString(16).padLeft(2, '0');
    final h = bytes.map(hex).join();
    return '${h.substring(0, 8)}-${h.substring(8, 12)}-${h.substring(12, 16)}-'
        '${h.substring(16, 20)}-${h.substring(20, 32)}';
  }
}