using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Text;
using Siemens.Engineering;
using Siemens.Engineering.HW;
using Siemens.Engineering.SW;
using Siemens.Engineering.SW.Tags;

// SDBuild extras: PLC user constants (used by build and add) and IO cards (their own command).
// All new Openness calls go through reflection, so a difference between API versions gives a message, not a tool that won't compile.
static partial class Program
{
    // ================= CONSTANTS =================
    // <PlcName>\constants.txt    Table | Name | DataType | Value      PLC user constants, for array ends and the like

    static List<(string table, string name, string type, string value)> ReadConstants(string dir) =>
        ReadTags(Path.Combine(dir, "constants.txt")).ToList();

    static object FindConstant(PlcSoftware plc, string name)
    {
        foreach (var t in AllTagTables(plc.TagTableGroup))
        {
            var c = Call(Get(t, "UserConstants"), "Find", name);
            if (c != null) return c;
        }
        return null;
    }

    // Creates the constants before any block is made. Returns the folder to take the blocks from:
    // the same one, or a copy with the numbers typed in when this TIA refuses the constants. So the build goes on either way.
    static string ImportConstants(PlcSoftware plc, string dir)
    {
        var list = ReadConstants(dir);
        if (list.Count == 0) return dir;
        try
        {
            foreach (var (table, name, type, value) in list)
            {
                if (FindConstant(plc, name) != null) continue;
                var t = plc.TagTableGroup.TagTables.Find(table) ?? plc.TagTableGroup.TagTables.Create(table);
                Call(Get(t, "UserConstants"), "Create", name, type, value);
                if (FindConstant(plc, name) == null) throw new Exception($"{name} isn't there after creating it");
            }
            Console.WriteLine($"  constants: {list.Count} OK");
            return dir;
        }
        catch (Exception ex)
        {
            Console.WriteLine("  constants: TIA refused them: " + Unwrap(ex).Message);
            Console.WriteLine("  Going on with the numbers typed into the arrays. Paste this message back, so it can be fixed.");
            var copy = dir + "_numbers";
            Directory.CreateDirectory(copy);
            foreach (var f in Directory.GetFiles(dir))
            {
                var text = File.ReadAllText(f);
                if (f.EndsWith(".scl") || f.EndsWith(".s7dcl"))
                    foreach (var (_, name, _, value) in list) text = text.Replace("\"" + name + "\"", value);
                File.WriteAllText(Path.Combine(copy, Path.GetFileName(f)), text, new UTF8Encoding(true));
            }
            return copy;
        }
    }

    // ================= CARDS =================
    // Adds IO cards to the rack of the CPU in the project that's open in TIA. Never saves.
    //   SDBuild cards <file> [--dry]
    // File, one card per line, # = comment. The firmware is taken from TIA's own catalog (newest one the rack accepts):
    //   PlcName | Card name | Article number | Input start or - | Output start or - [| 4-20mA]
    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Cards(string file, bool dry)
    {
        file = Path.GetFullPath(file);
        if (!File.Exists(file)) { Console.WriteLine("Not found: " + file); return 1; }
        var cards = File.ReadAllLines(file).Where(l => l.Trim() != "" && !l.TrimStart().StartsWith("#")).Select(l => l.Split('|').Select(x => x.Trim()).ToArray()).ToList();
        foreach (var c in cards.Where(c => c.Length < 5)) { Console.WriteLine("Bad line (need PlcName | Card name | Article number | Input start | Output start): " + string.Join(" | ", c)); return 1; }

        var open = TiaPortal.GetProcesses().Where(p => p.ProjectPath != null).ToList();
        if (open.Count != 1) { Console.WriteLine(open.Count == 0 ? "No TIA Portal with an open project." : "More than one project is open. Close the others first."); return 1; }
        Console.WriteLine("Connecting to TIA Portal... (click 'Yes to all' if TIA asks)");
        var tia = open[0].Attach();
        var project = tia.Projects.First();
        Console.WriteLine("Project: " + project.Name);
        var catalog = Get(tia, "HardwareCatalog");

        int ok = 0, fail = 0;
        foreach (var c in cards)
        {
            string plcName = c[0], name = c[1], article = c[2];
            try
            {
                var station = AllDevices(project).FirstOrDefault(d => AllItems(d.DeviceItems).Any(i => i.Name == plcName))
                              ?? throw new Exception("no PLC called " + plcName);
                if (AllItems(station.DeviceItems).Any(i => i.Name == name)) { Console.WriteLine($"  there    {name}"); ok++; continue; }

                var types = Versions(catalog, article);
                if (types.Count == 0) throw new Exception($"{article} isn't in this TIA's hardware catalog");
                var (host, slot, type) = FindSlot(station, types, name);
                if (host == null) throw new Exception("the rack takes none of these: " + string.Join(", ", types));
                if (dry) { Console.WriteLine($"  WOULD ADD  {name}  {type}  slot {slot}"); ok++; continue; }

                var card = (DeviceItem)Call(host, "PlugNew", type, name, slot);
                Console.WriteLine($"  added    {name}  {type}  slot {slot}");
                var parts = new[] { card }.Concat(AllItems(card.DeviceItems)).ToList();
                if (c[3] != "-") SetStart(parts, "Input", int.Parse(c[3]));
                if (c[4] != "-") SetStart(parts, "Output", int.Parse(c[4]));
                if (c.Length > 5 && c[5] == "4-20mA") SetCurrent(parts);
                ok++;
            }
            catch (Exception ex) { Console.WriteLine($"  FAIL     {name}: {Unwrap(ex).Message}"); fail++; }
        }
        Console.WriteLine();
        Console.WriteLine(fail == 0 ? "CARDS OK" : $"CARDS: {fail} not finished, see FAIL above. Do those by hand.");
        Console.WriteLine(dry ? "Dry run. Nothing was changed." : "The project is NOT saved. Look at the device view first.\n  Keep it: Ctrl+S in TIA.   Undo it: close the project without saving.");
        Console.WriteLine();
        Console.WriteLine(Disclaimer);
        return fail == 0 ? 0 : 2;
    }

