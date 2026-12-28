using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text;
using System.Text.RegularExpressions;
using Siemens.Engineering;
using Siemens.Engineering.Compiler;
using Siemens.Engineering.HW;
using Siemens.Engineering.HW.Features;
using Siemens.Engineering.SW;
using Siemens.Engineering.SW.Blocks;
using Siemens.Engineering.SW.Tags;
using Siemens.Engineering.SW.Types;

// SDBuild - one tool for SIMATIC SD + TIA Openness (V21). Nothing hardcoded to a project or user.
//
// Modes:
//   dotnet run -- export [folder]      -> hardware.txt + tags.txt + every UDT and block of every PLC in the open project
//   dotnet run -- build <job file>     -> unpack one-file job, new project, hardware + network, tags, UDTs, blocks, compile, save
//   dotnet run -- build <jobFolder>    -> same, from a folder that's already unpacked
//   dotnet run -- add <job> [--dry] [--replace] -> put a job's blocks, types and tags into the OPEN project (see Add.cs)
//   dotnet run -- probe [word]         -> list Openness methods containing word, straight from the DLLs
//
// One-file job: any text before the first section is ignored (use it for notes).
// Each section starts with a line "@@@ <relative path>", e.g.
//   @@@ hardware.txt
//   @@@ PLC_1/tags.txt
//   @@@ PLC_1/UDT_Pump.s7dcl
//   @@@ PLC_1/Main.s7dcl
//
// Job folder layout (same as export output):
//   hardware.txt          Device | Item | TypeIdentifier [| IP]   one line per CPU. CPUs with an IP all join subnet PN_1
//   <PlcName>\tags.txt    Table | Name | DataType | Address      PLC tags (SD has no tag tables in V21)
//   <PlcName>\*.s7dcl     UDTs (TYPE) and blocks (+ .s7res for titles/comments)
//   <PlcName>\constants.txt   Table | Name | DataType | Value   PLC user constants (optional), see Extras.cs
//   <PlcName>\*.scl       SCL external sources -> blocks generated from them (done before the .s7dcl imports)
//
// Folders (under the current user's profile):
//   %USERPROFILE%\Openness\Exports    export output
//   %USERPROFILE%\Openness\Jobs       unpacked job files
//   %USERPROFILE%\Openness\Projects   TIA projects created by build
static partial class Program
{
    const string ApiPath = @"C:\Program Files\Siemens\Automation\Portal V21\PublicAPI\V21\net48";
    const string SubnetName = "PN_1";
    const string Disclaimer = "This is only here to save time. It doesn't replace an engineer. Check and test everything yourself before using it. " +
        "The authors and the companies they work for are not responsible for errors, damage or losses that come from using it.";
    static readonly string Root        = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Openness");
    static readonly string ExportsDir  = Path.Combine(Root, "Exports");
    static readonly string JobsDir     = Path.Combine(Root, "Jobs");
    static readonly string ProjectsDir = Path.Combine(Root, "Projects");

    static int Main(string[] args)
    {
        // Load Siemens DLLs from the TIA install folder
        AppDomain.CurrentDomain.AssemblyResolve += (s, e) =>
        {
            var name = new AssemblyName(e.Name).Name;
            var file = Path.Combine(ApiPath, name + ".dll");
            return name.StartsWith("Siemens.Engineering") && File.Exists(file)
                ? Assembly.LoadFrom(file) : null;
        };

        if (args.Length == 0) { Usage(); return 1; }
        try
        {
            switch (args[0].ToLower())
            {
                case "export": return Export(args.Length > 1 ? args[1] : null);
                case "build":
                    if (args.Length < 2) { Usage(); return 1; }
                    return Build(args[1]);
                case "add":
                {
                    var files = args.Skip(1).Where(a => !a.StartsWith("--")).ToArray();
                    var flags = args.Skip(1).Where(a => a.StartsWith("--")).Select(a => a.ToLower()).ToArray();
                    if (files.Length != 1 || flags.Any(f => f != "--dry" && f != "--replace")) { Usage(); return 1; }
                    return Add(files[0], flags.Contains("--replace"), flags.Contains("--dry"));
                }
                case "cards":
                {
                    var files = args.Skip(1).Where(a => !a.StartsWith("--")).ToArray();
                    var flags = args.Skip(1).Where(a => a.StartsWith("--")).Select(a => a.ToLower()).ToArray();
                    if (files.Length != 1 || flags.Any(f => f != "--dry")) { Usage(); return 1; }
                    return Cards(files[0], flags.Contains("--dry"));
                }
                case "probe": return Probe(args.Length > 1 ? args[1] : "Document");
                case "catalog": return Catalog(args.Skip(1).ToArray());
                case "hmi":
                    if (args.Length < 2) { Usage(); return 1; }
                    return Hmi(args[1]);
                case "dump":
                    if (args.Length < 3) { Usage(); return 1; }
                    return Dump(args[1], args[2]);
                default: Usage(); return 1;
            }
        }
        catch (Exception ex) { Console.WriteLine("ERROR: " + ex.Message); return 1; }
    }

    static void Usage()
    {
        Console.WriteLine("SDBuild modes:");
        Console.WriteLine("  export [folder]         export hardware, tags, UDTs and blocks of every PLC in the open project");
        Console.WriteLine("  build <job file|folder> create a new project from a job: hardware, network, tags, UDTs, blocks, compile, save");
        Console.WriteLine("  add <job> [--dry]       put a job's blocks, types and tags into the open project. Doesn't save");
        Console.WriteLine("      [--replace]         ...and overwrite blocks that already exist (backed up first)");
        Console.WriteLine("  cards <file> [--dry]    add IO cards to the CPU rack in the open project. Doesn't save");
        Console.WriteLine("  probe [word]            list every Openness method whose name contains word (default: Document)");
        Console.WriteLine("  catalog <text> [text..] search TIA's hardware catalog, print every match with its TypeIdentifier");
        Console.WriteLine("  hmi <spec file>         build Unified HMI tags + screen items in the open project from a spec file");
        Console.WriteLine("  dump <screen> <item>    print every property of one screen item in the open project (for probing)");
    }

