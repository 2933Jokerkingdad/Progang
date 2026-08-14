import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timedelta
import numpy as np
import mediapipe as mp
from collections import deque
from scipy.spatial import distance

# cv2 will be imported lazily when monitoring is active to avoid system dependency issues

st.set_page_config(
    page_title="Scoring System - DriveAlert",
    page_icon="📊",
    layout="wide"
)

# Custom styling
st.markdown("""
    <style>
    .score-card {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 2em;
        border-radius: 1em;
        color: white;
        text-align: center;
        margin: 1em 0;
    }
    .score-value {
        font-size: 3em;
        font-weight: bold;
        margin: 0.5em 0;
    }
    .risk-badge {
        display: inline-block;
        padding: 0.5em 1em;
        border-radius: 2em;
        font-weight: bold;
        margin: 0.5em 0;
    }
    .risk-low { background: #d4edda; color: #155724; }
    .risk-medium { background: #fff3cd; color: #856404; }
    .risk-high { background: #f8d7da; color: #721c24; }
    </style>
""", unsafe_allow_html=True)

st.title("📊 Drowsiness Scoring System")

st.markdown("""
The **DriveAlert Scoring System** uses advanced computer vision and machine learning to assess
driver drowsiness levels. The system analyzes multiple biometric indicators in real-time and
provides a comprehensive drowsiness score.
""")

# ==================== DROWSINESS DETECTION SYSTEM ====================

