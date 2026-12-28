// What a game file contains, as plain facts. No judgement here: `fivemforge asset check` compares the facts with the rules.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Xml;
using CodeWalker.GameFiles;
using SharpDX;

static partial class Program
{
    static object Inspect(string path)
    {
        var raw = File.ReadAllBytes(path);
        var name = Path.GetFileName(path);
        // Published ytyp and ymap files are often XML text, sometimes under the binary name. Import them to get the same answer.
        if (raw.Length > 0 && KindOf(raw) == "XML text")
        {
            var asset = name.EndsWith(".xml", StringComparison.OrdinalIgnoreCase) ? name[..^4] : name;
            foreach (var part in new[] { ".pso", ".rbf" }) if (asset.EndsWith(part, StringComparison.OrdinalIgnoreCase)) asset = asset[..^4];
            var xml = Encoding.UTF8.GetString(raw);
            foreach (var s in Leaves(xml).Values.Where(v => v.Length is > 0 and < 80 && !v.Contains(' '))) {
                JenkIndex.Ensure(s); JenkIndex.Ensure(s.ToLowerInvariant()); }
            var wrong = new List<string>();
            var made = Import(name.EndsWith(".xml", StringComparison.OrdinalIgnoreCase) ? path : path
                + (name.EndsWith(".ymf", StringComparison.OrdinalIgnoreCase) ? ".pso.xml" : ".xml"), Path.GetDirectoryName(Path.GetFullPath(path)),
                    xml, out _, out _, wrong);
            var facts = Contents(made, asset, "xml text", raw.Length);
            if (wrong.Count > 0) facts["xml_problems"] = wrong;
            return facts;
        }
        return Contents(raw, name, null, raw.Length);
    }

    static Dictionary<string, object> Contents(byte[] raw, string name, string storedAs, int size)
    {
        var o = new Dictionary<string, object> {
            ["ok"] = true, ["file"] = name, ["type"] = Path.GetExtension(name).TrimStart('.').ToLowerInvariant(), ["bytes"] = size };
        if (storedAs != null) o["stored_as"] = storedAs;
        if (raw.Length < 16 || U32(raw, 0) != RSC7)
        {
            o["kind"] = KindOf(raw);
            if (name.EndsWith(".awc", StringComparison.OrdinalIgnoreCase)) Audio(raw, name, o);
            return o;
        }
        uint ver = U32(raw, 4);
        var type = (string)o["type"];
        o["version"] = ver;
        o["edition"] = type is "ytd" or "ydr" or "ydd" or "yft" or "ypt" ? (Gen9Versions.Contains(ver) ? "enhanced" : "legacy") : "both";
        o["virtual_bytes"] = (long)new RpfResourcePageFlags(U32(raw, 8)).Size;
        o["physical_bytes"] = (long)new RpfResourcePageFlags(U32(raw, 12)).Size;
        switch (type)
        {
            case "ytd": case "ydr": case "ydd": case "yft": case "ypt":
                var a = Load(raw, name);
                o["textures"] = a.Textures.Select(Describe).ToArray();
                if (type != "ytd") o["models"] = a.Drawables.Select(d => Model(d.name, d.d)).ToArray();
                if (a.File is YftFile yft) Fragment(yft.Fragment, o);
                break;
            case "ybn":
                var ybn = new YbnFile(); ybn.Load((byte[])raw.Clone());
                o["collision"] = Collision(ybn.Bounds ?? throw new Exception("no collision could be read"));
                break;
            case "ytyp": Archetypes(raw, name, o); break;
            case "ymap": Placements(raw, name, o); break;
            case "ycd": Clips(raw, name, o); break;
        }
        return o;
    }

    // ---- models -------------------------------------------------------------------------------
    static readonly string[] Semantics = Enum.GetNames<VertexSemantics>();
    static double[] V(Vector3 v) => new double[] { Math.Round(v.X, 4), Math.Round(v.Y, 4), Math.Round(v.Z, 4) };
    static VertexData Vertices(DrawableGeometry g) => g.VertexBuffer?.Data1 ?? g.VertexBuffer?.Data2 ?? g.VertexData;

    static IEnumerable<(string lod, float dist, DrawableModel[] models)> Lods(DrawableBase d) => new[]
    {
        ("high", d.LodDistHigh, d.DrawableModels?.High), ("medium", d.LodDistMed, d.DrawableModels?.Med),
        ("low", d.LodDistLow, d.DrawableModels?.Low), ("very_low", d.LodDistVlow, d.DrawableModels?.VLow),
    };