    // ================= CATALOG =================
    // Searches TIA's hardware catalog (starts TIA without UI). Prints every property of every match,
    // so the exact TypeIdentifier/version for hardware.txt comes from TIA itself.
    // Uses reflection so it doesn't depend on which DLL the catalog types live in.
    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Catalog(string[] words)
    {
        if (words.Length == 0) { Console.WriteLine("Give at least one search text, e.g. catalog \"6ES7 212-1AF50-0XB0\""); return 1; }

        Console.WriteLine("Starting TIA Portal without UI to read the hardware catalog (can take a minute)...");
        using (var tia = new TiaPortal(TiaPortalMode.WithoutUserInterface))
        {
            var cat = typeof(TiaPortal).GetProperty("HardwareCatalog")?.GetValue(tia);
            if (cat == null) { Console.WriteLine("TiaPortal.HardwareCatalog returned nothing."); return 1; }

            var methods = cat.GetType().GetMethods(BindingFlags.Public | BindingFlags.Instance | BindingFlags.DeclaredOnly);
            Console.WriteLine("HardwareCatalog methods:");
            foreach (var m in methods)
                Console.WriteLine($"  {m.Name}({string.Join(", ", m.GetParameters().Select(p => p.ParameterType.Name + " " + p.Name))}) -> {m.ReturnType.Name}");

            var find = methods.FirstOrDefault(m => m.Name == "Find"
                && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(string));
            if (find == null) { Console.WriteLine("No Find(string) method - paste this output back."); return 1; }

            foreach (var w in words)
            {
                Console.WriteLine();
                Console.WriteLine($"=== Find(\"{w}\") ===");
                object result;
                try { result = find.Invoke(cat, new object[] { w }); }
                catch (TargetInvocationException ex) { Console.WriteLine("  ERROR: " + ex.InnerException?.Message); continue; }

                if (!(result is System.Collections.IEnumerable list)) { Console.WriteLine("  result: " + result); continue; }
                int n = 0;
                foreach (var entry in list)
                {
                    n++;
                    if (n > 40) { Console.WriteLine("  ... more than 40 matches, narrow the search"); break; }
                    Console.WriteLine($"  [{n}]");
                    foreach (var p in entry.GetType().GetProperties(BindingFlags.Public | BindingFlags.Instance))
                    {
                        object v;
                        try { v = p.GetValue(entry); } catch (Exception ex) { v = "(error: " + ex.Message + ")"; }
                        Console.WriteLine($"      {p.Name} = {v}");
                    }
                }
                if (n == 0) Console.WriteLine("  no matches");
            }
        }
        return 0;
    }

