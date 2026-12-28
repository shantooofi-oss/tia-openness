# TIA Openness Reference

A list of TIA Openness calls, names, codes and fixes that are **proven to work**. Everything here was tested on real hardware. Untested items are left out.

| Item | Value |
|---|---|
| TIA Portal | V21 |
| Target framework | .NET Framework 4.8 (net48), C#, x64 |
| Openness API folder | `C:\Program Files\Siemens\Automation\Portal V21\PublicAPI\V21\net48` |
| Build | `dotnet build -c Release` |
| Access | Windows user in the **Siemens TIA Openness** group |
| Tested hardware | CPU 1512C-1 PN (FW V2.9), CPU 1212FC DC/DC/DC G2 (FW V4.1), ET200SP and ET200MP IO devices, MTP1000 Unified Comfort panel |

**Version note:** everything was proven on V21 only. No V20 Openness differences were found. The only V20 item is the panel firmware mismatch (see Gotchas).

**Adding to it:** when a project finds something new, add it to its section (the call, then one line on what it does and any trap) and log it in the changelog at the bottom.

---

## How Openness works

Openness gives your program TIA's project tree as C# objects. You navigate to the thing you want, the same as clicking down the tree, then call a method on it to read or change it.

```
TiaPortal → Project → Devices → DeviceItems → PlcSoftware → BlockGroup → Blocks → "MyDB"
```

Every Openness tool follows the same five steps:
1. **Attach** to the TIA that's already open (TIA asks permission once: "Yes to all").
2. **Navigate** the tree (Find, or loop over Devices, Blocks, Screens).
3. **Read** (GetAttribute, Export).
4. **Change** (SetAttribute, Import, GenerateBlocksFromSource, Create, Delete).
5. **Compile.** Then a person saves (Ctrl+S) and downloads.

| Code | What you'd do by hand |
|---|---|
| `channel.SetAttribute("OperatingRange", 16)` | Device configuration → channel properties → 4..20 mA |
| `db.Export(...)` then `Blocks.Import(..., ImportOptions.Override)` | Export a block to XML, edit it, import it back. Openness has no "set a DB value" call, so DB changes go through the XML |
| `ExternalSources.CreateFromFile(...)` + `GenerateBlocksFromSource()` | External source files → add file → Generate blocks from source |
| `block.Delete()` | Right-click → Delete |
| `GetService<ICompilable>().Compile()` | Right-click → Compile |
| `ScreenItems.Create<HmiButton>("name")` + `Set("Left", ...)` | Drag a button onto the screen |
| `Dynamizations.Create<TagDynamization>("Visible")` | Properties → Visible → Dynamize with tag |
| `EventHandlers.Create("Tapped")` + `ScriptCode` | Events → Tapped → script |
| `Tags.Create(name, table)` + `PlcTag` | HMI tags → add a tag linked to a PLC tag |

Openness doesn't run anything in the PLC or panel. It only edits the project.

---

## Setup and connecting

Load the Siemens DLLs at runtime, attach to the open TIA, then reach the PLC or HMI through each device's software container.

```csharp
const string ApiPath = @"C:\Program Files\Siemens\Automation\Portal V21\PublicAPI\V21\net48";
AppDomain.CurrentDomain.AssemblyResolve += (s, e) =>
{
    var name = new AssemblyName(e.Name).Name;
    var file = Path.Combine(ApiPath, name + ".dll");
    return name.StartsWith("Siemens.Engineering") && File.Exists(file) ? Assembly.LoadFrom(file) : null;
};

var procs = TiaPortal.GetProcesses();     // Count == 0 -> TIA isn't open
var tia = procs[0].Attach();                // click "Yes to all" in TIA
var project = tia.Projects.FirstOrDefault();
// ... work ...
tia.Dispose();
```

- **No TIA open:** `new TiaPortal(TiaPortalMode.WithoutUserInterface)` starts TIA with no window (used for catalog lookups).
- **Build into an empty TIA:** pick the process with `ProjectPath == null` and `Attach()`. If there is none, start a new TIA window.
- **Find the PLC and HMI** (walk DeviceItems recursively):

```csharp
var sw = deviceItem.GetService<SoftwareContainer>()?.Software;
if (sw is PlcSoftware plc) { ... }                                   // PLC
if (sw != null && sw.GetType().Name == "HmiSoftware") { ... }        // WinCC Unified HMI
```

- **Offline first:** go offline in TIA before any write. A write while online throws an error that mentions "online".
- **Threading:** in WinForms, run Openness work on a background thread set to STA (`thread.SetApartmentState(ApartmentState.STA)`).
- **After the tool runs:** Ctrl+S in TIA, then download. Downloading is left to the user so they can check first.

---

## Hardware configuration

HW IDs come from the PLC's system constants. Module details (channels, slot, settings) come from walking the device tree. Join the two by module name.

```csharp
foreach (PlcTagTable t in plc.TagTableGroup.TagTables)      // recurse into t.Groups too
    foreach (PlcSystemConstant c in t.SystemConstants)
    {
        if (c.DataTypeName != "Hw_SubModule") continue;
        int hwId = Convert.ToInt32(c.GetAttribute("Value"));
        string name = c.Name;    // "io_device_2~AI_2xU_ST_1", "Local~AI_5_AQ_2_1"
    }
```

