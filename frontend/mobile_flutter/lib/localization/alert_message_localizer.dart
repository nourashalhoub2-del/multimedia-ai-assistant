import '../api/session_data_client.dart';

/// Arabic names for the canonical sign keywords the backend reports, so no
/// English word is left inside an Arabic sentence ("لافتة: مخرج").
const Map<String, String> kArabicSignKeywords = {
  'EXIT': 'مخرج',
  'STOP': 'قف',
  'DANGER': 'خطر',
  'CAUTION': 'انتبه',
  'WARNING': 'تحذير',
  'PUSH': 'ادفع',
  'PULL': 'اسحب',
  'NO ENTRY': 'ممنوع الدخول',
  'TOILET': 'دورة مياه',
  'WC': 'دورة مياه',
  'ELEVATOR': 'مصعد',
  'STAIRS': 'درج',
};

String localizedAlertMessage(ProactiveAlert alert, String languageCode) {
  final arabic = languageCode.toLowerCase().startsWith('ar');
  if (alert.type == 'closed_door') {
    final oldUncertain = alert.uncertain || RegExp(r'^(maybe|possibly)', caseSensitive: false)
      .hasMatch(alert.spokenMessage ?? alert.message);
    final state = oldUncertain ? 'door' : alert.value;
    if (state == 'closed door') return arabic ? 'باب مغلق أمامك.' : 'Closed door ahead.';
    if (state == 'open door') return arabic ? 'باب مفتوح أمامك.' : 'Open door ahead.';
    return arabic ? 'باب أمامك.' : 'Door ahead.';
  }
  if (alert.type == 'wall') return arabic ? 'حائط قريب أمامك.' : 'Wall close ahead.';
  if (alert.type == 'camera_blocked') return arabic ? 'شيء قريب جداً من الكاميرا.' : 'Something very close to the camera.';
  if (alert.type == 'sign' && alert.value != null) {
    if (!arabic) return 'Text: ${alert.value}';
    final keyword = kArabicSignKeywords[alert.value!.trim().toUpperCase()] ?? alert.value!;
    return 'لافتة: $keyword';
  }
  return alert.spokenMessage ?? alert.message;
}