    // ================= PROBE =================
    // Lists Openness API methods by name straight from the V21 DLLs - no TIA needed.
    static int Probe(string word)
    {
        int n = 0;
        foreach (var f in Directory.GetFiles(ApiPath, "Siemens.Engineering*.dll"))
        {
            Assembly a;
            try { a = Assembly.LoadFrom(f); } catch { continue; }
            Type[] types;
            try { types = a.GetTypes(); }
            catch (ReflectionTypeLoadException ex) { types = ex.Types.Where(t => t != null).ToArray(); }

            foreach (var t in types.Where(t => t.IsPublic))
                foreach (var m in t.GetMethods(BindingFlags.Public | BindingFlags.Instance | BindingFlags.Static | BindingFlags.DeclaredOnly))
                    if (m.Name.IndexOf(word, StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        var ps = string.Join(", ", m.GetParameters().Select(p => p.ParameterType.Name + " " + p.Name));
                        Console.WriteLine($"{t.FullName}.{m.Name}({ps}) -> {m.ReturnType.Name}");
                        n++;
                    }
        }
        Console.WriteLine($"{n} method(s) matching '{word}'");
        return 0;
    }

    // ================= EXPORT =================
    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Export(string outDir)
    {
        var project = Connect();
        if (project == null) return 1;

        outDir = outDir ?? Path.Combine(ExportsDir, project.Name + "_" + DateTime.Now.ToString("yyyyMMdd_HHmmss"));
        WriteHardware(project, outDir);

        var plcs = FindPlcs(project);
        if (plcs.Count == 0) { Console.WriteLine("No PLC found."); return 1; }

        int ok = 0, fail = 0;
        foreach (var plc in plcs)
        {
            var plcDir = Path.Combine(outDir, plc.Name);
            Directory.CreateDirectory(plcDir);
            Console.WriteLine($"PLC: {plc.Name} -> {plcDir}");

            WriteTags(plc, plcDir);

            // UDTs
            foreach (var (type, rel) in AllTypes(plc.TypeGroup, ""))
                Count(TryExport(() => type.ExportAsDocuments(new DirectoryInfo(Dir(plcDir, rel)), type.Name),
                                rel, type.Name, "UDT"), ref ok, ref fail);

            // Blocks
            foreach (var (block, rel) in AllBlocks(plc.BlockGroup, ""))
                Count(TryExport(() => block.ExportAsDocuments(new DirectoryInfo(Dir(plcDir, rel)), block.Name),
                                rel, block.Name, $"{block.GetType().Name} {block.Number}"), ref ok, ref fail);
        }
        Console.WriteLine($"Done: {ok} exported, {fail} failed");
        return fail == 0 ? 0 : 2;
    }

    static string Dir(string root, string rel) { var d = Path.Combine(root, rel); Directory.CreateDirectory(d); return d; }
    static void Count(bool good, ref int ok, ref int fail) { if (good) ok++; else fail++; }

    static bool TryExport(Action export, string rel, string name, string kind)
    {
        var shown = rel == "" ? name : Path.Combine(rel, name);
        try { export(); Console.WriteLine($"  OK    {shown}  ({kind})"); return true; }
        catch (Exception ex) { Console.WriteLine($"  FAIL  {shown}  ({kind}): {ex.Message}"); return false; }
    }

    // Writes every ordered hardware item as: Device | Item | TypeIdentifier [| IP]  (IP on CPU lines)
    static void WriteHardware(Project project, string outDir)
    {
        Directory.CreateDirectory(outDir);
        var lines = new List<string>();
        foreach (var d in AllDevices(project))
            foreach (var di in AllItems(d.DeviceItems))
                if (di.TypeIdentifier != null && di.TypeIdentifier.StartsWith("OrderNumber:"))
                {
                    var line = $"{d.Name} | {di.Name} | {di.TypeIdentifier}";
                    if (di.GetService<SoftwareContainer>()?.Software is PlcSoftware)
                    {
                        var node = FirstNode(di.DeviceItems);
                        var ip = node?.GetAttribute("Address") as string;
                        if (!string.IsNullOrEmpty(ip)) line += " | " + ip;
                    }
                    lines.Add(line);
                }
        File.WriteAllLines(Path.Combine(outDir, "hardware.txt"), lines);
        Console.WriteLine("Hardware:");
        foreach (var l in lines) Console.WriteLine("  " + l);
    }

    // Writes every PLC tag as: Table | Name | DataType | Address
    static void WriteTags(PlcSoftware plc, string plcDir)
    {
        var lines = new List<string>();
        foreach (var table in AllTagTables(plc.TagTableGroup))
            foreach (PlcTag t in table.Tags)
                lines.Add($"{table.Name} | {t.Name} | {t.DataTypeName} | {t.LogicalAddress}");
        File.WriteAllLines(Path.Combine(plcDir, "tags.txt"), lines);
        Console.WriteLine($"  tags.txt: {lines.Count} tag(s)");
    }

    // ================= BUILD =================
    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Build(string input)
    {
        input = Path.GetFullPath(input);
        var stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss");
        string jobDir, baseName;

        if (File.Exists(input))                       // one-file job -> unpack to Jobs\<name>_<stamp>
        {
            baseName = Path.GetFileNameWithoutExtension(input);
            jobDir = Path.Combine(JobsDir, baseName + "_" + stamp);
            Unpack(input, jobDir);
        }
        else if (Directory.Exists(input))             // already a folder
        {
            jobDir = input;
            baseName = new DirectoryInfo(input).Name;
        }
        else { Console.WriteLine("Not found: " + input); return 1; }

        var hwFile = Path.Combine(jobDir, "hardware.txt");
        if (!File.Exists(hwFile)) { Console.WriteLine("Missing hardware.txt in " + jobDir); return 1; }

        // 1. TIA with no project open
        var tia = GetEmptyTia();

        // 2. New project (timestamped so it never collides)
        var name = baseName + "_" + stamp;
        Directory.CreateDirectory(ProjectsDir);
        Console.WriteLine($"Creating project {name} in {ProjectsDir}");
        var project = tia.Projects.Create(new DirectoryInfo(ProjectsDir), name);

        // 3. Hardware + network
        Console.WriteLine("Hardware:");
        Subnet subnet = null;
        foreach (var raw in File.ReadAllLines(hwFile))
        {
            var line = raw.Trim();
            if (line == "" || line.StartsWith("#")) continue;
            var p = line.Split('|').Select(x => x.Trim()).ToArray();
            if (p.Length < 3) { Console.WriteLine("  bad line (need Device | Item | TypeIdentifier [| IP]): " + line); continue; }
            string devName = p[0], itemName = p[1], typeId = p[2];
            string ip = p.Length > 3 ? p[3] : "";

            if (typeId.StartsWith("OrderNumber:6ES7 590"))
            { Console.WriteLine($"  skip  {itemName} (rail comes with the CPU)"); continue; }
            if (AllDevices(project).Any(d => d.Name == devName))
            { Console.WriteLine($"  skip  {itemName} (extra modules not supported yet)"); continue; }

            var dev = project.Devices.CreateWithItem(typeId, itemName, devName);
            Console.WriteLine($"  added {devName} | {itemName} | {typeId}");

            if (ip != "")
            {
                var node = FirstNode(dev.DeviceItems);
                if (node == null) { Console.WriteLine($"  no Ethernet port found on {devName} - IP not set"); continue; }
                if (subnet == null) subnet = node.CreateAndConnectToSubnet(SubnetName);
                else node.ConnectToSubnet(subnet);
                node.SetAttribute("Address", ip);
                Console.WriteLine($"        IP {ip} on {SubnetName}");
            }
        }

        // 4 + 5. Tags, UDTs, blocks, compile for each PLC
        int errors = 0;
        var plcs = FindPlcs(project);
        if (plcs.Count == 0) { Console.WriteLine("No PLC in project after hardware step."); return 1; }
        foreach (var plc in plcs)
        {
            var plcDir = Path.Combine(jobDir, plc.Name);
            if (Directory.Exists(plcDir))
            {
                Console.WriteLine($"PLC {plc.Name} from {plcDir}");
                PrintInterfaceConstants(plc);
                ImportTags(plc, Path.Combine(plcDir, "tags.txt"));
                var from = ImportConstants(plc, plcDir);
                errors += ImportScl(plc, from);
                errors += ImportAll(plc, from);
            }
            else Console.WriteLine($"No folder {plcDir} - {plc.Name} gets no blocks");
            errors += CompileAndReport(plc);
        }

        // 6. Save
        project.Save();
        Console.WriteLine("Saved: " + project.Path.FullName);
        Console.WriteLine(errors == 0 ? "BUILD OK" : $"BUILD FAILED: {errors} error(s)");
        Console.WriteLine();
        Console.WriteLine(Disclaimer);
        return errors == 0 ? 0 : 2;
    }

    // Splits a one-file job into real files. "@@@ <path>" starts each file. Written as UTF-8 with BOM.
    static void Unpack(string jobFile, string outDir)
    {
        Console.WriteLine($"Unpacking {jobFile}");
        Console.WriteLine($"     -> {outDir}");
        Directory.CreateDirectory(outDir);
        var rootFull = Path.GetFullPath(outDir).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;

        string current = null;
        var sb = new StringBuilder();
        int count = 0;

        void Flush()
        {
            if (current == null) return;
            var path = Path.GetFullPath(Path.Combine(outDir, current));
            if (!path.StartsWith(rootFull, StringComparison.OrdinalIgnoreCase))
                throw new Exception("File path leaves the job folder: " + current);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            File.WriteAllText(path, sb.ToString(), new UTF8Encoding(true));
            Console.WriteLine("  wrote " + current);
            count++;
        }

        foreach (var line in File.ReadAllLines(jobFile))
        {
            if (line.StartsWith("@@@ "))
            {
                Flush();
                current = line.Substring(4).Trim().Replace('/', Path.DirectorySeparatorChar);
                sb.Clear();
            }
            else if (current != null) sb.AppendLine(line);
        }
        Flush();
        if (count == 0) throw new Exception("No '@@@ <file>' sections found in " + jobFile);
    }

    // Use an open TIA that has no project.
    // Else, if a TIA has an SDBuild project open (one under Openness\Projects), save + close it and reuse that window.
    // Else start a new TIA window. Projects anywhere else are never touched.
    static TiaPortal GetEmptyTia()
    {
        var procs = TiaPortal.GetProcesses().ToList();
        foreach (var proc in procs)
            if (proc.ProjectPath == null)
            {
                Console.WriteLine("Attaching to open TIA Portal with no project (click 'Yes to all' if TIA asks)");
                return proc.Attach();
            }

        var ours = Path.GetFullPath(ProjectsDir).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        foreach (var proc in procs)
            if (proc.ProjectPath != null && proc.ProjectPath.FullName.StartsWith(ours, StringComparison.OrdinalIgnoreCase))
            {
                Console.WriteLine($"TIA has an earlier SDBuild project open ({proc.ProjectPath.Name}) - saving and closing it");
                var tia = proc.Attach();
                foreach (var p in tia.Projects.ToList()) { p.Save(); p.Close(); }
                return tia;
            }

        Console.WriteLine("No empty TIA open - starting a new TIA Portal window...");
        return new TiaPortal(TiaPortalMode.WithUserInterface);
    }

    // tags.txt: Table | Name | DataType | Address   (# comments and blank lines ignored)
    static void ImportTags(PlcSoftware plc, string file)
    {
        if (!File.Exists(file)) return;
        int ok = 0, fail = 0;
        foreach (var raw in File.ReadAllLines(file))
        {
            var line = raw.Trim();
            if (line == "" || line.StartsWith("#")) continue;
            var p = line.Split('|').Select(x => x.Trim()).ToArray();
            if (p.Length < 4) { Console.WriteLine("  bad tag line (need Table | Name | DataType | Address): " + line); fail++; continue; }
            try
            {
                var table = plc.TagTableGroup.TagTables.Find(p[0]) ?? plc.TagTableGroup.TagTables.Create(p[0]);
                table.Tags.Create(p[1], p[2], p[3]);
                ok++;
            }
            catch (Exception ex) { Console.WriteLine($"  FAIL  tag {p[1]}: {ex.Message}"); fail++; }
        }
        Console.WriteLine($"  tags: {ok} created, {fail} failed");
    }

    // Every *.scl in dir (sorted by name): add as external source (replacing one with the same name),
    // then generate blocks from it. Reflection so the build doesn't depend on which DLL holds these types.
    // Returns how many files failed.
    static int ImportScl(PlcSoftware plc, string dir)
    {
        int fails = 0;
        foreach (var file in Directory.GetFiles(dir, "*.scl").OrderBy(f => f, StringComparer.OrdinalIgnoreCase))
        {
            var name = Path.GetFileName(file);
            try
            {
                var grp = plc.GetType().GetProperty("ExternalSourceGroup").GetValue(plc);
                var srcs = grp.GetType().GetProperty("ExternalSources").GetValue(grp);
                var old = srcs.GetType().GetMethod("Find", new[] { typeof(string) })?.Invoke(srcs, new object[] { name });
                if (old != null) old.GetType().GetMethod("Delete", Type.EmptyTypes).Invoke(old, null);

                var src = srcs.GetType().GetMethod("CreateFromFile", new[] { typeof(string), typeof(string) })
                              .Invoke(srcs, new object[] { name, file });
                var gen = src.GetType().GetMethods()
                             .Where(m => m.Name == "GenerateBlocksFromSource")
                             .OrderBy(m => m.GetParameters().Length).First();
                var args = gen.GetParameters()
                              .Select(p => p.ParameterType.IsEnum ? Enum.ToObject(p.ParameterType, 0)
                                         : p.HasDefaultValue ? p.DefaultValue : null).ToArray();
                gen.Invoke(src, args);
                Console.WriteLine($"  OK    SCL  {name}");
            }
            catch (Exception ex)
            {
                fails++;
                Console.WriteLine($"  FAIL  SCL  {name}");
                for (var e = ex; e != null; e = e.InnerException)
                    if (!(e is TargetInvocationException)) Console.WriteLine("        " + e.Message);
            }
        }
        return fails;
    }

    // Prints the PLC's interface system constants (e.g. Local~PROFINET_interface_1) so SCL can use the right name.
    static void PrintInterfaceConstants(PlcSoftware plc)
    {
        foreach (var table in AllTagTables(plc.TagTableGroup))
        {
            if (!(table.GetType().GetProperty("SystemConstants")?.GetValue(table) is System.Collections.IEnumerable consts)) continue;
            foreach (var c in consts)
            {
                string Get(string p) => c.GetType().GetProperty(p)?.GetValue(c)?.ToString() ?? "";
                var n = Get("Name"); var t = Get("DataTypeName");
                if (t.IndexOf("Interface", StringComparison.OrdinalIgnoreCase) >= 0 || n.IndexOf("PROFINET", StringComparison.OrdinalIgnoreCase) >= 0)
                    Console.WriteLine($"  const {n} : {t} = {Get("Value")}");
            }
        }
    }

    // Imports every .s7dcl in dir. Order: UDTs -> FCs/FBs -> DBs -> OBs. Failed ones retried up to 3 passes.
    // Returns how many files never made it in.
    static int ImportAll(PlcSoftware plc, string dir)
    {
        var pending = Directory.GetFiles(dir, "*.s7dcl")
            .Select(f => new { Name = Path.GetFileNameWithoutExtension(f), Kind = KindOrder(f) })
            .OrderBy(x => x.Kind)
            .ToList();

        for (int pass = 1; pass <= 3 && pending.Count > 0; pass++)
        {
            var failed = pending.Where(x => !ImportOne(plc, dir, x.Name, x.Kind == 0)).ToList();
            pending = failed;
            if (pending.Count > 0 && pass < 3) Console.WriteLine($"  retrying {pending.Count} file(s)...");
        }
        return pending.Count;
    }

    static bool ImportOne(PlcSoftware plc, string dir, string name, bool isType)
    {
        try
        {
            object r = isType
                ? (object)HomeOfType(plc, name).Types.ImportFromDocuments(new DirectoryInfo(dir), name, ImportDocumentOptions.Override)
                : HomeOf(plc, name).Blocks.ImportFromDocuments(new DirectoryInfo(dir), name, ImportDocumentOptions.Override);
            var state = r.GetType().GetProperty("State")?.GetValue(r)?.ToString();
            var label = isType ? "UDT  " : "     ";
            if (state == "Success") { Console.WriteLine($"  OK    {label}{name}"); return true; }
            Console.WriteLine($"  FAIL  {label}{name}: {state}");
            PrintImportMessages(r);
            return false;
        }
        catch (Exception ex) { Console.WriteLine($"  FAIL  {name}: {ex.Message}"); return false; }
    }

    // Prints the text of every message in an import result (works for blocks and UDTs).
    static void PrintImportMessages(object result)
    {
        if (!(result.GetType().GetProperty("Messages")?.GetValue(result) is System.Collections.IEnumerable msgs)) return;
        foreach (var m in msgs)
        {
            var text = m?.GetType().GetProperty("Message")?.GetValue(m)?.ToString() ?? m?.ToString();
            Console.WriteLine("        " + text);
        }
    }

    // Reads the keyword in the file to decide import order.
    static int KindOrder(string file)
    {
        var m = Regex.Match(File.ReadAllText(file),
            @"^\s*(TYPE|FUNCTION_BLOCK|FUNCTION|DATA_BLOCK|ORGANIZATION_BLOCK)\b", RegexOptions.Multiline);
        switch (m.Groups[1].Value)
        {
            case "TYPE": return 0;
            case "FUNCTION":
            case "FUNCTION_BLOCK": return 1;
            case "DATA_BLOCK": return 2;
            case "ORGANIZATION_BLOCK": return 3;
            default: return 4;
        }
    }

    // Compiles the PLC and prints every error/warning with where it is.
    static int CompileAndReport(PlcSoftware plc)
    {
        var r = plc.GetService<ICompilable>().Compile();
        Console.WriteLine($"Compile {plc.Name}: {r.State}   errors={r.ErrorCount}   warnings={r.WarningCount}");
        PrintMessages(r.Messages, "  ");
        return r.ErrorCount;
    }

    static void PrintMessages(CompilerResultMessageComposition msgs, string indent)
    {
        foreach (CompilerResultMessage m in msgs)
        {
            if (m.State != CompilerResultState.Error && m.State != CompilerResultState.Warning) continue;
            Console.WriteLine($"{indent}{m.State}: {m.Path}  {m.Description}");
            PrintMessages(m.Messages, indent + "  ");
        }
    }


    // ================= HMI (WinCC Unified, all through reflection) =================
    // Spec file, one command per line, fields split by |, # = comment:
    //   prefix | Gen_                       generated items start with this; they are deleted and rebuilt each run
    //   connection | HMI_Connection_1       optional; default = first HMI connection in the project
    //   click | <HMI tag>                   tag that button taps write their click code to
    //   pagetag | <HMI tag>                 tag used by "page" visibility
    //   tag | <HMI tag> | <PLC tag>         create HMI tag if missing (e.g. Gate_DB_R{11} | Gate_DB.R[11])
    //   screen | <name> [| W | H]           find/create screen, delete its items that start with prefix
    //   page | <n> | all                    following items only visible when pagetag == n (all = always)
    //   button | Name | L | T | W | H | Text | Click [| FontSize]
    //   text   | Name | L | T | W | H | Text [| FontSize]
    //   label  | Name | L | T | W | H | Tag [| FontSize]      text shown from a (String) tag
    //   field  | Name | L | T | W | H | Tag [| FontSize]      IO field showing a tag (ProcessValue)
    //   rect   | Name | L | T | W | H | #RRGGBB [| corner radius]                rectangle: panels, tanks, lamps
    //   start  | <screen name>              screen the panel opens with
    //   dyn    | Name | Property | Tag [| a..b=v ; c..d=v]   tag dynamization, optional range table (#RRGGBB, true/false, numbers)
    //   set    | Name | Property.Path | Value                 set any property (enums by name)
    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Hmi(string specFile)
    {
        specFile = Path.GetFullPath(specFile);
        if (!File.Exists(specFile)) { Console.WriteLine("Not found: " + specFile); return 1; }
        var project = Connect();
        if (project == null) return 1;
        var hmi = FindHmi(project);
        if (hmi == null) { Console.WriteLine("No WinCC Unified HMI found in the project."); return 1; }

        string prefix = "Gen_", connection = null, clickTag = null, pageTag = null, page = null;

        // Tags need an HMI connection - check before doing anything
        var allLines = File.ReadAllLines(specFile);
        if (allLines.Any(l => l.Trim().StartsWith("tag ", StringComparison.OrdinalIgnoreCase) || l.Trim().StartsWith("tag|", StringComparison.OrdinalIgnoreCase)))
        {
            var conns = ((System.Collections.IEnumerable)Get(hmi, "Connections")).Cast<object>().Select(c => Get(c, "Name") as string).ToList();
            Console.WriteLine("HMI connections found: " + (conns.Count == 0 ? "none" : string.Join(", ", conns)));
            if (conns.Count == 0) { Console.WriteLine("Create an HMI connection between the HMI and the PLC in TIA (Network view > Connections > HMI connection), Ctrl+S, then rerun."); return 1; }
        }
        object items = null;
        bool noCorners = false;
        int ok = 0, fail = 0, n = 0;

        foreach (var raw in allLines)
        {
            n++;
            if (n % 100 == 0) Console.WriteLine($"  line {n} of {allLines.Length}...");
            var line = raw.Trim();
            if (line == "" || line.StartsWith("#")) continue;
            var p = line.Split('|').Select(x => x.Trim()).ToArray();
            string F(int i) => i < p.Length ? p[i] : "";
            try
            {
                object item = null;
                switch (p[0].ToLower())
                {
                    case "prefix": prefix = F(1); continue;
                    case "connection": connection = F(1); continue;
                    case "click": clickTag = F(1); continue;
                    case "pagetag": pageTag = F(1); continue;
                    case "page": page = F(1).ToLower() == "all" ? null : F(1); continue;
                    case "tag":
                        if (EnsureTag(hmi, F(1), F(2), ref connection)) ok++;
                        continue;
                    case "screen":
                    {
                        var screens = Get(hmi, "Screens");
                        var screen = Call(screens, "Find", F(1)) ?? Call(screens, "Create", F(1));
                        if (F(2) != "") Set(screen, "Width", int.Parse(F(2)));
                        if (F(3) != "") Set(screen, "Height", int.Parse(F(3)));
                        items = Get(screen, "ScreenItems");
                        int del = 0;
                        foreach (var it in ((System.Collections.IEnumerable)items).Cast<object>().ToList())
                            if ((Get(it, "Name") as string ?? "").StartsWith(prefix)) { Call(it, "Delete"); del++; }
                        Console.WriteLine($"Screen {F(1)}: removed {del} old {prefix}* item(s)");
                        continue;
                    }
                    case "button":
                        item = NewItem(items, "Siemens.Engineering.HmiUnified.UI.Widgets.HmiButton", prefix + F(1), p);
                        SetText(item, F(6));
                        if (F(7) != "")
                        {
                            if (clickTag == null) throw new Exception("button with a click code but no 'click | <tag>' line");
                            var ehs = Get(item, "EventHandlers");
                            var h = Call(ehs, "Find", "Tapped") ?? Call(ehs, "Create", "Tapped");
                            Set(Get(h, "Script"), "ScriptCode", $"\nHMIRuntime.Tags.SysFct.SetTagValue(\"{clickTag}\", {F(7)});\n");
                        }
                        if (F(8) != "") SetPath(item, "Font.Size", ParseValue(F(8)));
                        break;
                    case "rect":
                        item = NewItem(items, "Siemens.Engineering.HmiUnified.UI.Shapes.HmiRectangle", prefix + F(1), p);
                        SetPath(item, "BackColor", ParseValue(F(6)));
                        SetPath(item, "BorderWidth", 0);
                        // Round corners are only looks: without them the rectangle still has to work
                        if (F(7) != "")
                            try { foreach (var c in new[] { "TopLeft", "TopRight", "BottomLeft", "BottomRight" }) SetPath(item, $"Corners.{c}Radius", ParseValue(F(7))); }
                            catch (Exception ex) { if (!noCorners) Console.WriteLine("  Square corners: " + Unwrap(ex).Message); noCorners = true; }
                        break;
                    case "start":
                        Set(Get(hmi, "RuntimeSettings"), "StartScreen", F(1));
                        ok++;
                        continue;
                    case "text":
                        item = NewItem(items, "Siemens.Engineering.HmiUnified.UI.Shapes.HmiText", prefix + F(1), p);
                        SetText(item, F(6));
                        if (F(7) != "") SetPath(item, "Font.Size", ParseValue(F(7)));
                        break;
                    case "label":
                        item = NewItem(items, "Siemens.Engineering.HmiUnified.UI.Shapes.HmiText", prefix + F(1), p);
                        Dyn(item, "Text", F(6), "");
                        if (F(7) != "") SetPath(item, "Font.Size", ParseValue(F(7)));
                        break;
                    case "field":
                        item = NewItem(items, "Siemens.Engineering.HmiUnified.UI.Widgets.HmiIOField", prefix + F(1), p);
                        Dyn(item, "ProcessValue", F(6), "");
                        if (F(7) != "") SetPath(item, "Font.Size", ParseValue(F(7)));
                        break;
                    case "dyn":
                        Dyn(FindItem(items, prefix + F(1)), F(2), F(3), F(4));
                        ok++;
                        continue;
                    case "set":
                        SetPath(FindItem(items, prefix + F(1)), F(2), ParseValue(F(3)));
                        ok++;
                        continue;
                    default:
                        throw new Exception("unknown command '" + p[0] + "'");
                }
                // page visibility for new items
                if (page != null)
                {
                    if (pageTag == null) throw new Exception("'page' used but no 'pagetag | <tag>' line");
                    Set(item, "Visible", false);
                    Dyn(item, "Visible", pageTag, $"{page}..{page}=true");
                }
                ok++;
            }
            catch (Exception ex)
            {
                fail++;
                Console.WriteLine($"  FAIL  line {n}: {line}");
                Console.WriteLine("        " + Unwrap(ex).Message);
            }
        }
        project.Save();
        Console.WriteLine($"HMI done: {ok} OK, {fail} failed. Project saved. Compile the HMI in TIA (Software, rebuild all).");
        return fail == 0 ? 0 : 2;
    }

    // Prints every property of one screen item (and of its dynamizations/event handlers) - for probing hand-made items.
    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Dump(string screenName, string itemName)
    {
        var project = Connect();
        if (project == null) return 1;
        var hmi = FindHmi(project);
        if (hmi == null) { Console.WriteLine("No WinCC Unified HMI found."); return 1; }
        var screen = Call(Get(hmi, "Screens"), "Find", screenName);
        if (screen == null) { Console.WriteLine("No screen " + screenName); return 1; }
        var item = FindItem(Get(screen, "ScreenItems"), itemName);
        Console.WriteLine($"{itemName}: {item.GetType().FullName}");
        DumpProps(item, "  ", 0);
        return 0;
    }

    static void DumpProps(object o, string indent, int depth)
    {
        foreach (var pi in o.GetType().GetProperties(BindingFlags.Public | BindingFlags.Instance))
        {
            if (pi.GetIndexParameters().Length > 0) continue;
            object v;
            try { v = pi.GetValue(o); } catch (Exception ex) { v = "(error: " + Unwrap(ex).Message + ")"; }
            Console.WriteLine($"{indent}{pi.Name} = {v}");
            if (depth < 2 && v != null && (pi.Name == "Dynamizations" || pi.Name == "EventHandlers" || pi.Name == "Font" || pi.Name == "Text"))
            {
                if (v is System.Collections.IEnumerable list && !(v is string))
                    foreach (var e in list) { Console.WriteLine($"{indent}  - {e}"); DumpProps(e, indent + "    ", depth + 1); }
                else DumpProps(v, indent + "    ", depth + 1);
            }
        }
    }

    static object FindHmi(Project project)
    {
        foreach (var d in AllDevices(project))
            foreach (var di in AllItems(d.DeviceItems))
            {
                var sw = di.GetService<SoftwareContainer>()?.Software;
                if (sw != null && sw.GetType().Name.Contains("Hmi")) return sw;
            }
        return null;
    }

    static object NewItem(object items, string typeName, string name, string[] p)
    {
        if (items == null) throw new Exception("no 'screen' line before this item");
        var item = CallGeneric(items, "Create", FindType(typeName), name);
        Set(item, "Left", int.Parse(p[2])); Set(item, "Top", int.Parse(p[3]));
        Set(item, "Width", int.Parse(p[4])); Set(item, "Height", int.Parse(p[5]));
        return item;
    }

    static object FindItem(object items, string name)
    {
        if (items == null) throw new Exception("no 'screen' line before this command");
        foreach (var it in (System.Collections.IEnumerable)items)
            if ((Get(it, "Name") as string) == name) return it;
        throw new Exception("no item " + name);
    }

    // Returns true if the tag was created.
    static bool EnsureTag(object hmi, string name, string plcTag, ref string connection)
    {
        var tags = Get(hmi, "Tags");
        if (Call(tags, "Find", name) != null) return false;
        if (connection == null)
        {
            foreach (var c in (System.Collections.IEnumerable)Get(hmi, "Connections")) { connection = Get(c, "Name") as string; break; }
            if (connection == null) throw new Exception("No HMI connection in the project - create one in TIA first (Network view > Connections)");
            Console.WriteLine("Using HMI connection " + connection);
        }
        var t = Call(tags, "Create", name, "Default tag table");
        Set(t, "Connection", connection);
        Set(t, "PlcTag", plcTag);
        return true;
    }

    // Tag dynamization. ranges: "" (show tag directly) or "a..b=v ; c..d=v".
    static void Dyn(object item, string prop, string tag, string ranges)
    {
        var dyns = Get(item, "Dynamizations");
        var old = Call(dyns, "Find", prop);
        if (old != null) Call(old, "Delete");
        var d = CallGeneric(dyns, "Create", FindType("TagDynamization"), prop);
        Set(d, "Tag", tag);
        if (string.IsNullOrWhiteSpace(ranges)) return;
        var mt = Get(Get(d, "ValueConverter"), "MappingTable");
        if (mt.GetType().GetProperty("ConditionType")?.CanWrite == true) Set(mt, "ConditionType", "Range");
        foreach (var part in ranges.Split(';').Select(x => x.Trim()).Where(x => x != ""))
        {
            var m = Regex.Match(part, @"^(-?\d+)\.\.(-?\d+)=(.+)$");
            if (!m.Success) throw new Exception("bad range '" + part + "' (need a..b=value)");
            var e = CallGeneric(Get(mt, "Entries"), "Create", FindType("MappingTableEntryRange"));
            if (e.GetType().GetProperty("RangeType")?.CanWrite == true) Set(e, "RangeType", "Range");
            Set(e, "From", int.Parse(m.Groups[1].Value));
            Set(e, "To", int.Parse(m.Groups[2].Value));
            var v = ParseValue(m.Groups[3].Value.Trim());
            Set(e, "Value", v);
            if (v.GetType().Name == "Color") Set(e, "AlternateValue", v);
        }
    }

    // Static (formatted) text: try <body><p>..</p></body>, then plain text, on every language entry.
    static void SetText(object item, string text)
    {
        var t = Get(item, "Text");
        var entries = t?.GetType().GetProperty("Items")?.GetValue(t) as System.Collections.IEnumerable;
        if (entries == null) throw new Exception("item has no Text.Items");
        int count = 0;
        foreach (var e in entries)
        {
            count++;
            try { Set(e, "Text", "<body><p>" + System.Security.SecurityElement.Escape(text) + "</p></body>"); }
            catch { Set(e, "Text", text); }
        }
        if (count == 0) throw new Exception("Text.Items is empty");
    }

    static object ParseValue(string s)
    {
        if (s.Equals("true", StringComparison.OrdinalIgnoreCase)) return true;
        if (s.Equals("false", StringComparison.OrdinalIgnoreCase)) return false;
        if (s.StartsWith("#") && (s.Length == 7 || s.Length == 9))
        {
            var hex = s.Substring(1);
            int a = 255, i = 0;
            if (hex.Length == 8) { a = Convert.ToInt32(hex.Substring(0, 2), 16); i = 2; }
            int r = Convert.ToInt32(hex.Substring(i, 2), 16), g = Convert.ToInt32(hex.Substring(i + 2, 2), 16), b = Convert.ToInt32(hex.Substring(i + 4, 2), 16);
            var ct = Type.GetType("System.Drawing.Color, System.Drawing, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b03f5f7f11d50a3a", true);
            return ct.GetMethod("FromArgb", new[] { typeof(int), typeof(int), typeof(int), typeof(int) }).Invoke(null, new object[] { a, r, g, b });
        }
        if (int.TryParse(s, NumberStyles.Integer, CultureInfo.InvariantCulture, out var iv)) return iv;
        if (double.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out var dv)) return dv;
        return s;
    }

