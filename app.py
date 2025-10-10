import mysql.connector
from flask import Flask, render_template, request, redirect, url_for, session, flash
import os
from werkzeug.utils import secure_filename
from datetime import datetime

app = Flask(__name__)
app.secret_key = '123456'  # Required for session and flash messages

# MySQL connection
def get_db_connection():
    try:
        conn = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",  # Default XAMPP password
            database="virtual_classroom"
        )
        return conn
    except mysql.connector.Error as e:
        print(f"Database connection error: {e}")
        return None

UPLOAD_FOLDER = 'static/uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Ensure upload folder exists
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Context processor to make 'now' available in all templates
@app.context_processor
def inject_now():
    return {'now': datetime.now()}

@app.route('/')
def home():
    return render_template("home.html")

@app.route('/register', methods=['GET', 'POST'])
def register():
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return render_template('register.html')
    
    cursor = conn.cursor(dictionary=True)
    
    if request.method == 'POST':
        fullname = request.form['fullname']
        email = request.form['email']
        mobile = request.form['mobile']
        address = request.form['address']
        college = request.form['college']
        username = request.form['username']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        role = request.form['role']

        if password != confirm_password:
            flash("Passwords do not match!", "danger")
            return redirect(url_for('register'))

        try:
            cursor.execute("""
                INSERT INTO users (fullname, email, mobile, address, college, username, password, role)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (fullname, email, mobile, address, college, username, password, role))
            conn.commit()
            flash('Registration successful! Please login.', 'success')
            return redirect(url_for('login'))

        except mysql.connector.IntegrityError as e:
            flash(f"Error: {e.msg}", "danger")
            return redirect(url_for('register'))
        finally:
            cursor.close()
            conn.close()

    cursor.close()
    conn.close()
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return render_template('login.html')
    
    cursor = conn.cursor(dictionary=True)
    
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        cursor.execute("SELECT * FROM users WHERE username=%s AND password=%s", (username, password))
        user = cursor.fetchone()

        if user:
            session['username'] = user['username']
            session['role'] = user['role']
            session['user_id'] = user['id']
            flash("Login successful!", "success")

            if user['role'] == 'admin':
                return redirect(url_for('admin_dashboard'))
            elif user['role'] == 'instructor':
                return redirect(url_for('instructor_dashboard'))
            else:
                return redirect(url_for('student_dashboard'))
        else:
            flash("Invalid username or password", "danger")

    cursor.close()
    conn.close()
    return render_template('login.html')

@app.route('/content')
def content():
    if 'username' not in session:
        return redirect(url_for('login'))
    return render_template("content.html")

@app.route('/admin_dashboard')
def admin_dashboard():
    if session.get('role') != 'admin':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    return render_template("admin_dashboard.html")

@app.route('/instructor_dashboard')
def instructor_dashboard():
    if session.get('role') != 'instructor':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('login'))
    
    cursor = conn.cursor(dictionary=True)
    username = session['username']
    
    try:
        # Count courses created by instructor
        cursor.execute("SELECT COUNT(*) as course_count FROM courses WHERE instructor_username = %s", (username,))
        course_count = cursor.fetchone()['course_count']
        
        # Count assignments created by instructor
        cursor.execute("SELECT COUNT(*) as assignment_count FROM assignments WHERE instructor_username = %s", (username,))
        assignment_count = cursor.fetchone()['assignment_count']
        
        # Count pending submissions to grade
        cursor.execute("""
            SELECT COUNT(*) as pending_count 
            FROM submissions s 
            JOIN assignments a ON s.assignment_id = a.id 
            WHERE a.instructor_username = %s AND s.marks IS NULL
        """, (username,))
        pending_count = cursor.fetchone()['pending_count']
        
        # Get recent courses
        cursor.execute("SELECT * FROM courses WHERE instructor_username = %s ORDER BY created_at DESC LIMIT 5", (username,))
        recent_courses = cursor.fetchall()
        
        return render_template("instructor_dashboard.html", 
                             course_count=course_count,
                             assignment_count=assignment_count,
                             pending_count=pending_count,
                             recent_courses=recent_courses)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('login'))
    finally:
        cursor.close()
        conn.close()

@app.route('/student_dashboard')
def student_dashboard():
    if session.get('role') != 'student':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('login'))
    
    cursor = conn.cursor(dictionary=True)
    username = session['username']
    
    try:
        # Get student statistics
        cursor.execute("SELECT COUNT(*) as course_count FROM student_courses WHERE student_username = %s", (username,))
        course_count_result = cursor.fetchone()
        course_count = course_count_result['course_count'] if course_count_result else 0
        
        cursor.execute("""
            SELECT COUNT(*) as assignment_count 
            FROM assignments a 
            JOIN student_courses sc ON a.course_id = sc.course_id 
            WHERE sc.student_username = %s
        """, (username,))
        assignment_count_result = cursor.fetchone()
        assignment_count = assignment_count_result['assignment_count'] if assignment_count_result else 0
        
        cursor.execute("""
            SELECT COUNT(*) as submission_count 
            FROM submissions 
            WHERE student_username = %s
        """, (username,))
        submission_count_result = cursor.fetchone()
        submission_count = submission_count_result['submission_count'] if submission_count_result else 0
        
        # Get recent assignments
        cursor.execute("""
            SELECT a.*, c.title as course_title 
            FROM assignments a 
            JOIN student_courses sc ON a.course_id = sc.course_id 
            JOIN courses c ON a.course_id = c.id 
            WHERE sc.student_username = %s 
            ORDER BY a.created_at DESC 
            LIMIT 5
        """, (username,))
        recent_assignments = cursor.fetchall()
        
        return render_template('student_dashboard.html', 
                             course_count=course_count,
                             assignment_count=assignment_count,
                             submission_count=submission_count,
                             recent_assignments=recent_assignments)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('login'))
    finally:
        cursor.close()
        conn.close()

@app.route('/upload-content', methods=['GET', 'POST'])
def upload_material():
    if session.get('role') not in ['admin', 'instructor']:
        flash("Access denied!", "danger")
        return redirect(url_for('login'))

    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return render_template('upload-content.html')
    
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        file = request.files['file']
        uploaded_by = session['username']
        upload_date = datetime.now()

        if file:
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))

            try:
                cursor.execute("""
                    INSERT INTO materials (title, description, file_path, uploaded_by, upload_date)
                    VALUES (%s, %s, %s, %s, %s)
                """, (title, description, filename, uploaded_by, upload_date))
                conn.commit()

                flash('Material uploaded successfully.', 'success')
                return redirect(url_for('upload_material'))
            except mysql.connector.Error as e:
                flash(f"Upload error: {e}", "danger")
            finally:
                cursor.close()
                conn.close()

    cursor.close()
    conn.close()
    return render_template('upload-content.html')

@app.route('/reports')
def reports():
    if session.get('role') != 'admin':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('login'))
    
    cursor = conn.cursor(dictionary=True)
    
    try:
        # Student reports
        cursor.execute("""
            SELECT 
                u.id,
                u.username,
                u.fullname,
                u.email,
                u.college,
                COUNT(DISTINCT m.id) as materials_accessed,
                MAX(m.upload_date) as last_access
            FROM users u
            LEFT JOIN materials m ON 1=1
            WHERE u.role = 'student'
            GROUP BY u.id, u.username, u.fullname, u.email, u.college
            ORDER BY u.fullname
        """)
        student_reports = cursor.fetchall()
        
        # Tutorial/material reports
        cursor.execute("""
            SELECT 
                m.id,
                m.title,
                m.description,
                m.uploaded_by,
                m.upload_date,
                m.file_path,
                (SELECT COUNT(*) FROM users WHERE role = 'student') as total_students,
                (SELECT COUNT(*) FROM users WHERE role = 'student') as accessed_by
            FROM materials m
            ORDER BY m.upload_date DESC
        """)
        tutorial_reports = cursor.fetchall()
        
        # System statistics
        cursor.execute("SELECT COUNT(*) as total FROM users WHERE role = 'student'")
        total_students = cursor.fetchone()['total']
        
        cursor.execute("SELECT COUNT(*) as total FROM users WHERE role = 'instructor'")
        total_instructors = cursor.fetchone()['total']
        
        cursor.execute("SELECT COUNT(*) as total FROM materials")
        total_materials = cursor.fetchone()['total']
        
        cursor.execute("SELECT COUNT(DISTINCT college) as total FROM users")
        total_colleges = cursor.fetchone()['total']
        
        # Get current time for report generation
        now = datetime.now()
        
        return render_template('reports.html', 
                             student_reports=student_reports,
                             tutorial_reports=tutorial_reports,
                             total_students=total_students,
                             total_instructors=total_instructors,
                             total_materials=total_materials,
                             total_colleges=total_colleges,
                             now=now)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('login'))
    finally:
        cursor.close()
        conn.close()

@app.route('/view_Student')
def view_student():
    if session.get('role') != 'admin':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))

    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('login'))
    
    cursor = conn.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT * FROM users WHERE role='student'")
        students = cursor.fetchall()
        return render_template('view_student.html', students=students)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('login'))
    finally:
        cursor.close()
        conn.close()

@app.route('/courses')
def courses():
    if 'username' not in session:
        flash("Please login first.", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('login'))
    
    cursor = conn.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT * FROM materials")
        materials = cursor.fetchall()
        return render_template('courses.html', materials=materials)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('login'))
    finally:
        cursor.close()
        conn.close()

# INSTRUCTOR SPECIFIC ROUTES

@app.route('/instructor/courses')
def instructor_courses():
    if session.get('role') != 'instructor':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('login'))
    
    cursor = conn.cursor(dictionary=True)
    username = session['username']
    
    try:
        cursor.execute("SELECT * FROM courses WHERE instructor_username = %s ORDER BY created_at DESC", (username,))
        courses = cursor.fetchall()
        return render_template('instructor_courses.html', courses=courses)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('login'))
    finally:
        cursor.close()
        conn.close()

@app.route('/instructor/create-course', methods=['GET', 'POST'])
def create_course():
    if session.get('role') != 'instructor':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return render_template('create_course.html')
    
    cursor = conn.cursor(dictionary=True)
    
    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        instructor_username = session['username']
        
        try:
            cursor.execute("""
                INSERT INTO courses (title, description, instructor_username)
                VALUES (%s, %s, %s)
            """, (title, description, instructor_username))
            conn.commit()
            
            flash('Course created successfully!', 'success')
            return redirect(url_for('instructor_courses'))
        except mysql.connector.Error as e:
            flash(f"Error creating course: {e}", "danger")
        finally:
            cursor.close()
            conn.close()
    
    cursor.close()
    conn.close()
    return render_template('create_course.html')

@app.route('/instructor/assignments/<int:course_id>')
def view_assignments(course_id):
    if session.get('role') != 'instructor':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('instructor_courses'))
    
    cursor = conn.cursor(dictionary=True)
    
    try:
        # Verify the course belongs to the instructor
        cursor.execute("SELECT * FROM courses WHERE id = %s AND instructor_username = %s", 
                      (course_id, session['username']))
        course = cursor.fetchone()
        
        if not course:
            flash("Course not found or access denied!", "danger")
            return redirect(url_for('instructor_courses'))
        
        cursor.execute("SELECT * FROM assignments WHERE course_id = %s ORDER BY created_at DESC", (course_id,))
        assignments = cursor.fetchall()
        
        return render_template('instructor_assignments.html', assignments=assignments, course=course)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('instructor_courses'))
    finally:
        cursor.close()
        conn.close()

@app.route('/instructor/create-assignment/<int:course_id>', methods=['GET', 'POST'])
def create_assignment(course_id):
    if session.get('role') != 'instructor':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('instructor_courses'))
    
    cursor = conn.cursor(dictionary=True)
    
    try:
        # Verify the course belongs to the instructor
        cursor.execute("SELECT * FROM courses WHERE id = %s AND instructor_username = %s", 
                      (course_id, session['username']))
        course = cursor.fetchone()
        
        if not course:
            flash("Course not found or access denied!", "danger")
            return redirect(url_for('instructor_courses'))
        
        if request.method == 'POST':
            title = request.form['title']
            description = request.form['description']
            due_date = request.form['due_date']
            max_marks = request.form['max_marks']
            file = request.files.get('file')
            
            filename = None
            if file and file.filename:
                filename = secure_filename(file.filename)
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            cursor.execute("""
                INSERT INTO assignments (title, description, course_id, instructor_username, due_date, max_marks, file_path)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (title, description, course_id, session['username'], due_date, max_marks, filename))
            conn.commit()
            
            flash('Assignment created successfully!', 'success')
            return redirect(url_for('view_assignments', course_id=course_id))
        
        return render_template('create_assignment.html', course=course)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('instructor_courses'))
    finally:
        cursor.close()
        conn.close()

