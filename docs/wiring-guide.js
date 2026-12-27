// Step-by-step wiring and testing guide for wiring-diagram.html, per stage.
// Each step: t = title, h = HTML body, w = wire ids to highlight, p = part ids to highlight,
// test = the test that must pass before the next step, where = 'home' | 'car'.
// Check numbers (check 8 …) refer to the README's Multimeter guide.

const GUIDE = {
  0: {
    intro: 'Stage 1 on the desk, wired exactly as it will go into the car, minus the GPS, DHT11 and body CAN. The 12 V adapter plays the car; the KEY wire is the ignition. Everything happens at home.',
    safety: ['Adapter unplugged from the wall while you wire or move a wire.',
             'Check the adapter’s + and − with the meter before connecting anything (a minus sign = swapped).',
             'Pi on the converter: shut it down with <code>sudo poweroff</code> before pulling the KEY wire (no shutdown script yet).',
             'Work on wood or cloth, not on metal; keep bare wire ends short.'],
    wiring: [
      { where:'home', t:'Prepare the CAN module', p:['sn'],
        h:'Jumper <b>off</b>, “121” resistor <b>removed</b>, a short wire from <b>TX to 3.3V</b> on the back.', test:'D1' },
      { where:'home', t:'Wire the ESP32 to the module', p:['sn', 'esp'], w:['v33', 'lgnd', 'crx', 'ctx'],
        h:'Module 3.3V → 3V3, GND → GND, RX → <b>G4</b>. Nothing on G21. Listen-only firmware flashed.', test:'D1' },
      { where:'home', t:'Set the delay relay', p:['rl'],
        h:'Mode <b>P-4</b>, <b>OP = 090.</b> (dot after the last digit = 90 s). Settings survive unplugging.' },
      { where:'home', t:'12 V source and the two Wagos', p:['desk'],
        h:'Adapter into the <b>barrel-to-screw adapter</b>. + → <b>red Wago</b>, − → <b>ground Wago</b>.', test:'D2' },
      { where:'home', t:'All grounds to the ground Wago', p:['rl', 'op', 'cv', 'esp'], w:['gcv', 'grl', 'gop', 'cgnd'],
        h:'Relay <b>GND</b> and <b>GND_T</b>, opto <b>G (input side)</b>, converter <b>IN−</b>, ESP32’s second <b>GND</b> pin. Lever closed on each, tug each wire.', test:'D3' },
      { where:'home', t:'12 V to the relay', p:['rl', 'desk'], w:['aon'],
        h:'Red Wago → relay <b>DC 6–30 V (+)</b> and relay <b>COM</b>.' },
      { where:'home', t:'The KEY wire', p:['rl', 'op', 'desk'], w:['accsig'],
        h:'One end in the red Wago. The other end is the key: it feeds relay <b>Trigger</b> and opto <b>IN1</b> (two wires in the Trigger screw, or a small Wago). Leave it <b>out</b> for now.', test:'D4' },
      { where:'home', t:'Relay NO → converter IN+', p:['rl', 'cv'], w:['sw12'],
        h:'Nothing on NC. USB tester in converter <b>USB 1</b>, no Pi yet.', test:'D5' },
      { where:'home', t:'Opto output → Pi pins 5 and 9', p:['op', 'pi'], w:['opout', 'opgnd'],
        h:'Only after the isolation check (D3). Pi off. <b>OUT1 → pin 5</b>, opto output <b>GND → pin 9</b> (inner row, 3rd and 5th pin from the corner). Output VCC unconnected.' },
      { where:'home', t:'Pi power and the ESP32', p:['cv', 'pi', 'esp'], w:['p5pi', 'usbesp'],
        h:'Converter <b>USB 1 → Pi USB-C</b> (short thick cable). ESP32 <b>USB-C → Pi USB 2</b>.', test:'D6' },
    ],
    tests: [
      { id:'D1', where:'home', t:'CAN module', p:['sn'],
        h:'Meter on beep: <b>3.3V to TX beeps</b>. Ω: <b>CANH to CANL reads OL</b>.' },
      { id:'D2', where:'home', t:'12 V source', p:['desk'],
        h:'DC 20 V, red on +, black on −: <b>about 12.3 V</b>, no minus sign.' },
      { id:'D3', where:'home', t:'Grounds and opto isolation', p:['rl', 'op', 'cv', 'esp'], w:['gcv', 'grl', 'gop', 'cgnd'],
        h:'Adapter unplugged, meter on beep. Ground Wago to relay GND, GND_T, opto G (input), converter IN−, ESP32 GND: <b>all beep</b>. Ground Wago to opto <b>G (output side)</b>: <b>silent</b>.' },
      { id:'D4', where:'home', t:'Key on: relay and opto switch', p:['rl', 'op'], w:['accsig'],
        h:'Adapter in. Relay display lights. KEY wire in: DC 20 V, red on <b>Trigger</b>, black on <b>GND_T</b> → <b>about 12.3 V</b>; the relay <b>clicks</b> and the opto’s channel-1 LED lights. <ul><li>12 V but no click: short-press <b>STOP</b> once, check it shows P-4.</li><li>0 V here but 12 V from Trigger to the ground Wago: <b>GND_T</b> not grounded.</li></ul>' },
      { id:'D5', where:'home', t:'Converter output, and the 90 s off', p:['rl', 'cv'], w:['sw12'],
        h:'Key on: <b>NO</b> and converter <b>IN+</b> about 12.3 V; USB tester <b>about 5.2 V</b>. KEY wire out: the opto LED goes off at once; the USB tester stays on for <b>about 90 s</b>, then click → 0 V. Blip: out for 2 s and back in → no click.' },
      { id:'D6', where:'home', t:'Whole Stage 1 on the desk', p:['pi', 'op', 'esp', 'cv'], w:['opout', 'opgnd', 'p5pi', 'usbesp'],
        h:'<ul><li>Key on: the Pi boots; <code>vcgencmd get_throttled</code> → <b>0x0</b>.</li><li>DC 20 V, black on pin 9, red on pin 5: <b>below 0.4 V</b> (key on).</li><li><code>python3 capture.py --check</code> finds the ESP32 and says “no CAN frames” (expected: CANH / CANL are empty).</li><li>Finish: <code>sudo poweroff</code>, wait for the green LED to stop, <i>then</i> pull the KEY wire: about 90 s later the power goes off.</li></ul>' },
    ],
  },
  1: {
    intro: 'Build order for Stage 1. Each step lists the test that must pass before the next one. Bench steps are at home; car steps with the <b>key out</b> unless a step says otherwise.',
    safety: ['Key out (or push-start off and the fob away) while connecting anything in the car.',
             'Never work near <b>yellow connectors</b> or yellow-sleeved looms: that’s the airbag system. (The CAN-H wire is a single <b>yellow wire</b> inside a normal harness at the cluster / screen: confirm it with the meter, ≈ 2.78 V key on, before touching it.)',
             'Never cut the CAN wires and never use scotch-lock taps on them.',
             'Fit fuses last on each wire, after its far end is connected and insulated.',
             'Pull trim with plastic trim tools, not a screwdriver.'],
    wiring: [
      { where:'home', t:'Prepare the CAN module', p:['sn'],
        h:'SN65HVD230 (VP230) module: check <b>TX</b> beeps to the chip’s leg 1 and <b>RX</b> to leg 4, solder a short wire from <b>TX to 3.3V</b> on the back, keep the <b>yellow jumper off</b> and <b>remove the “121” resistor</b>.', test:'T1' },
      { where:'home', t:'Wire the ESP32 to the module', p:['sn', 'esp'], w:['v33', 'lgnd', 'crx', 'ctx'],
        h:'Module 3.3V → 3V3, GND → GND, RX → <b>G4</b>. Nothing on G21. (A <b>second</b> ESP32 GND pin gets a ground wire to the chassis later, in the car.) Flash the listen-only firmware.', test:'T1' },
      { where:'home', t:'Set up the Pi', p:['pi'],
        h:'Raspberry Pi OS, SSH, phone hotspot Wi-Fi. <code>raspi-config</code>: serial hardware on, login console off; add <code>dtoverlay=disable-bt</code> and <code>dtoverlay=i2c6</code>. Do <b>not</b> enable “I2C” (bus 1 uses pin 5).' },
      { where:'home', t:'GPS: 4 wires first', p:['gps', 'pi'], w:['gpsv', 'gpsg', 'gpstx', 'gpsrx'],
        h:'Pi off. VCC → <b>pin 1</b>, GND → <b>pin 6</b>, GPS TX → <b>pin 10</b>, GPS RX → <b>pin 8</b>. Leave SDA and SCL unconnected, ends apart.', test:'T2' },
      { where:'home', t:'Compass: SDA and SCL', p:['gps', 'pi'], w:['cmpsda', 'cmpscl'],
        h:'Only after the pull-up check. SDA → <b>pin 15</b>, SCL → <b>pin 16</b> (plus the two 4.7 kΩ resistors to pin 1 if the check said so).', test:'T3' },
      { where:'home', t:'DHT11 cabin sensor', p:['dht', 'pi'], w:['dhtv', 'dhtd', 'dhtg'],
        h:'Pi off. Module pins: VCC → <b>pin 17</b> (3.3 V), DATA → <b>pin 7</b> (GPIO 4), GND → <b>pin 14</b>. <b>Never 5 V</b> (DATA would then carry 5 V into the Pi). No resistor needed: the pull-up is on the module. Add <code>dtoverlay=dht11,gpiopin=4</code> to <code>/boot/firmware/config.txt</code> and reboot.', test:'T4' },
      { where:'home', t:'Set the delay relay', p:['rl'],
        h:'Power it with 12 V on <b>6-30V</b> / <b>GND</b> (your board doesn’t start from its USB port): see the multimeter page, relay tab. Mode <b>P-4</b>, <b>OP = 090.</b> (dot after the last digit = 90 s), sleep mode on. Unplug.' },
      { where:'car', t:'Find the two fuse slots', p:['fb'],
        h:'Interior fuse box, driver side low on the dash; slot numbers are on the lid. <ul><li><b>#13</b> room lamp, 15 A (3rd row, 4th from left): always-on.</li><li><b>#5</b> USB, <b>empty</b> (2nd row, 2nd from left): ACC, first choice.</li><li><b>#2</b> accessory socket, 15 A (top row, middle): ACC backup.</li></ul>Leave alone: engine #3, #4, #9 · meter #15 · door locks #12 · #6, #10, #16, #18 · big green 30 A fuses · yellow holder · relays · the big bolt at the bottom (likely +12 V feed, never ground).', test:'T5' },
      { where:'car', t:'Check the fuse type', p:['fb'],
        h:'Key out. Pull the 15 A from <b>#13</b> (fuse puller in the box), measure its height with the blades: about <b>16 mm</b> = mini, about <b>9 mm</b> = low-profile mini. Put it back. Use the <b>“Mini”</b> add-a-fuse either way; it must push in fully and feel snug.' },
      { where:'car', t:'Ground point and ground wires', w:['gcv', 'grl', 'gop'],
        h:'Ring terminal under a bare-metal bolt behind the glovebox (factory ground point or dash cross-beam). Run short black 18 AWG leads from it to where the relay, opto and converter will sit.' },
      { where:'car', t:'Mount the relay, opto board and converter', p:['rl', 'op', 'cv'],
        h:'Behind the glovebox, on a non-metal surface or in a box, with a little airflow for the relay. Connect their grounds: relay <b>GND</b> and <b>GND_T</b>, opto <b>G</b>, converter <b>IN−</b>.' },
      { where:'car', t:'Add-a-fuse in slot #13 (always-on)', p:['fb'], w:['aon'],
        h:'Key out. Pull the car’s 15 A from #13 and put it in the add-a-fuse’s <b>lower</b> position. Leave the <b>upper</b> position empty for now (our 5 A goes in last). Push the add-a-fuse fully into #13, lead pointing out where the lid won’t pinch it.', test:'T6' },
      { where:'car', t:'Add-a-fuse in slot #5 (ACC)', p:['fb'], w:['accsig'],
        h:'Lower position <b>empty</b> (#5 has no car fuse); upper position empty for now. Push it in so its input blade sits in the contact that had 12 V in test T5. (If #5 wasn’t wired: use #2 like #13, with the car’s 15 A in the lower position.)', test:'T6' },
      { where:'car', t:'Run the 12 V wires to the relay', p:['fb', 'rl', 'op'], w:['aon', 'accsig'],
        h:'Join each add-a-fuse lead to its wire with a butt connector (its blue one is for 16–14 AWG: fold the 18 AWG end double before crimping), then tug test. Route both under the dash to the glovebox, zip-tied to existing harnesses, away from pedals, steering column and the yellow airbag connectors / looms. Wago 3-way splits: <b>#13 → relay DC 6–30 V (+) and COM</b>; <b>#5 → relay Trigger (+)</b> (opto comes later). Converter still disconnected.' },
      { where:'car', t:'Fuses in last', p:['fb'], w:['aon', 'accsig'],
        h:'Everything connected and insulated: push <b>our 5 A</b> into #13’s upper position and <b>our 2 A (or 3 A)</b> into #5’s upper position.' },
      { where:'car', t:'Test the relay on its own', p:['rl'],
        h:'Converter still disconnected. Turn the key on and off and watch the NO terminal.', test:'T7' },
      { where:'car', t:'Relay → converter', p:['rl', 'cv'], w:['sw12', 'gcv'],
        h:'Relay <b>NO</b> → converter <b>IN+</b>. (IN− is already on ground.) Nothing on the USB ports yet.', test:'T8' },
      { where:'car', t:'Opto input', p:['op'], w:['accsig', 'gop'],
        h:'ACC wire also to opto <b>IN1 (+)</b>, opto <b>G</b> to ground. If your board’s input side is <i>VCC + GND + IN1</i> instead: ACC → VCC, IN1 → ground. Its output side stays unconnected for now.', test:'T9' },
      { where:'car', t:'CAN reader on the body CAN wires', p:['bcan', 'sn', 'esp'], w:['harn', 'canh', 'canl', 'cgnd'],
        h:'Behind the dash at the instrument cluster / infotainment wiring, find the twisted pair: <b>yellow = CAN-H</b>, <b>violet = CAN-L</b> (test T10a first). Key out. Tap each with a <b>non-cutting T-tap</b> (Posi-Tap style), or strip a short window, solder the branch on and cover it with <b>heat-shrink</b>. <b>Never scotch-locks</b> (they cut strands). Branch <b>twisted</b> and <b>under 30 cm</b>: yellow → module <b>CANH</b>, violet → <b>CANL</b>. A thin black wire from a second ESP32 <b>GND</b> pin to chassis ground. ESP32 + module in a small plastic box, zip-tied there. The OBD port isn’t used.', test:'T10' },
      { where:'car', t:'Mount the Pi and the GPS', p:['pi', 'gps'],
        h:'Pi where the screen will go (or behind the glovebox for now), in its case. GPS flat on the dash top, arrow forward, cable tucked down to the Pi.' },
      { where:'car', t:'Mount the DHT11', p:['dht'], w:['dhtv', 'dhtd', 'dhtg'],
        h:'In a <b>shaded</b> cabin spot where air moves, <b>away from the Pi</b> (warm), the AC vents and direct sun, e.g. on the side of the centre console or under the dash edge, holes facing the cabin. Up to about 1 m of wire to the Pi pins is fine. Red LED visible is handy for checks.' },
      { where:'car', t:'ESP32 → Pi', p:['esp', 'pi'], w:['usbesp'],
        h:'Round USB data cable (~1.5 m) from the ESP32 to a Pi <b>USB 2</b> port, routed along the existing harness.' },
      { where:'car', t:'Opto output → Pi', p:['op', 'pi'], w:['opout', 'opgnd'],
        h:'Opto <b>OUT1</b> → Pi <b>pin 5</b>, opto output <b>GND</b> → Pi <b>pin 9</b>. Opto output <b>VCC: not connected</b>.' },
      { where:'car', t:'Power the Pi', p:['cv', 'pi'], w:['p5pi'],
        h:'Converter <b>USB 1</b> → Pi USB-C with the short, thick cable. Key on: the Pi boots.', test:'T11' },
      { where:'car', t:'Whole-system test, then tidy up', p:[],
        h:'Run the full test. Then zip-tie and tape every wire to existing harnesses, nothing near the pedals, steering column or airbags, and refit the panels.', test:'T10' },
    ],
    tests: [
      { id:'T1', where:'home', t:'CAN module (checks 1–2)', p:['sn'],
        h:'Meter on beep: <b>3.3V to TX beeps</b>. Meter on Ω: <b>CANH to CANL reads OL</b> (jumper off, “121” removed). Then ESP32 into the Pi: <code>capture.py --check</code> finds it (“no CAN frames” is expected at home).' },
      { id:'T2', where:'home', t:'GPS fix', p:['gps'], w:['gpsv', 'gpsg', 'gpstx', 'gpsrx'],
        h:'Pi by a window or outside. <code>cgps</code> (or <code>gpsmon</code>) shows a fix within 1–2 minutes; the PPS LED blinks once a second.' },
      { id:'T3', where:'home', t:'Compass pull-ups and address (check 13)', p:['gps'], w:['cmpsda', 'cmpscl'],
        h:'<b>Before</b> connecting SDA / SCL: Pi on, DC V, black on pin 6, red on SDA then SCL. <b>~3.3 V</b>: no resistors needed. <b>0 V</b>: add 4.7 kΩ from each to pin 1. After connecting: <code>i2cdetect -y 6</code> shows <b>0d</b> or <b>1e</b>.' },
      { id:'T4', where:'home', t:'DHT11 supply and reading (check 14)', p:['dht', 'pi'], w:['dhtv', 'dhtd', 'dhtg'],
        h:'Wired, Pi on: DC V, black on pin 14, red on the module’s <b>VCC</b>, then <b>DATA</b>: both <b>~3.3 V</b>. About 5 V on either: Pi off, VCC is on a 5 V pin, move it to pin 17. Then, rebooted with the overlay:<ul><li>The module’s <b>red LED is on</b>.</li><li><code>cat /sys/bus/iio/devices/iio:device0/in_temp_input</code> → e.g. <b>29000</b> = 29.0 °C.</li><li><code>cat /sys/bus/iio/devices/iio:device0/in_humidityrelative_input</code> → e.g. <b>65000</b> = 65 %.</li><li>Breathe on it: humidity rises within a few seconds.</li></ul>An occasional “Connection timed out” / I/O error is normal: read again after 2 s. Always an error, or no <code>iio:device0</code>: check the overlay line and the DATA wire (<code>ls /sys/bus/iio/devices/</code> shows the device number).' },
      { id:'T5', where:'car', t:'Fuse slots (check 8)', p:['fb'],
        h:'DC V, black on bare metal, red on the copper test points on top of the fuse.<ul><li><b>#13</b>: ~12 V key off <b>and</b> on → always-on ✓.</li><li><b>#5</b> (empty): probe <b>each</b> contact. Key off 0 V on both, key on <b>12 V on one</b> → ACC ✓ (note which contact). 0 V on both with the key on → not wired: use <b>#2</b> (0 V off, ~12 V on). 12 V with the key off → always-on, not ACC: ask before using it.</li></ul>' },
      { id:'T6', where:'car', t:'Add-a-fuse orientation (check 9)', p:['fb'], w:['aon', 'accsig'],
        h:'Put our fuse in temporarily to test, lead end insulated. <ul><li><b>#13</b>: lead ~12 V; pull the car’s 15 A out of the add-a-fuse: lead <b>still ~12 V</b> ✓. 0 V → turn the add-a-fuse around. Put the 15 A back.</li><li><b>#5</b>: key on → lead ~12 V; key off → 0 V ✓. 0 V with the key on → turn it around.</li></ul>Take our fuses out again until the “fuses in last” step.' },
      { id:'T7', where:'car', t:'Relay timing (check 10)', p:['rl'], w:['aon', 'accsig'],
        h:'DC V on the <b>NO</b> terminal. Key on: <b>~12 V</b>. Key off: stays ~12 V while the display counts down <b>90 s</b>, then <b>0 V</b>. Key back on during the countdown: the countdown stops, 12 V stays.' },
      { id:'T8', where:'car', t:'Converter output (check 11)', p:['cv'], w:['sw12'],
        h:'Key on. USB tester in <b>USB 1</b>: <b>5.1–5.3 V</b>. Over 5.35 V or under 4.9 V: don’t connect the Pi.' },
      { id:'T9', where:'car', t:'Opto isolation and switching (check 12a–b)', p:['op'], w:['accsig', 'gop'],
        h:'<b>a.</b> Before wiring, beep: input-side ground to output-side GND <b>must not beep</b>. <b>b.</b> Wired to ACC, output side free, beep on OUT1 ↔ output GND: <b>key on: LED on and beeps; key off: silent</b>.' },
      { id:'T10', where:'car', t:'Body CAN tap', p:['bcan', 'sn', 'esp'], w:['harn', 'canh', 'canl', 'cgnd'],
        h:'<b>a. Before tapping</b>, ignition on, DC V, black on chassis: <b>yellow ≈ 2.78 V</b>, <b>violet ≈ 2.21 V</b> (both about 2.5 V ± 0.5). Anything near 12 V or 0 V: wrong wire, stop. <b>b. After tapping</b>, key on again, same meter: the module’s <b>CANH</b> and <b>CANL</b> screws read the same as the yellow and violet wires (0 V or a wandering reading: the tap isn’t making contact). <b>c.</b> Key on, ESP32 on the Pi: <code>capture.py --check</code> shows CAN frames at 500 kbps. <b>d.</b> Tug each tap gently: nothing moves; no new warning lights on the dash.' },
      { id:'T11', where:'car', t:'Shutdown signal at the Pi (check 12c)', p:['pi', 'op'], w:['opout', 'opgnd'],
        h:'Pi on. DC V, black on pin 9, red on pin 5. Key on: <b>below 0.4 V</b>. Key off: <b>~3.3 V</b>. Above 3.4 V: disconnect at once.' },
      { id:'T12', where:'car', t:'Whole system', p:['pi', 'rl', 'esp', 'gps', 'dht'],
        h:'<ul><li>Key on: the Pi boots; <code>vcgencmd get_throttled</code> → <b>0x0</b>.</li><li>CAN frames arrive from the ESP32; GPS has a fix; <code>i2cdetect -y 6</code> sees the compass; the DHT11 gives a plausible cabin temperature and humidity.</li><li><b>Start the engine</b>: the Pi keeps running (the 10 s rule ignores the blip while cranking).</li><li>Key off: after ~10 s the Pi shuts down (green LED stops); the relay cuts power at 90 s.</li><li>Key off, wait for the Pi to halt, key back on <b>within the 90 s</b>: the Pi wakes and boots.</li><li>After a drive: <b>no new warning lights</b> on the dash.</li></ul>' },
    ],
  },
  2: {
    intro: 'Stage 1 is installed and its tests pass. This stage adds the screen.',
    safety: ['Pi off and the relay timed out (or converter USB 1 unplugged) before touching the ribbon.',
             'The DSI ribbon is fragile: no sharp folds, contacts the right way round.'],
    wiring: [
      { where:'home', t:'Check what the screen needs', p:['scr'],
        h:'From its manual: DSI ribbon and M2.5 standoffs included? Does it use <b>any GPIO pins</b>? Pins 1, 5, 6, 7, 8, 9, 10, 14, 15, 16 and 17 are taken. Tell me before wiring if it needs one of them.' },
      { where:'home', t:'Bolt the Pi to the screen', p:['scr', 'pi'],
        h:'Standoffs on the screen’s back, Pi on top, case or heatsink still able to breathe.' },
      { where:'home', t:'DSI ribbon', p:['scr', 'pi'], w:['dsi'],
        h:'Lift each connector’s latch, slide the ribbon in with the contacts facing the way the screen manual shows, press the latch down. Keep it short and flat.' },
      { where:'car', t:'Screen power', p:['cv', 'scr'], w:['p5scr'],
        h:'Converter <b>USB 2</b> → screen power (USB-C), with the second short, thick cable.', test:'T1' },
      { where:'car', t:'Mount the screen', p:['scr'],
        h:'On the passenger-side dash panel, not blocking the windscreen, vents or the airbag area. Route its cables behind the trim.', test:'T2' },
    ],
    tests: [
      { id:'T1', where:'car', t:'USB 2 output (check 11)', p:['cv'], w:['p5scr'],
        h:'Before plugging in the screen, key on, USB tester in <b>USB 2</b>: <b>5.1–5.3 V</b>.' },
      { id:'T2', where:'car', t:'Screen and power under load', p:['scr', 'pi', 'cv'], w:['p5scr', 'p5pi', 'dsi'],
        h:'<ul><li>Key on: the screen shows the boot, then the dashboard; touch responds.</li><li>Screen at full brightness: <code>vcgencmd get_throttled</code> → <b>0x0</b>.</li><li>Readable in daylight, not dazzling at night.</li><li>Key off: the screen goes dark after the Pi halts; power cuts at 90 s.</li></ul>' },
    ],
  },
  3: {
    intro: 'Stages 1 and 2 are installed and their tests pass. This stage adds the dashcam.',
    safety: ['Curtain airbags run along the roof edges and A-pillars: tuck the rear camera cable behind the headliner edge <b>without crossing in front of them</b>, and never across an airbag seam.',
             'Keep the rear cable clear of the tailgate hinge and seals, so it can’t be pinched.'],
    wiring: [
      { where:'home', t:'Prepare the SSD', p:['ssd'],
        h:'Format it <b>ext4</b>; set up the recorder for 1–3 minute <code>.ts</code> clips and an <code>fsck</code> at boot.' },
      { where:'car', t:'SSD → Pi', p:['ssd', 'pi'], w:['usbssd'],
        h:'Pi <b>USB 3</b> (the blue port).' },
      { where:'car', t:'Powered hub', p:['hub', 'cv', 'pi'], w:['p5hub', 'usbhub'],
        h:'Converter <b>USB 3</b> → hub 5 V in; Pi <b>USB 2</b> → hub USB in.', test:'T1' },
      { where:'car', t:'Front and cabin cameras', p:['c1', 'c3', 'hub'], w:['cam1', 'cam3'],
        h:'Front camera behind the mirror, outside the driver’s view; cabin camera where it sees the seats. Both to the hub.' },
      { where:'car', t:'Rear camera', p:['c2', 'hub'], w:['cam2'],
        h:'Through the 5 m active USB extension, routed along the headliner edge and down the rear trim (see safety). To the hub.', test:'T2' },
    ],
    tests: [
      { id:'T1', where:'car', t:'USB 3 output (check 11)', p:['cv'], w:['p5hub'],
        h:'Before plugging in the hub, key on, USB tester in <b>USB 3</b>: <b>5.1–5.3 V</b>.' },
      { id:'T2', where:'car', t:'Recording and shutdown', p:['pi', 'ssd', 'hub', 'c1', 'c2', 'c3'], w:['usbssd', 'usbhub', 'cam1', 'cam2', 'cam3'],
        h:'<ul><li><code>lsusb</code> shows the 3 cameras and the SSD; all three record.</li><li>All recording: <code>vcgencmd get_throttled</code> → <b>0x0</b> (the converter is near its 6 A).</li><li>Key off: the current clip closes, the SSD unmounts, the Pi halts within the 90 s. The last clip plays.</li><li>Open and close the tailgate a few times: the rear cable isn’t pinched or pulled.</li></ul>' },
    ],
  },
};