    // ---- reflection helpers ----
    static object Get(object o, string p)
    {
        var pi = o.GetType().GetProperty(p) ?? throw new Exception($"{o.GetType().Name} has no property {p}");
        return pi.GetValue(o);
    }

    static void Set(object o, string p, object v)
    {
        var pi = o.GetType().GetProperty(p) ?? throw new Exception($"{o.GetType().Name} has no property {p}");
        if (!pi.CanWrite) throw new Exception($"{o.GetType().Name}.{p} is read-only");
        var pt = Nullable.GetUnderlyingType(pi.PropertyType) ?? pi.PropertyType;
        if (v is string s && pt.IsEnum) v = Enum.Parse(pt, s);
        else if (v is IConvertible && pt != typeof(object) && !pt.IsInstanceOfType(v)) v = Convert.ChangeType(v, pt, CultureInfo.InvariantCulture);
        pi.SetValue(o, v);
    }

    static void SetPath(object o, string path, object v)
    {
        var parts = path.Split('.');
        for (int i = 0; i < parts.Length - 1; i++) o = Get(o, parts[i]);
        Set(o, parts[parts.Length - 1], v);
    }

    // Calls a non-generic method by name. String arguments are converted to enum parameters (e.g. "Tapped").
    static object Call(object o, string m, params object[] a)
    {
        foreach (var mi in o.GetType().GetMethods().Where(x => x.Name == m && !x.IsGenericMethodDefinition && x.GetParameters().Length == a.Length))
        {
            var ps = mi.GetParameters();
            var args = new object[a.Length];
            bool fits = true;
            for (int i = 0; i < a.Length && fits; i++)
            {
                var pt = ps[i].ParameterType;
                if (a[i] == null || pt.IsInstanceOfType(a[i])) args[i] = a[i];
                else if (pt.IsEnum && a[i] is string s && Enum.GetNames(pt).Any(nm => nm.Equals(s, StringComparison.OrdinalIgnoreCase)))
                    args[i] = Enum.Parse(pt, s, true);
                else fits = false;
            }
            if (fits) return mi.Invoke(o, args);
        }
        var sigs = string.Join("; ", o.GetType().GetMethods().Where(x => x.Name == m)
                        .Select(x => m + "(" + string.Join(", ", x.GetParameters().Select(pp => pp.ParameterType.Name)) + ")"));
        throw new Exception($"{o.GetType().Name}: no {m} that takes ({string.Join(", ", a.Select(x => x?.GetType().Name ?? "null"))}). Has: {(sigs == "" ? "none" : sigs)}");
    }

