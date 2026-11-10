import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../widgets/placeholder_card.dart';
import '../widgets/screen_layout.dart';

/// Phase 1 placeholder. No history is stored or fetched in this build.
class HistoryScreen extends StatelessWidget {
  const HistoryScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return ScreenLayout(
      children: [
        ScreenHeading(l10n.historyTitle),
        const SizedBox(height: 20),
        PlaceholderCard(
          icon: Icons.history_toggle_off,
          title: l10n.historyPlaceholderTitle,
          body: l10n.historyPlaceholderBody,
        ),
      ],
    );
  }
}
