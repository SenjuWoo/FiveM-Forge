// Binary <-> CodeWalker XML, Legacy <-> Enhanced, and the comparisons that prove a result.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Numerics;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;
using CodeWalker.GameFiles;
using CodeWalker.Utils;

static partial class Program
{
    // ---- binary -> xml ------------------------------------------------------------------------
    static (string xml, string suggestedName) Export(byte[] data, string name, string texdir)
    {
        // FiveM resources often ship ytyp/ymap/ymf as plain XML text, and RedM files are RSC8: neither is an RSC7 file.
        if (data.Length > 4 && U32(data, 0) == 0x38435352) throw new Exception("RSC8: a Red Dead Redemption 2 asset, not GTA V");
        if (Encoding.UTF8.GetString(data, 0, Math.Min(data.Length, 200)).TrimStart('\uFEFF', ' ', '\r', '\n').StartsWith('<'))
            throw new Exception("already XML text: use it as " + name + ".xml");
        if (data.Length < 1024 && Encoding.ASCII.GetString(data).StartsWith("version https://git-lfs"))
            throw new Exception("Git LFS pointer, not the asset: run `git lfs pull` in the source repository");
        if (data.Length > 4 && Encoding.ASCII.GetString(data, 0,
            4) == "FXAP") throw new Exception("FiveM asset escrow container: encrypted, not readable");
        // Same two steps CodeWalker's explorer does for a loose file: build an entry, inflate, dispatch by extension.
        RpfFileEntry e;
        var keep = RpfManager.IsGen9;
        if (data.Length > 16 && U32(data, 0) == 0x37435352)
        {
            // The reader takes its layout from this static flag, not from the file. A gen9 file read with it off gives
            // garbage (ytd: Width 0, nonsense Format) or null (ydr) and no error, so set it from the header.
            RpfManager.IsGen9 = Gen9Versions.Contains(U32(data, 4));
            if (RpfManager.IsGen9) ShaderTables();
            e = RpfFile.CreateResourceFileEntry(ref data, 0);       // strips the 16 byte header
            data = ResourceBuilder.Decompress(data);
        }
        else e = new RpfBinaryFileEntry { FileSize = (uint)data.Length, FileUncompressedSize = (uint)data.Length };
        e.Name = name; e.NameLower = name.ToLowerInvariant();
        e.NameHash = JenkHash.GenHash(e.NameLower);
        e.ShortNameHash = JenkHash.GenHash(Path.GetFileNameWithoutExtension(e.NameLower));
        JenkIndex.Ensure(Path.GetFileNameWithoutExtension(e.NameLower));

        if (e.NameLower.EndsWith(".gxt2"))                          // not in MetaXml: CodeWalker keeps it as "0xHASH = text"
        {
            var g = new Gxt2File(); g.Load(data, e);
            return (g.ToText(), name + ".txt");
        }
        if (e.NameLower.EndsWith(".awc") && keysFrom == null && LockedBank(data))
            throw new Exception(name + " is locked as in the archives of the game: take it out with the forge, which opens it (asset rpf get, audio extract)");
        try {
        // MetaXml puts DDS files in <outputfolder>/<short name>; mirrored on import below.
        var xml = MetaXml.GetXml(e, data, out var fn, texdir ?? "");
        xml = PlainNames(xml ?? "");
        if (xml.Length == 0) throw new Exception("CodeWalker produced no XML for " + name
            + " (type not supported, or the content failed to parse)");
        if (xml.Split('\n').Count(l => l.Trim().Length > 0) < 2)
            throw new Exception("empty XML: the loader swallowed an exception and left the root object null");
        // Shader parameters without a known name are written as decimals, and a decimal is hashed as text on import.
        if (RpfManager.IsGen9 && e.NameLower.EndsWith(".ydr") && data.AsSpan().IndexOf(BitConverter.GetBytes(MorphBind)) >= 0)
        {
            var x = new XmlDocument(); x.LoadXml(xml);
            var y = new YdrFile(); y.Load(data, e as RpfResourceFileEntry);
            foreach (var (node, vb) in x.SelectNodes("//VertexBuffer").Cast<XmlElement>().Zip(Buffers(y)))
                if (vb.G9_BindFlags == MorphBind) node["Flags"].SetAttribute("value", "1024");
            xml = x.OuterXml;
        }
        xml = Regex.Replace(xml, "<Item name=\"([0-9]{7,10})\"", m =>
            uint.TryParse(m.Groups[1].Value, out var h) ? $"<Item name=\"hash_{h:X8}\"" : m.Value);
        return (xml, fn);
        } finally { RpfManager.IsGen9 = keep; }
    }

