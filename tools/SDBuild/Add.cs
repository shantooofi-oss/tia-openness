using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Text.RegularExpressions;
using Siemens.Engineering;
using Siemens.Engineering.SW;
using Siemens.Engineering.SW.Blocks;
using Siemens.Engineering.SW.Tags;
using Siemens.Engineering.SW.Types;

// SDBuild add - puts blocks, types and tags from a job into the project that's OPEN in TIA.
//
//   SDBuild add <job file|folder> --dry        show what would happen, change nothing
//   SDBuild add <job file|folder>              add new blocks. Stops if a name already exists
//   SDBuild add <job file|folder> --replace    also overwrite existing blocks (backed up first)
//
// Safety rules, in this order. Nothing is changed until all of them pass:
//   1. exactly one TIA has a project open (so it can't pick the wrong one)
//   2. existing blocks are only touched with --replace
//   3. fail-safe blocks are never touched
//   4. a tag that exists with another type or address stops the job
//   5. every block and type that gets replaced is exported to Openness\Backups first. No backup, no change
// It compiles at the end but NEVER saves or downloads. Ctrl+S keeps the change, closing without saving drops it.
static partial class Program
{
    // Not a static field: those run file by file, and this file comes before Program.cs where Root is set.
    static string BackupsDir => Path.Combine(Root, "Backups");

