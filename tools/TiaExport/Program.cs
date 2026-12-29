using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using Siemens.Engineering;
using Siemens.Engineering.HW;
using Siemens.Engineering.HW.Features;
using Siemens.Engineering.SW;
using Siemens.Engineering.SW.Blocks;
using Siemens.Engineering.SW.Tags;
using Siemens.Engineering.SW.Types;

// TiaExport - READ-ONLY export of an open TIA Portal V21 project for AI program review.
//
// Usage:
//   TiaExport                  export the project open in TIA (only one TIA with a project may be open)
//   TiaExport "<name part>"    pick the open project whose file name contains this text
//
// Writes to %USERPROFILE%\Openness\Reviews\<Project>_<time>\ and zips it next to the folder:
//   project_info.txt     project name, path, time
//   hardware.txt         Device | Item | TypeIdentifier [| IP]   (PLC stations AND IO stations)
//   export_log.txt       everything printed on screen, incl. every FAIL
//   <PLC>\tags.txt       Table | Name | DataType | Address
//   <PLC>\**\*.s7dcl     UDTs and blocks as SIMATIC SD text (+ .s7res texts)
//   HMI_<name>\...       WinCC Unified: connections, tags, screens with items, alarms (see Hmi.cs)
//   settings\...         CPU settings and module channels (see Settings.cs)
//
// READ-ONLY: this tool never saves, compiles, imports, deletes or changes anything in the project.
// It only reads and writes files on disk. Keep it that way: no Save(), Compile(), Import*(),
// Delete(), Create*() or SetAttribute() calls in this file.
//
// Export code taken from SDBuild (proven on V21). Added: IO stations, log file, zip, project pick.
static partial class Program
{
    const string ApiPath = @"C:\Program Files\Siemens\Automation\Portal V21\PublicAPI\V21\net48";
    const string ToolVersion = "0.6.0";
    static readonly string ReviewsDir = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Openness", "Reviews");
    static readonly List<string> LogLines = new List<string>();
    static int ProtectedCount = 0;

    const string Disclaimer = "This is only here to save time. It doesn't replace an engineer. Check and test everything yourself before using it. " +
        "The authors and the companies they work for are not responsible for errors, damage or losses that come from using it.";