    static object Model(string name, DrawableBase d)
    {
        var own = d.ShaderGroup?.TextureDictionary?.Textures?.data_items?.Where(t => t != null).Select(t =>
            t.Name?.ToLowerInvariant()).ToHashSet() ?? new();
        var materials = (d.ShaderGroup?.Shaders?.data_items ?? Array.Empty<ShaderFX>()).Where(s => s != null).Select(s =>
        {
            JenkIndex.Ensure(s.Name + ".sps");
            var samplers = new Dictionary<string, string>();
            var list = s.ParametersList;
            for (int i = 0; i < (list?.Parameters?.Length ?? 0); i++)
                if (list.Parameters[i].DataType == 0 && list.Parameters[i].Data is TextureBase { Name: { Length: > 0 } texture })
                    samplers[((ShaderParamNames)(uint)list.Hashes[i]).ToString()] = texture;
            return new
            {
                shader = s.Name.ToString(), file = s.FileName.ToString(), bucket = (int)s.RenderBucket, textures = samplers,
                external = samplers.Values.Where(v => !own.Contains(v.ToLowerInvariant())).Distinct().ToArray(),
            };
        }).ToArray();
        Vector3 lo = new(float.MaxValue), hi = new(float.MinValue);
        var layouts = new SortedSet<string>();
        long zero = 0, nan = 0, badIndex = 0, flat = 0, spare = 0, inside = 0;
        var lods = new Dictionary<string, object>();
        foreach (var (lod, dist, models) in Lods(d))
        {
            if (models == null || models.Length == 0) continue;
            long tris = 0, verts = 0; int parts = 0, skinned = 0;
            foreach (var m in models.Where(m => m != null))
            {
                skinned += m.HasSkin;
                foreach (var g in m.Geometries ?? Array.Empty<DrawableGeometry>())
                {
                    parts++; tris += g.TrianglesCount; verts += g.VerticesCount;
                    var v = Vertices(g);
                    if (v?.VertexBytes == null || v.Info == null) { zero++; continue; }
                    if (g.VertexBuffer?.Data1 == null && g.VertexBuffer?.Data2 != null) spare++;
                    layouts.Add(string.Join(" ", Enumerable.Range(0, 16).Where(i => (v.Info.Flags >> i & 1) == 1).Select(i => Semantics[i])));
                    var at = new Vector3[v.VertexCount];
                    bool allZero = true;
                    for (int i = 0; i < at.Length; i++)
                    {
                        var p = at[i] = MemoryMarshal.Read<Vector3>(v.VertexBytes.AsSpan(i * v.VertexStride, 12));
                        if (float.IsNaN(p.X + p.Y + p.Z) || float.IsInfinity(p.X + p.Y + p.Z)) { nan++; continue; }
                        allZero &= p == Vector3.Zero;
                        lo = Vector3.Min(lo, p); hi = Vector3.Max(hi, p);
                    }
                    if (allZero && at.Length > 0) zero++;
                    var normals = (v.Info.Flags >> (int)VertexSemantics.Normal & 1) == 1
                        ? Enumerable.Range(0, at.Length).Select(i => v.GetVector3(i, (int)VertexSemantics.Normal)).ToArray() : null;
                    var ix = g.IndexBuffer?.Indices ?? Array.Empty<ushort>();
                    for (int i = 0; i + 2 < ix.Length; i += 3)
                        if (ix[i] >= at.Length || ix[i + 1] >= at.Length || ix[i + 2] >= at.Length) badIndex++;
                        else if (ix[i] == ix[i + 1] || ix[i + 1] == ix[i + 2] || ix[i] == ix[i + 2]) flat++;
                        else if (normals != null && Vector3.Dot(Vector3.Cross(at[ix[i + 1]] - at[ix[i]], at[ix[i + 2]] - at[ix[i]]), normals[ix[i]]
                            + normals[ix[i + 1]] + normals[ix[i + 2]]) < 0) inside++;
                }
            }
            lods[lod] = new { distance = Math.Round(dist, 2), models = models.Length, parts, triangles = tris, vertices = verts, skinned };
        }
        var bones = d.Skeleton?.Bones?.Items?.Where(b => b != null).ToArray() ?? Array.Empty<Bone>();
        var lights = (d as Drawable)?.LightAttributes?.data_items ?? Array.Empty<LightAttributes>();
        var bound = (d as Drawable)?.Bound ?? (d as FragDrawable)?.Bound;
        return new
        {
            name, lods, materials, vertex_layouts = layouts, embedded_textures = own.Count,
            box = new[] { V(d.BoundingBoxMin), V(d.BoundingBoxMax) }, sphere_radius = Math.Round(d.BoundingSphereRadius, 4),
            centre = V((d.BoundingBoxMin + d.BoundingBoxMax) * 0.5f), size_m = V(d.BoundingBoxMax - d.BoundingBoxMin),
            vertex_box = lo.X <= hi.X ? new[] { V(lo), V(hi) } : null,
            bones = bones.Length, bone_names = bones.Select(b => b.Name).ToArray(), lights = lights.Select(Light).ToArray(),
            collision = bound == null ? null : Collision(bound),
            broken = new { empty_parts = zero, nan_vertices = nan, triangles_out_of_range = badIndex, repeated_corner_triangles = flat },
                triangles_against_normals = inside, second_stream_only = spare,
        };
    }

