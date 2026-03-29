const canvas = document.getElementById('gameCanvas');
const ctx = canvas.getContext('2d');
const questionEl = document.getElementById('question-text');
const scoreEl = document.getElementById('score-val');
const timerEl = document.getElementById('timer-val');
const overlay = document.getElementById('overlay');
const statusMsg = document.getElementById('status-msg');

canvas.width = 800;
canvas.height = 600;

let gameData = [];
let currentQIndex = 0;
let score = 0;
let timeLeft = 30;
let gameActive = false;
let asteroids = [];
let timerInterval;
let mouseX = canvas.width / 2;

// Player Ship Class
class Ship {
    constructor() {
        this.width = 60;
        this.height = 40;
        this.y = canvas.height - 70; // Locked Y position
    }

    draw() {
        ctx.fillStyle = "#00ffcc";
        ctx.beginPath();
        ctx.moveTo(mouseX, this.y);
        ctx.lineTo(mouseX - this.width/2, this.y + this.height);
        ctx.lineTo(mouseX + this.width/2, this.y + this.height);
        ctx.closePath();
        ctx.fill();
        ctx.shadowBlur = 15;
        ctx.shadowColor = "#00ffcc";
    }
}

const player = new Ship();

class Asteroid {
    constructor(label, text, x) {
        this.label = label;
        this.text = text;
        this.x = x;
        this.y = -80;
        this.speed = 0.8; 
        this.radius = 65; 
    }

    draw() {
        ctx.shadowBlur = 0; 
        ctx.beginPath();
        ctx.arc(this.x, this.y, this.radius, 0, Math.PI * 2);
        ctx.fillStyle = "#333";
        ctx.fill();
        ctx.strokeStyle = "#00ffcc";
        ctx.lineWidth = 2;
        ctx.stroke();

        ctx.fillStyle = "#fff";
        ctx.font = "bold 16px Arial";
        ctx.textAlign = "center";
        ctx.fillText(this.label, this.x, this.y - 10);
        
        ctx.font = "12px Arial";
        const words = this.text.split(' ');
        let line = '';
        let yOffset = 10;
        for(let n = 0; n < words.length; n++) {
            let testLine = line + words[n] + ' ';
            if (testLine.length > 12) {
                ctx.fillText(line, this.x, this.y + yOffset);
                line = words[n] + ' ';
                yOffset += 15;
            } else {
                line = testLine;
            }
        }
        ctx.fillText(line, this.x, this.y + yOffset);
    }

    update() {
        this.y += this.speed;
    }
}

async function startGame() {
    const response = await fetch('/get_game_data'); 
    const rawData = await response.json();
    const parsedData = typeof rawData === 'string' ? JSON.parse(rawData) : rawData;
    gameData = parsedData.questions;

    overlay.style.display = 'none';
    score = 0;
    currentQIndex = 0;
    gameActive = true;
    loadQuestion();
    gameLoop();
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
    labels.forEach((lab, index) => {
        asteroids.push(new Asteroid(lab, q.options[lab], 100 + (index * 200)));
    });

    clearInterval(timerInterval);
    timerInterval = setInterval(updateTimer, 1000);
}

function updateTimer() {
    if (!gameActive) return;
    timeLeft--;
    timerEl.innerText = timeLeft;
    if (timeLeft <= 0) {
        endGame("OUT OF TIME!");
    }
}

canvas.addEventListener('mousemove', (e) => {
    const rect = canvas.getBoundingClientRect();
    mouseX = e.clientX - rect.left;
});

function gameLoop() {
    if (!gameActive) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    player.draw();

    // Get the current position of the canvas on the actual monitor
    const canvasRect = canvas.getBoundingClientRect();
    
    // Create the data package for Python
    const asteroidPositions = asteroids.map(ast => ({
        label: ast.label,
        // Calculate Screen X/Y: (Canvas Offset on Screen) + (Object Position in Canvas)
        screenX: window.screenX + canvasRect.left + ast.x,
        screenY: window.screenY + (window.outerHeight - window.innerHeight) + canvasRect.top + ast.y,
        radius: ast.radius
    }));

    // Send asteroid positions to Python backend
    fetch('/update_asteroid_positions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            asteroids: asteroidPositions
        })
    }).catch(err => {}); // Silent catch to avoid console spam

    asteroids.forEach(ast => {
        ast.update();
        ast.draw();
        
        const dist = Math.sqrt((mouseX - ast.x)**2 + (player.y - ast.y)**2);
        if (dist < ast.radius + 20) {
            checkAnswer(ast.label);
        }

        if (ast.y > canvas.height + ast.radius) {
            endGame("EARTH IMPACTED!");
        }
    });

    requestAnimationFrame(gameLoop);
}

function checkAnswer(selected) {
    const correct = gameData[currentQIndex].correct_answer;
    if (selected === correct) {
        score += 10;
        scoreEl.innerText = score;
        currentQIndex++;
        loadQuestion();
    } else {
        endGame("WRONG TARGET! MISSION FAILED.");
    }
}

function endGame(msg) {
    gameActive = false;
    clearInterval(timerInterval);
    overlay.style.display = 'block';
    statusMsg.innerText = msg;
}