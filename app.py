#!/usr/bin/env python3
"""LAX TEKNOLOGI INDONESIA DIGITAL SIGNAGE 1.2"""

from flask import Flask, render_template, request, jsonify, send_from_directory, session, redirect, url_for
from flask_socketio import SocketIO, emit, join_room
import os, json, uuid, hashlib, platform, subprocess, datetime, re
from pathlib import Path
import sqlite3

app = Flask(__name__)
app.secret_key = os.urandom(24).hex()
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# Track socket sid -> client_id agar bisa set offline saat disconnect
_sid_to_client = {}

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
DATA_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)

def get_db():
    db = sqlite3.connect(str(DATA_DIR / "signage.db"))
    db.row_factory = sqlite3.Row
    return db

def init_db():
    db = get_db()
    db.executescript("""
    CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS content (
        id TEXT PRIMARY KEY, type TEXT, title TEXT, data TEXT,
        duration INTEGER DEFAULT 10, active INTEGER DEFAULT 1,
        created TEXT, sort_order INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS schedules (
        id TEXT PRIMARY KEY,
        name TEXT,
        days TEXT DEFAULT '1111111',
        time_start TEXT DEFAULT '00:00',
        time_end TEXT DEFAULT '23:59',
        client_ids TEXT DEFAULT '',
        all_clients INTEGER DEFAULT 1,
        active INTEGER DEFAULT 1,
        created TEXT,
        sort_order INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS schedule_content (
        id TEXT PRIMARY KEY,
        schedule_id TEXT,
        content_id TEXT,
        sort_order INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS clients (
        id TEXT PRIMARY KEY, name TEXT, ip TEXT, last_seen TEXT,
        status TEXT DEFAULT 'offline', volume INTEGER DEFAULT 70,
        screen_width INTEGER DEFAULT 0, screen_height INTEGER DEFAULT 0,
        category TEXT DEFAULT 'default', template TEXT DEFAULT 'ticker-bottom'
    );
    CREATE TABLE IF NOT EXISTS license (
        id INTEGER PRIMARY KEY, register_code TEXT, machine_id TEXT,
        registered_at TEXT, expires_at TEXT, is_valid INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS emergency (
        id INTEGER PRIMARY KEY, signal INTEGER, label TEXT,
        color TEXT, message TEXT, active INTEGER DEFAULT 0
    );
    """)
    for col, dflt in [
        ("screen_width","INTEGER DEFAULT 0"),("screen_height","INTEGER DEFAULT 0"),
        ("category","TEXT DEFAULT 'default'"),("template","TEXT DEFAULT 'ticker-bottom'")
    ]:
        try: db.execute(f"ALTER TABLE clients ADD COLUMN {col} {dflt}")
        except: pass

    defaults = {
        'admin_password': hashlib.sha256(b'admin123').hexdigest(),
        'weather_city':'Jakarta','weather_country':'ID',
        'stock_symbols':'BBCA,TLKM,ASII,BMRI',
        'rss_url':'https://www.antaranews.com/rss/terkini.xml',
        'rss_speed':'60','custom_rss':'https://www.antaranews.com/rss/terkini.xml',
        'ticker_speed':'80','emergency_api_url':'','twitter_widget':'','facebook_page':'',
        'install_date': datetime.datetime.now().isoformat(),
        'clock_color':'#00d4ff','clock_format':'HH:mm','bg_opacity':'0.4','ticker_source':'rss_url','running_text':'','ticker_show_rss_url':'1','ticker_show_custom_rss':'0','ticker_show_running':'0','end_bar_logo':'',
    }
    for k,v in defaults.items():
        db.execute("INSERT OR IGNORE INTO settings (key,value) VALUES (?,?)",(k,v))
    for row in [(1,'Warning Kebakaran','#FF0000','BAHAYA! KEBAKARAN TERDETEKSI!',0),
                (2,'Warning Gempa','#FF6600','PERINGATAN GEMPA BUMI!',0),
                (3,'Warning Banjir','#0066FF','PERINGATAN BANJIR!',0),
                (4,'Siaga','#FFAA00','STATUS SIAGA',0),
                (5,'Normal','#00CC44','SISTEM NORMAL',1)]:
        adadb = db.execute("SELECT 1 FROM emergency WHERE signal=?", (row[0],)).fetchone()
        if not adadb:
            db.execute("INSERT OR IGNORE INTO emergency (signal,label,color,message,active) VALUES (?,?,?,?,?)",row)
    db.commit(); db.close()