    // Header of a block or type in .scl and .s7dcl, with any { ... } lines between the keyword and the name.
    static readonly Regex Header = new Regex(
        @"^[ \t\uFEFF]*(TYPE|FUNCTION_BLOCK|FUNCTION|DATA_BLOCK|ORGANIZATION_BLOCK)\b\s*(?:\{[^}]*\}\s*)*(?:""([^""]+)""|(\w+))",
        RegexOptions.Multiline);

    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Add(string input, bool replace, bool dry)
    {
        input = Path.GetFullPath(input);
        var stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss");
        string jobDir;
        if (File.Exists(input))
        {
            jobDir = Path.Combine(JobsDir, Path.GetFileNameWithoutExtension(input) + "_" + stamp);
            Unpack(input, jobDir);
        }
        else if (Directory.Exists(input)) jobDir = input;
        else { Console.WriteLine("Not found: " + input); return 1; }

        var open = TiaPortal.GetProcesses().Where(p => p.ProjectPath != null).ToList();
        if (open.Count == 0) { Console.WriteLine("No TIA Portal with an open project."); return 1; }
        if (open.Count > 1)
        {
            Console.WriteLine("More than one project is open. Close the others, so the blocks can't end up in the wrong one:");
            foreach (var p in open) Console.WriteLine("  " + p.ProjectPath.FullName);
            return 1;
        }
        var project = Connect();
        if (project == null) return 1;
        if (File.Exists(Path.Combine(jobDir, "hardware.txt")))
            Console.WriteLine("hardware.txt is ignored by 'add'. Only blocks, types and tags are added.");

        // Which job folder goes into which PLC
        var plcs = FindPlcs(project);
        var folders = Directory.GetDirectories(jobDir)
            .Where(d => Directory.GetFiles(d).Any(f => f.EndsWith(".scl") || f.EndsWith(".s7dcl") || Path.GetFileName(f) == "tags.txt")).ToList();
        if (folders.Count == 0) { Console.WriteLine("The job has no <PLC name> folder with .scl, .s7dcl or tags.txt in it."); return 1; }
        var work = new List<(PlcSoftware plc, string dir)>();
        foreach (var dir in folders)
        {
            var name = Path.GetFileName(dir);
            var plc = plcs.FirstOrDefault(p => string.Equals(p.Name, name, StringComparison.OrdinalIgnoreCase));
            if (plc == null && folders.Count == 1 && plcs.Count == 1)
            {
                plc = plcs[0];
                Console.WriteLine($"The job says {name}, the only PLC in the project is {plc.Name}. Using that one.");
            }
            if (plc == null) { Console.WriteLine($"No PLC called {name}. Found: {string.Join(", ", plcs.Select(p => p.Name))}"); return 1; }
            work.Add((plc, dir));
        }

        // Plan: compare the job with what's there. Changes nothing.
        var stop = new List<string>();
        var oldBlocks = new List<(PlcSoftware plc, PlcBlock block, string rel)>();
        var oldTypes = new List<(PlcSoftware plc, PlcType type, string rel)>();
        int fresh = 0;
        foreach (var (plc, dir) in work)
        {
            Console.WriteLine($"PLC {plc.Name}:");
            var blocks = new Dictionary<string, (PlcBlock b, string rel)>(StringComparer.OrdinalIgnoreCase);
            foreach (var x in AllBlocks(plc.BlockGroup, "")) blocks[x.Item1.Name] = x;
            var types = new Dictionary<string, (PlcType t, string rel)>(StringComparer.OrdinalIgnoreCase);
            foreach (var x in AllTypes(plc.TypeGroup, "")) types[x.Item1.Name] = x;

            foreach (var (kind, name) in NamesIn(dir))
            {
                if (kind == "TYPE" && types.TryGetValue(name, out var t))
                {
                    Console.WriteLine($"  REPLACE  type  {name}");
                    oldTypes.Add((plc, t.t, t.rel));
                }
                else if (kind != "TYPE" && blocks.TryGetValue(name, out var b))
                {
                    Console.WriteLine($"  REPLACE  block {name}  ({b.b.GetType().Name} {b.b.Number}{(b.rel == "" ? "" : ", folder " + b.rel)})");
                    if (b.b.ProgrammingLanguage.ToString().StartsWith("F_")) stop.Add($"{name} is a fail-safe block. Change it by hand in TIA.");
                    oldBlocks.Add((plc, b.b, b.rel));
                }
                else { Console.WriteLine($"  NEW      {(kind == "TYPE" ? "type " : "block")} {name}"); fresh++; }
            }
            foreach (var (table, name, type, address) in ReadTags(Path.Combine(dir, "tags.txt")))
            {
                var tag = AllTagTables(plc.TagTableGroup).SelectMany(x => x.Tags.Cast<PlcTag>()).FirstOrDefault(x => string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase));
                if (tag == null) { Console.WriteLine($"  NEW      tag   {name} {address}"); fresh++; }
                else if (!Same(tag.DataTypeName, type) || !Same(tag.LogicalAddress, address))
                    stop.Add($"Tag {name} is {tag.DataTypeName} {tag.LogicalAddress} in the project but {type} {address} in the job.");
            }
        }
        foreach (var (plc, dir) in work)
            foreach (var (_, name, _, value) in ReadConstants(dir))
            {
                object c = null;
                try { c = FindConstant(plc, name); } catch (Exception ex) { Console.WriteLine("  constants can't be read: " + Unwrap(ex).Message); break; }
                if (c == null) { Console.WriteLine($"  NEW      const {name} = {value}"); fresh++; }
                else if (!Same(Get(c, "Value") as string, value)) stop.Add($"Constant {name} is {Get(c, "Value")} in the project but {value} in the job.");
            }
        var old = oldBlocks.Count + oldTypes.Count;
        if (old > 0 && !replace) stop.Add($"{old} name(s) already exist. Rename them in the job, or run again with --replace.");
        if (stop.Count > 0)
        {
            Console.WriteLine();
            foreach (var s in stop) Console.WriteLine("STOP: " + s);
            Console.WriteLine("Nothing was changed.");
            return 3;
        }
        if (dry) { Console.WriteLine($"Dry run: {fresh} new, {old} to replace. Nothing was changed."); return 0; }

        // Backup everything that gets replaced
        if (old > 0)
        {
            var backup = Path.Combine(BackupsDir, project.Name + "_" + stamp);
            bool ok = true;
            foreach (var (plc, t, rel) in oldTypes)
                ok &= TryExport(() => t.ExportAsDocuments(new DirectoryInfo(Dir(Path.Combine(backup, plc.Name), rel)), t.Name), rel, t.Name, "backup");
            foreach (var (plc, b, rel) in oldBlocks)
                ok &= TryExport(() => b.ExportAsDocuments(new DirectoryInfo(Dir(Path.Combine(backup, plc.Name), rel)), b.Name), rel, b.Name, "backup");
            if (!ok) { Console.WriteLine("STOP: not everything could be backed up. Compile the PLC in TIA (rebuild all) and try again. Nothing was changed."); return 3; }
            Console.WriteLine("Backup: " + backup);
        }

