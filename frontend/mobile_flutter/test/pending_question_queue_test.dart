import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/pending_question_queue.dart';

void main() {
  test('bounded queue drops oldest', () {
    final q = PendingQuestionQueue(maxSize: 2);
    q.enqueue(questionText: 'a', language: 'en');
    q.enqueue(questionText: 'b', language: 'en');
    q.enqueue(questionText: 'c', language: 'en');
    expect(q.length, 2);
    expect(q.peek()?.questionText, 'b');
  });
}