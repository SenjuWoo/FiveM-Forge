// Textures inside ytd, ydr, ydd, yft and ypt files: read, replace, add, drop. Works on the loaded objects of the file's own
// edition, never through XML, so geometry and every field that is not touched stay as they were.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using CodeWalker.GameFiles;
using CodeWalker.Utils;

static partial class Program
{
    // One loaded asset, whatever its type: its textures, its drawables and how to save it.
    sealed class Asset
    {
        public string Type; public bool Gen9; public object File;
        public List<Texture> Textures = new(); public List<(string name, DrawableBase d)> Drawables = new();
        public Func<byte[]> Save;
    }

    // The list the game searches by halving, see SortModels. Right away and not when saving: the shape before and after is compared in order.
    static void Sort<T>(uint[] keys, T[] items) { if (keys != null && items != null && keys.Length == items.Length) Array.Sort(keys, items); }

    static Asset Load(byte[] raw, string name)
    {
        if (raw.Length < 17 || U32(raw, 0) != RSC7) throw new Exception("not a game resource: " + KindOf(raw));
        var a = new Asset { Type = Path.GetExtension(name).TrimStart('.').ToLowerInvariant(), Gen9 = Gen9Versions.Contains(U32(raw, 4)) };
        RpfManager.IsGen9 = a.Gen9;
        if (a.Gen9) ShaderTables();
        var data = (byte[])raw.Clone();
        void Add(string n, DrawableBase d)
        {
            if (d == null) return;
            a.Drawables.Add((n, d));
            if (d.ShaderGroup?.TextureDictionary?.Textures?.data_items is { } t) a.Textures.AddRange(t.Where(x => x != null));
        }
        switch (a.Type)
        {
            case "ytd":
                var ytd = new YtdFile(); ytd.Load(data); a.File = ytd; a.Save = ytd.Save;
                Sort(ytd.TextureDict?.TextureNameHashes?.data_items, ytd.TextureDict?.Textures?.data_items);
                a.Textures.AddRange(ytd.TextureDict?.Textures?.data_items ?? throw new Exception("no textures could be read"));
                break;
            case "ydr":
                var ydr = new YdrFile(); ydr.Load(data); a.File = ydr; a.Save = ydr.Save;
                Add(ydr.Drawable?.Name, ydr.Drawable ?? throw new Exception("no model could be read"));
                break;
            case "ydd":
                var ydd = new YddFile(); ydd.Load(data); a.File = ydd; a.Save = ydd.Save;
                if (ydd.DrawableDict == null) throw new Exception("no models could be read");
                Sort(ydd.DrawableDict.Hashes, ydd.DrawableDict.Drawables?.data_items);
                foreach (var d in ydd.DrawableDict.Drawables?.data_items ?? Array.Empty<Drawable>()) Add(d?.Name, d);
                break;
            case "yft":
                var yft = new YftFile(); yft.Load(data); a.File = yft; a.Save = yft.Save;
                var f = yft.Fragment ?? throw new Exception("no fragment could be read");
                Add(f.Drawable?.Name ?? f.Name, f.Drawable);
                foreach (var d in f.DrawableArray?.data_items ?? Array.Empty<FragDrawable>()) Add(d?.Name, d);
                foreach (var lod in new[] { f.PhysicsLODGroup?.PhysicsLOD1, f.PhysicsLODGroup?.PhysicsLOD2, f.PhysicsLODGroup?.PhysicsLOD3 })
                    foreach (var c in lod?.Children?.data_items ?? Array.Empty<FragPhysTypeChild>()) {
                        Add(c?.Drawable1?.Name, c?.Drawable1); Add(c?.Drawable2?.Name, c?.Drawable2); }
                break;
            case "ypt":
                var ypt = new YptFile(); ypt.Load(data); a.File = ypt; a.Save = ypt.Save;
                a.Textures.AddRange(ypt.PtfxList?.TextureDictionary?.Textures?.data_items ?? Array.Empty<Texture>());
                foreach (var (h, d) in ypt.DrawableDict ?? new()) Add(((MetaHash)h).ToString(), d);
                break;
            default: throw new Exception("." + a.Type + " holds no textures or models");
        }
        a.Textures = a.Textures.Distinct().ToList();
        return a;
    }