| System constant naming | Meaning |
|---|---|
| Before `~` | IO device (head module) name. `Local` = CPU onboard I/O |
| After `~` | Module name with spaces, `/` and `.` turned into `_`. `-` is kept (`AI_2xU_I_2-_4-wire_HS_1`) |
| `<IO device>~Head` | The interface module itself |
| Combo modules | One HW ID covers both halves: `AI_5_AQ_2_1`, `DI_16_DQ_16_1` |

- **Walk every device:** PLC stations are in `project.Devices`, IO stations are in `project.UngroupedDevicesGroup.Devices`. Recurse DeviceItems from each. `Device.Name` is the **station** name (`ET200SP station_2`), not the IO device name (`IO device_1`) that the constants use.
- **Channels:** `di.Channels.Where(c => c.Type == ChannelType.Analog && c.IoType == ChannelIoType.Input)`. `ChannelType.Digital` / `ChannelIoType.Output` give DI, AQ, DQ. The count is the channel count.
- **Slot:** `di.PositionNumber`.
- **IP:** `GetService<NetworkInterface>()` → `Nodes` → `node.GetAttribute("Address")`.
- **Constant → item:** normalize item names with `Regex.Replace(name, "[^A-Za-z0-9-]", "_")`. Only accept an item from a station that also holds the constant's IO device name, because two IO devices can each have a `DI 8x24VDC BA_1`.
- **Same-name sub-item:** a module can have a sub-item with its own name. Keep the outer one.

**AI channel attributes** (found by probing):

| Attribute | Values |
|---|---|
| OperatingType | 1 = Voltage, 3 = Current |
| OperatingRange | 11 = ±10 V, 52 = 0..10 V, 10 = 1..5 V, 15 = 0..20 mA, 16 = 4..20 mA |
| Smoothing | 0 = None, 1 = Weak, 2 = Medium, 3 = Strong |
| DiagnosticsOverflowForAI, DiagnosticsUnderflowForAI, DiagnosticsWireBreakForAI | Bool |

```csharp
bool has = ch.GetAttributeInfos().Any(a => a.Name == "Smoothing");   // not every card has every attribute
var cur = ch.GetAttribute("OperatingRange");
ch.SetAttribute("OperatingRange", Convert.ChangeType(16, cur.GetType()));   // match the attribute's own type
```

- **Compile hardware:** `cpuItem.GetService<ICompilable>().Compile()` returns ErrorCount, WarningCount and State. A channel setting change needs a hardware + software download.

**CPU settings** (read with `GetAttribute` on the CPU DeviceItem, 1512C-1 PN FW V2.9, V21):

| Attribute | Setting |
|---|---|
| `ProtectionEnablePutGetCommunication` | PUT/GET allowed |
| `ProtectionSummarizeSecurityEventsOnHighLoad` | Summarize security events |
| `WebserverActivate` | Web server |
| `CycleMaximumCycleTime` / `CycleMinimumCycleTime` | Scan watchdog / minimum cycle (ms) |
| `ClockMemoryByte` / `SystemMemoryByte` | Clock and system memory on |
| `OpcUaServer` (on the sub-item `OPC UA_1`) | OPC UA server |

The access level isn't an attribute: `cpuItem.GetService<PlcAccessLevelProvider>().PlcProtectionAccessLevel` (gave `FullAccess` on an unprotected CPU). `PlcAccessControlConfigurationProvider` wasn't available on this CPU.

**New project hardware from script** (proven 2026-12-09):
- **Exact TypeIdentifier:** `tia.HardwareCatalog.Find("6ES7 212-1AF50-0XB0")` returns one entry per firmware with TypeIdentifier, Version, TypeName, CatalogPath. Pick the version that matches the real device.
- **Catalog search trap:** the full article number `6AV2 128-3KB06-0AX1` finds nothing. Search shorter (`6AV2 128-3KB06`, `MTP1000`). The catalog stores the panel as `...-0AXx`.
- **Add a device:** `project.Devices.CreateWithItem(typeId, itemName, stationName)`. Works for PLCs and Unified panels.
- **IP + subnet:** through the device's `NetworkInterface.Nodes`, with the node's `CreateAndConnectToSubnet("PN_1")` / `ConnectToSubnet(subnet)`, and the IP set on the node. Proven for PLC and HMI.
- **Two-port panel:** the code takes the first node (X1). X2 gets a default IP in X1's subnet, which fails the HMI compile. Set X2 to another subnet (e.g. 192.168.1.20). Done by hand so far.
- **Interface HW IDs** (system constants of type `Hw_Interface`, 1212FC G2): `Local~PROFINET_interface_1` = 64, `~Port_1` = 65, `~Port_2` = 66.
- **Access rights:** an Openness-created project skips TIA's security wizard, so no user has PLC rights and the download is refused. By hand: Security settings → Users and roles → role PLC_FullAccess with "Full access including fail-safe" for the PLC → enable Anonymous and assign the role. Not automated yet.
- **Hardware compile, 3 errors about security** (access level without a password, no password for confidential PLC configuration data, no PLC communication certificate): same cause, seen on a CPU 1512C-1 PN with FW V2.9. By hand: PLC properties → Protection & Security. Set a password for the confidential data and for the access level, or on a test rack only: turn the protection off and pick full access.
- **Software compile isn't enough:** a PLC software compile with 0 errors can still fail at download, because the download also compiles hardware.
- **IO stations:** use IM 155-6 PN **ST** (not BA) when you need more modules. The BA runs out of slots ("not possible to insert a server module").