    // Every firmware of an article in TIA's catalog, newest first.
    static List<string> Versions(object catalog, string article)
    {
        var found = Call(catalog, "Find", article) as IEnumerable;
        if (found == null) return new List<string>();
        return found.Cast<object>().Select(e => Get(e, "TypeIdentifier") as string)
            .Where(t => t != null && t.StartsWith("OrderNumber:" + article, StringComparison.OrdinalIgnoreCase)).Distinct()
            .OrderByDescending(t => System.Version.TryParse(t.Substring(t.LastIndexOf('/') + 1).TrimStart('V', 'v'), out var v) ? v : new System.Version(0, 0)).ToList();
    }

    // First free slot right of the CPU that takes the card. The rack is one of the station's top items.
    static (object host, int slot, string type) FindSlot(Device station, List<string> types, string name)
    {
        var hosts = station.DeviceItems.Cast<object>().Concat(new object[] { station }).ToList();
        foreach (var type in types)
            foreach (var host in hosts)
                for (int slot = 2; slot <= 31; slot++)
                {
                    bool can;
                    try { can = (bool)Call(host, "CanPlugNew", type, name, slot); } catch { break; }      // this item takes no cards
                    if (can) return (host, slot, type);
                }
        return (null, 0, null);
    }

    // The address sits on the card or on an item below it. Reads it back, because a refused address doesn't always give an error.
    static void SetStart(List<DeviceItem> parts, string io, int start)
    {
        foreach (var p in parts)
            foreach (var a in ((IEnumerable)Get(p, "Addresses")).Cast<object>().ToList())
                if (Get(a, "IoType").ToString() == io)
                {
                    if ((int)Get(a, "StartAddress") != start) Set(a, "StartAddress", start);
                    var now = (int)Get(a, "StartAddress");
                    if (now != start) throw new Exception($"added, but the {io.ToLower()} start address stayed {now} instead of {start}");
                    Console.WriteLine($"           {io.ToLower()} start address {start}");
                    return;
                }
        throw new Exception($"added, but no {io.ToLower()} address found on it");
    }

    // 4..20 mA on every analog input. Codes read from TIA V21, see skills/openness-ref/reference.md.
    // Channels that take their settings "From template" (how TIA adds a new card) refuse this. The card is fine then, only the range is a job by hand.
    static void SetCurrent(List<DeviceItem> parts)
    {
        int n = 0;
        try
        {
            foreach (var p in parts)
                foreach (Channel ch in p.Channels)
                {
                    foreach (var (key, value) in new[] { ("OperatingType", 3), ("OperatingRange", 16) })
                    {
                        if (!ch.GetAttributeInfos().Any(a => a.Name == key)) continue;
                        var cur = ch.GetAttribute(key);
                        if (Convert.ToInt32(cur) != value) ch.SetAttribute(key, cur.GetType().IsEnum ? Enum.ToObject(cur.GetType(), value) : Convert.ChangeType(value, cur.GetType()));
                    }
                    n++;
                }
            Console.WriteLine($"           {n} channels on 4..20 mA");
        }
        catch (Exception ex)
        {
            Console.WriteLine("           BY HAND: set 4..20 mA yourself. Properties > Module parameters > Channel template > Inputs: Current, 4..20 mA");
            Console.WriteLine("           (TIA said: " + Unwrap(ex).Message.Split('\n')[0].Trim() + ")");
        }
    }
}