    // Short names people and texconv use; anything else keeps the engine name.
    static string FormatName(TextureFormat f) => f switch
    {
        TextureFormat.D3DFMT_DXT1 => "BC1", TextureFormat.D3DFMT_DXT3 => "BC2", TextureFormat.D3DFMT_DXT5 => "BC3", TextureFormat.D3DFMT_ATI1 =>
            "BC4",
        TextureFormat.D3DFMT_ATI2 => "BC5", TextureFormat.D3DFMT_BC7 => "BC7", TextureFormat.D3DFMT_A8R8G8B8 or TextureFormat.D3DFMT_A8B8G8R8 =>
            "RGBA",
        0 => "none", _ => f.ToString().Replace("D3DFMT_", ""),
    };

    static byte[] Pixels(Texture t) => t.Data?.FullData ?? Array.Empty<byte>();
    static string Fingerprint(byte[] d) => Convert.ToHexString(SHA256.HashData(d), 0, 8).ToLowerInvariant();

    static object Describe(Texture t) => new
    {
        name = t.Name, format = FormatName(t.Format), width = (int)t.Width, height = (int)t.Height, mips = (int)t.Levels,
        bytes = Pixels(t).Length, usage = t.Usage.ToString(), pixels = Fingerprint(Pixels(t)),
    };

    static bool SameTexture(Texture a, Texture b) => a.Name == b.Name && a.Format == b.Format && a.Width == b.Width && a.Height == b.Height
        && a.Levels == b.Levels && Pixels(a).AsSpan().SequenceEqual(Pixels(b));

    // Names of textures in a that b does not hold with the same pixels. Writers sort by name hash, so the order says nothing.
    static List<string> Missing(List<Texture> a, List<Texture> b)
    {
        var there = b.GroupBy(t => t.Name ?? "").ToDictionary(g => g.Key, g => g.ToList());
        return a.Where(t => !(there.TryGetValue(t.Name ?? "", out var same) && same.Any(x => SameTexture(t, x)))).Select(t => t.Name).ToList();
    }

    // Derived Enhanced fields are only filled when they are empty, and a Legacy file must not carry the Enhanced view block.
    static void Restamp(Texture t, bool gen9)
    {
        t.G9_BlockCount = 0; t.G9_Format = 0;
        if (gen9) return;
        t.G9_SRV = null;
        // CodeWalker takes the bytes per row of blocks for Enhanced textures; Legacy counts per row of pixels, four times less.
        if (DDSIO.GetTexture(DDSIO.GetDDSFile(t)) is { } dds) (t.Stride, t.Depth) = (dds.Stride, dds.Depth);
    }

    static string FileNameOf(string texture) =>
        string.Concat((texture ?? "unnamed").Select(c => Path.GetInvalidFileNameChars().Contains(c) ? '_' : c));
    static string NamesIn(Asset a) => string.Join(", ", a.Textures.Select(t => t.Name).Take(20));

    static object TexGet(string path, string dir, string[] only)
    {
        var a = Load(File.ReadAllBytes(path), Path.GetFileName(path));
        var wanted = only.Select(o => o.ToLowerInvariant()).ToHashSet();
        var pick = a.Textures.Where(t => wanted.Count == 0 || wanted.Contains(t.Name?.ToLowerInvariant() ?? "")).ToList();
        var absent = wanted.Except(pick.Select(t => t.Name.ToLowerInvariant())).ToList();
        if (absent.Count > 0) throw new Exception($"no texture named {string.Join(", ", absent)}; this file has {NamesIn(a)}");
        Directory.CreateDirectory(dir);
        var rows = new List<object>();
        foreach (var t in pick)
        {
            var file = Path.Combine(dir, FileNameOf(t.Name) + ".dds");
            var facts = Describe(t);
            StopAtOneBlock(t);                  // other programs refuse a DDS whose last mips are shorter than a block
            File.WriteAllBytes(file, DDSIO.GetDDSFile(t) ?? throw new Exception(t.Name + ": this texture format cannot be written as DDS"));
            rows.Add(new { texture = facts, file });
        }
        return new { ok = true, type = a.Type, edition = a.Gen9 ? "enhanced" : "legacy", textures = rows };
    }

