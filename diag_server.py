# diag_server.py v2 - Hosyond ESP32-S3 N16R8 diagnostics dashboard
# Board: Hosyond ESP32-S3 DevKit (Amazon B0F5QCK6X5)
# Module: ESP32-S3-WROOM-1-N16R8 (16MB flash, 8MB octal PSRAM)
# Endpoints: / (dashboard), /api (JSON), /psram, /scan, /reboot
import socket, time, gc, json
import network, machine
import esp as esp_mod
try:
    import esp32
except ImportError:
    esp32 = None

BOOT_T = time.time()
AP_SSID = 'ESP32S3-Diagnostics'

def load_cfg():
    try:
        with open('wifi.json') as f:
            return json.load(f)
    except OSError:
        return None

wlan = network.WLAN(network.STA_IF)

def setup_network():
    cfg = load_cfg()
    if cfg and cfg.get('ssid'):
        wlan.active(True)
        wlan.connect(cfg['ssid'], cfg.get('password', ''))
        t0 = time.time()
        while wlan.status() != network.STAT_GOT_IP and time.time() - t0 < 12:
            time.sleep(0.25)
        if wlan.status() == network.STAT_GOT_IP:
            return 'sta'
        print('STA connect failed, falling back to AP mode')
    ap = network.WLAN(network.AP_IF)
    ap.active(True)
    ap.config(essid=AP_SSID)
    try:
        ap.ifconfig(('192.168.4.1', '255.255.255.0', '192.168.4.1', '192.168.4.1'))
    except OSError:
        pass
    return 'ap'

MODE = setup_network()

def ip_str():
    try:
        if MODE == 'sta':
            return wlan.ifconfig()[0]
        return network.WLAN(network.AP_IF).ifconfig()[0]
    except OSError:
        return '?'

def reset_name():
    c = machine.reset_cause()
    for name, const in [('power-on', machine.PWRON_RESET),
                        ('hardware (RESET button)', machine.HARD_RESET),
                        ('software (code)', machine.SOFT_RESET),
                        ('deep-sleep wake', machine.DEEPSLEEP_RESET),
                        ('watchdog timeout', machine.WDT_RESET),
                        ('pin wake', machine.PIN_WAKE)]:
        if c == const:
            return name
    return 'code %d' % c

def heap_regions():
    # esp32.idf_heap_info(HEAP_DATA) -> [(total, free, max_free, min_free), ...]
    if not esp32:
        return {}
    try:
        regs = sorted(esp32.idf_heap_info(esp32.HEAP_DATA), reverse=True)
    except (ValueError, OverflowError):
        return {}
    d = {}
    if regs and regs[0][0] >= 4 * 1024 * 1024:
        d['psram_total'], d['psram_free'] = regs[0][0], regs[0][1]
    if len(regs) > 1:
        d['int_total'], d['int_free'] = regs[1][0], regs[1][1]
    return d

def collect():
    import os
    u = os.uname()
    d = {
        'uptime_s': round(time.time() - BOOT_T, 1),
        'temp_c': None,
        'freq_mhz': machine.freq() // 1000000,
        'fw': u.version,
        'machine': u.machine,
        'reset': reset_name(),
        'heap_free': gc.mem_free(),
        'flash_bytes': esp_mod.flash_size(),
        'boot_pressed': bool(1 - machine.Pin(0, machine.Pin.IN,
                                             machine.Pin.PULL_UP).value()),
        'net_mode': MODE,
        'ip': ip_str(),
    }
    try:
        d['mac'] = ':'.join('%02x' % b for b in wlan.config('mac'))
    except OSError:
        pass
    try:
        d['uid'] = ':'.join('%02x' % b for b in machine.unique_id())
    except (AttributeError, OSError):
        pass
    if esp32:
        try:
            d['temp_c'] = esp32.mcu_temperature()
        except (ValueError, OverflowError):
            pass
    d.update(heap_regions())
    if MODE == 'sta':
        try:
            d['rssi'] = wlan.status('rssi')
        except (ValueError, OSError):
            pass
        try:
            d['ssid'] = wlan.config('ssid')
            if isinstance(d['ssid'], bytes):
                d['ssid'] = d['ssid'].decode()
        except OSError:
            pass
    return d