    // Names are free text, and some makers lock their models with names like %^@<#&. CodeWalker writes the name of a bone as it is, and
    // control characters have no place in XML, not even as &#x1;.
    static string PlainNames(string xml)
    {
        xml = Regex.Replace(xml, "[\\x00-\\x08\\x0B\\x0C\\x0E-\\x1F\\uFFFE\\uFFFF]|&#x(?:[0-8BCEF]|1[0-9A-F]|FFF[EF]);", "_");
        return Regex.Replace(xml, "(?<=^[ \\t]*<Name>)[^\\n]*[&<>][^\\n]*(?=</Name>\\r?\\n[ \\t]*<Tag value=)", m =>            // only bones have a Tag there
            m.Value.Replace("&", "&amp;").Replace("<", "&lt;").Replace(">", "&gt;"), RegexOptions.Multiline);
    }

    // ---- gen8 <-> gen9 ------------------------------------------------------------------------
    // Two things the XML must say differently for the other edition:
    // 1. Many published props (don-emsprops, wasabi_halloween) keep their vertices only in Data2. CodeWalker's EnsureGen9 then
    //    writes a vertex buffer full of zeros without an error. Naming the same block Data gives the right result.
    // 2. Cloth meshes use packed layouts on Legacy and the common GTAV1 on Enhanced (the Sollumz test files, made for both editions,
    //    show it): GTAV3 without and GTAV2 with a tangent. CodeWalker keeps the packed ones, and the result cannot be read. Half floats
    //    hold texture coordinates and tangents, signed bytes the normal of GTAV2, which therefore has a fourth number.
    const string Cloth3 = "Position Normal Colour0 TexCoord0", Cloth2 = Cloth3 + " Tangent";
    static string ForEdition(string xml, bool gen9)
    {
        var x = new XmlDocument();
        x.LoadXml(xml);
        foreach (XmlElement vb in x.SelectNodes("//VertexBuffer"))
        {
            if (vb["Data"] == null && vb["Data2"] is XmlElement d2)
            {
                var d = x.CreateElement("Data");
                d.InnerXml = d2.InnerXml;
                vb.ReplaceChild(d, d2);
            }
            if (vb["Layout"] is not XmlElement layout) continue;
            string type = layout.GetAttribute("type"), has = string.Join(" ", layout.ChildNodes.OfType<XmlElement>().Select(e => e.Name));
            void Rows(string newType, Func<string[], IEnumerable<string>> row)
            {
                layout.SetAttribute("type", newType);
                foreach (var name in new[] { "Data", "Data2" })
                    if (vb[name] is XmlElement e) e.InnerText = string.Join("\n",
                        e.InnerText.Split('\n').Select(l => l.Split((char[])null, StringSplitOptions.RemoveEmptyEntries)).Where(t =>
                            t.Length > 0).Select(t => string.Join(" ", row(t))));
            }
            if (gen9 && type != "GTAV1")
            {
                if (type == "GTAV3") Rows("GTAV1", t => t);
                else if (type == "GTAV2" && has == Cloth2) Rows("GTAV1", t => t.Where((_, i) => i != 6));
                else throw new Exception("vertex layout " + type + " has no known Enhanced form");
            }
            else if (!gen9 && type == "GTAV1" && vb.SelectSingleNode("ancestor::Cloths") != null)
            {
                if (has == Cloth3) Rows("GTAV3", t => t.Select((v, i) => i < 10 ? v : AsHalf(v)));
                else if (has == Cloth2) Rows("GTAV2", t =>
                    t.Select((v, i) => i < 3 || i is > 5 and < 10 ? v : i < 6 ? AsByte(v) + (i == 5 ? " 0" : "") : AsHalf(v)));
            }
        }
        foreach (XmlElement shader in x.SelectNodes("//Shaders/Item")) ShaderForEdition(shader, gen9);
        return x.OuterXml;
    }

