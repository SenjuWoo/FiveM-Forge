// One archive of the user's own game as rows of names, for `fivemforge vanilla index`. The archive is opened for reading only, nothing
// is extracted, and no pixel or vertex is read: of a texture dictionary only the first pages, which hold names and sizes.
//
// The result is gzipped, one JSON array per line:
//   ["f", path, kind, memory]                                             every file; memory = virtual + physical bytes, 0 for no resource
//   ["a", path of the ytyp, hash, kind, flags, lod, txd, drawables, physics, [6 numbers of the box]]
//   ["t", path of the ytd, name, width, height, format, mips]
//   ["m", path, text]                                                     metas that define names, binary ones as XML
//   ["n", name, name, ...]                                                names the game's sound files carry
//   ["e", path, message]                                                  could not be read
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using CodeWalker.GameFiles;

static partial class Program
{
    static readonly Regex Metas = new(@"^(vehicles|handling|carcols|carvariations|peds|dlclist|vehiclelayouts\w*|weapon\w*)\.(meta|xml|ymt)$");

    static object GameScan(string path, string target, string game)
    {
        var problems = new List<string>();
        var top = OpenRpf(path, game, problems);
        long length = new FileInfo(path).Length;
        int files = 0, archetypes = 0, textures = 0, failed = 0;
        var part = target + ".part";
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(target)));
        using (var stream = File.OpenRead(path))
        using (var text = new StreamWriter(new GZipStream(File.Create(part), CompressionLevel.Fastest), new UTF8Encoding(false)))
        {
            void Row(params object[] row) => text.Write(Json(row) + "\n");
            foreach (var r in Nested(top))
                foreach (var e in (r.AllEntries ?? new()).OfType<RpfFileEntry>())
                {
                    var p = Inside(e.Path, top);
                    var ext = Path.GetExtension(e.NameLower);
                    var x = e as RpfResourceFileEntry;
                    if (ext == ".rpf") continue;
                    files++;
                    Row("f", p, ext.TrimStart('.'), x == null ? 0 : (long)x.SystemFlags.Size + x.GraphicsFlags.Size);
                    try
                    {
                        if (ext is not (".ytd" or ".ytyp" or ".nametable") && !Metas.IsMatch(e.NameLower)) continue;
                        if (CutOff(r, e, length)) throw new Exception("its data lies beyond the end of the archive");
                        if (ext == ".ytd" && x != null)
                            foreach (var t in DictionaryNames(stream, r.StartPos + e.FileOffset * 512L + 16, (int)x.SystemFlags.Size))
                            {
                                textures++;
                                Row("t", p, t.name, t.width, t.height, t.format, t.mips);
                            }
                        else if (ext == ".ytyp")
                            foreach (var a in TypesOf(r, e))
                            {
                                archetypes++;
                                var b = a._BaseArchetypeDef;
                                Row("a", p, (uint)b.name, a is MloArchetype ? "mlo" : a is TimeArchetype ? "time" : "base", b.flags, Math.Round(b.lodDist, 1),
                                    (uint)b.textureDictionary, (uint)b.drawableDictionary, (uint)b.physicsDictionary,
                                    V(b.bbMin).Concat(V(b.bbMax)).Select(v => Math.Round(v, 2)).ToArray());
                            }
                        else if (ext == ".nametable")
                            Row(Encoding.ASCII.GetString(Body(r, e)).Split('\0', StringSplitOptions.RemoveEmptyEntries).Prepend("n").ToArray<object>());
                        else if (Metas.IsMatch(e.NameLower))
                        {
                            var data = Body(r, e);
                            Row("m", p, KindOf(data) == "XML text" ? Encoding.UTF8.GetString(data) : Export(data, e.NameLower, null).xml);
                        }
                    }
                    catch (Exception ex) { failed++; Row("e", p, ex.Message.ReplaceLineEndings(" ")); }
                }
        }
        File.Move(part, target, true);
        return new { ok = true, archive = Path.GetFileName(path), files, archetypes, textures, failed, problems = Problems(problems) };
    }

    static byte[] Body(RpfFile r, RpfFileEntry e)
    {
        r.LastException = null;
        var data = r.ExtractFile(e);
        if (r.LastException != null) throw new Exception(r.LastException.Message);
        return data ?? throw new Exception("could not be read");
    }

    static Archetype[] TypesOf(RpfFile r, RpfFileEntry e)
    {
        var y = new YtypFile();
        y.Load(Body(r, e), e);
        return y.AllArchetypes ?? Array.Empty<Archetype>();
    }

    // Names, sizes and formats of a Legacy texture dictionary, from its virtual pages alone.
    static IEnumerable<(string name, int width, int height, string format, int mips)> DictionaryNames(FileStream file, long at, int size)
    {
        var d = new byte[size];
        file.Position = at;
        using (var z = new DeflateStream(file, CompressionMode.Decompress, true)) z.ReadAtLeast(d, size, false);
        int Offset(int field) => (int)(BitConverter.ToUInt64(d, field) & 0xFFFFFFF);
        int list = Offset(0x30), count = BitConverter.ToUInt16(d, 0x38);
        for (int i = 0; i < count; i++)
        {
            int t = Offset(list + i * 8), name = Offset(t + 0x28), end = Array.IndexOf(d, (byte)0, name);
            yield return (Encoding.Latin1.GetString(d, name, end - name), BitConverter.ToUInt16(d, t + 0x50), BitConverter.ToUInt16(d, t + 0x52),
                ((TextureFormat)U32(d, t + 0x58)).ToString().Replace("D3DFMT_", ""), d[t + 0x5D]);
        }
    }
}
