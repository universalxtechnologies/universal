import sqlite3, time, threading, os
from flask import Flask, request, jsonify
from flask_cors import CORS
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN", "9251037779:AAF5xd0hwzE03b2svaXVlcI8Dd68kn06sLE")
ADMIN_ID = 7690182229 # <--
BOT_USERNAME = "universalxtechnologies_bot"
WEBAPP_URL = os.environ.get("WEBAPP_URL", "https://your-app-on-render.com")

app = Flask(__name__)
CORS(app)

def db():
    con = sqlite3.connect("universal.db")
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = db()
    con.execute("""CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY, name TEXT, balance REAL DEFAULT 0,
        mined REAL DEFAULT 0, referral_bal REAL DEFAULT 0, task_bal REAL DEFAULT 0,
        infinite INTEGER DEFAULT 0, wallet TEXT DEFAULT '', last_mine INTEGER DEFAULT 0, referrer INTEGER DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, link TEXT, reward REAL DEFAULT 1.5)""")
    con.execute("""CREATE TABLE IF NOT EXISTS user_tasks(user_id INTEGER, task_id INTEGER, done INTEGER DEFAULT 1, PRIMARY KEY(user_id, task_id))""")
    con.execute("""CREATE TABLE IF NOT EXISTS promos(code TEXT PRIMARY KEY, reward TEXT, max_uses INTEGER DEFAULT 999999, used_count INTEGER DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS promo_used(user_id INTEGER, code TEXT, PRIMARY KEY(user_id, code))""")
    con.execute("""CREATE TABLE IF NOT EXISTS referrals(inviter INTEGER, invited INTEGER, PRIMARY KEY(inviter, invited))""")
    # Default tasks
    if con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]==0:
        con.execute("INSERT INTO tasks(title,link) VALUES(?,?,?)", ("Join Telegram Channel","https://t.me/universal_chanel_12",1.5))
        con.execute("INSERT INTO tasks(title,link) VALUES(?,?,?)", ("Follow Universal X","https://x.com/cyberunive81100",1.5))
        con.execute("INSERT INTO tasks(title,link) VALUES(?,?,?)", ("Join Telegram Group Help","https://t.me/universalhelpme_bot",1.5))
    # Default promos - YOUR FINAL PROMOS
    con.execute("INSERT OR IGNORE INTO promos VALUES('UNIVERSAL','10',999,0)")
    con.execute("INSERT OR IGNORE INTO promos VALUES('SUKOF','INF',999999,0)")
    con.commit(); con.close()

def get_user(uid, name="User"):
    con=db(); u=con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        con.execute("INSERT INTO users(id,name) VALUES(?,?)", (uid,name)); con.commit()
        u=con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    con.close(); return dict(u)

# ---------- API FOR MINI APP ----------
@app.route("/api/me")
def me():
    uid=int(request.args.get("user_id")); name=request.args.get("name","User")
    u=get_user(uid,name)
    con=db()
    friends=con.execute("SELECT u.id,u.name FROM referrals r JOIN users u ON u.id=r.invited WHERE r.inviter=?", (uid,)).fetchall()
    tasks=con.execute("SELECT * FROM tasks").fetchall()
    done=set([r[0] for r in con.execute("SELECT task_id FROM user_tasks WHERE user_id=?", (uid,))])
    con.close()
    bal = "∞" if u['infinite'] else u['balance']
    return jsonify({"balance":bal,"mined":u['mined'],"referral":u['referral_bal'],"tasks_bal":u['task_bal'],
    "infinite":bool(u['infinite']),"wallet":u['wallet'],"last_mine":u['last_mine'],
    "friends":[{"id":f[0],"name":f[1]} for f in friends],
    "tasks":[{"id":t[0],"title":t[1],"link":t[2],"reward":t[3],"done":t[0] in done} for t in tasks],
    "referral_link":f"https://t.me/{BOT_USERNAME}?start={uid}"})

@app.route("/api/mine", methods=["POST"])
def mine():
    d=request.json; uid=int(d['user_id']); u=get_user(uid)
    now=int(time.time())
    if u['infinite']: return jsonify({"ok":True,"balance":"∞"})
    if now - u['last_mine'] < 3600:
        return jsonify({"ok":False,"wait":3600-(now-u['last_mine'])})
    con=db(); con.execute("UPDATE users SET balance=balance+0.1, mined=mined+0.1, last_mine=? WHERE id=?", (now,uid)); con.commit(); con.close()
    return jsonify({"ok":True,"balance":get_user(uid)['balance']})

@app.route("/api/claim_task", methods=["POST"])
def claim_task():
    d=request.json; uid=int(d['user_id']); tid=int(d['task_id'])
    con=db()
    if con.execute("SELECT * FROM user_tasks WHERE user_id=? AND task_id=?", (uid,tid)).fetchone():
        con.close(); return jsonify({"ok":False,"msg":"Already claimed"})
    task=con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    con.execute("INSERT INTO user_tasks VALUES(?,?,1)", (uid,tid))
    con.execute("UPDATE users SET balance=balance+?, task_bal=task_bal+? WHERE id=?", (task[3],task[3],uid))
    con.commit(); con.close(); return jsonify({"ok":True})