    // Enhanced shaders have a fixed list of values. One that the Legacy file left out is written as 0, where the game's default can be 1
    // (HardAlphaBlend in most of them): gen9-defaults.json holds the defaults, taken from szio's shader tables (MIT).
    // The other way round, slots that only exist on Enhanced must not end up in a Legacy file.
    static Dictionary<uint, Dictionary<string, float[]>> shaderDefaults;
    static void ShaderTables()
    {
        if (shaderDefaults != null) return;
        using var file = typeof(Program).Assembly.GetManifestResourceStream("gen9-defaults.json");
        shaderDefaults = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, Dictionary<string,
            float[]>>>(file).ToDictionary(k => JenkHash.GenHash(k.Key), k => k.Value);
        GameFileCache.EnsureShadersGen9ConversionData();
        foreach (var d in GameFileCache.ShadersGen9ConversionData.Values)
            if (d.ParamInfos.Any(p => p.Name.Hash == EnvironmentTex2D)
                && d.ParamsMapGen9ToLegacy.TryAdd(EnvironmentTex2D,
                    EnvironmentSampler)) d.ParamsMapLegacyToGen9[EnvironmentSampler] = EnvironmentTex2D;
    }
    // CodeWalker's table knows this slot only by its hash, so reflections were dropped. Names as in szio's texture name table.
    static readonly MetaHash EnvironmentTex2D = 0x6572309A, EnvironmentSampler = JenkHash.GenHash("environmentsampler");

    static void ShaderForEdition(XmlElement shader, bool gen9)
    {
        ShaderTables();
        if (shader["Name"] == null || shader["Parameters"] is not XmlElement list) return;
        uint NameHash(string text) => (uint)XmlName(text.StartsWith("hash_") ? text : text.ToLowerInvariant());
        var name = NameHash(shader["Name"].InnerText);
        var items = list.ChildNodes.OfType<XmlElement>().ToDictionary(e => e, e => NameHash(e.GetAttribute("name")));
        if (!GameFileCache.ShadersGen9ConversionData.TryGetValue(name, out var table))
        {
            if (gen9)
                Warnings.Add($"shader {shader["Name"].InnerText} is not in the Enhanced shader table: "
                    + "the material will have no values or textures");
            return;
        }
        if (!gen9)
        {
            foreach (var (item, hash) in items)
                if (table.ParamInfos.Any(p => p.Name.Hash == hash && p.Type is (ShaderParamTypeG9.Texture or ShaderParamTypeG9.CBuffer))
                    && !table.ParamsMapGen9ToLegacy.ContainsKey(hash)) list.RemoveChild(item);
            return;
        }
        foreach (var (param, v) in shaderDefaults.GetValueOrDefault(name) ?? new())
        {
            if (items.ContainsValue(JenkHash.GenHash(param.ToLowerInvariant()))) continue;
            var e = shader.OwnerDocument.CreateElement("Item");
            e.SetAttribute("name", param); e.SetAttribute("type", "Vector");
            for (int i = 0; i < 4; i++) e.SetAttribute("xyzw"[i].ToString(), (i < v.Length ? v[i] : 0).ToString("R"));
            list.AppendChild(e);
        }
    }

    static string AsHalf(string v) => ((float)(Half)float.Parse(v)).ToString("R");
    static string AsByte(string v) => (MathF.Round(Math.Clamp(float.Parse(v), -1f, 1f) * 127f) / 127f).ToString("R");

    // Vertex buffers of face morph targets carry the flag 1024 on Legacy and other bind flags on Enhanced (seen by ragekit in the game's
    // files); CodeWalker knows both fields and does not connect them.
    const uint MorphBind = 0x00586409;
    static List<VertexBuffer> Buffers(YdrFile y) => y.Drawable.AllModels.SelectMany(m => m.Geometries).Select(g => g.VertexBuffer).ToList();