init_db()

def get_machine_id():
    try:
        if platform.system()=='Windows':
            r=subprocess.run(['wmic','csproduct','get','UUID'],capture_output=True,text=True)
            uid=r.stdout.strip().split('\n')[-1].strip()
        else:
            uid=subprocess.run(['cat','/etc/machine-id'],capture_output=True,text=True).stdout.strip()
            if not uid: uid=str(uuid.getnode())
    except: uid=str(uuid.getnode())
    return hashlib.md5(uid.encode()).hexdigest().upper()

def generate_register_code(mid):
    h=hashlib.sha256(f"LAX-DS-{mid}-V12".encode()).hexdigest().upper()
    return f"LAX-{h[:4]}-{h[4:8]}-{h[8:12]}-{h[12:16]}"

def check_license():
    db=get_db()
    lic=db.execute("SELECT * FROM license ORDER BY id DESC LIMIT 1").fetchone()
    db.close()

    # Sudah di-license → PERMANENT, tidak ada batas waktu
    if lic and lic['is_valid']:
        return True, "✓ Terlisensi Penuh (Permanent)"

    # Belum license → cek masa trial 30 hari sejak install
    install_date_str=get_setting('install_date','')
    if not install_date_str:
        # Set install date sekarang jika belum ada
        install_date_str=datetime.datetime.now().isoformat()
        set_setting('install_date', install_date_str)

    try:
        install_date=datetime.datetime.fromisoformat(install_date_str)
    except:
        install_date=datetime.datetime.now()
        set_setting('install_date', install_date.isoformat())

    trial_end=install_date + datetime.timedelta(days=30)
    now=datetime.datetime.now()

    if now > trial_end:
        return False, "Trial habis — Hubungi lax.co.id untuk lisensi"

    sisa=(trial_end - now).days
    return True, f"Trial {sisa} hari tersisa (dari 30 hari)"

def get_setting(key,default=''):
    db=get_db(); row=db.execute("SELECT value FROM settings WHERE key=?",(key,)).fetchone(); db.close()
    return row['value'] if row else default

def set_setting(key,value):
    db=get_db(); db.execute("INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)",(key,value)); db.commit(); db.close()

def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args,**kwargs):
        if not session.get('admin'):
            return redirect(url_for('admin_login'))
        # Re-check license on every admin request
        valid, status = check_license()
        if not valid:
            session.clear()
            return redirect(url_for('admin_login'))
        return f(*args,**kwargs)
    return decorated

# ─── Routes ──────────────────────────────────────────────────────────────────
@app.route('/')
def index(): return render_template('client.html')

@app.route('/login',methods=['GET','POST'])
@app.route('/admin/login',methods=['GET','POST'])
def admin_login():
    # Cek lisensi — jika tidak valid, tampilkan halaman registrasi
    valid, status = check_license()
    if not valid:
        mid = get_machine_id()
        reg_code = generate_register_code(mid)
        # Handle aktivasi dari halaman registrasi
        act_msg = None
        if request.method == 'POST' and request.form.get('action') == 'activate':
            code = request.form.get('activation_code','').strip()
            if code == reg_code:
                now = datetime.datetime.now()
                db = get_db()
                db.execute("DELETE FROM license")
                db.execute("INSERT INTO license (register_code,machine_id,registered_at,expires_at,is_valid) VALUES (?,?,?,?,1)",
                    (code, mid, now.isoformat(), ''))
                db.commit(); db.close()
                session['admin'] = True
                return redirect(url_for('admin_dashboard'))
            else:
                act_msg = 'Kode aktivasi tidak valid. Hubungi lax.co.id'
        return render_template('register_wall.html',
            machine_id=mid, reg_code=reg_code,
            license_status=status, act_msg=act_msg)
    # Lisensi valid — login normal
    error=None
    if request.method=='POST':
        pw=request.form.get('password','')
        if hashlib.sha256(pw.encode()).hexdigest()==get_setting('admin_password',hashlib.sha256(b'admin123').hexdigest()):
            session['admin']=True; return redirect(url_for('admin_dashboard'))
        error='Password salah!'
    return render_template('login.html',error=error)

