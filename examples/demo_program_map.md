# Program map: Template demo

Made by tiaplc from the export. Facts only, nothing here is a guess. The AI turns this into the explanation.

## Hardware

| Station | Item | Order number |
|---|---|---|
| Demo_Station | PLC_1 | 6ES7 512-1CK01-0AB0/V2.9 |

## PLC PLC_1

1 OB, 8 FBs, 1 FC, 1 global DB, 7 instance DBs, 2 data types, 8 tags.

### Call tree

- **TemplateDemo**
  - **AnalogInput** - Analog input with scaling, signal check and 4 limits
    - **ScaleLinear** - Raw analog value to engineering units
    - **LimitAlarm** - One limit with deadband and delay (4 calls)
  - **MotorStarter** - Motor starter with seal-in, interlock and feedback check
  - **AlarmLatch** - One alarm with delay, latch and acknowledge
  - **MotorReversing** - Forward/reverse motor with interlock and changeover delay
  - **ValveOnOff** - On/off valve with two limit switches and travel time check
  - **PumpLeadLag** - Two pumps that take turns, second one helps when needed
  - **BatchSequence** - Fill, mix, drain. Copy this for any step sequence

```mermaid
flowchart LR
  b0(["TemplateDemo"])
  b1["AnalogInput"]
  b0 --> b1
  b2["MotorStarter"]
  b0 --> b2
  b3["AlarmLatch"]
  b0 --> b3
  b4["MotorReversing"]
  b0 --> b4
  b5["ValveOnOff"]
  b0 --> b5
  b6["PumpLeadLag"]
  b0 --> b6
  b7["BatchSequence"]
  b0 --> b7
  b8["ScaleLinear"]
  b1 --> b8
  b9["LimitAlarm"]
  b1 --> b9
```

### IO list

| Tag | Address | Type | Used in |
|---|---|---|---|
| pumpStartPb | %I0.0 | Bool | reads: TemplateDemo |
| stopOk | %I0.1 | Bool | reads: TemplateDemo |
| interlockOk | %I0.2 | Bool | reads: TemplateDemo |
| pumpRunFeedback | %I0.3 | Bool | reads: TemplateDemo |
| resetPb | %I0.4 | Bool | reads: TemplateDemo |
| tankLevelRaw | %IW64 | Int | reads: TemplateDemo |
| pumpRunCmd | %Q0.0 | Bool | writes: TemplateDemo |
| alarmLamp | %Q0.1 | Bool | writes: TemplateDemo |

### Sequences

**BatchSequence, #statState**

```mermaid
stateDiagram-v2
  s0: STATE_IDLE (0)
  s10: STATE_FILL (10)
  s20: STATE_MIX (20)
  s30: STATE_DRAIN (30)
  s90: STATE_FAULT (90)
  [*] --> s0
  s0 --> s10: instStart.Q AND stopOk
  s10 --> s20: levelHigh
  s10 --> s90: NOT (levelHigh) AND instStepTimer.Q
  s20 --> s30: instMixTimer.Q
  s30 --> s0: NOT levelLow
  s30 --> s90: NOT (NOT levelLow) AND instStepTimer.Q
  s90 --> s0: resetPb
```