@app.route("/api/promo", methods=["POST"])
def promo():
    d=request.json; uid=int(d['user_id']); code=d['code'].strip().upper()
    con=db(); p=con.execute("SELECT * FROM promos WHERE code=?", (code,)).fetchone()
    if not p: con.close(); return jsonify({"ok":False,"msg":"Invalid code"})
    if con.execute("SELECT * FROM promo_used WHERE user_id=? AND code=?", (uid,code)).fetchone():
        con.close(); return jsonify({"ok":False,"msg":"You already used this code"})
    if p[3]>=p[2]: con.close(); return jsonify({"ok":False,"msg":"This promo is finished"})
    con.execute("INSERT INTO promo_used VALUES(?,?)", (uid,code))
    con.execute("UPDATE promos SET used_count=used_count+1 WHERE code=?", (code,))
    if p[1]=="INF":
        con.execute("UPDATE users SET infinite=1 WHERE id=?", (uid,))
    else:
        con.execute("UPDATE users SET balance=balance+? WHERE id=?", (float(p[1]),uid))
    con.commit(); con.close(); return jsonify({"ok":True,"infinite":p[1]=="INF"})

@app.route("/api/transfer", methods=["POST"])
def transfer():
    d=request.json; sender=int(d['user_id']); receiver=int(d['to_id']); amt=float(d['amount'])
    if amt<20: return jsonify({"ok":False,"msg":"Minimum 20 UN"})
    s=get_user(sender); r=get_user(receiver)
    if not s['infinite'] and s['balance']<amt: return jsonify({"ok":False,"msg":"Not enough balance"})
    con=db()
    if not s['infinite']:
        con.execute("UPDATE users SET balance=balance-? WHERE id=?", (amt,sender))
    if not r['infinite']:
        con.execute("UPDATE users SET balance=balance+? WHERE id=?", (amt,receiver))
    con.commit(); con.close(); return jsonify({"ok":True})

@app.route("/api/wallet", methods=["POST"])
def wallet():
    d=request.json; con=db(); con.execute("UPDATE users SET wallet=? WHERE id=?", (d['wallet'],int(d['user_id']))); con.commit(); con.close(); return jsonify({"ok":True})

@app.route("/")
def home():
    return open("index.html").read()

# ---------- BOT COMMANDS ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user=update.effective_user; u=get_user(user.id, user.first_name)
    # Referral
    if context.args:
        try:
            inviter=int(context.args[0])
            if inviter!=user.id:
                con=db()
                if not con.execute("SELECT * FROM referrals WHERE invited=?", (user.id,)).fetchone():
                    con.execute("INSERT INTO referrals VALUES(?,?)", (inviter,user.id))
                    con.execute("UPDATE users SET balance=balance+5, referral_bal=referral_bal+5 WHERE id=?", (inviter,))
                    con.commit()
                    try: await context.bot.send_message(inviter, "🎉 New friend joined! +5 UN added.")
                    except: pass
                con.close()
        except: pass
    kb=[[InlineKeyboardButton("🚀 Open Universal", web_app={"url": WEBAPP_URL})]]
    await update.message.reply_text(f"Welcome to UNIVERSAL, {user.first_name}!\nBalance: {'∞' if u['infinite'] else u['balance']} UN\n\nTap below to start mining ⛏️", reply_markup=InlineKeyboardMarkup(kb))

async def addtask(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id!=ADMIN_ID: return await update.message.reply_text("You are not admin.")
    # Format: /addtask Follow Universal X https://x.com/...
    text=update.message.text.replace("/addtask","").strip()
    if "http" not in text: return await update.message.reply_text("Use: /addtask Title https://link")
    title, link = text.rsplit(" ",1)
    con=db(); con.execute("INSERT INTO tasks(title,link) VALUES(?,?)", (title,link)); con.commit(); con.close()
    await update.message.reply_text(f"Task Added ✅\n{title} - +1.5 UN\n{link}")

async def removetask(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id!=ADMIN_ID: return await update.message.reply_text("You are not admin.")
    tid=context.args[0] if context.args else ""
    con=db(); con.execute("DELETE FROM tasks WHERE id=?", (tid,)); con.commit(); con.close()
    await update.message.reply_text(f"Task {tid} removed ✅")

async def addpromo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id!=ADMIN_ID: return await update.message.reply_text("You are not admin.")
    # /addpromo UNIVERSAL 10UN 999  OR  /addpromo SUKOF INF
    # Examples: /addpromo UNIVERSAL 10UN 999  /addpromo SUKOF 9999999999999
    parts=update.message.text.split()
    if len(parts)<3: return await update.message.reply_text("Use: /addpromo CODE REWARD MAXUSES\nExample: /addpromo UNIVERSAL 10UN 999")
    code=parts[1].upper(); reward=parts[2].replace("UN","").upper()
    maxuses=int(parts[3]) if len(parts)>3 else 999999
    # If reward is huge number, treat as INF if you say INF
    if reward in ["INF","INFINITE","∞"]: reward="INF"
    con=db(); con.execute("INSERT OR REPLACE INTO promos VALUES(?,?,0,?)", (code,reward,maxuses,0)); con.commit(); con.close()
    await update.message.reply_text(f"Promo Added ✅\nCode: {code}\nReward: {reward}\nMax Uses: {maxuses}")

def run_bot():
    init_db()
    app_bot=Application.builder().token(BOT_TOKEN).build()
    app_bot.add_handler(CommandHandler("start", start))
    app_bot.add_handler(CommandHandler("addtask", addtask))
    app_bot.add_handler(CommandHandler("removetask", removetask))
    app_bot.add_handler(CommandHandler("addpromo", addpromo))
    app_bot.run_polling()

if __name__=="__main__":
    init_db()
    threading.Thread(target=run_bot, daemon=True).start()
    port=int(os.environ.get("PORT",5000))
    app.run(host="0.0.0.0", port=port)
