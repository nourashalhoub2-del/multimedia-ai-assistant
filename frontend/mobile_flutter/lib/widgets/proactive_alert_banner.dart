import 'package:flutter/material.dart';

import '../api/session_data_client.dart';
import '../api/warning_policy.dart';
import '../l10n/app_localizations.dart';
import '../localization/alert_message_localizer.dart';

class ProactiveAlertBanner extends StatelessWidget {
  const ProactiveAlertBanner({super.key, required this.alert});

  final ProactiveAlert alert;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final l10n = AppLocalizations.of(context);
    // Only allow-listed hazards are red (see warning_policy.dart).
    final information = !isRedWarning(alert);
    final title = information ? l10n.automaticInformationTitle : l10n.automaticWarningTitle;
    final message = localizedAlertMessage(alert, Localizations.localeOf(context).languageCode);
    const warningRed = Color(0xFFB71C1C);
    final foreground = information ? colors.onSurface : Colors.white;
    return Semantics(
      liveRegion: true,
      label:
          '$title: $message',
      child: Container(
        key: const Key('automatic-warning-banner'),
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: information ? colors.surfaceContainerHighest : warningRed,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Row(
          children: [
            Icon(information ? Icons.info_outline : Icons.warning_amber_rounded, color: foreground, size: 32),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: Theme.of(context).textTheme.titleLarge?.copyWith(color: foreground, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 4),
                  Text(message, style: Theme.of(context).textTheme.titleMedium?.copyWith(color: foreground)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