    static object Light(LightAttributes l) => new
    {
        type = l.Type.ToString().ToLowerInvariant(), position = V(l.Position), color = new[] { (int)l.ColorR, l.ColorG, l.ColorB },
        intensity = Math.Round(l.Intensity, 3), falloff = Math.Round(l.Falloff, 3), bone = (int)l.BoneId,
    };

    static void Fragment(FragType f, Dictionary<string, object> o)
    {
        var lod = f.PhysicsLODGroup?.PhysicsLOD1;
        var bones = f.Drawable?.Skeleton?.Bones?.Items;
        o["fragment"] = new
        {
            name = f.Name, gravity = Math.Round(f.GravityFactor, 4), buoyancy = Math.Round(f.BuoyancyFactor, 4),
            groups = (lod?.Groups?.data_items ?? Array.Empty<FragPhysTypeGroup>()).Where(g => g != null).Select(g => g.Name.ToString()).ToArray(),
            children = (lod?.Children?.data_items ?? Array.Empty<FragPhysTypeChild>()).Where(c => c != null)
                .Select(c => new { bone = bones?.FirstOrDefault(b => b.Tag == c.BoneTag)?.Name ?? c.BoneTag.ToString(),
                    mass = Math.Round(c.PristineMass, 3) }).ToArray(),
            collision = lod?.Bound == null ? null : Collision(lod.Bound),
            glass_windows = (int)f.GlassWindowsCount, vehicle_glass = f.VehicleGlassWindows != null, cloth = f.Cloths?.data_items?.Length ?? 0,
            lights = (f.LightAttributes?.data_items ?? Array.Empty<LightAttributes>()).Select(Light).ToArray(),
        };
    }

    // ---- collision ----------------------------------------------------------------------------
    static object Collision(Bounds root)
    {
        long polys = 0, verts = 0, flat = 0; int parts = 0, unset = 0, unlisted = 0;
        var kinds = new SortedDictionary<string, int>(); var materials = new SortedDictionary<string, long>();
            var shapes = new SortedDictionary<string, long>();
        var part_boxes = new List<object>();
        void Count(uint material, long n) { var m = material.ToString(); materials[m] = materials.GetValueOrDefault(m) + n; }
        void Walk(Bounds b)
        {
            if (b == null) return;
            if (b is BoundComposite c)
            {
                foreach (var k in c.Children?.data_items ?? Array.Empty<Bounds>()) Walk(k);
                return;
            }
            parts++;
            if (part_boxes.Count < 128) part_boxes.Add(new { type = b.Type.ToString(), box = new[] { V(b.BoxMin), V(b.BoxMax) },
                centre = V((b.BoxMin + b.BoxMax) * 0.5f), size_m = V(b.BoxMax - b.BoxMin) });
            else unlisted++;
            kinds[b.Type.ToString()] = kinds.GetValueOrDefault(b.Type.ToString()) + 1;
            if (b.Parent != null && b.CompositeFlags1.Flags1 == 0) unset++;
            if (b is not BoundGeometry g) { Count(b.MaterialIndex, 1); return; }
            verts += g.VerticesCount; polys += g.PolygonsCount;
            for (int i = 0; i < (g.Polygons?.Length ?? 0); i++)
            {
                var p = g.Polygons[i];
                shapes[p.Type.ToString()] = shapes.GetValueOrDefault(p.Type.ToString()) + 1;
                Count((uint)p.Material.Type.Index, 1);
                if (p is BoundPolygonTriangle t && !(t.triArea > 0)) flat++;
            }
        }
        Walk(root);
        return new
        {
            type = root.Type.ToString(), parts, kinds, polygons = polys, shapes, vertices = verts, materials,
            box = new[] { V(root.BoxMin), V(root.BoxMax) }, centre = V((root.BoxMin + root.BoxMax) * 0.5f), size_m = V(root.BoxMax - root.BoxMin),
            broken = new { zero_area_triangles = flat }, parts_without_flags = unset,
            part_boxes = part_boxes.ToArray(), part_boxes_not_listed = unlisted,
        };
    }