    // Load + Save with the flag flipped looks right but is not: tested on 2026-12-24 it wrote unreadable files for every
    // gen9->gen8 ydr/yft and every gen8->gen9 yft. Going through XML (which has no edition) read back identical for all.
    // A ytd holds only textures: there the flip is exact, and it skips writing every texture to disk.
    static object Regen(string src, string dst, string to)
    {
        if (to != "gen8" && to != "gen9") throw new Exception("--to gen8|gen9");
        var ext = Path.GetExtension(src).ToLowerInvariant();
        if (!new[] { ".ytd", ".ydr", ".ydd", ".yft", ".ypt" }.Contains(ext)) throw new Exception(ext + " has one layout for both editions: copy it");
        var name = Path.GetFileName(src);
        var input = File.ReadAllBytes(src);
        var before = Load(input, name);
        var trimmed = before.Textures.Where(StopAtOneBlock).ToList();
        byte[] data; var lost = new List<string>(); var changed = new List<string>();
        if (ext == ".ytd")
        {
            foreach (var t in before.Textures) Restamp(t, to == "gen9");
            RpfManager.IsGen9 = to == "gen9";
            data = before.Save();
        }
        else (data, lost, changed) = InTemp(tmp =>
        {
            var xml = ForEdition(Export(input, name, tmp).xml, to == "gen9");
            foreach (var t in trimmed)
                foreach (var f in Directory.GetFiles(tmp, t.Name + ".dds", SearchOption.AllDirectories)) File.WriteAllBytes(f, DDSIO.GetDDSFile(t));
            RpfManager.IsGen9 = to == "gen9";
            var made = Import(name + ".xml", tmp, xml, out _, out _);
            var (gone, other) = Diff(xml, Export((byte[])made.Clone(), name, tmp).xml);
            return (made, gone, other);
        });
        var bent = changed.Where(c => Regex.IsMatch(c, "(VertexBuffer|IndexBuffer)[^:]*:")).ToList();
        if (bent.Count > 0) throw new Exception("geometry would change, nothing written: " + bent[0]);
        var after = Load(data, name);
        var broken = Missing(before.Textures, after.Textures);
        var odd = before.Textures.Where(t => broken.Contains(t.Name) && t.Levels > 1 && (!Pow2(t.Width) || !Pow2(t.Height))).Select(t =>
            $"{t.Name} is {t.Width}x{t.Height}").ToList();
        if (odd.Count > 0) throw new Exception("nothing written: textures with mips must have sides that are a power of two, "
            + string.Join(", ", odd.Take(5)));
        if (broken.Count > 0) throw new Exception("textures would change, nothing written: " + string.Join(", ", broken.Take(5)));
        Write(dst, data);
        return new { ok = true, info = Info(dst), lost, changed_count = changed.Count, changed = changed.Take(10),
            mips_trimmed = trimmed.Select(t => t.Name), warnings = Warnings.Distinct().ToArray() };
    }

    // Legacy files store mip levels below 4 px in less than one compression block, Enhanced wants the whole block: the same chain has
    // two sizes. Retail chains stop at 4 px, so end the chain there. Returns true when it was longer.
    static bool Pow2(int n) => n > 0 && (n & n - 1) == 0;
    static bool StopAtOneBlock(Texture t)
    {
        var bc = FormatName(t.Format)[..2] == "BC";
        int keep = 1, size = 0, least = bc ? 4 : 1, unit = FormatName(t.Format) is "BC1" or "BC4" ? 8 : 16;
        while (keep < t.Levels && Math.Min(t.Width, t.Height) >> keep >= least) keep++;
        if (keep == t.Levels) return false;
        for (int i = 0; i < keep; i++) size += bc ? Math.Max(1, (t.Width >> i) + 3 >> 2) * Math.Max(1, (t.Height >> i) + 3 >> 2) * unit
            : t.Stride * t.Height >> 2 * i;
        if (size > Pixels(t).Length) return false;
        t.Levels = (byte)keep;
        t.Data.FullData = t.Data.FullData[..size];
        return true;
    }

    // ---- schema -------------------------------------------------------------------------------
    static object Schema(string name)
    {
        var known = Enum.GetValues<MetaName>().Distinct().Select(n => (n, MetaTypes.GetStructureInfo(n))).Where(t => t.Item2 != null).ToList();
        if (name == null) return known.Select(t => t.n.ToString()).OrderBy(x => x).ToArray();
        var si = known.FirstOrDefault(t => t.n.ToString() == name).Item2 ?? throw new Exception("no such meta structure: " + name);
        var fields = new List<object>(); MetaStructureEntryInfo_s el = default;
        foreach (var en in si.Entries)
        {
            if ((uint)en.EntryNameHash == 0x100) { el = en; continue; }   // ARRAYINFO: element type of the next Array field
            var isArr = en.DataType is MetaStructureEntryDataType.Array or MetaStructureEntryDataType.ArrayOfBytes
                or MetaStructureEntryDataType.ArrayOfChars;
            fields.Add(new { name = en.EntryNameHash.ToString(), type = en.DataType.ToString(), offset = en.DataOffset,
                of = isArr ? el.DataType.ToString() : null, refers_to = (isArr ? el.ReferenceKey : en.ReferenceKey) is var k && (uint)k > 256
                    ? k.ToString() : null });
        }
        return new { structure = name, size = si.StructureSize, fields };
    }

