import '../api/session_data_client.dart';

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
  if (alert.type == 'wall') return arabic ? 'حائط قريب أمامك' : 'Wall close ahead.';
  if (alert.type == 'camera_blocked') return arabic ? 'شيء قريب جداً من الكاميرا.' : 'Something very close to the camera.';
  if (alert.type == 'sign' && alert.value != null) return arabic ? 'نص: ${alert.value}' : 'Text: ${alert.value}';
  return alert.spokenMessage ?? alert.message;
}