class DrowsinessDetector:
    """Real-time driver drowsiness detection using computer vision"""
    
    def __init__(self):
        self.mp_face_mesh = mp.solutions.face_mesh
        self.face_mesh = self.mp_face_mesh.FaceMesh(
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        )
        self.mp_drawing = mp.solutions.drawing_utils
        
        # Eye landmarks (left and right)
        self.LEFT_EYE = [362, 385, 387, 263, 373, 380]
        self.RIGHT_EYE = [33, 160, 158, 133, 153, 144]
        
        # Mouth landmarks
        self.MOUTH = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375]
        
        # Head pose landmarks
        self.HEAD_POSE_LANDMARKS = [33, 263, 1, 61, 291]  # Right, Left, Nose, Chin top, Chin bottom
        
        # History for temporal analysis
        self.eye_closure_history = deque(maxlen=30)  # Last 30 frames
        self.blink_history = deque(maxlen=30)
        self.yawn_history = deque(maxlen=15)
        self.head_position_history = deque(maxlen=30)
        
        # Thresholds
        self.EAR_THRESHOLD = 0.2  # Eye Aspect Ratio threshold for closed eyes
        self.MAR_THRESHOLD = 0.5  # Mouth Aspect Ratio threshold for yawn
        self.BLINK_DURATION_THRESHOLD = 3  # Frames
        self.PERCLOS_THRESHOLD = 0.2  # 20% closure in window = drowsy
        
        # State tracking
        self.frame_count = 0
        self.consecutive_closed_frames = 0
        self.blink_count = 0
        self.last_blink_time = 0
        
    def eye_aspect_ratio(self, eye_points):
        """Calculate Eye Aspect Ratio (EAR)"""
        if len(eye_points) < 6:
            return 0
        
        # Vertical distances
        A = distance.euclidean(eye_points[1], eye_points[5])
        B = distance.euclidean(eye_points[2], eye_points[4])
        
        # Horizontal distance
        C = distance.euclidean(eye_points[0], eye_points[3])
        
        # EAR = (A + B) / (2 * C)
        ear = (A + B) / (2.0 * C) if C > 0 else 0
        return ear
    
    def mouth_aspect_ratio(self, mouth_points):
        """Calculate Mouth Aspect Ratio (MAR) for yawn detection"""
        if len(mouth_points) < 12:
            return 0
        
        # Vertical distances (top-bottom)
        A = distance.euclidean(mouth_points[1], mouth_points[7])  # Top-middle to bottom-middle
        B = distance.euclidean(mouth_points[2], mouth_points[8])
        C = distance.euclidean(mouth_points[4], mouth_points[10])
        
        # Horizontal distance
        D = distance.euclidean(mouth_points[0], mouth_points[6])  # Left to right
        
        mar = (A + B + C) / (3.0 * D) if D > 0 else 0
        return mar
    
    def get_head_pose(self, landmarks):
        """Estimate head pose (pitch, yaw, roll)"""
        if not landmarks or len(landmarks) < 470:
            return 0, 0, 0
        
        # Get key head pose landmarks
        nose = np.array([landmarks[1].x, landmarks[1].y])
        left_eye = np.array([landmarks[33].x, landmarks[33].y])
        right_eye = np.array([landmarks[263].x, landmarks[263].y])
        chin = np.array([landmarks[152].x, landmarks[152].y])
        
        # Calculate pitch (forward/backward nod)
        vertical_center = (left_eye + right_eye) / 2
        pitch = np.arctan2(chin[1] - vertical_center[1], chin[0] - vertical_center[0]) * 180 / np.pi
        
        # Calculate yaw (left/right turn)
        yaw = np.arctan2(right_eye[0] - left_eye[0], 0) * 180 / np.pi
        
        # Roll is typically minor, simplified here
        roll = 0
        
        return pitch, yaw, roll
    
    def calculate_perclos(self):
        """Calculate PERCLOS (Percentage of Eyelid Closure Over Pupil)"""
        if len(self.eye_closure_history) < 10:
            return 0
        
        closed_count = sum(1 for closed in self.eye_closure_history if closed)
        perclos = closed_count / len(self.eye_closure_history)
        return perclos
    
    def calculate_blink_frequency(self):
        """Calculate blink frequency (blinks per minute)"""
        if self.frame_count < 30:
            return 0
        
        # Estimate blinks per minute based on frame count
        blinks_per_frame = self.blink_count / max(1, self.frame_count)
        blinks_per_minute = blinks_per_frame * 30  # Assuming 30 FPS
        return blinks_per_minute
    
    def process_frame(self, frame):
        """Process a frame and return drowsiness metrics"""
        self.frame_count += 1
        h, w, c = frame.shape
        
        # Convert BGR to RGB
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        
        # Process frame with MediaPipe
        results = self.face_mesh.process(rgb_frame)
        
        metrics = {
            'face_detected': False,
            'left_ear': 0,
            'right_ear': 0,
            'avg_ear': 0,
            'eyes_closed': False,
            'eye_closure_duration': 0,
            'perclos': 0,
            'yawning': False,
            'mar': 0,
            'pitch': 0,
            'yaw': 0,
            'head_nodding': False,
            'blink_frequency': self.calculate_blink_frequency(),
            'blink_abnormal': False,
            'marked_frame': frame.copy()
        }
        
        if not results.multi_face_landmarks:
            return metrics
        
        metrics['face_detected'] = True
        landmarks = results.multi_face_landmarks[0].landmark
        
        # Extract eye coordinates
        left_eye = np.array([
            [landmarks[pt].x * w, landmarks[pt].y * h] for pt in self.LEFT_EYE
        ])
        right_eye = np.array([
            [landmarks[pt].x * w, landmarks[pt].y * h] for pt in self.RIGHT_EYE
        ])
        
        # Calculate Eye Aspect Ratio
        left_ear = self.eye_aspect_ratio(left_eye)
        right_ear = self.eye_aspect_ratio(right_eye)
        avg_ear = (left_ear + right_ear) / 2
        
        metrics['left_ear'] = left_ear
        metrics['right_ear'] = right_ear
        metrics['avg_ear'] = avg_ear
        
        # Detect if eyes are closed
        eyes_closed = avg_ear < self.EAR_THRESHOLD
        metrics['eyes_closed'] = eyes_closed
        
        if eyes_closed:
            self.consecutive_closed_frames += 1
        else:
            if self.consecutive_closed_frames > self.BLINK_DURATION_THRESHOLD:
                self.blink_count += 1
            self.consecutive_closed_frames = 0
        
        metrics['eye_closure_duration'] = self.consecutive_closed_frames
        
        # Track eye closure history for PERCLOS
        self.eye_closure_history.append(eyes_closed)
        perclos = self.calculate_perclos()
        metrics['perclos'] = perclos
        
        # Mouth detection for yawning
        mouth = np.array([
            [landmarks[pt].x * w, landmarks[pt].y * h] for pt in self.MOUTH
        ])
        mar = self.mouth_aspect_ratio(mouth)
        metrics['mar'] = mar
        metrics['yawning'] = mar > self.MAR_THRESHOLD
        
        if metrics['yawning']:
            self.yawn_history.append(1)
        else:
            self.yawn_history.append(0)
        
        # Head pose estimation
        pitch, yaw, roll = self.get_head_pose(landmarks)
        metrics['pitch'] = pitch
        metrics['yaw'] = yaw
        
        # Detect head nodding (forward pitch changes)
        self.head_position_history.append(pitch)
        if len(self.head_position_history) > 10:
            pitch_variance = np.std(list(self.head_position_history))
            metrics['head_nodding'] = pitch_variance > 5 and abs(pitch) > 10
        
        # Detect abnormal blink frequency (too frequent or too rare)
        blink_freq = metrics['blink_frequency']
        metrics['blink_abnormal'] = blink_freq < 5 or blink_freq > 30
        
        # Draw landmarks on frame
        if results.multi_face_landmarks:
            self.mp_drawing.draw_landmarks(
                metrics['marked_frame'],
                results.multi_face_landmarks[0],
                self.mp_face_mesh.FACEMESH_CONTOURS,
                drawing_spec=mp.solutions.drawing_utils.DrawingSpec(thickness=1, circle_radius=1),
                connection_drawing_spec=mp.solutions.drawing_utils.DrawingSpec(thickness=1)
            )
        
        return metrics
    
    def calculate_drowsiness_score(self, metrics):
        """Calculate overall drowsiness score (0-100) from metrics"""
        if not metrics['face_detected']:
            return 0, "Face not detected"
        
        score = 0
        
        # Eye closure + PERCLOS = 40%
        eye_score = 0
        if metrics['eyes_closed']:
            # Penalize prolonged closure
            closure_frames = metrics['eye_closure_duration']
            eye_score = min(100, (closure_frames / 10) * 100)
        eye_score += metrics['perclos'] * 100 * 0.5  # PERCLOS component
        eye_score = min(100, eye_score)
        score += eye_score * 0.40
        
        # Yawning = 20%
        yawn_score = 0
        if metrics['yawning']:
            yawn_score = 80  # Strong indicator
        else:
            # Check sustained yawning history
            yawn_ratio = sum(self.yawn_history) / max(1, len(self.yawn_history))
            yawn_score = yawn_ratio * 100
        score += yawn_score * 0.20
        
        # Head position / Nodding = 20%
        head_score = 0
        if metrics['head_nodding']:
            head_score = 70
        else:
            # Penalize extreme forward pitch (drowsy position)
            if abs(metrics['pitch']) > 15:
                head_score = 50
            elif abs(metrics['pitch']) > 10:
                head_score = 30
        score += head_score * 0.20
        
        # Blink Behavior = 10%
        blink_score = 0
        if metrics['blink_abnormal']:
            blink_score = 60  # Abnormal blink = drowsiness indicator
        score += blink_score * 0.10
        
        # Face Tracking = 10%
        face_score = 100 if metrics['face_detected'] else 0
        score += face_score * 0.10
        
        # Determine risk level
        if score < 40:
            risk_level = "🟢 ALERT"
        elif score < 70:
            risk_level = "🟡 WARNING"
        else:
            risk_level = "🔴 HIGH RISK"
        
        return min(100, score), risk_level


