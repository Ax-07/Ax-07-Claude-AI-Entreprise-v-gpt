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
            WebViewFailure.SelfTest();
            return 0;
        }
        string? initialLink = null;
        if (args.SequenceEqual(new[] { "--launch-stdin" }))
        {
            try { using var pipe = Console.OpenStandardInput(); initialLink = LocalContract.ReadLaunchLink(pipe); }
            catch (Exception) { return 2; }
        }
        else if (args.Length != 0) return 2;
        ApplicationConfiguration.Initialize();
        try { Application.Run(new Desktop(initialLink)); return 0; }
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
    private readonly ToolStripMenuItem incidents = new("Dernier incident WebView2") { Enabled = false };
    private string? lastIncident;
    private int incidentCount;
    private readonly ToolStripMenuItem home = new("Accueil React") { Enabled = false };
    private readonly ToolStripMenuItem studio = new("Studio vidéo") { Enabled = false };
    private readonly ToolStripMenuItem reload = new("Actualiser la page") { Enabled = false, ShortcutKeys = Keys.F5 };
    private readonly ToolStripMenuItem reconnect = new("Nouvelle connexion…") { Enabled = false, ShortcutKeys = Keys.Control | Keys.Shift | Keys.L };
    private readonly Label status = new() { AutoSize = true, MaximumSize = new Size(550, 0), Text = "Initialisation du moteur WebView2…" };
    private readonly Panel content = new() { Dock = DockStyle.Fill };
    private readonly TableLayoutPanel login = new() { Dock = DockStyle.Fill, ColumnCount = 3, RowCount = 3 };
    private readonly WebView2 web = new() { Dock = DockStyle.Fill, Visible = false };
    private readonly Color background = Color.FromArgb(11, 15, 30);
    private readonly Color surface = Color.FromArgb(20, 27, 49);
    private readonly Color foreground = Color.FromArgb(226, 232, 246);
    private string? initialLink;
    private bool awaitingPage;
    private bool connected;
    private readonly CancellationTokenSource lifetime = new();
    private readonly string profile = Path.Combine(Path.GetTempPath(), "CommandHQ-WebView2-" + Guid.NewGuid().ToString("N"));
    private int port;
    private bool ready;
    private bool connecting;

    internal Desktop(string? initialLink)
    {
        this.initialLink = initialLink;
        Text = "Command HQ";
        Width = 1440;
        Height = 880;
        MinimumSize = new Size(900, 600);
        BackColor = background;
        ForeColor = foreground;
        Font = new Font("Segoe UI", 10);
        var menu = new MenuStrip { BackColor = surface, ForeColor = foreground, Renderer = new DarkRenderer(surface, foreground) };
        var application = new ToolStripMenuItem("Application");
        var close = new ToolStripMenuItem("Quitter") { ShortcutKeys = Keys.Alt | Keys.F4, ShowShortcutKeys = true };
        application.DropDownItems.AddRange(new ToolStripItem[] { home, studio, reload, new ToolStripSeparator(), reconnect, incidents, close });
        menu.Items.Add(application);
        MainMenuStrip = menu;
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 2, Margin = Padding.Empty, Padding = Padding.Empty };
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.Controls.Add(menu, 0, 0);
        layout.Controls.Add(content, 0, 1);
        content.Margin = Padding.Empty;
        login.BackColor = background;
        login.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 50));
        login.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        login.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 50));
        login.RowStyles.Add(new RowStyle(SizeType.Percent, 50));
        login.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        login.RowStyles.Add(new RowStyle(SizeType.Percent, 50));
        var card = new FlowLayoutPanel { AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
            FlowDirection = FlowDirection.TopDown, WrapContents = false, Padding = new Padding(30), BackColor = surface };
        card.Controls.Add(new Label { Text = "Command HQ", Font = new Font("Segoe UI", 24, FontStyle.Bold), AutoSize = true });
        card.Controls.Add(new Label { Text = "Espace de travail · Connexion locale", AutoSize = true, Margin = new Padding(3, 0, 3, 18) });
        card.Controls.Add(new Label { Text = "Lien propriétaire à usage unique", AutoSize = true });
        link.BackColor = background;
        link.ForeColor = foreground;
        link.BorderStyle = BorderStyle.FixedSingle;
        link.Width = 500;
        card.Controls.Add(link);
        connect.FlatStyle = FlatStyle.Flat;
        connect.BackColor = Color.FromArgb(170, 182, 255);
        connect.ForeColor = Color.FromArgb(18, 24, 44);
        connect.Padding = new Padding(10, 4, 10, 4);
        card.Controls.Add(connect);
        status.Margin = new Padding(3, 14, 3, 5);
        card.Controls.Add(status);
        card.Controls.Add(new Label { Text = "Connexion manuelle : python -m ai_studio lien", AutoSize = true });
        login.Controls.Add(card, 1, 1);
        content.Controls.Add(web);
        content.Controls.Add(login);
        Controls.Add(layout);
        Shown += async (_, _) => await InitializeWeb();
        connect.Click += async (_, _) => await ConnectManual();
        home.Click += (_, _) => Navigate("");
        studio.Click += (_, _) => Navigate("#/studio");
        reload.Click += (_, _) => { if (connected) web.Reload(); };
        reconnect.Click += (_, _) => Reconnect();
        incidents.Click += (_, _) => { if (lastIncident is not null) MessageBox.Show(lastIncident, "Diagnostic WebView2", MessageBoxButtons.OK, MessageBoxIcon.Information); };
        close.Click += (_, _) => Close();
        link.KeyDown += (_, e) => { if (e.KeyCode == Keys.Enter && connect.Enabled) { e.SuppressKeyPress = true; connect.PerformClick(); } };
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
                if (!awaitingPage || port == 0) return;
                awaitingPage = false;
                if (e.IsSuccess && e.HttpStatusCode == 200)
                {
                    connected = true;
                    login.Visible = false;
                    web.Visible = true;
                    web.Focus();
                    UpdateControls();
                }
                else
                {
                    ResetSession();
                    status.Text = "Chargement initial non confirmé (HTTP " + e.HttpStatusCode + "). Vérifie le serveur et le build React.";
                }
            };
            core.ProcessFailed += (_, e) =>
            {
                if (IsDisposed || lifetime.IsCancellationRequested) return;
                // Ne journaliser que des valeurs typées : ni URL, ni cookie,
                // ni description libre du processus ni chemin de fichier.
                var kind = e.ProcessFailedKind;
                var reason = e.Reason;
                bool recoverable = WebViewFailure.IsRecoverable(kind, reason);
                lastIncident = $"Incident {++incidentCount} : {kind} / {reason} / code {e.ExitCode}. "
                    + (recoverable ? "Récupération gérée par WebView2." : "Redémarrage manuel requis.");
                incidents.Enabled = true;
                if (recoverable) return;
                ready = false;
                connected = false;
                awaitingPage = false;
                port = 0;
                web.Visible = false;
                login.Visible = true;
                UpdateControls();
                status.Text = lastIncident + " Ferme et relance Command HQ.";
            };
            ready = true;
            status.Text = "WebView2 " + version + " · profil InPrivate · colle un lien à usage unique.";
            UpdateControls();
            if (initialLink is not null)
            {
                var raw = initialLink;
                initialLink = null;
                if (LocalContract.TryLink(raw, out int startupPort, out string token))
                    await ConnectSession(startupPort, token);
            }
        }
        catch (Exception)
        {
            if (!IsDisposed) status.Text = "Initialisation WebView2 refusée ou indisponible. Vérifie le runtime et les composants Windows.";
        }
    }

    private void UpdateControls()
    {
        if (IsDisposed) return;
        link.Enabled = connect.Enabled = ready && !connecting && !awaitingPage && !connected;
        home.Enabled = studio.Enabled = reload.Enabled = reconnect.Enabled = ready && !connecting && connected;
    }

    private async Task ConnectManual()
    {
        if (!ready || connecting || awaitingPage || connected) return;
        string raw = link.Text;
        link.Clear();
        if (!LocalContract.TryLink(raw, out int nextPort, out string token))
        {
            status.Text = "Lien invalide : utilise python -m ai_studio lien, sans le modifier.";
            return;
        }
        raw = "";
        await ConnectSession(nextPort, token);
    }

    private async Task ConnectSession(int nextPort, string token)
    {
        if (!ready || connecting || awaitingPage || connected) return;
        connecting = true;
        UpdateControls();
        status.Text = "Connexion propriétaire…";
        try
        {
            // Couper les requêtes de l'ancien port avant de changer de session.
            port = 0;
            web.CoreWebView2.Stop();
            web.CoreWebView2.CookieManager.DeleteAllCookies();
            string value = await LocalContract.Bootstrap(nextPort, token, lifetime.Token);
            if (IsDisposed || lifetime.IsCancellationRequested || !ready) return;
            var manager = web.CoreWebView2.CookieManager;
            var cookie = manager.CreateCookie(LocalContract.CookieName(nextPort), value, "127.0.0.1", "/");
            cookie.IsHttpOnly = true;
            cookie.SameSite = CoreWebView2CookieSameSiteKind.Strict;
            // Cookie de session seulement, pas d'expiration persistante.
            manager.AddOrUpdateCookie(cookie);
            var cookies = await manager.GetCookiesAsync(LocalContract.Origin(nextPort) + "/");
            if (IsDisposed || lifetime.IsCancellationRequested || !ready) return;
            if (!cookies.Any(c => c.Name == cookie.Name && c.Value == value && c.IsHttpOnly && c.IsSession))
                throw new InvalidOperationException();
            port = nextPort;
            awaitingPage = true;
            status.Text = "Chargement de l’espace de travail…";
            Navigate("");
        }
        catch (Exception)
        {
            if (!IsDisposed && !lifetime.IsCancellationRequested && ready)
            {
                ResetSession();
                status.Text = "Connexion non confirmée. Génère un nouveau lien, sans relance automatique.";
            }
        }
        finally
        {
            connecting = false;
            if (!IsDisposed && !lifetime.IsCancellationRequested) UpdateControls();
        }
    }

    private void Reconnect()
    {
        if (!connected || connecting) return;
        if (MessageBox.Show("Cette opération remplace la session actuelle. Termine les modifications en cours avant de continuer.",
            "Nouvelle connexion", MessageBoxButtons.OKCancel, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.OK)
            return;
        ResetSession();
        status.Text = "Génère un nouveau lien propriétaire dans UCRT64, puis colle-le ici.";
        link.Focus();
    }

    private void ResetSession()
    {
        port = 0;
        connected = false;
        awaitingPage = false;
        web.Visible = false;
        login.Visible = true;
        // Aucun rechargement automatique ni répétition des opérations métier.
        try
        {
            web.CoreWebView2.Stop();
            web.CoreWebView2.CookieManager.DeleteAllCookies();
        }
        catch (Exception) { ready = false; }
        UpdateControls();
    }

    private void Navigate(string fragment)
    {
        if (port != 0) web.CoreWebView2.Navigate(LocalContract.Origin(port) + "/react-preview/index.html" + fragment);
    }

    private sealed class DarkRenderer(Color bg, Color fg) : ToolStripProfessionalRenderer(new DarkColors(bg))
    {
        protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e)
        {
            e.TextColor = e.Item.Enabled ? fg : Color.Gray;
            base.OnRenderItemText(e);
        }
    }

    private sealed class DarkColors(Color bg) : ProfessionalColorTable
    {
        public override Color MenuStripGradientBegin => bg;
        public override Color MenuStripGradientEnd => bg;
        public override Color ToolStripDropDownBackground => bg;
        public override Color ImageMarginGradientBegin => bg;
        public override Color ImageMarginGradientMiddle => bg;
        public override Color ImageMarginGradientEnd => bg;
        public override Color MenuItemSelected => Color.FromArgb(55, 66, 105);
        public override Color MenuItemSelectedGradientBegin => MenuItemSelected;
        public override Color MenuItemSelectedGradientEnd => MenuItemSelected;
        public override Color MenuItemPressedGradientBegin => MenuItemSelected;
        public override Color MenuItemPressedGradientEnd => MenuItemSelected;
        public override Color MenuItemBorder => Color.FromArgb(78, 90, 130);
    }
}
