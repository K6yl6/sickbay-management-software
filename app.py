import os
from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_
from datetime import datetime, date, timedelta
from sqlalchemy.exc import IntegrityError

# Initialize Flask app
app = Flask(__name__)
# Configurable via environment variables so the app can be used by any school
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'your-secret-key-here')
app.config['SCHOOL_NAME'] = os.environ.get('SCHOOL_NAME', 'Your School')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///sickbay.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['TEMPLATES_AUTO_RELOAD'] = True

db = SQLAlchemy(app)

# Database Models
class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.String(20), unique=True, nullable=False)
    first_name = db.Column(db.String(50), nullable=False)
    last_name = db.Column(db.String(50), nullable=False)
    form_class = db.Column(db.String(10), nullable=False)
    medical_conditions = db.Column(db.Text, nullable=True)
    allergies = db.Column(db.Text, nullable=True)
    treatments = db.relationship('Treatment', backref='student', lazy=True)
    diary_entries = db.relationship('DiaryEntry', backref='student', lazy=True)

    def __repr__(self):
        return f'<Student {self.first_name} {self.last_name}>'

class Treatment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('student.id'), nullable=False)
    visit_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    reason = db.Column(db.String(200), nullable=False)
    symptoms = db.Column(db.Text, nullable=False)
    diagnosis = db.Column(db.String(200), nullable=True)
    treatment_given = db.Column(db.String(200), nullable=True)
    medication = db.Column(db.String(100), nullable=True)
    dosage = db.Column(db.String(50), nullable=True)
    notes = db.Column(db.Text, nullable=True)

class DiaryEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('student.id'), nullable=False)
    entry_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    content = db.Column(db.Text, nullable=False)
    is_private = db.Column(db.Boolean, default=True)

# Authentication (can be overridden with environment variables)
USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
PASSWORD = os.environ.get('ADMIN_PASSWORD', 'admin123')

# Context processors
@app.context_processor
def inject_now():
    return {
        'now': datetime.now(),
        'datetime': datetime  # Make datetime available in all templates
    }


@app.context_processor
def inject_school():
    # Provide school-specific settings to templates
    return {
        'school_name': app.config.get('SCHOOL_NAME', 'Your School')
    }

# Routes
@app.route('/')
def dashboard():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    try:
        # Get recent visits (last 5)
        recent_visits = Treatment.query.order_by(Treatment.visit_date.desc()).limit(5).all()
        
        # Generate weekly visit data (last 5 days)
        visit_data = []
        visit_labels = []
        today = date.today()
        
        for i in range(5, 0, -1):
            day = today - timedelta(days=i)
            count = Treatment.query.filter(db.func.date(Treatment.visit_date) == day).count()
            visit_data.append(count)
            visit_labels.append(day.strftime('%a'))
        
        stats = {
            'student_count': Student.query.count(),
            'visits_today': Treatment.query.filter(
                db.func.date(Treatment.visit_date) == date.today()
            ).count(),
            'med_conditions': Student.query.filter(
                Student.medical_conditions.isnot(None)
            ).count(),
            'recent_visits': recent_visits,
            'visit_labels': visit_labels,
            'visit_data': visit_data,
            'current_year': datetime.now().year
        }
        
        return render_template('dashboard.html', **stats)
        
    except Exception as e:
        flash('Error loading dashboard data', 'danger')
        # Fallback to default values if there's an error
        return render_template('dashboard.html',
                           student_count=0,
                           visits_today=0,
                           med_conditions=0,
                           recent_visits=[],
                           visit_labels=["Mon", "Tue", "Wed", "Thu", "Fri"],
                           visit_data=[0, 0, 0, 0, 0],
                           current_year=datetime.now().year)

