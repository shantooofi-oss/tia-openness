"""A small project with one planted bug per check. Every check has to find its bug."""

TAGS = """Default | startPb | Bool | %I0.0
Default | limitSwitch | Bool | %I0.1
Default | motorFwd | Bool | %Q0.0
Default | motorRev | Bool | %Q0.1
Default | lampRun | Bool | %Q0.2
Default | hornOut | Bool | %Q0.3
Default | lampCopy | Bool | %Q0.2
Default | memWord | Word | %MW10
Default | memBit | Bool | %M10.3
Default | Motor Speed | Int | %IW64
Default | Tank_Level | Int | %IW66
Default | x1 | Bool | %I1.0
"""

SCL = '''
TYPE "Recipe"
   STRUCT
      amounts : Array[1..5] of Real;
      extra : STRUCT
         note : Int;
      END_STRUCT;
   END_STRUCT;
END_TYPE

DATA_BLOCK "ProcessDb"
{ S7_Optimized_Access := 'FALSE' }
   VAR
      neverWritten : Bool;
      neverRead : Int;
      resetCmd : Bool;
      speedSetpoint : Int;
      latchBit : Bool;
      edgeBit : Bool;
      value : Array[0..9] of Int;
   END_VAR
BEGIN
END_DATA_BLOCK

DATA_BLOCK "MotorDb"
   "badMotor"
BEGIN
END_DATA_BLOCK

FUNCTION_BLOCK "badMotor"
VERSION : draft
   VAR_INPUT
      enable : Bool;
      speed104 : Real;
      recipeIn : "Recipe";
      oldPointer : Any;
      p5 : Int; p6 : Int; p7 : Int; p8 : Int; p9 : Int; p10 : Int; p11 : Int;
   END_VAR
   VAR_OUTPUT
      running : Bool;
   END_VAR
   VAR
      counter : Int;
      delayTimer : TON_TIME;
      statState : Int;
   END_VAR
   VAR_TEMP
      tempTimer : TON_TIME;
      tempValue : Int;
      idx : Int;
   END_VAR
   VAR CONSTANT
      maxSpeed : Real := 50.0;
   END_VAR
BEGIN
   #tempTimer(IN := #enable, PT := T#1s);
   #delayTimer(IN := #enable, PT := T#0s);
   #delayTimer(IN := #running, PT := T#5s);
   "SharedTimer"(IN := #enable);
   IF #speed104 = 12.5 THEN
      #counter := #counter / #p5;
   END_IF;
   #counter := #tempValue;
   "ProcessDb".value[#p6 * 3] := 7;
   FOR #idx := 0 TO 12 DO
      "ProcessDb".value[#idx] := 37 * #counter;
      IF #counter > 37 THEN
         #idx := #idx + 1;
      END_IF;
   END_FOR;
   WHILE #counter > 0 DO
      #counter := #counter - 1;
   END_WHILE;
   CASE #statState OF
      0:
         IF #enable THEN #statState := 10; END_IF;
      10:
         IF NOT #enable THEN #statState := 25; END_IF;
      40:
         #statState := 0;
      50:
         #running := TRUE;
   END_CASE;
   IF #enable AND FALSE THEN
      #running := TRUE;
   END_IF;
   #undeclaredThing := 1;
   #running := #counter;
   "missingTag" := TRUE;
   "notThere"(a := 1);
END_FUNCTION_BLOCK

DATA_BLOCK "SharedTimer"
   TON_TIME
BEGIN
END_DATA_BLOCK

FUNCTION "LoopA" : Int
   VAR_INPUT
      n : Int;
   END_VAR
BEGIN
   // calls LoopB, which calls this again
   IF #n > 3 THEN
      #LoopA := "LoopB"(n := #n);
   END_IF;
END_FUNCTION

FUNCTION "LoopB" : Int
   VAR_INPUT
      n : Int;
   END_VAR
BEGIN
   #LoopB := "LoopA"(m := #n);
END_FUNCTION

FUNCTION "WriteOutputs" : Void
BEGIN
   // pokes, jumps, writes an input, reaches into an instance
   POKE_BOOL(area := 16#82, dbNumber := 0, byteOffset := 4, bitOffset := 0, value := TRUE);
   "limitSwitch" := FALSE;
   "MotorDb".enable := "MotorDb".counter > 1;
   IF "startPb" THEN
      GOTO finish;
   END_IF;
   "ProcessDb".neverRead := "ProcessDb".speedSetpoint;
finish:
   "ProcessDb".latchBit := "ProcessDb".neverWritten OR "ProcessDb".resetCmd;
END_FUNCTION

FUNCTION "NeverCalled" : Void
BEGIN
   // nobody calls this
   ;
END_FUNCTION
'''