    static object ToXml(string src, string dst, string texdir)
    {
        texdir ??= Path.GetDirectoryName(Path.GetFullPath(dst));
        var raw = File.ReadAllBytes(src);
        var (xml, fn) = Export(raw, Path.GetFileName(src), texdir);
        var folder = Path.Combine(texdir, Path.GetFileNameWithoutExtension(src));
        if (Directory.Exists(folder) && Path.GetExtension(src).ToLowerInvariant() is ".ytd" or ".ydr" or ".ydd" or ".yft" or ".ypt")
            foreach (var t in Load(raw, Path.GetFileName(src)).Textures.Where(StopAtOneBlock))      // see TexGet
                if (File.Exists(Path.Combine(folder, t.Name + ".dds"))) File.WriteAllBytes(Path.Combine(folder, t.Name + ".dds"),
                    DDSIO.GetDDSFile(t));
        File.WriteAllText(dst, xml, new UTF8Encoding(false));
        var unresolved = Regex.Matches(xml, "hash_[0-9A-Fa-f]{8}").Select(m => m.Value)
            .Concat(Regex.Matches(xml, "(?<=<(?:Name|FileName)>|name=\")[0-9]{7,10}(?=<|\")").Select(m => m.Value)).Distinct().ToArray();
                // some writers fall back to decimal
        return new { ok = true, output = Path.GetFullPath(dst), codewalker_name = fn, bytes = new FileInfo(dst).Length,
            unresolved_hashes = unresolved.Length, unresolved = unresolved.Take(20) };
    }

    // ---- xml -> binary ------------------------------------------------------------------------
    // The game finds a model in a dictionary by halving its list of hashes. CodeWalker sorts textures, and writes models as they come.
    static void SortModels(XmlDocument doc)
    {
        foreach (XmlElement list in doc.SelectNodes("//DrawableDictionary"))
            foreach (var item in list.ChildNodes.OfType<XmlElement>().Where(e => e.Name == "Item")
                .OrderBy(e => (uint)XmlMeta.GetHash(e["Name"]?.InnerText ?? "")).ToList()) list.AppendChild(item);
    }

    static byte[] Import(string src, string texdir, string xmlText, out MetaFormat fmt, out string trimmed, List<string> repair = null)
    {
        var name = Path.GetFileName(src).ToLowerInvariant();
        if (name.EndsWith(".gxt2.txt")) {
            fmt = MetaFormat.XML; trimmed = Path.GetFileName(src)[..^4]; return Gxt2File.FromText(xmlText ?? File.ReadAllText(src)).Save(); }
        fmt = XmlMeta.GetXMLFormat(name, out int trim);             // decides by file name: a.ytd.xml, a.ymt.pso.xml, a.ymt.rbf.xml ...
        if (fmt == MetaFormat.XML) throw new Exception("not an XML export name (need <asset>.<ext>.xml): " + name);
        trimmed = Path.GetFileName(src)[..^trim];
        var doc = new XmlDocument();
        doc.LoadXml((xmlText ?? File.ReadAllText(src)).TrimStart('\uFEFF'));
        SortModels(doc);
        if (fmt == MetaFormat.RSC)
        {
            var wrong = new List<string>();
            CheckMeta(doc.DocumentElement, XmlName(doc.DocumentElement.Name), doc.DocumentElement.Name, wrong, repair != null);
            if (wrong.Count > 0 && repair == null) throw new Exception("bad XML: " + string.Join("; ", wrong.Take(5))
                + (wrong.Count > 5 ? $"; and {wrong.Count - 5} more" : ""));
            repair?.AddRange(wrong);
        }
        // CodeWalker looks for DDS files in a folder named like the asset without its last extension.
        var fpathin = Path.Combine(texdir ?? Path.GetDirectoryName(Path.GetFullPath(src)), Path.GetFileNameWithoutExtension(trimmed));
        foreach (XmlNode n in doc.SelectNodes("//FileName"))
            if (n.InnerText.EndsWith(".dds", StringComparison.OrdinalIgnoreCase)) CheckDds(Path.Combine(fpathin, n.InnerText));
        byte[] data;
        if (fmt == MetaFormat.Ydr && RpfManager.IsGen9 && doc.SelectSingleNode("//VertexBuffer/Flags[@value='1024']") != null)
        {
            var y = XmlYdr.GetYdr(doc, fpathin);
            foreach (var vb in Buffers(y)) if (vb.Flags == 1024) vb.G9_BindFlags = MorphBind;
            data = y.Save();
        }
        else data = XmlMeta.GetData(doc, fmt, fpathin);
        if (data == null || data.Length == 0) throw new Exception("import produced nothing: wrong root element for " + XmlMeta.GetXMLFormatName(fmt)
            + "?");
        return data;
    }