| Device | TypeIdentifier |
|---|---|
| CPU 1212FC DC/DC/DC G2, FW V4.1 | `OrderNumber:6ES7 212-1AF50-0XB0/V4.1` |
| MTP1000 Unified Comfort, panel runtime V20.0.0.4 | `OrderNumber:6AV2 128-3KB06-0AXx/20.0.0.2` |
| CPU 1512C-1 PN, FW V2.9 | `OrderNumber:6ES7 512-1CK01-0AB0/V2.9` |

TypeIdentifier format: `OrderNumber:<MLFB with spaces>/<FW>`. The rail comes with the CPU automatically.

---

## PLC blocks and data

To change a DB: export it to XML, edit the XML, import it back with Override. To create or replace code: write an .scl file and generate blocks from it.

```csharp
var b = plc.BlockGroup.Blocks.Find(name);    // recurse .Groups (PlcBlockUserGroup)
var t = plc.TypeGroup.Types.Find(name);      // recurse .Groups (PlcTypeUserGroup)
```

**Export → edit → import:**

```csharp
db.Export(new FileInfo(path), ExportOptions.WithDefaults);   // delete the file first if it exists
var doc = XDocument.Load(path);
XNamespace Ns = "http://www.siemens.com/automation/Openness/SW/Interface/v5";
// ... edit ...
doc.Save(newPath);
(db.Parent as PlcBlockGroup ?? plc.BlockGroup).Blocks.Import(new FileInfo(newPath), ImportOptions.Override);
```

| In the XML | How it works |
|---|---|
| Top-level DB members | `Section Name="Static"` → its `Member` elements |
| Nested members | `Member → Sections → Section → Member`, repeated for UDT and struct members |
| Array element start values | `<Subelement Path="3">` or `Path="3,7"` (2 levels) → `<StartValue>`. Keep them sorted by path when adding |
| Array size | Member's `Datatype` attribute: `Array[0..9] of "TypeX"`. Change the bounds to resize |
| String literal | `'text'`. Escape `'` as `$'` and `$` as `$$` |
| Other literals | Real `0.0` · Time `T#2S` / `T#500MS` · Bool `true` / `false` |

- **Reinit on layout change:** resizing an array or adding a field changes the DB layout, so the next download asks to reinitialize it.
- **Back up first:** save a copy of the export before every import.
- **Export needs a consistent block:** if export fails, the block is inconsistent. Compile → Software (rebuild all) first. New blocks must be compiled before a DB will export.
- **DB start values don't reach a running PLC:** generate a config FC guarded by `Cfg_Rev` or a stamp (see SCL techniques).

**Generate blocks from an SCL source:**

```csharp
plc.ExternalSourceGroup.ExternalSources.Find("MyFC.scl")?.Delete();
FindBlock(plc.BlockGroup, "MyFC")?.Delete();
var src = plc.ExternalSourceGroup.ExternalSources.CreateFromFile("MyFC.scl", fullPath);
src.GenerateBlocksFromSource();
```

- Write the .scl as **UTF-8 with BOM**.
- One source can hold types, DBs and FCs. Put **types first**, and callees before the functions that call them.
- A member called `Name` won't compile: declare it as `"Name"`. A member called `Title` failed too: rename it (we used `Screen_Title`).
- Tag interface entries can't take typed constants.

**OBs:**
- Export an OB to look for duplicate calls: `ob.Export(file, ExportOptions.None)`, then search the XML.
- Check an OB: `ob.Number` and `ob.GetAttribute("SecondaryType")` (contains `ProgramCycle` for cycle OBs).
- A generated Program-cycle OB runs after OB1 automatically (it got OB123), so OB1 never needs editing.

**Compile software:** `plc.GetService<ICompilable>().Compile()` returns ErrorCount, WarningCount and State. Walk `Messages` recursively for State, Path and Description.

---

## Libraries

```csharp
// Global library already open in TIA: match tia.GlobalLibraries by Name. Otherwise:
var lib = tia.GlobalLibraries.Open(new FileInfo(al21Path), OpenMode.ReadOnly);
lib.UpdateLibrary(foldersAndTypes, project.ProjectLibrary);        // bring types into the project library
plc.TypeGroup.Types.CreateFrom(libraryTypeVersion);                 // UDT instance from a library type
plc.TypeGroup.Types.CreateFrom(masterCopy);
plc.BlockGroup.Blocks.CreateFrom(masterCopy);
```

- **Newest released version:** loop `type.Versions`, skip any whose State contains `InWork`, compare `VersionNumber`.
- **Order matters:** create UDTs that others depend on first (e.g. card UDTs before the channel UDTs that use them). Otherwise `CreateFrom` fails on every dependent type.
- **Test every library on a blank project.** A block went missing after install because its dependency wasn't in the library.
- **Master copies carry DB values.** A new project inherited old data from a DB master copy. Wipe the DB after install.
- **Library type change not showing:** release the version, then update the instances in the project.

---

## WinCC Unified HMI

The Unified API is driven through reflection, so the project needs no compile-time reference to the Unified DLLs. The recipe below was copied from hand-built screens and checked on a panel.

