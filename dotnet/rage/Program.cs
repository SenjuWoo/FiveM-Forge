// Headless GTA V asset tool built only on CodeWalker.Core: no window, no game install. Every command prints one JSON object.
//
//   rage info <file>                                          header only
//   rage inspect <file>                                       what is inside: textures, materials, LODs, bones, collision, entities
//   rage to-xml <binary> <out.xml> [--tex <dir>] [--names <file>]
//   rage to-bin <in.xml> <out>     [--tex <dir>] [--gen9]
//   rage roundtrip <in.xml>        [--tex <dir>] [--gen9]
//   rage regen <in> <out> --to gen8|gen9                      Legacy <-> Enhanced: ytd ydr ydd yft ypt
//   rage tex-get <file> <dir> [--only a|b]                    textures of a ytd, ydr, ydd, yft or ypt as DDS
//   rage tex-set <file|-> <out> [--dds <dir>] [--drop a|b] [--gen9]
//   rage rpf-list <archive.rpf> [--match <glob>] [--game <folder>]
//   rage rpf-get <archive.rpf> <dir> [--match <glob>] [--xml 1] [--game <folder>]
//   rage game-scan <archive.rpf> <out.jsonl.gz> --game <folder>  names, archetypes and texture sizes of an archive of the game
//   rage schema [StructName]                                  meta structure fields; no name = list all
//   rage hash <text>...
//   rage batch [--names <file>]                               one JSON array of arguments per input line, one JSON answer per line
//
// Program.cs: dispatch and file header. Convert.cs: XML and editions. Inspect.cs: contents. Textures.cs, Archive.cs, Vanilla.cs: as named.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using CodeWalker.GameFiles;

static partial class Program
{
    // resource version -> meaning. Same number, different edition: 13/5, 165/159, 162/171.
    static readonly Dictionary<uint, string> VersionNames = new()
    {
        [2] = "meta (ytyp/ymap/ymt) or ynv", [13] = "ytd gen8", [5] = "ytd gen9", [165] = "ydr/ydd gen8",
        [159] = "ydr/ydd gen9", [154] = "ydr/ydd gen9 (early)", [162] = "yft gen8", [171] = "yft gen9",
        [43] = "ybn", [46] = "ycd", [68] = "ypt gen8", [71] = "ypt gen9", [1] = "ynd or ywr or yvr", [4] = "yfd",
        [8] = "yld", [25] = "yed",
    };
    static readonly HashSet<uint> Gen9Versions = new() { 5, 159, 154, 171, 71 };
    const uint RSC7 = 0x37435352;
    static readonly List<string> Warnings = new();

