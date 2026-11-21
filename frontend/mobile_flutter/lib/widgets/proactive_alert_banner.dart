import 'package:flutter/material.dart';

import '../api/session_data_client.dart';
import '../l10n/app_localizations.dart';

class ProactiveAlertBanner extends StatelessWidget {
  const ProactiveAlertBanner({super.key, required this.alert});

  final ProactiveAlert alert;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Semantics(
      liveRegion: true,
      label:
          '${AppLocalizations.of(context).automaticWarningTitle}: ${alert.message}',
      child: Container(
        key: const Key('automatic-warning-banner'),
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: colors.primaryContainer,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Row(
          children: [
            Icon(Icons.warning_amber_rounded, color: colors.primary),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    AppLocalizations.of(context).automaticWarningTitle,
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