| From | To | When |
|---|---|---|
| STATE_IDLE (0) | STATE_FILL (10) | #instStart.Q AND #stopOk |
| STATE_FILL (10) | STATE_MIX (20) | #levelHigh |
| STATE_FILL (10) | STATE_FAULT (90) | NOT (#levelHigh) AND #instStepTimer.Q |
| STATE_MIX (20) | STATE_DRAIN (30) | #instMixTimer.Q |
| STATE_DRAIN (30) | STATE_IDLE (0) | NOT #levelLow |
| STATE_DRAIN (30) | STATE_FAULT (90) | NOT (NOT #levelLow) AND #instStepTimer.Q |
| STATE_FAULT (90) | STATE_IDLE (0) | #resetPb |
| any | STATE_FAULT (90) | #statState is any other number |
| any | STATE_IDLE (0) | NOT #stopOk AND #statState <> #STATE_FAULT |

### Blocks

#### OB TemplateDemo

Global data: DemoData (R/W), alarmLamp (W), interlockOk (R), pumpRunCmd (W), pumpRunFeedback (R), pumpStartPb (R), resetPb (R), stopOk (R), tankLevelRaw (R)

  - calls "InstAnalogInput"(rawValue := "tankLevelRaw", config := "DemoData".tankLevelConfig, status := "DemoData".tankLevelStatus)
  - calls "InstMotorStarter"(startPb := "pumpStartPb", stopOk := "stopOk", interlockOk := "interlockOk", runFeedback := "pumpRunFeedback", resetPb := "resetPb", runCmd => "pumpRunCmd")
  - calls "InstAlarmLatch"(condition := "DemoData".tankLevelStatus.highHigh, ackPb := "resetPb", lamp => "alarmLamp")
  - calls "InstMotorReversing"(startForwardPb := "DemoData".forwardCmd, startReversePb := "DemoData".reverseCmd, stopOk := "stopOk", interlockOk := "interlockOk")
  - calls "InstValveOnOff"(openRequest := "DemoData".valveOpenCmd, interlockOk := "interlockOk", openFeedback := FALSE, closedFeedback := TRUE, resetPb := "resetPb")
  - calls "InstPumpLeadLag"(runRequest := "DemoData".tankLevelStatus.high, helpRequest := "DemoData".tankLevelStatus.highHigh, pump1Ready := TRUE, pump2Ready := TRUE)
  - calls "InstBatchSequence"(startPb := "DemoData".batchStartCmd, stopOk := "stopOk", resetPb := "resetPb", levelHigh := "DemoData".tankLevelStatus.high, levelLow := "DemoData".tankLevelStatus.low)
  - "DemoData".batchStartCmd := FALSE
  - "DemoData".forwardCmd := FALSE
  - "DemoData".reverseCmd := FALSE

#### FB AlarmLatch

One alarm with delay, latch and acknowledge

| Parameter | Direction | Type | Comment |
|---|---|---|---|
| condition | input | Bool | TRUE while the problem is there |
| ackPb | input | Bool |  |
| delayTime | input | Time | ignores short blips |
| active | output | Bool | the problem is there now |
| unacknowledged | output | Bool | stays on until someone acknowledges it |
| lamp | output | Bool | on while active or not acknowledged |

- Network 1: Delay the condition
  - calls #instOnDelay.TON(IN := #condition, pt := #delayTime, et => )
  - #active is on when #instOnDelay.Q
- Network 2: Acknowledge
  - #unacknowledged is switched off when rising(#ackPb)
- Network 3: Latch a new alarm
  - #unacknowledged is latched on when rising(#active)
- Network 4: Lamp
  - #lamp is on when #active OR #unacknowledged

#### FB AnalogInput

Analog input with scaling, signal check and 4 limits

| Parameter | Direction | Type | Comment |
|---|---|---|---|
| rawValue | input | Int | straight from the input card |
| enable | input | Bool |  |
| config | inout | typeAnalogConfig |  |
| status | inout | typeAnalogStatus |  |

  - #tempUnderrange := #RAW_UNDER_BIPOLAR   (when #config.rawLow < 0)
  - #tempUnderrange := #RAW_UNDER_UNIPOLAR   (when NOT (#config.rawLow < 0))
  - #status.badSignal := #enable AND (#rawValue > #RAW_OVERRANGE OR #rawValue < #tempUnderrange)
  - #status.configError := #config.rawHigh <= #config.rawLow OR #config.scaledHigh <= #config.scaledLow
  - #status.value := "ScaleLinear"(rawValue := #rawValue, rawLow := #config.rawLow, rawHigh := #config.rawHigh, scaledLow := #config.scaledLow, scaledHigh := #config.scaledHigh)   (when NOT #status.badSignal AND NOT #status.configError)
  - #tempCheckLimits := #enable AND NOT #status.badSignal AND NOT #status.configError
  - calls #instHighHigh(enable := #tempCheckLimits, isHighLimit := TRUE, value := #status.value, limitValue := #config.limitHighHigh, deadband := #config.deadband, delayTime := #config.delayTime, active => #status.highHigh)
  - calls #instHigh(enable := #tempCheckLimits, isHighLimit := TRUE, value := #status.value, limitValue := #config.limitHigh, deadband := #config.deadband, delayTime := #config.delayTime, active => #status.high)
  - calls #instLow(enable := #tempCheckLimits, isHighLimit := FALSE, value := #status.value, limitValue := #config.limitLow, deadband := #config.deadband, delayTime := #config.delayTime, active => #status.low)
  - calls #instLowLow(enable := #tempCheckLimits, isHighLimit := FALSE, value := #status.value, limitValue := #config.limitLowLow, deadband := #config.deadband, delayTime := #config.delayTime, active => #status.lowLow)

#### FB BatchSequence

Fill, mix, drain. Copy this for any step sequence

| Parameter | Direction | Type | Comment |
|---|---|---|---|
| startPb | input | Bool |  |
| stopOk | input | Bool | stop pushbutton wired NC, so TRUE means not pressed |
| resetPb | input | Bool | leaves the fault state |
| levelHigh | input | Bool |  |
| levelLow | input | Bool | TRUE while there is still product |
| mixTime | input | Time |  |
| fillValve | output | Bool |  |
| mixer | output | Bool |  |
| drainValve | output | Bool |  |
| done | output | Bool | on for one scan when a batch ends |
| stateNumber | output | Int | for the HMI, 90 = fault |

  - calls #instStart(CLK := #startPb)
  - #done := FALSE
  - calls #instMixTimer(IN := #statState = #STATE_MIX, PT := #mixTime)
  - calls #instStepTimer(IN := (#statState = #STATE_FILL OR #statState = #STATE_DRAIN) AND #statState = #statLastState, PT := #STEP_TIMEOUT)
  - #statLastState := #statState
  - #statState := #STATE_FILL   (when #statState = #STATE_IDLE AND #instStart.Q AND #stopOk)
  - #statState := #STATE_MIX   (when #statState = #STATE_FILL AND #levelHigh)
  - #statState := #STATE_FAULT   (when #statState = #STATE_FILL AND NOT (#levelHigh) AND #instStepTimer.Q)
  - #statState := #STATE_DRAIN   (when #statState = #STATE_MIX AND #instMixTimer.Q)
  - #done := TRUE   (when #statState = #STATE_DRAIN AND NOT #levelLow)
  - #statState := #STATE_IDLE   (when #statState = #STATE_DRAIN AND NOT #levelLow)
  - #statState := #STATE_FAULT   (when #statState = #STATE_DRAIN AND NOT (NOT #levelLow) AND #instStepTimer.Q)
  - #statState := #STATE_IDLE   (when #statState = #STATE_FAULT AND #resetPb)
  - #statState := #STATE_FAULT   (when #statState = other)
  - #statState := #STATE_IDLE   (when NOT #stopOk AND #statState <> #STATE_FAULT)
  - #fillValve := #statState = #STATE_FILL
  - #mixer := #statState = #STATE_MIX
  - #drainValve := #statState = #STATE_DRAIN
  - #stateNumber := #statState

#### FB LimitAlarm

One limit with deadband and delay

| Parameter | Direction | Type | Comment |
|---|---|---|---|
| enable | input | Bool | FALSE clears the alarm |
| isHighLimit | input | Bool | TRUE = alarm above the limit, FALSE = below |
| value | input | Real |  |
| limitValue | input | Real |  |
| deadband | input | Real |  |
| delayTime | input | Time |  |
| active | output | Bool |  |

  - #statBeyond := FALSE   (when NOT #enable)
  - #statBeyond := TRUE   (when NOT (NOT #enable) AND #isHighLimit AND #value >= #limitValue)
  - #statBeyond := FALSE   (when NOT (NOT #enable) AND #isHighLimit AND NOT (#value >= #limitValue) AND #value < #limitValue - #deadband)
  - #statBeyond := TRUE   (when NOT (NOT #enable) AND NOT (#isHighLimit) AND #value <= #limitValue)
  - #statBeyond := FALSE   (when NOT (NOT #enable) AND NOT (#isHighLimit) AND NOT (#value <= #limitValue) AND #value > #limitValue + #deadband)
  - calls #instDelay(IN := #statBeyond, PT := #delayTime)
  - #active := #instDelay.Q

#### FB MotorReversing

Forward/reverse motor with interlock and changeover delay

| Parameter | Direction | Type | Comment |
|---|---|---|---|
| startForwardPb | input | Bool |  |
| startReversePb | input | Bool |  |
| stopOk | input | Bool | stop pushbutton wired NC, so TRUE means not pressed |
| interlockOk | input | Bool | all interlocks healthy |
| changeoverTime | input | Time | standstill time before the other direction may start |
| runForward | output | Bool |  |
| runReverse | output | Bool |  |

- Network 1: Forward
  - #runForward is on when (#startForwardPb OR #runForward) AND #stopOk AND #interlockOk AND NOT #runReverse AND NOT #instReverseOffDelay.Q
- Network 2: Reverse
  - #runReverse is on when (#startReversePb OR #runReverse) AND #stopOk AND #interlockOk AND NOT #runForward AND NOT #instForwardOffDelay.Q
- Network 3: Changeover delay after forward
  - calls #instForwardOffDelay.TOF(IN := #runForward, pt := #changeoverTime, et => )
- Network 4: Changeover delay after reverse
  - calls #instReverseOffDelay.TOF(IN := #runReverse, pt := #changeoverTime, et => )

#### FB MotorStarter

Motor starter with seal-in, interlock and feedback check

| Parameter | Direction | Type | Comment |
|---|---|---|---|
| startPb | input | Bool | start pushbutton (NO) |
| stopOk | input | Bool | stop pushbutton wired NC, so TRUE means not pressed |
| interlockOk | input | Bool | all interlocks healthy |
| runFeedback | input | Bool | contactor or drive says it is running |
| resetPb | input | Bool | clears the fault |
| feedbackTime | input | Time | how long the feedback may take |
| runCmd | output | Bool | to the contactor or drive |
| fault | output | Bool | no feedback in time, latched until reset |

- Network 1: Run command
  - #runCmd is on when (rising(#startPb) OR #runCmd) AND #stopOk AND #interlockOk AND NOT #fault
- Network 2: Feedback check
  - calls #instFeedbackDelay.TON(IN := #runCmd AND NOT #runFeedback, pt := #feedbackTime, et => )
  - #fault is latched on when #instFeedbackDelay.Q
- Network 3: Fault reset
  - #fault is switched off when #resetPb AND NOT #runCmd

#### FB PumpLeadLag

Two pumps that take turns, second one helps when needed

| Parameter | Direction | Type | Comment |
|---|---|---|---|
| runRequest | input | Bool | at least one pump needed |
| helpRequest | input | Bool | one pump isn't enough, e.g. high level |
| pump1Ready | input | Bool | in auto, no fault |
| pump2Ready | input | Bool |  |
| helpDelay | input | Time | how long helpRequest must last |
| pump1Run | output | Bool |  |
| pump2Run | output | Bool |  |
| noPumpReady | output | Bool | pump needed but none can run |

  - calls #instRequestEnd(CLK := #runRequest)
  - #statPump1Leads := NOT #statPump1Leads   (when #instRequestEnd.Q)
  - calls #instHelpDelay(IN := #runRequest AND #helpRequest, PT := #helpDelay)
  - #tempBoth := #instHelpDelay.Q
  - #pump1Run := #runRequest AND #pump1Ready AND (#statPump1Leads OR #tempBoth OR NOT #pump2Ready)
  - #pump2Run := #runRequest AND #pump2Ready AND (NOT #statPump1Leads OR #tempBoth OR NOT #pump1Ready)
  - #noPumpReady := #runRequest AND NOT #pump1Ready AND NOT #pump2Ready

#### FB ValveOnOff

On/off valve with two limit switches and travel time check

| Parameter | Direction | Type | Comment |
|---|---|---|---|
| openRequest | input | Bool | TRUE = open, FALSE = close |
| interlockOk | input | Bool | lost interlock closes the valve |
| openFeedback | input | Bool |  |
| closedFeedback | input | Bool |  |
| resetPb | input | Bool |  |
| travelTime | input | Time | longest normal stroke |
| openCmd | output | Bool | to the solenoid. FALSE = spring closes it |
| isOpen | output | Bool |  |
| isClosed | output | Bool |  |
| fault | output | Bool | latched until reset |

  - #statFault := FALSE   (when #resetPb)
  - #openCmd := #openRequest AND #interlockOk AND NOT #statFault
  - #tempSwitchError := #openFeedback AND #closedFeedback
  - #isOpen := #openFeedback AND NOT #tempSwitchError
  - #isClosed := #closedFeedback AND NOT #tempSwitchError
  - #tempInPlace := #openCmd AND #isOpen OR NOT #openCmd AND #isClosed
  - calls #instTravel(IN := NOT #tempInPlace, PT := #travelTime)
  - #statFault := TRUE   (when #instTravel.Q)
  - #fault := #statFault

#### FC ScaleLinear

Raw analog value to engineering units

| Parameter | Direction | Type | Comment |
|---|---|---|---|
| rawValue | input | Int |  |
| rawLow | input | Int |  |
| rawHigh | input | Int |  |
| scaledLow | input | Real |  |
| scaledHigh | input | Real |  |
| ScaleLinear | return | Real |  |

  - #ScaleLinear := #scaledLow   (when #rawHigh = #rawLow)
  - #ScaleLinear := #scaledLow + (INT_TO_REAL(#rawValue) - INT_TO_REAL(#rawLow)) * (#scaledHigh - #scaledLow) / (INT_TO_REAL(#rawHigh) - INT_TO_REAL(#rawLow))   (when NOT (#rawHigh = #rawLow))

> This is only here to save time. It doesn't replace an engineer. Check and test everything yourself before using it. The authors and the companies they work for are not responsible for errors, damage or losses that come from using it.
