from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from datetime import datetime, timedelta

app = Flask(__name__)
app.config['SECRET_KEY'] = 'my_secret_key_123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///hospital.db' 
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# --- MODELS ---

class Department(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    doctors = db.relationship('User', backref='department', lazy=True)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    role = db.Column(db.String(50), nullable=False) 
    
    # New Field: Blacklist status for patients
    is_blacklisted = db.Column(db.Boolean, default=False)

    # Doctor specific fields
    specialization = db.Column(db.String(100), nullable=True)
    registration_number = db.Column(db.String(50), nullable=True)
    department_id = db.Column(db.Integer, db.ForeignKey('department.id'), nullable=True)
    availability = db.Column(db.String(200), default="Mon-Fri, 9AM-5PM") 

class Appointment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(db.String(50), nullable=False)
    time = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(50), default='Booked') 
    
    # Medical details
    diagnosis = db.Column(db.Text, nullable=True)
    prescription = db.Column(db.Text, nullable=True)
    
    # Cancellation details
    cancel_reason = db.Column(db.Text, nullable=True) 

    patient = db.relationship('User', foreign_keys=[patient_id], backref='patient_appointments')
    doctor = db.relationship('User', foreign_keys=[doctor_id], backref='doctor_appointments')

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- AUTH ROUTES ---
@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and user.password == password:
            # Check if patient is blacklisted
            if user.is_blacklisted:
                flash('Your account has been suspended. Please contact the Admin.')
                return redirect(url_for('login'))
                
            login_user(user)
            if user.role == 'admin': return redirect(url_for('admin_dashboard'))
            elif user.role == 'doctor': return redirect(url_for('doctor_dashboard'))
            else: return redirect(url_for('patient_dashboard'))
        flash('Invalid credentials')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if User.query.filter_by(username=username).first():
            flash('Username taken')
        else:
            new_user = User(username=username, password=password, role='patient')
            db.session.add(new_user)
            db.session.commit()
            flash('Registered! Please login.')
            return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# --- ADMIN ROUTES ---

@app.route('/admin')
@login_required
def admin_dashboard():
    if current_user.role != 'admin': return redirect(url_for('login'))
    
    # Search Logic
    q = request.args.get('q')
    if q:
        # Search Doctors by name OR specialization
        doctors = User.query.filter(
            User.role == 'doctor', 
            (User.username.contains(q)) | (User.specialization.contains(q))
        ).all()
        # Search Patients by name
        patients = User.query.filter(
            User.role == 'patient', 
            User.username.contains(q)
        ).all()
    else:
        doctors = User.query.filter_by(role='doctor').all()
        patients = User.query.filter_by(role='patient').all()
    
    departments = Department.query.all()
    appointments = Appointment.query.all() 

    return render_template('admin.html', doctors=doctors, patients=patients, appts=appointments, departments=departments)

@app.route('/admin/add_doctor', methods=['POST'])
@login_required
def add_doctor():
    if current_user.role != 'admin': return redirect(url_for('login'))
    
    username = request.form.get('username')
    password = request.form.get('password')
    spec = request.form.get('specialization')
    reg_num = request.form.get('registration_number')
    dept_id = request.form.get('department_id')
    avail = request.form.get('availability', "Mon-Fri, 9AM-5PM") # Default if not provided

    if User.query.filter_by(username=username).first():
        flash('User exists')
    else:
        new_doc = User(
            username=username, 
            password=password, 
            role='doctor', 
            specialization=spec,
            registration_number=reg_num,
            department_id=dept_id,
            availability=avail
        )
        db.session.add(new_doc)
        db.session.commit()
        flash('Doctor added successfully')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/edit_doctor/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_doctor_admin(id):
    if current_user.role != 'admin': return redirect(url_for('login'))
    doctor = User.query.get(id)
    
    if request.method == 'POST':
        doctor.username = request.form.get('username')
        doctor.specialization = request.form.get('specialization')
        # Admin can update availability here
        doctor.availability = request.form.get('availability')
        db.session.commit()
        flash('Doctor details updated')
        return redirect(url_for('admin_dashboard'))
        
    return render_template('edit_doctor.html', doctor=doctor)

@app.route('/admin/toggle_blacklist/<int:id>')
@login_required
def toggle_blacklist(id):
    if current_user.role != 'admin': return redirect(url_for('login'))
    user = User.query.get(id)
    if user and user.role == 'patient':
        user.is_blacklisted = not user.is_blacklisted
        db.session.commit()
        status = "Blacklisted" if user.is_blacklisted else "Whitelisted"
        flash(f'Patient {user.username} is now {status}')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/delete_user/<int:id>')
@login_required
def delete_user(id):
    if current_user.role != 'admin': return redirect(url_for('login'))
    user = User.query.get(id)
    if user:
        # Delete associated appointments first
        Appointment.query.filter((Appointment.doctor_id==id) | (Appointment.patient_id==id)).delete()
        db.session.delete(user)
        db.session.commit()
        flash('User removed')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/delete_appt/<int:id>')
@login_required
def delete_appointment(id):
    if current_user.role != 'admin': return redirect(url_for('login'))
    appt = Appointment.query.get(id)
    if appt:
        db.session.delete(appt)
        db.session.commit()
        flash('Appointment deleted')
    return redirect(url_for('admin_dashboard'))