    static object CallGeneric(object o, string m, Type t, params object[] a)
    {
        var mi = o.GetType().GetMethods().FirstOrDefault(x => x.Name == m && x.IsGenericMethodDefinition && x.GetParameters().Length == a.Length)
                 ?? throw new Exception($"{o.GetType().Name} has no generic method {m} with {a.Length} parameter(s)");
        return mi.MakeGenericMethod(t).Invoke(o, a);
    }

    static Type FindType(string name)
    {
        for (int pass = 0; pass < 2; pass++)
        {
            foreach (var asm in AppDomain.CurrentDomain.GetAssemblies().Where(x => x.GetName().Name.StartsWith("Siemens.Engineering")))
            {
                Type[] types;
                try { types = asm.GetTypes(); } catch (ReflectionTypeLoadException ex) { types = ex.Types.Where(x => x != null).ToArray(); }
                var t = types.FirstOrDefault(x => x.FullName == name) ?? (name.Contains(".") ? null : types.FirstOrDefault(x => x.Name == name));
                if (t != null) return t;
            }
            if (pass == 0)
                foreach (var f in Directory.GetFiles(ApiPath, "Siemens.Engineering*.dll"))
                    try { Assembly.LoadFrom(f); } catch { }
        }
        throw new Exception("type not found: " + name);
    }

