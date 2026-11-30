import 'package:flutter/material.dart';

import '../api/session_data_client.dart';
import '../l10n/app_localizations.dart';

class ProactiveAlertBanner extends StatelessWidget {
  const ProactiveAlertBanner({super.key, required this.alert});

  final ProactiveAlert alert;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final l10n = AppLocalizations.of(context);
    final information = alert.severity == 'information';
    final title = information ? l10n.automaticInformationTitle : l10n.automaticWarningTitle;
    return Semantics(
      liveRegion: true,
      label:
          '$title: ${alert.message}',
      child: Container(
        key: const Key('automatic-warning-banner'),
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: colors.primaryContainer,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Row(
          children: [
            Icon(information ? Icons.info_outline : Icons.warning_amber_rounded, color: colors.primary),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: 4),
                  Text(alert.message),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
