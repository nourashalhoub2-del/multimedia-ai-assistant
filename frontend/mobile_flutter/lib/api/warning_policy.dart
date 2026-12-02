import 'session_data_client.dart';

/// Alert types that may be a red warning (banner, sound, vibration).
///
/// User policy (round 2): only the camera almost touching something, a wall
/// close ahead, and a closed (or unknown-state) door close ahead. Everything
/// else (chair, couch, TV, person, open door, signs, new objects) is spoken
/// information at most. The backend applies the same rule
/// (ALERT_WARNING_CLASSES); this guard also covers an older backend.
const Set<String> kWarningAlertTypes = {'wall', 'closed_door', 'camera_blocked'};

bool isRedWarning(ProactiveAlert alert) {
  if (alert.value == 'test_warning') return true;
  if (alert.severity != 'warning') return false;
  if (!kWarningAlertTypes.contains(alert.type)) return false;
  return !(alert.type == 'closed_door' && alert.value == 'open door');
}