// ---------- panel ----------
let GTAB = 'wiring', GPIN = null;
const gKey = (stage, tab, i) => `guide.s${stage}.${tab}.${i}`;
const gDone = (stage, tab, i) => { try { return localStorage.getItem(gKey(stage, tab, i)) === '1'; } catch (e) { return false; } };

function renderGuide(stage) {
  const G = GUIDE[stage], box = document.getElementById('guide');
  const list = GTAB === 'wiring' ? G.wiring : G.tests;
  const done = list.filter((_, i) => gDone(stage, GTAB, i)).length;
  GPIN = null; window.__reapplyHL = null;
  box.innerHTML = `
    <div class="gtabs">
      <button data-t="wiring" class="${GTAB === 'wiring' ? 'on' : ''}">Wiring steps</button>
      <button data-t="tests" class="${GTAB === 'tests' ? 'on' : ''}">Testing steps</button>
    </div>
    <div class="gbody">
      <p class="gintro">${G.intro} <span class="gprog">${done} / ${list.length} done</span></p>
      ${GTAB === 'wiring' ? `<div class="gsafe"><b>Safety</b><ul>${G.safety.map(x => `<li>${x}</li>`).join('')}</ul></div>` : ''}
      <ol class="gsteps">${list.map((st, i) => `
        <li class="gstep${gDone(stage, GTAB, i) ? ' done' : ''}" data-i="${i}">
          <label class="gchk" title="Mark done"><input type="checkbox" ${gDone(stage, GTAB, i) ? 'checked' : ''}></label>
          <div class="gmain">
            <div class="gt"><span class="gn">${st.id || i + 1}</span><span>${st.t}</span>
              <span class="gwhere ${st.where}">${st.where === 'home' ? 'at home' : 'in the car'}</span></div>
            <div class="gh">${st.h}</div>
            ${st.test ? `<div class="gtest">Then test <b>${st.test}</b> (Testing steps) before the next step.</div>` : ''}
          </div>
        </li>`).join('')}
      </ol>
      <p class="ghint">Hover or tap a step to light up its wires and parts in the diagram; tap again to clear. Ticks are saved in this browser.</p>
      <button class="greset">Clear ticks for this list</button>
    </div>`;
  const svg = document.getElementById('dia');
  const light = i => hlDiagram(svg, i == null ? [] : list[i].w || [], i == null ? [] : list[i].p || []);
  box.querySelectorAll('.gtabs button').forEach(b => b.onclick = () => { GTAB = b.dataset.t; renderGuide(stage); light(null); });
  box.querySelectorAll('.gstep').forEach(li => {
    const i = +li.dataset.i;
    li.addEventListener('mouseenter', () => { if (GPIN == null) light(i); });
    li.addEventListener('mouseleave', () => { if (GPIN == null) light(null); });
    li.querySelector('.gmain').addEventListener('click', () => {
      GPIN = GPIN === i ? null : i;
      box.querySelectorAll('.gstep').forEach(x => x.classList.toggle('pinned', +x.dataset.i === GPIN));
      light(GPIN);
      window.__reapplyHL = GPIN == null ? null : () => light(GPIN);
    });
    li.querySelector('input').addEventListener('change', e => {
      try { localStorage.setItem(gKey(stage, GTAB, i), e.target.checked ? '1' : '0'); } catch (err) {}
      li.classList.toggle('done', e.target.checked);
      box.querySelector('.gprog').textContent = `${list.filter((_, k) => gDone(stage, GTAB, k)).length} / ${list.length} done`;
    });
  });
  box.querySelector('.greset').onclick = () => {
    list.forEach((_, i) => { try { localStorage.removeItem(gKey(stage, GTAB, i)); } catch (e) {} });
    renderGuide(stage);
  };
}