@app.route('/instructor/submissions/<int:assignment_id>')
def view_submissions(assignment_id):
    if session.get('role') != 'instructor':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('instructor_courses'))
    
    cursor = conn.cursor(dictionary=True)
    
    try:
        # Verify the assignment belongs to the instructor
        cursor.execute("""
            SELECT a.*, c.title as course_title 
            FROM assignments a 
            JOIN courses c ON a.course_id = c.id 
            WHERE a.id = %s AND a.instructor_username = %s
        """, (assignment_id, session['username']))
        assignment = cursor.fetchone()
        
        if not assignment:
            flash("Assignment not found or access denied!", "danger")
            return redirect(url_for('instructor_courses'))
        
        cursor.execute("""
            SELECT s.*, u.fullname, u.email 
            FROM submissions s 
            JOIN users u ON s.student_username = u.username 
            WHERE s.assignment_id = %s 
            ORDER BY s.submitted_at DESC
        """, (assignment_id,))
        submissions = cursor.fetchall()
        
        return render_template('instructor_submissions.html', submissions=submissions, assignment=assignment)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('instructor_courses'))
    finally:
        cursor.close()
        conn.close()

@app.route('/instructor/grade-submission/<int:submission_id>', methods=['GET', 'POST'])
def grade_submission(submission_id):
    if session.get('role') != 'instructor':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('instructor_courses'))
    
    cursor = conn.cursor(dictionary=True)
    
    try:
        # Verify the submission belongs to instructor's assignment
        cursor.execute("""
            SELECT s.*, a.title as assignment_title, a.max_marks, u.fullname as student_name
            FROM submissions s
            JOIN assignments a ON s.assignment_id = a.id
            JOIN users u ON s.student_username = u.username
            WHERE s.id = %s AND a.instructor_username = %s
        """, (submission_id, session['username']))
        submission = cursor.fetchone()
        
        if not submission:
            flash("Submission not found or access denied!", "danger")
            return redirect(url_for('instructor_courses'))
        
        if request.method == 'POST':
            marks = request.form['marks']
            feedback = request.form['feedback']
            
            cursor.execute("""
                UPDATE submissions 
                SET marks = %s, feedback = %s 
                WHERE id = %s
            """, (marks, feedback, submission_id))
            conn.commit()
            
            flash('Submission graded successfully!', 'success')
            return redirect(url_for('view_submissions', assignment_id=submission['assignment_id']))
        
        return render_template('grade_submission.html', submission=submission)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('instructor_courses'))
    finally:
        cursor.close()
        conn.close()

