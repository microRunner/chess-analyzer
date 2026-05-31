import cv2
import numpy as np

class ChessCVEngine:
    def __init__(self, calibration_points):
        """
        Initialize the CV engine with 4 calibration corners.
        `calibration_points` is a list/numpy array of 4 points: [[x1, y1], [x2, y2], [x3, y3], [x4, y4]]
        ordered as Top-Left, Top-Right, Bottom-Right, Bottom-Left.
        """
        self.calib_pts = np.float32(calibration_points)
        # Warp destination is a perfect 800x800 square (each square is 100x100)
        self.dst_pts = np.float32([[0, 0], [800, 0], [800, 800], [0, 800]])
        self.M = cv2.getPerspectiveTransform(self.calib_pts, self.dst_pts)

    def warp_frame(self, frame):
        """Warps the raw camera frame to a top-down 800x800 square."""
        return cv2.warpPerspective(frame, self.M, (800, 800))

    def get_square_coords(self, square_index):
        """
        Returns the pixel bounding box for a given chess square index (0 to 63).
        Index 0 is a1 (bottom-left), index 63 is h8 (top-right) in standard chess representations.
        We'll map chess-analyzer coordinates:
        Row 0 is rank 8 (top), Row 7 is rank 1 (bottom).
        Col 0 is file a (left), Col 7 is file h (right).
        """
        row = square_index // 8
        col = square_index % 8
        
        # Grid square boundaries
        x_start = col * 100
        y_start = row * 100
        return x_start, y_start, 100, 100

    def get_square_name(self, index):
        """Converts an index (0-63) to algebraic notation (e.g. 0 -> a8, 63 -> h1)."""
        file_char = chr(ord('a') + (index % 8))
        rank_char = str(8 - (index // 8))
        return file_char + rank_char

    def preprocess_image(self, warped_frame):
        """Converts frame to grayscale and applies Gaussian blur to reduce noise."""
        gray = cv2.cvtColor(warped_frame, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        return blurred

    def detect_square_changes(self, prev_stable, curr_stable, threshold_factor=1.8):
        """
        Compares two consecutive stable frames to identify squares with major changes.
        Returns a set of square names (e.g. {'e2', 'e4'}).
        """
        prev_gray = self.preprocess_image(prev_stable)
        curr_gray = self.preprocess_image(curr_stable)
        
        # Calculate the absolute difference between the two frames
        diff = cv2.absdiff(prev_gray, curr_gray)
        
        # Measure the mean difference for each of the 64 squares
        square_scores = []
        for i in range(64):
            x, y, w, h = self.get_square_coords(i)
            square_diff = diff[y:y+h, x:x+w]
            score = np.mean(square_diff)  # Mean Absolute Difference (MAD)
            square_scores.append(score)
            
        mean_score = np.mean(square_scores)
        std_score = np.std(square_scores)
        
        # Identify squares that changed significantly above the baseline/average noise
        # A dynamic threshold based on standard deviation prevents shadow/glare false positives
        dynamic_threshold = max(mean_score + threshold_factor * std_score, 8.0)
        
        changed_squares = set()
        for i in range(64):
            if square_scores[i] > dynamic_threshold:
                changed_squares.add(self.get_square_name(i))
                
        return changed_squares

    def process_game_video(self, video_path, fps_sample_rate=5, stability_duration=1.5):
        """
        Analyzes a physical chess game video.
        - fps_sample_rate: number of frames to sample per second
        - stability_duration: minimum seconds a board must be static to be considered stable
        
        Returns a list of tuples: (timestamp_sec, changed_squares_set, stable_frame_image)
        """
        import subprocess
        import glob
        import shutil
        import os

        # Dynamically check if FFmpeg is installed on the host system.
        # If it is, use high-reliability sequential extraction. Otherwise, fall back to OpenCV VideoCapture.
        use_ffmpeg_fallback = shutil.which('ffmpeg') is not None

        if use_ffmpeg_fallback:
            print("Using high-reliability FFmpeg sequential frame extraction...")
            temp_dir = video_path + "_frames"
            os.makedirs(temp_dir, exist_ok=True)
            img_pattern = os.path.join(temp_dir, "frame_%05d.jpg")
            
            cmd = [
                'ffmpeg', '-y', '-i', video_path,
                '-vf', f'fps={fps_sample_rate}',
                '-q:v', '2', img_pattern
            ]
            
            try:
                result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                if result.returncode != 0:
                    raise ValueError(f"FFmpeg failed to extract frames: {result.stderr.decode('utf-8')}")
                
                frame_files = sorted(glob.glob(os.path.join(temp_dir, "frame_*.jpg")))
                print(f"FFmpeg successfully extracted {len(frame_files)} frames at {fps_sample_rate} FPS.")
                
                stable_frames = []
                prev_processed = None
                
                stability_count_target = int(stability_duration * fps_sample_rate)
                stability_counter = 0
                is_stable = True
                
                motion_scores = []
                for idx, f_path in enumerate(frame_files):
                    timestamp = idx / fps_sample_rate
                    frame = cv2.imread(f_path)
                    if frame is None:
                        continue
                    
                    warped = self.warp_frame(frame)
                    processed = self.preprocess_image(warped)
                    
                    if prev_processed is not None:
                        motion_diff = cv2.absdiff(prev_processed, processed)
                        motion_score = np.mean(motion_diff)
                        motion_scores.append(motion_score)
                        
                        # Increased motion threshold from 1.8 to 5.5 to accommodate mobile camera noise & autofocus
                        if motion_score < 5.5:
                            stability_counter += 1
                        else:
                            stability_counter = 0
                            is_stable = False
                            
                        if stability_counter >= stability_count_target and not is_stable:
                            is_stable = True
                            stable_frames.append({
                                'timestamp': timestamp,
                                'frame': warped
                            })
                    else:
                        stable_frames.append({
                            'timestamp': timestamp,
                            'frame': warped
                        })
                        is_stable = True
                        
                    prev_processed = processed
                    
                if motion_scores:
                    print(f"Motion score stats - Min: {min(motion_scores):.2f}, Max: {max(motion_scores):.2f}, Avg: {np.mean(motion_scores):.2f}")
                shutil.rmtree(temp_dir, ignore_errors=True)

                print(f"Stability detection complete: found {len(stable_frames)} stable board states.")
                
                # Compute differences between successive stable board states
                detected_moves = []
                for i in range(1, len(stable_frames)):
                    prev = stable_frames[i-1]['frame']
                    curr = stable_frames[i]['frame']
                    ts = stable_frames[i]['timestamp']
                    
                    changes = self.detect_square_changes(prev, curr)
                    if changes:
                        print(f"Difference detected at {ts:.1f}s: changes detected on squares: {changes}")
                        detected_moves.append((ts, changes, curr))
                        
                print(f"Move extraction complete: successfully deduced {len(detected_moves)} physical moves.")
                return detected_moves
                
            except Exception as e:
                shutil.rmtree(temp_dir, ignore_errors=True)
                raise e


        # Standard OpenCV flow below if VideoCapture works
        cap = cv2.VideoCapture(video_path)
        video_fps = cap.get(cv2.CAP_PROP_FPS)
        if video_fps <= 0:
            video_fps = 30.0  # Fallback to standard 30fps to avoid ZeroDivisionError
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        
        # Calculate frame step based on sampling rate
        frame_step = max(1, int(video_fps / fps_sample_rate))
        
        stable_frames = []
        prev_processed = None
        
        stability_count_target = int(stability_duration * fps_sample_rate)
        stability_counter = 0
        
        is_stable = True
        candidate_stable_frame = None
        
        frame_index = 0
        while cap.isOpened():
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            ret, frame = cap.read()
            if not ret:
                break
                
            timestamp = frame_index / video_fps
            warped = self.warp_frame(frame)
            processed = self.preprocess_image(warped)
            
            if prev_processed is not None:
                # Measure frame-to-frame movement (motion detection)
                motion_diff = cv2.absdiff(prev_processed, processed)
                motion_score = np.mean(motion_diff)
                
                # Increased motion threshold from 1.8 to 5.5 to accommodate mobile camera noise & autofocus
                if motion_score < 5.5:
                    stability_counter += 1
                else:
                    stability_counter = 0
                    is_stable = False
                
                # If stable for target duration, capture the state
                if stability_counter >= stability_count_target and not is_stable:
                    is_stable = True
                    # This frame is officially stable!
                    stable_frames.append({
                        'timestamp': timestamp,
                        'frame': warped
                    })
            else:
                # First frame is always assumed to be our initial stable state
                stable_frames.append({
                    'timestamp': timestamp,
                    'frame': warped
                })
                is_stable = True
                
            prev_processed = processed
            frame_index += frame_step
            if frame_index >= total_frames:
                break
                
        cap.release()
        
        # Compute differences between successive stable board states
        detected_moves = []
        for i in range(1, len(stable_frames)):
            prev = stable_frames[i-1]['frame']
            curr = stable_frames[i]['frame']
            ts = stable_frames[i]['timestamp']
            
            changes = self.detect_square_changes(prev, curr)
            if changes:
                detected_moves.append((ts, changes, curr))
                
        return detected_moves
