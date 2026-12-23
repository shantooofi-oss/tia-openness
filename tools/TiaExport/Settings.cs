using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using Siemens.Engineering;
using Siemens.Engineering.HW;
using Siemens.Engineering.HW.Features;
using Siemens.Engineering.SW;
using Siemens.Engineering.SW.Blocks;
using Siemens.Engineering.SW.Types;

// CPU settings, module channels and software units - READ-ONLY, like the rest of TiaExport.
//
// Writes:  settings\<CPU>_cpu.txt    every readable setting of the CPU: Item | Setting | Value
//          settings\channels.txt     every module channel: Station | Module | Slot | Type | Direction | No | setting=value ...
//
// The names come from TIA itself (GetAttributeInfos), so nothing is guessed and nothing is missed silently.
// Settings whose name sounds like a password or key are never read.
static partial class Program
{
    static readonly Regex Secret = new Regex("password|secret|passphrase|private|credential|certificate|encryptionkey", RegexOptions.IgnoreCase);

    static void ExportSettings(Project project, string outDir)
    {
        var dir = Path.Combine(outDir, "settings");
        Directory.CreateDirectory(dir);
        var channels = new List<string>();
        foreach (var d in AllDevices(project))
            foreach (var di in AllItems(d.DeviceItems))
            {
                if (di.GetService<SoftwareContainer>()?.Software is PlcSoftware)
                {
                    var lines = new List<string>();
                    AddService(lines, di, "PlcAccessLevelProvider", "PlcProtectionAccessLevel");
                    AddService(lines, di, "PlcAccessControlConfigurationProvider", "PlcAccessControlConfiguration", "Configuration");
                    AddSettings(lines, di, di.Name);
                    foreach (var sub in AllItems(di.DeviceItems)) AddSettings(lines, sub, sub.Name);
                    File.WriteAllLines(Path.Combine(dir, Safe(di.Name) + "_cpu.txt"), lines);
                    Log($"  settings: {di.Name} has {lines.Count} setting(s)");
                }
                foreach (Channel ch in di.Channels)
                {
                    var line = $"{d.Name} | {di.Name} | {di.PositionNumber} | {ch.Type} | {ch.IoType} | {TryGet(ch, "Number")}";
                    foreach (var name in Names(ch)) line += $" | {name}={Read(ch, name)}";
                    channels.Add(line);
                }
            }
        File.WriteAllLines(Path.Combine(dir, "channels.txt"), channels);
        Log($"  channels.txt: {channels.Count} channel(s)");
    }

    static void AddSettings(List<string> lines, IEngineeringObject o, string item)
    {
        foreach (var name in Names(o))
        {
            var v = Read(o, name);
            // Some settings are whole objects that only print their type name. Nobody can use those
            if (v != "" && !v.StartsWith("Siemens.Engineering.") && !v.StartsWith("System.")) lines.Add($"{item} | {name} | {v}");
        }
    }

    static IEnumerable<string> Names(IEngineeringObject o)
    {
        List<string> names;
        try { names = o.GetAttributeInfos().Select(a => a.Name).Where(n => !Secret.IsMatch(n)).OrderBy(n => n).ToList(); }
        catch { yield break; }
        foreach (var n in names) yield return n;
    }

    static string Read(IEngineeringObject o, string name)
    {
        try { return Fmt(o.GetAttribute(name)); } catch { return ""; }
    }

    // A value from a service that's looked up by name, e.g. the CPU access level. TIA throws here when no password is set yet.
    static void AddService(List<string> lines, DeviceItem di, string service, params string[] props)
    {
        var s = ServiceByName(di, service);
        if (s == null) { lines.Add($"{di.Name} | {service} | (not available)"); return; }
        foreach (var p in props)
        {
            if (s.GetType().GetProperty(p) == null) continue;
            var v = TryGet(s, p);
            lines.Add($"{di.Name} | {p} | {(v == null ? "(not readable, usually means no protection is set)" : Fmt(v))}");
        }
    }

    static object ServiceByName(object o, string typeName)
    {
        try
        {
            var type = new[] { typeof(Project).Assembly, typeof(PlcSoftware).Assembly }
                .SelectMany(a => a.GetExportedTypes()).FirstOrDefault(t => t.Name == typeName);
            var get = o.GetType().GetMethods().FirstOrDefault(m => m.Name == "GetService" && m.IsGenericMethodDefinition && m.GetParameters().Length == 0);
            return type == null || get == null ? null : get.MakeGenericMethod(type).Invoke(o, null);
        }
        catch { return null; }
    }

    // Software units, if this CPU has any.
    static IEnumerable<(string, List<(PlcType, string)>, List<(PlcBlock, string)>)> Units(PlcSoftware plc)
    {
        var group = TryGet(ServiceByName(plc, "PlcUnitProvider"), "UnitGroup");
        foreach (var unit in Items(TryGet(group, "Units")).Concat(Items(TryGet(group, "SafetyUnits"))))
            yield return (TryGet(unit, "Name") as string ?? "Unit",
                TryGet(unit, "TypeGroup") is PlcTypeGroup t ? AllTypes(t, "").ToList() : new List<(PlcType, string)>(),
                TryGet(unit, "BlockGroup") is PlcBlockGroup b ? AllBlocks(b, "").ToList() : new List<(PlcBlock, string)>());
    }
}