**Reflection helpers:**

```csharp
static object Get(object o, string p) => o.GetType().GetProperty(p).GetValue(o);
static void Set(object o, string p, object v)   // converts strings to enums and numbers to the property's type
{
    var pi = o.GetType().GetProperty(p);
    var pt = Nullable.GetUnderlyingType(pi.PropertyType) ?? pi.PropertyType;
    if (v is string s && pt.IsEnum) v = Enum.Parse(pt, s);
    else if (v is IConvertible && pt != typeof(object) && !pt.IsInstanceOfType(v)) v = Convert.ChangeType(v, pt, CultureInfo.InvariantCulture);
    pi.SetValue(o, v);
}
static object Call(object o, string m, params object[] a)                  // non-generic method with a.Length params
static object CallGeneric(object o, string m, Type t, params object[] a)   // MakeGenericMethod(t)
static Type FindType(string name)   // search loaded Siemens.Engineering* assemblies; load the rest of ApiPath if missing
```

Unwrap `TargetInvocationException` to read the real error message.

| Item | Type |
|---|---|
| Button | `Siemens.Engineering.HmiUnified.UI.Widgets.HmiButton` |
| IO field | `Siemens.Engineering.HmiUnified.UI.Widgets.HmiIOField` (value from a ProcessValue tag dynamization) |
| Text | `Siemens.Engineering.HmiUnified.UI.Shapes.HmiText` |
| Rectangle | `HmiRectangle` (Shapes). Rounded: `Corners.TopLeftRadius` and the other three corners |
| Circle | `HmiCircle` (Shapes). `CenterX`, `CenterY`, `Radius` |
| Faceplate | `Siemens.Engineering.HmiUnified.UI.Controls.HmiFaceplateContainer` |
| Tag dynamization | `TagDynamization` |
| Range entry | `MappingTableEntryRange` |

Common properties that worked: `BackColor`, `BorderColor`, `BorderWidth`, `ForeColor`, `Font.Weight`, `Font.Size`, screen `BackColor`.

**Screens and items:**

```csharp
var screens = Get(hmi, "Screens");
var screen = Call(screens, "Find", "MyScreen") ?? Call(screens, "Create", "MyScreen");
var items = Get(screen, "ScreenItems");
var btn = CallGeneric(items, "Create", FindType("Siemens.Engineering.HmiUnified.UI.Widgets.HmiButton"), "Gen_Btn_1");
Set(btn, "Left", 190); Set(btn, "Top", 60); Set(btn, "Width", 250); Set(btn, "Height", 150);
Set(Get(btn, "Font"), "Size", 18);
Call(item, "Delete");
```

- Give generated items a name prefix (e.g. `Gen_`, `Nav_`). Then the tool can delete and rebuild only its own items and never touch hand-made ones.
- **Start screen:** `Set(Get(hmi, "RuntimeSettings"), "StartScreen", "MyScreen")`.
- **Unified limits:** buttons have no corner radius, text has no wrap, and there's no reachable HMI styles list.

**Faceplates:**
- Create: `CallGeneric(items, "Create", FaceplateType, name, "V0.0.7\\FP_Name")`. The third argument is the contained type.
- Contained type: from `ProjectLibrary.TypeFolder`, take the newest version whose State isn't InWork. **It must be released.**
- Interface: `Set(Call(Get(fp, "Interface"), "Find", "Card"), "Value", "<HMI tag name>")`.
- Colors through the interface: `Interface.Find("Back_Color").Value = Color` (also Text_Color, Border_Color). Alpha 0 = transparent.
- Faceplate type **contents** can't be exported or edited through Openness. Edit them by hand in TIA.

**Tag dynamization with ranges** (visibility, colors, any property):

```csharp
var dyns = Get(item, "Dynamizations");
var old = Call(dyns, "Find", "Visible"); if (old != null) Call(old, "Delete");
var d = CallGeneric(dyns, "Create", FindType("TagDynamization"), "Visible");
Set(d, "Tag", "MyDB_Sel");
var mt = Get(Get(d, "ValueConverter"), "MappingTable");
Set(mt, "ConditionType", "Range");
var e = CallGeneric(Get(mt, "Entries"), "Create", FindType("MappingTableEntryRange"));
Set(e, "RangeType", "Range");
Set(e, "From", 1); Set(e, "To", 1); Set(e, "Value", true);
```

- **Show only when tag == N:** set the item's Visible to false, then add one range N..N → true. Works with Bool tags (N = 1).
- **Colors:** Value is a `System.Drawing.Color`. Color entries also need `AlternateValue` (e.g. `Color.Red`), or the Runtime download is rejected.
- **Lamp colors:** a BackColor dynamization with ranges on a button (e.g. 0..0 gray, 1..1 green).
- **Text from a tag:** dynamize `Text` with a String tag.

**Tap event script:**

```csharp
var ehs = Get(btn, "EventHandlers");
var h = Call(ehs, "Find", "Tapped") ?? Call(ehs, "Create", "Tapped");   // event is an enum: convert the string to the parameter's enum type
Set(Get(h, "Script"), "ScriptCode", "\nHMIRuntime.Tags.SysFct.SetTagValue(\"MyDB_Click\", 3);\n");
```

