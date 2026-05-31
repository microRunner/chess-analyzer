import os
import json
import base64
import cv2
import requests
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from cv_engine import ChessCVEngine
from chess_logic import ChessGameTracker

app = Flask(__name__, static_folder='static')
CORS(app)

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'temp_uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# 1. SERVE FRONTEND STATIONS
@app.route('/')
def index():
    return send_from_directory(app.static_folder, 'index.html')

@app.route('/static/<path:path>')
def serve_static(path):
    return send_from_directory(app.static_folder, path)

# 2. EXTRACT FIRST FRAME FOR CALIBRATION
def extract_first_frame_ffmpeg(video_path):
    import subprocess
    temp_img_path = video_path + "_first.jpg"
    try:
        cmd = [
            'ffmpeg', '-y', '-i', video_path,
            '-vframes', '1', '-f', 'image2', temp_img_path
        ]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode == 0 and os.path.exists(temp_img_path):
            frame = cv2.imread(temp_img_path)
            os.remove(temp_img_path)
            return True, frame
    except Exception as e:
        print("FFmpeg calibration frame extraction fallback failed:", e)
    if os.path.exists(temp_img_path):
        try:
            os.remove(temp_img_path)
        except OSError:
            pass
    return False, None

@app.route('/api/extract-frame', methods=['POST'])
def extract_frame():
    if 'video' not in request.files:
        return jsonify({'error': 'No video file provided'}), 400
        
    video_file = request.files['video']
    if video_file.filename == '':
        return jsonify({'error': 'Empty filename'}), 400
        
    _, ext = os.path.splitext(video_file.filename)
    if not ext:
        ext = '.mp4'
    video_path = os.path.join(UPLOAD_FOLDER, 'temp_calib_video' + ext)
    video_file.save(video_path)
    
    frame = None
    ret = False
    
    # Try opening via standard OpenCV VideoCapture
    try:
        cap = cv2.VideoCapture(video_path)
        if cap.isOpened():
            ret, frame = cap.read()
        cap.release()
    except Exception as e:
        print("OpenCV VideoCapture failed:", e)
        
    # If OpenCV failed, try robust FFmpeg fallback
    if not ret or frame is None:
        print("OpenCV VideoCapture failed to read. Trying FFmpeg fallback...")
        ret, frame = extract_first_frame_ffmpeg(video_path)
        
    if not ret or frame is None:
        # Clean up file
        try:
            os.remove(video_path)
        except OSError:
            pass
        return jsonify({'error': 'Could not open or read video file. Make sure it is a valid video.'}), 400
        
    height, width, _ = frame.shape
    
    # Encode to base64 JPEG
    _, buffer = cv2.imencode('.jpg', frame)
    jpg_as_text = base64.b64encode(buffer).decode('utf-8')
    
    # Clean up file
    try:
        os.remove(video_path)
    except OSError:
        pass
        
    return jsonify({
        'frame': jpg_as_text,
        'width': width,
        'height': height
    })

# Helper function to get engine evaluation from Lichess Cloud Eval API
def get_engine_evaluation(fen):
    """
    Tries to retrieve a high-fidelity evaluation from Lichess's free Cloud Stockfish API.
    Falls back to a standard material balance evaluation if offline or position is un-evaluated.
    """
    try:
        url = f"https://lichess.org/api/cloud-eval?fen={fen}"
        response = requests.get(url, timeout=1.5)
        if response.status_code == 200:
            data = response.json()
            if 'pvs' in data and len(data['pvs']) > 0:
                pv = data['pvs'][0]
                if 'cp' in pv:
                    score = pv['cp'] / 100.0  # Centipawns to Pawns
                    # Flip score if black to keep consistent white perspective evaluation
                    if 'b' in fen.split(' ')[1]:
                        score = -score
                    return score, "good"
                elif 'mate' in pv:
                    mate = pv['mate']
                    return 99.0 if mate > 0 else -99.0, "brilliant"
    except Exception:
        pass

    # FALLBACK: Static material-balance evaluation
    return calculate_material_evaluation(fen), "good"

def calculate_material_evaluation(fen):
    """Calculates material score from standard white perspective."""
    piece_values = {
        'P': 1.0, 'N': 3.0, 'B': 3.0, 'R': 5.0, 'Q': 9.0,
        'p': -1.0, 'n': -3.0, 'b': -3.0, 'r': -5.0, 'q': -9.0
    }
    board_part = fen.split(' ')[0]
    score = 0.0
    for char in board_part:
        if char in piece_values:
            score += piece_values[char]
    return score