(function guideCSS() {
  const c = document.createElement('style');
  c.textContent = `
  .work { display:grid; grid-template-columns:minmax(0, 1fr) 440px; gap:16px; align-items:start; }
  .guide { position:sticky; top:10px; max-height:calc(100vh - 20px); overflow:auto; background:#fff; border:1px solid #ced4da; border-radius:10px; }
  .gtabs { position:sticky; top:0; display:flex; gap:6px; padding:10px 12px; background:inherit; border-bottom:1px solid #e9ecef; z-index:1; }
  .gtabs button { flex:1; background:#f1f3f5; color:#111; border:2px solid #ced4da; border-radius:8px; padding:7px 10px; font:inherit; font-weight:700; cursor:pointer; }
  .gtabs button.on { background:#1f6feb; border-color:#1f6feb; color:#fff; }
  .gbody { padding:10px 14px 14px; }
  .gintro { margin:0 0 10px; font-size:13.5px; color:#444; }
  .gprog { display:inline-block; margin-left:4px; font-weight:800; color:#2a9d48; }
  .gsafe { background:#fff1f0; border:1px solid #f1aeb5; border-radius:8px; padding:8px 12px; font-size:13px; margin-bottom:10px; }
  .gsafe ul { margin:4px 0 0; padding-left:18px; } .gsafe li { margin:2px 0; }
  .gsteps { list-style:none; margin:0; padding:0; }
  .gstep { display:flex; gap:8px; padding:9px 8px; border:1px solid #e9ecef; border-radius:8px; margin-bottom:7px; font-size:13.5px; }
  .gstep:hover { border-color:#1f6feb; }
  .gstep.pinned { border-color:#1f6feb; box-shadow:0 0 0 2px #1f6feb inset; }
  .gstep.done { opacity:.55; } .gstep.done .gt { text-decoration:line-through; }
  .gchk input { width:18px; height:18px; margin:2px 0 0; cursor:pointer; }
  .gmain { flex:1; cursor:pointer; }
  .gt { display:flex; align-items:flex-start; gap:6px; font-weight:800; margin-bottom:3px; }
  .gn { flex:none; display:inline-block; min-width:22px; padding:0 5px; border-radius:11px; background:#1f6feb; color:#fff; text-align:center; font-size:12px; line-height:20px; }
  .gwhere { flex:none; margin-left:auto; white-space:nowrap; font-size:11px; font-weight:700; border-radius:4px; padding:1px 6px; }
  .gwhere.home { background:#e7f5ff; color:#1864ab; } .gwhere.car { background:#fff4e6; color:#a64d00; }
  .gh ul { margin:4px 0 0; padding-left:18px; } .gh li { margin:2px 0; }
  .gh code { overflow-wrap:anywhere; }
  .gtest { margin-top:5px; font-size:12.5px; color:#2a9d48; font-weight:600; }
  .ghint { font-size:12px; color:#777; margin:10px 0 8px; }
  .greset { background:none; border:1px solid #ced4da; border-radius:6px; padding:4px 10px; font:inherit; font-size:12.5px; cursor:pointer; color:#555; }
  @media (max-width: 1280px) { .work { grid-template-columns:1fr; } .guide { position:static; max-height:none; } }
  html[data-theme=dark] .guide { background:#161b22; border-color:#30363d; }
  html[data-theme=dark] .gtabs { border-color:#30363d; }
  html[data-theme=dark] .gtabs button { background:#21262d; color:#e6edf3; border-color:#30363d; }
  html[data-theme=dark] .gtabs button.on { background:#1f6feb; border-color:#1f6feb; color:#fff; }
  html[data-theme=dark] .gintro { color:#9da7b3; }
  html[data-theme=dark] .gsafe { background:#2a1517; border-color:#7d2a33; }
  html[data-theme=dark] .gstep { border-color:#30363d; }
  html[data-theme=dark] .gstep:hover, html[data-theme=dark] .gstep.pinned { border-color:#58a6ff; }
  html[data-theme=dark] .gwhere.home { background:#13263a; color:#79c0ff; } html[data-theme=dark] .gwhere.car { background:#2d2214; color:#f0b35a; }
  html[data-theme=dark] .gtest, html[data-theme=dark] .gprog { color:#56d364; }
  html[data-theme=dark] .ghint { color:#8b949e; }
  html[data-theme=dark] .greset { border-color:#30363d; color:#9da7b3; }`;
  document.head.appendChild(c);
})();
