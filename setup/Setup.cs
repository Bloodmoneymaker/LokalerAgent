// Setup und Deinstallation für "Lokaler Agent" in einer Datei (nur .NET Framework, in Windows enthalten).
// Aufbau der fertigen Setup-Datei: dieses Programm + ZIP + 8 Byte Programmlänge + "LAGENT01".
// Ohne angehängtes ZIP ist dasselbe Programm die Deinstallation (deinstallieren.exe).
//   /still                 ohne Fenster (Exit-Code 0 = gut)
//   /ziel "<ordner>"       anderer Zielordner
//   /test                  Verknüpfungen in <ziel>\_verknuepfungen und eigener Registry-Eintrag (für Tests)
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Lokaler Agent Setup")]
[assembly: AssemblyProduct("Lokaler Agent")]
[assembly: AssemblyVersion("1.1.3.0")]

class Teil : Stream {      // Ausschnitt einer Datei als eigener Stream
    readonly Stream s; readonly long start, len; long pos;
    public Teil(Stream s, long start, long len) { this.s = s; this.start = start; this.len = len; }
    public override int Read(byte[] b, int o, int n) {
        if (pos >= len) return 0;
        s.Position = start + pos;
        int r = s.Read(b, o, (int)Math.Min(n, len - pos)); pos += r; return r;
    }
    public override long Seek(long o, SeekOrigin w) { pos = w == SeekOrigin.Begin ? o : w == SeekOrigin.Current ? pos + o : len + o; return pos; }
    public override bool CanRead { get { return true; } }
    public override bool CanSeek { get { return true; } }
    public override bool CanWrite { get { return false; } }
    public override long Length { get { return len; } }
    public override long Position { get { return pos; } set { pos = value; } }
    public override void Flush() { }
    public override void SetLength(long v) { throw new NotSupportedException(); }
    public override void Write(byte[] b, int o, int n) { throw new NotSupportedException(); }
}