    static Exception Unwrap(Exception ex)
    {
        while (ex is TargetInvocationException && ex.InnerException != null) ex = ex.InnerException;
        return ex;
    }

    // ================= HELPERS =================
    static Project Connect()
    {
        Console.WriteLine("Connecting to TIA Portal... (click 'Yes to all' if TIA asks)");
        var proc = TiaPortal.GetProcesses().FirstOrDefault(p => p.ProjectPath != null);
        if (proc == null) { Console.WriteLine("No TIA Portal with an open project."); return null; }
        var project = proc.Attach().Projects.FirstOrDefault();
        if (project == null) { Console.WriteLine("No project open."); return null; }
        Console.WriteLine("Project: " + project.Name);
        return project;
    }

    // First network node (Ethernet/PROFINET port) found under these device items.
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

    // Every block, including ones inside block folders. rel = folder path inside TIA.
    static IEnumerable<(PlcBlock, string)> AllBlocks(PlcBlockGroup g, string rel)
    {
        foreach (PlcBlock b in g.Blocks) yield return (b, rel);
        foreach (PlcBlockUserGroup sub in g.Groups)
            foreach (var x in AllBlocks(sub, Path.Combine(rel, sub.Name))) yield return x;
    }

    // Every UDT, including ones inside type folders.
    static IEnumerable<(PlcType, string)> AllTypes(PlcTypeGroup g, string rel)
    {
        foreach (PlcType t in g.Types) yield return (t, rel);
        foreach (PlcTypeUserGroup sub in g.Groups)
            foreach (var x in AllTypes(sub, Path.Combine(rel, sub.Name))) yield return x;
    }