    static MetaName XmlName(string s) =>
        (MetaName)(s.StartsWith("hash_") && uint.TryParse(s.AsSpan(5), NumberStyles.HexNumber, null, out var h) ? h : JenkHash.GenHash(s));

    // A field without its attribute ends in a bare NullReferenceException inside CodeWalker: name the field first.
    // With repair the value becomes 0, which is what the game's own XML reader falls back to for a number it does not find.
    static void CheckMeta(XmlElement node, MetaName type, string path, List<string> wrong, bool repair)
    {
        var info = MetaTypes.GetStructureInfo(type);
        if (info == null) return;
        MetaStructureEntryInfo_s item = default;
        foreach (var entry in info.Entries)
        {
            if ((uint)entry.EntryNameHash == 0x100) { item = entry; continue; }
            var c = node.ChildNodes.OfType<XmlElement>().FirstOrDefault(n => XmlName(n.Name) == entry.EntryNameHash);
            if (c == null) continue;
            var at = path + "/" + c.Name;
            void Need(params string[] names)
            {
                foreach (var n in names)
                {
                    var v = c.GetAttribute(n);
                    if (v == "true" || v == "false" || double.TryParse(v, NumberStyles.Float, CultureInfo.InvariantCulture, out _)
                        || (v.StartsWith("0x") && c.Name == "color")) continue;
                    wrong.Add($"{at} needs {n}=\"<number>\"" + (v.Length > 0 ? $", it has \"{Cut(v)}\"" : ""));
                    if (repair) c.SetAttribute(n, "0");
                }
            }
            switch (entry.DataType)
            {
                case MetaStructureEntryDataType.Float_XYZ: Need("x", "y", "z"); break;
                case MetaStructureEntryDataType.Float_XYZW: Need("x", "y", "z", "w"); break;
                case MetaStructureEntryDataType.Float: case MetaStructureEntryDataType.Boolean: case MetaStructureEntryDataType.ByteEnum:
                case MetaStructureEntryDataType.SignedByte: case MetaStructureEntryDataType.SignedInt: case MetaStructureEntryDataType.SignedShort:
                case MetaStructureEntryDataType.UnsignedByte:
                case MetaStructureEntryDataType.UnsignedInt:
                case MetaStructureEntryDataType.UnsignedShort:
                    Need("value"); break;
                case MetaStructureEntryDataType.Structure: CheckMeta(c, entry.ReferenceKey, at, wrong, repair); break;
                case MetaStructureEntryDataType.Array
                    when item.DataType is MetaStructureEntryDataType.Structure or MetaStructureEntryDataType.StructurePointer:
                    int i = 0;
                    foreach (var k in c.ChildNodes.OfType<XmlElement>())
                    {
                        var where = $"{at}/Item[{i++}]";
                        if (item.DataType == MetaStructureEntryDataType.Structure) CheckMeta(k, item.ReferenceKey, where, wrong, repair);
                        else if (k.HasAttribute("type")) CheckMeta(k, XmlName(k.GetAttribute("type")), where, wrong, repair);
                        else wrong.Add(where + " needs type=\"<structure>\"");
                    }
                    break;
            }
        }
    }

