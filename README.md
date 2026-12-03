# Stoeckie Auto Mode (SmartThings Edge)

Automatic or Manual per zone. Routines pause for a while after someone operates a device by hand (app, wall switch, Hue button, remote, keypad), and continue by themselves afterwards. Everything stays visible and editable in the SmartThings app.

## How it works

* One **Automation** device per zone, e.g. "Automatisch Keuken licht", with an on/off switch: **on = Automatic, off = Manual**, and **Manual until 13:15**. Switch it on to go back to Automatic at once, or off to make it Manual on purpose.
* Your routines for that zone get two extra lines:
  * condition **"Automatisch Keuken licht is Automatic"** (they pause while the zone is Manual; it is also a trigger, so a routine runs again when the zone becomes Automatic and puts things right, for example turns a light off that was left on);
  * first action **"Automatisch Keuken licht: Routine is acting"**, so the changes that routine causes are not taken for manual ones.
* One hidden rule per zone sends a **signal** with the name of the device when one of the zone's devices changes (on/off, level, position, setpoint, mode), and one for every button press. A change only counts as the routine's own when that device starts changing within seconds after "Routine is acting" (lights 10 s, shades and heating 15 s), or within that time after the previous device of the routine started (a routine with many devices works through its list for a while, and a slow lamp reports late) and keeps moving without pauses (lights 8 s, heating 45 s). A shade that starts moving within 30 s after "Routine is acting" stays the routine's for the routine window (setting Routine window, default 120 s), whatever it reports: curtains that stop part-way, an end position reported late (a Somfy shade reported "open" 94 s after "opening") or a correction at the next poll do not turn the zone Manual; anything else, also a minute after a routine, turns the zone Manual. A button press is always manual. The signal starts with the kind: `light:`, `level:`, `shade:`, `heat:` or `button:` plus the device name. Send brightness changes as `level:` and on/off as `light:`: a lamp that reports its end level later (a Hue lamp reported 48 % right away and 50 % a minute later) then still counts as the routine's while the routine window is open.
* **Double press = Automatic again.** A button rule that signals `dbutton:<name>` instead of `button:<name>`: one press turns the zone Manual as before, a second press within 4 seconds gives the zone back to the routines. For buttons that only report single presses. The lamps such a button switched on and off again count as the routine's own changes.
* **Measuring errors.** A level signal can carry the value as a second argument (`signal("shade:Curtain", <shadeLevel of that curtain>)`, `signal("level:Lamp", <level of that lamp>)`; in the Rules API the argument is a device operand with trigger `Never`). A value that differs no more than the zone's tolerance from the last value that counted is ignored, so a closed curtain that reports 3 % instead of 2 % hours after it stopped no longer turns the zone Manual. The last value that counted stays the reference: a device that creeps on still counts once it is further away than the tolerance. The first value after a driver start only becomes the reference. Signals without a value (on/off, opening/closed, buttons, heating) count as before.
* A change of location mode makes all zones Automatic again (and opens the routine window, so the mode's own routines and scenes do not count as manual).

## Settings

| Device | Setting | Default |
|---|---|---|
| Automation zones | Zones (comma separated names, one device each) | empty |
| Automation zones | Time zone (for "manual until") | Central Europe |
| zone | Manual for (minutes): every new manual change starts it again; **0 = Manual until you switch the zone on** (no timer, a mode change does not reset it either) | 120, zones with "heating" or "verwarming" in the name 240, zones with "zonwering", "screen" or "awning" in the name 0 |
| zone | Routine window (seconds): how long a device that a routine started (lamp, curtain, heating) may keep changing and still be the routine's: a late level, a curtain still moving or stopped part-way. A change after this is manual. 0 = only the start time counts | 120 |
| zone | Start time (seconds): how long after a routine acts, or after the previous device of that routine started, a device may start changing and still be the routine's. Lower it (for example 2, with Routine window 0) so a wall switch pressed right after a motion routine counts as manual; raise it for a zone with many or slow devices (a LIFX lamp that misses a reply shows its new level up to 30 s later) | 0 = standard: lights 10, heating 15, shades 30 |
| zone | Shade tolerance (%): a curtain, shade or window whose position differs no more than this from its last position that counted is not seen as moved by hand. 0 = every change counts | 5 |
| zone | Light tolerance (%): the same for the level of a lamp | 1 |

## Install

1. Install the driver from the Stoeckie Edge Drivers channel.
2. App: Add device, Scan nearby. "Automation zones" appears.
3. Enter the zones in its settings. Names with accents (é, ï) are fine.
4. Add the condition and the first action to the routines of each zone, and one hidden or visible rule per zone: "if any device of the zone changes, set the zone to Change seen".

## Tips

* Put each button in a rule of its own. A rule checks all its conditions on every trigger, and a button keeps showing "pushed" after a press, so in a shared rule every light change would look like a button press.
* For "zone is Automatic" do not use "only when it changes": the condition is then only true at the moment the zone switches.

Forum: https://community.smartthings.com/t/312072

## Limits

* A manual change of a device in the first seconds after a routine switched that same device is taken for the routine's own.
* A device that changes by itself (its own schedule, a Hue app automation, a lamp that comes back after a power cut) counts as manual.
* Changes that are not reported (a lamp switched off at the wall) are not seen.
