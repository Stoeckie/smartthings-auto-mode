"""Auto Mode driver: change / routine window / manual timer / reset / local time."""
import os, calendar
import lupa.lua53 as lua53

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")

HARNESS = r'''
local function capmock(path)
  return setmetatable({}, {
    __index = function(t, k)
      if k == "NAME" then return path:match("([^.]+)$") end
      local v = capmock(path .. "." .. k); rawset(t, k, v); return v end,
    __call = function(_, a) return { path = path, arg = a } end })
end
local caps = capmock("cap")
caps["silvervalley08660.autoMode"].ID = "autoMode"
caps["silvervalley08660.autoZones"].ID = "autoZones"
caps["silvervalley08660.autoSignal"].ID = "autoSignal"
caps.refresh.ID = "refresh"
package.loaded["st.capabilities"] = caps
package.loaded["st.driver"] = function(name, tmpl)
  DRIVER = tmpl
  tmpl.get_devices = function() return DEVICES end
  tmpl.try_create_device = function(_, info) CREATED[#CREATED + 1] = info end
  tmpl.run = function() end
  return tmpl
end
package.loaded["log"] = { info = function() end, warn = function() end, error = function() end, debug = function() end }
package.loaded["st.json"] = { encode = function(x) return tostring(x) end, decode = function() return {} end }
NOW = 1794132000
os.time = (function(orig) return function(t) if t then return orig(t) end return NOW end end)(os.time)
DEVICES, CREATED, TIMERS = {}, {}, {}
function NEW(info)
  local d = { id = info.id, label = info.label, device_network_id = info.dni, preferences = info.prefs or {},
              parent_assigned_child_key = info.key, fields = {}, events = {} }
  function d:get_field(k) local v = self.fields[k]; if v == nil then return end; return v end -- like the hub: no value at all
  function d:set_field(k, v) self.fields[k] = v end
  function d:emit_event(e) self.events[#self.events + 1] = e; self.last = self.last or {}; self.last[e.path] = e.arg end
  function d:online() end
  function d:get_latest_state(comp, cap, attr)
    for k, v in pairs(self.last or {}) do if k:sub(-#attr - 1) == "." .. attr and k:find(tostring(cap), 1, true) then return v end end
  end
  function d:supports_capability(c) return true end
  function d:get_parent_device() return HUB end
  d.thread = { call_with_delay = function(_, s, fn) TIMERS[#TIMERS + 1] = { at = NOW + s, fn = fn }; return #TIMERS end,
               cancel_timer = function(_, t) if TIMERS[t] then TIMERS[t].fn = nil end end }
  DEVICES[#DEVICES + 1] = d
  return d
end
function RUN_TIMERS()
  for _, t in ipairs(TIMERS) do if t.fn and t.at <= NOW then local f = t.fn; t.fn = nil; f() end end
end
'''

def setup():
    lua = lua53.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(f'package.path = "{SRC}/?.lua;" .. package.path')
    lua.execute(HARNESS)
    lua.execute(f'dofile("{SRC}/init.lua")')
    return lua

def cmd(lua, mode):
    lua.execute(f'DRIVER.capability_handlers.autoMode.setMode(nil, Z, {{ args = {{ mode = "{mode}" }} }})')

def last(lua, attr):
    return lua.eval(f'Z.last["cap.silvervalley08660.autoMode.{attr}"]')