    // CodeWalker maps only these DXGI formats; anything else (every *_SRGB, BC6H, 16-bit float) is written as Format 0 without an error.
    static readonly HashSet<uint> DxgiOk = new() { 28, 61, 65, 71, 74, 77, 80, 83, 86, 87, 88, 98 };
    static void CheckDds(string path)
    {
        if (!File.Exists(path)) throw new Exception("texture not found (expected in a folder named like the asset): " + path);
        var d = File.ReadAllBytes(path);
        if (d.Length < 128 || U32(d, 0) != 0x20534444) throw new Exception("not a DDS file: " + path);
        uint h = U32(d, 12), w = U32(d, 16), mips = Math.Max(1, U32(d, 28));
        if (Encoding.ASCII.GetString(d, 84, 4) == "DX10" && !DxgiOk.Contains(U32(d, 128)))
            throw new Exception($"DXGI format {U32(d, 128)} has no GTA V texture format (use the *_UNORM variant, not *_SRGB): {path}");
        if (!BitOperations.IsPow2(w) || !BitOperations.IsPow2(h)) Warnings.Add($"{Path.GetFileName(path)}: {w}x{h} is not a power of two");
        int want = Math.Max(1, BitOperations.Log2(Math.Min(w, h)) - 1);
        if (mips > 1 && mips != want) Warnings.Add($"{Path.GetFileName(path)}: {mips} mips, retail files use {want} (short side stops at 4)");
        if (mips == 1 && want > 1) Warnings.Add($"{Path.GetFileName(path)}: no mip chain (shimmers at distance; fine for script_rt and badges)");
    }

    // DDS files whose last mips are below 4 px cost Enhanced its texture (see StopAtOneBlock): import shortened copies of those.
    static string WholeBlocks(string src, string texdir, string tmp)
    {
        texdir ??= Path.GetDirectoryName(Path.GetFullPath(src));
        var stem = Regex.Replace(Path.GetFileName(src), @"\.\w+(\.pso|\.rbf)?\.xml$", "", RegexOptions.IgnoreCase);
        var folder = Path.Combine(texdir, stem);
        if (!Directory.Exists(folder)) return texdir;
        bool any = false;
        foreach (var file in Directory.GetFiles(folder, "*.dds", SearchOption.AllDirectories))
        {
            var copy = Path.Combine(tmp, stem, Path.GetRelativePath(folder, file));
            Directory.CreateDirectory(Path.GetDirectoryName(copy));
            Texture t = null;
            try { t = DDSIO.GetTexture(File.ReadAllBytes(file)); } catch { }       // CheckDds names what is wrong with it
            if (t != null && StopAtOneBlock(t)) { File.WriteAllBytes(copy, DDSIO.GetDDSFile(t)); any = true; }
            else File.Copy(file, copy);
        }
        return any ? tmp : texdir;
    }

    static object ToBin(string src, string dst, string texdir)
    {
        var srcXml = File.ReadAllText(src);
        if (RpfManager.IsGen9 && srcXml.Contains("<Shaders>")) srcXml = ForEdition(srcXml.TrimStart('\uFEFF'), true);
        var (data, fmt, assetName) = InTemp(tmp =>
        {
            var made = Import(src, WholeBlocks(src, texdir, tmp), srcXml, out var f, out var n);
            return (made, f, n);
        });
        Write(dst, data);
        // Unknown element names are skipped in silence on import, so read the result back and name what did not survive.
        var lost = new List<string>();
        if (srcXml.TrimStart('\uFEFF').StartsWith('<'))
        {
            var tmp = Directory.CreateTempSubdirectory("rage_").FullName;
            try { lost = Diff(srcXml, Export((byte[])data.Clone(), assetName, tmp).xml).Item1; }
            finally { Directory.Delete(tmp, true); }
        }
        return new { ok = true, output = Path.GetFullPath(dst), format = fmt.ToString(), info = Info(dst), warnings = Warnings, not_imported = lost };
    }

