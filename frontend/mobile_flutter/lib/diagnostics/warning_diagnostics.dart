import 'package:flutter/foundation.dart';

/// Status only: never log credentials, session ids, labels, OCR or image data.
void warningDiagnostic(String status) {
  if (kDebugMode) debugPrint('ViewSenseWarning $status');
}