**Static text** is formatted text. For each entry in `Get(Get(item, "Text"), "Items")`, set `Text` to the first format accepted: `<body><p>..</p></body>`, then the full ProjectText XML, then plain text. Escape with `SecurityElement.Escape`.

**HMI tags:**

```csharp
var tags = Get(hmi, "Tags");
if (Call(tags, "Find", name) == null)
{
    var t = Call(tags, "Create", name, "Default tag table");
    Set(t, "Connection", connectionName);   // read it off an existing tag that has a PlcTag, else Get(hmi, "Connections")
    Set(t, "PlcTag", "MyDB.Arr[3].Field");
}
```

- **Naming:** use TIA's scheme, `MyDB.Arr[3]` → `MyDB_Arr{3}`. A whole struct or UDT can be one tag (e.g. for a faceplate interface).
- **HMI connection by hand:** Openness can't create it (the partner is read-only), and every HMI tag fails without it. Network view → Connections → HMI connection → drag the HMI onto the PLC → Ctrl+S. Have the tool check `Get(hmi, "Connections")` first and stop with one message if it's empty. Alternative: add an HMI tag by hand and browse to any PLC tag, which auto-creates `HMI_Connection_1`, then delete the helper tag, Ctrl+S, rerun.
- **Connection must use X1:** if TIA routed it through X2, open the connection's Properties → General and switch the HMI-side interface to X1.
- **Compile:** HMI compile isn't reachable through ICompilable. Compile the HMI in TIA (Software, rebuild all).
- **Read-only in V21:** some color-table properties throw "Property set method not found". Check `PropertyInfo.CanWrite` before setting, and name the property in the error.
- **Reset cached objects every run:** a disposed-object error on the 2nd run came from cached hmi/tags objects.

---

## SCL techniques proven on the PLC

Normal PLC code (not Openness) that makes generated projects work on any hardware.

**Address any module by HW ID** (no typed addresses):

```
RD_ADDR(LADDR := #hwId, PIADDR => #start, PICOUNT => #bytes, ...);    // input start byte + length
#raw := PEEK_WORD(area := 16#81, dbNumber := 0, byteOffset := #start + 2 * #ch);   // analog input
// digital input: PEEK_BOOL, channels = bytes * 8
// outputs: area 16#82 (PEEK to read back, POKE to write)
```

| Technique | How |
|---|---|
| One FC for any array size | `VAR_IN_OUT Items : Array[*] of "TypeX"`; size = `UPPER_BOUND(ARR := #Items, DIM := 1)` |
| Timers inside a UDT | Store a start time and compare with `TIME_TCK()`. TON inside a UDT caused HMI tag trouble |
| Hide internals from the HMI | Member attributes `{ ExternalAccessible := 'False'; ExternalVisible := 'False'; ExternalWritable := 'False'}` |
| Member called Name | Declare it as `"Name"` in an .scl source (reserved word) |
| Int → text, no sign/padding | `MID(IN := '0123456789', L := 1, P := digit + 1)` + `CONCAT`. INT_TO_STRING may add a sign |
| Copy a whole struct | `"DB".A := #Items[#k];` works for the same UDT type |

**Apply generated config once, keep later HMI edits:**
- Per-item: the generator writes `IF item.Cfg_Rev <> 5 THEN ...settings... item.Cfg_Rev := 5; END_IF;` and bumps the number on every save. A plain download applies it once.
- Whole-layout data: guard it with a stamp (a hash of the generated text), so it only re-applies when the layout changes.
- Call the generated FC first in OB1.

**View buffer** (one HMI faceplate shows any item of a type):
1. The HMI writes which item it wants (kind + index).
2. Each scan, an FC compares the buffer with a hidden last copy. Any field the HMI changed is written to the real item.
3. Then it copies real → buffer → last copy.
4. The faceplate binds to the buffer. The screen keeps a fixed item count however big the project gets.

---

## SIMATIC SD: whole projects from text

SIMATIC SD is TIA's plain-text format for blocks. An AI writes one job file, SDBuild turns it into a new TIA project with the CPU, code and DBs, compiles it and prints any errors.

Proven 2026-12-02: TIA V21, CPU 1512C-1 PN FW V2.9, LAD. A tank state machine (FB with timer, instance DB, OB1) built from one job file with 0 errors, 0 warnings.

**SDBuild** (`%USERPROFILE%\Openness\SDBuild`). Close the project in TIA and leave TIA open; SDBuild builds in that window.

| Command | What it does |
|---|---|
| `dotnet run -- export [folder]` | hardware.txt + tags.txt + every UDT and block of every PLC in the open project → `Openness\Exports\<Project>_<time>`. Read-only |
| `dotnet run -- build <job file or folder>` | New project, hardware + network, tags, UDTs, blocks (FCs/FBs → DBs → OBs, 3 retries), compile, print errors, save |
| `dotnet run -- add <job> [--dry] [--replace]` | Puts a job's blocks, types and tags into the **open** project and compiles. Backs up what it replaces, never saves. Proven 2026-12-23 |
| `dotnet run -- probe [word]` | Lists every Openness method whose name contains the word (from the DLLs, no TIA needed) |
| `dotnet run -- catalog "<text>" ...` | Starts TIA with no window, prints every hardware catalog match with its TypeIdentifier. Changes nothing |
| `dotnet run -- hmi <spec.txt>` | In the open project: checks for an HMI connection, creates HMI tags, deletes and rebuilds only its own prefixed (`Gen_`) items, prints OK/FAIL per line, **saves** |
| `dotnet run -- dump <screen> <item>` | Prints every property of a screen item plus its dynamizations and events |