        // Do it
        int fails = 0, errors = 0;
        foreach (var (plc, dir) in work)
        {
            Console.WriteLine($"Adding to {plc.Name}...");
            ImportNewTags(plc, Path.Combine(dir, "tags.txt"));
            var from = ImportConstants(plc, dir);
            fails += ImportScl(plc, from);
            fails += ImportAll(plc, from);
            errors += CompileAndReport(plc);
        }
        Console.WriteLine();
        Console.WriteLine(fails + errors == 0 ? "ADD OK" : $"ADD FINISHED WITH PROBLEMS: {fails} file(s) not imported, {errors} compile error(s)");
        Console.WriteLine("The project is NOT saved. Look at the blocks in TIA first.");
        Console.WriteLine("  Keep it: Ctrl+S in TIA.   Undo it: close the project without saving.");
        Console.WriteLine();
        Console.WriteLine(Disclaimer);
        return fails + errors == 0 ? 0 : 2;
    }

    // Every block and type a job folder declares.
    static IEnumerable<(string kind, string name)> NamesIn(string dir)
    {
        foreach (var f in Directory.GetFiles(dir).Where(f => f.EndsWith(".scl") || f.EndsWith(".s7dcl")).OrderBy(f => f, StringComparer.OrdinalIgnoreCase))
            foreach (Match m in Header.Matches(File.ReadAllText(f)))
                yield return (m.Groups[1].Value, m.Groups[2].Success ? m.Groups[2].Value : m.Groups[3].Value);
    }

    static IEnumerable<(string table, string name, string type, string address)> ReadTags(string file)
    {
        if (!File.Exists(file)) yield break;
        foreach (var raw in File.ReadAllLines(file))
        {
            var p = raw.Split('|').Select(x => x.Trim()).ToArray();
            if (p.Length >= 4 && !raw.TrimStart().StartsWith("#")) yield return (p[0], p[1], p[2], p[3]);
        }
    }

    // Creates only the tags that aren't there yet. The plan already made sure existing ones match.
    static void ImportNewTags(PlcSoftware plc, string file)
    {
        var have = new HashSet<string>(AllTagTables(plc.TagTableGroup).SelectMany(t => t.Tags.Cast<PlcTag>()).Select(t => t.Name), StringComparer.OrdinalIgnoreCase);
        int n = 0;
        foreach (var (table, name, type, address) in ReadTags(file))
        {
            if (have.Contains(name)) continue;
            var t = AllTagTables(plc.TagTableGroup).FirstOrDefault(x => x.Name == table) ?? plc.TagTableGroup.TagTables.Create(table);
            t.Tags.Create(name, type, address);
            n++;
        }
        if (n > 0) Console.WriteLine($"  tags: {n} created");
    }

    static bool Same(string a, string b) =>
        string.Equals((a ?? "").Trim('"', '%', ' '), (b ?? "").Trim('"', '%', ' '), StringComparison.OrdinalIgnoreCase);

    // Folder a block or type already lives in, so replacing it doesn't create a second one in the root folder.
    static PlcBlockGroup HomeOf(PlcSoftware plc, string block) =>
        AllBlocks(plc.BlockGroup, "").Where(x => string.Equals(x.Item1.Name, block, StringComparison.OrdinalIgnoreCase))
            .Select(x => x.Item1.Parent as PlcBlockGroup).FirstOrDefault() ?? plc.BlockGroup;

    static PlcTypeGroup HomeOfType(PlcSoftware plc, string type) =>
        AllTypes(plc.TypeGroup, "").Where(x => string.Equals(x.Item1.Name, type, StringComparison.OrdinalIgnoreCase))
            .Select(x => x.Item1.Parent as PlcTypeGroup).FirstOrDefault() ?? plc.TypeGroup;
}
