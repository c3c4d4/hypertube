"""Hypertube mandatory implementation: secure UI, legal-source library, comments and OAuth2 API."""
import os, secrets, sqlite3, time
from pathlib import Path
import requests
from dotenv import load_dotenv
from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

ROOT=Path(__file__).parent; DB=ROOT/'instance'/'hypertube.sqlite3'; load_dotenv(ROOT/'.env')
app=Flask(__name__); app.config['SECRET_KEY']=os.getenv('SECRET_KEY','development-change-me')
DB.parent.mkdir(exist_ok=True)
SCHEMA='''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,username TEXT UNIQUE NOT NULL,last_name TEXT NOT NULL,first_name TEXT NOT NULL,password_hash TEXT,picture_url TEXT,language TEXT DEFAULT 'en');
CREATE TABLE IF NOT EXISTS movies(id INTEGER PRIMARY KEY,source TEXT,external_id TEXT,name TEXT,year INTEGER,rating REAL,cover_url TEXT,summary TEXT,magnet TEXT,UNIQUE(source,external_id));
CREATE TABLE IF NOT EXISTS watched(user_id INTEGER,movie_id INTEGER,PRIMARY KEY(user_id,movie_id));
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY,user_id INTEGER,movie_id INTEGER,content TEXT,created_at REAL);
CREATE TABLE IF NOT EXISTS oauth_tokens(token TEXT PRIMARY KEY,user_id INTEGER,expires_at REAL);'''
def db():
    if 'db' not in g: g.db=sqlite3.connect(DB); g.db.row_factory=sqlite3.Row; g.db.executescript(SCHEMA)
    return g.db
@app.teardown_appcontext
def close(_):
    c=g.pop('db',None)
    if c: c.close()
def user():
    if hasattr(g,'user'): return g.user
    uid=session.get('user_id'); h=request.headers.get('Authorization','')
    if h.startswith('Bearer '):
        x=db().execute('SELECT user_id FROM oauth_tokens WHERE token=? AND expires_at>?',(h[7:],time.time())).fetchone(); uid=x[0] if x else None
    g.user=db().execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone() if uid else None; return g.user
def auth(fn):
    def wrapped(*a,**kw):
        if not user(): return (jsonify(error='authentication required'),401) if request.path.startswith('/api/') or request.path.startswith(('/users','/movies','/comments')) else redirect(url_for('login',next=request.path))
        return fn(*a,**kw)
    wrapped.__name__=fn.__name__; return wrapped
def ujson(u,owner=False):
    d={k:u[k] for k in ('id','username','first_name','last_name','picture_url')}
    if owner: d['email']=u['email']
    return d
def mjson(m,seen=False): return {k:m[k] for k in ('id','name','year','rating','cover_url','summary')}|{'watched':seen}
def archive(q,page):
    try:
        p={'q':f'title:({q}) AND mediatype:movies' if q else 'mediatype:movies','fl[]':'identifier,title,year,description','rows':24,'page':page,'output':'json'}
        docs=requests.get('https://archive.org/advancedsearch.php',params=p,timeout=8).json()['response']['docs']
    except requests.RequestException: docs=[]
    return [('archive',x.get('identifier'),x.get('title') or x.get('identifier'),x.get('year'),x.get('description') or '',f"https://archive.org/services/img/{x.get('identifier')}") for x in docs]
def legit(q,page):
    try:
        import xml.etree.ElementTree as ET
        r=ET.fromstring(requests.get('https://legittorrents.info/index.php?page=torrents&search='+requests.utils.quote(q),timeout=8).text)
        return [('legit',i.findtext('guid') or i.findtext('link'),i.findtext('title') or 'Untitled',None,i.findtext('description') or '',None) for i in r.findall('.//item')[(page-1)*24:page*24]]
    except Exception: return []