    static object TexSet(string src, string dst, string ddsDir, string[] drop, bool gen9)
    {
        Asset a;
        if (src == "-")
        {
            if (!dst.EndsWith(".ytd", StringComparison.OrdinalIgnoreCase)) throw new Exception("only a .ytd can be made from nothing");
            var fresh = new YtdFile { TextureDict = new TextureDictionary() };
            a = new Asset { Type = "ytd", Gen9 = gen9, File = fresh, Save = fresh.Save };
        }
        else a = Load(File.ReadAllBytes(src), Path.GetFileName(src));
        var before = a.Textures.Sum(t => (long)Pixels(t).Length);
        var shape = Shape(a);
        List<string> replaced = new(), added = new(), dropped = new();

        foreach (var file in ddsDir == null ? Array.Empty<string>()
            : Directory.GetFiles(ddsDir, "*.dds").OrderBy(f => f, StringComparer.Ordinal).ToArray())
        {
            CheckDds(file);
            var made = DDSIO.GetTexture(File.ReadAllBytes(file)) ?? throw new Exception(Path.GetFileName(file) + " could not be read");
            var stem = Path.GetFileNameWithoutExtension(file);
            StopAtOneBlock(made);
            var old = a.Textures.FirstOrDefault(t => string.Equals(FileNameOf(t.Name), stem, StringComparison.OrdinalIgnoreCase));
            if (old == null)
            {
                if (a.Type != "ytd") throw new Exception($"{Path.GetFileName(src)} has no embedded texture {stem}; it has {NamesIn(a)}");
                if (stem.Any(c => c < 33 || c > 126)) throw new Exception($"texture names are plain ASCII without spaces, rename {stem}");
                made.Name = stem.ToLowerInvariant();
                made.NameHash = JenkHash.GenHash(made.Name);
                a.Textures.Add(made); added.Add(made.Name);
                continue;
            }
            old.Data = made.Data; old.Width = made.Width; old.Height = made.Height; old.Depth = made.Depth;
            old.Levels = made.Levels; old.Format = made.Format; old.Stride = made.Stride;
            Restamp(old, a.Gen9);
            replaced.Add(old.Name);
        }
        foreach (var name in drop)
        {
            if (a.Type != "ytd") throw new Exception("textures can only be removed from a .ytd: a model would lose what its material points at");
            var gone = a.Textures.FirstOrDefault(t => string.Equals(t.Name, name, StringComparison.OrdinalIgnoreCase))
                ?? throw new Exception($"no texture named {name}; this file has {NamesIn(a)}");
            a.Textures.Remove(gone); dropped.Add(gone.Name);
        }
        if (a.File is YtdFile ytd)
        {
            if (a.Textures.Count == 0) throw new Exception("a .ytd needs at least one texture");
            ytd.TextureDict.BuildFromTextureList(a.Textures.ToList());
        }

        RpfManager.IsGen9 = a.Gen9;
        var data = a.Save();
        var back = Load(data, "x." + a.Type);
        if (Shape(back) != shape) throw new Exception("the model changed while saving, nothing written");
        var broken = Missing(a.Textures, back.Textures);
        if (broken.Count > 0) throw new Exception("textures did not survive saving, nothing written: " + string.Join(", ", broken.Take(5)));
        Write(dst, data);
        return new
        {
            ok = true, output = Path.GetFullPath(dst), info = Info(dst), replaced, added, dropped, warnings = Warnings.ToArray(),
            pixel_bytes_before = before, pixel_bytes_after = back.Textures.Sum(t => (long)Pixels(t).Length),
                textures = back.Textures.Select(Describe).ToArray(),
        };
    }
}