# --- DOCTOR ROUTES ---
@app.route('/doctor', methods=['GET', 'POST'])
@login_required
def doctor_dashboard():
    if current_user.role != 'doctor': return redirect(url_for('login'))
    
    if request.method == 'POST':
        # Update Availability
        current_user.availability = request.form.get('availability')
        db.session.commit()
        flash('Availability updated')
    
    my_appts = Appointment.query.filter_by(doctor_id=current_user.id).all()
    return render_template('doctor.html', appointments=my_appts)

@app.route('/doctor/update_appt/<int:id>', methods=['POST'])
@login_required
def update_appt_status(id):
    appt = Appointment.query.get(id)
    if appt and appt.doctor_id == current_user.id:
        action = request.form.get('action')
        
        if action == 'complete':
            # Doctor updates diagnosis and prescription
            appt.diagnosis = request.form.get('diagnosis')
            appt.prescription = request.form.get('prescription')
            appt.status = 'Completed'
        elif action == 'cancel':
            reason = request.form.get('cancel_reason')
            if not reason:
                flash('Error: You must provide a cancellation reason.')
                return redirect(url_for('doctor_dashboard'))
            appt.status = 'Cancelled'
            appt.cancel_reason = reason
            
        db.session.commit()
        flash(f'Appointment updated: {appt.status}')
    return redirect(url_for('doctor_dashboard'))

@app.route('/doctor/patient_history/<int:patient_id>')
@login_required
def doctor_view_patient_history(patient_id):
    if current_user.role != 'doctor': return redirect(url_for('login'))
    
    patient = User.query.get_or_404(patient_id)
    # Get complete history for this patient
    history = Appointment.query.filter_by(patient_id=patient_id).order_by(Appointment.date.desc()).all()
    
    return render_template('doctor_patient_history.html', patient=patient, history=history)

# --- PATIENT ROUTES ---
@app.route('/patient', methods=['GET'])
@login_required
def patient_dashboard():
    if current_user.role != 'patient': return redirect(url_for('login'))
    
    # 1. Search Functionality
    search_query = request.args.get('q')
    if search_query:
        doctors = User.query.filter(
            User.role == 'doctor', 
            (User.username.contains(search_query)) | 
            (User.specialization.contains(search_query))
        ).all()
    else:
        doctors = User.query.filter_by(role='doctor').all()
    
    my_history = Appointment.query.filter_by(patient_id=current_user.id).order_by(Appointment.date.desc()).all()
    
    # 2. Generate Next 7 Days for booking dropdown
    dates = []
    today = datetime.now()
    for i in range(7):
        date_str = (today + timedelta(days=i)).strftime('%Y-%m-%d')
        dates.append(date_str)
        
    return render_template('patient.html', doctors=doctors, history=my_history, available_dates=dates)

@app.route('/patient/profile', methods=['GET', 'POST'])
@login_required
def edit_profile():
    if current_user.role != 'patient': return redirect(url_for('login'))
    
    if request.method == 'POST':
        current_user.username = request.form.get('username')
        new_pass = request.form.get('password')
        if new_pass:
            current_user.password = new_pass
        db.session.commit()
        flash('Profile updated successfully')
        return redirect(url_for('patient_dashboard'))
        
    return render_template('edit_patient.html', patient=current_user)

@app.route('/book/<int:doc_id>', methods=['POST'])
@login_required
def book_appointment(doc_id):
    date = request.form.get('date')
    time = request.form.get('time')
    
    # Check for conflict
    conflict = Appointment.query.filter_by(doctor_id=doc_id, date=date, time=time, status='Booked').first()
    if conflict:
        flash('Doctor unavailable at this time')
    else:
        new_appt = Appointment(patient_id=current_user.id, doctor_id=doc_id, date=date, time=time)
        db.session.add(new_appt)
        db.session.commit()
        flash('Booked successfully')
    return redirect(url_for('patient_dashboard'))

@app.route('/patient/cancel/<int:id>')
@login_required
def patient_cancel(id):
    appt = Appointment.query.get(id)
    if appt and appt.patient_id == current_user.id and appt.status == 'Booked':
        appt.status = 'Cancelled'
        appt.cancel_reason = "Cancelled by Patient"
        db.session.commit()
        flash('Appointment cancelled')
    return redirect(url_for('patient_dashboard'))

@app.route('/patient/reschedule/<int:id>', methods=['GET', 'POST'])
@login_required
def reschedule_appt(id):
    appt = Appointment.query.get(id)
    if not appt or appt.patient_id != current_user.id:
        return redirect(url_for('patient_dashboard'))
        
    if request.method == 'POST':
        new_date = request.form.get('date')
        new_time = request.form.get('time')
        
        conflict = Appointment.query.filter_by(doctor_id=appt.doctor_id, date=new_date, time=new_time, status='Booked').first()
        if conflict:
            flash('Slot unavailable, please choose another.')
        else:
            appt.date = new_date
            appt.time = new_time
            appt.status = 'Booked' # Reset status
            db.session.commit()
            flash('Appointment Rescheduled Successfully')
            return redirect(url_for('patient_dashboard'))
            
    return render_template('reschedule.html', appt=appt)

# --- INIT ---
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        
        # Create Default Admin
        if not User.query.filter_by(role='admin').first():
            admin = User(username='admin', password='adminpassword', role='admin')
            db.session.add(admin)
            db.session.commit()
            
        # Create Default Departments
        if not Department.query.first():
            d1 = Department(name="Cardiology")
            d2 = Department(name="Neurology")
            d3 = Department(name="General")
            db.session.add_all([d1, d2, d3])
            db.session.commit()
            
    app.run(debug=True)