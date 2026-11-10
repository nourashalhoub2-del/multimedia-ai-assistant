import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../navigation/app_shell.dart';
import '../theme/app_colors.dart';
import '../widgets/placeholder_card.dart';
import '../widgets/screen_layout.dart';
import '../widgets/viewsense_logo_mark.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key, required this.onNavigate});

  final ValueChanged<AppTab> onNavigate;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final media = MediaQuery.of(context);
    // Stack the header on narrow screens or with large text, like the Expo app.
    final stackHeader =
        media.textScaler.scale(1) >= 1.3 || media.size.width < 360;

    final brand = Semantics(
      header: true,
      label: l10n.appHeaderSemantics,
      excludeSemantics: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            l10n.appName,
            style: theme.textTheme.headlineMedium?.copyWith(
              fontSize: 30,
              letterSpacing: -0.6,
            ),
          ),
          Text(
            l10n.appSubtitle,
            style: theme.textTheme.bodyLarge?.copyWith(
              color: AppColors.textMuted,
            ),
          ),
        ],
      ),
    );

    return ScreenLayout(
      children: [
        if (stackHeader)
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const ViewSenseLogoMark(),
              const SizedBox(height: 8),
              brand,
            ],
          )
        else
          Row(
            children: [
              const ViewSenseLogoMark(),
              const SizedBox(width: 16),
              Expanded(child: brand),
            ],
          ),
        const SizedBox(height: 20),
        Text(l10n.homeIntro, style: theme.textTheme.bodyLarge),
        const SizedBox(height: 20),
        PlaceholderCard(
          icon: Icons.record_voice_over_outlined,
          title: l10n.homeAssistantTitle,
          body: l10n.homeAssistantBody,
        ),
        const SizedBox(height: 28),
        Semantics(
          header: true,
          child: Text(l10n.homeExploreTitle, style: theme.textTheme.titleLarge),
        ),
        const SizedBox(height: 12),
        _QuickAction(
          key: const Key('home-open-camera'),
          icon: Icons.photo_camera_outlined,
          label: l10n.homeOpenCamera,
          hint: l10n.homeOpenCameraHint,
          onPressed: () => onNavigate(AppTab.camera),
        ),
        const SizedBox(height: 12),
        _QuickAction(
          key: const Key('home-open-history'),
          icon: Icons.history_outlined,
          label: l10n.homeOpenHistory,
          hint: l10n.homeOpenHistoryHint,
          onPressed: () => onNavigate(AppTab.history),
        ),
        const SizedBox(height: 12),
        _QuickAction(
          key: const Key('home-open-settings'),
          icon: Icons.settings_outlined,
          label: l10n.homeOpenSettings,
          hint: l10n.homeOpenSettingsHint,
          onPressed: () => onNavigate(AppTab.settings),
        ),
      ],
    );
  }
}

class _QuickAction extends StatelessWidget {
  const _QuickAction({
    super.key,
    required this.icon,
    required this.label,
    required this.hint,
    required this.onPressed,
  });

  final IconData icon;
  final String label;
  final String hint;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      hint: hint,
      child: FilledButton(
        onPressed: onPressed,
        style: FilledButton.styleFrom(
          alignment: AlignmentDirectional.centerStart,
          padding: const EdgeInsetsDirectional.symmetric(
            horizontal: 20,
            vertical: 14,
          ),
        ),
        child: Row(
          children: [
            Icon(icon, color: AppColors.accent),
            const SizedBox(width: 12),
            Expanded(child: Text(label)),
            // Icons.arrow_forward mirrors automatically in RTL.
            const Icon(Icons.arrow_forward),
          ],
        ),
      ),
    );
  }
}
