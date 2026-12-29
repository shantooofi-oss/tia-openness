// A pretend TIA Portal: just enough of the Openness API, with one project in memory, to build and run
// TiaExport and SDBuild on a machine without TIA. It proves the tools' own logic (what gets added, replaced,
// backed up, refused). It does NOT prove that the real TIA accepts a call. Only a run in TIA does that.
//
// Set MOCK_TIA to choose the situation: "" normal, "two" two projects open, "none" no project open,
// "nobackup" exports fail, "failsafe" MotorControl is a fail-safe block, "noconst" constants are refused, "fulladdr" addresses don't change.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

namespace Siemens.Engineering
{
    using HW; using SW;
    public interface IEngineeringObject { object GetAttribute(string n); IList<EngineeringAttributeInfo> GetAttributeInfos(); }
    public class EngineeringAttributeInfo { public string Name { get; set; } }
    public enum TiaPortalMode { WithUserInterface, WithoutUserInterface }
    public class Obj : IEngineeringObject
    {
        public Dictionary<string, object> A = new Dictionary<string, object>();
        public IEngineeringObject Parent { get; set; }
        public object GetAttribute(string n) => A.TryGetValue(n, out var v) ? v : throw new Exception("no attribute " + n);
        public void SetAttribute(string n, object v) => A[n] = v;
        public IList<EngineeringAttributeInfo> GetAttributeInfos() => A.Keys.Select(k => new EngineeringAttributeInfo { Name = k }).ToList();
        public Dictionary<Type, object> Services = new Dictionary<Type, object>();
        public T GetService<T>() where T : class => Services.TryGetValue(typeof(T), out var s) ? (T)s : null;
    }
    public class Comp<T> : IEnumerable<T> where T : class
    {
        public List<T> L = new List<T>();
        public IEnumerator<T> GetEnumerator() => L.ToList().GetEnumerator();
        IEnumerator IEnumerable.GetEnumerator() => GetEnumerator();
        public T Find(string n) => L.FirstOrDefault(x => (string)x.GetType().GetProperty("Name").GetValue(x) == n);
        public int Count => L.Count;
    }
    public class TiaPortalProcess
    {
        internal Project P;
        public FileInfo ProjectPath => P?.Path;
        public TiaPortal Attach() => new TiaPortal(P);
    }
    public class ProjectComposition : Comp<Project>
    {
        public Project Create(DirectoryInfo d, string n) { var p = new Project { Name = n, Path = new FileInfo(System.IO.Path.Combine(d.FullName, n + ".ap21")) }; L.Add(p); return p; }
    }
    public class TiaPortal : IDisposable
    {
        public TiaPortal(TiaPortalMode m) { }
        internal TiaPortal(Project p) { if (p != null) Projects.L.Add(p); }
        public ProjectComposition Projects { get; } = new ProjectComposition();
        public HW.HardwareCatalog HardwareCatalog { get; } = new HW.HardwareCatalog();
        public static IList<TiaPortalProcess> GetProcesses()
        {
            var s = Environment.GetEnvironmentVariable("MOCK_TIA") ?? "";
            if (s == "none") return new List<TiaPortalProcess> { new TiaPortalProcess() };
            var l = new List<TiaPortalProcess> { new TiaPortalProcess { P = Mock.Project } };
            if (s == "two") l.Add(new TiaPortalProcess { P = new Project { Name = "Other", Path = new FileInfo("/tmp/Other.ap21") } });
            return l;
        }
        public void Dispose() { }
    }
    public class Project : Obj
    {
        public string Name { get; set; }
        public FileInfo Path { get; set; }
        public DeviceComposition Devices { get; } = new DeviceComposition();
        public Comp<DeviceUserGroup> DeviceGroups { get; } = new Comp<DeviceUserGroup>();
        public DeviceUserGroup UngroupedDevicesGroup { get; } = new DeviceUserGroup();
        public void Save() => Console.WriteLine("[mock] SAVED");
        public void Close() { }
    }
    // The project every test starts with
    static class Mock
    {
        public static readonly string Mode = Environment.GetEnvironmentVariable("MOCK_TIA") ?? "";
        public static readonly Project Project = Make();
        static Project Make()
        {
            var p = new Project { Name = "Demo", Path = new FileInfo("/tmp/Demo.ap21") };
            var plc = new PlcSoftware { Name = "PLC_1" };
            var folder = new SW.Blocks.PlcBlockUserGroup { Name = "Motors" };
            plc.BlockGroup.Groups.L.Add(folder);
            folder.Blocks.L.Add(new SW.Blocks.FB { Name = "MotorControl", Number = 5, Parent = folder, ProgrammingLanguage = Mode == "failsafe" ? SW.Blocks.ProgrammingLanguage.F_LAD : SW.Blocks.ProgrammingLanguage.LAD, Text = "FUNCTION_BLOCK \"MotorControl\"\nBEGIN\n// OLD\nEND_FUNCTION_BLOCK\n" });
            plc.BlockGroup.Blocks.L.Add(new SW.Blocks.OB { Name = "Main", Number = 1, Parent = plc.BlockGroup, Text = "ORGANIZATION_BLOCK \"Main\"\nBEGIN\nEND_ORGANIZATION_BLOCK\n" });
            plc.TypeGroup.Types.L.Add(new SW.Types.PlcType { Name = "typeOld", Parent = plc.TypeGroup, Text = "TYPE \"typeOld\" : STRUCT a : Bool; END_STRUCT; END_TYPE\n" });
            var tags = plc.TagTableGroup.TagTables.Create("Default tag table");
            tags.Tags.Create("startPb", "Bool", "%I0.0");
            tags.UserConstants.L.Add(new SW.Tags.PlcUserConstant { Name = "LINE_LAST", DataTypeName = "Int", Value = "3" });
            var unit = new SW.Units.PlcUnit { Name = "Line" };
            unit.BlockGroup.Blocks.L.Add(new SW.Blocks.FC { Name = "UnitBlock", Number = 9, Parent = unit.BlockGroup, Text = "FUNCTION \"UnitBlock\" : Void\nBEGIN\nEND_FUNCTION\n" });
            plc.Services[typeof(SW.Units.PlcUnitProvider)] = new SW.Units.PlcUnitProvider(unit);
            var cpu = new DeviceItem { Name = "PLC_1", TypeIdentifier = "OrderNumber:6ES7 512-1CK01-0AB0/V2.9", PositionNumber = 1 };
            cpu.A["CpuWebserverActive"] = true; cpu.A["PutGetAllowed"] = false; cpu.A["ProtectionPassword"] = "hunter2";
            cpu.Services[typeof(HW.Features.SoftwareContainer)] = new HW.Features.SoftwareContainer { Software = plc };
            cpu.Services[typeof(HW.Features.PlcAccessLevelProvider)] = new HW.Features.PlcAccessLevelProvider();
            var ai = new DeviceItem { Name = "AI 2xU_1", TypeIdentifier = "OrderNumber:6ES7 134-6FB00-0BA1/V1.0", PositionNumber = 2 };
            var ch = new Channel { Number = 0, Type = ChannelType.Analog, IoType = ChannelIoType.Input }; ch.A["OperatingRange"] = 11; ch.A["OperatingType"] = 1;
            ai.Channels.L.Add(ch);
            var rail = new DeviceItem { Name = "Rail_0" }; rail.DeviceItems.L.Add(cpu); rail.DeviceItems.L.Add(ai);
            var d = new Device { Name = "Station_1" }; d.DeviceItems.L.Add(rail);
            p.Devices.L.Add(d);
            var hd = new Device { Name = "HMI_1" }; var hi = new DeviceItem { Name = "HMI_1", TypeIdentifier = "OrderNumber:6AV2 128-3KB06-0AXx" };
            hi.Services[typeof(HW.Features.SoftwareContainer)] = new HW.Features.SoftwareContainer { Software = new HmiUnified.HmiSoftware() };
            hd.DeviceItems.L.Add(hi); p.Devices.L.Add(hd);
            return p;
        }
    }
}
namespace Siemens.Engineering.HmiUnified
{
    using UI;
    public class HmiSoftware : SW.Software
    {
        public new string Name => "HMI_RT_1";
        public Comp<Thing> Connections { get; } = new Comp<Thing> { L = { new Thing("HMI_Connection_1") } };
        public Tags Tags { get; } = new Tags { L = { new Tag("Start") } };
        public Screens Screens { get; } = new Screens { L = { new Screen("Main") } };
        public List<Group> ScreenGroups { get; } = new List<Group> { new Group() };
        public List<Thing> DiscreteAlarms { get; } = new List<Thing> { new Thing("Alarm_1") };
        public Settings RuntimeSettings { get; } = new Settings();
    }
    public class Settings { public string StartScreen { get; set; } }
    public class Thing { public Thing(string n) { Name = n; } public string Name { get; } }
    public class Tag : Thing { public Tag(string n) : base(n) { } public string Connection { get; set; } public string PlcTag { get; set; } }
    public class Tags : Comp<Tag> { public Tag Create(string n, string table) { var t = new Tag(n); L.Add(t); return t; } }
    public class Screens : Comp<Screen> { public Screen Create(string n) { var s = new Screen(n, false); L.Add(s); return s; } }
    public class Screen : Thing
    {
        public Screen(string n, bool full = true) : base(n) 
        {
            if (!full) return;
            ScreenItems.L.Add(new Item("Btn", ScreenItems));
            var b = new Siemens.Engineering.HmiUnified.UI.Widgets.HmiButton("Start", ScreenItems) { Left = 10, Top = 20, Width = 150, Height = 50, BackColor = System.Drawing.Color.FromArgb(46, 158, 91), BorderWidth = 2 };
            b.Font.Size = 18; b.Font.Weight = Siemens.Engineering.HmiUnified.UI.FontWeight.Bold; b.Text.Items[0].Text = "<body><p>Start</p></body>";
            ScreenItems.L.Add(b);
        }
        public Items ScreenItems { get; } = new Items(); public uint Width { get; set; } = 1280; public uint Height { get; set; } = 800;
    }
    public class Group { public List<Screen> Screens { get; } = new List<Screen> { new Screen("InGroup") }; public List<Group> Groups { get; } = new List<Group>(); }
}
namespace Siemens.Engineering.HmiUnified.UI
{
    public class Items : Comp<Item>
    {
        public T Create<T>(string n) where T : Item { if (Find(n) != null) throw new Exception(n + " is there already"); var i = (T)Activator.CreateInstance(typeof(T), n, this); L.Add(i); return i; }
    }
    public class Item : Thing
    {
        readonly Items home; public Item(string n, Items h) : base(n) { home = h; } public void Delete() => home.L.Remove(this);
        public int Left { get; set; } public int Top { get; set; } public uint Width { get; set; } public uint Height { get; set; } public bool Visible { get; set; } = true;
        public Dyns Dynamizations { get; } = new Dyns();
    }
    public class Font { public float Size { get; set; } public FontWeight Weight { get; set; } }
    public enum FontWeight { Normal, Bold }
    public class TextItem { public string Text { get; set; } }
    public class MultiText { public List<TextItem> Items { get; } = new List<TextItem> { new TextItem() }; }
    public enum TapEvent { Tapped, Down }
    public class Script { public string ScriptCode { get; set; } }
    public class Handler { public TapEvent E; public Script Script { get; } = new Script(); }
    public class Handlers { readonly List<Handler> l = new List<Handler>(); public Handler Find(TapEvent e) => l.FirstOrDefault(x => x.E == e); public Handler Create(TapEvent e) { var h = new Handler { E = e }; l.Add(h); return h; } }
    // Like in TIA, only properties the item really has can get a dynamization
    public class Dyns
    {
        public List<TagDynamization> L = new List<TagDynamization>();
        public TagDynamization Find(string p) => L.FirstOrDefault(x => x.P == p);
        public T Create<T>(string p) where T : TagDynamization, new() { var d = new T { P = p, Home = this }; L.Add(d); return d; }
    }
    public class TagDynamization { internal string P; internal Dyns Home; public string Tag { get; set; } public Converter ValueConverter { get; } = new Converter(); public void Delete() => Home.L.Remove(this); }
    public class Converter { public Table MappingTable { get; } = new Table(); }
    public enum ConditionType { None, Range } public enum RangeType { Single, Range }
    public class Table { public ConditionType ConditionType { get; set; } public Entries Entries { get; } = new Entries(); }
    public class Entries { public List<MappingTableEntryRange> L = new List<MappingTableEntryRange>(); public T Create<T>() where T : MappingTableEntryRange, new() { var e = new T(); L.Add(e); return e; } }
    public class MappingTableEntryRange { public RangeType RangeType { get; set; } public object From { get; set; } public object To { get; set; } public object Value { get; set; } public object AlternateValue { get; set; } }
}
namespace Siemens.Engineering.HmiUnified.UI.Widgets
{
    public class HmiButton : Item { public HmiButton(string n, Items h) : base(n, h) { } public MultiText Text { get; } = new MultiText(); public Font Font { get; } = new Font(); public Handlers EventHandlers { get; } = new Handlers(); public System.Drawing.Color BackColor { get; set; } public System.Drawing.Color ForeColor { get; set; } public byte BorderWidth { get; set; } }
    public class HmiIOField : Item { public HmiIOField(string n, Items h) : base(n, h) { } public Font Font { get; } = new Font(); }
}
namespace Siemens.Engineering.HmiUnified.UI.Shapes
{
    public class HmiText : Item { public HmiText(string n, Items h) : base(n, h) { } public MultiText Text { get; } = new MultiText(); public Font Font { get; } = new Font(); public System.Drawing.Color ForeColor { get; set; } }
    public class Corners { public ushort TopLeftRadius { get; set; } public ushort TopRightRadius { get; set; } public ushort BottomLeftRadius { get; set; } public ushort BottomRightRadius { get; set; } }
    public class HmiRectangle : Item { public HmiRectangle(string n, Items h) : base(n, h) { } public System.Drawing.Color BackColor { get; set; } public byte BorderWidth { get; set; } public Corners Corners { get; } = new Corners(); }
}
namespace Siemens.Engineering.Compiler
{
    public enum CompilerResultState { Success, Information, Warning, Error }
    public class CompilerResultMessage { public CompilerResultState State { get; set; } public string Path { get; set; } public string Description { get; set; } public CompilerResultMessageComposition Messages { get; } = new CompilerResultMessageComposition(); }
    public class CompilerResultMessageComposition : Comp<CompilerResultMessage> { }
    public class CompilerResult { public CompilerResultState State => CompilerResultState.Success; public int ErrorCount => 0; public int WarningCount => 0; public CompilerResultMessageComposition Messages { get; } = new CompilerResultMessageComposition(); }
    public interface ICompilable { CompilerResult Compile(); }
    public class Compiler : ICompilable { public CompilerResult Compile() => new CompilerResult(); }
}
namespace Siemens.Engineering.HW
{
    public enum ChannelType { Analog, Digital }
    public enum ChannelIoType { Input, Output }
    public class Channel : Obj { public int Number { get; set; } public ChannelType Type { get; set; } public ChannelIoType IoType { get; set; } }
    public class Device : Obj { public string Name { get; set; } public DeviceItemComposition DeviceItems { get; } = new DeviceItemComposition(); }
    public class DeviceComposition : Comp<Device>
    {
        public Device CreateWithItem(string t, string item, string dev)
        {
            var d = new Device { Name = dev }; var di = new DeviceItem { Name = item, TypeIdentifier = t }; d.DeviceItems.L.Add(di); L.Add(d);
            di.Services[typeof(Features.SoftwareContainer)] = new Features.SoftwareContainer { Software = new SW.PlcSoftware { Name = item } };
            return d;
        }
    }
    public enum AddressIoType { None, Input, Output, Substitute, Diagnosis }
    public class Address { int start; public AddressIoType IoType { get; internal set; } public int StartAddress { get => start; set { if (Environment.GetEnvironmentVariable("MOCK_TIA") != "fulladdr") start = value; } } }
    public class CatalogEntry { public string TypeIdentifier { get; set; } }
    public class HardwareCatalog
    {
        public IList<CatalogEntry> Find(string s) => new[] { "521-1BL00-0AB0/V2.0", "521-1BL00-0AB0/V2.10", "521-1BL00-0AB0/V2.2", "522-1BL01-0AB0/V1.1", "531-7MH00-0AB0/V1.0" }
            .Select(x => "OrderNumber:6ES7 " + x).Where(x => x.Contains(s)).Select(x => new CatalogEntry { TypeIdentifier = x }).ToList();
    }
    public class DeviceItem : Obj { public string Name { get; set; } public string TypeIdentifier { get; set; } public int PositionNumber { get; set; } public DeviceItemComposition DeviceItems { get; } = new DeviceItemComposition(); public Comp<Channel> Channels { get; } = new Comp<Channel>(); public Comp<Address> Addresses { get; } = new Comp<Address>();
        // Only the rack takes cards, one per slot
        public bool CanPlugNew(string t, string n, int slot) => Name.StartsWith("Rail") ? !DeviceItems.Any(x => x.PositionNumber == slot) : throw new Exception("no plug locations");
        public DeviceItem PlugNew(string t, string n, int slot)
        {
            if (!CanPlugNew(t, n, slot)) throw new Exception("slot is taken");
            var card = new DeviceItem { Name = n, TypeIdentifier = t, PositionNumber = slot }; var below = new DeviceItem { Name = n }; card.DeviceItems.L.Add(below);
            below.Addresses.L.Add(new Address { IoType = t.Contains(" 522-") ? AddressIoType.Output : AddressIoType.Input });
            if (t.Contains(" 531-")) { var ch = new Channel { Type = ChannelType.Analog }; ch.A["OperatingType"] = 1; ch.A["OperatingRange"] = 11; below.Channels.L.Add(ch); }
            DeviceItems.L.Add(card); return card;
        }
    }
    public class DeviceItemComposition : Comp<DeviceItem> { }
    public class DeviceUserGroup : Obj { public DeviceComposition Devices { get; } = new DeviceComposition(); public Comp<DeviceUserGroup> Groups { get; } = new Comp<DeviceUserGroup>(); }
    public class Subnet { }
    public class Node : Obj { public Subnet CreateAndConnectToSubnet(string n) => new Subnet(); public void ConnectToSubnet(Subnet s) { } }
}
namespace Siemens.Engineering.HW.Features
{
    public class SoftwareContainer { public SW.Software Software { get; set; } }
    public class NetworkInterface { public Comp<Node> Nodes { get; } = new Comp<Node>(); }
    public class PlcAccessLevelProvider { public string PlcProtectionAccessLevel => throw new NullReferenceException(); }
}
namespace Siemens.Engineering.SW
{
    using Blocks; using Types; using Tags;
    public class Software : Obj { public string Name { get; set; } }
    public class PlcSoftware : Software
    {
        public PlcSoftware() { Services[typeof(Compiler.ICompilable)] = new Compiler.Compiler(); ExternalSourceGroup = new ExternalSources.PlcExternalSourceSystemGroup(this); }
        public PlcBlockSystemGroup BlockGroup { get; } = new PlcBlockSystemGroup();
        public PlcTypeSystemGroup TypeGroup { get; } = new PlcTypeSystemGroup();
        public PlcTagTableSystemGroup TagTableGroup { get; } = new PlcTagTableSystemGroup();
        public ExternalSources.PlcExternalSourceSystemGroup ExternalSourceGroup { get; }
    }
    public enum ImportDocumentOptions { None, Override }
    public class DocumentResult { public string State { get; set; } public List<object> Messages { get; } = new List<object>(); }
    static class Io
    {
        public static readonly Regex Head = new Regex(@"^[ \t\uFEFF]*(TYPE|FUNCTION_BLOCK|FUNCTION|DATA_BLOCK|ORGANIZATION_BLOCK)\b\s*(?:\{[^}]*\}\s*)*(?:""([^""]+)""|(\w+))", RegexOptions.Multiline);
        public static void Export(DirectoryInfo d, string file, string name, string text)
        {
            if (Environment.GetEnvironmentVariable("MOCK_TIA") == "nobackup") throw new Exception("block is inconsistent");
            File.WriteAllText(System.IO.Path.Combine(d.FullName, file + ".s7dcl"), text);
        }
    }
}
namespace Siemens.Engineering.SW.Blocks
{
    public enum ProgrammingLanguage { LAD, FBD, SCL, DB, F_LAD, F_FBD }
    public abstract class PlcBlock : Obj
    {
        public string Name { get; set; } public int Number { get; set; } public ProgrammingLanguage ProgrammingLanguage { get; set; } public string Text = "";
        public void ExportAsDocuments(DirectoryInfo d, string f) => Io.Export(d, f, Name, Text);
        public static PlcBlock New(string kw) => kw == "FUNCTION" ? new FC() : kw == "FUNCTION_BLOCK" ? new FB() : kw == "DATA_BLOCK" ? (PlcBlock)new GlobalDB() : new OB();
    }
    public class FB : PlcBlock { } public class FC : PlcBlock { } public class OB : PlcBlock { } public class GlobalDB : PlcBlock { }
    public class PlcBlockComposition : Comp<PlcBlock>
    {
        internal PlcBlockGroup Home;
        public DocumentResult ImportFromDocuments(DirectoryInfo d, string name, ImportDocumentOptions o)
        {
            var text = File.ReadAllText(System.IO.Path.Combine(d.FullName, name + ".s7dcl"));
            var m = Io.Head.Match(text);
            var n = m.Groups[2].Success ? m.Groups[2].Value : m.Groups[3].Value;
            var b = Find(n);
            var how = b == null ? "created" : "replaced";
            if (b == null) { b = PlcBlock.New(m.Groups[1].Value); b.Name = n; b.Number = 100 + L.Count; b.Parent = Home; L.Add(b); }
            b.Text = text;
            Console.WriteLine($"[mock] {how} {n} in {(Home is PlcBlockUserGroup g ? g.Name : "root")}");
            return new DocumentResult { State = "Success" };
        }
    }
    public class PlcBlockGroup : Obj { public PlcBlockGroup() { Blocks = new PlcBlockComposition { Home = this }; } public PlcBlockComposition Blocks { get; } public Comp<PlcBlockUserGroup> Groups { get; } = new Comp<PlcBlockUserGroup>(); }
    public class PlcBlockUserGroup : PlcBlockGroup { public string Name { get; set; } }
    public class PlcBlockSystemGroup : PlcBlockGroup { }
}
namespace Siemens.Engineering.SW.Types
{
    public class PlcType : Obj { public string Name { get; set; } public string Text = ""; public void ExportAsDocuments(DirectoryInfo d, string f) => Io.Export(d, f, Name, Text); }
    public class PlcTypeComposition : Comp<PlcType>
    {
        public DocumentResult ImportFromDocuments(DirectoryInfo d, string name, ImportDocumentOptions o)
        {
            var t = Find(name); if (t == null) L.Add(t = new PlcType { Name = name });
            t.Text = File.ReadAllText(System.IO.Path.Combine(d.FullName, name + ".s7dcl"));
            return new DocumentResult { State = "Success" };
        }
    }
    public class PlcTypeGroup : Obj { public PlcTypeComposition Types { get; } = new PlcTypeComposition(); public Comp<PlcTypeUserGroup> Groups { get; } = new Comp<PlcTypeUserGroup>(); }
    public class PlcTypeUserGroup : PlcTypeGroup { public string Name { get; set; } }
    public class PlcTypeSystemGroup : PlcTypeGroup { }
}
namespace Siemens.Engineering.SW.Tags
{
    public class PlcTag { public string Name { get; set; } public string DataTypeName { get; set; } public string LogicalAddress { get; set; } }
    public class PlcTagComposition : Comp<PlcTag> { public PlcTag Create(string n, string t, string a) { var x = new PlcTag { Name = n, DataTypeName = t, LogicalAddress = a }; L.Add(x); return x; } }
    public class PlcUserConstant { public string Name { get; set; } public string DataTypeName { get; set; } public string Value { get; set; } }
    public class PlcUserConstantComposition : Comp<PlcUserConstant>
    {
        public PlcUserConstant Create(string n, string t, string v)
        {
            if (Environment.GetEnvironmentVariable("MOCK_TIA") == "noconst") throw new Exception("not allowed here");
            var x = new PlcUserConstant { Name = n, DataTypeName = t, Value = v }; L.Add(x); Console.WriteLine($"[mock] const {n} = {v}"); return x;
        }
    }
    public class PlcTagTable { public string Name { get; set; } public PlcTagComposition Tags { get; } = new PlcTagComposition(); public PlcUserConstantComposition UserConstants { get; } = new PlcUserConstantComposition(); }
    public class PlcTagTableComposition : Comp<PlcTagTable> { public PlcTagTable Create(string n) { var x = new PlcTagTable { Name = n }; L.Add(x); return x; } }
    public class PlcTagTableGroup : Obj { public PlcTagTableComposition TagTables { get; } = new PlcTagTableComposition(); public Comp<PlcTagTableUserGroup> Groups { get; } = new Comp<PlcTagTableUserGroup>(); }
    public class PlcTagTableUserGroup : PlcTagTableGroup { public string Name { get; set; } }
    public class PlcTagTableSystemGroup : PlcTagTableGroup { }
}
namespace Siemens.Engineering.SW.ExternalSources
{
    public enum GenerateBlockOption { None, KeepOnError }
    public class PlcExternalSource
    {
        internal PlcSoftware Plc; internal PlcExternalSourceComposition Home; internal string Text;
        public string Name { get; set; }
        public void Delete() => Home.L.Remove(this);
        public void GenerateBlocksFromSource()
        {
            foreach (Match m in Io.Head.Matches(Text))
            {
                var n = m.Groups[2].Success ? m.Groups[2].Value : m.Groups[3].Value;
                if (m.Groups[1].Value == "TYPE") { if (Plc.TypeGroup.Types.Find(n) == null) Plc.TypeGroup.Types.L.Add(new Types.PlcType { Name = n }); Console.WriteLine("[mock] type " + n); continue; }
                var b = Plc.BlockGroup.Blocks.Find(n) ?? Plc.BlockGroup.Groups.SelectMany(g => g.Blocks).FirstOrDefault(x => x.Name == n);
                if (b == null) { b = Blocks.PlcBlock.New(m.Groups[1].Value); b.Name = n; b.Parent = Plc.BlockGroup; Plc.BlockGroup.Blocks.L.Add(b); Console.WriteLine("[mock] created " + n); }
                else Console.WriteLine("[mock] replaced " + n);
            }
        }
    }
    public class PlcExternalSourceComposition : Comp<PlcExternalSource>
    {
        internal PlcSoftware Plc;
        public PlcExternalSource CreateFromFile(string n, string f) { var s = new PlcExternalSource { Name = n, Text = File.ReadAllText(f), Plc = Plc, Home = this }; L.Add(s); return s; }
    }
    public class PlcExternalSourceSystemGroup { public PlcExternalSourceSystemGroup(PlcSoftware p) { ExternalSources = new PlcExternalSourceComposition { Plc = p }; } public PlcExternalSourceComposition ExternalSources { get; } }
}
namespace Siemens.Engineering.SW.Units
{
    public class PlcUnit { public string Name { get; set; } public Blocks.PlcBlockSystemGroup BlockGroup { get; } = new Blocks.PlcBlockSystemGroup(); public Types.PlcTypeSystemGroup TypeGroup { get; } = new Types.PlcTypeSystemGroup(); }
    public class PlcUnitGroup { public List<PlcUnit> Units { get; } = new List<PlcUnit>(); public List<PlcUnit> SafetyUnits { get; } = new List<PlcUnit>(); }
    public class PlcUnitProvider { public PlcUnitProvider(PlcUnit u) { UnitGroup.Units.Add(u); } public PlcUnitGroup UnitGroup { get; } = new PlcUnitGroup(); }
}