LAD = '''{
    S7_Optimized := "TRUE";
    S7_PreferredLanguage := "LAD";
    S7_Version := "0.1"
}
ORGANIZATION_BLOCK "Main"
    { S7_Language := "LAD" }
    NETWORK
        RUNG wire#powerrail
            Contact( "startPb" )
            Coil( "motorFwd" )
        END_RUNG
        RUNG wire#powerrail
            Contact( "limitSwitch" )
            Coil( "motorRev" )
        END_RUNG
        RUNG wire#powerrail
            Contact( "startPb" )
            Coil( "lampRun" )
        END_RUNG
        RUNG wire#powerrail
            Contact( "startPb" )
            S_Coil( "hornOut" )
        END_RUNG
        RUNG wire#powerrail
            Contact( "startPb" )
            Contact( "memBit" )
            "MotorDb"( enable := "startPb" )
        END_RUNG
        RUNG wire#powerrail
            "WriteOutputs"()
            Move( in := "LoopA"(n := 1), out1 => "ProcessDb".speedSetpoint )
        END_RUNG
    END_NETWORK
    { S7_Language := "LAD" }
    NETWORK
        RUNG wire#powerrail
            Contact( "limitSwitch" )
            Coil( "lampRun" )
        END_RUNG
        RUNG wire#powerrail
            "Edges"()
        END_RUNG
    END_NETWORK
    NETWORK
        RUNG wire#powerrail
            Frobnicate #x
        END_RUNG
    END_NETWORK
END_ORGANIZATION_BLOCK
'''

EDGES = '''{ S7_Optimized := "TRUE"; S7_PreferredLanguage := "LAD"; S7_Version := "0.1" }
FUNCTION "Edges" : Void
    { S7_Language := "LAD" }
    NETWORK
        RUNG wire#powerrail
            Contact( "startPb" )
            P_Trig( "ProcessDb".edgeBit )
            S_Coil( "ProcessDb".latchBit )
        END_RUNG
        RUNG wire#powerrail
            Contact( "limitSwitch" )
            P_Trig( "ProcessDb".edgeBit )
            R_Coil( "ProcessDb".latchBit )
        END_RUNG
    END_NETWORK
END_FUNCTION
'''

QUIET = '''FUNCTION "Quiet" : Void
   VAR_OUTPUT
      result : Int;
   END_VAR
BEGIN
   IF "startPb" THEN
      #result := 1;
   END_IF;
END_FUNCTION
FUNCTION "Quiet" : Void
BEGIN
   ;
END_FUNCTION
'''

HMI_TAGS = """Name=Reset | Connection=C | PlcTag=ProcessDb.resetCmd | PlcName=PLC_1 | DataType=Bool
Name=Speed | Connection=C | PlcTag=ProcessDb.speedSetpoint | PlcName=PLC_1 | DataType=Int
Name=Lost | Connection=C | PlcTag=OldDb.gone | PlcName=PLC_1 | DataType=Int
"""

SCREEN = """SCREEN Height=800 | Width=1280 | Name=Main
  ITEM HmiButton "BtnReset" Left=10 Top=20 Width=150 Height=50 Visible=True Enabled=True Authorization=None Text="Reset"
    event: EventType=Tapped script: HMIRuntime.Tags.SysFct.SetTagValue("Reset", 1);
  ITEM HmiButton "BtnDead" Left=1200 Top=20 Width=150 Height=50 Visible=True Enabled=True Authorization=None Text="Nothing"
  ITEM HmiIOField "Field" Left=10 Top=100 Width=150 Height=50 Visible=True Enabled=True Authorization=None
    dyn: TagDynamization Tag=Speed | ReadOnly=False | PropertyName=ProcessValue
  ITEM HmiText "Txt" Left=10 Top=200 Width=150 Height=50 Visible=True Enabled=True Authorization=None
    dyn: TagDynamization Tag=NoSuchTag | ReadOnly=True | PropertyName=Text
"""

CPU = """PLC_1 | PlcProtectionAccessLevel | FullAccess
PLC_1 | ProtectionEnablePutGetCommunication | True
PLC_1 | ProtectionSummarizeSecurityEventsOnHighLoad | False
PLC_1 | WebserverActivate | True
"""

CHANNELS = "Station | AI 2xU_1 | 2 | Analog | Input | 0 | OperatingRange=11 | OperatingType=1\n"

FILES = {"settings/PLC_1_cpu.txt": CPU, "settings/channels.txt": CHANNELS, "hardware.txt": "Station | PLC_1 | OrderNumber:6ES7 512-1CK01-0AB0/V2.9 | 192.168.0.1\n",
         "PLC_1/tags.txt": TAGS, "PLC_1/code.scl": SCL, "PLC_1/Main.s7dcl": LAD, "PLC_1/Edges.s7dcl": EDGES, "PLC_1/quiet.scl": QUIET,
         "HMI_Panel/tags.txt": HMI_TAGS, "HMI_Panel/screens/Main.txt": SCREEN, "HMI_Panel/connections.txt": "Name=C\n"}

# Guidelines that ask for every company check, so each one has to find its bug.
RULES = """Company: Seeded
| ID | Level | Check | What it says |
|---|---|---|---|
| 1.1 | Rule | TAG-01 = camelCase, ask UPPER_SNAKE | tags |
| 1.2 | Rule | TAG-02; TAG-03 | plain and clear |
| 1.3 | Rec | TAG-05; TAG-09; TAG-10 = 12 | reuse, plural, short |
| 1.4 | Rule | TAG-06 = static:stat temp:temp; TAG-07 = UPPER_SNAKE; TAG-08 = type | prefixes |
| 1.5 | Rule | BLK-01 = Capital; BLK-02 = single:Inst multi:inst; BLK-04 = FB:FB_ | blocks |
| 2.1 | Rule | PRG-01; PRG-02; PRG-03; PRG-04; PRG-06; PRG-09 | structure |
| 2.2 | Rec | PRG-07; PRG-08; PRG-10; PRG-11; PRG-12; PRG-13; PRG-14 = 10; PRG-15; LIB-03 | more |
"""