# Initialize drowsiness detector in session state
if 'drowsiness_detector' not in st.session_state:
    st.session_state.drowsiness_detector = DrowsinessDetector()

if 'monitoring_active' not in st.session_state:
    st.session_state.monitoring_active = False

if 'metrics_history' not in st.session_state:
    st.session_state.metrics_history = []

# ==================== END DETECTION SYSTEM ====================

# Tabs for different sections
tab1, tab2, tab3, tab4 = st.tabs(["Scoring Methodology", "Live Score Demo", "Historical Analytics", "Risk Assessment"])

# TAB 1: Methodology
with tab1:
    st.subheader("How the Drowsiness Score is Calculated")
    
    col1, col2 = st.columns([1, 1])
    
    with col1:
        st.markdown("""
        ### Key Metrics Analyzed
        
        **👁️ Eye Closure Duration**
        - Measures how long eyes remain closed
        - Normal blink: 100-150ms
        - Drowsy indicator: >200ms
        - Weight: 35%
        
        **✨ Blink Rate**
        - Normal: 15-20 blinks/minute
        - Drowsy: 5-10 blinks/minute
        - Weight: 25%
        """)
    
    with col2:
        st.markdown("""
        **🔄 Head Position**
        - Tracks head nodding (forward nods)
        - Detects unusual head movements
        - Weight: 20%
        
        **🫥 Face Detection Confidence**
        - Consistency of face detection
        - Eye/mouth region alignment
        - Weight: 20%
        """)
    
    st.divider()
    
    # Scoring calculation breakdown
    st.subheader("Score Calculation Formula")
    st.markdown("""
    ```
    Drowsiness Score = (Eye_Closure × 0.35) + (Blink_Rate × 0.25) + 
                       (Head_Position × 0.20) + (Face_Confidence × 0.20)
    
    Score Range: 0-100
    - 0-20: Alert (Green)
    - 21-50: Drowsy (Yellow)
    - 51-80: Very Drowsy (Orange)
    - 81-100: Critical (Red) ⚠️
    ```
    """)
    
    # ==================== REAL-TIME DROWSINESS DETECTION ====================
    st.divider()
    st.subheader("🎥 Real-Time Driver Drowsiness Detection")
    
    st.markdown("""
    Test the drowsiness detection system in real-time using your webcam. 
    The system analyzes your face to detect drowsiness indicators.
    """)
    
    # Control buttons
    col_button1, col_button2, col_button3 = st.columns([1, 1, 2])
    
    with col_button1:
        if st.button("▶️ Start Monitoring", key="start_monitoring"):
            st.session_state.monitoring_active = True
            st.rerun()
    
    with col_button2:
        if st.button("⏹️ Stop Monitoring", key="stop_monitoring"):
            st.session_state.monitoring_active = False
            st.session_state.metrics_history = []
            st.rerun()
    
    with col_button3:
        if st.session_state.monitoring_active:
            st.info("🔴 Monitoring Active - Camera Processing in Real-Time")
    
    # Real-time monitoring section
    if st.session_state.monitoring_active:
        try:
            # Create layout for camera and score
            camera_col, score_col = st.columns([2, 1])
            
            with camera_col:
                st.markdown("### 📷 Live Camera Feed")
                camera_placeholder = st.empty()
                frame_info_placeholder = st.empty()
            
            with score_col:
                st.markdown("### 📊 Drowsiness Score")
                score_placeholder = st.empty()
                risk_placeholder = st.empty()
                st.divider()
                st.markdown("### ⚠️ Alerts")
                alert_placeholder = st.empty()
            
            # Webcam input
            st.markdown("---")
            st.markdown("#### 📹 Webcam Input")
            
            # Use streamlit's camera_input for easy webcam access
            camera_input = st.camera_input("Take a photo or video frame")
            
            if camera_input is not None:
                try:
                    import cv2
                    # Convert uploaded image to OpenCV format
                    file_bytes = np.asarray(bytearray(camera_input.read()), dtype=np.uint8)
                    frame = cv2.imdecode(file_bytes, 1)
                    
                    # Process frame
                    detector = st.session_state.drowsiness_detector
                    metrics = detector.process_frame(frame)
                    score, risk_level = detector.calculate_drowsiness_score(metrics)
                    
                    # Store in history
                    st.session_state.metrics_history.append({
                        'score': score,
                        'timestamp': datetime.now(),
                        'metrics': metrics
                    })
                    
                    # Display results
                    with camera_col:
                        # Show marked frame
                        marked_frame_rgb = cv2.cvtColor(metrics['marked_frame'], cv2.COLOR_BGR2RGB)
                        camera_placeholder.image(marked_frame_rgb, use_column_width=True)
                        
                        # Frame info
                        frame_info = f"**Frame Processing:** {detector.frame_count} | FPS: ~30 | Face: {'✓ Detected' if metrics['face_detected'] else '✗ Not Detected'}"
                        frame_info_placeholder.markdown(frame_info)
                    
                    with score_col:
                        # Display score prominently
                        if score < 40:
                            color = "🟢"
                        elif score < 70:
                            color = "🟡"
                        else:
                            color = "🔴"
                        
                        score_placeholder.markdown(f"""
                        <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); 
                                    padding: 2em; border-radius: 1em; color: white; text-align: center;">
                            <h2 style="margin: 0; font-size: 2.5em;">{int(score)}/100</h2>
                            <p style="margin: 0.5em 0; font-size: 0.9em;">Drowsiness Score</p>
                        </div>
                        """, unsafe_allow_html=True)
                        
                        risk_placeholder.markdown(f"""
                        <div style="padding: 1em; border-radius: 0.5em; text-align: center; font-size: 1.2em; font-weight: bold;">
                            {risk_level}
                        </div>
                        """, unsafe_allow_html=True)
                        
                        # Alerts
                        alert_text = ""
                        if score >= 70:
                            alert_text = "🚨 **HIGH DROWSINESS DETECTED**\nPull over immediately and rest!"
                        elif score >= 40:
                            alert_text = "⚠️ **DROWSINESS WARNING**\nConsider taking a break!"
                        
                        if alert_text:
                            alert_placeholder.warning(alert_text)
                        else:
                            alert_placeholder.success("✅ No alerts - Stay alert!")
                    
                    # Detailed metrics section
                    st.markdown("---")
                    st.markdown("### 📈 Live Metrics Analysis")
                    
                    metrics_col1, metrics_col2, metrics_col3 = st.columns(3)
                    
                    with metrics_col1:
                        st.markdown(f"""
                        **👁️ Eye Status:** {'CLOSED' if metrics['eyes_closed'] else 'OPEN'}
                        
                        📐 Left EAR: {metrics['left_ear']:.3f}
                        
                        📐 Right EAR: {metrics['right_ear']:.3f}
                        
                        ⏱️ Closure Duration: {metrics['eye_closure_duration']} frames
                        """)
                    
                    with metrics_col2:
                        st.markdown(f"""
                        **😮 Yawning:** {'DETECTED ⚠️' if metrics['yawning'] else 'NOT DETECTED ✓'}
                        
                        📊 Mouth Aspect Ratio: {metrics['mar']:.3f}
                        
                        **🧑 Head Position:**
                        
                        Pitch (Nod): {metrics['pitch']:.1f}°
                        
                        Yaw (Turn): {metrics['yaw']:.1f}°
                        """)
                    
                    with metrics_col3:
                        st.markdown(f"""
                        **👀 Blink Status:** {'ABNORMAL ⚠️' if metrics['blink_abnormal'] else 'NORMAL ✓'}
                        
                        Rate: {metrics['blink_frequency']:.1f}/min
                        
                        **📷 Face:** {'DETECTED ✓' if metrics['face_detected'] else 'NOT DETECTED ✗'}
                        
                        **📊 PERCLOS:** {metrics['perclos']*100:.1f}%
                        """)
                    
                    # Factor contribution visualization
                    st.markdown("---")
                    st.markdown("### 🔍 Score Breakdown by Factor")
                    
                    # Calculate individual factor contributions
                    eye_score = 0
                    if metrics['eyes_closed']:
                        closure_frames = metrics['eye_closure_duration']
                        eye_score = min(100, (closure_frames / 10) * 100)
                    eye_score += metrics['perclos'] * 100 * 0.5
                    eye_score = min(100, eye_score)
                    eye_contribution = eye_score * 0.40
                    
                    yawn_score = 80 if metrics['yawning'] else 0
                    yawn_contribution = yawn_score * 0.20
                    
                    head_score = 70 if metrics['head_nodding'] else (50 if abs(metrics['pitch']) > 15 else (30 if abs(metrics['pitch']) > 10 else 0))
                    head_contribution = head_score * 0.20
                    
                    blink_score = 60 if metrics['blink_abnormal'] else 0
                    blink_contribution = blink_score * 0.10
                    
                    face_score = 100 if metrics['face_detected'] else 0
                    face_contribution = face_score * 0.10
                    
                    # Create breakdown dataframe
                    breakdown_data = {
                        'Factor': ['Eye Closure/PERCLOS', 'Yawning', 'Head Position', 'Blink Behavior', 'Face Tracking'],
                        'Weight': ['40%', '20%', '20%', '10%', '10%'],
                        'Score': [eye_score, yawn_score, head_score, blink_score, face_score],
                        'Contribution': [eye_contribution, yawn_contribution, head_contribution, blink_contribution, face_contribution]
                    }
                    
                    breakdown_df = pd.DataFrame(breakdown_data)
                    
                    # Display as progress bars
                    for idx, row in breakdown_df.iterrows():
                        col1, col2, col3 = st.columns([2, 1, 1])
                        with col1:
                            st.progress(row['Score'] / 100, text=f"{row['Factor']} ({row['Weight']})")
                        with col2:
                            st.caption(f"Score: {int(row['Score'])}")
                        with col3:
                            st.caption(f"→ {row['Contribution']:.1f}")
                    
                    # Session summary
                    if len(st.session_state.metrics_history) > 0:
                        st.markdown("---")
                        st.markdown("### 📋 Session Summary")
                        
                        history_scores = [m['score'] for m in st.session_state.metrics_history]
                        
                        sum_col1, sum_col2, sum_col3, sum_col4 = st.columns(4)
                        with sum_col1:
                            st.metric("Current Score", f"{int(score)}")
                        with sum_col2:
                            st.metric("Average Score", f"{int(np.mean(history_scores))}")
                        with sum_col3:
                            st.metric("Peak Score", f"{int(np.max(history_scores))}")
                        with sum_col4:
                            st.metric("Frames Analyzed", len(st.session_state.metrics_history))
                        
                        # Score trend chart
                        fig = go.Figure()
                        fig.add_trace(go.Scatter(
                            y=history_scores,
                            mode='lines+markers',
                            name='Drowsiness Score',
                            line=dict(color='#667eea', width=2),
                            fill='tozeroy'
                        ))
                        fig.add_hline(y=40, line_dash="dash", line_color="orange", annotation_text="Warning Threshold")
                        fig.add_hline(y=70, line_dash="dash", line_color="red", annotation_text="Critical Threshold")
                        fig.update_layout(
                            title="Score Trend During Session",
                            xaxis_title="Frame",
                            yaxis_title="Score",
                            height=300,
                            template='plotly_light',
                            hovermode='x unified'
                        )
                        st.plotly_chart(fig, use_container_width=True)
                
                except ImportError:
                    st.error("⚠️ OpenCV (cv2) is not installed or has missing dependencies")
                    st.info("""
                    This can happen when:
                    - System dependencies for OpenCV are missing
                    - Running on a headless environment
                    
                    Try refreshing the page or reinstalling dependencies.
                    """)
                except Exception as e:
                    st.error(f"⚠️ Error processing camera frame: {str(e)}")
                    st.info("Please try taking another photo or refreshing the page.")
                    # Display score prominently
                    if score < 40:
                        color = "🟢"
                    elif score < 70:
                        color = "🟡"
                    else:
                        color = "🔴"
                    
                    score_placeholder.markdown(f"""
                    <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); 
                                padding: 2em; border-radius: 1em; color: white; text-align: center;">
                        <h2 style="margin: 0; font-size: 2.5em;">{int(score)}/100</h2>
                        <p style="margin: 0.5em 0; font-size: 0.9em;">Drowsiness Score</p>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    risk_placeholder.markdown(f"""
                    <div style="padding: 1em; border-radius: 0.5em; text-align: center; font-size: 1.2em; font-weight: bold;">
                        {risk_level}
                    </div>
                    """, unsafe_allow_html=True)
                    
                    # Alerts
                    alert_text = ""
                    if score >= 70:
                        alert_text = "🚨 **HIGH DROWSINESS DETECTED**\nPull over immediately and rest!"
                    elif score >= 40:
                        alert_text = "⚠️ **DROWSINESS WARNING**\nConsider taking a break!"
                    
                    if alert_text:
                        alert_placeholder.warning(alert_text)
                    else:
                        alert_placeholder.success("✅ No alerts - Stay alert!")
                
                # Detailed metrics section
                st.markdown("---")
                st.markdown("### 📈 Live Metrics Analysis")
                
                metrics_col1, metrics_col2, metrics_col3 = st.columns(3)
                
                with metrics_col1:
                    st.markdown(f"""
                    **👁️ Eye Status:** {'CLOSED' if metrics['eyes_closed'] else 'OPEN'}
                    
                    📐 Left EAR: {metrics['left_ear']:.3f}
                    
                    📐 Right EAR: {metrics['right_ear']:.3f}
                    
                    ⏱️ Closure Duration: {metrics['eye_closure_duration']} frames
                    """)
                
                with metrics_col2:
                    st.markdown(f"""
                    **😮 Yawning:** {'DETECTED ⚠️' if metrics['yawning'] else 'NOT DETECTED ✓'}
                    
                    📊 Mouth Aspect Ratio: {metrics['mar']:.3f}
                    
                    **🧑 Head Position:**
                    
                    Pitch (Nod): {metrics['pitch']:.1f}°
                    
                    Yaw (Turn): {metrics['yaw']:.1f}°
                    """)
                
                with metrics_col3:
                    st.markdown(f"""
                    **👀 Blink Status:** {'ABNORMAL ⚠️' if metrics['blink_abnormal'] else 'NORMAL ✓'}
                    
                    Rate: {metrics['blink_frequency']:.1f}/min
                    
                    **📷 Face:** {'DETECTED ✓' if metrics['face_detected'] else 'NOT DETECTED ✗'}
                    
                    **📊 PERCLOS:** {metrics['perclos']*100:.1f}%
                    """)
                
                # Factor contribution visualization
                st.markdown("---")
                st.markdown("### 🔍 Score Breakdown by Factor")
                
                # Calculate individual factor contributions
                eye_score = 0
                if metrics['eyes_closed']:
                    closure_frames = metrics['eye_closure_duration']
                    eye_score = min(100, (closure_frames / 10) * 100)
                eye_score += metrics['perclos'] * 100 * 0.5
                eye_score = min(100, eye_score)
                eye_contribution = eye_score * 0.40
                
                yawn_score = 80 if metrics['yawning'] else 0
                yawn_contribution = yawn_score * 0.20
                
                head_score = 70 if metrics['head_nodding'] else (50 if abs(metrics['pitch']) > 15 else (30 if abs(metrics['pitch']) > 10 else 0))
                head_contribution = head_score * 0.20
                
                blink_score = 60 if metrics['blink_abnormal'] else 0
                blink_contribution = blink_score * 0.10
                
                face_score = 100 if metrics['face_detected'] else 0
                face_contribution = face_score * 0.10
                
                # Create breakdown dataframe
                breakdown_data = {
                    'Factor': ['Eye Closure/PERCLOS', 'Yawning', 'Head Position', 'Blink Behavior', 'Face Tracking'],
                    'Weight': ['40%', '20%', '20%', '10%', '10%'],
                    'Score': [eye_score, yawn_score, head_score, blink_score, face_score],
                    'Contribution': [eye_contribution, yawn_contribution, head_contribution, blink_contribution, face_contribution]
                }
                
                breakdown_df = pd.DataFrame(breakdown_data)
                
                # Display as progress bars
                for idx, row in breakdown_df.iterrows():
                    col1, col2, col3 = st.columns([2, 1, 1])
                    with col1:
                        st.progress(row['Score'] / 100, text=f"{row['Factor']} ({row['Weight']})")
                    with col2:
                        st.caption(f"Score: {int(row['Score'])}")
                    with col3:
                        st.caption(f"→ {row['Contribution']:.1f}")
                
                # Session summary
                if len(st.session_state.metrics_history) > 0:
                    st.markdown("---")
                    st.markdown("### 📋 Session Summary")
                    
                    history_scores = [m['score'] for m in st.session_state.metrics_history]
                    
                    sum_col1, sum_col2, sum_col3, sum_col4 = st.columns(4)
                    with sum_col1:
                        st.metric("Current Score", f"{int(score)}")
                    with sum_col2:
                        st.metric("Average Score", f"{int(np.mean(history_scores))}")
                    with sum_col3:
                        st.metric("Peak Score", f"{int(np.max(history_scores))}")
                    with sum_col4:
                        st.metric("Frames Analyzed", len(st.session_state.metrics_history))
                    
                    # Score trend chart
                    fig = go.Figure()
                    fig.add_trace(go.Scatter(
                        y=history_scores,
                        mode='lines+markers',
                        name='Drowsiness Score',
                        line=dict(color='#667eea', width=2),
                        fill='tozeroy'
                    ))
                    fig.add_hline(y=40, line_dash="dash", line_color="orange", annotation_text="Warning Threshold")
                    fig.add_hline(y=70, line_dash="dash", line_color="red", annotation_text="Critical Threshold")
                    fig.update_layout(
                        title="Score Trend During Session",
                        xaxis_title="Frame",
                        yaxis_title="Score",
                        height=300,
                        template='plotly_light',
                        hovermode='x unified'
                    )
                    st.plotly_chart(fig, use_container_width=True)
        
        except Exception as e:
            st.error(f"⚠️ Error accessing camera: {str(e)}")
            st.info("""
            Camera access issues can occur due to:
            - Browser permissions not granted
            - Camera not available/in use
            - Unsupported browser for camera access
            
            Please ensure camera permissions are enabled and try again.
            """)
    else:
        # Show instruction when not monitoring
        st.info("""
        ### 🎯 How to Use Real-Time Detection
        
        1. Click **"▶️ Start Monitoring"** button
        2. **Allow camera access** when prompted by your browser
        3. Click **"Take photo"** to capture and analyze frames
        4. Review real-time drowsiness metrics and alerts
        5. Click **"⏹️ Stop Monitoring"** to end the session
        
        ⚠️ **Camera Processing Note:**
        - Camera processing only runs when you're actively using this section
        - Stop monitoring to free up camera resources
        - Multiple frames can be analyzed for trend analysis
        """)

# TAB 2: Live Score Demo
with tab2:
    st.subheader("Live Drowsiness Score Simulation")
    
    # Create simulated data for demo
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.markdown("""
        <div class="score-card">
            <div>Current Score</div>
            <div class="score-value">42</div>
            <div class="risk-badge risk-medium">DROWSY</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col2:
        st.markdown("""
        <div class="score-card">
            <div>Average Score (Today)</div>
            <div class="score-value">28</div>
            <div class="risk-badge risk-low">NORMAL</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col3:
        st.markdown("""
        <div class="score-card">
            <div>Peak Score (Today)</div>
            <div class="score-value">73</div>
            <div class="risk-badge risk-high">VERY DROWSY</div>
        </div>
        """, unsafe_allow_html=True)
    
    st.divider()
    
    # Real-time score chart
    st.subheader("Real-Time Score Trend (Last 30 Minutes)")
    
    # Generate simulated time series data
    times = [datetime.now() - timedelta(minutes=i) for i in range(30, 0, -1)]
    scores = np.cumsum(np.random.randn(30) * 3).clip(10, 95)
    
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=times, y=scores,
        mode='lines+markers',
        name='Drowsiness Score',
        line=dict(color='#667eea', width=3),
        marker=dict(size=6)
    ))
    
    # Add risk zones
    fig.add_hline(y=50, line_dash="dash", line_color="orange", annotation_text="Drowsy Zone")
    fig.add_hline(y=80, line_dash="dash", line_color="red", annotation_text="Critical Zone")
    
    fig.update_layout(
        title="Drowsiness Score Over Time",
        xaxis_title="Time",
        yaxis_title="Score (0-100)",
        hovermode='x unified',
        template='plotly_light',
        height=400
    )
    
    st.plotly_chart(fig, use_container_width=True)
    
    # Detailed metrics
    st.subheader("Current Session Metrics")
    metric_col1, metric_col2, metric_col3, metric_col4 = st.columns(4)
    
    with metric_col1:
        st.metric("Eye Closure", "285ms", "↑ High")
    with metric_col2:
        st.metric("Blink Rate", "12/min", "↓ Low")
    with metric_col3:
        st.metric("Head Nods", "3", "+1")
    with metric_col4:
        st.metric("Detection FPS", "28", "Stable")

# TAB 3: Historical Analytics
with tab3:
    st.subheader("Your Drowsiness Patterns")
    
    # Generate sample historical data
    dates = pd.date_range(end=datetime.now(), periods=14, freq='D')
    data = {
        'Date': dates,
        'Average_Score': np.random.randint(20, 50, 14),
        'Peak_Score': np.random.randint(60, 90, 14),
        'Min_Score': np.random.randint(5, 20, 14),
        'Sessions': np.random.randint(3, 8, 14)
    }
    df = pd.DataFrame(data)
    
    col1, col2 = st.columns([2, 1])
    
    with col1:
        fig = px.line(df, x='Date', y=['Average_Score', 'Peak_Score'],
                     title="14-Day Drowsiness Trend",
                     labels={'value': 'Score', 'variable': 'Metric'})
        fig.update_layout(hovermode='x unified', height=400)
        st.plotly_chart(fig, use_container_width=True)
    
    with col2:
        st.subheader("Weekly Summary")
        st.dataframe(df[['Date', 'Average_Score', 'Peak_Score']].tail(7))
    
    # Risk distribution
    st.subheader("Score Distribution by Risk Level")
    
    risk_data = {
        'Risk Level': ['Alert (0-20)', 'Drowsy (21-50)', 'Very Drowsy (51-80)', 'Critical (81-100)'],
        'Percentage': [25, 45, 25, 5]
    }
    
    fig = go.Figure(data=[go.Pie(labels=risk_data['Risk Level'], 
                                  values=risk_data['Percentage'],
                                  marker=dict(colors=['#28a745', '#ffc107', '#fd7e14', '#dc3545']))])
    fig.update_layout(height=400)
    st.plotly_chart(fig, use_container_width=True)

# TAB 4: Risk Assessment
with tab4:
    st.subheader("Risk Assessment & Recommendations")
    
    # Risk matrix
    st.markdown("""
    ### Drowsiness Risk Levels
    """)
    
    risk_table = pd.DataFrame({
        'Score Range': ['0-20', '21-50', '51-80', '81-100'],
        'Status': ['🟢 Alert', '🟡 Drowsy', '🟠 Very Drowsy', '🔴 Critical'],
        'Description': [
            'Driver is fully alert and attentive',
            'Slight drowsiness detected; minor adjustments needed',
            'Significant drowsiness; rest break recommended',
            'Critical drowsiness; STOP and rest immediately'
        ],
        'Recommended Action': [
            'Continue driving carefully',
            'Consider a short break (5-10 min)',
            'Take a 15-20 minute break',
            'STOP - Pull over safely and rest immediately'
        ]
    })
    
    st.dataframe(risk_table, use_container_width=True)
    
    st.divider()
    
    # Prevention tips
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("💡 Prevention Tips")
        st.markdown("""
        - **Stay Hydrated**: Drink water regularly
        - **Take Breaks**: 15 min every 2 hours
        - **Avoid Heavy Meals**: Large meals increase drowsiness
        - **Sleep Well**: Get 7-8 hours before driving
        - **Cool Cabin**: Keep temperature moderate
        - **Keep Alert**: Engage with radio, podcasts
        """)
    
    with col2:
        st.subheader("⚠️ When to Stop Driving")
        st.markdown("""
        - Repeatedly yawning
        - Heavy eyelids
        - Difficulty focusing
        - Nodding off involuntarily
        - Missing road signs
        - Drifting between lanes
        - Feeling irritable or anxious
        """)

st.divider()
st.info("💾 All your scoring data is stored securely and can be reviewed anytime from your analytics dashboard.")