# STUDENT SPECIFIC ROUTES

@app.route('/student/courses')
def student_courses():
    if session.get('role') != 'student':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('login'))
    
    cursor = conn.cursor(dictionary=True)
    username = session['username']
    
    try:
        # Get enrolled courses
        cursor.execute("""
            SELECT c.* 
            FROM courses c 
            JOIN student_courses sc ON c.id = sc.course_id 
            WHERE sc.student_username = %s 
            ORDER BY c.title
        """, (username,))
        enrolled_courses = cursor.fetchall()
        
        # Get available courses (not enrolled)
        cursor.execute("""
            SELECT c.* 
            FROM courses c 
            WHERE c.id NOT IN (
                SELECT course_id FROM student_courses WHERE student_username = %s
            )
            ORDER BY c.title
        """, (username,))
        available_courses = cursor.fetchall()
        
        return render_template('student_courses.html', 
                             enrolled_courses=enrolled_courses,
                             available_courses=available_courses)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('login'))
    finally:
        cursor.close()
        conn.close()

@app.route('/student/enroll/<int:course_id>')
def enroll_course(course_id):
    if session.get('role') != 'student':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('student_courses'))
    
    cursor = conn.cursor(dictionary=True)
    username = session['username']
    
    try:
        cursor.execute("""
            INSERT INTO student_courses (student_username, course_id) 
            VALUES (%s, %s)
        """, (username, course_id))
        conn.commit()
        flash('Successfully enrolled in the course!', 'success')
    except mysql.connector.IntegrityError:
        flash('You are already enrolled in this course!', 'warning')
    except mysql.connector.Error as e:
        flash(f"Enrollment error: {e}", "danger")
    finally:
        cursor.close()
        conn.close()
    
    return redirect(url_for('student_courses'))