static class Kern {
    public const string Marke = "LAGENT01", Exe = "LokalerAgent.exe", Weg = "deinstallieren.exe";
    public static bool Test;
    public static string Ich { get { return Assembly.GetExecutingAssembly().Location; } }
    public static string Standard { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "LokalerAgent"); } }
    static string Reg { get { return @"Software\Microsoft\Windows\CurrentVersion\Uninstall\LokalerAgent" + (Test ? "_Test" : ""); } }

    // Länge des reinen Programms; 0 = kein Paket angehängt
    public static long Programmlaenge() {
        using (var f = File.OpenRead(Ich)) {
            if (f.Length < 16) return 0;
            f.Position = f.Length - 16; var b = new byte[16]; f.Read(b, 0, 16);
            return Encoding.ASCII.GetString(b, 8, 8) == Marke ? BitConverter.ToInt64(b, 0) : 0;
        }
    }

    public static void NichtOffen(string ziel) {
        string exe = Path.Combine(ziel, Exe);
        if (!File.Exists(exe)) return;
        try { using (File.Open(exe, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) { } }
        catch (IOException) { throw new Exception("Lokaler Agent läuft noch. Bitte das Programm schließen und noch einmal versuchen."); }
    }

    static IEnumerable<string> Links(string ziel, bool desktop) {
        if (Test) { string d = Path.Combine(ziel, "_verknuepfungen"); Directory.CreateDirectory(d); yield return Path.Combine(d, "Lokaler Agent.lnk"); yield break; }
        yield return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Lokaler Agent.lnk");
        if (desktop) yield return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Lokaler Agent.lnk");
    }

    static void Loeschen(string ordner) {
        for (int i = 0; Directory.Exists(ordner); i++) {
            try { Directory.Delete(ordner, true); } catch (Exception) { if (i > 5) throw; Thread.Sleep(400); }
        }
    }

    public static void Installieren(string ziel, bool desktop, Action<int> melde) {
        ziel = Path.GetFullPath(ziel).TrimEnd('\\');
        // Nie in einen fremden, gefüllten Ordner installieren
        if (Directory.Exists(ziel) && Directory.GetFileSystemEntries(ziel).Length > 0 && !File.Exists(Path.Combine(ziel, Exe)))
            throw new Exception("Der Ordner enthält schon andere Dateien:\n" + ziel + "\n\nBitte einen leeren oder neuen Ordner wählen.");
        NichtOffen(ziel);
        long prog = Programmlaenge();
        Directory.CreateDirectory(ziel);
        string neu = Path.Combine(ziel, "_neu");
        Loeschen(neu);
        try {
            using (var f = File.OpenRead(Ich))
            using (var zip = new ZipArchive(new Teil(f, prog, f.Length - 16 - prog), ZipArchiveMode.Read)) {
                long summe = 0, fertig = 0;
                foreach (var e in zip.Entries) summe += e.Length;
                var lw = new DriveInfo(Path.GetPathRoot(ziel));
                if (lw.AvailableFreeSpace < summe + 100L * 1024 * 1024) throw new Exception("Zu wenig Platz auf " + lw.Name + " Nötig sind etwa " + (summe / 1048576 + 100) + " MB.");
                string wurzel = neu + "\\";
                foreach (var e in zip.Entries) {
                    string p = Path.GetFullPath(Path.Combine(neu, e.FullName.Replace('/', '\\')));
                    if (!p.StartsWith(wurzel, StringComparison.OrdinalIgnoreCase)) throw new Exception("Ungültiger Pfad im Paket.");
                    if (e.Name == "") { Directory.CreateDirectory(p); continue; }
                    Directory.CreateDirectory(Path.GetDirectoryName(p));
                    e.ExtractToFile(p, true);
                    fertig += e.Length; melde((int)(fertig * 95 / Math.Max(1, summe)));
                }
            }
            // Erst wenn alles ausgepackt ist, die alte Version ersetzen
            Loeschen(Path.Combine(ziel, "_internal"));
            Directory.Move(Path.Combine(neu, "_internal"), Path.Combine(ziel, "_internal"));
            foreach (var d in Directory.GetFiles(neu)) { string z = Path.Combine(ziel, Path.GetFileName(d)); if (File.Exists(z)) File.Delete(z); File.Move(d, z); }
            // Skills nur ergänzen: eigene oder geänderte bleiben
            string sk = Path.Combine(neu, "skills");
            foreach (var d in Directory.GetFiles(sk, "*", SearchOption.AllDirectories)) {
                string z = Path.Combine(ziel, "skills", d.Substring(sk.Length + 1));
                if (File.Exists(z)) continue;
                Directory.CreateDirectory(Path.GetDirectoryName(z)); File.Move(d, z);
            }
        } finally { try { Loeschen(neu); } catch (Exception) { } }

        string weg = Path.Combine(ziel, Weg);
        using (var f = File.OpenRead(Ich)) using (var o = File.Create(weg)) new Teil(f, 0, prog).CopyTo(o);

        string exe = Path.Combine(ziel, Exe);
        var t = Type.GetTypeFromProgID("WScript.Shell"); object sh = Activator.CreateInstance(t);
        foreach (string l in Links(ziel, desktop)) {
            object k = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, sh, new object[] { l });
            Action<string, string> setze = (n, w) => k.GetType().InvokeMember(n, BindingFlags.SetProperty, null, k, new object[] { w });
            setze("TargetPath", exe); setze("WorkingDirectory", ziel); setze("IconLocation", exe + ",0");
            k.GetType().InvokeMember("Save", BindingFlags.InvokeMethod, null, k, null);
        }
        using (var r = Registry.CurrentUser.CreateSubKey(Reg)) {
            r.SetValue("DisplayName", "Lokaler Agent"); r.SetValue("DisplayVersion", "1.1.3"); r.SetValue("DisplayIcon", exe);
            r.SetValue("InstallLocation", ziel); r.SetValue("UninstallString", "\"" + weg + "\""); r.SetValue("QuietUninstallString", "\"" + weg + "\" /still");
            r.SetValue("EstimatedSize", 500000, RegistryValueKind.DWord); r.SetValue("NoModify", 1, RegistryValueKind.DWord); r.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
        melde(100);
    }

    // Entfernt nur Programmteile. Skills und Benutzerdaten bleiben.
    public static void Entfernen(string ziel) {
        if (!File.Exists(Path.Combine(ziel, Exe)) || !Directory.Exists(Path.Combine(ziel, "_internal"))) throw new Exception("Hier liegt kein Lokaler Agent:\n" + ziel);
        NichtOffen(ziel);
        Loeschen(Path.Combine(ziel, "_internal"));
        File.Delete(Path.Combine(ziel, Exe)); File.Delete(Path.Combine(ziel, "README.md"));
        foreach (string l in Links(ziel, true)) if (File.Exists(l)) File.Delete(l);
        if (Test) Loeschen(Path.Combine(ziel, "_verknuepfungen"));
        Registry.CurrentUser.DeleteSubKeyTree(Reg, false);
        // Sich selbst kann ein laufendes Programm nicht löschen: kurz danach erledigt das cmd
        var p = new ProcessStartInfo("cmd.exe", "/c ping -n 3 127.0.0.1 >nul & del /q \"" + Ich + "\"") { CreateNoWindow = true, UseShellExecute = false, WorkingDirectory = Path.GetTempPath() };
        Process.Start(p);
    }
}