    // ---- maps ---------------------------------------------------------------------------------
    static T LoadNamed<T>(byte[] raw, string name) where T : class, PackedFile, new()
    {
        var data = (byte[])raw.Clone();
        var entry = RpfFile.CreateResourceFileEntry(ref data, 0);
        entry.Name = name; entry.NameLower = name.ToLowerInvariant();
        entry.NameHash = JenkHash.GenHash(entry.NameLower);
        entry.ShortNameHash = JenkHash.GenHash(Path.GetFileNameWithoutExtension(entry.NameLower));
        JenkIndex.Ensure(Path.GetFileNameWithoutExtension(entry.NameLower));
        var file = new T();
        file.Load(ResourceBuilder.Decompress(data), entry);
        return file;
    }

    // The library writes a hash it cannot name as a decimal number, which reads like a name. hash_XXXXXXXX is what XML uses.
    static string Named(MetaHash h) => h.Hash == 0 ? "" : JenkIndex.TryGetString(h.Hash) is { Length: > 0 } s ? s : $"hash_{h.Hash:X8}";

    static object Entity(CEntityDef e) => new
    {
        archetype = Named(e.archetypeName), position = V(e.position), rotation = new[] { e.rotation.X, e.rotation.Y, e.rotation.Z, e.rotation.W },
        scale = new[] { e.scaleXY, e.scaleZ }, flags = e.flags, lod_distance = e.lodDist, lod_level = e.lodLevel.ToString(),
    };

    static void Archetypes(byte[] raw, string name, Dictionary<string, object> o)
    {
        var y = LoadNamed<YtypFile>(raw, name);
        o["name"] = y.CMapTypes.name.ToString();
        o["archetypes"] = (y.AllArchetypes ?? Array.Empty<Archetype>()).Select(a =>
        {
            var b = a._BaseArchetypeDef;
            var mlo = a as MloArchetype;
            return new
            {
                name = Named(b.name), asset_type = b.assetType.ToString().Replace("ASSET_TYPE_", "").ToLowerInvariant(), kind = mlo != null ? "mlo"
                    : a is TimeArchetype ? "time" : "base", flags = b.flags,
                lod_distance = b.lodDist, texture_dictionary = Named(b.textureDictionary), drawable_dictionary = Named(b.drawableDictionary),
                physics_dictionary = Named(b.physicsDictionary), clip_dictionary = Named(b.clipDictionary),
                box = new[] { V(b.bbMin), V(b.bbMax) }, sphere_radius = b.bsRadius,
                    extensions = (a.Extensions ?? Array.Empty<MetaWrapper>()).Select(x => x.Name ?? x.GetType().Name).ToArray(),
                time_flags = (a as TimeArchetype)?.TimeFlags,
                rooms = mlo?.rooms?.Select(r => new {
                    name = r.RoomName, entities = r.AttachedObjects?.Length ?? 0, objects = r.AttachedObjects ?? Array.Empty<uint>(),
                        portals = r._Data.portalCount, flags = r._Data.flags, box = new[] { V(r._Data.bbMin), V(r._Data.bbMax) } }).ToArray(),
                portals = mlo?.portals?.Select(p =>
                    new { from = p._Data.roomFrom, to = p._Data.roomTo, flags = p._Data.flags,
                        corners = p.Corners?.Select(c => V(new Vector3(c.X, c.Y, c.Z))).ToArray(),
                            entities = p.AttachedObjects?.Length ?? 0 }).ToArray(),
                entity_sets = mlo?.entitySets?.Select(s =>
                    new { name = s.Name, entities = s.Entities?.Select(e => Entity(e._Data)).ToArray() }).ToArray(),
                entities = mlo?.entities?.Select(e => Entity(e._Data)).ToArray(),
            };
        }).ToArray();
    }