@app.route('/student/assignments')
def student_assignments():
    if session.get('role') != 'student':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('login'))
    
    cursor = conn.cursor(dictionary=True)
    username = session['username']
    
    try:
        cursor.execute("""
            SELECT a.*, c.title as course_title, 
                   s.marks, s.submitted_at as submission_date,
                   CASE 
                       WHEN s.id IS NOT NULL THEN 'Submitted'
                       WHEN a.due_date < NOW() THEN 'Overdue'
                       ELSE 'Pending'
                   END as status
            FROM assignments a 
            JOIN student_courses sc ON a.course_id = sc.course_id 
            JOIN courses c ON a.course_id = c.id 
            LEFT JOIN submissions s ON a.id = s.assignment_id AND s.student_username = %s
            WHERE sc.student_username = %s 
            ORDER BY a.due_date ASC
        """, (username, username))
        assignments = cursor.fetchall()
        
        return render_template('student_assignments.html', assignments=assignments)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('login'))
    finally:
        cursor.close()
        conn.close()

@app.route('/student/submit-assignment/<int:assignment_id>', methods=['GET', 'POST'])
def submit_assignment(assignment_id):
    if session.get('role') != 'student':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('student_assignments'))
    
    cursor = conn.cursor(dictionary=True)
    username = session['username']
    
    try:
        # Verify the student is enrolled in the course
        cursor.execute("""
            SELECT a.*, c.title as course_title 
            FROM assignments a 
            JOIN student_courses sc ON a.course_id = sc.course_id 
            JOIN courses c ON a.course_id = c.id 
            WHERE a.id = %s AND sc.student_username = %s
        """, (assignment_id, username))
        assignment = cursor.fetchone()
        
        if not assignment:
            flash("Assignment not found or access denied!", "danger")
            return redirect(url_for('student_assignments'))
        
        # Check if already submitted
        cursor.execute("SELECT * FROM submissions WHERE assignment_id = %s AND student_username = %s", 
                      (assignment_id, username))
        existing_submission = cursor.fetchone()
        
        if request.method == 'POST':
            submission_text = request.form.get('submission_text', '')
            file = request.files.get('file')
            
            filename = None
            if file and file.filename:
                filename = secure_filename(file.filename)
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            if existing_submission:
                # Update existing submission
                cursor.execute("""
                    UPDATE submissions 
                    SET submission_text = %s, file_path = %s, submitted_at = NOW() 
                    WHERE assignment_id = %s AND student_username = %s
                """, (submission_text, filename, assignment_id, username))
                flash('Assignment resubmitted successfully!', 'success')
            else:
                # Create new submission
                cursor.execute("""
                    INSERT INTO submissions (assignment_id, student_username, submission_text, file_path)
                    VALUES (%s, %s, %s, %s)
                """, (assignment_id, username, submission_text, filename))
                flash('Assignment submitted successfully!', 'success')
            
            conn.commit()
            return redirect(url_for('student_assignments'))
        
        return render_template('submit_assignment.html', 
                             assignment=assignment, 
                             submission=existing_submission)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('student_assignments'))
    finally:
        cursor.close()
        conn.close()

@app.route('/student/submissions')
def student_submissions():
    if session.get('role') != 'student':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed!", "danger")
        return redirect(url_for('login'))
    
    cursor = conn.cursor(dictionary=True)
    username = session['username']
    
    try:
        cursor.execute("""
            SELECT s.*, a.title as assignment_title, a.max_marks, c.title as course_title
            FROM submissions s 
            JOIN assignments a ON s.assignment_id = a.id 
            JOIN courses c ON a.course_id = c.id 
            WHERE s.student_username = %s 
            ORDER BY s.submitted_at DESC
        """, (username,))
        submissions = cursor.fetchall()
        
        return render_template('student_submissions.html', submissions=submissions)
    except mysql.connector.Error as e:
        flash(f"Database error: {e}", "danger")
        return redirect(url_for('login'))
    finally:
        cursor.close()
        conn.close()

@app.route('/logout')
def logout():
    session.clear()
    return render_template('logout.html')

if __name__ == "__main__":
    app.run(debug=True)