// RPF7 archives. Open archives always work. Encrypted ones need the keys, which are read from the user's own game executable
// into memory for this run and never written anywhere.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using CodeWalker.GameFiles;

static partial class Program
{
    static string keysFrom;

    static void LoadKeys(string game, string archive)
    {
        if (game == null) throw new Exception($"{Path.GetFileName(archive)} is encrypted: it needs the keys from your own game folder");
        if (keysFrom == game) return;
        bool legacy = File.Exists(Path.Combine(game, "GTA5.exe")), enhanced = File.Exists(Path.Combine(game, "GTA5_Enhanced.exe"));
        if (!legacy && !enhanced) throw new Exception("no GTA5.exe or GTA5_Enhanced.exe in the game folder");
        GTA5Keys.LoadFromPath(game, !legacy);
        keysFrom = game;
    }

    static string Encryption(uint e) => e switch { 0 or 0x4E45504F => "open", 0x0FFFFFF9 => "AES", _ => "NG" };

    static RpfFile OpenRpf(string path, string game, List<string> problems)
    {
        using (var f = new BinaryReader(File.OpenRead(path)))
        {
            if (f.BaseStream.Length < 16 || f.ReadUInt32() != 0x52504637) throw new Exception("not an RPF7 archive (GTA V)");
            f.BaseStream.Position = 12;
            if (Encryption(f.ReadUInt32()) != "open") LoadKeys(game, path);
        }
        var rpf = new RpfFile(path, Path.GetFileName(path));
        rpf.ScanStructure(null, problems.Add);
        if (rpf.LastException != null) throw new Exception("the archive table could not be read: " + rpf.LastException.Message);
        return rpf;
    }

    static IEnumerable<RpfFile> Nested(RpfFile r) => new[] { r }.Concat((r.Children ?? new()).SelectMany(Nested));

    // A half-finished download still has a complete table: only the position of the data tells.
    static bool CutOff(RpfFile r, RpfFileEntry e, long archive) => r.StartPos + e.FileOffset * 512L + Stored(e) > archive;
    static long Stored(RpfFileEntry e) => e.FileSize > 0 ? e.FileSize : e is RpfBinaryFileEntry b ? b.FileUncompressedSize : 0;

    // Path inside the outermost archive, forward slashes, without the archive's own name.
    static string Inside(string path, RpfFile top) => path.Replace('\\', '/')[(top.Path.Length + 1)..];

    static Func<string, bool> Glob(string pattern)
    {
        if (string.IsNullOrEmpty(pattern)) return _ => true;
        var tests = pattern.Split('|').Select(p =>
        {
            var rx = Regex.Escape(p.Replace('\\', '/')).Replace(@"\*\*/", "(.*/)?").Replace(@"\*\*", ".*").Replace(@"\*", "[^/]*").Replace(@"\?",
                "[^/]");
            return new Regex(p.Contains('/') ? $"^{rx}$" : $"(^|/){rx}$", RegexOptions.IgnoreCase);
        }).ToArray();
        return s => tests.Any(t => t.IsMatch(s));
    }

    static object RpfList(string path, string match, string game)
    {
        var problems = new List<string>();
        var top = OpenRpf(path, game, problems);
        var want = Glob(match);
        var rows = new List<object>(); var types = new SortedDictionary<string, int>(); long total = 0, length = new FileInfo(path).Length;
        foreach (var r in Nested(top))
            foreach (var e in (r.AllEntries ?? new()).OfType<RpfFileEntry>())
            {
                var p = Inside(e.Path, top);
                if (!want(p)) continue;
                var ext = Path.GetExtension(p).ToLowerInvariant();
                types[ext] = types.GetValueOrDefault(ext) + 1;
                if (CutOff(r, e, length)) problems.Add(p + ": its data lies beyond the end of the archive, which is cut off");
                long size = e is RpfBinaryFileEntry b ? b.FileUncompressedSize : e.GetFileSize(); total += size;
                var x = e as RpfResourceFileEntry;
                rows.Add(new { path = p, bytes = size, version = x?.Version, virtual_bytes = x == null ? (long?)null : x.SystemFlags.Size,
                    physical_bytes = x == null ? (long?)null : x.GraphicsFlags.Size });
            }
        return new
        {
            ok = true, archive = Path.GetFileName(path), encryption = Encryption((uint)top.Encryption),
            nested = Nested(top).Skip(1).Select(r =>
                new { path = Inside(r.Path, top), encryption = Encryption((uint)r.Encryption), readable = r.AllEntries != null }).ToArray(),
            count = rows.Count, total_bytes = total, types, entries = rows, problems = Problems(problems),
        };
    }