Source: `tools/SDBuild` in this repo.

**HMI spec format** (`hmi` mode, one command per line, `|` between fields, `#` = comment):

```
prefix | Gen_                          generated items start with this; deleted and rebuilt each run
connection | HMI_Connection_1          optional; default = first HMI connection
click | <HMI tag>                      tag that button taps write their click code to
pagetag | <HMI tag>                    tag used by "page" visibility
tag | <HMI tag> | <PLC tag>            create HMI tag if missing (e.g. MyDB_R{11} | MyDB.R[11])
screen | <name> [| W | H]              find/create screen, delete its prefixed items
page | <n> | all                       following items only visible when pagetag == n (all = always)
button | Name | L | T | W | H | Text | Click [| FontSize]
text   | Name | L | T | W | H | Text [| FontSize]
label  | Name | L | T | W | H | Tag [| FontSize]        text shown from a String tag
field  | Name | L | T | W | H | Tag [| FontSize]        IO field showing a tag
rect   | Name | L | T | W | H | #RRGGBB [| corner radius]   rectangle
start  | <screen name>                                 screen the panel opens with
dyn    | Name | Property | Tag [| a..b=v ; c..d=v]     tag dynamization, optional ranges (#RRGGBB, true/false, numbers)
set    | Name | Property.Path | Value                   set any property (enums by name)
```

Buttons write their click code to one Int tag (SetTagValue). The PLC acts on the code and clears it. Colors are `#RRGGBB` or `#AARRGGBB`.

**Job file format:** text before the first `@@@` line is ignored. Each `@@@ <path>` line starts a file. SDBuild writes them as UTF-8 with BOM.

```
Tank state machine - notes for humans go here
@@@ hardware.txt
SM_Station | PLC_1 | OrderNumber:6ES7 512-1CK01-0AB0/V2.9 | 192.168.0.1
@@@ PLC_1/tags.txt
Default tag table | startPb | Bool | %I0.0
@@@ PLC_1/FB_StateMachine.s7dcl
...
@@@ PLC_1/FB_StateMachine.s7res
...
@@@ PLC_1/Main.s7dcl
...
```

- `hardware.txt`: `Device | Item | TypeIdentifier [| IP]`, one line per CPU. Devices with an IP join subnet `PN_1`. The rail line (6ES7 590) is skipped. IO cards: `SDBuild cards` (ran in TIA V21: slots and addresses OK, 4-20 mA is by hand when the channels are "From template").
- `<PLC>/tags.txt`: `Table | Name | DataType | Address` (SD has no tag tables in V21).
- `<PLC>/constants.txt` (optional): `Table | Name | DataType | Value`. PLC user constants, made before the blocks, for array ends like `Array[0.."TANK_LAST"]`. Uses `tagTable.UserConstants.Create(name, type, value)`. Ran in TIA V21.
- UDT syntax that compiles: `TYPE "UDT_Pump" : STRUCT ... END_STRUCT; END_TYPE`.
- Every `.scl` in a PLC folder is added as an external source and generated before the SD blocks are imported.

**Openness calls behind it:**

| Task | Call |
|---|---|
| Export a block | `block.ExportAsDocuments(new DirectoryInfo(dir), block.Name)` → .s7dcl (logic) + .s7res (texts, YAML) |
| Import a block | `plc.BlockGroup.Blocks.ImportFromDocuments(new DirectoryInfo(dir), name, ImportDocumentOptions.Override)` |
| Import a UDT | `plc.TypeGroup.Types.ImportFromDocuments(...)` |
| Empty TIA to build in | `TiaPortal.GetProcesses()` → the one with `ProjectPath == null` → `Attach()` |
| New project | `tia.Projects.Create(new DirectoryInfo(dir), name)` |
| Add a CPU | `project.Devices.CreateWithItem("OrderNumber:6ES7 512-1CK01-0AB0/V2.9", "PLC_1", "SM_Station")` |
| Compile errors | `plc.GetService<ICompilable>().Compile()` → walk Messages recursively |

**Block file shape** (FB shown; `FUNCTION "Name" : Void` and `ORGANIZATION_BLOCK "Main"` work the same):

```
{
    S7_Optimized := "TRUE";
    S7_PreferredLanguage := "LAD";
    S7_Version := "0.1"
}
FUNCTION_BLOCK "FB_Motor"
    VAR_INPUT
        Start : Bool;
        Stop : Bool;
    END_VAR
    VAR_OUTPUT
        Run : Bool;
    END_VAR
    VAR
        State : Int;
        RunTimer : TON_TIME;
    END_VAR

    {
        S7_Language := "LAD";
        S7_NetworkComment := "NW1_COMMENT";
        S7_NetworkTitle := "NW1_TITLE"
    }
    NETWORK
        RUNG wire#powerrail
            Contact( #Start )
            wire#w1
            I_Contact( #Stop )
            Coil( #Run )
        END_RUNG
        RUNG wire#powerrail
            Contact( #Run )
        END_RUNG wire#w1
    END_NETWORK
END_FUNCTION_BLOCK
```