@app.route('/students')
def student_database():
    try:
        if not session.get('logged_in'):
            flash('Please login first', 'warning')
            return redirect(url_for('login'))
        
        page = request.args.get('page', 1, type=int)
        search = request.args.get('search', '').strip()
        
        query = Student.query
        
        if search:
            search_term = f"%{search}%"
            query = query.filter(
                or_(
                    Student.student_id.ilike(search_term),
                    Student.first_name.ilike(search_term),
                    Student.last_name.ilike(search_term),
                    Student.form_class.ilike(search_term)
                )
            )
        
        students = query.order_by(Student.last_name).paginate(
            page=page,
            per_page=10,
            error_out=False
        )
        
        return render_template('student_db.html', students=students)
        
    except Exception as e:
        flash('Error loading student data: ' + str(e), 'danger')
        return redirect(url_for('dashboard'))

@app.route('/student/<int:student_id>')
def view_student(student_id):
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    try:
        student = Student.query.get_or_404(student_id)
        treatments = Treatment.query.filter_by(student_id=student.id)\
                                  .order_by(Treatment.visit_date.desc())\
                                  .all()
        diary_entries = DiaryEntry.query.filter_by(student_id=student.id)\
                                      .order_by(DiaryEntry.entry_date.desc())\
                                      .limit(5)\
                                      .all()
        
        return render_template('view_student.html',
                            student=student,
                            treatments=treatments,
                            diary_entries=diary_entries)
    except Exception as e:
        flash('Error loading student record: ' + str(e), 'danger')
        return redirect(url_for('student_database'))

