import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api/viewer_grant_client.dart';
import '../l10n/app_localizations.dart';
import '../theme/app_colors.dart';
import 'viewer_grant_qr.dart';

/// Shows the Session ID and viewer credential the dashboard needs.
///
/// The credential lives only in this dialog's widget tree and the clipboard
/// (when the owner copies it); it is never logged.
Future<void> showViewerGrantDialog(BuildContext context, ViewerGrant grant) {
  return showDialog<void>(
    context: context,
    builder: (_) => ViewerGrantDialog(grant: grant),
  );
}

class ViewerGrantDialog extends StatelessWidget {
  const ViewerGrantDialog({super.key, required this.grant});

  final ViewerGrant grant;

  String _formatExpiry(BuildContext context) {
    final material = MaterialLocalizations.of(context);
    final local = grant.expiresAt.toLocal();
    final date = material.formatMediumDate(local);
    final time = material.formatTimeOfDay(
      TimeOfDay.fromDateTime(local),
      alwaysUse24HourFormat: MediaQuery.alwaysUse24HourFormatOf(context),
    );
    return '$date, $time';
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    return AlertDialog(
      key: const Key('viewer-grant-dialog'),
      title: Semantics(header: true, child: Text(l10n.shareDialogTitle)),
      scrollable: true,
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          MergeSemantics(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const ExcludeSemantics(
                  child: Icon(
                    Icons.warning_amber_rounded,
                    color: AppColors.accentText,
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    l10n.shareDialogWarning,
                    key: const Key('viewer-grant-warning'),
                    style: theme.textTheme.bodyMedium,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          Center(
            child: ViewerGrantQr(
              sessionId: grant.sessionId,
              viewerCredential: grant.viewerCredential,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            l10n.shareScanQr,
            textAlign: TextAlign.center,
            style: theme.textTheme.bodyMedium,
          ),
          const SizedBox(height: 16),
          _CopyableValue(
            valueKey: const Key('viewer-grant-session-id'),
            copyKey: const Key('viewer-grant-copy-session-id'),
            label: l10n.shareSessionIdLabel,
            value: grant.sessionId,
            copySemanticLabel: l10n.shareCopySessionId,
          ),
          const SizedBox(height: 12),
          _CopyableValue(
            valueKey: const Key('viewer-grant-credential'),
            copyKey: const Key('viewer-grant-copy-credential'),
            label: l10n.shareCredentialLabel,
            value: grant.viewerCredential,
            copySemanticLabel: l10n.shareCopyCredential,
          ),
          const SizedBox(height: 12),
          Text(
            l10n.shareExpiresAt(_formatExpiry(context)),
            key: const Key('viewer-grant-expiry'),
            style: theme.textTheme.bodyMedium,
          ),
        ],
      ),
      actions: [
        TextButton(
          key: const Key('viewer-grant-close'),
          style: TextButton.styleFrom(minimumSize: const Size(64, 48)),
          onPressed: () => Navigator.of(context).pop(),
          child: Text(l10n.shareClose),
        ),
      ],
    );
  }
}

class _CopyableValue extends StatefulWidget {
  const _CopyableValue({
    required this.valueKey,
    required this.copyKey,
    required this.label,
    required this.value,
    required this.copySemanticLabel,
  });

  final Key valueKey;
  final Key copyKey;
  final String label;
  final String value;
  final String copySemanticLabel;

  @override
  State<_CopyableValue> createState() => _CopyableValueState();
}

class _CopyableValueState extends State<_CopyableValue> {
  bool _copied = false;

  Future<void> _copy() async {
    await Clipboard.setData(ClipboardData(text: widget.value));
    if (!mounted) return;
    setState(() => _copied = true);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(widget.label, style: theme.textTheme.labelLarge),
        const SizedBox(height: 4),
        Semantics(
          label: widget.label,
          child: SelectableText(
            widget.value,
            key: widget.valueKey,
            style: theme.textTheme.bodyMedium?.copyWith(
              fontFamily: 'monospace',
            ),
          ),
        ),
        const SizedBox(height: 4),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: Semantics(
            button: true,
            label: widget.copySemanticLabel,
            // Announced by screen readers when the label changes to "Copied".
            liveRegion: true,
            excludeSemantics: true,
            onTap: _copy,
            value: _copied ? l10n.shareCopied : null,
            child: OutlinedButton.icon(
              key: widget.copyKey,
              style: OutlinedButton.styleFrom(minimumSize: const Size(48, 48)),
              onPressed: _copy,
              icon: Icon(_copied ? Icons.check : Icons.copy),
              label: Text(_copied ? l10n.shareCopied : l10n.shareCopy),
            ),
          ),
        ),
      ],
    );
  }
}
