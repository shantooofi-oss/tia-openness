using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.RegularExpressions;
using Siemens.Engineering;
using Siemens.Engineering.HW.Features;

// WinCC Unified HMI export - READ-ONLY. Only property getters are used (no Set, Create, Delete, Save).
// Uses reflection like SDBuild's hmi/dump modes (proven on V21), so no Unified DLL reference is needed.
//
// Writes per HMI:  HMI_<name>\connections.txt
//                  HMI_<name>\tags.txt                 one line per HMI tag (all simple properties)
//                  HMI_<name>\screens\<screen>.txt     screen properties + every item with position, text, look (colors, font),
//                                                     dynamizations (property -> tag, ranges), events (script), faceplate interface
static partial class Program
{
    // Key item properties written on each item line (others are skipped to keep files small).
    static readonly string[] ItemProps = { "Left", "Top", "Width", "Height", "Visible", "Enabled", "Authorization" };

    static readonly string[] LookProps = { "BackColor", "ForeColor", "BorderColor", "BorderWidth", "Font.Size", "Font.Weight", "Font.Italic", "Corners.TopLeftRadius", "ReadOnly" };

    static object TryPath(object o, string path)
    {
        foreach (var p in path.Split('.')) o = TryGet(o, p);
        return o;
    }

    static IEnumerable<(object, string)> FindHmis(Project project)
    {
        var seen = new HashSet<string>();
        foreach (var d in AllDevices(project))
            foreach (var di in AllItems(d.DeviceItems))
            {
                var sw = di.GetService<SoftwareContainer>()?.Software;
                if (sw == null) continue;
                var typeName = sw.GetType().Name;
                if (!typeName.Contains("Hmi")) continue;
                var name = (TryGet(sw, "Name") as string) ?? d.Name;
                if (!seen.Add(name)) continue;
                if (typeName != "HmiSoftware")
                {
                    Log($"HMI {name}: type {typeName} is not WinCC Unified - not exported (not supported yet)");
                    continue;
                }
                yield return (sw, name);
            }
    }

    static void ExportHmi(object hmi, string hmiName, string outDir)
    {
        var dir = Path.Combine(outDir, "HMI_" + Safe(hmiName));
        var screensDir = Path.Combine(dir, "screens");
        Directory.CreateDirectory(screensDir);
        Log($"HMI: {hmiName}");

        // Connections
        var conns = Items(TryGet(hmi, "Connections")).Select(c => SimpleProps(c)).ToList();
        File.WriteAllLines(Path.Combine(dir, "connections.txt"), conns);
        Log($"  connections.txt: {conns.Count} connection(s)");

        // Tags
        var tags = Items(TryGet(hmi, "Tags")).Select(t => SimpleProps(t)).ToList();
        File.WriteAllLines(Path.Combine(dir, "tags.txt"), tags);
        Log($"  tags.txt: {tags.Count} tag(s)");

        // Screens
        int screens = 0, items = 0;
        foreach (var screen in AllScreens(hmi))
        {
            var sName = (TryGet(screen, "Name") as string) ?? ("Screen_" + screens);
            var lines = new List<string> { "SCREEN " + SimpleProps(screen) };
            foreach (var item in Items(TryGet(screen, "ScreenItems")))
            {
                lines.AddRange(ItemLines(item, "  "));
                items++;
            }
            File.WriteAllLines(Path.Combine(screensDir, Safe(sName) + ".txt"), lines);
            Log($"  OK    screen {sName}");
            screens++;
        }
        Log($"  {screens} screen(s), {items} item(s)");

        // Alarms: one line each. Written only when this panel type has them
        foreach (var kind in new[] { "DiscreteAlarms", "AnalogAlarms" })
        {
            var alarms = Items(TryGet(hmi, kind)).Select(SimpleProps).ToList();
            if (alarms.Count == 0) continue;
            File.WriteAllLines(Path.Combine(dir, kind + ".txt"), alarms);
            Log($"  {kind}.txt: {alarms.Count} alarm(s)");
        }
    }

    // Screens at the top level and in screen groups. A name that shows up in both places is listed once.
    static IEnumerable<object> AllScreens(object hmi)
    {
        var seen = new HashSet<string>();
        var todo = new Queue<object>();
        todo.Enqueue(hmi);
        while (todo.Count > 0)
        {
            var home = todo.Dequeue();
            foreach (var s in Items(TryGet(home, "Screens")))
                if (seen.Add(TryGet(s, "Name") as string ?? Guid.NewGuid().ToString())) yield return s;
            foreach (var g in Items(TryGet(home, "ScreenGroups")).Concat(home == hmi ? Enumerable.Empty<object>() : Items(TryGet(home, "Groups"))))
                todo.Enqueue(g);
        }
    }