def psram_test(mb=1):
    n = mb * 1024 * 1024
    try:
        buf = bytearray(n)
        for i in range(0, n, 65536):
            buf[i] = 0xA5
        ok = all(buf[i] == 0xA5 for i in range(0, n, 65536))
        del buf
        gc.collect()
        return {'psram_test_mb': mb, 'ok': ok, 'heap_free_after': gc.mem_free()}
    except MemoryError:
        return {'psram_test_mb': mb, 'ok': False, 'error': 'MemoryError'}

def scan():
    try:
        if not wlan.active():
            wlan.active(True)   # STA iface needed for scanning even in AP mode
        nets = wlan.scan()
    except OSError as e:
        return {'error': 'scan failed: %s' % e}
    out = []
    for n in nets:
        ssid = n[0].decode('utf-8', 'ignore') if n[0] else '<hidden>'
        rssi = ch = None
        for v in n[2:]:
            if isinstance(v, int):
                if v <= 0 and v > -100 and rssi is None:
                    rssi = v
                elif 1 <= v <= 14 and ch is None:
                    ch = v
        out.append({'ssid': ssid, 'rssi': rssi, 'ch': ch})
    out.sort(key=lambda x: -(x['rssi'] or -999))
    return {'networks': out[:12]}

HTML = '''<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hosyond ESP32-S3 N16R8 - Diagnostics</title>
<style>
:root{--bg:#0d1117;--card:#161b22;--bd:#30363d;--tx:#e6edf3;--mut:#8b949e;
--acc:#58a6ff;--grn:#3fb950;--amb:#d29922;--red:#f85149;--pur:#bc8cff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);padding:28px 20px;
font:14px/1.55 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.wrap{max-width:960px;margin:0 auto}
header{display:flex;gap:18px;align-items:center;margin-bottom:6px}
.chipart{width:64px;height:64px;border-radius:10px;background:#1c2128;
border:1px solid var(--bd);position:relative;flex:none;
display:flex;align-items:center;justify-content:center;
font-size:9px;color:var(--mut);text-align:center;line-height:1.3}
.chipart::before{content:"";position:absolute;top:6px;left:6px;width:7px;
height:7px;border-radius:50%;background:var(--acc)}
h1{margin:0;font-size:21px}
.tag{color:var(--acc);border:1px solid var(--acc);border-radius:20px;
padding:1px 10px;font-size:12px;vertical-align:middle}
.sub{color:var(--mut);margin:2px 0 0;font-size:12.5px}
.specs{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0 22px}
.spec{background:var(--card);border:1px solid var(--bd);border-radius:20px;
padding:3px 12px;font-size:12px;color:var(--mut)}
.spec b{color:var(--tx);font-weight:600}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));
gap:14px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:10px;
padding:14px 16px}
.card h2{margin:0 0 8px;font-size:11px;text-transform:uppercase;
letter-spacing:.12em;color:var(--mut)}
.big{font-size:26px;font-weight:700}
.row{display:flex;justify-content:space-between;padding:2px 0;
font-size:12.5px}
.row .k{color:var(--mut)}
.bar{height:8px;background:#21262d;border-radius:4px;overflow:hidden;
margin:6px 0 2px}
.bar i{display:block;height:100%;background:var(--acc);border-radius:4px;
transition:width .6s}
.bar.ps i{background:var(--pur)}
.small{font-size:11.5px;color:var(--mut)}
.pill{display:inline-block;border-radius:20px;padding:2px 12px;font-size:12px;
border:1px solid var(--bd)}
.pill.on{color:#0d1117;background:var(--grn);border-color:var(--grn)}
.pill.off{color:var(--mut)}
.temp.hot{color:var(--red)}.temp.warm{color:var(--amb)}.temp.cool{color:var(--grn)}
canvas{display:block;margin-top:8px}
a{color:var(--acc);text-decoration:none}
footer{margin-top:22px;color:var(--mut);font-size:12px;
border-top:1px solid var(--bd);padding-top:12px}
#scanbox{margin-top:10px}
.sig{letter-spacing:2px;color:var(--grn)}
</style></head><body><div class="wrap">
<header>
<div class="chipart">ESP32<br>-S3<br>QFN56</div>
<div>
<h1>Hosyond ESP32-S3 <span class="tag">N16R8</span></h1>
<p class="sub">ESP32-S3-WROOM-1-N16R8 &middot; dual USB-C dev board &middot;
live diagnostics over MicroPython</p>
</div>
</header>
<div class="specs">
<span class="spec">Xtensa LX7 &times;2 @ <b id="s-freq">&mdash;</b> MHz</span>
<span class="spec">SRAM <b>512 KB</b></span>
<span class="spec">Flash <b id="s-flash">&mdash;</b></span>
<span class="spec">PSRAM <b id="s-psram">8 MB octal</b></span>
<span class="spec">Wi-Fi <b>2.4 GHz</b></span>
<span class="spec">BT <b>5.0 LE</b> <span class="small">(n/a in MicroPython)</span></span>
<span class="spec">USB-C <b>&times;2</b> (USB + COM/CH343)</span>
</div>
<div class="grid">
<div class="card"><h2>Uptime</h2><div class="big" id="c-uptime">&mdash;</div>
<div class="small">since last reset</div></div>
<div class="card"><h2>MCU temperature</h2>
<div class="big temp" id="c-temp">&mdash;</div>
<div class="small">internal sensor (esp32.mcu_temperature)</div>
<canvas id="spark" width="240" height="34"></canvas></div>
<div class="card"><h2>Memory</h2>
<div class="row"><span class="k">internal heap free</span><span id="c-int">&mdash;</span></div>
<div class="bar"><i id="b-int" style="width:0%"></i></div>
<div class="row"><span class="k">PSRAM heap free</span><span id="c-ps">&mdash;</span></div>
<div class="bar ps"><i id="b-ps" style="width:0%"></i></div>
<div class="small">Python GC heap: <span id="c-gc">&mdash;</span></div></div>
<div class="card"><h2>Network</h2>
<div class="row"><span class="k">mode</span><span class="pill off" id="c-mode">&mdash;</span></div>
<div class="row"><span class="k">IP</span><span id="c-ip">&mdash;</span></div>
<div class="row"><span class="k">signal</span><span class="sig" id="c-rssi">&mdash;</span></div>
<div class="small" id="c-ssid"></div></div>
<div class="card"><h2>Silicon</h2>
<div class="row"><span class="k">last reset</span><span id="c-reset">&mdash;</span></div>
<div class="row"><span class="k">unique ID</span><span id="c-uid">&mdash;</span></div>
<div class="row"><span class="k">Wi-Fi MAC</span><span id="c-mac">&mdash;</span></div>
<div class="row"><span class="k">firmware</span><span id="c-fw">&mdash;</span></div></div>
<div class="card"><h2>Inputs &amp; tests</h2>
<div class="row"><span class="k">BOOT button (GPIO0)</span>
<span class="pill off" id="c-boot">&mdash;</span></div>
<div class="row"><span class="k">PSRAM 1 MB test</span><span id="c-pt">&mdash;</span></div>
<div class="row"><a href="#" onclick="doScan();return false">Wi-Fi scan &raquo;</a>
<a href="/reboot" onclick="return confirm('Reboot the board?')">reboot &raquo;</a></div>
<div id="scanbox" class="small"></div></div>
</div>
<footer>MicroPython <span id="f-fw">&mdash;</span> on ESP32-S3-WROOM-1-N16R8
&middot; board: Hosyond 3-pack ESP32-S3 N16R8 (ASIN B0F5QCK6X5)
&middot; <a href="/api">JSON API</a>
&middot; not affiliated with Hosyond or Espressif</footer>
</div>
<script>
var $=function(id){return document.getElementById(id)};
var hist=[];
function fmtU(s){s=Math.round(s);var d=Math.floor(s/86400);s%=86400;
var h=Math.floor(s/3600);s%=3600;var m=Math.floor(s/60);s%=60;
return (d?d+'d ':'')+h+'h '+m+'m '+s+'s'}
function fmtB(b){if(b==null)return String(b);if(b>=1048576)return (b/1048576).toFixed(2)+' MB';
if(b>=1024)return (b/1024).toFixed(1)+' KB';return b+' B'}
function sigBars(r){if(r==null)return '';var n=r>-55?4:r>-65?3:r>-75?2:r>-85?1:0;
return '\u2588\u2588\u2588\u2588'.slice(0,n)+'\u2591\u2591\u2591\u2591'.slice(0,4-n)+' '+r+' dBm'}
function drawSpark(){var c=$('spark'),x=c.getContext('2d');
x.clearRect(0,0,c.width,c.height);if(hist.length<2)return;
var mn=Math.min.apply(null,hist),mx=Math.max.apply(null,hist);
if(mx-mn<4){var mid=(mx+mn)/2;mn=mid-2;mx=mid+2}
x.strokeStyle='#58a6ff';x.lineWidth=1.5;x.beginPath();
for(var i=0;i<hist.length;i++){var px=i/(hist.length-1)*c.width;
var py=c.height-3-(hist[i]-mn)/(mx-mn)*(c.height-6);
i?x.lineTo(px,py):x.moveTo(px,py)}x.stroke();
x.fillStyle='#8b949e';x.font='9px monospace';
x.fillText(mx.toFixed(0)+'\u00b0',2,10);x.fillText(mn.toFixed(0)+'\u00b0',2,c.height-2)}
function update(d){
$('s-freq').textContent=d.freq_mhz;$('s-flash').textContent=fmtB(d.flash_bytes);
$('c-uptime').textContent=fmtU(d.uptime_s);
var t=$('c-temp');
if(d.temp_c!=null){t.textContent=d.temp_c+'\u00b0C';
t.className='big temp '+(d.temp_c>65?'hot':d.temp_c>45?'warm':'cool');
hist.push(d.temp_c);if(hist.length>80)hist.shift();drawSpark()}
else t.textContent='n/a';
$('c-int').textContent=fmtB(d.int_free)+' / '+fmtB(d.int_total);
$('b-int').style.width=d.int_total?(100*d.int_free/d.int_total)+'%':'0%';
$('c-ps').textContent=fmtB(d.psram_free)+' / '+fmtB(d.psram_total);
$('b-ps').style.width=d.psram_total?(100*d.psram_free/d.psram_total)+'%':'0%';
$('s-psram').textContent=(d.psram_total/1048576).toFixed(0)+' MB octal';
$('c-gc').textContent=fmtB(d.heap_free);
$('c-mode').textContent=d.net_mode.toUpperCase();
$('c-ip').textContent=d.ip;
$('c-rssi').textContent=d.rssi!=null?sigBars(d.rssi):(d.net_mode=='ap'?'AP mode':'\u2014');
$('c-ssid').textContent=d.ssid?'connected to '+d.ssid:'';
$('c-reset').textContent=d.reset;
$('c-uid').textContent=d.uid||'\u2014';
$('c-mac').textContent=d.mac||'\u2014';
$('c-fw').textContent=d.fw;
var b=$('c-boot');b.textContent=d.boot_pressed?'PRESSED!':'released';
b.className='pill '+(d.boot_pressed?'on':'off');
$('f-fw').textContent=d.fw}
function tick(){fetch('/api').then(function(r){return r.json()})
.then(update).catch(function(){})}
setInterval(tick,3000);tick();
function doScan(){$('scanbox').innerHTML='scanning\u2026';
fetch('/scan').then(function(r){return r.json()}).then(function(d){
if(d.error){$('scanbox').textContent=d.error;return}
var h='<table style="width:100%">';
d.networks.forEach(function(n){h+='<tr><td>'+(n.ssid||'\u2014')+
'</td><td>ch'+n.ch+'</td><td>'+(n.rssi!=null?n.rssi+' dBm':'')+'</td></tr>'});
$('scanbox').innerHTML=h+'</table>'}).catch(function(){
$('scanbox').textContent='scan failed'})}
</script>
</body></html>
'''