    // ---- proof --------------------------------------------------------------------------------
    // xml -> bin -> xml2 -> bin2 -> xml3. Stable means xml2 == xml3 and the inflated payloads match.
    // CodeWalker ignores element names it does not know, so also report leaf paths lost between xml and xml2.
    static object RoundTrip(string src, string texdir)
    {
        texdir ??= Path.GetDirectoryName(Path.GetFullPath(src));
        var bin1 = Import(src, texdir, null, out var fmt, out var assetName);
        var tmp = Path.Combine(Path.GetTempPath(), "rage_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(tmp);
        try
        {
            var (xml2, _) = Export((byte[])bin1.Clone(), assetName, tmp);
            var bin2 = Import(src, tmp, xml2, out _, out _);
            var (xml3, _) = Export((byte[])bin2.Clone(), assetName, tmp);
            var binPath = Path.Combine(tmp, assetName);
            File.WriteAllBytes(binPath, bin1);
            var srcXml = File.ReadAllText(src);
            var (lost, changed) = srcXml.TrimStart('\uFEFF').StartsWith("<") ? Diff(srcXml, xml2) : (new List<string>(), new List<string>());
            return new
            {
                ok = true, format = fmt.ToString(), asset = assetName, info = Info(binPath),
                xml_stable = xml2 == xml3, payload_stable = Payload(bin1).AsSpan().SequenceEqual(Payload(bin2)),
                lost_count = lost.Count, lost = lost.Take(15), changed_count = changed.Count, changed = changed.Take(15),
            };
        }
        finally { Directory.Delete(tmp, true); }
    }

    static byte[] Payload(byte[] d) => U32(d, 0) == 0x37435352 ? ResourceBuilder.Decompress(d[16..]) : d;

    static (List<string>, List<string>) Diff(string x1, string x2)
    {
        var a = Leaves(x1); var b = Leaves(x2);
        var lost = new List<string>(); var changed = new List<string>();
        foreach (var (k, v) in a)
            if (!b.TryGetValue(k, out var w)) { if (v.Length > 0) lost.Add(k + " = " + Cut(v)); }
            else if (!Same(v, w)) changed.Add(k + ": " + Cut(v) + " -> " + Cut(w));
        return (lost, changed);
    }
    static string Cut(string s) => s.Length > 60 ? s[..60] + "..." : s;

    static Dictionary<string, string> Leaves(string xml)
    {
        var doc = new XmlDocument(); doc.LoadXml(xml.TrimStart('\uFEFF'));
        SortModels(doc);
        var r = new Dictionary<string, string>();
        void Walk(XmlNode n, string path)
        {
            foreach (XmlAttribute at in n.Attributes) if (at.Name != "itemType" && at.Name != "content") r[path + "@" + at.Name] = at.Value.Trim();
            var kids = n.ChildNodes.OfType<XmlElement>().ToList();
            if (n.Name == "corners")                                // written "x y z" per line, read back as <Item>x, y, z, 0</Item>
            {
                var rows = kids.Count > 0 ? kids.Select(k => k.InnerText) : n.InnerText.Split('\n').Where(l => l.Trim().Length > 0);
                r[path] = string.Join(" ", rows.SelectMany(l => Regex.Split(l.Trim(), @"[\s,]+").Take(3)));
                return;
            }
            if (kids.Count == 0) { r[path] = Regex.Replace(n.InnerText, @"\s+", " ").Trim(); return; }
            var seen = new Dictionary<string, int>();
            foreach (var k in kids) { if (k.Name == "Item" && k.HasAttribute("name")) {
                Walk(k, path + "/Item[" + k.GetAttribute("name") + "]"); continue; } var i = seen[k.Name] = seen.GetValueOrDefault(k.Name, -1) + 1;
                    Walk(k, path + "/" + k.Name + (i > 0 || k.Name == "Item" ? "[" + i + "]" : "")); }
        }
        Walk(doc.DocumentElement, doc.DocumentElement.Name);
        return r;
    }

    static bool Same(string a, string b)
    {
        if (string.Equals(a, b, StringComparison.OrdinalIgnoreCase)) return true;
        string[] ta = Regex.Split(a, @"[\s,]+"), tb = Regex.Split(b, @"[\s,]+");
        if (ta.Length != tb.Length) return false;
        for (int i = 0; i < ta.Length; i++)
        {
            if (string.Equals(ta[i], tb[i], StringComparison.OrdinalIgnoreCase)) continue;
            if (HashOf(ta[i]) == HashOf(tb[i]) && HashOf(ta[i]) != 0) continue;
            if (!float.TryParse(ta[i], out var fa) || !float.TryParse(tb[i], out var fb)) return false;
            if (Math.Abs(fa - fb) > 1e-4f * Math.Max(1f, Math.Abs(fa))) return false;
        }
        return true;
    }
    static uint HashOf(string s) => s.StartsWith("hash_") && uint.TryParse(s.AsSpan(5), NumberStyles.HexNumber, null, out var h) ? h
        : float.TryParse(s, out _) ? 0 : JenkHash.GenHash(s.ToLowerInvariant());
}
