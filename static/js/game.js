const canvas = document.getElementById('gameCanvas');
const ctx = canvas.getContext('2d');
const questionEl = document.getElementById('question-text');
const scoreEl = document.getElementById('score-val');
const timerEl = document.getElementById('timer-val');
const overlay = document.getElementById('overlay');
const statusMsg = document.getElementById('status-msg');

// Game State
let gameData = [];
let currentQIndex = 0;
let score = 0;
let timeLeft = 30;
let gameActive = false;
let asteroids = [];
let timerInterval;
let mouseX = window.innerWidth / 2;

/**
 * 1. FULL SCREEN & DYNAMIC RESIZING
 */
function resizeCanvas() {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
    if (player) player.y = canvas.height - 80; 
}

window.addEventListener('resize', resizeCanvas);

/**
 * 2. CLASSES
 */
class Ship {
    constructor() {
        this.width = 60;
        this.height = 40;
        this.y = canvas.height - 80;
    }

    draw() {
        ctx.fillStyle = "#00ffcc";
        ctx.shadowBlur = 15;
        ctx.shadowColor = "#00ffcc";
        ctx.beginPath();
        ctx.moveTo(mouseX, this.y);
        ctx.lineTo(mouseX - this.width / 2, this.y + this.height);
        ctx.lineTo(mouseX + this.width / 2, this.y + this.height);
        ctx.closePath();
        ctx.fill();
        ctx.shadowBlur = 0; 
    }
}

const player = new Ship();

class Asteroid {
    constructor(label, text, x) {
        this.label = label;
        this.text = text;
        this.x = x;
        this.y = -100;
        this.speed = 0.7; // Slightly faster for full screen
        this.radius = 70; 
    }

    draw() {
        ctx.beginPath();
        ctx.arc(this.x, this.y, this.radius, 0, Math.PI * 2);
        ctx.fillStyle = "#1a1a1a";
        ctx.fill();
        ctx.strokeStyle = "#00ffcc";
        ctx.lineWidth = 3;
        ctx.stroke();

        ctx.fillStyle = "#00ffcc";
        ctx.font = "bold 24px Courier New";
        ctx.textAlign = "center";
        ctx.fillText(this.label, this.x, this.y - 15);
        
        ctx.fillStyle = "#ffffff";
        ctx.font = "14px Arial";
        this.wrapText(this.text, this.x, this.y + 10, 110, 16);
    }

    wrapText(text, x, y, maxWidth, lineHeight) {
        const words = text.split(' ');
        let line = '';
        for(let n = 0; n < words.length; n++) {
            let testLine = line + words[n] + ' ';
            if (ctx.measureText(testLine).width > maxWidth && n > 0) {
                ctx.fillText(line, x, y);
                line = words[n] + ' ';
                y += lineHeight;
            } else {
                line = testLine;
            }
        }
        ctx.fillText(line, x, y);
    }

    update() {
        this.y += this.speed;
    }
}

/**
 * 3. CORE GAME LOGIC
 */
async function startGame() {
    try {
        const response = await fetch('/get_game_data'); 
        const rawData = await response.json();
        gameData = rawData.questions;

        overlay.style.display = 'none';
        
        // Reset Progress on Start
        score = 0;
        currentQIndex = 0;
        scoreEl.innerText = score;
        
        gameActive = true;
        resizeCanvas();
        loadQuestion();
        gameLoop();
    } catch (e) {
        console.error("Failed to load game data:", e);
    }
}

function loadQuestion() {
    if (currentQIndex >= gameData.length) {
        endGame("MISSION SUCCESS!");
        return;
    }

    asteroids = [];
    timeLeft = 30; 
    timerEl.innerText = timeLeft;
    
    const q = gameData[currentQIndex];
    questionEl.innerText = (currentQIndex + 1) + ". " + q.question;
    
    const labels = ['A', 'B', 'C', 'D'];
    const spacing = canvas.width / 5; 

    labels.forEach((lab, index) => {
        asteroids.push(new Asteroid(lab, q.options[lab], spacing * (index + 1)));
    });

    clearInterval(timerInterval);
    timerInterval = setInterval(updateTimer, 1000);
}

function updateTimer() {
    if (!gameActive) return;
    timeLeft--;
    timerEl.innerText = timeLeft;
    if (timeLeft <= 0) endGame("OUT OF TIME!");
}

/**
 * 4. INPUT HANDLING
 */
canvas.addEventListener('mousemove', (e) => {
    const rect = canvas.getBoundingClientRect();
    mouseX = e.clientX - rect.left;
});

// Click to destroy (Answering)
canvas.addEventListener('mousedown', (e) => {
    if (!gameActive) return;

    const rect = canvas.getBoundingClientRect();
    const clickX = e.clientX - rect.left;
    const clickY = e.clientY - rect.top;

    asteroids.forEach(ast => {
        const dist = Math.sqrt((clickX - ast.x)**2 + (clickY - ast.y)**2);
        if (dist < ast.radius) {
            checkAnswer(ast.label);
        }
    });
});

/**
 * 5. FEEDBACK LOGIC
 */
async function checkAnswer(selectedLabel) {
    const correct = gameData[currentQIndex].correct_answer;
    let status = "";

    if (selectedLabel === correct) {
        status = "correct";
        score += 10;
        scoreEl.innerText = score;
        currentQIndex++;
        loadQuestion();
    } else {
        status = "wrong";
        endGame("WRONG TARGET! MISSION FAILED.");
    }

    fetch('/send_arduino_feedback', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: status })
    });
}

/**
 * 6. ANIMATION LOOP
 */
function gameLoop() {
    if (!gameActive) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    player.draw();

    // Position reporting for Flask/Arduino
    const canvasRect = canvas.getBoundingClientRect();
    const asteroidPositions = asteroids.map(ast => ({
        label: ast.label,
        screenX: window.screenX + canvasRect.left + ast.x,
        screenY: window.screenY + (window.outerHeight - window.innerHeight) + canvasRect.top + ast.y,
        radius: ast.radius
    }));

    fetch('/update_asteroid_positions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ asteroids: asteroidPositions })
    }).catch(() => {});

    asteroids.forEach((ast) => {
        ast.update();
        ast.draw();
        
        // SHIP HITS ASTEROID = INSTANT LOSS
        const dist = Math.sqrt((mouseX - ast.x)**2 + (player.y - ast.y)**2);
        if (dist < ast.radius + 15) { 
            // Send 'wrong' pulse to Arduino on collision
            fetch('/send_arduino_feedback', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ status: "wrong" })
            });
            endGame("SHIP DESTROYED! MISSION FAILED.");
        }

        if (ast.y > canvas.height + ast.radius) {
            endGame("EARTH IMPACTED!");
        }
    });

    requestAnimationFrame(gameLoop);
}

function endGame(msg) {
    gameActive = false;
    clearInterval(timerInterval);
    
    // Reset Data
    score = 0;
    currentQIndex = 0;
    scoreEl.innerText = score;
    
    overlay.style.display = 'block';
    statusMsg.innerText = msg;
}

resizeCanvas();