    static int Main(string[] argv)
    {
        CultureInfo.DefaultThreadCurrentCulture = CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
        Encoding.RegisterProvider(CodePagesEncodingProvider.Instance); // XML headers may name windows-1252
        // The console code page would turn non-ASCII names into question marks, and library chatter must not mix with the JSON.
        using var output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true };
        Console.SetOut(Console.Error);
        if (argv.Length > 0 && argv[0] == "batch")
        {
            LoadNames(new Args(argv).Get("names"));
            using var input = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
            for (string line; (line = input.ReadLine()) != null;)
                if (line.Trim().Length > 0) output.WriteLine(Json(Answer(() => Run(JsonSerializer.Deserialize<string[]>(line))).answer));
            return 0;
        }
        var (answer, failed) = Answer(() => Run(argv));
        output.WriteLine(Json(answer));
        return failed ? 1 : 0;
    }

    static (object answer, bool failed) Answer(Func<object> work)
    {
        try { return (work(), false); }
        catch (Exception ex) { return (new { ok = false, error = ex.Message.ReplaceLineEndings(" "), type = ex.GetType().Name }, true); }
    }

    static object Run(string[] argv)
    {
        var a = new Args(argv);
        RpfManager.IsGen9 = a.Has("gen9");      // one static flag for the whole library: set it for every job, never inherit it
        Warnings.Clear();
        LoadNames(a.Get("names"));
        return a.Pos(0) switch
        {
            "info" => Info(a.Pos(1)),
            "inspect" => Inspect(a.Pos(1)),
            "to-xml" => ToXml(a.Pos(1), a.Pos(2), a.Get("tex")),
            "to-bin" => ToBin(a.Pos(1), a.Pos(2), a.Get("tex")),
            "roundtrip" => RoundTrip(a.Pos(1), a.Get("tex")),
            "regen" => Regen(a.Pos(1), a.Pos(2), a.Get("to")),
            "tex-get" => TexGet(a.Pos(1), a.Pos(2), a.List("only")),
            "tex-set" => TexSet(a.Pos(1), a.Pos(2), a.Get("dds"), a.List("drop"), a.Has("gen9")),
            "rpf-list" => RpfList(a.Pos(1), a.Get("match"), a.Get("game")),
            "game-scan" => GameScan(a.Pos(1), a.Pos(2), a.Get("game")),
            "rpf-get" => RpfGet(a.Pos(1), a.Pos(2), a.Get("match"), a.Has("xml"), a.Get("game")),
            "schema" => Schema(a.Rest(1).FirstOrDefault()),
            "hash" => a.Rest(1).Distinct().ToDictionary(s => s, s => HashInfo(s)),
            _ => throw new Exception("usage: rage info|inspect|to-xml|to-bin|roundtrip|regen|tex-get|tex-set|rpf-list|rpf-get|game-scan|schema|hash|batch ..."),
        };
    }

    // ---- names --------------------------------------------------------------------------------
    // Binary files hold joaat hashes. CodeWalker writes hash_XXXXXXXX for any it cannot name, so feed
    // JenkIndex every string you know (asset file names, archetype names) before exporting XML.
    static readonly HashSet<string> LoadedNames = new();
    static void LoadNames(string file)
    {
        var bundled = Path.Combine(AppContext.BaseDirectory, "strings.txt");
        foreach (var f in new[] { bundled, file })
        {
            if (f == null || !LoadedNames.Add(f)) continue;
            if (!File.Exists(f)) { if (f == bundled) continue; LoadedNames.Remove(f); throw new Exception("names file not found: " + f); }
            foreach (var line in File.ReadLines(f))
            {
                var s = line.Trim();
                if (s.Length == 0 || s.StartsWith("//")) continue;
                JenkIndex.Ensure(s);
                JenkIndex.Ensure(s.ToLowerInvariant());
            }
        }
    }

    static object HashInfo(string s)
    {
        uint asIs = JenkHash.GenHash(s), lower = JenkHash.GenHash(s.ToLowerInvariant());
        return new { hash = lower, signed = (int)lower, hex = "0x" + lower.ToString("X8"), xml = "hash_" + lower.ToString("X8"),
            case_changes_it = asIs != lower };
    }

    // ---- container ----------------------------------------------------------------------------
    static uint U32(byte[] d, int o) => BitConverter.ToUInt32(d, o);

    static string KindOf(byte[] d)
    {
        var magic = d.Length < 4 ? "" : Encoding.ASCII.GetString(d, 0, 4);
        var kind = magic switch
        {
            "RSC7" => "resource", "PSIN" => "PSO meta", "RBF0" => "RBF meta", "GXT2" or "2TXG" => "GXT2 text", "ADAT" or "TADA" => "AWC audio",
            "FXAP" => "FiveM asset escrow container (not readable)", "7FPR" => "RPF7 archive", "RSC8" => "RSC8 (RDR2)",
            "vers" => "Git LFS pointer (run git lfs pull)", "DDS " => "DDS texture", _ => "unknown",
        };
        if (kind == "unknown" && Encoding.UTF8.GetString(d, 0, Math.Min(d.Length, 400)).TrimStart('\uFEFF', ' ', '\r', '\n',
            '\t').StartsWith('<')) kind = "XML text";
        return kind;
    }

    static object Info(string path)
    {
        var d = File.ReadAllBytes(path);
        if (d.Length < 16) throw new Exception("file too small");
        var magic = Encoding.ASCII.GetString(d, 0, 4);
        if (magic != "RSC7") return new { ok = true, file = Path.GetFileName(path), magic, kind = KindOf(d), bytes = d.Length };
        var sys = new RpfResourcePageFlags(U32(d, 8));
        var gfx = new RpfResourcePageFlags(U32(d, 12));
        uint ver = U32(d, 4), flagver = ((U32(d, 8) >> 28) << 4) | (U32(d, 12) >> 28);
        return new
        {
            ok = true, file = Path.GetFileName(path), magic, version = ver, version_name = VersionNames.GetValueOrDefault(ver, "?"),
            version_in_flags = flagver, header_consistent = flagver == (ver & 0xFF), bytes = d.Length,
            virtual_bytes = sys.Size, physical_bytes = gfx.Size, virtual_pages = sys.Count, physical_pages = gfx.Count,
        };
    }

    // ---- plumbing -----------------------------------------------------------------------------
    static readonly JsonSerializerOptions JsonOptions = new()
    {
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        NumberHandling = System.Text.Json.Serialization.JsonNumberHandling.AllowNamedFloatingPointLiterals, // broken files hold NaN
    };
    static string Json(object o) => JsonSerializer.Serialize(o, JsonOptions);

    static T InTemp<T>(Func<string, T> work)
    {
        var dir = Directory.CreateTempSubdirectory("rage_").FullName;
        try { return work(dir); }
        finally { Directory.Delete(dir, true); }
    }

    static void Write(string path, byte[] data)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path)));
        File.WriteAllBytes(path, data);
    }

    sealed class Args
    {
        readonly List<string> pos = new(); readonly Dictionary<string, string> opt = new();
        public Args(string[] v)
        {
            for (int i = 0; i < v.Length; i++)
                if (v[i] == "--gen9") opt["gen9"] = "1";
                else if (v[i].StartsWith("--")) opt[v[i][2..]] = i + 1 < v.Length ? v[++i] : throw new Exception("missing value for " + v[i]);
                else pos.Add(v[i]);
        }
        public bool Has(string k) => opt.ContainsKey(k);
        public string Get(string k) => opt.GetValueOrDefault(k);
        public string[] List(string k) =>
            Get(k)?.Split('|', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries) ?? Array.Empty<string>();
        public string Pos(int i) => i < pos.Count ? pos[i] : throw new Exception("missing argument " + i);
        public IEnumerable<string> Rest(int i) => pos.Skip(i);
    }
}
