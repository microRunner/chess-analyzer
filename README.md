# 🌌 AETHER CHESS // Physical Chess Analyzer & Digitizer

Aether Chess is a lightweight, high-fidelity physical board digitizer and post-game analysis tool. It allows you to record chess games played on a physical chess set (like your wooden Staunton ebonized set) with a standard smartphone camera mounted at a slight angle, then automatically reconstructs the game positions, generates a digital PGN, and evaluates the moves for blunders.

---

## ✨ Features & Highlights

*   **📐 4-Corner Homography Calibration**: Solve camera perspective skew easily. By clicking the 4 corners of the board once during upload, OpenCV warps the board into a perfectly flat 8-x-8 top-down digital grid.
*   **🖐️ Intelligent Stable-Frame Detection**: Automatically filters out hands, shadows, and piece movements by tracking frame-by-frame pixel differences. The system only registers states when the board is completely static.
*   **🧩 Difference-Based Move Deduction**: Grid-level color and intensity difference comparisons reveal exactly which physical squares changed between turns, completely avoiding the need for fragile neural network training.
*   **⚖️ Double-Engine Validation & Analysis**:
    *   **Logic Engine**: `python-chess` tracks legal moves, castling rights, and en-passant to filter out visual noise or illegal captures.
    *   **Evaluation Engine**: Integrates Lichess's completely free Cloud Stockfish API, falling back to a robust material balance calculation if offline, to highlight Blunders, Mistakes, and Inaccuracies!
*   **💎 Glassmorphic Dark-Mode UI**: A premium, responsive interface featuring dynamic evaluation bars, keyboard arrow navigation, chronological move logs, and side-by-side physical camera snapshot comparisons.

---

## 🛠️ Technology Stack

*   **Backend**: Flask (Python), OpenCV, NumPy, `python-chess`, Requests
*   **Frontend**: Vanilla HTML5, CSS3 (Frosted Glassmorphism, Responsive Grid), ES6+ Javascript (SVG FEN Parser, Canvas Calibration)
*   **Data Formats**: UCI (Universal Chess Interface), SAN (Standard Algebraic Notation), FEN (Forsyth-Edwards Notation), PGN (Portable Game Notation)

---

## ⚙️ Setup & Installation

### 1. Install Dependencies
Make sure you have Python 3.8+ installed. Navigate to the project root directory and run:
```bash
pip install -r requirements.txt
```

### 2. Start the Application
Launch the Flask development server:
```bash
python app.py
```

### 3. Open in Browser
Open your preferred browser and navigate to:
```
http://localhost:8080
```

---

## 📖 How to Record & Analyze Your Games

Follow these recording tips to get near 100% accuracy:

### 1. The Physical Setup
*   **Camera Placement**: Mount your phone at a slight angle (e.g., on a tripod or stand at the side of the table) showing the entire chessboard. Make sure all 4 outer corners of the board are visible.
*   **Lighting**: Ensure uniform lighting to minimize dark shadows or extreme glare on glossy wooden boards.
*   **Starting Setup**: Always start the video with the board in its standard, initial starting position (White on ranks 1 & 2, Black on ranks 7 & 8).

### 2. Playing the Game
*   **The 1.5-Second Rule**: After making a move, **remove your hands completely from the board and keep it clear for at least 1.5 seconds**. This allows the CV stable-frame detector to mark the move as "static" and finalized before you or your son make the next move.
*   **Uninterrupted Play**: Play naturally! No need to click any buttons on your phone during play.

### 3. Digitizing the Game
1.  **Upload**: Select the recorded `.mp4` or `.webm` file in the web app.
2.  **Calibrate**: The app will display the first frame of your video. Click on the **4 outer corners of the chessboard** in this sequence:
    *   **Point 1**: Top-Left Corner
    *   **Point 2**: Top-Right Corner
    *   **Point 3**: Bottom-Right Corner
    *   **Point 4**: Bottom-Left Corner
3.  **Digitize**: Click the **"Begin Digitization"** button. The backend will parse the frame sequences.
4.  **Review & Export**:
    *   Navigate through the game using **Left / Right keyboard arrow keys** or the playback control buttons.
    *   Compare the digital board side-by-side with the physical camera snapshots shown at the bottom-right.
    *   Review blunders highlighted in red/orange.
    *   Click **"Export PGN"** to download the game file and easily upload it to Lichess or Chess.com for detailed study!