def serve():
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('0.0.0.0', 80))
    s.listen(3)
    print('diag server v2 up: mode=%s ip=%s' % (MODE, ip_str()))
    while True:
        conn, addr = s.accept()
        try:
            req = conn.recv(1024).decode('utf-8', 'ignore')
            path = req.split(' ')[1] if ' ' in req else '/'
            if path.startswith('/api'):
                body, ctype = json.dumps(collect()), 'application/json'
            elif path == '/psram':
                body, ctype = json.dumps(psram_test()), 'application/json'
            elif path == '/scan':
                body, ctype = json.dumps(scan()), 'application/json'
            elif path == '/reboot':
                conn.sendall(b'HTTP/1.0 200 OK\r\nContent-Type: text/plain'
                             b'\r\n\r\nrebooting...')
                conn.close()
                time.sleep(1)
                machine.reset()
            else:
                body, ctype = HTML, 'text/html'
            conn.sendall(('HTTP/1.0 200 OK\r\nContent-Type: %s\r\n'
                          'Content-Length: %d\r\nConnection: close\r\n\r\n%s'
                          % (ctype, len(body.encode()), body)).encode())
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

if __name__ == '__main__':
    try:
        serve()
    except KeyboardInterrupt:
        print('server stopped; mode was', MODE, 'ip', ip_str())