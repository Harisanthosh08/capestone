from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
import sqlite3
import hashlib
import datetime
import os
from werkzeug.utils import secure_filename
import qrcode
from io import BytesIO
import base64

app = Flask(__name__)
app.secret_key = 'your-secret-key-here'
app.config['UPLOAD_FOLDER'] = 'static/uploads'

# Create uploads directory if it doesn't exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

DB_PATH = 'college_events.db'

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # Students table
    c.execute('''CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        roll_number TEXT,
        department TEXT,
        year_of_study TEXT,
        mobile_number TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Admins table
    c.execute('''CREATE TABLE IF NOT EXISTS admins (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        club_name TEXT,
        mobile_number TEXT,
        access_code TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Events table
    c.execute('''CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_name TEXT NOT NULL,
        event_date DATE NOT NULL,
        event_time TEXT NOT NULL,
        venue TEXT NOT NULL,
        club_name TEXT NOT NULL,
        event_type TEXT NOT NULL,
        max_participants INTEGER NOT NULL,
        description TEXT,
        brochure_file TEXT,
        banner_image TEXT,
        coordinator_name TEXT,
        coordinator_email TEXT,
        coordinator_phone TEXT,
        qr_code_enabled INTEGER DEFAULT 0,
        qr_code_data TEXT,
        is_stall_based INTEGER DEFAULT 0,
        num_stalls INTEGER DEFAULT 0,
        admin_id INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (admin_id) REFERENCES admins (id)
    )''')
    
    # Event registrations table
    c.execute('''CREATE TABLE IF NOT EXISTS registrations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id INTEGER,
        student_id INTEGER,
        stall_number INTEGER,
        registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (event_id) REFERENCES events (id),
        FOREIGN KEY (student_id) REFERENCES students (id)
    )''')
    
    conn.commit()
    conn.close()

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.route('/')
def home():
    conn = get_db_connection()
    
    # Get filter parameters
    club_filter = request.args.get('club', '')
    event_type_filter = request.args.get('event_type', '')
    search_query = request.args.get('search', '')
    
    # Build query with filters
    # user_registered is determined by checking if a registration exists for the current student
    query = '''SELECT e.*, 
                      COUNT(r.id) as registered_count,
                      CASE WHEN s.id IS NOT NULL THEN 1 ELSE 0 END as user_registered
               FROM events e 
               LEFT JOIN registrations r ON e.id = r.event_id
               LEFT JOIN registrations ur ON (e.id = ur.event_id AND ur.student_id = ?)
               LEFT JOIN students s ON ur.student_id = s.id
               WHERE e.event_date >= date('now')'''
    
    params = [session.get('user_id')]  # may be None
    
    if club_filter:
        query += ' AND e.club_name LIKE ?'
        params.append(f'%{club_filter}%')
    
    if event_type_filter:
        query += ' AND e.event_type = ?'
        params.append(event_type_filter)
    
    if search_query:
        query += ' AND (e.event_name LIKE ? OR e.description LIKE ?)'
        params.extend([f'%{search_query}%', f'%{search_query}%'])
    
    query += ' GROUP BY e.id ORDER BY e.event_date ASC'
    
    events = conn.execute(query, params).fetchall()
    
    # Get unique clubs and event types for filters
    clubs = conn.execute('SELECT DISTINCT club_name FROM events').fetchall()
    event_types = conn.execute('SELECT DISTINCT event_type FROM events').fetchall()
    
    conn.close()
    
    return render_template('home.html', events=events, clubs=clubs, event_types=event_types)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = hash_password(request.form['password'])
        role = request.form['role']
        
        conn = get_db_connection()
        
        if role == 'student':
            user = conn.execute('SELECT * FROM students WHERE email = ? AND password = ?',
                              (email, password)).fetchone()
        else:  # admin
            user = conn.execute('SELECT * FROM admins WHERE email = ? AND password = ?',
                              (email, password)).fetchone()
        
        conn.close()
        
        if user:
            session['user_id'] = user['id']
            session['user_name'] = user['full_name']
            session['user_role'] = role
            
            if role == 'admin':
                return redirect(url_for('admin_dashboard'))
            else:
                return redirect(url_for('student_dashboard'))
        else:
            flash('Invalid credentials!')
    
    return render_template('login.html')

@app.route('/signup/student', methods=['GET', 'POST'])
def student_signup():
    if request.method == 'POST':
        try:
            conn = get_db_connection()
            conn.execute('''INSERT INTO students 
                           (full_name, email, password, roll_number, department, 
                            year_of_study, mobile_number)
                           VALUES (?, ?, ?, ?, ?, ?, ?)''',
                        (request.form['full_name'],
                         request.form['email'],
                         hash_password(request.form['password']),
                         request.form.get('roll_number', ''),
                         request.form.get('department', ''),
                         request.form.get('year_of_study', ''),
                         request.form.get('mobile_number', '')))
            conn.commit()
            conn.close()
            flash('Registration successful! Please login.')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Email already exists!')
    
    return render_template('student_signup.html')

@app.route('/signup/admin', methods=['GET', 'POST'])
def admin_signup():
    if request.method == 'POST':
        try:
            conn = get_db_connection()
            conn.execute('''INSERT INTO admins 
                           (full_name, email, password, club_name, mobile_number, access_code)
                           VALUES (?, ?, ?, ?, ?, ?)''',
                        (request.form['full_name'],
                         request.form['email'],
                         hash_password(request.form['password']),
                         request.form.get('club_name', ''),
                         request.form.get('mobile_number', ''),
                         request.form.get('access_code', '')))
            conn.commit()
            conn.close()
            flash('Registration successful! Please login.')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Email already exists!')
    
    return render_template('admin_signup.html')

@app.route('/student/dashboard')
def student_dashboard():
    if 'user_id' not in session or session.get('user_role') != 'student':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    # Get registered events
    registered_events = conn.execute('''
        SELECT e.*, r.registered_at, r.stall_number
        FROM events e
        JOIN registrations r ON e.id = r.event_id
        WHERE r.student_id = ?
        ORDER BY e.event_date ASC
    ''', (session['user_id'],)).fetchall()
    
    # Get participation count
    participation_count = len(registered_events)
    
    # Get unique clubs participated in
    clubs_participated = conn.execute('''
        SELECT DISTINCT e.club_name
        FROM events e
        JOIN registrations r ON e.id = r.event_id
        WHERE r.student_id = ?
    ''', (session['user_id'],)).fetchall()
    
    clubs_count = len(clubs_participated)
    
    conn.close()
    
    # Calculate badges
    badges = []
    if participation_count >= 3:
        badges.append("Event Explorer")
    if participation_count >= 5:
        badges.append("Active Participant")
    if clubs_count >= 3:
        badges.append("Club Hero")
    
    return render_template('student_dashboard.html', 
                           registered_events=registered_events,
                           participation_count=participation_count,
                           badges=badges)

@app.route('/admin/dashboard')
def admin_dashboard():
    if 'user_id' not in session or session.get('user_role') != 'admin':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    # Get admin's events
    events = conn.execute('''
        SELECT e.*, COUNT(r.id) as registered_count
        FROM events e
        LEFT JOIN registrations r ON e.id = r.event_id
        WHERE e.admin_id = ?
        GROUP BY e.id
        ORDER BY e.event_date ASC
    ''', (session['user_id'],)).fetchall()
    
    conn.close()
    
    return render_template('admin_dashboard.html', events=events)

@app.route('/admin/create_event', methods=['GET', 'POST'])
def create_event():
    if 'user_id' not in session or session.get('user_role') != 'admin':
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        try:
            conn = get_db_connection()
            
            # Handle file uploads
            brochure_filename = None
            banner_filename = None
            
            if 'brochure' in request.files and request.files['brochure'].filename:
                brochure = request.files['brochure']
                brochure_filename = secure_filename(brochure.filename)
                brochure.save(os.path.join(app.config['UPLOAD_FOLDER'], brochure_filename))
            
            if 'banner' in request.files and request.files['banner'].filename:
                banner = request.files['banner']
                banner_filename = secure_filename(banner.filename)
                banner.save(os.path.join(app.config['UPLOAD_FOLDER'], banner_filename))
            
            is_stall_based = 1 if 'is_stall_based' in request.form else 0
            num_stalls = int(request.form.get('num_stalls', 0)) if is_stall_based else 0
            qr_enabled = 1 if 'qr_code_enabled' in request.form else 0
            
            cursor = conn.execute('''INSERT INTO events 
                                   (event_name, event_date, event_time, venue, club_name, event_type,
                                    max_participants, description, brochure_file, banner_image,
                                    coordinator_name, coordinator_email, coordinator_phone,
                                    qr_code_enabled, is_stall_based, num_stalls, admin_id)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                        (request.form['event_name'],
                         request.form['event_date'],
                         request.form['event_time'],
                         request.form['venue'],
                         request.form['club_name'],
                         request.form['event_type'],
                         int(request.form['max_participants']),
                         request.form.get('description', ''),
                         brochure_filename,
                         banner_filename,
                         request.form.get('coordinator_name', ''),
                         request.form.get('coordinator_email', ''),
                         request.form.get('coordinator_phone', ''),
                         qr_enabled,
                         is_stall_based,
                         num_stalls,
                         session['user_id']))
            
            # Get the event ID and generate QR code with proper URL (after insert)
            event_id = cursor.lastrowid
            if qr_enabled:
                event_url = f"{request.url_root}event/{event_id}"
                qr_code_data = generate_qr_code(event_url)
                conn.execute('UPDATE events SET qr_code_data = ? WHERE id = ?', (qr_code_data, event_id))
            
            conn.commit()
            conn.close()
            flash('Event created successfully!')
            return redirect(url_for('admin_dashboard'))
        except Exception as e:
            flash(f'Error creating event: {str(e)}')
    
    return render_template('create_event.html')

@app.route('/event/<int:event_id>')
def event_details(event_id):
    conn = get_db_connection()
    
    event = conn.execute('''
        SELECT e.*, COUNT(r.id) as registered_count,
               CASE WHEN ur.id IS NOT NULL THEN 1 ELSE 0 END as user_registered
        FROM events e
        LEFT JOIN registrations r ON e.id = r.event_id
        LEFT JOIN registrations ur ON (e.id = ur.event_id AND ur.student_id = ?)
        LEFT JOIN students s ON ur.student_id = s.id
        WHERE e.id = ?
        GROUP BY e.id
    ''', (session.get('user_id'), event_id)).fetchone()
    
    if not event:
        conn.close()
        flash('Event not found!')
        return redirect(url_for('home'))
    
    conn.close()
    
    return render_template('event_details.html', event=event)

@app.route('/register_event/<int:event_id>', methods=['POST'])
def register_event(event_id):
    if 'user_id' not in session or session.get('user_role') != 'student':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    # Check if already registered
    existing = conn.execute('SELECT id FROM registrations WHERE event_id = ? AND student_id = ?',
                          (event_id, session['user_id'])).fetchone()
    
    if existing:
        conn.close()
        flash('Already registered for this event!')
        return redirect(url_for('event_details', event_id=event_id))
    
    # Check event capacity
    event = conn.execute('SELECT * FROM events WHERE id = ?', (event_id,)).fetchone()
    if not event:
        conn.close()
        flash('Event not found!')
        return redirect(url_for('home'))
    
    registered_count = conn.execute('SELECT COUNT(*) as count FROM registrations WHERE event_id = ?',
                                  (event_id,)).fetchone()['count']
    
    if registered_count >= event['max_participants']:
        conn.close()
        flash('Event is full!')
        return redirect(url_for('event_details', event_id=event_id))
    
    # Assign stall number if stall-based event
    stall_number = None
    if event['is_stall_based']:
        if event['num_stalls'] > 0:
            used_stalls = conn.execute('SELECT stall_number FROM registrations WHERE event_id = ? AND stall_number IS NOT NULL',
                                     (event_id,)).fetchall()
            used_stall_numbers = [row['stall_number'] for row in used_stalls]
            
            for i in range(1, event['num_stalls'] + 1):
                if i not in used_stall_numbers:
                    stall_number = i
                    break
            
            if stall_number is None:
                conn.close()
                flash('No stalls available!')
                return redirect(url_for('event_details', event_id=event_id))
        else:
            conn.close()
            flash('No stalls configured for this event!')
            return redirect(url_for('event_details', event_id=event_id))
    
    # Register for event
    conn.execute('INSERT INTO registrations (event_id, student_id, stall_number) VALUES (?, ?, ?)',
                (event_id, session['user_id'], stall_number))
    conn.commit()
    conn.close()
    
    flash('Successfully registered for the event!')
    return redirect(url_for('event_details', event_id=event_id))

@app.route('/admin/event/<int:event_id>/participants')
def event_participants(event_id):
    if 'user_id' not in session or session.get('user_role') != 'admin':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    # Check if admin owns this event
    event = conn.execute('SELECT * FROM events WHERE id = ? AND admin_id = ?',
                        (event_id, session['user_id'])).fetchone()
    
    if not event:
        conn.close()
        flash('Event not found or unauthorized!')
        return redirect(url_for('admin_dashboard'))
    
    # Get participants
    participants = conn.execute('''
        SELECT s.full_name, s.email, s.roll_number, s.department, s.year_of_study, s.mobile_number,
               r.registered_at, r.stall_number
        FROM registrations r
        JOIN students s ON r.student_id = s.id
        WHERE r.event_id = ?
        ORDER BY r.registered_at ASC
    ''', (event_id,)).fetchall()
    
    conn.close()
    
    return render_template('event_participants.html', event=event, participants=participants)

@app.route('/admin/edit_event/<int:event_id>', methods=['GET', 'POST'])
def edit_event(event_id):
    if 'user_id' not in session or session.get('user_role') != 'admin':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    # Check if admin owns this event
    event = conn.execute('SELECT * FROM events WHERE id = ? AND admin_id = ?',
                        (event_id, session['user_id'])).fetchone()
    
    if not event:
        conn.close()
        flash('Event not found or unauthorized!')
        return redirect(url_for('admin_dashboard'))
    
    if request.method == 'POST':
        try:
            # Handle file uploads
            brochure_filename = event['brochure_file']
            banner_filename = event['banner_image']
            
            if 'brochure' in request.files and request.files['brochure'].filename:
                brochure = request.files['brochure']
                brochure_filename = secure_filename(brochure.filename)
                brochure.save(os.path.join(app.config['UPLOAD_FOLDER'], brochure_filename))
            
            if 'banner' in request.files and request.files['banner'].filename:
                banner = request.files['banner']
                banner_filename = secure_filename(banner.filename)
                banner.save(os.path.join(app.config['UPLOAD_FOLDER'], banner_filename))
            
            is_stall_based = 1 if 'is_stall_based' in request.form else 0
            num_stalls = int(request.form.get('num_stalls', 0)) if is_stall_based else 0
            qr_enabled = 1 if 'qr_code_enabled' in request.form else 0
            
            # Generate QR code data if enabled and not already exists
            qr_code_data = event['qr_code_data']
            if qr_enabled and not qr_code_data:
                event_url = f"{request.url_root}event/{event_id}"
                qr_code_data = generate_qr_code(event_url)
            elif not qr_enabled:
                qr_code_data = None
            
            conn.execute('''UPDATE events SET 
                           event_name = ?, event_date = ?, event_time = ?, venue = ?, 
                           club_name = ?, event_type = ?, max_participants = ?, description = ?,
                           brochure_file = ?, banner_image = ?, coordinator_name = ?, 
                           coordinator_email = ?, coordinator_phone = ?, qr_code_enabled = ?,
                           qr_code_data = ?, is_stall_based = ?, num_stalls = ?
                           WHERE id = ?''',
                        (request.form['event_name'],
                         request.form['event_date'],
                         request.form['event_time'],
                         request.form['venue'],
                         request.form['club_name'],
                         request.form['event_type'],
                         int(request.form['max_participants']),
                         request.form.get('description', ''),
                         brochure_filename,
                         banner_filename,
                         request.form.get('coordinator_name', ''),
                         request.form.get('coordinator_email', ''),
                         request.form.get('coordinator_phone', ''),
                         qr_enabled,
                         qr_code_data,
                         is_stall_based,
                         num_stalls,
                         event_id))
            
            conn.commit()
            conn.close()
            flash('Event updated successfully!')
            return redirect(url_for('admin_dashboard'))
        except Exception as e:
            flash(f'Error updating event: {str(e)}')
    
    conn.close()
    return render_template('edit_event.html', event=event)

@app.route('/admin/delete_event/<int:event_id>', methods=['POST'])
def delete_event(event_id):
    if 'user_id' not in session or session.get('user_role') != 'admin':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    # Check if admin owns this event
    event = conn.execute('SELECT * FROM events WHERE id = ? AND admin_id = ?',
                        (event_id, session['user_id'])).fetchone()
    
    if not event:
        conn.close()
        flash('Event not found or unauthorized!')
        return redirect(url_for('admin_dashboard'))
    
    try:
        # Delete registrations first (foreign key constraint)
        conn.execute('DELETE FROM registrations WHERE event_id = ?', (event_id,))
        
        # Delete the event
        conn.execute('DELETE FROM events WHERE id = ?', (event_id,))
        
        # Delete uploaded files if they exist
        if event['brochure_file']:
            brochure_path = os.path.join(app.config['UPLOAD_FOLDER'], event['brochure_file'])
            if os.path.exists(brochure_path):
                os.remove(brochure_path)
        
        if event['banner_image']:
            banner_path = os.path.join(app.config['UPLOAD_FOLDER'], event['banner_image'])
            if os.path.exists(banner_path):
                os.remove(banner_path)
        
        conn.commit()
        conn.close()
        flash('Event deleted successfully!')
    except Exception as e:
        conn.close()
        flash(f'Error deleting event: {str(e)}')
    
    return redirect(url_for('admin_dashboard'))

@app.route('/cancel_registration/<int:event_id>', methods=['POST'])
def cancel_registration(event_id):
    if 'user_id' not in session or session.get('user_role') != 'student':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    # Check if user is registered for this event
    registration = conn.execute('SELECT * FROM registrations WHERE event_id = ? AND student_id = ?',
                               (event_id, session['user_id'])).fetchone()
    
    if not registration:
        conn.close()
        flash('You are not registered for this event!')
        return redirect(url_for('student_dashboard'))
    
    try:
        # Delete the registration
        conn.execute('DELETE FROM registrations WHERE event_id = ? AND student_id = ?',
                    (event_id, session['user_id']))
        conn.commit()
        conn.close()
        flash('Registration cancelled successfully!')
    except Exception as e:
        conn.close()
        flash(f'Error cancelling registration: {str(e)}')
    
    return redirect(url_for('student_dashboard'))

def generate_qr_code(data: str) -> str:
    """Generate QR code and return as base64 encoded PNG string"""
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(data)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    
    # Convert to base64
    buffer = BytesIO()
    img.save(buffer, format='PNG')
    img_str = base64.b64encode(buffer.getvalue()).decode()
    
    return img_str

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('home'))

# Contact Us page
@app.route('/contactus')
def contactus():
    return render_template('contactus.html')

# About page
@app.route('/about')
def about():
    return render_template('aboutus.html')

# Terms page
@app.route('/terms')
def terms():
    return render_template('terms.html')

if __name__ == '__main__':
    init_db()
    app.run(debug=True)