    // Every tag table, including ones inside tag folders.
    static IEnumerable<PlcTagTable> AllTagTables(PlcTagTableGroup g)
    {
        foreach (PlcTagTable t in g.TagTables) yield return t;
        foreach (PlcTagTableUserGroup sub in g.Groups)
            foreach (var x in AllTagTables(sub)) yield return x;
    }

    // Every device, including ones inside device folders.
    static IEnumerable<Device> AllDevices(Project project)
    {
        foreach (Device d in project.Devices) yield return d;
        foreach (DeviceUserGroup g in project.DeviceGroups)
            foreach (var d in GroupDevices(g)) yield return d;
    }

    static IEnumerable<Device> GroupDevices(DeviceUserGroup g)
    {
        foreach (Device d in g.Devices) yield return d;
        foreach (DeviceUserGroup sub in g.Groups)
            foreach (var d in GroupDevices(sub)) yield return d;
    }

    // Every item inside a device (CPU, modules, ports...), all levels deep.
    static IEnumerable<DeviceItem> AllItems(DeviceItemComposition items)
    {
        foreach (DeviceItem di in items)
        {
            yield return di;
            foreach (var x in AllItems(di.DeviceItems)) yield return x;
        }
    }

    // Every PLC software in the project.
    static List<PlcSoftware> FindPlcs(Project project)
    {
        var list = new List<PlcSoftware>();
        foreach (var d in AllDevices(project))
            foreach (var di in AllItems(d.DeviceItems))
                if (di.GetService<SoftwareContainer>()?.Software is PlcSoftware plc) list.Add(plc);
        return list;
    }
}