def test_zone_flow():
    lua = setup()
    lua.execute('HUB = NEW({ id = "h", dni = "automode-hub", prefs = { zones = "Keuken licht, Verwarming slaapkamer", timeZone = "CET" } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, HUB)')
    created = lua.eval('CREATED')
    names = [created[i].label for i in range(1, len(created) + 1)]
    profiles = [created[i].profile for i in range(1, len(created) + 1)]
    assert names == ["Keuken licht", "Verwarming slaapkamer"]
    assert profiles == ["automode-zone", "automode-zone-heat"]
    lua.execute('Z = NEW({ id = "z", label = "Keuken licht", key = "zone:keuken licht", prefs = { manualMinutes = 120, busySeconds = 120 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    assert last(lua, "mode") == "auto"
    # a routine acts: its own changes inside the window are ignored
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 60')
    cmd(lua, "change")
    assert last(lua, "mode") == "auto"
    # after the window a change is manual; 2026-11-08 10:00:00 UTC + 60 + 130 s -> until 13:03 CET
    lua.execute('NOW = NOW + 130')
    cmd(lua, "change")
    assert last(lua, "mode") == "manual"
    assert last(lua, "until") == "13:03"
    # another manual change starts the time again
    lua.execute('NOW = NOW + 1800')
    cmd(lua, "change")
    assert last(lua, "until") == "13:33"
    lua.execute('NOW = NOW + 7199; RUN_TIMERS()')
    assert last(lua, "mode") == "manual"
    lua.execute('NOW = NOW + 2; RUN_TIMERS()')
    lua.execute('RUN_TIMERS()')
    assert last(lua, "mode") == "auto"
    # reset (mode change): automatic and the routine window is open
    cmd(lua, "manual")
    assert last(lua, "mode") == "manual"
    cmd(lua, "reset")
    assert last(lua, "mode") == "auto"
    cmd(lua, "change")
    assert last(lua, "mode") == "auto"

def test_local_time():
    lua = setup()
    clock = lua.eval('DRIVER._auto.clock')
    t = calendar.timegm((2026, 11, 8, 10, 0, 0))
    assert clock("CET", t) == "11:00"
    t = calendar.timegm((2026, 7, 1, 12, 0, 0))
    assert clock("CET", t) == "14:00" and clock("PT", t) == "05:00" and clock("GMT", t) == "13:00"
    t = calendar.timegm((2026, 3, 29, 0, 59, 0))   # just before EU summer time
    assert clock("CET", t) == "01:59"
    t = calendar.timegm((2026, 3, 29, 1, 0, 0))
    assert clock("CET", t) == "03:00"

def sig(lua, src):
    lua.execute(f'DRIVER.capability_handlers.autoSignal.signal(nil, Z, {{ args = {{ source = "{src}" }} }})')

def test_signals_right_after_routine():
    lua = setup()
    lua.execute('HUB = NEW({ id = "h", dni = "automode-hub", prefs = { zones = "", timeZone = "CET" } })')
    lua.execute('Z = NEW({ id = "z", label = "Keuken", key = "zone:keuken", prefs = { manualMinutes = 120, busySeconds = 120 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 2'); sig(lua, "light:A")      # the routine switches lamp A
    lua.execute('NOW = NOW + 3'); sig(lua, "light:A")      # and its level follows
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 20'); sig(lua, "light:A")     # someone dims it 25 s after the routine
    assert last(lua, "mode") == "manual"
    cmd(lua, "auto"); cmd(lua, "routine")
    lua.execute('NOW = NOW + 30'); sig(lua, "light:B")     # a lamp the routine did not touch, 30 s later
    assert last(lua, "mode") == "manual"
    cmd(lua, "auto"); cmd(lua, "routine")
    for _ in range(6):                                      # a window keeps moving for a minute
        lua.execute('NOW = NOW + 10'); sig(lua, "shade:W")
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 70'); sig(lua, "shade:W")     # moved again after the routine window: by hand
    assert last(lua, "mode") == "manual"
    cmd(lua, "auto"); cmd(lua, "routine")
    lua.execute('NOW = NOW + 2'); sig(lua, "shade:Slide Backdoor")    # closing
    lua.execute('NOW = NOW + 30'); sig(lua, "shade:Slide Backdoor")   # stopped part-way
    lua.execute('NOW = NOW + 70'); sig(lua, "shade:Slide Backdoor")   # the next poll corrects the position
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 5'); sig(lua, "shade:Other")              # a shade the routine did not move
    assert last(lua, "mode") == "manual"
    cmd(lua, "auto"); cmd(lua, "routine")
    lua.execute('NOW = NOW + 1'); sig(lua, "shade:Kitchen Shade")    # "opening"
    lua.execute('NOW = NOW + 94'); sig(lua, "shade:Kitchen Shade")   # "open" 94 s later (Somfy, 10-11-2026)
    assert last(lua, "mode") == "auto"
    cmd(lua, "auto"); cmd(lua, "routine")
    lua.execute('NOW = NOW + 1'); sig(lua, "button:K")     # a button is always manual
    assert last(lua, "mode") == "manual"


def test_hold_until_switched_on():
    """Manual for (minutes) 0: Manual until switched on; no timer and no reset by a mode change."""
    lua = setup()
    lua.execute('HUB = NEW({ id = "h", dni = "automode-hub", prefs = { zones = "Zonweringen", timeZone = "CET" } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, HUB)')
    assert lua.eval('CREATED[1].profile') == "automode-zone-hold"
    lua.execute('Z = NEW({ id = "z", label = "Zonweringen", key = "zone:zonweringen", prefs = { manualMinutes = 0, busySeconds = 120 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    cmd(lua, "change")
    assert last(lua, "mode") == "manual" and last(lua, "until") == "until switched on"
    lua.execute('for i = 1, 30 do NOW = NOW + 3600; RUN_TIMERS() end')
    assert last(lua, "mode") == "manual"
    cmd(lua, "reset")
    assert last(lua, "mode") == "manual"
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')    # driver restart keeps it
    assert last(lua, "mode") == "manual" and last(lua, "until") == "until switched on"
    cmd(lua, "auto")
    assert last(lua, "mode") == "auto"


def test_renamed_zone_no_duplicate():
    """A zone renamed in the app (old key, new label) does not get a second device at the next start."""
    lua = setup()
    lua.execute('HUB = NEW({ id = "h", dni = "automode-hub", prefs = { zones = "", timeZone = "CET" } })')
    lua.execute('Z = NEW({ id = "z", label = "Gang licht", key = "zone:gang en wc licht", prefs = {} })')
    lua.execute('Z.parent_device_id = "h"')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, HUB)')
    assert lua.eval('#CREATED') == 0


def test_late_level_report_is_routine():
    """A Hue lamp reports its end level a minute after the routine: not manual. A level change without
    a routine, or after the window, is manual."""
    lua = setup()
    lua.execute('Z = NEW({ id = "z", label = "Gang", key = "zone:gang", prefs = { manualMinutes = 120, busySeconds = 120 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    def sig(src):
        lua.execute(f'DRIVER.capability_handlers.autoSignal.signal(nil, Z, {{ args = {{ source = "{src}" }} }})')
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 1')
    sig("light:Hal Trap Licht")
    sig("level:Hal Trap Licht")
    lua.execute('NOW = NOW + 60')
    sig("level:Hal Trap Licht")
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 120')
    sig("level:Hal Trap Licht")
    assert last(lua, "mode") == "manual"


def test_slow_window_is_routine():
    """A roof window reports opening right away and its position 30 s later: still the routine's."""
    lua = setup()
    lua.execute('Z = NEW({ id = "z", label = "Dakramen", key = "zone:dakramen", prefs = { manualMinutes = 120, busySeconds = 120 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    def sig(src):
        lua.execute(f'DRIVER.capability_handlers.autoSignal.signal(nil, Z, {{ args = {{ source = "{src}" }} }})')
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 6'); sig("shade:Roof Window 1")
    lua.execute('NOW = NOW + 30'); sig("shade:Roof Window 1")
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 60'); sig("shade:Roof Window 1")    # a late correction: still the routine's
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 200'); sig("shade:Roof Window 1")   # after the routine window: by hand
    assert last(lua, "mode") == "manual"


def test_restart_sends_nothing_unchanged():
    """A driver restart does not send the mode again when the app already shows it (rules would fire)."""
    lua = setup()
    lua.execute('Z = NEW({ id = "z", label = "Gordijnen", key = "zone:gordijnen", prefs = { manualMinutes = 120, busySeconds = 120 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    assert last(lua, "mode") == "auto"
    lua.execute('Z.events = {}')
    n = 0
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    assert lua.eval('#(Z.events or {})') == n


def test_routine_with_many_slow_lamps_stays_automatic():
    """17-11-2026: the outside lights routine dims 19 lamps one after another (10 s) and a LIFX lamp that missed
    a reply reports a few seconds later. Each lamp begins within seconds of the one before: all the routine's.
    Before, the last lamps came more than 10 s after "Routine is acting" and the zone went Manual for hours."""
    lua = setup()
    lua.execute('Z = NEW({ id = "z", label = "Buiten licht", key = "zone:buiten licht", prefs = { manualMinutes = 120, busySeconds = 120 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    cmd(lua, "routine")
    for i in range(18):                                     # one lamp every second, the 18th after 18 s
        lua.execute('NOW = NOW + 1'); sig(lua, f"level:Lamp {i}")
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 4'); sig(lua, "level:Lamp late")     # missed a reply, reports 4 s after the others
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 9'); sig(lua, "light:Lamp 20")       # switched too, within 10 s of the previous lamp
    lua.execute('NOW = NOW + 1'); sig(lua, "level:Lamp 20")
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 25'); sig(lua, "level:Lamp 3")       # a lamp of the routine reports its end level
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 1'); sig(lua, "level:Lamp other")    # a lamp the routine did not touch, 26 s later
    assert last(lua, "mode") == "manual"


def test_change_after_the_routine_window_is_manual_whatever_came_before():
    lua = setup()
    lua.execute('Z = NEW({ id = "z", label = "Buiten licht", key = "zone:buiten licht", prefs = { manualMinutes = 120, busySeconds = 30 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    cmd(lua, "routine")
    for i in range(6):                                      # lamps keep starting every 5 s: 30 s in all
        lua.execute('NOW = NOW + 5'); sig(lua, f"level:Lamp {i}")
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 5'); sig(lua, "level:Lamp 7")  # 35 s: the routine window (30 s) is over
    assert last(lua, "mode") == "manual"
    cmd(lua, "auto"); cmd(lua, "routine")
    for i in range(6):
        lua.execute('NOW = NOW + 5'); sig(lua, f"light:Lamp {i}")
    lua.execute('NOW = NOW + 5'); sig(lua, "light:Lamp 7")
    assert last(lua, "mode") == "manual"


def test_voice_command_shortly_after_a_routine_is_still_manual():
    # the kitchen lights go on by motion; 20 s later someone switches another lamp by voice: manual, as before
    lua = setup()
    lua.execute('Z = NEW({ id = "z", label = "Keuken", key = "zone:keuken", prefs = { manualMinutes = 120, busySeconds = 120 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 1'); sig(lua, "light:Tafel"); sig(lua, "level:Tafel")
    lua.execute('NOW = NOW + 1'); sig(lua, "light:Aanrecht"); sig(lua, "level:Aanrecht")
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 20'); sig(lua, "light:Koelkast")
    assert last(lua, "mode") == "manual"


def test_start_time_setting_for_a_zone_with_slow_lamps():
    # a lamp that missed a reply shows its level at the next poll, up to 30 s later: the zone setting covers that
    lua = setup()
    lua.execute('Z = NEW({ id = "z", label = "Buiten licht", key = "zone:buiten licht", prefs = { manualMinutes = 120, busySeconds = 120, startSeconds = 30 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 2'); sig(lua, "level:Lamp 1")
    lua.execute('NOW = NOW + 25'); sig(lua, "level:Lamp 2")       # 25 s after the previous lamp
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 35'); sig(lua, "level:Lamp 3")       # 35 s: too late, also with the setting
    assert last(lua, "mode") == "manual"
    lua.execute('Z.preferences.startSeconds = 0')                 # 0 = the standard 10 s
    cmd(lua, "auto"); cmd(lua, "routine")
    lua.execute('NOW = NOW + 2'); sig(lua, "level:Lamp 1")
    lua.execute('NOW = NOW + 25'); sig(lua, "level:Lamp 2")
    assert last(lua, "mode") == "manual"


def test_hall_button_right_after_the_motion_routine_is_manual():
    # hall: routine window 0 and start time 2 (DS 18-11-2026): a dimmer pressed 4 s after the motion routine is manual
    lua = setup()
    lua.execute('Z = NEW({ id = "z", label = "Gang licht", key = "zone:gang licht", prefs = { manualMinutes = 120, busySeconds = 0, startSeconds = 2 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 1'); sig(lua, "light:Hal Trap Licht"); sig(lua, "level:Hal Trap Licht")
    lua.execute('NOW = NOW + 1'); sig(lua, "light:Hal Lamp Nis")               # the routine's second lamp
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 4'); sig(lua, "level:Hal Trap Licht")             # pressed on the wall
    assert last(lua, "mode") == "manual"


def test_short_routine_window_applies_to_lamps_and_shades_alike():
    lua = setup()
    lua.execute('Z = NEW({ id = "z", label = "Zone", key = "zone:zone", prefs = { manualMinutes = 120, busySeconds = 20 } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 2'); sig(lua, "shade:S"); sig(lua, "light:L"); sig(lua, "level:L")
    lua.execute('NOW = NOW + 15'); sig(lua, "shade:S"); sig(lua, "level:L")    # follow-ups inside 20 s
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 10'); sig(lua, "shade:S")                         # 27 s: after the window
    assert last(lua, "mode") == "manual"
    cmd(lua, "auto"); cmd(lua, "routine")
    lua.execute('NOW = NOW + 2'); sig(lua, "light:L"); sig(lua, "level:L")
    lua.execute('NOW = NOW + 25'); sig(lua, "level:L")                         # late level of a known lamp
    assert last(lua, "mode") == "manual"


def sigv(lua, src, value):
    lua.execute(f'DRIVER.capability_handlers.autoSignal.signal(nil, Z, {{ args = {{ source = "{src}", value = {value} }} }})')

def zone(lua, prefs="manualMinutes = 120, busySeconds = 120"):
    lua.execute('HUB = NEW({ id = "h", dni = "automode-hub", prefs = { zones = "", timeZone = "CET" } })')
    lua.execute('Z = NEW({ id = "z", label = "Curtains", key = "zone:curtains", prefs = { ' + prefs + ' } })')
    lua.execute('DRIVER.lifecycle_handlers.init(DRIVER, Z)')

def test_closed_curtain_that_reports_one_percent_more_stays_automatic():
    """1-12-2026: Slide Living Window went from 2 to 3 % hours after closing; the zone turned Manual for 5 hours."""
    lua = setup(); zone(lua)
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 2'); sig(lua, "shade:Slide")           # closing
    for v in (87, 66, 47, 27, 8, 2):
        lua.execute('NOW = NOW + 2'); sigv(lua, "shade:Slide", v)
    lua.execute('NOW = NOW + 2'); sig(lua, "shade:Slide")           # closed
    lua.execute('NOW = NOW + 6300'); sigv(lua, "shade:Slide", 3)    # the measuring error
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 600'); sigv(lua, "shade:Slide", 2)
    assert last(lua, "mode") == "auto"

def test_curtain_moved_more_than_the_tolerance_is_manual():
    lua = setup(); zone(lua)
    sigv(lua, "shade:Slide", 2)                                      # first value: the reference
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 600'); sigv(lua, "shade:Slide", 7)      # 5 % or less
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 600'); sigv(lua, "shade:Slide", 8)      # 6 % from the last position that counted
    assert last(lua, "mode") == "manual"

def test_curtain_that_creeps_on_counts_once_it_is_far_enough():
    lua = setup(); zone(lua)
    sigv(lua, "shade:Slide", 2)
    for v in (3, 4, 5, 6, 7):
        lua.execute('NOW = NOW + 600'); sigv(lua, "shade:Slide", v)
        assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 600'); sigv(lua, "shade:Slide", 8)
    assert last(lua, "mode") == "manual"

def test_lamp_level_one_percent_is_ignored_and_two_percent_is_manual():
    lua = setup(); zone(lua)
    sigv(lua, "level:Lamp", 50)
    lua.execute('NOW = NOW + 600'); sigv(lua, "level:Lamp", 49)
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 600'); sigv(lua, "level:Lamp", 52)
    assert last(lua, "mode") == "manual"

def test_tolerance_settings():
    lua = setup(); zone(lua, "manualMinutes = 120, busySeconds = 120, shadePercent = 10, lightPercent = 0")
    sigv(lua, "shade:Slide", 2); sigv(lua, "level:Lamp", 50)
    lua.execute('NOW = NOW + 600'); sigv(lua, "shade:Slide", 12)
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 600'); sigv(lua, "level:Lamp", 51)     # 0 = every change counts
    assert last(lua, "mode") == "manual"

def test_signals_without_a_value_count_as_before():
    lua = setup(); zone(lua)
    sigv(lua, "shade:Slide", 2)
    lua.execute('NOW = NOW + 600'); sig(lua, "shade:Slide")          # "opening": someone moved it
    assert last(lua, "mode") == "manual"

def test_first_value_while_a_routine_acts_is_the_routines_own():
    """A lamp the routine only dims: its first level (no reference yet) must claim the lamp for the routine."""
    lua = setup(); zone(lua)
    cmd(lua, "routine")
    lua.execute('NOW = NOW + 2'); sigv(lua, "level:Lamp", 48)
    lua.execute('NOW = NOW + 60'); sigv(lua, "level:Lamp", 50)      # late end level (Hue)
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 600'); sigv(lua, "level:Lamp", 80)     # by hand
    assert last(lua, "mode") == "manual"

def test_first_value_after_a_restart_is_only_the_reference():
    lua = setup(); zone(lua)
    sigv(lua, "shade:Slide", 3)
    assert last(lua, "mode") == "auto"

def test_profiles_have_the_tolerance_settings():
    root = os.path.dirname(SRC)
    for f in ("automode-zone.yaml", "automode-zone-hold.yaml"):
        text = open(os.path.join(root, "profiles", f)).read()
        assert "shadePercent" in text and "lightPercent" in text
        for line in text.splitlines():
            if "description:" in line:
                assert len(line.split("description:", 1)[1].strip().strip('"')) <= 300


def test_double_press_gives_the_zone_back_to_the_routines():
    """3-12-2026: Hall button, press twice = Automatic again. The button only reports single presses."""
    lua = setup(); zone(lua)
    sig(lua, "dbutton:Knop Hall")
    assert last(lua, "mode") == "manual"                      # one press: Manual, as before
    lua.execute('NOW = NOW + 2'); sig(lua, "dbutton:Knop Hall")
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 1'); sig(lua, "light:Hal Trap Licht")   # the lamp the button switched on
    lua.execute('NOW = NOW + 1'); sig(lua, "light:Hal Trap Licht")   # and off again
    assert last(lua, "mode") == "auto"

def test_two_single_presses_are_not_a_double_press():
    lua = setup(); zone(lua)
    sig(lua, "dbutton:Knop Hall")
    lua.execute('NOW = NOW + 26'); sig(lua, "dbutton:Knop Hall")     # on, and off half a minute later
    assert last(lua, "mode") == "manual"
    lua.execute('NOW = NOW + 2'); sig(lua, "dbutton:Knop Hall")      # now it is one
    assert last(lua, "mode") == "auto"
    lua.execute('NOW = NOW + 2'); sig(lua, "dbutton:Knop Hall")      # a third press starts again: Manual
    assert last(lua, "mode") == "manual"

def test_plain_button_stays_manual_on_two_presses():
    lua = setup(); zone(lua)
    sig(lua, "button:Dimmer"); lua.execute('NOW = NOW + 1'); sig(lua, "button:Dimmer")
    assert last(lua, "mode") == "manual"
