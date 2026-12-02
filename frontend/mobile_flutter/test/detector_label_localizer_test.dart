import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/localization/detector_label_localizer.dart';

void main() {
  test('Arabic detector map translates known labels and falls back to English', () {
    final labels = DetectorLabelLocalizer.fromMap({
      'chair': 'كرسي',
      'closed door': 'باب مغلق',
    });
    expect(labels.translate('chair', 'ar'), 'كرسي');
    expect(labels.translate('Chair', 'ar-LB'), 'كرسي');
    expect(labels.translate('unknown label', 'ar'), 'unknown label');
    expect(labels.translate('chair', 'en'), 'chair');
  });
}