def save_movies(items):
    for source,eid,name,year,summary,cover in items: db().execute('INSERT INTO movies(source,external_id,name,year,summary,cover_url) VALUES(?,?,?,?,?,?) ON CONFLICT(source,external_id) DO UPDATE SET name=excluded.name,summary=excluded.summary,cover_url=excluded.cover_url',(source,eid,name,year,summary,cover))
    db().commit()
@app.get('/')
def home(): return render_template('index.html',user=user())
@app.route('/register',methods=['GET','POST'])
def register():
    error=None
    if request.method=='POST':
        d=request.form
        if not all(d.get(k,'').strip() for k in ('email','username','first_name','last_name')) or len(d.get('password',''))<8: error='All fields are required; password must be at least 8 characters.'
        else:
            try:
                c=db().execute('INSERT INTO users(email,username,last_name,first_name,password_hash) VALUES(?,?,?,?,?)',(d['email'].strip().lower(),d['username'].strip(),d['last_name'].strip(),d['first_name'].strip(),generate_password_hash(d['password']))); db().commit(); session['user_id']=c.lastrowid; return redirect('/library')
            except sqlite3.IntegrityError: error='Email or username is already registered.'
    return render_template('auth.html',mode='register',error=error)
@app.route('/login',methods=['GET','POST'])
def login():
    error=None
    if request.method=='POST':
        x=db().execute('SELECT * FROM users WHERE username=?',(request.form.get('username',''),)).fetchone()
        if x and check_password_hash(x['password_hash'],request.form.get('password','')): session['user_id']=x['id']; return redirect(request.args.get('next','/library'))
        error='Invalid username or password.'
    return render_template('auth.html',mode='login',error=error)
@app.get('/logout')
def logout(): session.clear(); return redirect('/')
@app.get('/library')
@auth
def library(): return render_template('library.html',user=user())
@app.get('/api/library')
@auth
def api_library():
    q=request.args.get('q','').strip(); page=max(1,int(request.args.get('page',1))); save_movies(archive(q,page)+legit(q,page)); rows=db().execute('SELECT * FROM movies WHERE name LIKE ? ORDER BY name COLLATE NOCASE LIMIT 48',(f'%{q}%',)).fetchall(); seen={x[0] for x in db().execute('SELECT movie_id FROM watched WHERE user_id=?',(user()['id'],))}; return jsonify(items=[mjson(x,x['id'] in seen) for x in rows],page=page)
@app.get('/movies/<int:mid>')
@auth
def movie(mid):
    m=db().execute('SELECT * FROM movies WHERE id=?',(mid,)).fetchone(); abort(404) if not m else None; cs=db().execute('SELECT c.*,u.username FROM comments c JOIN users u ON u.id=c.user_id WHERE movie_id=? ORDER BY created_at DESC',(mid,)).fetchall()
    if request.accept_mimetypes.best == 'application/json': return jsonify(movie=mjson(m),comments=[dict(x) for x in cs])
    return render_template('movie.html',movie=m,comments=cs,user=user())
@app.post('/movies/<int:mid>/comments')
@auth
def add_comment(mid):
    text=request.form.get('content','').strip()
    if not text or len(text)>1000: abort(400)
    db().execute('INSERT INTO comments(user_id,movie_id,content,created_at) VALUES(?,?,?,?)',(user()['id'],mid,text,time.time())); db().commit(); return redirect(url_for('movie',mid=mid))
@app.post('/movies/<int:mid>/watched')
@auth
def mark_watched(mid): db().execute('INSERT OR IGNORE INTO watched VALUES(?,?)',(user()['id'],mid)); db().commit(); return jsonify(ok=True)
@app.post('/oauth/token')
def token():
    d=request.form or request.get_json(silent=True) or {}; cid=os.getenv('OAUTH_CLIENT_ID','hypertube-client'); sec=os.getenv('OAUTH_CLIENT_SECRET','change-me-too')
    if d.get('client_id')!=cid or d.get('client_secret')!=sec: return jsonify(error='invalid_client'),401
    x=db().execute('SELECT * FROM users WHERE id=?',(d.get('user_id'),)).fetchone()
    if not x: return jsonify(error='user_id is required'),400
    t=secrets.token_urlsafe(32); db().execute('INSERT INTO oauth_tokens VALUES(?,?,?)',(t,x['id'],time.time()+3600)); db().commit(); return jsonify(access_token=t,token_type='Bearer',expires_in=3600)
