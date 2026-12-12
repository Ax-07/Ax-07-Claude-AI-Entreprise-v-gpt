using Microsoft.Web.WebView2.Core;

namespace CommandHQ.DesktopProbe;

internal static class WebViewFailure
{
    // Microsoft documente la recréation automatique des processus GPU et
    // utilitaires. Pour les autres types, conserver le refus conservateur :
    // aucune relance de navigation, aucune répétition d'écriture métier.
    internal static bool IsRecoverable(CoreWebView2ProcessFailedKind kind, CoreWebView2ProcessFailedReason reason)
        => reason != CoreWebView2ProcessFailedReason.ProfileDeleted
           && reason != CoreWebView2ProcessFailedReason.Unresponsive
           && kind is CoreWebView2ProcessFailedKind.GpuProcessExited
                   or CoreWebView2ProcessFailedKind.UtilityProcessExited;

    internal static void SelfTest()
    {
        foreach (var kind in Enum.GetValues<CoreWebView2ProcessFailedKind>())
        foreach (var reason in Enum.GetValues<CoreWebView2ProcessFailedReason>())
        {
            bool expected = (kind == CoreWebView2ProcessFailedKind.GpuProcessExited ||
                             kind == CoreWebView2ProcessFailedKind.UtilityProcessExited)
                            && reason != CoreWebView2ProcessFailedReason.ProfileDeleted
                            && reason != CoreWebView2ProcessFailedReason.Unresponsive;
            if (IsRecoverable(kind, reason) != expected)
                throw new InvalidOperationException("Politique d'incident WebView2 divergente");
        }
        if (IsRecoverable((CoreWebView2ProcessFailedKind)999, CoreWebView2ProcessFailedReason.Unexpected))
            throw new InvalidOperationException("Type inconnu accepté");
    }
}