class Fenster : Form {
    readonly TextBox ort = new TextBox(); readonly CheckBox desk = new CheckBox(), start = new CheckBox();
    readonly ProgressBar balken = new ProgressBar(); readonly Label text = new Label(); readonly Button los = new Button(), zu = new Button(), wahl = new Button();
    bool fertig, arbeitet;

    public Fenster(string ziel) {
        Text = "Lokaler Agent – Setup"; Font = new Font("Segoe UI", 9.5f); AutoScaleMode = AutoScaleMode.None;
        ClientSize = new Size(540, 300); FormBorderStyle = FormBorderStyle.FixedDialog; MaximizeBox = false; StartPosition = FormStartPosition.CenterScreen; BackColor = Color.White;
        try { Icon = Icon.ExtractAssociatedIcon(Kern.Ich); } catch (Exception) { }
        bool update = File.Exists(Path.Combine(ziel, Kern.Exe));
        Controls.Add(new Label { Text = "Lokaler Agent", Font = new Font("Segoe UI Semibold", 17f), Location = new Point(20, 16), AutoSize = true });
        text.SetBounds(22, 60, 496, 44);
        text.Text = update ? "Vorhandene Version wird aktualisiert. Chats, Einstellungen, Wissen und deine Skills bleiben erhalten."
                           : "Wird nur für dich installiert, ohne Administratorrechte. Benötigt etwa 500 MB Platz.";
        Controls.Add(text);
        Controls.Add(new Label { Text = "Ordner:", Location = new Point(22, 112), AutoSize = true });
        ort.SetBounds(24, 134, 390, 26); ort.Text = ziel; wahl.SetBounds(422, 133, 96, 27); wahl.Text = "Ändern …";
        wahl.Click += delegate { using (var d = new FolderBrowserDialog()) if (d.ShowDialog(this) == DialogResult.OK) ort.Text = Path.Combine(d.SelectedPath, "LokalerAgent"); };
        desk.SetBounds(24, 170, 400, 24); desk.Text = "Verknüpfung auf dem Desktop"; desk.Checked = true;
        start.SetBounds(24, 194, 400, 24); start.Text = "Nach der Installation starten"; start.Checked = true;
        balken.SetBounds(24, 226, 494, 12); balken.Visible = false;
        los.SetBounds(282, 254, 130, 32); los.Text = update ? "Aktualisieren" : "Installieren"; los.Click += delegate { Los(); };
        zu.SetBounds(422, 254, 96, 32); zu.Text = "Abbrechen"; zu.Click += delegate { Close(); };
        Controls.AddRange(new Control[] { ort, wahl, desk, start, balken, los, zu }); AcceptButton = los;
        float f; using (var g = Graphics.FromHwnd(IntPtr.Zero)) f = g.DpiX / 96f;   // Schrift wächst von selbst mit, das Layout nicht
        if (f > 1.01f) Scale(new SizeF(f, f));
        FormClosing += (s, e) => { if (arbeitet) e.Cancel = true; };
    }