@app.route('/add-student', methods=['GET', 'POST'])
def add_student():
    if not session.get('logged_in'):
        flash('Please login first', 'warning')
        return redirect(url_for('login'))

    if request.method == 'POST':
        try:
            # Validate required fields
            required_fields = {
                'student_id': 'Student ID',
                'first_name': 'First Name',
                'last_name': 'Last Name',
                'form_class': 'Form Class'
            }
            
            missing_fields = [field for field in required_fields if not request.form.get(field)]
            if missing_fields:
                flash(f'Missing required fields: {", ".join(required_fields[field] for field in missing_fields)}', 'danger')
                return render_template('add_student.html')
            
            student = Student(
                student_id=request.form['student_id'].strip(),
                first_name=request.form['first_name'].strip(),
                last_name=request.form['last_name'].strip(),
                form_class=request.form['form_class'].strip(),
                medical_conditions=request.form.get('medical_conditions', '').strip(),
                allergies=request.form.get('allergies', '').strip()
            )
            
            db.session.add(student)
            db.session.commit()
            
            flash(f'Student {student.first_name} added successfully!', 'success')
            return redirect(url_for('student_database'))
            
        except IntegrityError:
            db.session.rollback()
            flash('Error: Student ID already exists!', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
        
        # Preserve form input on error
        form_data = {field: request.form.get(field, '') for field in [
            'student_id', 'first_name', 'last_name', 'form_class',
            'medical_conditions', 'allergies'
        ]}
        return render_template('add_student.html', **form_data)
    
    return render_template('add_student.html')

@app.route('/edit-student/<int:student_id>', methods=['GET', 'POST'])
def edit_student(student_id):
    if not session.get('logged_in'):
        flash('Please login first', 'warning')
        return redirect(url_for('login'))

    student = Student.query.get_or_404(student_id)
    
    if request.method == 'POST':
        try:
            student.student_id = request.form['student_id'].strip()
            student.first_name = request.form['first_name'].strip()
            student.last_name = request.form['last_name'].strip()
            student.form_class = request.form['form_class'].strip()
            student.medical_conditions = request.form.get('medical_conditions', '').strip()
            student.allergies = request.form.get('allergies', '').strip()
            
            db.session.commit()
            flash('Student updated successfully!', 'success')
            return redirect(url_for('view_student', student_id=student.id))
            
        except IntegrityError:
            db.session.rollback()
            flash('Error: Student ID already exists!', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
        
    return render_template('edit_student.html', student=student)

@app.route('/diary/<int:student_id>', methods=['GET', 'POST'])
def student_diary(student_id):
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    student = Student.query.get_or_404(student_id)
    
    if request.method == 'POST':
        try:
            entry = DiaryEntry(
                student_id=student.id,
                content=request.form['content'],
                is_private='is_private' in request.form
            )
            db.session.add(entry)
            db.session.commit()
            flash('Diary entry added!', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
        
        return redirect(url_for('student_diary', student_id=student.id))
    
    entries = DiaryEntry.query.filter_by(student_id=student.id).order_by(DiaryEntry.entry_date.desc()).all()
    return render_template('diary.html', student=student, entries=entries)

@app.route('/add-treatment/<int:student_id>', methods=['GET', 'POST'])
def add_treatment(student_id):
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    student = Student.query.get_or_404(student_id)
    current_datetime = datetime.now().strftime('%Y-%m-%dT%H:%M')
    
    if request.method == 'POST':
        try:
            # Handle visit date (use current time if not provided)
            visit_date_str = request.form.get('visit_date')
            visit_date = datetime.strptime(visit_date_str, '%Y-%m-%dT%H:%M') if visit_date_str else datetime.utcnow()
            
            treatment = Treatment(
                student_id=student.id,
                visit_date=visit_date,
                reason=request.form['reason'],
                symptoms=request.form['symptoms'],
                diagnosis=request.form.get('diagnosis', ''),
                treatment_given=request.form.get('treatment_given', ''),
                medication=request.form.get('medication', ''),
                dosage=request.form.get('dosage', ''),
                notes=request.form.get('notes', '')
            )
            
            db.session.add(treatment)
            db.session.commit()
            
            flash('Treatment record added successfully!', 'success')
            return redirect(url_for('view_treatment', treatment_id=treatment.id))
            
        except ValueError as e:
            db.session.rollback()
            flash('Invalid date/time format. Please use the datetime picker.', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
        
        # Preserve form input on error
        form_data = {
            'reason': request.form.get('reason', ''),
            'symptoms': request.form.get('symptoms', ''),
            'diagnosis': request.form.get('diagnosis', ''),
            'treatment_given': request.form.get('treatment_given', ''),
            'medication': request.form.get('medication', ''),
            'dosage': request.form.get('dosage', ''),
            'notes': request.form.get('notes', ''),
            'visit_date': request.form.get('visit_date', current_datetime)
        }
        return render_template('treatment.html', student=student, **form_data)
    
    return render_template('treatment.html', student=student, visit_date=current_datetime)

@app.route('/treatment/<int:treatment_id>')
def view_treatment(treatment_id):
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    treatment = Treatment.query.get_or_404(treatment_id)
    return render_template('view_treatment.html', treatment=treatment)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        if (request.form.get('username') == USERNAME and 
            request.form.get('password') == PASSWORD):
            session['logged_in'] = True
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid credentials', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('login'))

@app.before_request
def require_login():
    allowed_routes = ['login', 'static']
    if request.endpoint not in allowed_routes and not session.get('logged_in'):
        return redirect(url_for('login'))

def initialize_test_data():
    """Initialize test data if database is empty"""
    try:
        if Student.query.count() == 0:
            # Generic test student (school-agnostic)
            test_student = Student(
                student_id='TEST001',
                first_name='Test',
                last_name='Student',
                form_class='1A',
                medical_conditions='',
                allergies=''
            )
            db.session.add(test_student)
            db.session.flush()  # Get the ID
            
            test_treatment = Treatment(
                student_id=test_student.id,
                reason='General check',
                symptoms='Mild symptoms',
                diagnosis='Observation',
                treatment_given='Rest',
                medication='',
                dosage='',
                notes='Test record'
            )
            db.session.add(test_treatment)
            
            test_diary = DiaryEntry(
                student_id=test_student.id,
                content='Having trouble sleeping',
                is_private=True
            )
            db.session.add(test_diary)
            
            db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"Error initializing test data: {str(e)}")

if __name__ == '__main__':
    # Ensure instance folder exists
    os.makedirs(app.instance_path, exist_ok=True)
    
    # Create all tables and initialize data
    with app.app_context():
        db.create_all()
        initialize_test_data()
    
    # Run the app with debug mode
    app.run(host='0.0.0.0', port=5000, debug=True)