(This example shows SD syntax only. Use your company's naming instead. See `skills/company-guidelines`.)

**LAD elements** (all compiled with 0 errors):

| Element | SD text |
|---|---|
| NO / NC contact | `Contact( "Tag" )` / `I_Contact( "Tag" )`. FB variables as `#Name` |
| Coil / set / reset | `Coil( … )` / `S_Coil( … )` / `R_Coil( … )` |
| Edge | `P_Contact( operand := "Tag", bit := "EdgeMem" )`, `N_Contact` the same |
| Compare | `{ S7_Templates := "SrcType := Int" }` then `GT_Contact( in1 := x, in2 := 50 )`. EQ_Contact the same |
| Move | `Move( in := 100, out1 => "Tag" )` |
| Add | `{ S7_Templates := "SrcType := Int" }` then `Add( in1 := a, in2 := b, out => c )` |
| Timer with own DB | `{ S7_Templates := "time_type := Time" }` then `"IEC_Timer_DB".TOF( pt := T#3s, et => )` |
| Timer inside an FB | declare `MixTimer : TON_TIME;` in VAR, call `#MixTimer.TON( pt := T#5s, et => )` with the same template |
| Counter | `{ S7_Templates := "value_type := Int" }` then `"Cnt_DB".CTU( r := x, pv := 5, cv => y )` |
| FB call | `"InstDB"( In1 := x, Out1 => y )`. No parameters: `"InstDB"()` |
| Boxes in series | list them in order in one rung. Each box's output feeds the next (compare → TON → Move) |
| Parallel branch | `wire#w1` after the first contact, a second `RUNG wire#powerrail … END_RUNG wire#w1` (seal-in above) |
| 3+ way OR branch | one RUNG with `wire#w1`, then one `RUNG wire#powerrail … END_RUNG wire#w1` per extra branch |
| Another DB's value | `"Reactor_DB".TempPV` as an operand or FB parameter |
| Constants | negative constants work (`in2 := -5`); a constant can sit on either side of a compare |
| 1 s tick (no clock memory) | `I_Contact( #Tick )` → `#PulseTmr.TON( pt := T#1s, et => )` → `Coil( #Tick )`: true for one scan each second |
| Boxes straight off the rail | several Add boxes in one rung with no contact before them (always run) |

**DBs and texts:**
- Instance DB: `DATA_BLOCK SM_DB : FB_StateMachine` then `END_DATA_BLOCK`, header `S7_Optimized`, `S7_StandardRetain := "FALSE"`, `S7_Version`.
- Network title/comment = IDs in the header pragma (last line without `;`), text in the .s7res. Readable IDs like `NW1_TITLE` import and survive re-export.

```yaml
MultiLingualTexts:
  - id: NW1_TITLE
    en-US: Motor seal-in
  - id: NW1_COMMENT
    en-US: Start latches, Stop drops it
```

**SD gotchas:**
- Override replaces the whole block. To change an existing OB1, export, edit, import. Never write it fresh over code you want to keep.
- Stop any watch-mode exporter before hand-editing exported files, or it overwrites them.
- Single-instance IEC timer DBs sit under System blocks > Program resources. Export doesn't walk those yet.
- The block comment didn't export in our test. Other people's V21 exports do have `S7_BlockTitle` and `S7_BlockComment` in the header.
- **From Siemens' V21 help (not tested by us):** "IEC check" is lost on export, so set it again after an import. OBs come back as program cycle OBs with a new number. Block numbers are only kept when set by hand (`S7_BlockNumber`). STL, `AT`, supervisions and alarms aren't supported. Texts with `#` or `: ` need quotes in the .s7res.
- More ladder instructions, with how well each is proven: `skills/program-write/ladder.md`.
- Not tested yet: global DB as .s7dcl (as .scl it works), extra modules / IO cards through SD. Hardware through SD is planned for TIA V21.1.

---

## How to probe something new

When this doc doesn't cover something, find its names in minutes: build one by hand in TIA, read it back from code, copy what you see, then add it here.

1. **Build a golden example by hand:** set every option you care about to a known value.
2. **Read it back with the probe that fits:**

| What | Probe |
|---|---|
| Hardware settings | Log every attribute: `foreach (var a in obj.GetAttributeInfos()) log(a.Name + " = " + obj.GetAttribute(a.Name));`. Change one setting by hand, run again, compare |
| PLC blocks, DBs, UDTs | Export to XML (`ExportOptions.WithDefaults`) and read the file |
| Unified screen items | Dump every property by reflection, recursing into Dynamizations, EventHandlers, Interface |
| Unknown type or method name | `SDBuild probe <word>`, or list types in the Siemens.Engineering* assemblies whose name contains a keyword |

3. **Write it from code** on a fresh object, then compare it with the hand-built one in TIA.
4. **Add the result here:** the names, the codes, and any trap you hit.

---

## Gotchas and fixes

Every row is a problem we actually hit and the fix that worked.

| Problem | Fix |
|---|---|
| Write fails, error mentions "online" | Go offline in TIA first |
| "Yes to all" prompt never shows | It's hidden behind other windows |
| Export fails | Block is inconsistent: Compile → Software (rebuild all) first. New blocks must compile before a DB exports |
| `Name` / `Title` member won't compile from .scl | Declare as `"Name"`; rename Title (e.g. `Screen_Title`) |
| Disposed-object error on the 2nd run | Reset cached hmi/tags objects every run |
| `CreateFrom` fails on every dependent UDT | Create the UDTs they depend on first |
| Block missing after library install | Its dependency wasn't in the library. Test every library on a blank project |
| New project inherits old data | The DB master copy carried values. Wipe the DB after install |
| Library type change not showing | Release the version, then update the instances |
| Faceplate type not found from code | It must be released. InWork versions don't count |
| Unified color range rejected at download | Color mapping entries need AlternateValue |
| Runtime download rolls back | Software → rebuild all |
| "The controller tag … was not found" / every HMI tag fails | No HMI connection. Create it by hand (see HMI tags), Ctrl+S, rerun |
| HMI compile not reachable through ICompilable | Compile the HMI by hand (rebuild all) |
| Panel refuses download | Panel firmware older than the project (V20 vs V21). Load the matching Unified Comfort Panel image, or add the HMI at or below the panel's runtime version |
| IO device won't come up | IP clash: give every device a unique IP |
| "It is not possible to insert a server module" | Interface module out of slots: use IM 155-6 PN ST instead of BA, or remove a module |
| Module matched to the wrong device | Same module name on two IO devices: match the constant's device name to the station |
| Generated names collide | String limits cut the ending (_1/_2): shorten from the middle, keep the end |
| Download asks to reinitialize a DB | Its layout changed (array resized, field added). Values return to start values |
| Lost unsaved work after a TIA crash | Ctrl+S often. Project → Archive before big changes |
| Strange duplicate-type build errors | Two Program*.cs files in the folder. Keep one |
| Build can't overwrite the .exe | Close the running tool |
| C# tool split over several files crashes at start with "path1 is null" | A static field used another file's static field before it was set. Make it a property (`=>`) |
| "Sinamics G120X Basic Setup.addin" errors in Info | Unrelated add-in. Ignore |
| Catalog search for the full HMI article number finds nothing | Search shorter (`6AV2 128-3KB06` or `MTP1000`) |
| PLC download refused: no access rights | Openness-created projects skip the security wizard. Add role PLC_FullAccess and assign it to the enabled Anonymous user |
| Warning "The parameter '#x' might not be initialized" on an FB output | The FB reads its own output before writing it. Keep the value in a static and copy it to the output at the end |
| Build says 0 errors, download still fails on compile | The build compiles PLC software only. The download compiles hardware too |
| `EventHandlers.Find("Tapped")` fails | The event is an enum. Convert the string to the parameter's enum type |
| "Property set method not found" | Read-only property in V21. Check CanWrite before setting |
| HMI compile error right after adding the panel | X2 defaulted into X1's subnet. Set X2 to another subnet |
| HMI can't reach the PLC after the X2 fix | The connection was routed through X2. Switch its HMI-side interface to X1 |
| First HMI download drops partway | The panel IP changed mid-download. Download again |
| Browser saves Program.cs as Program (N).cs | Find the newest with `dir /b /o-d "%USERPROFILE%\Downloads\Program*.cs"` |

---

## Deployment

An add-in is an Openness tool packaged so it installs into TIA itself.

- **Package:** a `.addin` file. It can pull shared types and faceplates from a global library into the project, then run the tool's UI.
- **Install:** a folder with the `.addin` + an `Install.bat` that copies it to `%APPDATA%\Siemens\Automation\Portal V21\UserAddIns`.
- TIA Package Manager only distributes Siemens-published content, so it can't host your own tools. TIA Administrator handles installs, updates and licenses.

---

## Changelog

| Date | Project | Added |
|---|---|---|
| 2026-12-23 | Template project | First compile of all templates, 0 errors. Proven: ladder FBs with multi-instance TON/TOF, `P_Trig`, timer `.Q` as contact, default values and `S7_MLC` comments in ladder interfaces, block titles from .s7res, instance DBs and an all-SCL OB as .s7dcl, global DB with UDT members and start values as .scl |
| 2026-12-23 | Repo: Review, Explain, Write | SDBuild `add` (proven: `GenerateBlocksFromSource` and `ImportFromDocuments` with Override replace a block in the open project without deleting it first, and the PLC compile updates its instance DB), TiaExport 0.3 (CPU settings and channels proven); SIMATIC SD limits from Siemens' help |
| 2026-12-14 | Repo setup | Merged project extraction: library calls, OB checks, Unified shapes/limits, 9 new gotchas. SDBuild source (all 6 modes) added to `tools/SDBuild` |
| 2026-12-09 | HMI build job (1212FC G2 + MTP1000) | Catalog lookup; HMI device + IPs from script; SCL through job files; HMI connection by hand; enum events; V21 read-only properties; access rights; X2 subnet and X1 connection fixes |
| 2026-12-02 | SIMATIC SD test | SDBuild export/build, one-file job, LAD/FB/DB syntax, text IDs, new project + CPU from script |
| 2026-11-23 | IO Scanner | Array resize via XML; station-aware module matching; name shortening; view buffer; probing |
| 2026-11-17 | IO Scanner | Unified screen building via reflection |
| 2026-11-13 | IO Scanner | Attach; system constants → HW IDs; DB export/import; SCL generation; AI channel codes |