@app.route('/admin/logout')
def admin_logout(): session.clear(); return redirect(url_for('admin_login'))

@app.route('/admin')
@app.route('/admin/')
@admin_required
def admin_dashboard():
    valid,status=check_license(); mid=get_machine_id()
    db=get_db()
    clients=db.execute("SELECT * FROM clients ORDER BY last_seen DESC").fetchall()
    contents=db.execute("SELECT * FROM content ORDER BY sort_order,created DESC").fetchall()
    schedules=db.execute("SELECT * FROM schedules ORDER BY sort_order,created DESC").fetchall()
    db.close()
    return render_template('admin.html',
        license_valid=valid,license_status=status,
        machine_id=mid,reg_code=generate_register_code(mid),
        clients=clients,contents=contents,schedules=schedules,
        settings={
            'weather_city':get_setting('weather_city','Jakarta'),
            'weather_country':get_setting('weather_country','ID'),
            'rss_url':get_setting('rss_url'),
            'rss_speed':get_setting('rss_speed','60'),
            'ticker_speed':get_setting('ticker_speed','80'),
            'custom_rss':get_setting('custom_rss'),
            'twitter_widget':get_setting('twitter_widget'),
            'facebook_page':get_setting('facebook_page'),
            'stock_symbols':get_setting('stock_symbols'),
            'emergency_api_url':get_setting('emergency_api_url'),
            'clock_color':get_setting('clock_color','#00d4ff'),
            'clock_format':get_setting('clock_format','HH:mm'),
            'ticker_source':get_setting('ticker_source','rss_url'),
            'running_text':get_setting('running_text',''),
            'ticker_show_rss_url':get_setting('ticker_show_rss_url','1'),
            'ticker_show_custom_rss':get_setting('ticker_show_custom_rss','0'),
            'ticker_show_running':get_setting('ticker_show_running','0'),
        })

