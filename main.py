from flask import Flask,jsonify, render_template, request, redirect, url_for, session
from dotenv import load_dotenv
import os
import json
import serial
import time
import pyautogui
from werkzeug.utils import secure_filename
from openai import OpenAI
from google import genai
import base64
import threading
from pypdf import PdfReader
load_dotenv()
app = Flask(__name__,template_folder="templates")
app.config['UPLOAD_FOLDER'] = 'uploads/'
client = OpenAI(api_key = os.getenv("OPENAI_API_KEY"))
app.secret_key = 'your_very_secret_key_here'

ser =  serial.Serial('/dev/cu.usbmodem11201', 9600, timeout=1)

x=0
current_asteroids = []

@app.route('/update_asteroid_positions', methods=['POST'])
def update_positions():
    global current_asteroids
    data = request.json
    current_asteroids = data.get('asteroids', [])
    return jsonify({"status": "updated"}), 200

@app.route('/send_arduino_feedback', methods=['POST'])
def send_arduino_feedback():
    data = request.json
    status = data.get('status')
    
    if ser and ser.is_open:
        if status == 'correct':
            ser.write(b'HIT')  # Send 'C' for Correct
        elif status == 'wrong':
            ser.write(b'MISS')  # Send 'W' for Wrong
            
    return jsonify({"status": "signal_sent"}), 200
@app.route('/game_start_signal', methods=['POST'])
def game_start_signal():
    if ser and ser.is_open:
        ser.write(b'time')
        ser.write(b'TIMER:')
          # Send 'S' for Start
        print("Mission Started: Signal sent to Arduino")
    return jsonify({"status": "mission_initiated"}), 200
def read_arduino():
    global x
    
    if ser.in_waiting > 0:
        try:
            line = ser.readline().decode("utf-8").strip()
            
            # 1. Handle Movement (Fixing your x variable)
            if "LEFT" in line:
                x -= 15
                pyautogui.moveTo(x, 500) # Move along a fixed Y line
            elif "RIGHT" in line:
                x += 15
                
                
                pyautogui.moveTo(x, 500)

            # 2. Handle Clicking the nearest asteroid
            elif "CLICK" in line:
                y = 1000
                while y > 80:
                    pyautogui.click(x=x,y=y)
                    y-=40

        except Exception as e:
            print(f"Error: {e}")

def arduino_loop():
    """Infinite loop to run in a separate thread."""
    while True:
        read_arduino()
        # Small sleep to prevent CPU spiking
        time.sleep(0.01)

@app.route("/", methods=['GET', 'POST'])
def home():
    if request.method == 'POST':
        person = request.form.get('person')
        name = request.form.get('name')
        session['person'] = person
        session['name'] = name
        if session['person'] == "student":
            return render_template('student.html')
        elif session['person'] == "teacher":
            return render_template('teacher.html')
    return render_template('index.html')
@app.route('/creategame',methods = ['GET','POST'])
def creategame():
    if request.method == 'POST':
        topic = request.form.get('topic')
        prompt = f"Act as an educational content generator. Create a JSON object containing exactly 10 multiple-choice questions about the topic: \"{topic}\". Each question must follow this exact dictionary structure: {{ \"question\": \"The clear and concise question text\", \"options\": {{ \"A\": \"First option\", \"B\": \"Second option\", \"C\": \"Third option\", \"D\": \"Fourth option\" }}, \"correct_answer\": \"A\", \"explanation\": \"A brief sentence explaining why the answer is correct.\" }} CRITICAL CONSTRAINTS: 1. The \"correct_answer\" value MUST be a single uppercase letter (A, B, C, or D). 2. The \"correct_answer\" MUST match one of the keys in the \"options\" dictionary. 3. Do not include any markdown formatting (like ```json) or introductory text. Return ONLY the raw JSON string. 4. Ensure the JSON is valid and can be parsed by a standard JSON library. Output Format: {{\"questions\": [ ... ]}}"
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}]
        )
        session['game'] = response.choices[0].message.content

        return redirect(url_for('spaceinvaders'))
    return render_template('student.html')

@app.route('/playspace')
def spaceinvaders():
    return render_template('spaceinvaders.html')

@app.route('/get_game_data')
def get_game_data():
    game_str = session.get('game')
    if game_str:
        # Step 1: Clean any AI markdown fluff
        clean_json = game_str.replace("```json", "").replace("```", "").strip()
        # Step 2: Convert the string into a real Python dictionary
        game_dict = json.loads(clean_json) 
        # Step 3: Send it as a proper JSON object to the frontend
        return jsonify(game_dict)
    return jsonify({"error": "No game data found"}), 404

@app.route('/testcreation', methods=['POST'])
def createtest():
    try:
        amount = request.form.get('amount', 1)
        file = request.files.get('file')
        
        if not file or file.filename == '':
            return jsonify({"error": "No file selected"}), 400
        
        # Save file
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        # Extract Text
        full_text = ""
        if filename.lower().endswith('.pdf'):
            with open(filepath, 'rb') as f:
                reader = PdfReader(f)
                for page in reader.pages:
                    full_text += page.extract_text() or ""
        else:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                full_text = f.read()

        if not full_text.strip():
            return jsonify({"error": "Could not read text from this file"}), 400

        # OpenAI Call
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": f"Create {amount} of unique mock tests based on this:\n\n{full_text} , make sure all the tests are the same difficulty but not the same problems. ALSO STRICTLY MAKE SURE THAT YOU ONLY MAKE {amount} amount of tests"}]
        )
        
        # Save to session and return SUCCESS
        session['test'] = response.choices[0].message.content
        return jsonify({"status": "success"}) # Handled by the JS below

    except Exception as e:
        print(f"Error: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/get_test_data')
def get_test_data():
    test_str = session.get('test')
    if test_str:
        return jsonify({"content": test_str})
    return jsonify({"error": "No data"}), 404

@app.route('/tests')
def show_tests():
    return render_template('tests.html')
    



if __name__ == "__main__":
    thread = threading.Thread(target=arduino_loop, daemon=True)
    thread.start()
    app.run(debug = True, port=8080)