    static string[] Problems(List<string> raw) => raw.Select(p => p.Split('\n')[0].Trim()).ToArray();

    static object RpfGet(string path, string dir, string match, bool xml, string game)
    {
        var problems = new List<string>();
        var top = OpenRpf(path, game, problems);
        var want = Glob(match);
        var length = new FileInfo(path).Length;
        var root = Path.GetFullPath(dir).TrimEnd(Path.DirectorySeparatorChar);
        var written = new List<object>(); var failed = new List<object>();
        foreach (var r in Nested(top))
            foreach (var e in (r.AllEntries ?? new()).OfType<RpfFileEntry>())
            {
                var p = Inside(e.Path, top);
                // Asked for everything: the files of a nested archive are written, not the archive once more.
                if (!want(p) || (string.IsNullOrEmpty(match) && p.EndsWith(".rpf", StringComparison.OrdinalIgnoreCase))) continue;
                try
                {
                    var target = Path.GetFullPath(Path.Combine(root, p));
                    if (Path.IsPathRooted(p) || !target.StartsWith(root + Path.DirectorySeparatorChar,
                        StringComparison.OrdinalIgnoreCase)) throw new Exception("the name points outside the output folder");
                    if (CutOff(r, e, length)) throw new Exception("its data lies beyond the end of the archive, which is cut off");
                    r.LastException = null;
                    var data = r.ExtractFile(e);
                    if (r.LastException != null) throw new Exception(r.LastException.Message);
                    if (data == null && e.GetFileSize() > 0) throw new Exception("could not be read");
                    data ??= Array.Empty<byte>();
                    // A sound bank of the game is locked as a whole and stays so outside of the archive; the game plays an open one as well.
                    if (game != null && p.EndsWith(".awc", StringComparison.OrdinalIgnoreCase) && LockedBank(data)) { LoadKeys(game, path); AwcFile.Decrypt_RSXXTEA(data); }
                    // The archive hands out the inflated body: a loose file needs its header and compression back.
                    if (e is RpfResourceFileEntry x) data = ResourceBuilder.AddResourceHeader(x, ResourceBuilder.Compress(data));
                    Write(target, data);
                    string made = null;
                    if (xml && XmlTypes.Contains(Path.GetExtension(p).ToLowerInvariant()))
                    {
                        try
                        {
                            var folder = Path.GetDirectoryName(target);
                            var (text, name) = Export((byte[])data.Clone(), Path.GetFileName(target), folder);
                            File.WriteAllText(Path.Combine(folder, name), text);
                            made = Path.Combine(folder, name);
                        }
                        catch (Exception ex) { failed.Add(new { path = p, error = "extracted, but no XML: " + ex.Message.ReplaceLineEndings(" ") }); }
                    }
                    written.Add(new { path = p, file = target, xml = made, bytes = data.Length });
                }
                catch (Exception ex) { failed.Add(new { path = p, error = ex.Message.ReplaceLineEndings(" ") }); }
            }
        return new { ok = true, archive = Path.GetFileName(path), count = written.Count, written, failed, problems = Problems(problems) };
    }

    static bool LockedBank(byte[] data) => data.Length > 8 && data.Length % 4 == 0 && KindOf(data) != "AWC audio";

    static readonly HashSet<string> XmlTypes = new()
    {
        ".ytyp", ".ymap", ".ymt", ".ymf", ".ytd", ".ydr", ".ydd", ".yft", ".ybn", ".ycd", ".ypt", ".ynd", ".ynv", ".yld", ".yed", ".awc", ".rel",
            ".cut", ".pso", ".gxt2",
    };
}