# ─── RSS Proxy — server-side fetch to parse media:description ────────────────
@app.route('/api/weather_proxy')
def api_weather_proxy():
    import urllib.request, json as _json
    city = request.args.get('city','Jakarta').strip() or 'Jakarta'
    country = request.args.get('country','ID').strip() or 'ID'
    try:
        url = f'https://wttr.in/{urllib.parse.quote(city)}?format=j1'
        req = urllib.request.Request(url, headers={'User-Agent':'LAXSignage/1.2'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            d = _json.loads(resp.read())
        cur = d['current_condition'][0]
        desc_raw = (cur['weatherDesc'][0]['value'] or '').lower()
        icon = ('⛈️' if 'thunder' in desc_raw else
                '🌧️' if ('rain' in desc_raw or 'drizzle' in desc_raw) else
                '⛅' if ('cloud' in desc_raw or 'overcast' in desc_raw) else
                '🌡️' if int(cur.get('temp_C',25)) > 34 else '☀️')
        return jsonify({'success':True,
            'temp': cur['temp_C']+'°C',
            'desc': (cur['weatherDesc'][0]['value'] or '')[:18],
            'icon': icon,
            'city': city,
            'country': country})
    except Exception as e:
        return jsonify({'success':False,'error':str(e),'temp':'--°C','desc':'--','icon':'🌤️','city':city,'country':country})

@app.route('/api/rss_proxy', methods=['GET'])
def api_rss_proxy():
    import urllib.request, urllib.parse
    import xml.etree.ElementTree as ET
    url = request.args.get('url','')
    if not url:
        return jsonify({'success':False,'items':[]})
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent':'Mozilla/5.0 (compatible; LAXSignage/1.2)',
            'Accept':'application/rss+xml,application/xml,text/xml,*/*'
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode('utf-8','replace')
        # Parse XML
        # Remove namespaces for easier parsing but keep media namespace
        raw_ns = raw.replace('xmlns:media=','xmlns:media_=')  # keep media tags accessible
        root = ET.fromstring(raw.encode('utf-8'))
        # Define namespaces
        ns = {
            'media': 'http://search.yahoo.com/mrss/',
            'content': 'http://purl.org/rss/1.0/modules/content/',
            'dc': 'http://purl.org/dc/elements/1.1/'
        }
        items = []
        channel = root.find('channel')
        if channel is None:
            channel = root
        for item in channel.findall('item')[:30]:
            title = ''
            description = ''
            # Title
            t = item.find('title')
            if t is not None and t.text:
                title = t.text.strip()
            # media:description (Antara News uses this)
            md = item.find('media:description', ns)
            if md is not None and md.text:
                description = md.text.strip()
            # Fallback to regular description
            if not description:
                d = item.find('description')
                if d is not None and d.text:
                    import re
                    description = re.sub('<[^>]+>', '', d.text).strip()
            # Fallback to content:encoded
            if not description:
                ce = item.find('content:encoded', ns)
                if ce is not None and ce.text:
                    import re
                    description = re.sub('<[^>]+>', '', ce.text).strip()[:300]
            if title or description:
                items.append({'title': title, 'description': description})
        return jsonify({'success':True,'items':items,'count':len(items)})
    except Exception as e:
        return jsonify({'success':False,'items':[],'error':str(e)})

# ─── YouTube duration fetch (no API key, uses oembed) ────────────────────────
@app.route('/api/yt_duration', methods=['POST'])
@admin_required
def api_yt_duration():
    try:
        import urllib.request
        url = request.json.get('url','')
        # Extract video ID
        m = re.search(r'(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/)|youtu\.be/)([a-zA-Z0-9_-]{11})', url)
        if not m:
            return jsonify({'success':False,'message':'URL YouTube tidak valid'})
        vid_id = m.group(1)
        # Use oEmbed to get title; for duration use noembed.com
        oembed_url = f"https://noembed.com/embed?url=https://www.youtube.com/watch?v={vid_id}"
        req = urllib.request.Request(oembed_url, headers={'User-Agent':'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode())
        title = data.get('title','YouTube Video')
        # noembed doesn't give duration, try youtube page scrape for duration
        duration = 0
        try:
            page_url = f"https://www.youtube.com/watch?v={vid_id}"
            req2 = urllib.request.Request(page_url, headers={'User-Agent':'Mozilla/5.0'})
            with urllib.request.urlopen(req2, timeout=8) as resp2:
                html = resp2.read().decode('utf-8','ignore')
            # Try to find lengthSeconds in page
            dm = re.search(r'"lengthSeconds":"(\d+)"', html)
            if dm: duration = int(dm.group(1))
        except: pass
        return jsonify({'success':True,'title':title,'duration':duration,'video_id':vid_id})
    except Exception as e:
        return jsonify({'success':False,'message':str(e)})

# ─── Content API ─────────────────────────────────────────────────────────────
@app.route('/api/content',methods=['GET'])
def api_get_content():
    db=get_db()
    rows=db.execute("SELECT * FROM content WHERE active=1 ORDER BY sort_order,created DESC").fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/content_all',methods=['GET'])
@admin_required
def api_get_content_all():
    db=get_db()
    rows=db.execute("SELECT * FROM content ORDER BY sort_order,created DESC").fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/content',methods=['POST'])
@admin_required
def api_add_content():
    data=request.json; cid=str(uuid.uuid4())
    db=get_db()
    db.execute("INSERT INTO content (id,type,title,data,duration,active,created,sort_order) VALUES (?,?,?,?,?,1,?,?)",
        (cid,data['type'],data['title'],json.dumps(data['data']),
         data.get('duration',10),datetime.datetime.now().isoformat(),data.get('sort_order',0)))
    db.commit()
    row=db.execute("SELECT * FROM content WHERE id=?",(cid,)).fetchone(); db.close()
    row_dict=dict(row)
    socketio.emit('content_added',row_dict,room='admin_room')
    socketio.emit('content_update',{},room='clients')
    return jsonify({'success':True,'id':cid,'item':row_dict})

@app.route('/api/content/<cid>',methods=['PUT'])
@admin_required
def api_update_content(cid):
    data=request.json; db=get_db()
    db.execute("UPDATE content SET title=?,data=?,duration=?,active=?,sort_order=? WHERE id=?",
        (data['title'],json.dumps(data.get('data',{})),data.get('duration',10),
         data.get('active',1),data.get('sort_order',0),cid))
    db.commit(); db.close()
    socketio.emit('content_update',{},room='clients')
    return jsonify({'success':True})

@app.route('/api/content/<cid>',methods=['DELETE'])
@admin_required
def api_delete_content(cid):
    db=get_db(); db.execute("DELETE FROM content WHERE id=?",(cid,)); db.commit(); db.close()
    socketio.emit('content_deleted',{'id':cid},room='admin_room')
    socketio.emit('content_update',{},room='clients')
    return jsonify({'success':True})

@app.route('/api/content/<cid>/toggle',methods=['POST'])
@admin_required
def api_toggle_content(cid):
    db=get_db()
    db.execute("UPDATE content SET active=CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?",(cid,))
    db.commit(); row=db.execute("SELECT active FROM content WHERE id=?",(cid,)).fetchone(); db.close()
    socketio.emit('content_update',{},room='clients')
    return jsonify({'success':True,'active':row['active'] if row else 0})

@app.route('/api/content/<cid>/duration',methods=['POST'])
@admin_required
def api_set_duration(cid):
    dur=int(request.json.get('duration',10))
    db=get_db(); db.execute("UPDATE content SET duration=? WHERE id=?",(dur,cid)); db.commit(); db.close()
    socketio.emit('content_update',{},room='clients')
    return jsonify({'success':True})

# ─── Schedule API ─────────────────────────────────────────────────────────────
@app.route('/api/schedules',methods=['GET'])
def api_get_schedules():
    client_id=request.args.get('client_id','')
    db=get_db()
    scheds=db.execute("SELECT * FROM schedules WHERE active=1 ORDER BY sort_order,created").fetchall()
    result=[]
    for s in scheds:
        sd=dict(s)
        if client_id and not sd['all_clients']:
            ids=[x.strip() for x in (sd['client_ids']or'').split(',') if x.strip()]
            if ids and client_id not in ids: continue
        items=db.execute("""SELECT c.* FROM content c
            JOIN schedule_content sc ON c.id=sc.content_id
            WHERE sc.schedule_id=? AND c.active=1 ORDER BY sc.sort_order""",(s['id'],)).fetchall()
        sd['items']=[dict(i) for i in items]
        result.append(sd)
    db.close()
    return jsonify(result)

@app.route('/api/schedules',methods=['POST'])
@admin_required
def api_add_schedule():
    data=request.json; sid=str(uuid.uuid4())
    db=get_db()
    db.execute("INSERT INTO schedules (id,name,days,time_start,time_end,client_ids,all_clients,active,created,sort_order) VALUES (?,?,?,?,?,?,?,1,?,?)",
        (sid,data['name'],data.get('days','1111111'),data.get('time_start','00:00'),data.get('time_end','23:59'),
         data.get('client_ids',''),1 if data.get('all_clients',True) else 0,
         datetime.datetime.now().isoformat(),data.get('sort_order',0)))
    for i,cid in enumerate(data.get('content_ids',[])):
        db.execute("INSERT INTO schedule_content (id,schedule_id,content_id,sort_order) VALUES (?,?,?,?)",
            (str(uuid.uuid4()),sid,cid,i))
    db.commit()
    row=db.execute("SELECT * FROM schedules WHERE id=?",(sid,)).fetchone(); db.close()
    socketio.emit('schedule_update',{},room='clients')
    return jsonify({'success':True,'id':sid,'item':dict(row)})

@app.route('/api/schedules/<sid>',methods=['PUT'])
@admin_required
def api_update_schedule(sid):
    data=request.json; db=get_db()
    db.execute("UPDATE schedules SET name=?,days=?,time_start=?,time_end=?,client_ids=?,all_clients=?,sort_order=? WHERE id=?",
        (data['name'],data.get('days','1111111'),data.get('time_start','00:00'),data.get('time_end','23:59'),
         data.get('client_ids',''),1 if data.get('all_clients',True) else 0,
         data.get('sort_order',0),sid))
    db.execute("DELETE FROM schedule_content WHERE schedule_id=?",(sid,))
    for i,cid in enumerate(data.get('content_ids',[])):
        db.execute("INSERT INTO schedule_content (id,schedule_id,content_id,sort_order) VALUES (?,?,?,?)",
            (str(uuid.uuid4()),sid,cid,i))
    db.commit(); db.close()
    socketio.emit('schedule_update',{},room='clients')
    return jsonify({'success':True})

@app.route('/api/schedules/<sid>',methods=['DELETE'])
@admin_required
def api_delete_schedule(sid):
    db=get_db()
    db.execute("DELETE FROM schedules WHERE id=?",(sid,))
    db.execute("DELETE FROM schedule_content WHERE schedule_id=?",(sid,))
    db.commit(); db.close()
    socketio.emit('schedule_update',{},room='clients')
    return jsonify({'success':True})

@app.route('/api/schedules/<sid>/toggle',methods=['POST'])
@admin_required
def api_toggle_schedule(sid):
    db=get_db()
    db.execute("UPDATE schedules SET active=CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?",(sid,))
    db.commit(); row=db.execute("SELECT active FROM schedules WHERE id=?",(sid,)).fetchone(); db.close()
    socketio.emit('schedule_update',{},room='clients')
    return jsonify({'success':True,'active':row['active'] if row else 0})

# ─── Other APIs ───────────────────────────────────────────────────────────────
@app.route('/api/register',methods=['POST'])
@admin_required
def api_register():
    code=request.json.get('code','').strip(); mid=get_machine_id()
    if code==generate_register_code(mid):
        now=datetime.datetime.now()
        db=get_db(); db.execute("DELETE FROM license")
        # is_valid=1, expires_at='' → PERMANENT LICENSE (no expiry)
        db.execute("INSERT INTO license (register_code,machine_id,registered_at,expires_at,is_valid) VALUES (?,?,?,?,1)",
            (code, mid, now.isoformat(), ''))
        db.commit(); db.close()
        return jsonify({'success':True,'message':'✓ Registrasi berhasil! Lisensi aktif permanen.'})
    return jsonify({'success':False,'message':'Kode registrasi tidak valid!'})

@app.route('/api/settings_get')
@admin_required
def api_get_settings():
    keys = request.args.get('keys','').split(',')
    result = {k.strip(): get_setting(k.strip(),'') for k in keys if k.strip()}
    return jsonify(result)

@app.route('/api/settings',methods=['POST'])
@admin_required
def api_save_settings():
    for k,v in request.json.items(): set_setting(k,str(v))
    socketio.emit('settings_update',request.json,room='clients')
    return jsonify({'success':True})

@app.route('/api/clients')
@admin_required
def api_clients():
    db=get_db(); rows=db.execute("SELECT * FROM clients ORDER BY last_seen DESC").fetchall(); db.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/clients/<cid>',methods=['PUT'])
@admin_required
def api_update_client(cid):
    data=request.json; db=get_db()
    db.execute("UPDATE clients SET name=?,category=? WHERE id=?",(data.get('name'),data.get('category','default'),cid))
    db.commit(); db.close(); return jsonify({'success':True})

@app.route('/api/clients/<cid>/template',methods=['POST'])
@admin_required
def api_set_client_template(cid):
    tmpl=request.json.get('template','ticker-bottom'); db=get_db()
    db.execute("UPDATE clients SET template=? WHERE id=?",(tmpl,cid)); db.commit(); db.close()
    socketio.emit('set_template',{'template':tmpl},room=f'client_{cid}')
    return jsonify({'success':True})

@app.route('/api/reload',methods=['POST'])
@admin_required
def api_reload():
    cid=request.json.get('client_id',None)
    if cid: socketio.emit('reload',{},room=f'client_{cid}')
    else: socketio.emit('reload',{},room='clients')
    return jsonify({'success':True})

@app.route('/api/emergency',methods=['GET'])
def api_get_emergency():
    db=get_db(); rows=db.execute("SELECT * FROM emergency ORDER BY signal").fetchall(); db.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/emergency/trigger',methods=['POST'])
def api_trigger_emergency():
    signal=int(request.json.get('signal',5)); db=get_db()
    row=db.execute("SELECT * FROM emergency WHERE signal=?",(signal,)).fetchone(); db.close()
    if row: socketio.emit('emergency',dict(row),room='clients'); return jsonify({'success':True,'emergency':dict(row)})
    return jsonify({'success':False})

@app.route('/api/client/volume',methods=['POST'])
@admin_required
def api_set_volume():
    data=request.json; cid=data.get('client_id'); vol=data.get('volume',70)
    db=get_db(); db.execute("UPDATE clients SET volume=? WHERE id=?",(vol,cid)); db.commit(); db.close()
    socketio.emit('set_volume',{'volume':vol},room=f'client_{cid}')
    return jsonify({'success':True})

@app.route('/api/license_status')
def api_license_status():
    valid,status=check_license(); return jsonify({'valid':valid,'status':status})

@app.route('/upload',methods=['POST'])
@admin_required
def upload_file():
    f=request.files.get('file')
    if not f: return jsonify({'success':False})
    fname=f"{uuid.uuid4().hex}_{f.filename}"; f.save(str(UPLOAD_DIR/fname))
    return jsonify({'success':True,'url':f'/static/uploads/{fname}','name':f.filename})

@app.route('/static/uploads/<path:filename>')
def uploaded_file(filename): return send_from_directory(str(UPLOAD_DIR),filename)

# ─── WebSocket ────────────────────────────────────────────────────────────────
@socketio.on('connect')
def on_connect(): pass

@socketio.on('client_register')
def on_client_register(data):
    cid=data.get('id',str(uuid.uuid4())); name=data.get('name','Client')
    ip=request.remote_addr; sw=data.get('screen_width',0); sh=data.get('screen_height',0)
    _sid_to_client[request.sid] = cid  # simpan mapping sid -> client_id
    join_room('clients'); join_room(f'client_{cid}')
    db=get_db()
    existing=db.execute("SELECT template,volume FROM clients WHERE id=?",(cid,)).fetchone()
    tmpl=existing['template'] if existing else 'ticker-bottom'
    vol=existing['volume'] if existing else 70
    db.execute("""INSERT INTO clients (id,name,ip,last_seen,status,volume,screen_width,screen_height,category,template)
        VALUES (?,?,?,?,'online',?,?,?,'default',?)
        ON CONFLICT(id) DO UPDATE SET name=excluded.name,ip=excluded.ip,last_seen=excluded.last_seen,
        status='online',screen_width=excluded.screen_width,screen_height=excluded.screen_height""",
        (cid,name,ip,datetime.datetime.now().isoformat(),vol,sw,sh,tmpl))
    db.commit()
    row=db.execute("SELECT * FROM clients WHERE id=?",(cid,)).fetchone(); db.close()
    socketio.emit('client_connected',dict(row) if row else {},room='admin_room')
    emit('registered',{'id':cid,'template':tmpl,'volume':vol,
        'clock_color':get_setting('clock_color','#00d4ff'),
        'clock_format':get_setting('clock_format','HH:mm'),
        'bg_image':get_setting('bg_image',''),
        'bg_gradient':get_setting('bg_gradient',''),
        'bg_opacity':get_setting('bg_opacity','0.4'),
        'rss_url':get_setting('rss_url',''),
        'custom_rss':get_setting('custom_rss',''),
        'running_text':get_setting('running_text',''),
        'ticker_speed':get_setting('ticker_speed','80'),
        'ticker_show_rss_url':get_setting('ticker_show_rss_url','1'),
        'ticker_show_custom_rss':get_setting('ticker_show_custom_rss','0'),
        'ticker_show_running':get_setting('ticker_show_running','0'),
        'stock_symbols':get_setting('stock_symbols','BBCA,TLKM,ASII,BMRI'),
        'weather_city':get_setting('weather_city','Jakarta'),
        'weather_country':get_setting('weather_country','ID'),
        'end_bar_logo':get_setting('end_bar_logo','')})

@socketio.on('client_heartbeat')
def on_heartbeat(data):
    cid=data.get('id')
    if cid:
        db=get_db(); db.execute("UPDATE clients SET last_seen=?,status='online' WHERE id=?",(datetime.datetime.now().isoformat(),cid)); db.commit(); db.close()
        socketio.emit('client_heartbeat_ack',{'id':cid},room='admin_room')

@socketio.on('admin_connect')
def on_admin_connect(): join_room('admin_room')

@socketio.on('disconnect')
def on_disconnect():
    cid = _sid_to_client.pop(request.sid, None)
    if cid:
        db = get_db()
        db.execute("UPDATE clients SET status='offline' WHERE id=?", (cid,))
        db.commit()
        row = db.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone()
        db.close()
        socketio.emit('client_disconnected', dict(row) if row else {'id': cid}, room='admin_room')

if __name__=='__main__':
    print("="*60); print("  LAX TEKNOLOGI INDONESIA DIGITAL SIGNAGE 1.2")
    mid=get_machine_id(); print(f"  Machine ID   : {mid}")
    print(f"  Kode Register: {generate_register_code(mid)}")
    valid,status=check_license(); print(f"  Lisensi      : {status}")
    print(f"  Server       : http://0.0.0.0:5000"); print("="*60)
    socketio.run(app,host='0.0.0.0',port=5000,debug=False)