@app.get('/users')
@auth
def users(): return jsonify(users=[ujson(x) for x in db().execute('SELECT * FROM users ORDER BY username')])
@app.get('/users/<int:uid>')
@auth
def profile(uid):
    x=db().execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone(); abort(404) if not x else None; return jsonify(user=ujson(x,user()['id']==uid))
@app.patch('/users/<int:uid>')
@auth
def update_profile(uid):
    if user()['id']!=uid: return jsonify(error='forbidden'),403
    d=request.get_json(silent=True) or {}; allowed={k:d[k] for k in ('email','username','first_name','last_name','picture_url','language') if isinstance(d.get(k),str)}
    if isinstance(d.get('password'),str) and len(d['password'])>=8: allowed['password_hash']=generate_password_hash(d['password'])
    if not allowed: return jsonify(error='no valid fields'),400
    db().execute('UPDATE users SET '+','.join(k+'=?' for k in allowed)+' WHERE id=?',(*allowed.values(),uid)); db().commit(); return profile(uid)
@app.get('/movies')
@auth
def movies(): return jsonify(movies=[mjson(x) for x in db().execute('SELECT * FROM movies ORDER BY name')])
@app.get('/movies/<int:mid>/comments')
@auth
def movie_comments(mid): return jsonify(comments=[dict(x) for x in db().execute('SELECT c.id,c.content,c.created_at,u.username FROM comments c JOIN users u ON u.id=c.user_id WHERE movie_id=?',(mid,))])
@app.get('/comments')
@auth
def latest_comments(): return jsonify(comments=[dict(x) for x in db().execute('SELECT c.id,c.content,c.created_at,u.username FROM comments c JOIN users u ON u.id=c.user_id ORDER BY created_at DESC LIMIT 50')])
@app.get('/comments/<int:cid>')
@auth
def get_comment(cid):
    x=db().execute('SELECT c.id,c.content,c.created_at,u.username FROM comments c JOIN users u ON u.id=c.user_id WHERE c.id=?',(cid,)).fetchone(); abort(404) if not x else None; return jsonify(comment=dict(x))
@app.route('/comments/<int:cid>',methods=['PATCH','DELETE'])
@auth
def mutate_comment(cid):
    x=db().execute('SELECT * FROM comments WHERE id=?',(cid,)).fetchone(); abort(404) if not x else None
    if x['user_id']!=user()['id']: return jsonify(error='forbidden'),403
    if request.method=='DELETE': db().execute('DELETE FROM comments WHERE id=?',(cid,))
    else:
        text=(request.get_json(silent=True) or {}).get('comment','').strip()
        if not text or len(text)>1000: return jsonify(error='invalid comment'),400
        db().execute('UPDATE comments SET content=? WHERE id=?',(text,cid))
    db().commit(); return ('',204) if request.method=='DELETE' else jsonify(ok=True)
@app.post('/comments')
@auth
def api_add_comment():
    d=request.get_json(silent=True) or {}; text=str(d.get('comment','')).strip(); mid=d.get('movie_id')
    if not text or len(text)>1000 or not isinstance(mid,int): return jsonify(error='comment and movie_id are required'),400
    db().execute('INSERT INTO comments(user_id,movie_id,content,created_at) VALUES(?,?,?,?)',(user()['id'],mid,text,time.time())); db().commit(); return jsonify(ok=True),201
@app.errorhandler(404)
def missing(_): return jsonify(error='not found'),404
if __name__=='__main__': app.run(debug=False)
