using System.Net;
using System.Text.RegularExpressions;

namespace CommandHQ.DesktopProbe;

internal static class LocalContract
{
    private static readonly Regex Link = new(
        @"\Ahttp://127\.0\.0\.1:([1-9][0-9]{0,4})/\?cle=([A-Za-z0-9_-]{43})\z",
        RegexOptions.CultureInvariant);

    internal static bool TryLink(string raw, out int port, out string token)
    {
        port = 0;
        token = "";
        if (raw.Length > 256) return false;
        var match = Link.Match(raw.Trim());
        if (!match.Success || !int.TryParse(match.Groups[1].Value, out port) ||
            port < 1 || port > 65535) return false;
        token = match.Groups[2].Value;
        return true;
    }

    internal static string ReadLaunchLink(Stream pipe)
    {
        // Le parent ferme le pipe après l'unique message ASCII.
        using var buffer = new MemoryStream();
        for (int i = 0; i <= 256; i++)
        {
            int b = pipe.ReadByte();
            if (b == -1)
            {
                string raw = System.Text.Encoding.ASCII.GetString(buffer.ToArray());
                if (TryLink(raw, out _, out _) && raw == raw.Trim()) return raw;
                break;
            }
            if (i == 256 || b < 33 || b > 126) break;
            buffer.WriteByte((byte)b);
        }
        throw new InvalidOperationException("Transfert local invalide");
    }

    internal static string Origin(int port) => $"http://127.0.0.1:{port}";

    internal static bool Allowed(string raw, int port)
    {
        // Comparaison de l'autorité textuelle avant canonicalisation de l'URI.
        if (port < 1 || port > 65535 || raw.Any(char.IsControl) ||
            raw.Contains('\\') || !raw.StartsWith(Origin(port) + "/", StringComparison.Ordinal))
            return false;
        return Uri.TryCreate(raw, UriKind.Absolute, out var u) &&
               u.Scheme == "http" && u.Host == "127.0.0.1" &&
               u.Port == port && u.UserInfo.Length == 0;
    }

    internal static string CookieName(int port) => $"studio_session_{port}";

    internal static string SessionValue(IEnumerable<string> headers, int port)
    {
        var list = headers.ToArray();
        if (list.Length != 1) throw new InvalidOperationException();
        var pattern = @"\A" + CookieName(port) +
            @"=([A-Za-z0-9_-]{43}); HttpOnly; SameSite=Strict; Path=/; Max-Age=([1-9][0-9]*)\z";
        var match = Regex.Match(list[0], pattern, RegexOptions.CultureInvariant);
        if (!match.Success) throw new InvalidOperationException();
        return match.Groups[1].Value;
    }

    internal static async Task<string> Bootstrap(int port, string token, CancellationToken cancellation)
    {
        using var handler = new HttpClientHandler
        {
            AllowAutoRedirect = false,
            UseProxy = false,
            UseCookies = false
        };
        using var client = new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(8) };
        using var response = await client.GetAsync(Origin(port) + "/?cle=" + token,
            HttpCompletionOption.ResponseHeadersRead, cancellation);
        if (response.StatusCode != HttpStatusCode.SeeOther ||
            !response.Headers.TryGetValues("Location", out var locations) ||
            !locations.SequenceEqual(new[] { "/" }) ||
            !response.Headers.TryGetValues("Set-Cookie", out var cookies))
            throw new InvalidOperationException();
        return SessionValue(cookies, port);
    }

    internal static void SelfTest()
    {
        static void Check(bool value) { if (!value) throw new InvalidOperationException("Contrat local divergent"); }
        var token = new string('a', 43);
        var root = Origin(18765);
        Check(TryLink(root + "/?cle=" + token, out var port, out var found) && port == 18765 && found == token);
        var launch = root + "/?cle=" + token;
        Check(ReadLaunchLink(new MemoryStream(System.Text.Encoding.ASCII.GetBytes(launch))) == launch);
        foreach (var bad in new[] { "", launch + "\n", launch + "/studio", new string('x', 257) })
        {
            bool refused = false;
            try { ReadLaunchLink(new MemoryStream(System.Text.Encoding.ASCII.GetBytes(bad))); }
            catch (InvalidOperationException) { refused = true; }
            Check(refused);
        }
        Check(!TryLink(root + "/?cle=" + token + "/studio", out _, out _));
        Check(!TryLink("http://127.0.0.1:65536/?cle=" + token, out _, out _));
        Check(!TryLink("http://localhost:18765/?cle=" + token, out _, out _));
        Check(Allowed(root + "/react-preview/index.html#/studio", 18765));
        foreach (var url in new[] { "https://127.0.0.1:18765/", "http://localhost:18765/",
            root + "@evil.example/", root + "/\n", root + "/\\evil.example",
            "http://127.0.0.1:8765/", "file:///test", "data:text/html,test" })
            Check(!Allowed(url, 18765));
        var cookie = CookieName(18765) + "=" + token + "; HttpOnly; SameSite=Strict; Path=/; Max-Age=1800";
        Check(SessionValue(new[] { cookie }, 18765) == token);
        foreach (var bad in new[] { new[] { cookie, cookie }, new[] { cookie.Replace("HttpOnly; ", "") },
            new[] { cookie.Replace("SameSite=Strict", "SameSite=None") }, new[] { cookie.Replace("18765", "8765") } })
        {
            bool refused = false;
            try { SessionValue(bad, 18765); } catch (InvalidOperationException) { refused = true; }
            Check(refused);
        }
    }
}