    static void Placements(byte[] raw, string name, Dictionary<string, object> o)
    {
        var y = LoadNamed<YmapFile>(raw, name);
        var d = y._CMapData;
        o["name"] = d.name.ToString();
        o["parent"] = Named(d.parent);
        o["flags"] = d.flags;
        o["content_flags"] = d.contentFlags;
        o["streaming_box"] = new[] { V(d.streamingExtentsMin), V(d.streamingExtentsMax) };
        o["entities_box"] = new[] { V(d.entitiesExtentsMin), V(d.entitiesExtentsMax) };
        o["entities"] = (y.AllEntities ?? Array.Empty<YmapEntityDef>()).Select(e => Entity(e._CEntityDef)).ToArray();
        o["mlo_instances"] = (y.CMloInstanceDefs ?? Array.Empty<CMloInstanceDef>()).Select(m =>
            new { archetype = Named(m.CEntityDef.archetypeName), position = V(m.CEntityDef.position), flags = m.MLOInstflags }).ToArray();
        o["car_generators"] = y.CCarGens?.Length ?? 0;
        o["timecycle_modifiers"] = y.CTimeCycleModifiers?.Length ?? 0;
        o["physics_dictionaries"] = (y.physicsDictionaries ?? Array.Empty<MetaHash>()).Select(Named).ToArray();
        o["grass_batches"] = y.GrassInstanceBatches?.Length ?? 0;
        o["occluders"] = (y.CBoxOccluders?.Length ?? 0) + (y.COccludeModels?.Length ?? 0);
    }

    static void Clips(byte[] raw, string name, Dictionary<string, object> o)
    {
        var y = LoadNamed<YcdFile>(raw, name);
        o["clips"] = (y.ClipMapEntries ?? Array.Empty<ClipMapEntry>()).Where(c => c?.Clip != null).Select(c => new
        {
            name = c.Clip.ShortName ?? c.Hash.ToString(),
            seconds = Math.Round(c.Clip is ClipAnimation a ? (a.EndTime - a.StartTime) / (a.Rate == 0 ? 1 : a.Rate)
                : (c.Clip as ClipAnimationList)?.Duration ?? 0, 3),
            frames = (c.Clip as ClipAnimation)?.Animation?.Frames, tracks = (c.Clip as ClipAnimation)?.Animation?.BoneIds?.data_items?.Length,
        }).ToArray();
        o["animations"] = y.AnimMapEntries?.Length ?? 0;
    }

    static void Audio(byte[] raw, string name, Dictionary<string, object> o)
    {
        var y = new AwcFile();
        if (raw.Length > 8 && KindOf(raw) != "AWC audio") throw new Exception("encrypted retail audio: extract it with a game folder set");
        y.Load((byte[])raw.Clone(), new RpfBinaryFileEntry {
            Name = name, NameLower = name.ToLowerInvariant(), FileSize = (uint)raw.Length, FileUncompressedSize = (uint)raw.Length });
        if (!string.IsNullOrEmpty(y.ErrorMessage)) throw new Exception(y.ErrorMessage);
        o["streams"] = (y.Streams ?? Array.Empty<AwcStream>()).Select(s =>
            new { id = s.Name, codec = s.StreamFormat?.Codec.ToString() ?? s.FormatChunk?.Codec.ToString(), rate = s.SamplesPerSecond,
                seconds = Math.Round(s.Length, 3) }).ToArray();
    }

    // A fingerprint of everything that is not a texture, to prove that a texture edit left the model alone.
    static string Shape(Asset a)
    {
        var sb = new StringBuilder();
        foreach (var (name, d) in a.Drawables)
        {
            sb.Append(name).Append('|').Append(d.Skeleton?.Bones?.Items?.Length ?? 0).Append('|').Append(d.BoundingBoxMin).Append(d.BoundingBoxMax);
            foreach (var s in d.ShaderGroup?.Shaders?.data_items ?? Array.Empty<ShaderFX>())
                sb.Append(s?.Name).Append(s?.ParametersList?.Parameters?.Length);
            foreach (var (lod, dist, models) in Lods(d))
                foreach (var g in (models ?? Array.Empty<DrawableModel>()).SelectMany(m => m.Geometries ?? Array.Empty<DrawableGeometry>()))
                    sb.Append(lod).Append(dist).Append(Fingerprint(Vertices(g)?.VertexBytes ?? Array.Empty<byte>()))
                        .Append(Fingerprint(MemoryMarshal.AsBytes<ushort>(g.IndexBuffer?.Indices ?? Array.Empty<ushort>()).ToArray()));
        }
        return Fingerprint(Encoding.UTF8.GetBytes(sb.ToString()));
    }
}
