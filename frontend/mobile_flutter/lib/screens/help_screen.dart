import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../widgets/app_logo.dart';
import '../widgets/screen_layout.dart';

class HelpScreen extends StatelessWidget {
  const HelpScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final steps = [
      l10n.helpStepConnect,
      l10n.helpStepCamera,
      l10n.helpStepVoice,
      l10n.helpStepRead,
      l10n.helpStepDescribe,
      l10n.helpStepWarnings,
      l10n.helpStepLanguage,
      l10n.helpStepHistory,
      l10n.helpStepShare,
    ];
    return Scaffold(
      appBar: AppBar(title: Text(l10n.helpButton)),
      body: ScreenLayout(
        children: [
          const Align(
            // Aligns with the heading's start edge (right in Arabic); the
            // logo image itself is not mirrored.
            alignment: AlignmentDirectional.centerStart,
            child: AppLogo(key: Key('help-logo'), width: 72),
          ),
          const SizedBox(height: 12),
          ScreenHeading(l10n.helpTitle),
          const SizedBox(height: 20),
          // Easy mode in four plain sentences, first, before the full steps.
          Card(
            key: const Key('help-easy-mode'),
            child: Padding(
              padding: const EdgeInsetsDirectional.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Semantics(
                    header: true,
                    child: Text(l10n.helpEasyTitle, style: Theme.of(context).textTheme.titleLarge),
                  ),
                  const SizedBox(height: 8),
                  Text(l10n.helpEasyText, style: Theme.of(context).textTheme.bodyLarge),
                ],
              ),
            ),
          ),
          const SizedBox(height: 20),
          for (var index = 0; index < steps.length; index++)
            Semantics(
              label: l10n.helpStepSemantics(index + 1, steps[index]),
              child: ExcludeSemantics(
                child: Padding(
                  padding: const EdgeInsets.only(bottom: 16),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      CircleAvatar(radius: 18, child: Text('${index + 1}')),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Text(
                          steps[index],
                          style: Theme.of(context).textTheme.bodyLarge,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
