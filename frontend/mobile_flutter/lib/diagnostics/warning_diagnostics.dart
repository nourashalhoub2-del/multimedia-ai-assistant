import 'package:flutter/foundation.dart';

/// Callers supply only counts, event types, flags and fixed reason codes.
/// Never pass messages, OCR, credentials, URLs or session identifiers here.
void warningDiagnostic(String status) => debugPrint('[warnings] $status');