    static IEnumerable<string> ItemLines(object item, string indent)
    {
        var type = item.GetType().Name;
        var name = TryGet(item, "Name") as string ?? "?";
        var props = ItemProps.Select(p => (p, v: TryGet(item, p))).Where(x => x.v != null).Select(x => $"{x.p}={Fmt(x.v)}");
        var line = $"{indent}ITEM {type} \"{name}\" " + string.Join(" ", props);
        var text = ItemText(item);
        if (text != null) line += $" Text=\"{text}\"";
        yield return line;

        // How it looks: fixed colors, borders and font. The simulator page draws the screen with these.
        var look = LookProps.Select(p => (p, v: TryPath(item, p))).Where(x => x.v != null && Fmt(x.v) != "").Select(x => $"{x.p}={Fmt(x.v)}").ToList();
        if (look.Count > 0) yield return $"{indent}  look: " + string.Join(" | ", look);

        // Dynamizations: which property follows which tag (+ range table if there is one)
        foreach (var d in Items(TryGet(item, "Dynamizations")))
        {
            var l = $"{indent}  dyn: {d.GetType().Name} {SimpleProps(d)}";
            var entries = Items(TryGet(TryGet(TryGet(d, "ValueConverter"), "MappingTable"), "Entries")).ToList();
            if (entries.Count > 0) l += " ranges: " + string.Join(" ; ", entries.Select(e => Named(e, "From", "To", "Value", "AlternateValue")));
            yield return l;
        }

        // Events: event type + script code on one line
        foreach (var h in Items(TryGet(item, "EventHandlers")))
        {
            var code = TryGet(TryGet(h, "Script"), "ScriptCode") as string;
            yield return $"{indent}  event: {SimpleProps(h)}" + (string.IsNullOrWhiteSpace(code) ? "" : " script: " + OneLine(code, 600));
        }

        // Faceplate interface: what each interface property is bound to
        if (type.Contains("Faceplate"))
            foreach (var p in Items(TryGet(item, "Interface")))
                yield return $"{indent}  iface: {SimpleProps(p)} {Named(p, "Value")}";
    }

    // First language entry of an item's (formatted) text, tags stripped. Null if the item has no text.
    static string ItemText(object item)
    {
        var first = Items(TryGet(TryGet(item, "Text"), "Items")).FirstOrDefault();
        var raw = first == null ? null : TryGet(first, "Text") as string;
        if (string.IsNullOrEmpty(raw)) return null;
        return OneLine(Regex.Replace(raw, "<[^>]+>", ""), 120);
    }

    // "Name=value" for the named properties, whatever their type (object-typed values like From/To/Value). Missing ones skipped.
    static string Named(object o, params string[] names) =>
        string.Join(" | ", names.Select(n => (n, v: TryGet(o, n))).Where(x => x.v != null).Select(x => $"{x.n}={Fmt(x.v)}"));

    // "Name=value" for every simple property (string, number, bool, enum, Color). Skips anything that throws.
    static string SimpleProps(object o)
    {
        if (o == null) return "";
        var parts = new List<string>();
        foreach (var pi in o.GetType().GetProperties(BindingFlags.Public | BindingFlags.Instance))
        {
            if (pi.GetIndexParameters().Length > 0 || !IsSimple(pi.PropertyType)) continue;
            object v;
            try { v = pi.GetValue(o); } catch { continue; }
            if (v == null || (v is string s && s == "")) continue;
            parts.Add($"{pi.Name}={Fmt(v)}");
        }
        return string.Join(" | ", parts);
    }

    static bool IsSimple(Type t)
    {
        t = Nullable.GetUnderlyingType(t) ?? t;
        return t.IsPrimitive || t.IsEnum || t == typeof(string) || t == typeof(decimal) || t.Name == "Color" || t == typeof(TimeSpan);
    }

    static string Fmt(object v)
    {
        if (v == null) return "";
        if (v.GetType().Name == "Color")
        {
            var argb = v.GetType().GetMethod("ToArgb")?.Invoke(v, null);
            return argb is int i ? "#" + i.ToString("X8") : v.ToString();
        }
        return OneLine(v.ToString(), 200);
    }

    static string OneLine(string s, int max)
    {
        s = Regex.Replace(s ?? "", @"\s*[\r\n]+\s*", " ⏎ ").Trim();
        return s.Length > max ? s.Substring(0, max) + "…" : s;
    }

    // Property getter that returns null instead of throwing (missing property, wrong type, API error).
    static object TryGet(object o, string p)
    {
        if (o == null) return null;
        try { return o.GetType().GetProperty(p)?.GetValue(o); } catch { return null; }
    }

    static IEnumerable<object> Items(object o)
    {
        if (!(o is IEnumerable list) || o is string) yield break;
        var e = list.GetEnumerator();
        while (true)
        {
            object cur;
            try { if (!e.MoveNext()) yield break; cur = e.Current; } catch { yield break; }
            if (cur != null) yield return cur;
        }
    }

    static Exception Unwrap(Exception ex)
    {
        while (ex is TargetInvocationException && ex.InnerException != null) ex = ex.InnerException;
        return ex;
    }
}
