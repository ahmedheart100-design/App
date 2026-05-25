from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import sqlite3
import os
import shutil
import re
from datetime import datetime

app = Flask(__name__)
app.secret_key = "lamsa_onoutha_secret_key"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "Database_Files", "smart_merchant.db")
BACKUP_DIR = os.path.join(BASE_DIR, "Database_Backups")

def ensure_db_exists():
    if not os.path.exists(os.path.dirname(DB_PATH)): os.makedirs(os.path.dirname(DB_PATH))
    if not os.path.exists(BACKUP_DIR): os.makedirs(BACKUP_DIR)
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL, last_active TEXT, total_processed INTEGER DEFAULT 0
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, fabric TEXT NOT NULL, design TEXT NOT NULL, quantity INTEGER NOT NULL, purchase_price REAL NOT NULL, selling_price REAL NOT NULL, discount_price REAL DEFAULT 0, image_url TEXT DEFAULT 'default.png'
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, customer_name TEXT, phone TEXT NOT NULL, governorate TEXT NOT NULL, address TEXT NOT NULL, product_name TEXT NOT NULL, qty INTEGER NOT NULL, total_price REAL NOT NULL, status TEXT DEFAULT 'جديد', date_created TEXT, user_id INTEGER, delivery_agent TEXT DEFAULT 'غير محدد', barcode_data TEXT,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, action_details TEXT, log_time TEXT
        )
    ''')
    
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO users (username, password, role) VALUES ('ahmed', '12345', 'owner')")
        cursor.execute("INSERT INTO users (username, password, role) VALUES ('staff1', '54321', 'orders_staff')")
    conn.commit()
    conn.close()

ensure_db_exists()

def log_activity(username, details):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("INSERT INTO activity_logs (username, action_details, log_time) VALUES (?, ?, ?)", (username, details, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    conn.commit()
    conn.close()

def clean_arabic_numbers_to_english(text):
    if not text: return ""
    ar_digits = "٠١٢٣٤٥٦٧٨٩"
    en_digits = "0123456789"
    translation = str.maketrans(ar_digits, en_digits)
    return text.translate(translation)

@app.route('/', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT id, role FROM users WHERE username = ? AND password = ?", (request.form['username'], request.form['password']))
        result = cursor.fetchone()
        if result:
            session['user_id'] = result[0]
            session['username'] = request.form['username']
            session['role'] = result[1]
            cursor.execute("UPDATE users SET last_active = ? WHERE id = ?", (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), result[0]))
            conn.commit()
            conn.close()
            log_activity(session['username'], "سجل دخول إلى لوحة التحكّم")
            return redirect(url_for('dashboard'))
        else:
            error = "اسم المستخدم أو كلمة المرور غير صحيحة!"
            conn.close()
    return render_template('login.html', error=error)

@app.route('/dashboard')
def dashboard():
    if 'username' not in session: return redirect(url_for('login'))
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    today_date = datetime.now().strftime('%Y-%m-%d')

    cursor.execute("UPDATE users SET last_active = ? WHERE id = ?", (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), session['user_id']))
    conn.commit()

    cursor.execute("SELECT id, name, fabric, design, quantity, purchase_price, selling_price, discount_price, image_url FROM products")
    products = cursor.fetchall()
    total_stock_items = sum(p[4] for p in products)

    cursor.execute("SELECT COUNT(*) FROM orders WHERE status = 'جديد'")
    count_new = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM orders WHERE status = 'تجهيز'")
    count_process = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM orders WHERE status IN ('جديد', 'تجهيز') AND date_created < ?", (today_date,))
    count_delayed = cursor.fetchone()[0]

    cursor.execute("SELECT total_price FROM orders WHERE date_created LIKE ? AND status != 'راجع'", (f"{today_date}%",))
    today_orders_data = cursor.fetchall()
    today_orders_count = len(today_orders_data)
    today_profit = sum(item[0] for item in today_orders_data)

    if session['role'] == 'owner':
        cursor.execute("SELECT id, customer_name, phone, governorate, address, product_name, qty, total_price, status, date_created, delivery_agent, barcode_data FROM orders ORDER BY id DESC")
    else:
        cursor.execute("SELECT id, customer_name, phone, governorate, address, product_name, qty, total_price, status, date_created, delivery_agent, barcode_data FROM orders WHERE user_id = ? ORDER BY id DESC", (session['user_id'],))
    all_orders = cursor.fetchall()

    cursor.execute("SELECT username, action_details, log_time FROM activity_logs ORDER BY id DESC LIMIT 20")
    activity_logs = cursor.fetchall()

    cursor.execute("SELECT username, role, last_active FROM users WHERE role != 'owner' ORDER BY last_active DESC")
    staff_list = cursor.fetchall()

    cursor.execute("SELECT product_name, SUM(qty) as total_qty FROM orders GROUP BY product_name ORDER BY total_qty DESC LIMIT 1")
    top_prod_data = cursor.fetchone()
    top_product = None
    if top_prod_data:
        top_product = {'name': top_prod_data[0], 'sales': top_prod_data[1]}

    alerts = [f"الموديل '{p[1]}' اقترب من النفاد ({p[4]} قطعة متبقية)!" for p in products if p[4] <= 3]

    conn.close()
    return render_template('dashboard.html', username=session['username'], role=session['role'], 
                           products=products, total_stock_items=total_stock_items, today_orders_count=today_orders_count, 
                           today_profit=int(today_profit), count_new=count_new, count_process=count_process, count_delayed=count_delayed,
                           all_orders=all_orders, top_product=top_product, staff_list=staff_list, alerts=alerts, activity_logs=activity_logs)

@app.route('/advanced_search_engine', methods=['POST'])
def advanced_search_engine():
    if 'username' not in session: return jsonify([])
    
    gov = request.form.get('governorate', '').strip()
    date_str = request.form.get('date_created', '').strip()
    order_id = request.form.get('order_id', '').strip()
    receipt_no = request.form.get('receipt_no', '').strip()
    c_name = request.form.get('customer_name', '').strip()
    phone = request.form.get('phone', '').strip()
    status = request.form.get('status', '').strip()
    
    query = "SELECT id, customer_name, phone, governorate, address, product_name, qty, total_price, status, date_created, delivery_agent, barcode_data FROM orders WHERE 1=1"
    params = []
    
    if session.get('role') != 'owner':
        query += " AND user_id = ?"
        params.append(session.get('user_id'))
        
    if gov:
        query += " AND governorate = ?"
        params.append(gov)
    if date_str:
        query += " AND date_created LIKE ?"
        params.append(f"%{date_str}%")
    if order_id:
        query += " AND id = ?"
        params.append(order_id)
    if receipt_no:
        query += " AND (id = ? OR barcode_data LIKE ?)"
        params.extend([receipt_no, f"%{receipt_no}%"])
    if c_name:
        query += " AND customer_name LIKE ?"
        params.append(f"%{c_name}%")
    if phone:
        query += " AND phone LIKE ?"
        params.append(f"%{phone}%")
    if status:
        query += " AND status = ?"
        params.append(status)
       
    query += " ORDER BY id DESC"
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(query, params)
    results = cursor.fetchall()
    conn.close()
    
    orders_list = []
    for r in results:
        orders_list.append({
            'id': r[0], 'customer_name': r[1], 'phone': r[2], 'governorate': r[3],
            'address': r[4], 'product_name': r[5], 'qty': r[6], 'total_price': r[7],
            'status': r[8], 'date_created': r[9], 'delivery_agent': r[10], 'barcode_data': r[11]
        })
    return jsonify(orders_list)

@app.route('/add_order', methods=['POST'])
def add_order():
    if 'username' not in session: return jsonify({'status': 'error'}), 401
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    c_name = request.form.get('customer_name', '').strip()
    if not c_name: c_name = "زبونة إنترنت" 
    
    phone = clean_arabic_numbers_to_english(request.form['phone'].strip())
    qty = int(clean_arabic_numbers_to_english(request.form['qty']))
    
    single_price_raw = clean_arabic_numbers_to_english(request.form['single_price'].replace('.', '').replace(',', '').strip())
    single_price = float(single_price_raw)
    tot = single_price * qty
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M')
    
    generated_barcode = f"LMS-{datetime.now().strftime('%y%m%d%H%M%S')}-{phone[-4:]}"
    
    cursor.execute('INSERT INTO orders (customer_name, phone, governorate, address, product_name, qty, total_price, date_created, user_id, delivery_agent, barcode_data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                  (c_name, phone, request.form['governorate'], request.form['address'], request.form['product_name'], qty, tot, now_str, session.get('user_id'), request.form['delivery_agent'], generated_barcode))
    
    conn.commit()
    conn.close()
    log_activity(session['username'], f"أضاف طلباً خارجياً جديداً (جديد تلقائياً) لـ ({c_name}) بقيمة ({int(tot)}) د.ع")
    return jsonify({'status': 'success'})

@app.route('/edit_order_data', methods=['POST'])
def edit_order_data():
    if 'username' not in session: return jsonify({'status': 'error'}), 401
    o_id = int(request.form['id'])
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    c_name = request.form.get('customer_name', 'زبونة إنترنت').strip()
    phone = clean_arabic_numbers_to_english(request.form['phone'].strip())
    qty = int(clean_arabic_numbers_to_english(request.form['qty']))
    single_price = float(clean_arabic_numbers_to_english(request.form['single_price'].replace('.', '').replace(',', '').strip()))
    tot = single_price * qty
    
    cursor.execute('UPDATE orders SET customer_name=?, phone=?, governorate=?, address=?, product_name=?, qty=?, total_price=?, delivery_agent=? WHERE id=?',
                   (c_name, phone, request.form['governorate'], request.form['address'], request.form['product_name'], qty, tot, request.form['delivery_agent'], o_id))
    conn.commit()
    conn.close()
    log_activity(session['username'], f"عدل بيانات الطلب رقم #{o_id}")
    return jsonify({'status': 'success'})

@app.route('/delete_order/<int:order_id>', methods=['POST'])
def delete_order(order_id):
    if 'username' not in session: return jsonify({'status': 'error'}), 401
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    conn.commit()
    conn.close()
    log_activity(session['username'], f"❌ حذف الطلب رقم #{order_id} نهائياً")
    return jsonify({'status': 'success'})

@app.route('/add_product_manager', methods=['POST'])
def add_product_manager():
    if session.get('role') != 'owner': return jsonify({'status': 'error', 'message': 'صلاحية غير كافية!'}), 403
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    quantity = clean_arabic_numbers_to_english(request.form['quantity'])
    purchase_price = clean_arabic_numbers_to_english(request.form['purchase_price'].replace('.', '').replace(',', ''))
    selling_price = clean_arabic_numbers_to_english(request.form['selling_price'].replace('.', '').replace(',', ''))
    
    cursor.execute('INSERT INTO products (name, fabric, design, quantity, purchase_price, selling_price) VALUES (?, ?, ?, ?, ?, ?)', 
                   (request.form['name'], request.form['fabric'], request.form['design'], int(quantity), float(purchase_price), float(selling_price)))
    conn.commit()
    conn.close()
    log_activity(session['username'], f"أضاف قطعة جديدة للمخزن: {request.form['name']}")
    return jsonify({'status': 'success'})

@app.route('/edit_product', methods=['POST'])
def edit_product():
    if session.get('role') != 'owner': return jsonify({'status': 'error', 'message': 'خطأ حماية!'}), 403
    p_id = int(request.form['id'])
    
    quantity = clean_arabic_numbers_to_english(request.form['quantity'])
    purchase_price = clean_arabic_numbers_to_english(request.form['purchase_price'].replace('.', '').replace(',', ''))
    selling_price = clean_arabic_numbers_to_english(request.form['selling_price'].replace('.', '').replace(',', ''))
    discount_price = clean_arabic_numbers_to_english(request.form['discount_price'].replace('.', '').replace(',', '')) or 0
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('UPDATE products SET name=?, fabric=?, design=?, quantity=?, purchase_price=?, selling_price=?, discount_price=? WHERE id=?',
                   (request.form['name'], request.form['fabric'], request.form['design'], int(quantity), float(purchase_price), float(selling_price), float(discount_price), p_id))
    conn.commit()
    conn.close()
    log_activity(session['username'], f"عدل تفاصيل وأسعار الموديل ذو الرقم الرقم #{p_id}")
    return jsonify({'status': 'success'})

@app.route('/delete_product/<int:product_id>', methods=['POST'])
def delete_product(product_id):
    if session.get('role') != 'owner': return jsonify({'status': 'error'}), 403
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM products WHERE id = ?", (product_id,))
    conn.commit()
    conn.close()
    log_activity(session['username'], f"❌ حذف القطعة رقم #{product_id} من المخزن")
    return jsonify({'status': 'success'})

@app.route('/change_status/<int:order_id>', methods=['POST'])
def change_status(order_id):
    if 'username' not in session: return jsonify({'status': 'error'}), 401
    new_status = request.form.get('status')
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))
    conn.commit()
    conn.close()
    log_activity(session['username'], f"عدل حالة الطلب رقم #{order_id} إلى ({new_status})")
    return jsonify({'status': 'success'})

# 🚚 ميزة جماعية حصرية للمدير: زر الفرز السريع لتحويل الحالات إلى (توصيل / مع المندوب) دفعة واحدة
@app.route('/bulk_ship_to_delivery', methods=['POST'])
def bulk_ship_to_delivery():
    if session.get('role') != 'owner': return jsonify({'status': 'error', 'message': 'حظر أمني: الصلاحية للمدير فقط'}), 403
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("UPDATE orders SET status = 'توصيل' WHERE status IN ('جديد', 'تجهيز')")
    updated_rows = cursor.rowcount
    conn.commit()
    conn.close()
    if updated_rows > 0:
        log_activity(session['username'], f"قام بتحويل {updated_rows} طلبات دفعة واحدة إلى حالة (توصيل/بيد الشركة) عبر الزر المميز")
    return jsonify({'status': 'success', 'updated_count': updated_rows})

@app.route('/add_staff', methods=['POST'])
def add_staff():
    if session.get('role') != 'owner': return redirect(url_for('login'))
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", (request.form['username'], request.form['password'], request.form['staff_role']))
        conn.commit()
        log_activity(session['username'], f"أنشأ حساب كادر جديد باسم: {request.form['username']}")
    except sqlite3.IntegrityError: pass
    conn.close()
    return redirect(url_for('dashboard'))

@app.route('/modify_staff_credentials', methods=['POST'])
def modify_staff_credentials():
    if session.get('role') != 'owner': return jsonify({'status': 'error', 'message': 'صلاحية غير كافية'}), 403
    target_user = request.form.get('target_username', '').strip()
    new_pass = request.form.get('new_password', '').strip()
    new_role = request.form.get('new_role', '').strip()
    
    if not target_user: return jsonify({'status': 'error', 'message': 'اسم المستخدم مطلوب'}), 400
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE username = ?", (target_user,))
    user_exists = cursor.fetchone()
    if not user_exists:
        conn.close()
        return jsonify({'status': 'error', 'message': 'اسم المستخدم غير موجود بالنظام'}), 404
        
    if new_pass:
        cursor.execute("UPDATE users SET password = ? WHERE username = ?", (new_pass, target_user))
    if new_role:
        cursor.execute("UPDATE users SET role = ? WHERE username = ?", (new_role, target_user))
        
    conn.commit()
    conn.close()
    
    log_activity(session['username'], f"قام بتعديل بيانات الحساب الخاص بالموظف: {target_user}")
    should_logout = "true" if target_user == session['username'] else "false"
    return jsonify({'status': 'success', 'force_logout': should_logout})

@app.route('/backup_database', methods=['POST'])
def backup_database():
    if session.get('role') != 'owner': return jsonify({'status': 'error'}), 403
    try:
        filename = f"backup_{datetime.now().strftime('%Y-%m-%d_%H-%M')}.db"
        shutil.copy2(DB_PATH, os.path.join(BACKUP_DIR, filename))
        return jsonify({'status': 'success', 'message': f'تم تأمين نسخة احتياطية بنجاح باسم: {filename}'})
    except Exception as e: return jsonify({'status': 'error', 'message': str(e)})

@app.route('/parse_smart_cliq', methods=['POST'])
def parse_smart_cliq():
    text = request.form.get('cliq_text', '')
    text = clean_arabic_numbers_to_english(text)
    
    phone_match = re.search(r'(07[0-9]{9})', text)
    phone = phone_match.group(1) if phone_match else ""
    
    governorates = ["أربيل", "الأنبار", "بابل", "بغداد", "البصرة", "دهوك", "القادسية", "ديالى", "ذي قار", "السليمانية", "صلاح الدين", "كركوك", "كربلاء", "المثنى", "ميسان", "النجف", "نينوى", "واسط"]
    found_gov = "بغداد"
    for g in governorates:
        if g in text: found_gov = g; break
            
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    
    name = ""
    product = ""
    address = ""
    qty = "1"
    price = "35000"
    
    for line in lines:
        if "لاسم:" in line or "الاسم:" in line:
            name = line.replace("لاسم:", "").replace("الاسم:", "").strip()
        elif "المنطقة:" in line or "المنطقة" in line or "العنوان:" in line:
            address = line.replace("المنطقة:", "").replace("المنطقة", "").replace("العنوان:", "").strip()
        elif "النوع:" in line or "النوع" in line or "الموديل:" in line:
            product = line.replace("النوع:", "").replace("النوع", "").replace("الموديل:", "").strip()
        elif "العدد:" in line or "العدد" in line:
            qty_match = re.search(r'\d+', line)
            if qty_match: qty = qty_match.group()
        elif "السعر:" in line or "السعر" in line or "دينار" in line:
            price_match = re.search(r'\d+', line.replace('.', '').replace(',', ''))
            if price_match: price = price_match.group()

    if not name and len(lines) > 0: name = lines[0].replace("لاسم:", "").replace("الاسم:", "").strip()
    if not product and len(lines) > 4: product = lines[4].replace("النوع:", "").strip()
    if not address and len(lines) > 3: address = lines[3].replace("المنطقة:", "").strip()

    return jsonify({
        'customer_name': name if name else "زبونة إنترنت",
        'phone': phone,
        'governorate': found_gov,
        'address': address,
        'product_name': product,
        'qty': qty,
        'single_price': price
    })

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)