    void Los() {
        if (fertig) { Close(); return; }
        string ziel = ort.Text.Trim(); bool d = desk.Checked;
        if (ziel == "") return;
        arbeitet = true; foreach (Control c in new Control[] { los, zu, wahl, ort, desk, start }) c.Enabled = false;
        balken.Visible = true; string alt = text.Text; text.Text = "Wird installiert …";
        new Thread(() => {
            Exception f = null; int letzte = -1;
            try { Kern.Installieren(ziel, d, p => { if (p != letzte) { letzte = p; BeginInvoke((Action)(() => balken.Value = p)); } }); } catch (Exception e) { f = e; }
            BeginInvoke((Action)(() => {
                arbeitet = false;
                if (f != null) {
                    MessageBox.Show(this, f.Message, "Setup", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    text.Text = alt; balken.Visible = false; foreach (Control c in new Control[] { los, zu, wahl, ort, desk, start }) c.Enabled = true; return;
                }
                fertig = true; text.Text = "Fertig installiert. Fehlt Ollama noch, bietet die App beim ersten Start den Download an. Für die 3D-Funktionen: in der App links „3D einrichten“."; los.Text = "Fertig"; los.Enabled = true; zu.Visible = false;
                if (start.Checked) Process.Start(new ProcessStartInfo(Path.Combine(ziel, Kern.Exe)) { WorkingDirectory = ziel });
            }));
        }) { IsBackground = true }.Start();
    }
}

static class Start {
    [STAThread] static int Main(string[] a) {
        bool still = false; string ziel = null;
        for (int i = 0; i < a.Length; i++) {
            if (a[i] == "/still") still = true; else if (a[i] == "/test") Kern.Test = true; else if (a[i] == "/ziel" && i + 1 < a.Length) ziel = a[++i];
        }
        Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false);
        bool weg = Kern.Programmlaenge() == 0;
        try {
            if (weg) {
                string o = Path.GetDirectoryName(Kern.Ich);
                if (!still && MessageBox.Show("Lokaler Agent entfernen?\n\nChats, Einstellungen, Wissen und der Ordner „skills“ bleiben erhalten.", "Lokaler Agent", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return 1;
                Kern.Entfernen(o);
                if (!still) MessageBox.Show("Lokaler Agent wurde entfernt.\n\nGeblieben sind deine Skills in\n" + Path.Combine(o, "skills") + "\nund deine Daten in %APPDATA%\\LokalerAgent.", "Lokaler Agent");
                return 0;
            }
            if (ziel == null) { using (var r = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\LokalerAgent")) ziel = (r == null ? null : r.GetValue("InstallLocation") as string) ?? Kern.Standard; }
            if (still) { Kern.Installieren(ziel, true, p => { }); return 0; }
            Application.Run(new Fenster(ziel)); return 0;
        } catch (Exception e) {
            if (still) { try { File.WriteAllText(Path.Combine(Path.GetTempPath(), "LokalerAgent-Setup-Fehler.txt"), e.ToString()); } catch (Exception) { } }
            else MessageBox.Show(e.Message, "Lokaler Agent", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 2;
        }
    }
}