    static int Main(string[] args)
    {
        AppDomain.CurrentDomain.AssemblyResolve += (s, e) =>
        {
            var name = new AssemblyName(e.Name).Name;
            var file = Path.Combine(ApiPath, name + ".dll");
            return name.StartsWith("Siemens.Engineering") && File.Exists(file)
                ? Assembly.LoadFrom(file) : null;
        };

        try { return Run(args.Length > 0 ? args[0] : null); }
        catch (Exception ex) { Console.WriteLine("ERROR: " + ex.Message); return 1; }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Run(string pick)
    {
        Log($"TiaExport {ToolVersion} (read-only)");
        var tia = Connect(pick);
        if (tia == null) return 1;
        try
        {
            var project = tia.Projects.FirstOrDefault();
            if (project == null) { Log("No project open."); return 1; }
            Log("Project: " + project.Name);

            var outDir = Path.Combine(ReviewsDir, Safe(project.Name) + "_" + DateTime.Now.ToString("yyyyMMdd_HHmmss"));
            Directory.CreateDirectory(outDir);

            File.WriteAllLines(Path.Combine(outDir, "project_info.txt"), new[]
            {
                "Project: " + project.Name,
                "Path: " + project.Path?.FullName,
                "Exported: " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"),
                "Tool: TiaExport " + ToolVersion,
            });

            WriteHardware(project, outDir);

            var plcs = FindPlcs(project);
            if (plcs.Count == 0) Log("No PLC found. If there should be one, check that the right project is open in TIA.");

            int ok = 0, fail = 0;
            foreach (var plc in plcs)
            {
                var plcDir = Path.Combine(outDir, Safe(plc.Name));
                Directory.CreateDirectory(plcDir);
                Log($"PLC: {plc.Name}");

                WriteTags(plc, plcDir);
                WriteConstants(plc, plcDir);

                foreach (var (type, rel) in AllTypes(plc.TypeGroup, ""))
                    Count(TryExport(() => type.ExportAsDocuments(new DirectoryInfo(Dir(plcDir, rel)), type.Name),
                                    rel, type.Name, "UDT"), ref ok, ref fail);

                foreach (var (block, rel) in AllBlocks(plc.BlockGroup, ""))
                    Count(TryExport(() => block.ExportAsDocuments(new DirectoryInfo(Dir(plcDir, rel)), block.Name),
                                    rel, block.Name, $"{block.GetType().Name} {block.Number}"), ref ok, ref fail);

                // Software units have their own blocks and types that the PLC's normal folders don't show
                foreach (var (unit, unitTypes, unitBlocks) in Units(plc))
                {
                    var home = "Unit_" + Safe(unit);
                    Log($"  Software unit: {unit}");
                    foreach (var (type, rel) in unitTypes)
                        Count(TryExport(() => type.ExportAsDocuments(new DirectoryInfo(Dir(plcDir, Path.Combine(home, rel))), type.Name),
                                        Path.Combine(home, rel), type.Name, "UDT"), ref ok, ref fail);
                    foreach (var (block, rel) in unitBlocks)
                        Count(TryExport(() => block.ExportAsDocuments(new DirectoryInfo(Dir(plcDir, Path.Combine(home, rel))), block.Name),
                                        Path.Combine(home, rel), block.Name, $"{block.GetType().Name} {block.Number}"), ref ok, ref fail);
                }
            }

            // CPU settings and module channels. Extra information, so a problem here never fails the export
            try { ExportSettings(project, outDir); }
            catch (Exception ex) { Log("  settings not exported: " + Unwrap(ex).Message); }

            // WinCC Unified HMIs (read-only, through reflection)
            foreach (var (hmi, hmiName) in FindHmis(project))
            {
                try { ExportHmi(hmi, hmiName, outDir); }
                catch (Exception ex) { Log($"  FAIL  HMI {hmiName}: {Unwrap(ex).Message}"); fail++; }
            }

            Log($"Done: {ok} PLC item(s) exported, {fail} failed");
            if (ProtectedCount > 0) Log($"{ProtectedCount} know-how protected block(s) skipped. Remove the protection (needs the password) if they should be reviewed.");
            if (fail > ProtectedCount) Log("Other failed items are not reviewed. Usual fix: compile the PLC software in TIA (rebuild all), then run again.");

            File.WriteAllLines(Path.Combine(outDir, "export_log.txt"), LogLines);
            var zip = outDir + ".zip";
            if (File.Exists(zip)) File.Delete(zip);
            ZipFile.CreateFromDirectory(outDir, zip);
            Console.WriteLine();
            Console.WriteLine("Upload this file to your AI with a short description of the project:");
            Console.WriteLine("  " + zip);
            Console.WriteLine();
            Console.WriteLine(Disclaimer);
            return fail == 0 ? 0 : 2;
        }
        finally { tia.Dispose(); }   // releases the connection only; TIA and the project stay open, nothing is saved
    }

    // Attaches to the TIA that has the project open. Never touches other TIA windows.
    static TiaPortal Connect(string pick)
    {
        Log("Connecting to TIA Portal... (click 'Yes to all' if TIA asks)");
        var withProject = TiaPortal.GetProcesses().Where(p => p.ProjectPath != null).ToList();
        if (pick != null)
            withProject = withProject.Where(p => p.ProjectPath.Name.IndexOf(pick, StringComparison.OrdinalIgnoreCase) >= 0).ToList();

        if (withProject.Count == 0) { Log(pick == null ? "No TIA Portal with an open project." : $"No open project matches '{pick}'."); return null; }
        if (withProject.Count > 1)
        {
            Log("More than one open project. Run again with part of the name, e.g. TiaExport \"Line2\":");
            foreach (var p in withProject) Log("  " + p.ProjectPath.Name);
            return null;
        }
        return withProject[0].Attach();
    }

    static void Log(string s) { Console.WriteLine(s); LogLines.Add(s); }
    static string Safe(string s) => string.Concat(s.Select(c => Path.GetInvalidFileNameChars().Contains(c) ? '_' : c));
    static string Dir(string root, string rel) { var d = Path.Combine(root, rel); Directory.CreateDirectory(d); return d; }
    static void Count(bool good, ref int ok, ref int fail) { if (good) ok++; else fail++; }

    static bool TryExport(Action export, string rel, string name, string kind)
    {
        var shown = rel == "" ? name : Path.Combine(rel, name);
        try { export(); Log($"  OK    {shown}  ({kind})"); return true; }
        catch (Exception ex)
        {
            var msg = (ex.InnerException?.Message ?? "") + " " + ex.Message;
            if (msg.IndexOf("know-how", StringComparison.OrdinalIgnoreCase) >= 0)
            {
                ProtectedCount++;
                Log($"  SKIP  {shown}  ({kind}): know-how protected - can't be exported or reviewed");
            }
            else Log($"  FAIL  {shown}  ({kind}): {ex.Message}");
            return false;
        }
    }

    // Every ordered hardware item: Device | Item | TypeIdentifier [| IP]  (IP on CPU lines)
    static void WriteHardware(Project project, string outDir)
    {
        var lines = new List<string>();
        foreach (var d in AllDevices(project))
            foreach (var di in AllItems(d.DeviceItems))
                if (di.TypeIdentifier != null && di.TypeIdentifier.StartsWith("OrderNumber:"))
                {
                    var line = $"{d.Name} | {di.Name} | {di.TypeIdentifier}";
                    if (di.GetService<SoftwareContainer>()?.Software is PlcSoftware)
                    {
                        var ip = FirstNode(di.DeviceItems)?.GetAttribute("Address") as string;
                        if (!string.IsNullOrEmpty(ip)) line += " | " + ip;
                    }
                    lines.Add(line);
                }
        File.WriteAllLines(Path.Combine(outDir, "hardware.txt"), lines);
        Log($"hardware.txt: {lines.Count} item(s)");
    }

    // Every PLC tag: Table | Name | DataType | Address
    static void WriteTags(PlcSoftware plc, string plcDir)
    {
        var lines = new List<string>();
        foreach (var table in AllTagTables(plc.TagTableGroup))
            foreach (PlcTag t in table.Tags)
                lines.Add($"{table.Name} | {t.Name} | {t.DataTypeName} | {t.LogicalAddress}");
        File.WriteAllLines(Path.Combine(plcDir, "tags.txt"), lines);
        Log($"  tags.txt: {lines.Count} tag(s)");
    }

    // Every PLC user constant: Table | Name | DataType | Value. Same format as SDBuild's constants.txt.
    // Blocks use them for array sizes, so without them nobody can tell how long an array is.
    static void WriteConstants(PlcSoftware plc, string plcDir)
    {
        try
        {
            var lines = new List<string>();
            foreach (var table in AllTagTables(plc.TagTableGroup))
            {
                var constants = TryGet(table, "UserConstants");     // by name, so another API version can't stop the tool from compiling
                if (constants == null) throw new Exception("this TIA version doesn't show them");
                foreach (var c in Items(constants))
                    lines.Add($"{table.Name} | {TryGet(c, "Name")} | {TryGet(c, "DataTypeName")} | {TryGet(c, "Value")}");
            }
            if (lines.Count > 0) File.WriteAllLines(Path.Combine(plcDir, "constants.txt"), lines);
            Log($"  constants.txt: {lines.Count} constant(s)");
        }
        catch (Exception ex) { Log("  constants not exported: " + Unwrap(ex).Message); }
    }

    // ---------- tree walkers (same as SDBuild) ----------
    static Node FirstNode(DeviceItemComposition items)
    {
        foreach (var di in AllItems(items))
        {
            var ni = di.GetService<NetworkInterface>();
            if (ni == null) continue;
            foreach (Node n in ni.Nodes) return n;
        }
        return null;
    }

    static IEnumerable<(PlcBlock, string)> AllBlocks(PlcBlockGroup g, string rel)
    {
        foreach (PlcBlock b in g.Blocks) yield return (b, rel);
        foreach (PlcBlockUserGroup sub in g.Groups)
            foreach (var x in AllBlocks(sub, Path.Combine(rel, sub.Name))) yield return x;
    }

    static IEnumerable<(PlcType, string)> AllTypes(PlcTypeGroup g, string rel)
    {
        foreach (PlcType t in g.Types) yield return (t, rel);
        foreach (PlcTypeUserGroup sub in g.Groups)
            foreach (var x in AllTypes(sub, Path.Combine(rel, sub.Name))) yield return x;
    }

    static IEnumerable<PlcTagTable> AllTagTables(PlcTagTableGroup g)
    {
        foreach (PlcTagTable t in g.TagTables) yield return t;
        foreach (PlcTagTableUserGroup sub in g.Groups)
            foreach (var x in AllTagTables(sub)) yield return x;
    }

    // PLC stations (project.Devices + device folders) AND IO stations (UngroupedDevicesGroup). No duplicates.
    static IEnumerable<Device> AllDevices(Project project)
    {
        var seen = new HashSet<string>();   // device names are unique in a TIA project
        foreach (Device d in project.Devices) if (seen.Add(d.Name)) yield return d;
        foreach (DeviceUserGroup g in project.DeviceGroups)
            foreach (var d in GroupDevices(g)) if (seen.Add(d.Name)) yield return d;
        foreach (Device d in project.UngroupedDevicesGroup.Devices) if (seen.Add(d.Name)) yield return d;
    }

    static IEnumerable<Device> GroupDevices(DeviceUserGroup g)
    {
        foreach (Device d in g.Devices) yield return d;
        foreach (DeviceUserGroup sub in g.Groups)
            foreach (var d in GroupDevices(sub)) yield return d;
    }

    static IEnumerable<DeviceItem> AllItems(DeviceItemComposition items)
    {
        foreach (DeviceItem di in items)
        {
            yield return di;
            foreach (var x in AllItems(di.DeviceItems)) yield return x;
        }
    }

    static List<PlcSoftware> FindPlcs(Project project)
    {
        var list = new List<PlcSoftware>();
        foreach (var d in AllDevices(project))
            foreach (var di in AllItems(d.DeviceItems))
                if (di.GetService<SoftwareContainer>()?.Software is PlcSoftware plc) list.Add(plc);
        return list;
    }
}
