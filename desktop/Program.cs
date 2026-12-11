using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace CommandHQ.DesktopProbe;

internal static class Program
{
    [STAThread]
    static int Main(string[] args)
    {
        if (args.SequenceEqual(new[] { "--self-test" }))
        {
            LocalContract.SelfTest();
            return 0;
        }
        if (args.Length != 0) return 2;
        ApplicationConfiguration.Initialize();
        try { Application.Run(new Desktop()); return 0; }
        catch (Exception)
        {
            MessageBox.Show("Hôte WebView2 indisponible. Vérifie le runtime Microsoft Edge WebView2 et le SDK .NET.",
                "Command HQ", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}

internal sealed class Desktop : Form
{
    private readonly TextBox link = new() { UseSystemPasswordChar = true, MaxLength = 256, Width = 430 };
    private readonly Button connect = new() { Text = "Connecter", AutoSize = true, Enabled = false };
    private readonly Button home = new() { Text = "Accueil React", AutoSize = true, Enabled = false };
    private readonly Button studio = new() { Text = "Studio", AutoSize = true, Enabled = false };
    private readonly Button reload = new() { Text = "Actualiser", AutoSize = true, Enabled = false };
    private readonly Label status = new() { AutoSize = true, Text = "Initialisation du moteur WebView2…" };
    private readonly WebView2 web = new() { Dock = DockStyle.Fill };
    private readonly CancellationTokenSource lifetime = new();
    private readonly string profile = Path.Combine(Path.GetTempPath(), "CommandHQ-WebView2-" + Guid.NewGuid().ToString("N"));
    private int port;
    private bool ready;
    private bool connecting;

    internal Desktop()
    {
        Text = "Command HQ Desktop — Qualification WebView2 08F.1.2";
        Width = 1440;
        Height = 880;
        MinimumSize = new Size(900, 600);
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, RowCount = 3, ColumnCount = 1 };
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        var bar = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, Padding = new Padding(6) };
        bar.Controls.AddRange(new Control[] { new Label { Text = "Lien propriétaire local", AutoSize = true, Margin = new Padding(3, 8, 3, 3) },
            link, connect, home, studio, reload });
        layout.Controls.Add(bar, 0, 0);
        layout.Controls.Add(status, 0, 1);
        layout.Controls.Add(web, 0, 2);
        Controls.Add(layout);
        Shown += async (_, _) => await InitializeWeb();
        connect.Click += async (_, _) => await Connect();
        home.Click += (_, _) => Navigate("");
        studio.Click += (_, _) => Navigate("#/studio");
        reload.Click += (_, _) => { if (port != 0) web.Reload(); };
        link.KeyDown += (_, e) => { if (e.KeyCode == Keys.Enter && connect.Enabled) connect.PerformClick(); };
        FormClosing += (_, _) => lifetime.Cancel();
        FormClosed += (_, _) =>
        {
            web.Dispose();
            lifetime.Dispose();
            // Le processus du runtime peut encore tenir des fichiers ouverts.
            // Le profil InPrivate n'est pas réutilisé ; nettoyage au mieux.
            try { Directory.Delete(profile, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        };
    }

    private async Task InitializeWeb()
    {
        try
        {
            string version = CoreWebView2Environment.GetAvailableBrowserVersionString();
            web.CreationProperties = new CoreWebView2CreationProperties
            {
                UserDataFolder = profile,
                IsInPrivateModeEnabled = true
            };
            await web.EnsureCoreWebView2Async();
            if (IsDisposed || lifetime.IsCancellationRequested) return;
            var core = web.CoreWebView2;
            if (!core.Profile.IsInPrivateModeEnabled) throw new InvalidOperationException();
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.NavigationStarting += (_, e) => e.Cancel = !LocalContract.Allowed(e.Uri, port);
            core.FrameNavigationStarting += (_, e) => e.Cancel = !LocalContract.Allowed(e.Uri, port);
            core.NewWindowRequested += (_, e) => e.Handled = true;
            core.DownloadStarting += (_, e) => { e.Cancel = true; e.Handled = true; };
            core.PermissionRequested += (_, e) => { e.State = CoreWebView2PermissionState.Deny; e.SavesInProfile = false; };
            core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All,
                CoreWebView2WebResourceRequestSourceKinds.All);
            core.WebResourceRequested += (_, e) =>
            {
                if (!LocalContract.Allowed(e.Request.Uri, port))
                    e.Response = core.Environment.CreateWebResourceResponse(null, 403, "Forbidden", "");
            };
            core.NavigationCompleted += (_, e) =>
            {
                if (port == 0) return;
                status.Text = e.IsSuccess && e.HttpStatusCode == 200
                    ? "Page locale chargée. Vérifie l'affichage React et les données du Studio."
                    : "Navigation non confirmée (HTTP " + e.HttpStatusCode + "). Vérifie la session et le build React.";
            };
            core.ProcessFailed += (_, _) =>
            {
                ready = false;
                port = 0;
                UpdateControls();
                status.Text = "Processus WebView2 interrompu. Ferme et relance l'hôte.";
            };
            ready = true;
            status.Text = "WebView2 " + version + " · profil InPrivate · colle un lien à usage unique.";
            UpdateControls();
        }
        catch (Exception)
        {
            if (!IsDisposed) status.Text = "Initialisation WebView2 refusée ou indisponible. Vérifie le runtime et les composants Windows.";
        }
    }

    private void UpdateControls()
    {
        if (IsDisposed) return;
        link.Enabled = connect.Enabled = ready && !connecting;
        home.Enabled = studio.Enabled = reload.Enabled = ready && !connecting && port != 0;
    }

    private async Task Connect()
    {
        if (!ready || connecting) return;
        string raw = link.Text;
        link.Clear();
        if (!LocalContract.TryLink(raw, out int nextPort, out string token))
        {
            status.Text = "Lien invalide : utilise python -m ai_studio lien, sans le modifier.";
            return;
        }
        raw = "";
        connecting = true;
        UpdateControls();
        status.Text = "Connexion propriétaire…";
        // Couper les requêtes de l'ancien port avant de changer de session.
        port = 0;
        web.CoreWebView2.Stop();
        web.CoreWebView2.CookieManager.DeleteAllCookies();
        try
        {
            string value = await LocalContract.Bootstrap(nextPort, token, lifetime.Token);
            if (IsDisposed || lifetime.IsCancellationRequested) return;
            var manager = web.CoreWebView2.CookieManager;
            var cookie = manager.CreateCookie(LocalContract.CookieName(nextPort), value, "127.0.0.1", "/");
            cookie.IsHttpOnly = true;
            cookie.SameSite = CoreWebView2CookieSameSiteKind.Strict;
            // Cookie de session seulement, pas d'expiration persistante.
            manager.AddOrUpdateCookie(cookie);
            var cookies = await manager.GetCookiesAsync(LocalContract.Origin(nextPort) + "/");
            if (IsDisposed || lifetime.IsCancellationRequested) return;
            if (!cookies.Any(c => c.Name == cookie.Name && c.Value == value && c.IsHttpOnly && c.IsSession))
                throw new InvalidOperationException();
            port = nextPort;
            Navigate("#/studio");
        }
        catch (Exception)
        {
            if (!IsDisposed && !lifetime.IsCancellationRequested)
            {
                port = 0;
                web.CoreWebView2.CookieManager.DeleteAllCookies();
                status.Text = "Connexion non confirmée. Génère un nouveau lien, sans relance automatique.";
            }
        }
        finally
        {
            connecting = false;
            if (!IsDisposed && !lifetime.IsCancellationRequested) UpdateControls();
        }
    }

    private void Navigate(string fragment)
    {
        if (port != 0) web.CoreWebView2.Navigate(LocalContract.Origin(port) + "/react-preview/index.html" + fragment);
    }
}