# 3. FULL VIDEO ANALYZER PIPELINE
@app.route('/api/analyze', methods=['POST'])
def analyze_game():
    if 'video' not in request.files or 'corners' not in request.form:
        return jsonify({'error': 'Missing video or calibration corners'}), 400
        
    video_file = request.files['video']
    corners_json = request.form['corners']
    
    try:
        corners_raw = json.loads(corners_json)
        if len(corners_raw) != 4:
            raise ValueError("Must provide exactly 4 corner points.")
        # Convert list of dicts {'x': ..., 'y': ...} to list of coordinate lists [[x, y], ...]
        corners = [[float(pt['x']), float(pt['y'])] for pt in corners_raw]
    except Exception as e:
        return jsonify({'error': f'Invalid corner data: {str(e)}'}), 400

    _, ext = os.path.splitext(video_file.filename)
    if not ext:
        ext = '.mp4'
    video_path = os.path.join(UPLOAD_FOLDER, 'game_video' + ext)
        
    stage = "Saving uploaded video to temporary directory"
    try:
        video_file.save(video_path)
        
        # Open video to get actual frame dimensions as read by the backend
        stage = "Reading video metadata and frame dimensions"
        cap = cv2.VideoCapture(video_path)
        ret, test_frame = cap.read()
        if ret:
            frame_h, frame_w, _ = test_frame.shape
        else:
            frame_w = cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920
            frame_h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080
        cap.release()
        
        # Scale the percentage corners to the actual backend frame dimensions
        stage = "Scaling relative calibration corners to absolute video dimensions"
        absolute_corners = [[pt[0] * frame_w, pt[1] * frame_h] for pt in corners]
        
        # Initialize CV Engine with scaled user-calibrated points
        stage = "Initializing Computer Vision Engine"
        cv_engine = ChessCVEngine(absolute_corners)

        
        # Initialize Chess Game Tracker
        stage = "Initializing Chess Game Tracker"
        tracker = ChessGameTracker()
        
        # Process video to extract stable frame differences
        # Sampling 5 frames per second, checking for 1.0 seconds of static board
        stage = "Processing video frames to detect stable board states"
        detected_states = cv_engine.process_game_video(video_path, fps_sample_rate=5, stability_duration=1.0)

        stage = "Analyzing stable frame changes to deduce legal chess moves"
        moves_payload = []
        blunders = 0
        mistakes = 0
        total_eval_diff = 0.0
        
        prev_eval = 0.0
        
        # Track active moves
        for index, (ts, changes, frame) in enumerate(detected_states):
            # Compress cropped frame image as base64 so frontend can show reference
            _, buffer = cv2.imencode('.jpg', frame)
            frame_base64 = base64.b64encode(buffer).decode('utf-8')
            
            # Attempt to apply move to chess engine state
            success, move_san, fen = tracker.detect_and_apply_move(changes)
            
            if success:
                # Capture move in UCI format (e.g. e2e4)
                move_uci = tracker.move_history[-1].uci()
                
                # Fetch engine evaluations
                score, eval_type = get_engine_evaluation(fen)
                
                # Evaluate blunders/mistakes based on evaluation swing
                # Swing is calculated relative to the previous move's perspective
                eval_diff = abs(score - prev_eval)
                total_eval_diff += eval_diff
                
                if index > 0:
                    if eval_diff > 2.0:
                        eval_type = "blunder"
                        blunders += 1
                    elif eval_diff > 1.0:
                        eval_type = "mistake"
                        mistakes += 1
                    elif eval_diff > 0.5:
                        eval_type = "inaccuracy"
                
                prev_eval = score
                
                moves_payload.append({
                    'index': len(moves_payload),
                    'timestamp': ts,
                    'san': move_san,
                    'uci': move_uci,
                    'fen': fen,
                    'frame': frame_base64,
                    'evaluation': score,
                    'evaluation_type': eval_type
                })
            else:
                # Retain unrecognized/illegal physical moves to show their snapshot for visual debugging
                change_desc = f"? ({','.join(sorted(changes))})" if changes else "? (No square diff)"
                moves_payload.append({
                    'index': len(moves_payload),
                    'timestamp': ts,
                    'san': change_desc,
                    'uci': "",
                    'fen': tracker.get_board_state(),
                    'frame': frame_base64,
                    'evaluation': prev_eval,
                    'evaluation_type': "illegal"
                })
        
        # Calculate overall accuracy rating based on errors
        accuracy = 100.0
        if len(moves_payload) > 0:
            avg_swing = total_eval_diff / len(moves_payload)
            accuracy = max(35.0, min(99.0, 95.0 - (avg_swing * 12.0) - (blunders * 5.0) - (mistakes * 2.0)))
            accuracy = round(accuracy, 1)
            
        # Clean up video
        stage = "Cleaning up temporary video files"
        try:
            os.remove(video_path)
        except OSError:
            pass
            
        return jsonify({
            'moves': moves_payload,
            'total_states_detected': len(detected_states),
            'pgn': tracker.get_pgn(),
            'accuracy': accuracy
        })
        
    except Exception as e:
        import traceback
        print(f"!!! EXCEPTION OCCURRED DURING VIDEO ANALYSIS !!! (Stage: {stage})")
        traceback.print_exc()
        # Clean up video on error
        try:
            os.remove(video_path)
        except OSError:
            pass
        return jsonify({'error': f'Failed at stage "{stage}": {str(e)}'}), 500


if __name__ == '__main__':
    # Run dynamically on PORT environment variable, defaulting to 8080 for web previews
    port = int(os.environ.get('PORT', 8080))
    print(f"Starting Aether Chess server on port {port}...")
    app.run(host='0.0.0.0', port=port, debug=True)

